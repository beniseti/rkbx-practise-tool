"""Órdenes de luces: ``python -m rkbx_practice lights …`` (las añade el complemento)."""

from __future__ import annotations

import argparse
import time

from rkbx_practice.cli import _find, _load, _out
from rkbx_practice.library.memory_library import InMemoryLibrary
from rkbx_practice.library.models import Track


def _find_track(lib: InMemoryLibrary, text: str) -> Track:
    t = lib.track(text)
    if t is not None:
        return t
    low = text.lower()
    matches = [t for t in lib.all_tracks() if low in t.display.lower()]
    if not matches:
        raise SystemExit(f"No se encuentra ningún tema con «{text}»")
    if len(matches) > 1:
        _out(f"Varios temas coinciden; uso el primero: {matches[0].display} [id {matches[0].id}]")
    return matches[0]


def cmd_lights_show(cfg, args) -> int:
    from rkbx_practice.app import PracticeController
    lib = _load(cfg, args)
    ctl = PracticeController(cfg, lib)
    track = _find_track(lib, args.track)
    mgr = ctl.lights
    if args.regenerate:
        show = mgr.regenerate(track)        # conserva los eventos a mano
        if show is not None:
            mgr.save(show)
    else:
        show = mgr.load_or_generate(track)
    if show is None:
        raise SystemExit("No hay análisis de Rekordbox para este tema (¿está analizado?)")
    analysis = mgr.analyze(track)
    _out(f"{track.display}  [{mgr.store.path(track.id)}]")
    if analysis is not None:
        _out(f"Análisis: {len(analysis.phrases)} frases de Rekordbox · forma de onda: "
             f"{analysis.source or 'no encontrada'}")
        _out("Estructura:")
        for sec in analysis.sections:
            t0 = analysis.beat_time(sec.start) or 0.0
            _out(f"  {analysis.bar_beat(sec.start):>7}  {int(t0 // 60)}:{t0 % 60:05.2f}  "
                 f"{sec.name_es:<22} graves {sec.low:4.2f}  medios {sec.mid:4.2f}  agudos {sec.high:4.2f}  "
                 f"subida {sec.trend:+.2f}")
        if analysis.minidrops:
            _out("Minidrops (apagón + cambio de efecto):")
            for md in analysis.minidrops:
                t1 = analysis.beat_time(md.returns) or 0.0
                _out(f"  hueco desde {analysis.bar_beat(md.dip_start)} · vuelve en "
                     f"{analysis.bar_beat(md.returns)} ({int(t1 // 60)}:{t1 % 60:05.2f})")
        if analysis.hits:
            _out("Golpes sueltos (apagón → destello):")
            for h in analysis.hits:
                t2 = analysis.beat_time(h.beat) or 0.0
                _out(f"  {analysis.bar_beat(h.beat):>7}  {int(t2 // 60)}:{t2 % 60:05.2f}  "
                     f"destaca ×{h.strength:.1f} sobre el fondo")
        _out("Eventos:")
    for e in show.sorted_events():
        when = ""
        if analysis is not None:
            t = analysis.beat_time(e.beat)
            when = f"{analysis.bar_beat(e.beat):>7}  {int(t // 60)}:{t % 60:05.2f}" if t is not None else ""
        from .commands import format_params
        fx = f"{e.fx} {format_params(e.params)}" if e.fx else "(sin efecto)"
        _out(f"  beat {e.beat:>5}  {when}  {e.label:<16} {fx}")
    return 0


def cmd_lights_regenerate(cfg, args) -> int:
    """Rehace los archivos de efectos con el análisis y las reglas actuales."""
    from rkbx_practice.app import PracticeController
    lib = _load(cfg, args)
    ctl = PracticeController(cfg, lib)
    mgr = ctl.lights
    if args.playlist:
        tracks = lib.tracks_of(_find(lib, args.playlist).id)
    elif args.only_existing:
        ids = {p.stem for p in mgr.store.dir.glob("*.json")}
        tracks = [t for t in lib.all_tracks() if t.id in ids]
    else:
        tracks = [t for t in lib.all_tracks() if t.analysis_path]
    done = kept = failed = 0
    for i, t in enumerate(tracks, 1):
        old = mgr.store.load(t.id)
        if old is not None:
            mgr.store.backup(old)
        if old is not None and old.manual_events:
            kept += 1
        show = mgr.regenerate(t, old=old)   # los eventos a mano nunca se borran al regenerar
        if show is None:
            failed += 1
            continue
        mgr.save(show)
        done += 1
        if i % 25 == 0 or i == len(tracks):
            _out(f"  {i}/{len(tracks)}…")
    _out(f"Regenerados: {done} (en {kept} se han conservado los eventos a mano) · "
         f"sin análisis de Rekordbox: {failed}")
    return 0


