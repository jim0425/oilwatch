# oilwatch.spec - PyInstaller build spec for OilWatch (one-folder, windowed).
# Build with:  pyinstaller oilwatch.spec      (or run: python build.py)
#
# One-folder (not one-file) because Playwright + its browser launcher behave better
# unpacked, and first-run "playwright install chromium" needs a writable browsers dir.
# Windowed (console=False) so double-clicking shows no terminal.

from PyInstaller.utils.hooks import collect_all

block_cipher = None

# Bundle the full data/binaries/submodules of packages that load things dynamically.
datas, binaries, hiddenimports = [], [], []
for pkg in ("playwright", "keyring", "plyer", "pystray"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h

datas += [('sample_foreflight_export.csv', '.')]
hiddenimports += [
    'plyer.platforms.win.notification',   # plyer loads its backend dynamically
    'keyring.backends.Windows',           # keyring's Windows backend
    'win32timezone',                      # pulled by keyring/pywin32 at runtime
]

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='OilWatch',
    console=False,                 # windowed app, no terminal
    icon='assets/oilwatch.ico' if __import__('os').path.exists('assets/oilwatch.ico') else None,
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name='OilWatch')
