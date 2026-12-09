"""Línea de comandos del servidor.

    python -m rkbx_cloud serve [--host 0.0.0.0] [--port 8000]
    python -m rkbx_cloud prices                 # coste máximo de cada plan frente a su precio
    python -m rkbx_cloud cleanup                # limpieza (para cron, si CLEANUP_INTERVAL_H=0)
    python -m rkbx_cloud set-plan CORREO normal|pro|free|auto
    python -m rkbx_cloud reset-password CORREO  # sin correo configurado
    python -m rkbx_cloud sync-plan CORREO       # vuelve a leer de Paddle sus suscripciones y muestra el plan
    python -m rkbx_cloud set-admin CORREO [--off] # puede elegir la demo pública en «Mi cuenta»
    python -m rkbx_cloud sync-offsets           # bajar ya los offsets de GitHub (lo hace solo cada 15 min)
    python -m rkbx_cloud paddle check           # comprueba la configuración de Paddle con su API
    python -m rkbx_cloud paddle setup [--write] # crea producto, precios y destino de avisos que falten

    --env-file RUTA (antes de la orden) lee las variables de ese archivo; con `paddle setup --write`
    se guardan en él los valores nuevos.
"""

from __future__ import annotations

import argparse
import getpass
import logging
import json
import sys


def _db(settings):
    from .db import make_engine, make_sessionmaker
    return make_sessionmaker(make_engine(settings.database_url))


