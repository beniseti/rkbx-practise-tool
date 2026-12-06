"""Línea de comandos.

Ejemplos:
    python -m rkbx_practice library list
    python -m rkbx_practice library show "Techno/Warmup"
    python -m rkbx_practice library export biblioteca.json
    python -m rkbx_practice session "Techno/Warmup" --seed 1
    python -m rkbx_practice live --session "Techno/Warmup"
    python -m rkbx_practice ui
    python -m rkbx_practice history list
    python -m rkbx_practice history review
    python -m rkbx_practice audio devices | audio test
    python -m rkbx_practice offsets

`--demo` simula dos decks pinchando las sugerencias (sin Rekordbox).
`--library-json archivo.json` usa una biblioteca exportada en lugar de master.db
(útil para probar sin Rekordbox; hay una de ejemplo en data/demo_library.json).
"""

from __future__ import annotations

import argparse
import copy
import logging
import sys
import time
from pathlib import Path

from .config import STRICTNESS_LEVELS, AppConfig, load_config
from .library import find_node_by_name, load_library
from .library.memory_library import InMemoryLibrary
from .library.models import NodeKind, Track
from .library.rekordbox_db import LibraryError


def _out(text: str = "") -> None:
    try:
        print(text)
    except UnicodeEncodeError:  # consolas de Windows sin UTF-8
        print(text.encode("ascii", "replace").decode())


def _fmt_track(i: int | None, t: Track, extra: str = "") -> str:
    num = f"{i:>3}. " if i is not None else ""
    bpm = f"{t.bpm:6.2f}" if t.bpm else "   —  "
    return f"{num}{bpm} BPM  {t.camelot_str:>3}  {t.display}{extra}"


def _load(cfg: AppConfig, args) -> InMemoryLibrary:
    try:
        return load_library(cfg, args.library_json)
    except LibraryError as exc:
        raise SystemExit(f"Error de biblioteca: {exc}") from exc


def _find(lib: InMemoryLibrary, name: str):
    node = lib.node(name) or find_node_by_name(lib.tree(), name)
    if node is None:
        raise SystemExit(f"No se encuentra la carpeta/playlist «{name}». Usa `library list`.")
    return node


def _session_settings(cfg: AppConfig, args):
    s = copy.deepcopy(cfg.session)
    if getattr(args, "tolerance", None) is not None:
        s.bpm_tolerance_pct = args.tolerance
    if getattr(args, "no_camelot", False):
        s.camelot_enabled = False
    if getattr(args, "strictness", None):
        s.camelot_strictness = args.strictness
    if getattr(args, "no_half_double", False):
        s.allow_half_double_tempo = False
    if getattr(args, "variety", None) is not None:
        s.variety = args.variety
    if getattr(args, "wildcard", None) is not None:
        s.wildcard_probability = args.wildcard
    return s


# --- comandos ----------------------------------------------------------
def cmd_library_list(cfg, args) -> int:
    lib = _load(cfg, args)
    icons = {NodeKind.FOLDER: "[+]", NodeKind.PLAYLIST: "   ", NodeKind.SMART: "[*]"}
    for root in lib.tree():
        for depth, node in root.walk():
            count = "" if node.kind == NodeKind.FOLDER else f"  ({len(lib.tracks_of(node.id))})"
            _out(f"{'    ' * depth}{icons[node.kind]} {node.name}{count}   [id {node.id}]")
    return 0


def cmd_library_show(cfg, args) -> int:
    lib = _load(cfg, args)
    node = _find(lib, args.name)
    tracks = lib.tracks_of(node.id)
    _out(f"{node.name}: {len(tracks)} temas")
    for i, t in enumerate(tracks, 1):
        warn = "" if (t.bpm and t.camelot) else "   ⚠ sin analizar" if not t.bpm else "   ⚠ sin tonalidad"
        _out(_fmt_track(i, t, warn))
    return 0


def cmd_library_export(cfg, args) -> int:
    lib = _load(cfg, args)
    lib.save_json(args.output)
    _out(f"Biblioteca exportada a {args.output} ({len(lib.all_tracks())} temas)")
    return 0


