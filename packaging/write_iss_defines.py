"""Escribe packaging/build/defines.iss con el nombre y la versión de branding.py (para Inno Setup)."""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from rkbx_practice.branding import APP_ID, APP_NAME, APP_PUBLISHER, APP_VERSION  # noqa: E402

out = ROOT / "packaging" / "build" / "defines.iss"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(
    f'#define AppName "{APP_NAME}"\n#define AppId "{APP_ID}"\n'
    f'#define AppVersion "{APP_VERSION}"\n#define AppPublisher "{APP_PUBLISHER}"\n',
    encoding="utf-8-sig")
print(out)
