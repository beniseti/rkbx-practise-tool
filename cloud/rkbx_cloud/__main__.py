"""Línea de comandos del servidor.

    python -m rkbx_cloud serve [--host 0.0.0.0] [--port 8000]
    python -m rkbx_cloud prices                 # coste máximo de cada plan frente a su precio
    python -m rkbx_cloud cleanup                # limpieza (para cron, si CLEANUP_INTERVAL_H=0)
    python -m rkbx_cloud set-plan CORREO normal|pro|free|auto
    python -m rkbx_cloud reset-password CORREO  # sin correo configurado
    python -m rkbx_cloud set-admin CORREO [--off] # puede elegir la demo pública en «Mi cuenta»
    python -m rkbx_cloud sync-offsets           # bajar ya los offsets de GitHub (lo hace solo cada 15 min)
"""

from __future__ import annotations

import argparse
import getpass
import logging
import sys

from sqlalchemy import select


def _db(settings):
    from .db import make_engine, make_sessionmaker
    return make_sessionmaker(make_engine(settings.database_url))


def main(argv: list[str] | None = None) -> int:
    from .settings import Settings
    p = argparse.ArgumentParser(prog="rkbx_cloud")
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
    sp = sub.add_parser("reset-password")
    sp.add_argument("email")
    sp = sub.add_parser("set-admin")
    sp.add_argument("email")
    sp.add_argument("--off", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = Settings.from_env()

    if args.cmd == "serve":
        import uvicorn
        from .app import create_app
        uvicorn.run(create_app(s), host=args.host, port=args.port, proxy_headers=s.trust_proxy)
        return 0

    if args.cmd == "prices":
        from .plans import check_pricing, max_session_gb, monthly_cost_eur, plans
        print(f"Peor caso por sesión: {max_session_gb(s):.2f} GB · almacenamiento "
              f"{s.storage_cost_eur_gb_month} €/GB/mes · comisión {s.payment_fee_pct} % + {s.payment_fee_fixed_eur} €")
        for pl in plans(s).values():
            c = monthly_cost_eur(s, pl)
            margin = pl.price_eur - c["total"]
            print(f"  {pl.label:7} {pl.max_sessions:3} sesiones  precio {pl.price_eur:6.2f} €  "
                  f"coste máx. {c['total']:5.2f} €  margen {margin:6.2f} €")
        problems = check_pricing(s)
        for pr in problems:
            print("ERROR:", pr)
        return 1 if problems else 0

    if args.cmd == "sync-offsets":
        from .offsets_sync import sync
        res = sync(s)
        print(f"Actualizados: {', '.join(res['updated']) or 'ninguno'} · "
              f"borrados: {', '.join(res['removed']) or 'ninguno'}")
        for e in res["errors"]:
            print("ERROR:", e)
        return 1 if res["errors"] else 0

    s.ensure_secret()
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


if __name__ == "__main__":
    sys.exit(main())