def cmd_session(cfg, args) -> int:
    from .session import generate_session
    import random
    lib = _load(cfg, args)
    node = _find(lib, args.name)
    settings = _session_settings(cfg, args)
    start = None
    if args.start:
        start = lib.track(args.start)
        if start is None:
            raise SystemExit(f"No existe el tema con ID {args.start}")
    t0 = time.monotonic()
    gen = generate_session(lib.tracks_of(node.id), settings, start=start, rng=random.Random(args.seed))
    _out(f"Sesión desde «{node.name}»: {len(gen.entries)} temas "
         f"(tolerancia {settings.bpm_tolerance_pct}%, Camelot "
         f"{settings.camelot_strictness if settings.camelot_enabled else 'desactivado'}, "
         f"{time.monotonic() - t0:.2f} s)")
    for i, e in enumerate(gen.entries, 1):
        extra = ""
        if e.from_previous is not None:
            tr = e.from_previous
            rel = f"  ← {tr.key.label_es}" if tr.key else ""
            mult = {2.0: " ×2", 0.5: " ×½"}.get(tr.bpm.multiplier, "")
            extra = f"{rel}{mult}  Δ{tr.bpm.diff_pct:.1f}%" + ("" if tr.compatible else "  ⚠ salto incompatible")
        _out(_fmt_track(i, e.track, extra))
    if gen.excluded:
        _out(f"\nExcluidos ({len(gen.excluded)}):")
        for t, reason in gen.excluded:
            _out(f"  - {t.display}: {reason}")
    if gen.incompatible_jumps:
        _out(f"\nAviso: {gen.incompatible_jumps} salto(s) incompatibles; la playlist no permite una cadena perfecta.")
    return 0


def cmd_live(cfg, args) -> int:
    from .app import PracticeController
    lib = _load(cfg, args)
    ctl = PracticeController(cfg, lib)
    if args.demo:
        ctl.use_demo_source()
    if args.session:
        ctl.generate(_find(lib, args.session).id, _session_settings(cfg, args))
    state = {"status": None, "snap": None, "events": []}

    class Listener:
        def on_status(self, s):
            state["status"] = s
            _out(f"\n[{s.mode.label_es}] Rekordbox {s.version or '?'} — {s.message}")

        def on_snapshot(self, s):
            state["snap"] = s

        def on_events(self, ev):
            state["events"] += ev

    ctl.start_live(Listener())
    if args.record:
        ctl.start_recording()
    _out("Leyendo en vivo (Ctrl+C para salir)…")
    try:
        while True:
            time.sleep(0.25)
            reason = ctl.auto_stop_reason
            if reason:
                path = ctl.stop_recording()
                why = (f"{cfg.audio.auto_stop_silence_s / 60:g} min sin sonido" if reason == "silence"
                       else f"duración máxima de {cfg.audio.max_duration_s / 3600:g} h")
                _out(f"\nGrabación parada sola ({why}): sesión guardada en {path}")
                if cfg.cloud.auto_upload:
                    _cloud_upload_paths(cfg, [path])
            evs, state["events"] = state["events"], []
            if evs:
                ctl.apply_events(evs)
                for ev in evs:
                    _out(f"\n  · {_describe_event(ev, lib)}")
                if ctl.session and ctl.session.suggestion:
                    sug = ctl.session.suggestion
                    _out(f"  → Siguiente{' (COMODÍN)' if sug.is_wildcard else ''}: "
                         f"{_fmt_track(None, sug.track)}")
            snap = state["snap"]
            if snap is not None:
                parts = []
                for d in snap.decks:
                    t = lib.track(d.track_id) if d.track_id else None
                    name = (t.title[:22] if t else (Path(d.track_path).parent.name[:12] if d.track_path else "—"))
                    bpm = f"{d.bpm:6.2f}" if d.bpm else "  —   "
                    pos = f"{d.position_s:7.1f}s" if d.position_s is not None else "    —  "
                    fad = f"{d.fader:4.2f}" if d.fader is not None else " — "
                    eq = f"{d.eq_low:4.2f}" if d.eq_low is not None else " — "
                    m = "M" if d.is_master else " "
                    parts.append(f"D{d.deck}{m} {name:<22} {bpm} {pos} F{fad} L{eq}")
                xf = f" X{snap.mixer.crossfader:.2f}" if snap.mixer.crossfader is not None else ""
                sys.stdout.write("\r" + " | ".join(parts) + xf + "   ")
                sys.stdout.flush()
    except KeyboardInterrupt:
        pass
    finally:
        if ctl.recorder.recording:
            path = ctl.stop_recording()
            _out(f"\nSesión guardada en {path}")
            if path and cfg.cloud.auto_upload:
                _cloud_upload_paths(cfg, [path])
        ctl.stop_live()
    _out("")
    return 0


