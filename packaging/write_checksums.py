"""Escribe <instalador>.sha256.txt junto a cada .exe de packaging/Output (formato de sha256sum).

Se publica al lado del instalador para que quien lo descargue compruebe que no se ha alterado:
PowerShell → Get-FileHash .\\MixReplay-Setup-1.0.0.exe -Algorithm SHA256"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main(out_dir: str = str(Path(__file__).parent / "Output")) -> int:
    exes = sorted(Path(out_dir).glob("*.exe"))
    if not exes:
        print(f"No hay instaladores en {out_dir}")
        return 1
    for exe in exes:
        line = f"{sha256(exe)}  {exe.name}\n"
        exe.with_name(exe.name + ".sha256.txt").write_text(line, encoding="ascii", newline="\n")
        print("SHA-256", line, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
