"""Nombre del producto en un solo sitio (ventana, carpetas de usuario, instalador).

Provisional: el usuario aún no ha elegido nombre («Pulso» ya existe). Al cambiarlo aquí cambian
las carpetas de usuario y el instalador (packaging/ lee estos valores); la web usa BRAND_NAME.
"""

APP_NAME = "RKBX Practice"        # nombre visible
APP_ID = "RKBXPractice"           # carpetas (%APPDATA%\\<APP_ID>) y claves del instalador
APP_VERSION = "0.1.0"
APP_PUBLISHER = "RKBX Practice"
