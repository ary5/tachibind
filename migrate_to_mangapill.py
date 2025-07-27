#!/usr/bin/env python3
import json, time, urllib.parse, re
from pathlib import Path
import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

def search_mangapill(title: str) -> str | None:
    q = urllib.parse.quote(title)
    url = f"https://mangapill.com/search?q={q}"
    r = requests.get(url, timeout=20, headers={"User-Agent": UA})
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    # Prefer exact-ish matches first
    candidates = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.startswith("/manga/"):
            # link text often contains the english/romaji title
            text = a.get_text(" ", strip=True).lower()
            candidates.append(("https://mangapill.com" + href, text))
    # crude prioritization: contains all words from query
    q_words = [w for w in re.split(r"[^a-z0-9]+", title.lower()) if w]
    for url, text in candidates:
        if all(w in text for w in q_words):
            return url
    return candidates[0][0] if candidates else None

def main():
    p = Path("mangas.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    changed = 0
    for title, entry in data.items():
        if not isinstance(entry, dict):
            continue
        url = entry.get("url", "")
        if url and "mangapill.com/manga/" in url:
            continue  # already on mangapill
        if url and "mangakakalot.to" not in url:
            continue  # leave non-kakalot URLs alone
        print(f"[search] {title}")
        found = search_mangapill(title)
        if not found:
            print("  ! no mangapill result")
            continue
        entry["url"] = found
        # keep your MAL-10 chapter number in start_at as-is
        entry.setdefault("start_at", 1)
        # selectors that work for Mangapill/Manganato
        entry["selector_link"] = "li.a-h a, a.chapter-name, .chapter-list a, .chapters__list a, a[href^='/chapters/']"
        entry["selector_img"]  = ".container-chapter-reader img"
        entry["img_attrib"]    = "src"
        changed += 1
        time.sleep(0.4)
        print(f"  ✓ set: {found}")
    if changed:
        backup = p.with_suffix(p.suffix + ".bak")
        p.replace(backup)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\n[done] updated {changed} entries; backup: {backup.name}")
    else:
        print("\nNo changes made.")

if __name__ == "__main__":
    main()
