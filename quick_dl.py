#!/usr/bin/env python3
import json, os, re, sys, time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from PIL import Image

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

def chapter_num_from_href(href):
    m = re.search(r"(?:chapter[-/])(\d+(?:\.\d+)?)", href, re.I)
    return float(m.group(1)) if m else None

def http_get(url, timeout=20):
    r = requests.get(url, timeout=timeout, headers={"User-Agent": UA}, allow_redirects=True)
    r.raise_for_status()
    return r.text, r.url

def snapshot_url(url):
    p = urlparse(url)
    return f"https://r.jina.ai/http://{p.netloc}{p.path}"

def extract_chapter_links_from_html(html, base_url):
    """Return list of (chapter_url, chapter_number) sorted ascending.

    Adds support for Mangapill by scanning /chapters/ links and parsing
    chapter numbers from anchor text like 'Chapter 202' or 'Ch. 202.5'.
    Still supports Mangakakalot/Manganato selectors.
    """
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin
    import re

    soup = BeautifulSoup(html, "html.parser")
    seen = {}  # {chapter_number: (score, url)}; score prefers EN URLs

    # Collect anchors from common mirrors and Mangapill
    selectors = [
        "li.a-h a",                 # Manganato / Chapmanganato
        "a.chapter-name",           # Kakalot mirrors
        ".chapter-list a",
        ".chapters__list a",
        "a[href^='/chapters/']",    # Mangapill
    ]
    anchors = []
    for sel in selectors:
        anchors.extend(soup.select(sel))
    if not anchors:
        anchors = [
            a for a in soup.find_all("a", href=True)
            if any(p in a["href"] for p in ("/chapter-", "/chapter/", "/chapters/"))
        ]

    for a in anchors:
        href = (a.get("href") or "").split("#")[0].strip()
        if not href:
            continue
        abs_url = urljoin(base_url, href)

        # Try to read number from URL (…/chapter-202 or …/chapter/202)
        m = re.search(r"(?:chapter[-/])(\d+(?:\.\d+)?)", abs_url, re.I)
        num = float(m.group(1)) if m else None

        # Fallback: read number from anchor text ("Chapter 202.5", "Ch. 66")
        if num is None:
            text = a.get_text(" ", strip=True)
            m = re.search(r"(?:ch(?:apter)?\.?\s*)(\d+(?:\.\d+)?)", text, re.I)
            if m:
                try:
                    num = float(m.group(1))
                except ValueError:
                    num = None
        if num is None:
            continue

        # De-dupe per chapter number; prefer EN if available
        score = 1 if "/en/" in abs_url else 0
        prev = seen.get(num)
        if prev is None or score > prev[0]:
            seen[num] = (score, abs_url)

    items = [(url, num) for num, (score, url) in seen.items()]
    items.sort(key=lambda kv: kv[1])  # oldest first
    return items
def extract_chapter_links(series_url):
    # 1) direct
    try:
        html, final_url = http_get(series_url, timeout=12)
        items = extract_chapter_links_from_html(html, final_url)
        if items:
            return items
    except Exception:
        final_url = series_url
    # 2) snapshot fallback
    try:
        html, _ = http_get(snapshot_url(final_url), timeout=12)
        items = extract_chapter_links_from_html(html, final_url)
        if items:
            return items
    except Exception:
        pass
    # 3) mirror swaps
    host = urlparse(final_url).netloc
    candidates = []
    if "mangakakalot" in host:
        candidates = [
            final_url.replace(host, "chapmanganato.com"),
            final_url.replace(host, "manganato.com"),
            final_url.replace(host, "mangakakalot.gg"),
        ]
    elif "manganato" in host:
        candidates = [
            final_url.replace(host, "mangakakalot.to"),
            final_url.replace(host, "mangakakalot.gg"),
        ]
    for alt in candidates:
        try:
            html, alt_final = http_get(alt, timeout=12)
            items = extract_chapter_links_from_html(html, alt_final)
            if items:
                return items
            html, _ = http_get(snapshot_url(alt_final), timeout=12)
            items = extract_chapter_links_from_html(html, alt_final)
            if items:
                return items
        except Exception:
            continue
    return []

IMG_URL_RE = re.compile(r"https?://[^\s\"'>]+?\.(?:jpg|jpeg|png|webp)(?:\?[^\s\"'>]*)?", re.I)

