"""Controladoras DJ conectadas al PC (pedido del usuario: «la controladora se podrá obtener en los dispositivos
del PC»).

En Windows se pregunta a PowerShell por los dispositivos presentes (`Get-PnpDevice -PresentOnly`) y se quedan
los que parecen una controladora DJ por su nombre. Sin dependencias nuevas. En otros sistemas, o si
PowerShell falla, se devuelve ``None`` (= no se sabe): quien lo use no debe bloquear al usuario por eso."""
from __future__ import annotations

import re
import subprocess
import sys

# Marcas y modelos de controladoras y mesas DJ (nombre del dispositivo en Windows)
DJ_PATTERN = re.compile(
    r"\b(DDJ|XDJ|DJM|CDJ|Opus|Pioneer\s*DJ|AlphaTheta|Numark|Mixtrack|Party\s*Mix|Hercules|Inpulse|DJControl|"
    r"Traktor|Kontrol\s*S\d|Denon\s*DJ|Prime\s*\d|MC\d{4}|SC\d{4}|Rane|Reloop|Mixon|Roland\s*DJ|DJ-\d{3})",
    re.I)

# Para el desplegable de la primera vez (la detectada se pone arriba)
COMMON_CONTROLLERS = [
    "Pioneer DJ DDJ-FLX4", "Pioneer DJ DDJ-400", "Pioneer DJ DDJ-FLX6", "Pioneer DJ DDJ-FLX10",
    "Pioneer DJ DDJ-REV1", "Pioneer DJ DDJ-REV7", "Pioneer DJ DDJ-1000", "Pioneer DJ DDJ-SB3",
    "Pioneer DJ XDJ-RX3", "Pioneer DJ XDJ-XZ", "AlphaTheta XDJ-AZ", "Pioneer DJ Opus Quad",
    "CDJ / XDJ + DJM", "Numark", "Hercules", "Otra",
]

_PS = ("Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | "
       "Where-Object { $_.Class -in 'MEDIA','AudioEndpoint','USB','HIDClass','SoftwareDevice' } | "
       "Select-Object -ExpandProperty FriendlyName")


def _clean(name: str) -> str:
    name = re.sub(r"\s*\((?:\d+-\s*)?[^)]*(?:audio|midi|asio|usb)[^)]*\)\s*$", "", name, flags=re.I)
    name = re.sub(r"^(?:Altavoces|Speakers|Micrófono|Microphone|Line|Línea)\s*\((.+)\)$", r"\1", name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip(" -")


def controllers_from_names(names) -> list[str]:
    """Nombres de dispositivos → controladoras DJ (sin repetidos, en orden)."""
    out: list[str] = []
    for raw in names:
        raw = (raw or "").strip()
        if raw and DJ_PATTERN.search(raw):
            name = _clean(raw)
            if name and name.lower() not in {x.lower() for x in out}:
                out.append(name)
    return out


def detect_controllers(timeout: float = 6.0, runner=None) -> list[str] | None:
    """Controladoras conectadas; ``[]`` si no hay ninguna; ``None`` si no se puede saber (no es Windows…)."""
    if runner is None:
        if sys.platform != "win32":
            return None

        def runner():
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS],
                                 capture_output=True, text=True, timeout=timeout, creationflags=flags)
            if res.returncode != 0 and not res.stdout:
                raise OSError(res.stderr.strip() or "PowerShell")
            return res.stdout.splitlines()
    try:
        return controllers_from_names(runner())
    except Exception:  # noqa: BLE001 - sin PowerShell o sin permisos: no se sabe
        return None
