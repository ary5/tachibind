import json
from pathlib import Path
import PySimpleGUI as sg
from tachibind import per_chapter_dl as P

APP_TITLE = "TachiBind (GUI)"

def load_titles(cfg_path: Path):
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        titles = sorted(cfg.keys())
        return cfg, titles, None
    except Exception as e:
        return None, [], f"Failed to read {cfg_path}: {e}"

def run_one(title: str, count: int, clean: bool, cfg):
    if title not in cfg:
        raise SystemExit(f"Title not found in config: {title}")
    entry = cfg[title]
    P.per_title(title, entry, limit=count, clean_images=clean)

def main():
    default_cfg = Path("mangas.json")

    # initial titles (if file exists)
    cfg, titles, err = load_titles(default_cfg) if default_cfg.exists() else (None, [], None)

    layout = [
        [sg.Text("Config (mangas.json)"),
         sg.Input(str(default_cfg if default_cfg.exists() else ""), key="-CFG-", expand_x=True, enable_events=True),
         sg.FileBrowse(file_types=(("JSON", "*.json"),))],
        [sg.Text("Title"), sg.Combo(values=titles, key="-TITLE-", size=(40,1), enable_events=True, readonly=False)],
        [sg.Text("Count"), sg.Input("1", key="-COUNT-", size=(6,1))],
        [sg.Checkbox("Clean images after PDF save", key="-CLEAN-", default=False)],
        [sg.Button("Fetch"), sg.Button("Quit")],
        [sg.Multiline(size=(90,15), key="-LOG-", autoscroll=True, disabled=True)]
    ]

    win = sg.Window(APP_TITLE, layout, finalize=True)

    if err:
        win["-LOG-"].update(value=f"{err}\n")

    while True:
        ev, vals = win.read()
        if ev in (sg.WIN_CLOSED, "Quit"):
            break

        if ev == "-CFG-":
            path = Path(vals["-CFG-"])
            if path.exists():
                cfg, titles, err = load_titles(path)
                if err:
                    win["-LOG-"].update(value=f"{err}\n", append=True)
                else:
                    win["-TITLE-"].update(values=titles)

        if ev == "Fetch":
            cfg_path = Path(vals["-CFG-"]).expanduser()
            title    = (vals.get("-TITLE-") or "").strip()
            count_s  = (vals.get("-COUNT-") or "1").strip()
            clean    = bool(vals.get("-CLEAN-"))

            if not cfg_path.exists():
                sg.popup_error(f"Config not found: {cfg_path}")
                continue
            if not title:
                sg.popup_error("Please enter/select a title.")
                continue
            try:
                count = int(count_s)
                if count <= 0:
                    raise ValueError
            except ValueError:
                sg.popup_error("Count must be a positive integer.")
                continue

            cfg, _, err = load_titles(cfg_path)
            if err:
                sg.popup_error(err)
                continue

            win["-LOG-"].update(value=f"[{title}] starting… (count={count}, clean={clean})\n", append=True)
            win.refresh()
            try:
                run_one(title, count, clean, cfg)
                win["-LOG-"].update(value=f"[{title}] done.\n", append=True)
                sg.popup_ok("Finished!")
            except SystemExit as e:
                win["-LOG-"].update(value=f"ERROR: {e}\n", append=True)
                sg.popup_error(str(e))
            except Exception as e:
                win["-LOG-"].update(value=f"ERROR: {e}\n", append=True)
                sg.popup_error(f"Unexpected error: {e}")

    win.close()

if __name__ == "__main__":
    main()
