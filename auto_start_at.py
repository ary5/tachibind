#!/usr/bin/env python3
import argparse, json, re, time
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

def normalize_title(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

# --- MAL (modern list JSON) ---
def fetch_mal_manga_progress(user: str) -> Dict[str, int]:
    out: Dict[str, int] = {}
    offset = 0
    session = requests.Session()
    headers = {"User-Agent": UA, "Referer": f"https://myanimelist.net/profile/{user}"}
    while True:
        url = f"https://myanimelist.net/mangalist/{user}/load.json"
        r = session.get(url, params={"status": 7, "offset": offset}, timeout=30, headers=headers)
        if r.status_code == 404:
            raise SystemExit(
                f"MAL list not found or not public for '{user}'. "
                "Ensure your MAL *manga* list is public and using the modern list."
            )
        r.raise_for_status()
        items = r.json()
        if not items:
            break
        for it in items:
            title = it.get("manga_title") or it.get("title") or it.get("anime_title")
            read = (
                it.get("num_read_chapters")
                or it.get("num_chapters_read")
                or it.get("chapters_read")
                or 0
            )
            if title:
                out[normalize_title(title)] = max(0, int(read))
        offset += len(items)
        time.sleep(0.35)
    if not out:
        print("Warning: fetched zero entries from MAL (empty/private/classic list?).")
    return out

# --- Chapter counting on series page ---
SERIES_SELECTORS = [
    "li.a-h a",                 # Manganato / Chapmanganato
    "a.chapter-name",           # Some Mangakakalot mirrors
    ".chapter-list a",          # Generic lists
    ".chapters__list a",        # Generic lists variant
]
HREF_PATTERNS = ("/chapter-", "/chapter/")  # fallback href fragments

def _extract_chapter_links(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    hrefs = set()

    # Structured selectors first
    for sel in SERIES_SELECTORS:
        for a in soup.select(sel):
            href = (a.get("href") or "").split("#")[0].strip()
            if href:
                hrefs.add(href)

    # Fallback: any anchor that looks like a chapter link
    if not hrefs:
        for a in soup.find_all("a", href=True):
            h = a["href"].split("#")[0]
            if any(p in h for p in HREF_PATTERNS):
                hrefs.add(h)

    return len(hrefs)

def _fetch(session: requests.Session, url: str) -> requests.Response:
    return session.get(
        url,
        timeout=30,
        headers={
            "User-Agent": UA,
            "Accept-Language": "en-US,en;q=0.8",
            "Referer": url,
        },
        allow_redirects=True,
    )

def count_chapters_on_series(series_url: str) -> int:
    session = requests.Session()

    # 1) Try the URL as-is, following redirects (domains keep shifting)
    r = _fetch(session, series_url)
    final_url = r.url  # after redirects
    html = r.text
    total = _extract_chapter_links(html)
    if total > 0:
        return total

    # 2) If we still have 0, attempt a "readable proxy" snapshot to bypass JS/anti-bot pages
    #    (returns static content suitable for parsing)
    p = urlparse(final_url)
    jina = f"https://r.jina.ai/http://{p.netloc}{p.path}"
    try:
        r2 = session.get(jina, timeout=30, headers={"User-Agent": UA})
        if r2.ok:
            total = _extract_chapter_links(r2.text)
            if total > 0:
                return total
    except Exception:
        pass

    # 3) Last resort: try obvious mirror domain swap (kakalot <-> nato)
    swaps = []
    host = p.netloc
    if "mangakakalot" in host:
        swaps.append(final_url.replace(p.netloc, "chapmanganato.com"))
        swaps.append(final_url.replace(p.netloc, "manganato.com"))
        swaps.append(final_url.replace(p.netloc, "mangakakalot.gg"))
    elif "manganato" in host:
        swaps.append(final_url.replace(p.netloc, "mangakakalot.to"))
        swaps.append(final_url.replace(p.netloc, "mangakakalot.gg"))

    for alt in swaps:
        try:
            r3 = _fetch(session, alt)
            total = _extract_chapter_links(r3.text)
            if total == 0:
                # try Jina proxy for the swapped URL
                pp = urlparse(r3.url)
                j = f"https://r.jina.ai/http://{pp.netloc}{pp.path}"
                r4 = session.get(j, timeout=30, headers={"User-Agent": UA})
                if r4.ok:
                    total = _extract_chapter_links(r4.text)
            if total > 0:
                return total
        except Exception:
            continue

    return 0

def choose_progress_for_title(mal_map: Dict[str, int], title: str) -> Optional[int]:
    nt = normalize_title(title)
    if nt in mal_map:
        return mal_map[nt]
    for k, v in mal_map.items():
        if nt in k or k in nt:
            return v
    return None

def main():
    ap = argparse.ArgumentParser(description="Auto-compute start_at from MAL progress (rewind N chapters).")
    ap.add_argument("--mal-user", required=True, help="Your MAL username (public manga list).")
    ap.add_argument("--file", default="mangas.json", help="Path to mangas.json")
    ap.add_argument("--offset", type=int, default=10, help="Rewind N chapters from MAL progress (default 10)")
    ap.add_argument("--dry-run", action="store_true", help="Show changes without writing")
    args = ap.parse_args()

    path = Path(args.file)
    data = json.loads(path.read_text(encoding="utf-8"))

    print("[1/3] Fetching MAL progress…")
    mal = fetch_mal_manga_progress(args.mal_user)

    changed, skipped = [], []
    print("[2/3] Computing start_at per series…")

    for title, entry in data.items():
        if not isinstance(entry, dict):
            skipped.append((title, "invalid entry"))
            continue
        url = entry.get("url")
        if not url:
            skipped.append((title, "no url"))
            continue

        progress = choose_progress_for_title(mal, title)
        if progress is None:
            skipped.append((title, "not found on MAL list"))
            continue

        try:
            total = count_chapters_on_series(url)
        except Exception as e:
            skipped.append((title, f"fetch error: {e}"))
            continue

        restart = max(1, int(progress) - int(args.offset))
        start_at = max(0, min(total - 1, total - restart)) if total > 0 else 0

        entry["start_at"] = int(start_at)
        entry.setdefault("selector_link", "a[href*='/chapter-'], a[href*='/chapter/'], li.a-h a, a.chapter-name, .chapter-list a, .chapters__list a")
        entry.setdefault("selector_img", ".container-chapter-reader img")
        entry.setdefault("img_attrib", "src")

        changed.append((title, progress, restart, total, start_at))

    print("[3/3] Summary")
    for t, read, restart, total, idx in changed:
        print(f"  ✓ {t}: MAL {read} → restart ch {restart} | site total {total} → start_at {idx}")
    for t, reason in skipped:
        print(f"  • {t}: skipped ({reason})")

    if not args.dry_run:
        backup = path.with_suffix(path.suffix + ".bak")
        path.replace(backup)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\n[done] Wrote {path.name} (backup at {backup.name})")

if __name__ == "__main__":
    main()
