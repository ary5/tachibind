#!/usr/bin/env bash
set -euo pipefail

FILE="quick_dl.py"
[[ -f "$FILE" ]] || { echo "[ERR] $FILE not found (run from repo root)"; exit 1; }

# backup
cp "$FILE" "${FILE}.bak.$(date +%s)"

# do the in-place patch with a tiny Python regex replacer
python3 - "$FILE" <<'PY'
import sys, re
path = sys.argv[1]
src = open(path, 'r', encoding='utf-8').read()

start_pat = r'\ndef\s+extract_chapter_links_from_html\([^)]*\):'
end_pat   = r'\n\ndef\s+extract_chapter_links\('  # next function start
m1 = re.search(start_pat, src)
m2 = re.search(end_pat, src)
if not (m1 and m2 and m2.start() > m1.start()):
    print("[ERR] Could not locate function boundaries; aborting.", file=sys.stderr)
    sys.exit(2)

head = src[:m1.start()]
tail = src[m2.start():]

newfunc = r"""
def extract_chapter_links_from_html(html, base_url):
    \"\"\"Return list of (chapter_url, chapter_number) sorted ascending.

    Adds support for Mangapill by scanning /chapters/ links and parsing
    chapter numbers from anchor text like 'Chapter 202' or 'Ch. 202.5'.
    Still supports Mangakakalot/Manganato selectors.
    \"\"\"
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin
    import re

    soup = BeautifulSoup(html, "html.parser")
    seen = {}  # {chapter_number: (score, url)}; score prefers EN URLs

    # Collect anchors + text from common mirrors and Mangapill
    selectors = [
        "li.a-h a",                 # Manganato / Chapmanganato
        "a.chapter-name",           # Kakalot
        ".chapter-list a",
        ".chapters__list a",
        "a[href^='/chapters/']",    # Mangapill
    ]
    anchors = []
    for sel in selectors:
        anchors.extend(soup.select(sel))
    if not anchors:
        anchors = [a for a in soup.find_all("a", href=True)
                   if any(p in a['href'] for p in ("/chapter-", "/chapter/", "/chapters/"))]

    items = []
    for a in anchors:
        href = (a.get("href") or "").split("#")[0].strip()
        if not href:
            continue
        abs_url = urljoin(base_url, href)

        # try to read number from URL
        m = re.search(r"(?:chapter[-/])(\d+(?:\.\d+)?)", abs_url, re.I)
        num = float(m.group(1)) if m else None

        # fallback: read number from text (e.g., "Chapter 202.5")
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

        # de-dupe per chapter number; prefer EN if available
        score = 1 if "/en/" in abs_url else 0
        prev = seen.get(num)
        if prev is None or score > prev[0]:
            seen[num] = (score, abs_url)

    for num, (_score, url) in seen.items():
        items.append((url, num))
    items.sort(key=lambda kv: kv[1])  # oldest first
    return items
"""

newsrc = head + newfunc + tail
open(path, 'w', encoding='utf-8').write(newsrc)
print("[OK] Patched extract_chapter_links_from_html in", path)
PY

echo "[DONE] Patch applied. Try:"
echo "  python quick_dl.py 'Amano Megumi wa Sukidarake!' 2"
