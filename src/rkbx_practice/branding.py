"""Nombre del producto en un solo sitio (ventana, carpetas de usuario, instalador).

Decisión del usuario (diciembre 2026): «MixReplay» (mixreplay.com estaba libre en el registro de
.com al elegirlo). Al cambiarlo aquí cambian las carpetas de usuario y el instalador (packaging/ lee
estos valores); la web usa BRAND_NAME (cloud/rkbx_cloud/settings.py).
"""

APP_NAME = "MixReplay"            # nombre visible
APP_ID = "MixReplay"              # carpetas (%APPDATA%\\<APP_ID>) y claves del instalador
APP_VERSION = "0.1.0"
APP_PUBLISHER = "MixReplay"
