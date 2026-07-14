# Run with: python build.py
"""One-command build: PyInstaller -> (optional) Inno Setup installer.

Steps:
  1. Run PyInstaller against oilwatch.spec -> dist\\OilWatch\\OilWatch.exe (one folder).
  2. If Inno Setup's compiler (ISCC.exe) is found, compile installer.iss ->
     dist\\OilWatch-Setup-<version>.exe. If ISCC isn't installed, print where to get
     it and stop after the PyInstaller build (the unpacked app in dist\\OilWatch still runs).

Inno Setup (free): https://jrsoftware.org/isdl.php  (install, then ISCC.exe lives at
C:\\Program Files (x86)\\Inno Setup 6\\ISCC.exe).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "1.0.0"

ISCC_CANDIDATES = [
    r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    r"C:\Program Files\Inno Setup 6\ISCC.exe",
]


def run(cmd, **kw):
    print(">", " ".join(cmd))
    return subprocess.run(cmd, check=True, **kw)


def main():
    os.chdir(HERE)

    # 1) PyInstaller
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "oilwatch.spec"])
    exe = os.path.join(HERE, "dist", "OilWatch", "OilWatch.exe")
    if not os.path.exists(exe):
        print("ERROR: PyInstaller did not produce dist\\OilWatch\\OilWatch.exe")
        return 1
    print(f"\nPyInstaller OK -> {exe}")

    # 2) Inno Setup (optional)
    iscc = next((p for p in ISCC_CANDIDATES if os.path.exists(p)), shutil.which("ISCC"))
    if not iscc:
        print("\nInno Setup (ISCC.exe) not found - skipping installer build.")
        print("Install Inno Setup (free): https://jrsoftware.org/isdl.php, then re-run.")
        print(f"The unpacked app still runs: {exe}")
        return 0
    run([iscc, f"/DMyAppVersion={VERSION}", "installer.iss"])
    out = os.path.join(HERE, "dist", f"OilWatch-Setup-{VERSION}.exe")
    print(f"\nInstaller built -> {out}" if os.path.exists(out)
          else "\nInno Setup ran; check the dist\\ folder for the installer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