def main(argv: list[str] | None = None) -> int:
    from .settings import Settings
    p = argparse.ArgumentParser(prog="rkbx_cloud")
    p.add_argument("--env-file", help="archivo .env con la configuración (si no, las variables de entorno)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("serve")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8000)
    sub.add_parser("prices")
    sub.add_parser("cleanup")
    sub.add_parser("sync-offsets")
    sp = sub.add_parser("set-plan")
    sp.add_argument("email")
    sp.add_argument("plan", choices=["free", "normal", "pro", "auto"])
    sp = sub.add_parser("sync-plan")
    sp.add_argument("email")
    sp = sub.add_parser("reset-password")
    sp.add_argument("email")
    sp = sub.add_parser("set-admin")
    sp.add_argument("email")
    sp.add_argument("--off", action="store_true")
    sp = sub.add_parser("set-calibrator", help="permite calibrar Rekordbox y enviar los offsets")
    sp.add_argument("email")
    sp.add_argument("--off", action="store_true")
    sub.add_parser("submissions", help="offsets enviados por los calibradores")
    sp = sub.add_parser("paddle", help="configuración de Paddle (pagos)")
    sp.add_argument("action", choices=["check", "setup"])
    sp.add_argument("--write", action="store_true", help="guardar los valores en el --env-file")
    sp.add_argument("--tax-category", default="standard",
                    help="categoría de impuesto del producto nuevo (standard por defecto; saas, …)")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.env_file:
        from .paddle_setup import load_env_file
        load_env_file(args.env_file)
    s = Settings.from_env()

    if args.cmd == "paddle":
        return _paddle(s, args)

    if args.cmd == "serve":
        import uvicorn
        from .app import create_app
        uvicorn.run(create_app(s), host=args.host, port=args.port, proxy_headers=s.trust_proxy)
        return 0

    if args.cmd == "prices":
        from .plans import check_pricing, max_session_gb, monthly_cost_eur, plans
        print(f"Peor caso por sesión: {max_session_gb(s):.2f} GB · almacenamiento "
              f"{s.storage_cost_eur_gb_month} €/GB/mes · IVA incluido (hasta {s.vat_max_pct:g} %) · "
              f"comisión {s.payment_fee_pct} % + {s.payment_fee_fixed_eur} €")
        for pl in plans(s).values():
            c = monthly_cost_eur(s, pl)
            margin = pl.price_eur - c["total"]
            print(f"  {pl.label:7} {pl.max_sessions:3} sesiones  precio {pl.price_eur:6.2f} €  "
                  f"coste máx. {c['total']:5.2f} €  margen {margin:6.2f} €")
        problems = check_pricing(s)
        for pr in problems:
            print("ERROR:", pr)
        return 1 if problems else 0

    if args.cmd == "submissions":
        from pathlib import Path
        root = Path(s.offset_submissions_dir)
        files = sorted(root.glob("*/*.json")) if root.is_dir() else []
        if not files:
            print("No hay offsets enviados.")
        for f in files:
            try:
                meta = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                meta = {}
            print(f"{f.parent.name:10} {meta.get('submitted_at', '')[:19]:19} {meta.get('submitted_by', '?'):30} "
                  f"{', '.join(meta.get('fields') or [])}\n           {f}")
        return 0

    if args.cmd == "sync-offsets":
        from .offsets_sync import sync
        res = sync(s)
        print(f"Actualizados: {', '.join(res['updated']) or 'ninguno'} · "
              f"borrados: {', '.join(res['removed']) or 'ninguno'}")
        for e in res["errors"]:
            print("ERROR:", e)
        return 1 if res["errors"] else 0

    s.ensure_secret()
    from sqlalchemy import select

    from .db import User
    Session_ = _db(s)
    with Session_() as db:
        if args.cmd == "cleanup":
            from . import service
            from .storage import make_storage
            print(service.cleanup(s, db, make_storage(s)))
            return 0
        user = db.scalar(select(User).where(User.email == args.email.strip().lower()))
        if user is None:
            print("No existe ninguna cuenta con ese correo", file=sys.stderr)
            return 1
        if args.cmd == "set-plan":
            from . import service
            user.plan_override = None if args.plan == "auto" else args.plan
            db.flush()
            service.refresh_limit_state(s, db, user)
            db.commit()
            print(f"{user.email}: plan {service.effective_plan(s, user)}")
            return 0
        if args.cmd == "set-calibrator":
            user.is_calibrator = not args.off
            db.commit()
            print(f"{user.email}: {'calibrador' if user.is_calibrator else 'sin permiso de calibrador'}")
            return 0
        if args.cmd == "sync-plan":
            return _sync_plan(s, db, user)
        if args.cmd == "set-admin":
            user.is_admin = not args.off
            db.commit()
            print(f"{user.email}: {'administrador' if user.is_admin else 'sin permisos de administrador'}")
            return 0
        if args.cmd == "reset-password":
            from .security import MIN_PASSWORD, hash_password
            pw = getpass.getpass("Contraseña nueva: ")
            if len(pw) < MIN_PASSWORD:
                print(f"Mínimo {MIN_PASSWORD} caracteres", file=sys.stderr)
                return 1
            user.password_hash = hash_password(pw)
            for t in list(user.tokens):
                db.delete(t)
            db.commit()
            print("Contraseña cambiada; se han cerrado sus sesiones abiertas.")
            return 0
    return 0


def _sync_plan(s, db, user) -> int:
    """Diagnóstico y arreglo: vuelve a pedir a Paddle cada suscripción del usuario y la aplica
    (por si un aviso no llegó o llegó cuando el servidor tenía otros precios en `.env`)."""
    from . import paddle, service
    from .db import utcnow
    from .plans import plans
    print(f"Precios en .env: " + ", ".join(f"{p.key}={p.paddle_price_id or '—'}" for p in plans(s).values()
                                           if p.paddle_price_id is not None or p.key != "free"))
    if user.plan_override:
        print(f"! Plan puesto a mano (set-plan): {user.plan_override}. Para que mande Paddle: "
              f"set-plan {user.email} auto")
    if s.paddle_api_key:
        # suscripciones que están en Paddle pero no aquí (el aviso no llegó): se buscan por el correo
        try:
            customers = paddle.list_all(s.paddle_env, s.paddle_api_key, "/customers", {"email": user.email})
            ids = {c["id"] for c in customers if c.get("id")}
            if user.paddle_customer_id:
                ids.add(user.paddle_customer_id)
            known = {x.id for x in user.subscriptions}
            for cid in ids:
                for data in paddle.list_all(s.paddle_env, s.paddle_api_key, "/subscriptions", {"customer_id": cid}):
                    if data.get("id") in known:
                        continue
                    print(f"+ En Paddle y no aquí: {data.get('id')} ({data.get('status')}): se añade")
                    user.paddle_customer_id = user.paddle_customer_id or cid
                    data = {**data, "custom_data": {**(data.get("custom_data") or {}), "user_id": user.id}}
                    print(f"  → {service._apply_subscription(s, db, data, utcnow())}")
            db.commit()
            db.refresh(user)
        except Exception as exc:  # noqa: BLE001
            print(f"✗ No se pudo buscar en Paddle por el correo: {exc}")
    if not user.subscriptions:
        print("Sin suscripciones: ni han llegado avisos de Paddle ni hay ninguna en Paddle con este correo.")
    ok = True
    for sub in list(user.subscriptions):
        print(f"· {sub.id}: antes {sub.status or '—'}, precios {', '.join(sub.price_ids or []) or '—'}, "
              f"plan {sub.plan or 'ninguno'}")
        if not s.paddle_api_key:
            print("  (sin PADDLE_API_KEY no se puede consultar Paddle)")
            ok = False
            continue
        try:
            data = paddle.request(s.paddle_env, s.paddle_api_key, "GET", f"/subscriptions/{sub.id}").get("data") or {}
        except Exception as exc:  # noqa: BLE001
            print(f"  ✗ Paddle: {exc}")
            ok = False
            continue
        res = service._apply_subscription(s, db, data, utcnow())
        print(f"  ahora {sub.status}, precios {', '.join(sub.price_ids or [])}, plan {sub.plan or 'ninguno'}"
              f"{' · cancelación programada' if sub.scheduled_change == 'cancel' else ''} → {res}")
        if not sub.plan:
            print("  ! Ninguno de sus precios es de los de .env: revisa PADDLE_PRICE_NORMAL/PRO y reinicia la web.")
    db.commit()
    db.refresh(user)
    print(f"{user.email}: plan {service.effective_plan(s, user)}")
    return 0 if ok else 1


def _paddle(s, args) -> int:
    from .paddle_setup import run, update_env_file
    if args.write and not args.env_file:
        print("--write necesita --env-file (p. ej. python -m rkbx_cloud --env-file cloud/.env paddle setup --write)",
              file=sys.stderr)
        return 2
    r = run(s, create=args.action == "setup", tax_category=args.tax_category)
    marks = {"ok": "✓", "info": "·", "warn": "!", "err": "✗", "todo": "→"}
    for level, text in r.lines:
        if level != "todo":
            print(f" {marks[level]} {text}")
    todo = [t for lv, t in r.lines if lv == "todo"]
    if todo:
        print("\nA mano en el panel de Paddle:")
        for t in todo:
            print(f" → {t}")
    current = {"PADDLE_ENV": s.paddle_env, "PADDLE_PRICE_NORMAL": s.paddle_price_normal,
               "PADDLE_PRICE_PRO": s.paddle_price_pro, "PADDLE_WEBHOOK_SECRET": s.paddle_webhook_secret}
    new = {k: v for k, v in r.env.items() if current.get(k) != v}
    if args.action == "setup" and new:
        if args.write:
            changed = update_env_file(args.env_file, new)
            print(f"\nGuardado en {args.env_file}: {', '.join(changed)}. Reinicia el servidor para usarlo.")
        else:
            print("\nPon esto en .env (y reinicia el servidor):")
            for k, v in new.items():
                print(f"{k}={v}")
    if r.errors:
        print(f"\n{len(r.errors)} problema(s).")
        return 1
    if args.action == "check":
        print("\nPaddle está bien configurado." if not todo else "\nLa API está bien configurada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
