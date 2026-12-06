"""Punto de entrada del programa instalado (PyInstaller).

Sin argumentos abre la ventana. Como no hay consola, los mensajes van a
``%APPDATA%\\<APP_ID>\\logs\\app.log`` y un error que impide arrancar se muestra en una ventana.
"""

import logging
import sys


def _message_box(title: str, text: str) -> None:
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
    except Exception:  # noqa: BLE001  (fuera de Windows)
        print(f"{title}: {text}", file=sys.stderr)


def _setup_logging() -> None:
    from rkbx_practice import paths
    log_dir = paths.user_data_dir() / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(log_dir / "app.log", encoding="utf-8")
    except OSError:
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def main() -> int:
    import multiprocessing
    multiprocessing.freeze_support()
    if getattr(sys, "frozen", False) and sys.stdout is None:     # ejecutable sin consola
        _setup_logging()
    from rkbx_practice.branding import APP_NAME
    from rkbx_practice.cli import main as cli_main
    args = sys.argv[1:] or ["ui"]
    try:
        return cli_main(args)
    except SystemExit as exc:
        if exc.code not in (None, 0) and not isinstance(exc.code, int):
            _message_box(APP_NAME, str(exc.code))
            return 1
        raise
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).exception("Error al arrancar")
        _message_box(APP_NAME, f"No se pudo arrancar: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