def cmd_lights_hits(cfg, args) -> int:
    """Golpes sueltos de un tema: mide los marcados a mano (destellos hechos a mano o --beats) y,
    con --learn, ajusta la detección para que los encuentre (pedido del usuario: «hay 4, mira mis
    puntos manuales y busca»)."""
    from rkbx_practice.app import PracticeController
    from rkbx_practice.config import save_value
    from .structure import detect_hits, hit_checks, hit_metrics, hit_params, is_learnable, learn_hit_params
    lib = _load(cfg, args)
    ctl = PracticeController(cfg, lib)
    mgr = ctl.lights

    def marked_in(show) -> list[int]:
        return sorted({e.beat for e in (show.manual_events if show else []) if e.fx in ("flash", "strobe")})

    # Visto por el usuario («pone que no hay destellos a mano»): con varios temas que coinciden
    # (p. ej. importado dos veces) se usa el que tiene destellos a mano; si el archivo actual no los
    # tiene, se miran las copias de antes de regenerar.
    track = lib.track(args.track)
    matches = [track] if track else [t for t in lib.all_tracks() if args.track.lower() in t.display.lower()]
    if not matches:
        raise SystemExit(f"No se encuentra ningún tema con «{args.track}»")
    track = next((t for t in matches if marked_in(mgr.store.load(t.id))), matches[0])
    if len(matches) > 1:
        _out("Varios temas coinciden: " + " · ".join(f"{t.display} [id {t.id}]" for t in matches))
    _out(f"Tema: {track.display} [id {track.id}] · archivo de efectos: {mgr.store.path(track.id)}")
    analysis = mgr.analyze(track)
    if analysis is None:
        raise SystemExit("No hay análisis de Rekordbox para este tema (¿está analizado?)")
    if not analysis.beat_peak:
        raise SystemExit("El análisis no tiene forma de onda (PWV7/PWV5): no se pueden buscar golpes")
    if args.beats:
        marked = []
        for text in args.beats.split(","):
            b = analysis.parse_position(text)
            if b is None:
                raise SystemExit(f"Posición no válida: {text!r} (usa compás.tiempo, p. ej. 93.2, o 2:31)")
            marked.append(b)
    else:
        show = mgr.store.load(track.id)
        marked = marked_in(show)
        if not marked:
            for old in reversed(mgr.store.backups(track.id)):
                marked = marked_in(old) or sorted(
                    {e.beat for e in old.events if e.fx in ("flash", "strobe") and e.label != "Golpe"})
                if marked:
                    _out(f"(destellos tomados de la copia de antes de regenerar, formato v{old.format_version})")
                    break
        if not marked and show is not None:
            flashes = [e for e in show.sorted_events() if e.fx in ("flash", "strobe")]
            by_src: dict[str, int] = {}
            for e in show.events:
                by_src[e.source] = by_src.get(e.source, 0) + 1
            _out(f"El archivo tiene {len(show.events)} efectos (" + ", ".join(f"{k}: {v}" for k, v in by_src.items())
                 + ") y ninguno es un destello hecho a mano (✋).")
            if flashes:
                _out("Destellos que hay (no marcados como hechos a mano): "
                     + ", ".join(f"{analysis.bar_beat(e.beat)} ({e.label})" for e in flashes))
    params = hit_params(cfg.lights.hit_detection)
    names = {"role": "parte sin bombo", "min_peak": "fuerte", "over_peaks": "destaca sobre los picos",
             "over_floor": "destaca sobre el fondo", "short": "seco"}
    # El golpe puede estar un beat antes o después del punto marcado: se toma el más destacado.
    snapped = []
    for b in marked:
        best = max((x for x in (b - 1, b, b + 1) if hit_metrics(analysis, x)),
                   key=lambda x: hit_metrics(analysis, x)["over_peaks"], default=b)
        snapped.append(best)
    if marked:
        _out(f"Golpes marcados a mano: {len(marked)}")
        for b, s in zip(marked, snapped):
            m = hit_metrics(analysis, s)
            if m is None:
                continue
            ok = hit_checks(m, params)
            fails = [names[k] for k, v in ok.items() if not v]
            moved = f" (el pico está en {analysis.bar_beat(s)})" if s != b else ""
            _out(f"  {analysis.bar_beat(b):>7}{moved}  {m['role'] or '—':<9} pico {m['peak']:.2f} · "
                 f"×{m['over_peaks']:.2f} sobre los picos · ×{m['over_floor']:.2f} sobre el fondo · "
                 f"×{m['over_section']:.2f} sobre su sección · "
                 f"dura {m['short']:.2f}  →  " + ("✓ se detecta" if not fails else "✗ falla: " + ", ".join(fails))
                 + ("" if is_learnable(m) else "  (aquí no veo un golpe en la forma de onda: no se aprende de él)"))
    else:
        _out("No hay destellos hechos a mano en este tema. Indica dónde están los golpes con "
             "--beats, p. ej.: --beats 93.2,97.1,101.1,105.1 (compás.tiempo como en Rekordbox) o 2:31,2:35")
    if args.dump:
        lo_txt, _, hi_txt = args.dump.partition("-")
        b0, b1 = analysis.parse_position(lo_txt), analysis.parse_position(hi_txt or lo_txt)
        if b0 is None or b1 is None:
            raise SystemExit("--dump: usa compases, p. ej. --dump 99-108")
        if not hi_txt or "." not in hi_txt:          # hasta el final de ese compás
            while b1 + 1 <= len(analysis.grid.times) and analysis.grid.beat_numbers[b1] != 1:
                b1 += 1
        bp = analysis.band_peaks
        _out("Beat a beat (✋ = marcado a mano). Picos relativos a lo normal del tema; graves/medios/"
             "agudos, a lo normal de cada banda; «cae» = dónde está el pico dentro del beat:")
        _out("«×picos» y «×fondo» = respecto a los ±8 beats de alrededor; «×secc» = respecto a toda su sección.")
        _out("   pos     pico  graves medios agudos  dura  ×picos ×fondo ×secc  cae")
        for b in range(b0, b1 + 1):
            m = hit_metrics(analysis, b)
            if m is None:
                continue
            band = lambda k: f"{bp[k][b - 1]:6.2f}" if k in bp and b - 1 < len(bp[k]) else "     —"
            at = analysis.peak_at[b - 1] if b - 1 < len(analysis.peak_at) else 0.0
            mark = "✋" if b in marked else "  "
            _out(f"{mark} {analysis.bar_beat(b):>6}  {m['peak']:5.2f} {band('low')} {band('mid')} {band('high')}"
                 f"  {m['short']:4.2f}  {m['over_peaks']:5.2f}  {m['over_floor']:5.2f} {m['over_section']:5.2f}  {at:+.2f}")
    if args.learn:
        if not snapped:
            raise SystemExit("Para aprender hacen falta golpes marcados (a mano en el editor o con --beats)")
        learned = learn_hit_params(analysis, snapped)
        if not learned:
            raise SystemExit("En ninguno de los puntos marcados se ve un golpe en la forma de onda de "
                             "Rekordbox, así que no se ha cambiado nada. Mira si están en el beat del golpe.")
        cfg.lights.hit_detection = learned
        if cfg.source_path is not None:
            save_value(cfg.source_path, ["lights", "hit_detection"], learned)
        params = hit_params(learned)
        _out("Umbrales ajustados a tus golpes (guardados en config.local.json → lights.hit_detection):")
        _out("  " + " · ".join(f"{k}={v}" for k, v in learned.items()))
    found = detect_hits(analysis, params)
    _out(f"Con estos umbrales se detectan {len(found)} golpes en este tema:")
    for h in found:
        t = analysis.beat_time(h.beat) or 0.0
        mark = "  (marcado)" if h.beat in snapped else ""
        _out(f"  {analysis.bar_beat(h.beat):>7}  {int(t // 60)}:{t % 60:05.2f}  ×{h.strength:.1f}{mark}")
    if args.learn:
        _out("Para aplicarlo a los efectos: python -m rkbx_practice lights regenerate "
             "(tus efectos hechos a mano se conservan)")
    return 0


