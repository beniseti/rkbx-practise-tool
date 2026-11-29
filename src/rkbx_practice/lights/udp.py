"""Envío de comandos por UDP al ESP32 (y al simulador). Sin esperar respuesta; nunca bloquea.

El ESP32 puede estar en la Wi-Fi de casa o en su propia Wi-Fi (192.168.4.1), así que
`lights.esp32_ip` admite una lista de direcciones y nombres (``rkbx-luces.local``, mDNS). Los
nombres se resuelven en segundo plano (nunca en el bucle en vivo) y se vuelven a resolver cada
`RESOLVE_EVERY_S` por si cambia la red. Se envía a todas las direcciones distintas resueltas.

Placas encontradas solas («Buscar placas», `discovery.py`): `id:a1b2c3` = la placa con ese
identificador, esté en la IP que esté; `auto` = la única placa que responda (si hay una sola).

Si una placa no aparece (la búsqueda no obtiene respuesta: cortafuegos, red…), los efectos se envían
también por difusión a toda la red (`broadcast_fallback`), así le llegan igualmente (visto en real:
con el firmware nuevo la placa ya no se llama rkbx-luces.local y la tira no cambiaba).

Varias placas: `groups` = una lista de direcciones por placa. Los efectos van a todas; el montaje
(`layout`) se envía a cada placa por separado con `send(cmd, group=i)`, y `group="extra"` envía solo
a los destinos añadidos (el simulador).
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import threading
import time

from .commands import LightCommand

log = logging.getLogger(__name__)

RESOLVE_EVERY_S = 30.0


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _resolve(host: str, port: int) -> str | None:
    try:
        info = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
        return info[0][4][0] if info else None
    except OSError:
        return None


def _special(h: str) -> bool:
    return h == "auto" or h.startswith("id:")


def _is_name(h: str) -> bool:
    return not _is_ip(h)


def _as_list(host) -> list[str]:
    return [host] if isinstance(host, str) else [str(h) for h in (host or [])]


class UdpSender:
    def __init__(self, host: str | list[str], port: int, *, resolver=_resolve, background: bool = True,
                 groups: list | None = None, discoverer=None, broadcast_fallback: bool = True,
                 broadcasts=None):
        self.port = int(port)
        self._resolver = resolver
        if discoverer is None:
            from .discovery import discover as discoverer
        self._discoverer = discoverer
        self.found: list = []          # placas que respondieron en la última búsqueda
        self._resolved: dict[str, str | None] = {}
        self._extra: list[tuple[str, int]] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setblocking(False)
        try:
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            pass
        self.broadcast_fallback = broadcast_fallback
        if broadcasts is None:
            from .discovery import broadcast_addresses as broadcasts
        self._broadcasts_fn = broadcasts
        self._broadcasts: list[str] | None = None
        self.sent = 0
        self.errors = 0
        self._background = background
        self._resolving = False
        self.set_groups(groups if groups else [_as_list(host)])

    def set_groups(self, groups: list) -> None:
        """Direcciones de cada placa (lista de listas). Los nombres nuevos se resuelven aparte."""
        groups = [[h for h in _as_list(g) if h] for g in groups]
        hosts: list[str] = []
        for g in groups:
            hosts += [h for h in g if h not in hosts]
        with self._lock:
            self.groups = groups
            self.hosts = hosts
            for h in hosts:
                self._resolved.setdefault(h, h if _is_ip(h) else None)
        if any(not _is_ip(h) for h in hosts):
            if not self._background:
                self.resolve_now()
            elif self._resolving:
                self._wake.set()                  # placa nueva: buscarla ya, sin esperar 30 s
            else:
                self._resolving = True
                threading.Thread(target=self._resolve_loop, args=(None,), daemon=True,
                                 name="lights-resolve").start()

    # -- resolución --------------------------------------------------------
    def resolve_now(self) -> None:
        hosts = list(self.hosts)
        if any(_special(h) for h in hosts):            # placas por identificador: preguntar en la red
            try:
                self.found = list(self._discoverer(self.port))
            except Exception:  # noqa: BLE001 - la búsqueda nunca para el envío
                log.exception("No se pudo buscar placas")
        for h in hosts:
            if not _is_ip(h):
                if h == "auto":
                    ip = self.found[0].ip if len(self.found) == 1 else None
                elif h.startswith("id:"):
                    ip = next((b.ip for b in self.found if b.id == h[3:].lower()), None)
                else:
                    ip = self._resolver(h, self.port)
                with self._lock:
                    if ip != self._resolved.get(h):
                        log.info("Luces: %s → %s", h, ip or "no encontrado")
                    self._resolved[h] = ip

    def _resolve_loop(self, _names=None) -> None:
        while not self._stop.is_set():
            self.resolve_now()
            self._broadcasts = None               # la red puede haber cambiado
            self._wake.wait(RESOLVE_EVERY_S)
            self._wake.clear()

    # -- destinos ----------------------------------------------------------
    @property
    def targets(self) -> list[tuple[str, int]]:
        """Direcciones a las que se envía ahora mismo (sin repetidas)."""
        return self.targets_for(None)

    def _group_found(self, g: list[str]) -> bool:
        """¿Se sabe dónde está esta placa? Con identificador o nombre, solo si se ha encontrado
        (una IP fija de reserva como 192.168.4.1 no cuenta); si solo tiene IPs, sí."""
        named = [h for h in g if not _is_ip(h)]
        if named:
            return any(self._resolved.get(h) for h in named)
        return bool(g)

    def missing_boards(self) -> list[int]:
        with self._lock:
            return [i for i, g in enumerate(self.groups) if not self._group_found(g)]

    def broadcast_targets(self) -> list[tuple[str, int]]:
        if self._broadcasts is None:
            try:
                self._broadcasts = list(self._broadcasts_fn())
            except Exception:  # noqa: BLE001
                self._broadcasts = ["255.255.255.255"]
        return [(b, self.port) for b in self._broadcasts]

    def targets_for(self, group=None) -> list[tuple[str, int]]:
        """Destinos de una placa (`group` = índice), solo los añadidos ("extra"), solo las placas
        ("boards", sin el simulador) o todos (None)."""
        out: list[tuple[str, int]] = []
        with self._lock:
            if group != "extra":
                hosts = (self.hosts if group in (None, "boards")
                         else (self.groups[group] if 0 <= group < len(self.groups) else []))
                for h in hosts:
                    ip = self._resolved.get(h)
                    if ip and (ip, self.port) not in out:
                        out.append((ip, self.port))
                # placa no encontrada: difusión a toda la red (el montaje de una placa concreta
                # solo si es la única, para no mandárselo a las demás)
                if self.broadcast_fallback and self.groups:
                    if group in (None, "boards"):
                        lost = any(not self._group_found(g) for g in self.groups)
                    else:
                        lost = (len(self.groups) == 1 and 0 <= group < len(self.groups)
                                and not self._group_found(self.groups[group]))
                    if lost:
                        for t in self.broadcast_targets():
                            if t not in out:
                                out.append(t)
            if group is None or group == "extra":
                for t in self._extra:
                    if t not in out:
                        out.append(t)
        return out

    @property
    def address(self) -> tuple[str, int]:
        t = self.targets
        return t[0] if t else (self.hosts[0] if self.hosts else "", self.port)

    def describe(self) -> str:
        """Texto para la ventana: «rkbx-luces.local=192.168.1.50:4210, 192.168.4.1:4210»
        (con varias placas, separadas por « | »)."""
        groups = []
        with self._lock:
            for g in self.groups:
                parts = []
                for h in g:
                    ip = self._resolved.get(h)
                    if _is_ip(h):
                        parts.append(f"{h}:{self.port}")
                    else:
                        parts.append(f"{h}={ip}:{self.port}" if ip else f"{h} (buscando…)")
                groups.append(", ".join(parts))
            extra = ", ".join(f"{h}:{p}" for h, p in self._extra)
        text = " | ".join(g for g in groups if g)
        if self.broadcast_fallback and self.missing_boards():
            text += (" | " if text else "") + "placa no encontrada: difusión a toda la red"
        return f"{text}, {extra}" if text and extra else (text or extra)

    def add_target(self, host: str, port: int) -> None:
        with self._lock:
            if (host, int(port)) not in self._extra:
                self._extra.append((host, int(port)))

    def remove_target(self, host: str, port: int) -> None:
        with self._lock:
            if (host, int(port)) in self._extra:
                self._extra.remove((host, int(port)))

    # -- envío -------------------------------------------------------------
    def send(self, cmd: LightCommand, group=None) -> bool:
        """True si llegó a salir hacia al menos un destino. `group`: solo esa placa (índice) o
        solo los destinos añadidos ("extra"); None = todos."""
        data = cmd.to_json()
        ok = False
        for addr in self.targets_for(group):
            try:
                self._sock.sendto(data, addr)
                ok = True
            except OSError as exc:   # sin Wi-Fi del ESP32, red caída…: se avisa y se sigue
                self.errors += 1
                if self.errors in (1, 10) or self.errors % 100 == 0:
                    log.warning("No se pudo enviar a %s:%s (%s)", *addr, exc)
        if ok:
            self.sent += 1
        return ok

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        self._sock.close()
