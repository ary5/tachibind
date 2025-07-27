#!/usr/bin/env python3
import argparse, json, os, shutil, sys
from pathlib import Path

def load_json(path: Path):
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        print(f"[ERROR] {path} is not valid JSON: {e}")
        sys.exit(1)

def save_json(path: Path, data: dict, backup: bool):
    if backup and path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
        print(f"[backup] {path.name}.bak created")
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")

def merge_entry(base: dict, new: dict, overwrite: bool):
    """
    Merge fields from new into base.
    If overwrite=False, keep existing values and only fill missing fields.
    If overwrite=True, new fields win.
    """
    if overwrite:
        # Python 3.9+ dict merge/update operators
        # base |= new would mutate; we want field-wise control to preserve unknown keys
        for k, v in new.items():
            base[k] = v
    else:
        for k, v in new.items():
            if k not in base:
                base[k] = v
    return base

def main():
    ap = argparse.ArgumentParser(description="Merge new manga entries into mangas.json")
    ap.add_argument("--new", required=True, help="Path to JSON file containing new entries (object of title -> entry)")
    ap.add_argument("--file", default="mangas.json", help="Path to existing mangas.json (default: mangas.json)")
    ap.add_argument("--overwrite", action="store_true", help="If set, overwrite existing fields for matching titles")
    ap.add_argument("--dry-run", action="store_true", help="Show result without writing files")
    args = ap.parse_args()

    target = Path(args.file)
    incoming = Path(args.new)

    base = load_json(target)
    added = load_json(incoming)

    if not isinstance(base, dict) or not isinstance(added, dict):
        print("[ERROR] Both JSON files must be objects (title -> entry).")
        sys.exit(1)

    # Normalize and merge per title
    changed = 0
    for title, new_entry in added.items():
        if not isinstance(new_entry, dict):
            print(f"[WARN] Skipping {title}: entry is not an object")
            continue
        current = base.get(title, {})
        if not isinstance(current, dict):
            current = {}
        merged = merge_entry(current, new_entry, overwrite=args.overwrite)

        # Ensure required keys exist (keep your downloader happy)
        merged.setdefault("selector_link", "a[href*='/chapter-']")
        merged.setdefault("selector_img", "img")
        merged.setdefault("img_attrib", "src")
        merged.setdefault("start_at", 0)

        base[title] = merged
        changed += 1

    if args.dry_run:
        print(json.dumps(base, indent=2, ensure_ascii=False))
        return

    save_json(target, dict(sorted(base.items(), key=lambda kv: kv[0].lower())), backup=True)
    print(f"[done] Merged {changed} entr{'y' if changed==1 else 'ies'} into {target}")

if __name__ == "__main__":
    main()