def cmd_lights_send(cfg, args) -> int:
    from .commands import LightCommand, parse_params
    from .udp import UdpSender
    cmd = LightCommand(args.fx, parse_params(" ".join(args.params)))
    from .layout import controllers_from
    if args.simulator:
        tx = UdpSender("127.0.0.1", cfg.lights.simulator_port, background=False)
    else:                                          # a todas las placas; resuelve nombres antes
        from .layout import controller_targets
        groups = controller_targets(controllers_from(cfg.lights.layout, cfg.lights.esp32_ip))
        tx = UdpSender(cfg.lights.esp32_ip, cfg.lights.esp32_port, background=False, groups=groups)
    ok = tx.send(cmd)
    _out(f"{'Enviado' if ok else 'NO enviado'} a {tx.describe()}: {cmd.to_json().decode()}")
    return 0 if ok else 1


def cmd_lights_find(cfg, args) -> int:
    """Diagnóstico: qué placas responden en la red, adónde enviaría la app y prueba de parpadeo."""
    from .commands import LightCommand
    from .discovery import broadcast_addresses, discover, send_to
    from .layout import controller_targets, controllers_from
    from .udp import UdpSender
    lc = cfg.lights
    _out(f"Buscando placas (puerto {lc.esp32_port}) en: {', '.join(broadcast_addresses())}")
    found = discover(lc.esp32_port, timeout=args.timeout)
    if not found:
        _out("  Ninguna placa ha respondido. Comprueba: placa encendida y con el programa nuevo "
             "(en el monitor serie sale «Placa xxxxxx» y su IP), el PC en la misma Wi-Fi, y que el "
             "cortafuegos de Windows deja a Python usar la red (redes privadas y públicas).")
    for b in found:
        net = {"home": "Wi-Fi de casa", "master": "maestra (crea RKBX-LUCES)",
               "client": "unida a la maestra"}.get(b.net, "Wi-Fi propia" if b.access_point else "")
        _out(f"  Placa {b.id}  ·  IP {b.ip}  ·  {b.host}  ·  {b.strips} tiras, {b.zones} zonas  ·  {net}")
    ctls = controllers_from(lc.layout, lc.esp32_ip)
    tx = UdpSender(lc.esp32_ip, lc.esp32_port, background=False, groups=controller_targets(ctls))
    for c, g in zip(ctls, tx.groups):
        _out(f"App · {c.name}: {', '.join(g) or '(sin dirección)'}")
    _out(f"La app enviaría a: {', '.join(f'{h}:{p}' for h, p in tx.targets) or 'ningún sitio'}")
    if tx.missing_boards():
        _out("  (alguna placa no aparece: los efectos se envían por difusión a toda la red)")
    if args.blink:
        cmd = LightCommand("strobe", {"color": "blanco", "hz": 4, "dur_ms": 3000, "zones": "all"})
        for b in found:
            _out(f"Parpadeo → placa {b.id} ({b.ip}): {'enviado' if send_to(b.ip, lc.esp32_port, cmd.to_json()) else 'error'}")
        ok = tx.send(cmd)
        _out(f"Parpadeo por la ruta normal de la app: {'enviado' if ok else 'NO enviado'}")
    tx.close()
    return 0 if found else 1


