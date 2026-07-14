# OilWatch — downloadable Windows desktop app

A free Boulder Aviation pilot tool: it reads your ForeFlight logbook, tracks your
aircraft's 50-hour oil change, and notifies you (Windows pop-up and/or email) on a
schedule. Runs locally — every pilot's credentials stay on their own PC (Windows
Credential Manager), never transmitted.

This is the packaged, multi-pilot version of the personal `OilWatch` engine in
`C:\Users\jimka\Documents\OilWatch\`. The proven parsing/tier/login/email modules
are reused unchanged; this project adds the GUI, config, scheduling, and installer.

## Files
| File | Purpose |
|------|---------|
| `main.py` | Entry point. No args → GUI; `--run` → headless scheduled run; `--setup` → wizard. |
| `engine.py` | `check_oil(settings, send=...) → result dict`. Wraps parser/oil/alert/foreflight_web. |
| `ui.py` | Tkinter main window + 4-step setup wizard. |
| `tray.py` | Optional system-tray launcher (`python tray.py`). |
| `config.py` | settings.json (in %APPDATA%\OilWatch) + secrets in Windows Credential Manager. |
| `scheduler.py` | Registers/removes the per-user "OilWatch" scheduled task via schtasks. |
| `notify.py` | Windows desktop notification (plyer). |
| `parser.py` / `oil.py` / `alert.py` / `foreflight_web.py` / `inbox.py` | Reused engine (see personal OilWatch). |
| `oilwatch.spec` / `build.py` / `installer.iss` | PyInstaller + Inno Setup packaging. |
| `test_oil.py` / `test_engine.py` | Unit + engine acceptance tests. |

## Develop / run from source
```powershell
cd C:\Users\jimka\Documents\OilWatch-App
python -m pip install -r requirements.txt
python -m playwright install chromium
python main.py            # GUI
python main.py --run      # headless run (what the scheduled task calls)
python -m unittest test_oil test_engine
```

## Build the installer
```powershell
python build.py
```
Runs PyInstaller (→ `dist\OilWatch\OilWatch.exe`) then, if Inno Setup's `ISCC.exe`
is installed, compiles `installer.iss` → `dist\OilWatch-Setup-<version>.exe`.
Inno Setup (free): https://jrsoftware.org/isdl.php

## Distribute
Upload `OilWatch-Setup-<version>.exe` to GitHub Releases (jim0425) and link a
"Download for Windows" button next to the Kneeboard tool / on bolderaviation.com.
Unsigned builds trigger SmartScreen — see INSTALL.md for the "Run anyway" note, or
add code signing.

## Privacy / safety
- ForeFlight login is **read-only** (exports the logbook; never files, pays, or
  changes anything).
- Credentials live only in the local OS keyring; nothing is uploaded or phoned home.
- If a ForeFlight login fails, the engine falls back to the last emailed export
  (Graph) when configured.