def _describe_event(ev, lib: InMemoryLibrary) -> str:
    from .events import BassSwap, CutBurst, TrackLoaded, TransitionEvent

    def name(tid):
        t = lib.track(tid) if tid else None
        return t.display if t else (tid or "?")

    if isinstance(ev, TrackLoaded):
        return f"Deck {ev.deck}: cargado {name(ev.track_id) if ev.track_id else ev.track_path}"
    if isinstance(ev, TransitionEvent):
        return f"Transición deck {ev.out_deck}→{ev.in_deck} ({ev.duration_s:.1f} s)"
    if isinstance(ev, CutBurst):
        ok = sum(1 for c in ev.cuts if c.on_beat)
        return f"Fader cuts deck {ev.deck}: {ev.count} ({ok} a tiempo)"
    if isinstance(ev, BassSwap):
        return f"Bass swap {ev.from_deck}→{ev.to_deck} (compás: {ev.on_bar}, frase: {ev.on_phrase})"
    return repr(ev)


def cmd_ui(cfg, args) -> int:
    try:
        from .ui.main_window import run_ui
    except ImportError as exc:
        raise SystemExit(f"Falta PySide6 ({exc}). Instálalo con: pip install PySide6") from exc
    from .app import PracticeController
    lib = _load(cfg, args)
    ctl = PracticeController(cfg, lib)
    if args.demo:
        ctl.use_demo_source()
    module = {"practica": "practice", "práctica": "practice", "luces": "lights", "todo": "all"}.get(
        (args.module or "").lower(), args.module)
    return run_ui(cfg, lib, ctl, module=module)


def cmd_history_list(cfg, args) -> int:
    from .history import list_sessions, load_session
    sessions = list_sessions(cfg.resolve_path(cfg.history.dir))
    if not sessions:
        _out("No hay sesiones grabadas.")
    for p in sessions:
        try:
            d = load_session(p)
            _out(f"{p.name}  {d.get('source') or '—'}  temas: {len(d.get('tracks', []))}  "
                 f"transiciones: {len(d.get('transitions', []))}")
        except Exception as exc:  # noqa: BLE001
            _out(f"{p.name}  (ilegible: {exc})")
    return 0


def cmd_history_show(cfg, args) -> int:
    from .history import load_session, summarize
    path = Path(args.file)
    if not path.exists():
        path = cfg.resolve_path(cfg.history.dir) / args.file
    _out(summarize(load_session(path)))
    return 0


def cmd_history_review(cfg, args) -> int:
    """Página del navegador para escuchar las sesiones grabadas con sus marcas."""
    import time
    import webbrowser
    from .review import ReviewServer
    srv = ReviewServer(cfg.resolve_path(cfg.history.dir), port=args.port or cfg.audio.review_http_port)
    srv.start()
    url = srv.url + (f"?s={Path(args.session).stem}" if args.session else "")
    if srv.external:
        _out(f"Ya hay una página de revisión abierta en {srv.url}")
    else:
        _out(f"Revisión de sesiones en {url}  (Ctrl+C para cerrar)")
    if not args.no_browser:
        webbrowser.open(url)
    if srv.external:
        return 0
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        srv.stop()
    return 0


def cmd_audio_devices(cfg, args) -> int:
    from .audio import AudioUnavailable, list_devices
    try:
        devices = list_devices()
    except AudioUnavailable as exc:
        _out(f"No se puede usar el audio: {exc}")
        return 1
    a = cfg.audio
    _out(f"Configurado: {'lo que suena por' if a.loopback else 'entrada'} "
         f"«{a.device or 'predeterminado'}» (audio.device / audio.loopback en config.json)")
    for kind, title in (("salida", "Salidas (se graba lo que suena, audio.loopback = true)"),
                        ("entrada", "Entradas (línea/micro, audio.loopback = false)")):
        _out(title + ":")
        for d in devices:
            if d["kind"] == kind:
                _out(f"  {'*' if d['default'] else ' '} {d['name']}")
    _out("(* = predeterminado de Windows)")
    return 0