def cmd_lights_debug(cfg, args) -> int:
    """Lectura en vivo + motor de luces, imprimiendo por qué se envía o no cada efecto."""
    from rkbx_practice.app import PracticeController
    lib = _load(cfg, args)
    ctl = PracticeController(cfg, lib)
    if args.demo:
        ctl.use_demo_source()
    mgr = ctl.lights
    if args.simulator:
        mgr.sender.add_target("127.0.0.1", cfg.lights.simulator_port)
    ctl.set_lights_enabled(True)

    class Listener:
        def on_status(self, s):
            _out(f"[{s.mode.label_es}] Rekordbox {s.version or '?'} — {s.message}")

        def on_snapshot(self, s):
            pass

        def on_events(self, ev):
            pass

    ctl.start_live(Listener())
    targets = ", ".join(f"{h}:{p}" for h, p in mgr.sender.targets)
    _out(f"Enviando a: {targets}. Ctrl+C para salir.")
    last_status, last_sent = None, None
    try:
        while True:
            time.sleep(0.2)
            eng = mgr.engine
            status = eng.status
            for tid, why in mgr.problems.items():
                status += f" | {lib.track(tid).display if lib.track(tid) else tid}: {why}"
            if status != last_status:
                _out(f"  {status}")
                last_status = status
            if eng.last_sent is not None and eng.last_sent != last_sent:
                last_sent = eng.last_sent
                ev = last_sent[0]
                _out(f"  → ENVIADO: {ev.label} → {ev.fx} {ev.params}")
    except KeyboardInterrupt:
        pass
    finally:
        ctl.stop_live()
    return 0


