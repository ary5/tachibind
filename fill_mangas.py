# fill_mangas.py
import json, re, time, urllib.parse
import requests
from bs4 import BeautifulSoup

# ---- Your top 25 with MAL progress (chapters read) ----
items = [
    ("Blush-DC: Hi♥mitsu", 49),
    ("Amano Megumi wa Sukidarake!", 76),
    ("Ane Naru Mono", 27),
    ("Asoko de Hataraku Musubu-san", 51),
    ("Berserk", 162),
    ("Bijin Onna Joushi Takizawa-san", 122),
    ("Chi no Wadachi", 126),
    ("Chichi Chichi", 41),
    ("Choujin X", 12),
    ("Dame na Kanojo wa Amaetai", 6),
    ("Danshi Koukousei wo Yashinaitai Oneesan no Hanashi", 221),
    ("Dead Tube", 72),
    ("Domestic na Kanojo", 270),
    ("Fuufu Ijou, Koibito Miman.", 45),
    ("Gal Gohan", 68),
    ("Gantz", 268),
    ("Girls of the Wild's", 2),
    ("Hajimete no Gal", 135),
    ("Hige wo Soru. Soshite Joshikousei wo Hirou.", 36),
    ("Hitomi-chan wa Hitomishiri", 52),
    ("Hokenshitsu no Otaku Oneesan wa Suki desu ka?", 10),
    ("Idol to Wotaku no Risou no Kankei", 100),
    ("Itou-san", 2),
    ("JoJo no Kimyou na Bouken Part 9: The JoJoLands", 1),
    ("Kakkou no Iinazuke", 105),
]

def ddg_search(query):
    # DuckDuckGo HTML endpoint (no JS)
    url = "https://duckduckgo.com/html/"
    params = {"q": query}
    r = requests.get(url, params=params, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r.text

def find_mangakakalot_series(title):
    # Prefer series pages on mangakakalot.to
    q = f'site:mangakakalot.to "{title}"'
    html = ddg_search(q)
    soup = BeautifulSoup(html, "html.parser")
    # DuckDuckGo results have links in .result__a or a.result__a
    for a in soup.find_all("a", href=True):
        href = a["href"]
        # Direct mangakakalot link present in ddg "uddg=" param sometimes
        m = re.search(r"uddg=([^&]+)", href)
        if m:
            cand = urllib.parse.unquote(m.group(1))
        else:
            cand = href
        if "mangakakalot.to/" in cand:
            # Weed out chapter pages; we want the series root like /<slug>
            # Typical chapter URLs have "/read/<slug>/" or "/chapter-"
            if "/read/" in cand or "/chapter-" in cand:
                # try to trim to series root if possible
                parts = cand.split("/read/")
                if len(parts) == 2:
                    slug = parts[1].split("/")[0]
                    cand = f"https://mangakakalot.to/{slug}"
                else:
                    continue
            # Keep only plausible series slugs (letters, digits, dashes)
            if re.search(r"https://mangakakalot\.to/[a-z0-9\-]+", cand):
                return re.search(r"https://mangakakalot\.to/[a-z0-9\-]+", cand).group(0)
    return None

def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        return {}

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

data = load_json("mangas.json")

added = []
not_found = []

for title, progress in items:
    url = data.get(title, {}).get("url")
    if not url:
        url = find_mangakakalot_series(title)
        # small pause to be polite
        time.sleep(1.2)
    entry = data.get(title, {})
    entry.setdefault("selector_link", "a[href*='/chapter-']")
    entry.setdefault("selector_img", "img")
    entry.setdefault("img_attrib", "src")
    entry.setdefault("start_at", 0)
    if url:
        entry["url"] = url
        added.append((title, url, max(1, progress - 10)))
    else:
        not_found.append(title)
    data[title] = entry

save_json("mangas.json", data)

print("\n=== Ready to start (restart from MAL_progress - 10) ===")
for title, url, restart_ch in added:
    print(f"- {title}: {url}  | restart_at_chapter ≈ {restart_ch}")

if not_found:
    print("\n=== Could not auto-find on Mangakakalot (needs manual or fallback) ===")
    for t in not_found:
        print("-", t)