def cmd_audio_test(cfg, args) -> int:
    from .audio import AudioUnavailable, measure
    _out(f"Grabando {args.seconds:g} s de prueba (no se guarda nada). Pon música en Rekordbox…")
    try:
        r = measure(cfg.audio, args.seconds)
    except AudioUnavailable as exc:
        _out(f"No se puede grabar: {exc}")
        return 1
    _out(f"Dispositivo: {r['device']}")
    _out(f"Pico: {r['peak_db'] if r['peak_db'] is not None else '-inf'} dBFS · "
         f"RMS: {r['rms_db'] if r['rms_db'] is not None else '-inf'} dBFS")
    if r["silent"]:
        _out("⚠ Silencio: no llega audio. ¿Sonaba algo? Si Rekordbox usa el driver ASIO de la "
             "controladora, Windows no ve ese audio: mira las opciones en el README (Audio).")
        return 2
    _out("✓ Llega audio: las sesiones se grabarán con sonido.")
    return 0


def cmd_config_from_stash(cfg, args) -> int:
    """Pasa a config.local.json los ajustes que tenías en config.json (guardados con `git stash`)."""
    import json
    import subprocess
    from .config import deep_merge, json_diff, local_path
    src = cfg.source_path or (cfg.base_dir / "config" / "config.json")
    rel = "config/config.json"

    def show(ref: str):
        out = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=cfg.base_dir, capture_output=True,
                             text=True, encoding="utf-8")
        if out.returncode != 0:
            raise SystemExit(f"No se pudo leer {ref}:{rel} ({out.stderr.strip()}). ¿Hiciste «git stash»?")
        return json.loads(out.stdout)

    mine, base = show(args.stash), show(f"{args.stash}^1")
    diff = json_diff(base, mine) or {}
    if not diff:
        _out("En ese stash config.json no tenía cambios tuyos: no hay nada que pasar.")
        return 0
    dest = local_path(src)
    current = json.loads(dest.read_text(encoding="utf-8")) if dest.exists() else {}
    dest.write_text(json.dumps(deep_merge(current, diff), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    _out(f"Tus ajustes se han guardado en {dest}:")
    _out(json.dumps(diff, indent=2, ensure_ascii=False))
    _out("Ya puedes borrar el stash con «git stash drop».")
    return 0


# ---------------------------------------------------------------- nube
def _cloud_upload_paths(cfg, paths) -> int:
    from .cloud import CloudError, upload_session
    errors = 0
    for path in paths:
        path = Path(path)
        last = [""]

        def progress(text, frac, _name=path.stem):
            if text != last[0]:
                sys.stdout.write(f"\r{_name}: {text} ({frac * 100:.0f} %)      ")
                sys.stdout.flush()
                last[0] = text
        try:
            out = upload_session(cfg, path, progress)
            _out(f"\r{path.stem}: {'ya estaba en la nube' if out.get('already') else 'subida'} → "
                 f"{out.get('review_url', '')}            ")
        except CloudError as exc:
            errors += 1
            _out(f"\r{path.stem}: no se pudo subir: {exc}            ")
    return 1 if errors else 0


def cmd_cloud_login(cfg, args) -> int:
    import getpass
    from .cloud import CloudClient, CloudError
    from .cloud.client import credentials_for
    creds = credentials_for(cfg)
    url = args.url or creds.url or cfg.cloud.url
    if not url:
        _out("Indica la dirección del servidor: cloud login --url https://…")
        return 1
    email = args.email or input("Correo: ").strip()
    password = getpass.getpass("Contraseña: ")
    try:
        res = CloudClient(url).login(email, password, device_id=creds.device_id)
    except CloudError as exc:
        _out(f"No se pudo entrar: {exc}")
        return 1
    creds.url, creds.email, creds.token = url.rstrip("/"), email, res["token"]
    creds.save()
    acc = res.get("account") or {}
    _out(f"Conectado como {email} · plan {acc.get('plan_label', '?')} · "
         f"{acc.get('used_sessions', '?')} de {acc.get('max_sessions', '?')} sesiones")
    return 0


def cmd_cloud_logout(cfg, args) -> int:
    from .cloud import CloudError
    from .cloud.client import client_for, credentials_for
    creds = credentials_for(cfg)
    if creds.token:
        try:
            client_for(cfg, creds).logout()
        except CloudError as exc:
            _out(f"Aviso: {exc}")
    creds.token = None
    creds.save()
    _out("Sesión cerrada en este PC.")
    return 0


def cmd_cloud_status(cfg, args) -> int:
    from .cloud import CloudError
    from .cloud.client import client_for, credentials_for
    creds = credentials_for(cfg)
    try:
        c = client_for(cfg, creds)
        me = c.me()
        remote = c.sessions()
    except CloudError as exc:
        _out(str(exc))
        return 1
    _out(f"{me['email']} · plan {me['plan_label']} · {me['used_sessions']} de {me['max_sessions']} sesiones"
         f" · máximo {me['max_session_s'] / 3600:g} h por sesión")
    if me.get("over_limit"):
        _out(f"¡Más sesiones de las que permite el plan! Las más antiguas se borrarán el {me['delete_after']}")
    for s in remote:
        _out(f"  {s['stem']}  {s.get('source') or '—'}  {(s.get('duration_s') or 0) / 60:.0f} min")
    return 0


def cmd_cloud_upload(cfg, args) -> int:
    from .history import list_sessions
    from .cloud.client import credentials_for
    hist = cfg.resolve_path(cfg.history.dir)
    if args.sessions:
        paths = [Path(s) if Path(s).suffix == ".json" else hist / f"{Path(s).stem}.json" for s in args.sessions]
    else:
        paths = list_sessions(hist)
        if not args.all:
            paths = paths[:1]
        uploaded = credentials_for(cfg).uploaded
        paths = [p for p in paths if p.stem not in uploaded] if args.all else paths
    if not paths:
        _out("No hay sesiones que subir.")
        return 0
    return _cloud_upload_paths(cfg, paths)


def cmd_cloud_open(cfg, args) -> int:
    import webbrowser
    from .cloud.client import credentials_for
    url = credentials_for(cfg).url or cfg.cloud.url
    if not url:
        _out("No hay servidor configurado (cloud.url)")
        return 1
    webbrowser.open(url.rstrip("/") + "/cuenta")
    return 0


def cmd_offsets(cfg, args) -> int:
    from .memory.offsets import load_offsets_dir
    from .memory.process import ProcessNotFound, attach
    directory = cfg.resolve_path(cfg.rekordbox.offsets_dir)
    tables = load_offsets_dir(directory)
    _out(f"Offsets disponibles en {directory}: {', '.join(sorted(tables)) or 'ninguno'}")
    try:
        proc = attach(cfg.rekordbox.process_name)
    except ProcessNotFound as exc:
        _out(f"Rekordbox: {exc}")
        return 0
    from .memory.offsets import normalize_version
    v = normalize_version(proc.version)
    _out(f"Rekordbox en ejecución: versión {v} ({proc.exe_path})")
    if v in tables:
        missing = tables[v].missing_fields(cfg.rekordbox.decks)
        _out("Modo completo." + (f" Faltan: {', '.join(missing)}" if missing else ""))
    else:
        _out("Sin offsets para esta versión → modo limitado. Genera los offsets con "
             "`python -m tools.offset_detect`.")
    proc.close()
    return 0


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
    from .app import PracticeController
    lib = _load(cfg, args)
    ctl = PracticeController(cfg, lib)
    track = _find_track(lib, args.track)
    mgr = ctl.lights
    if args.regenerate:
        show = mgr.generate(track)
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
        _out("Eventos:")
    for e in show.sorted_events():
        when = ""
        if analysis is not None:
            t = analysis.beat_time(e.beat)
            when = f"{analysis.bar_beat(e.beat):>7}  {int(t // 60)}:{t % 60:05.2f}" if t is not None else ""
        from .lights.commands import format_params
        fx = f"{e.fx} {format_params(e.params)}" if e.fx else "(sin efecto)"
        _out(f"  beat {e.beat:>5}  {when}  {e.label:<16} {fx}")
    return 0


def cmd_lights_regenerate(cfg, args) -> int:
    """Rehace los archivos de efectos con el análisis y las reglas actuales."""
    from .app import PracticeController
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
        if old is not None and not args.force and any(e.source == "manual" for e in old.events):
            kept += 1
            continue
        show = mgr.generate(t)
        if show is None:
            failed += 1
            continue
        mgr.save(show)
        done += 1
        if i % 25 == 0 or i == len(tracks):
            _out(f"  {i}/{len(tracks)}…")
    _out(f"Regenerados: {done} · conservados (con eventos a mano; usa --force para rehacerlos): {kept} · "
         f"sin análisis de Rekordbox: {failed}")
    return 0


def cmd_lights_send(cfg, args) -> int:
    from .lights.commands import LightCommand, parse_params
    from .lights.udp import UdpSender
    cmd = LightCommand(args.fx, parse_params(" ".join(args.params)))
    from .lights.layout import controllers_from
    if args.simulator:
        tx = UdpSender("127.0.0.1", cfg.lights.simulator_port, background=False)
    else:                                          # a todas las placas; resuelve nombres antes
        from .lights.layout import controller_targets
        groups = controller_targets(controllers_from(cfg.lights.layout, cfg.lights.esp32_ip))
        tx = UdpSender(cfg.lights.esp32_ip, cfg.lights.esp32_port, background=False, groups=groups)
    ok = tx.send(cmd)
    _out(f"{'Enviado' if ok else 'NO enviado'} a {tx.describe()}: {cmd.to_json().decode()}")
    return 0 if ok else 1


def cmd_lights_find(cfg, args) -> int:
    """Diagnóstico: qué placas responden en la red, adónde enviaría la app y prueba de parpadeo."""
    from .lights.commands import LightCommand
    from .lights.discovery import broadcast_addresses, discover, send_to
    from .lights.layout import controller_targets, controllers_from
    from .lights.udp import UdpSender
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
    from .app import PracticeController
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
    from .lights.simulator import LightSimulator
    lc = cfg.lights
    sim = LightSimulator(udp_host=args.host, udp_port=args.udp_port or lc.simulator_port,
                         http_port=args.http_port or lc.simulator_http_port,
                         leds=args.leds or lc.simulator_leds, effects=lc.effects, layout=lc.layout)
    if not args.solo:                                 # los botones de prueba van también a las luces
        from .lights.commands import LightCommand
        from .lights.layout import controller_targets, controllers_from
        from .lights.udp import UdpSender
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rkbx-practice", description="Asistente de práctica para Rekordbox")
    p.add_argument("--config", help="Ruta a config.json")
    p.add_argument("--library-json", help="Usar una biblioteca exportada (JSON) en lugar de master.db")
    p.add_argument("--demo", action="store_true",
                   help="Simular los decks (sin Rekordbox) para probar la ventana y las detecciones")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    lib = sub.add_parser("library", help="Biblioteca de Rekordbox").add_subparsers(dest="sub", required=True)
    lib.add_parser("list", help="Lista carpetas y playlists").set_defaults(func=cmd_library_list)
    sp = lib.add_parser("show", help="Muestra los temas de una carpeta/playlist")
    sp.add_argument("name", help="Nombre, ruta Carpeta/Playlist o ID")
    sp.set_defaults(func=cmd_library_show)
    sp = lib.add_parser("export", help="Exporta la biblioteca a JSON")
    sp.add_argument("output")
    sp.set_defaults(func=cmd_library_export)

    def session_opts(sp):
        sp.add_argument("--tolerance", type=float, help="Tolerancia de BPM en %%")
        sp.add_argument("--no-camelot", action="store_true", help="Ignorar la tonalidad")
        sp.add_argument("--strictness", choices=STRICTNESS_LEVELS)
        sp.add_argument("--no-half-double", action="store_true", help="No comparar a mitad/doble tempo")
        sp.add_argument("--wildcard", type=float, help="Probabilidad de comodín (0..1)")
        sp.add_argument("--variety", type=float, help="Variedad entre sesiones (0 = siempre igual)")

    sp = sub.add_parser("session", help="Genera una sesión de práctica")
    sp.add_argument("name", help="Carpeta o playlist")
    sp.add_argument("--start", help="ID del tema inicial")
    sp.add_argument("--seed", type=int, default=None)
    session_opts(sp)
    sp.set_defaults(func=cmd_session)

    sp = sub.add_parser("live", help="Muestra en vivo el estado de cada deck")
    sp.add_argument("--session", help="Carpeta/playlist para tachar temas en vivo")
    sp.add_argument("--record", action="store_true", help="Grabar la sesión al histórico")
    session_opts(sp)
    sp.set_defaults(func=cmd_live)

    sp = sub.add_parser("ui", help="Abre la ventana (módulos Práctica y Luces)")
    sp.add_argument("--module", choices=["all", "practice", "lights", "todo", "practica", "luces"],
                    help="Abrir solo un módulo (por defecto ui.module de config.json: all)")
    sp.set_defaults(func=cmd_ui)

    h = sub.add_parser("history", help="Sesiones grabadas").add_subparsers(dest="sub", required=True)
    h.add_parser("list").set_defaults(func=cmd_history_list)
    sp = h.add_parser("show")
    sp.add_argument("file")
    sp.set_defaults(func=cmd_history_show)
    sp = h.add_parser("review", help="Escuchar las sesiones grabadas en el navegador")
    sp.add_argument("session", nargs="?", help="Sesión a abrir (nombre del archivo)")
    sp.add_argument("--port", type=int, help="Puerto (por defecto audio.review_http_port)")
    sp.add_argument("--no-browser", action="store_true")
    sp.set_defaults(func=cmd_history_review)

    co = sub.add_parser("config", help="Ajustes").add_subparsers(dest="sub", required=True)
    sp = co.add_parser("from-stash", help="Pasar tus cambios de config.json (git stash) a config.local.json")
    sp.add_argument("--stash", default="stash@{0}")
    sp.set_defaults(func=cmd_config_from_stash)

    au = sub.add_parser("audio", help="Grabación del audio de la sesión").add_subparsers(dest="sub", required=True)
    au.add_parser("devices", help="Dispositivos de audio disponibles").set_defaults(func=cmd_audio_devices)
    sp = au.add_parser("test", help="Graba unos segundos y dice si llega sonido")
    sp.add_argument("--seconds", type=float, default=5.0)
    sp.set_defaults(func=cmd_audio_test)

    cl = sub.add_parser("cloud", help="Cuenta en la nube: subir sesiones").add_subparsers(dest="sub", required=True)
    sp = cl.add_parser("login", help="Entrar con tu cuenta (guarda un token, no la contraseña)")
    sp.add_argument("--url", help="Dirección del servidor (si no, cloud.url de config.json)")
    sp.add_argument("--email")
    sp.set_defaults(func=cmd_cloud_login)
    cl.add_parser("logout", help="Cerrar la sesión en este PC").set_defaults(func=cmd_cloud_logout)
    cl.add_parser("status", help="Plan, uso y sesiones en la nube").set_defaults(func=cmd_cloud_status)
    sp = cl.add_parser("upload", help="Subir sesiones (por defecto la última)")
    sp.add_argument("sessions", nargs="*", help="Nombre o ruta de las sesiones")
    sp.add_argument("--all", action="store_true", help="Todas las que aún no están en la nube")
    sp.set_defaults(func=cmd_cloud_upload)
    cl.add_parser("open", help="Abrir mi cuenta en el navegador").set_defaults(func=cmd_cloud_open)

    sub.add_parser("offsets", help="Versión de Rekordbox y offsets disponibles").set_defaults(func=cmd_offsets)

    li = sub.add_parser("lights", help="Luces (ESP32)").add_subparsers(dest="sub", required=True)
    sp = li.add_parser("show", help="Cambios del tema y efectos asignados (genera el archivo si falta)")
    sp.add_argument("track", help="ID del tema o parte del título")
    sp.add_argument("--regenerate", action="store_true", help="Volver a generar desde el análisis")
    sp.set_defaults(func=cmd_lights_show)
    sp = li.add_parser("regenerate", help="Rehace los archivos de efectos con el análisis y reglas actuales")
    sp.add_argument("--playlist", help="Solo los temas de esta carpeta/playlist")
    sp.add_argument("--only-existing", action="store_true",
                    help="Solo los temas que ya tienen archivo de efectos")
    sp.add_argument("--force", action="store_true", help="Rehacer también los que tienen eventos a mano")
    sp.set_defaults(func=cmd_lights_regenerate)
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
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config)
    return args.func(cfg, args)


if __name__ == "__main__":
    sys.exit(main())