def cmd_lights_simulate(cfg, args) -> int:
    import webbrowser
    from .simulator import LightSimulator
    lc = cfg.lights
    sim = LightSimulator(udp_host=args.host, udp_port=args.udp_port or lc.simulator_port,
                         http_port=args.http_port or lc.simulator_http_port,
                         leds=args.leds or lc.simulator_leds, effects=lc.effects, layout=lc.layout)
    if not args.solo:                                 # los botones de prueba van también a las luces
        from .commands import LightCommand
        from .layout import controller_targets, controllers_from
        from .udp import UdpSender
        tx = UdpSender(lc.esp32_ip, lc.esp32_port,
                       groups=controller_targets(controllers_from(lc.layout, lc.esp32_ip)))

        def forward(cmd: dict) -> bool:
            params = dict(cmd)
            return tx.send(LightCommand(str(params.pop("fx")), params), group="boards")
        sim.forward = forward
    try:
        sim.start()
    except OSError as exc:
        raise SystemExit(f"No se pudo abrir el simulador ({exc}). ¿Ya hay otro en marcha?") from exc
    _out(f"Simulador en {sim.url}  ·  escuchando UDP en {sim.udp_addr[0]}:{sim.udp_addr[1]}")
    _out("Para que la app le envíe los efectos: en config.json, lights.send_to_simulator = true "
         "(o el botón «Simulador» de la ventana). Ctrl+C para salir.")
    if not args.no_browser:
        webbrowser.open(sim.url)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        sim.stop()
    return 0



def register(sub) -> None:
    li = sub.add_parser("lights", help="Luces (ESP32)").add_subparsers(dest="sub", required=True)
    sp = li.add_parser("show", help="Cambios del tema y efectos asignados (genera el archivo si falta)")
    sp.add_argument("track", help="ID del tema o parte del título")
    sp.add_argument("--regenerate", action="store_true", help="Volver a generar desde el análisis")
    sp.set_defaults(func=cmd_lights_show)
    sp = li.add_parser("regenerate", help="Rehace los archivos de efectos con el análisis y reglas actuales")
    sp.add_argument("--playlist", help="Solo los temas de esta carpeta/playlist")
    sp.add_argument("--only-existing", action="store_true",
                    help="Solo los temas que ya tienen archivo de efectos")
    # Obsoleto: los eventos a mano ya nunca se borran al regenerar (solo a mano, en el editor).
    sp.add_argument("--force", action="store_true", help=argparse.SUPPRESS)
    sp.set_defaults(func=cmd_lights_regenerate)
    sp = li.add_parser("hits", help="Golpes sueltos: mide los marcados a mano y ajusta la detección")
    sp.add_argument("track", help="ID del tema o parte del título")
    sp.add_argument("--beats", help="Golpes, si no están a mano en el editor: 93.2,97.1 o 2:31,2:35")
    sp.add_argument("--learn", action="store_true",
                    help="Ajustar los umbrales para que se encuentren esos golpes (se guardan)")
    sp.add_argument("--dump", help="Ver beat a beat una zona (compases), p. ej. --dump 99-108")
    sp.set_defaults(func=cmd_lights_hits)
    sp = li.add_parser("send", help="Envía un efecto al ESP32 (prueba)")
    sp.add_argument("fx", help="Efecto, p. ej. flash")
    sp.add_argument("params", nargs="*", help="Parámetros, p. ej. color=rojo dur_ms=200")
    sp.add_argument("--simulator", action="store_true", help="Enviar al simulador local en vez de al ESP32")
    sp.set_defaults(func=cmd_lights_send)
    sp = li.add_parser("find", help="Buscar placas en la red y ver adónde envía la app")
    sp.add_argument("--blink", action="store_true", help="Hacer parpadear las placas encontradas")
    sp.add_argument("--timeout", type=float, default=1.5, help="Segundos esperando respuestas")
    sp.set_defaults(func=cmd_lights_find)
    sp = li.add_parser("debug", help="En vivo: muestra por qué se envían o no los efectos")
    sp.add_argument("--simulator", action="store_true", help="Enviar también al simulador local")
    sp.set_defaults(func=cmd_lights_debug)
    sp = li.add_parser("simulate", help="Simulador de luces en el navegador (hace de ESP32)")
    sp.add_argument("--host", default="127.0.0.1", help="IP en la que escucha UDP (0.0.0.0 = toda la red)")
    sp.add_argument("--udp-port", type=int, help="Puerto UDP (por defecto lights.simulator_port)")
    sp.add_argument("--http-port", type=int, help="Puerto de la página (por defecto lights.simulator_http_port)")
    sp.add_argument("--leds", type=int, help="Número de LEDs a dibujar")
    sp.add_argument("--no-browser", action="store_true", help="No abrir el navegador")
    sp.add_argument("--solo", action="store_true",
                    help="Los botones de prueba solo encienden el simulador (no las luces de verdad)")
    sp.set_defaults(func=cmd_lights_simulate)