def extract_image_urls(chapter_url):
    # Try direct HTML first
    for attempt in ("direct", "snapshot"):
        try:
            if attempt == "direct":
                html, final_url = http_get(chapter_url, timeout=15)
            else:
                html, final_url = http_get(snapshot_url(chapter_url), timeout=15)
            soup = BeautifulSoup(html, "html.parser")
            container = soup.select_one(".container-chapter-reader") or soup

            urls = []
            for img in container.find_all("img"):
                # try several common attributes
                cand = (
                    img.get("data-src")
                    or img.get("data-original")
                    or img.get("data-lazy-src")
                    or img.get("src")
                    or ""
                )
                # handle srcset (pick last/biggest)
                if not cand:
                    srcset = img.get("srcset")
                    if srcset:
                        parts = [p.strip().split(" ")[0] for p in srcset.split(",") if p.strip()]
                        if parts:
                            cand = parts[-1]
                if cand:
                    if cand.startswith("//"):
                        cand = "https:" + cand
                    urls.append(cand)

            # regex fallback (some pages embed raw URLs in HTML)
            if not urls:
                urls = IMG_URL_RE.findall(html)

            # normalize & dedupe
            seen, out = set(), []
            for u in urls:
                if u.startswith("/"):
                    u = urljoin(final_url, u)
                if u.startswith("http") and u not in seen:
                    out.append(u); seen.add(u)

            if out:
                return out
        except Exception:
            continue
    return []

def download_image(url, dest, referer=None):
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    for _ in range(3):
        try:
            with requests.get(url, timeout=30, headers=headers, stream=True) as r:
                r.raise_for_status()
                with open(dest, "wb") as f:
                    for chunk in r.iter_content(1 << 14):
                        if chunk:
                            f.write(chunk)
            return True
        except Exception:
            time.sleep(0.7)
    return False

def images_to_pdf(img_paths, out_pdf):
    pages = []
    for p in img_paths:
        im = Image.open(p).convert("RGB")
        pages.append(im)
    if not pages:
        return False
    first, rest = pages[0], pages[1:]
    first.save(out_pdf, save_all=True, append_images=rest)
    return True

def main():
    if len(sys.argv) < 2:
        print("Usage: python quick_dl.py 'Title as in mangas.json' [max_chapters]")
        sys.exit(1)
    title = sys.argv[1]
    max_ch = int(sys.argv[2]) if len(sys.argv) > 2 else None

    data = json.loads(Path("mangas.json").read_text(encoding="utf-8"))
    if title not in data:
        print(f"Title not found in mangas.json: {title}")
        sys.exit(2)
    entry = data[title]
    series_url = entry.get("url")
    if not series_url:
        print("This entry has no 'url'.")
        sys.exit(3)

    restart_ch = int(entry.get("start_at", 1))  # using MAL−10 as chapter number
    print(f"[{title}] series={series_url}\n  restart from chapter ≥ {restart_ch}")

    chapters = extract_chapter_links(series_url)
    if not chapters:
        print("No chapter links found on the series page (even after fallbacks).")
        sys.exit(4)

    todo = [(u, c) for (u, c) in chapters if c >= restart_ch]
    if max_ch:
        todo = todo[:max_ch]
    print(f"  will fetch {len(todo)} chapters")

    work = Path("quick_downloads") / re.sub(r"[^a-zA-Z0-9._-]+", "_", title)
    imgs_dir = work / "imgs"
    work.mkdir(parents=True, exist_ok=True)
    imgs_dir.mkdir(parents=True, exist_ok=True)

    img_paths_all = []
    for i, (c_url, cnum) in enumerate(todo, 1):
        print(f"  [{i}/{len(todo)}] ch {cnum:g} → {c_url}")
        img_urls = extract_image_urls(c_url)
        if not img_urls:
            print("    (no images found)")
            continue
        for j, u in enumerate(img_urls, 1):
            out = imgs_dir / f"ch{cnum:06.2f}_{j:03d}.jpg"
            if out.exists():
                continue
            ok = download_image(u, out, referer=c_url)
            if not ok:
                print(f"    failed: {u}")
        img_paths_all.extend(sorted(str(p) for p in imgs_dir.glob(f"ch{cnum:06.2f}_*.jpg")))

    if not img_paths_all:
        print("No images downloaded.")
        sys.exit(5)

    out_pdf = work / f"{re.sub(r'[^a-zA-Z0-9._-]+', '_', title)}.pdf"
    ok = images_to_pdf(img_paths_all, out_pdf)
    if not ok:
        print("PDF build failed.")
        sys.exit(6)
    print(f"\n[OK] PDF saved: {out_pdf}")

if __name__ == "__main__":
    main()
