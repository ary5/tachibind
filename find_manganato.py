#!/usr/bin/env python3
import sys, time, json, urllib.parse, re
from pathlib import Path
import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

def search_manganato(title: str) -> str | None:
    q = urllib.parse.quote(title)
    # Try chapmanganato first, then manganato
    for base in ("https://chapmanganato.com", "https://manganato.com"):
        url = f"{base}/search/story/{q}"
        r = requests.get(url, timeout=20, headers={"User-Agent": UA})
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if re.search(r"https://(chap)?manganato\.com/manga-[a-z0-9]+", href):
                return href
        time.sleep(0.6)
    return None

def update_entry(data: dict, title: str, url: str):
    e = data.setdefault(title, {})
    e["url"] = url
    # Selectors that work on Manganato/Chapmanganato
    e["selector_link"] = "li.a-h a"
    e["selector_img"] = ".container-chapter-reader img"
    e["img_attrib"] = "src"
    # keep existing start_at (your MAL−10 chapter number)

def main():
    if len(sys.argv) < 2:
        print("Usage: python find_manganato.py 'Title in mangas.json' [more titles…]")
        sys.exit(1)

    path = Path("mangas.json")
    data = json.loads(path.read_text(encoding="utf-8"))

    changed = 0
    for title in sys.argv[1:]:
        print(f"[search] {title}")
        url = search_manganato(title)
        if not url:
            print(f"  ! no result on Manganato for: {title}")
            continue
        update_entry(data, title, url)
        print(f"  ✓ set URL → {url}")
        changed += 1

    if changed:
        backup = path.with_suffix(path.suffix + ".bak")
        path.replace(backup)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\n[done] wrote mangas.json (backup at {backup.name})")
    else:
        print("\nNo changes made.")

if __name__ == "__main__":
    main()
