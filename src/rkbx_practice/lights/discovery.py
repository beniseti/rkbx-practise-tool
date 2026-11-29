"""«Buscar placas»: encuentra las placas ESP32 de luces que hay en la red.

Pedido del usuario: con varias placas, un nombre fijo en la red solo valdría para una. Todas llevan
el mismo firmware y cada una tiene su identificador (últimos 3 bytes de la MAC, p. ej. «a1b2c3»).
La app envía `{"fx":"hello"}` por difusión (broadcast) al puerto de las luces y cada placa responde
con su identificador, nombre (`rkbx-luces-a1b2c3.local`), IP y montaje. Solo biblioteca estándar.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import time
from dataclasses import dataclass

HELLO = b'{"fx":"hello"}'


@dataclass(frozen=True)
class BoardInfo:
    id: str
    ip: str
    host: str = ""
    strips: int = 0
    zones: int = 0
    access_point: bool = False      # la placa ha creado su propia Wi-Fi
    net: str = ""                   # «home» (Wi-Fi de casa), «master» (crea RKBX-LUCES) o «client» (unida a la maestra)

    def describe(self) -> str:
        return f"{self.id} · {self.ip} · {self.strips} tiras"


def parse_reply(data: bytes, sender_ip: str) -> BoardInfo | None:
    try:
        msg = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(msg, dict) or msg.get("rkbx") != "luces" or not msg.get("id"):
        return None
    ip = str(msg.get("ip") or sender_ip)
    if ip in ("0.0.0.0", ""):
        ip = sender_ip
    return BoardInfo(str(msg["id"]).lower(), ip, str(msg.get("host") or ""), int(msg.get("strips") or 0),
                     int(msg.get("zones") or 0), bool(msg.get("ap")), str(msg.get("net") or ""))


def broadcast_addresses() -> list[str]:
    """Difusión general, la de la Wi-Fi propia del ESP32 y la de cada red local (/24)."""
    out = ["255.255.255.255", "192.168.4.255"]
    ips: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))        # no envía nada: solo elige la interfaz de salida
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    for ip in ips:
        if ip.startswith("127."):
            continue
        try:
            net = ipaddress.ip_network(f"{ip}/24", strict=False)
        except ValueError:
            continue
        b = str(net.broadcast_address)
        if b not in out:
            out.append(b)
    return out


def discover(port: int, timeout: float = 1.0, targets: list[str] | None = None) -> list[BoardInfo]:
    """Pregunta en la red y devuelve las placas que responden (sin repetir), por identificador."""
    found: dict[str, BoardInfo] = {}
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return []
    with sock:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("", 0))
        except OSError:
            return []
        for addr in targets or broadcast_addresses():
            try:
                sock.sendto(HELLO, (addr, int(port)))
            except OSError:
                continue                              # red sin difusión: se prueba con las demás
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                break
            sock.settimeout(left)
            try:
                data, (ip, _p) = sock.recvfrom(2048)
            except (socket.timeout, OSError):
                break
            info = parse_reply(data, ip)
            if info and info.id not in found:
                found[info.id] = info
    return sorted(found.values(), key=lambda b: b.id)


def send_to(ip: str, port: int, data: bytes) -> bool:
    """Envía un comando a una placa concreta (p. ej. para que parpadee y saber cuál es)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(data, (ip, int(port)))
        return True
    except OSError:
        return False
