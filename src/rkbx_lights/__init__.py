"""Complemento de luces (ESP32 por UDP) para la app de práctica.

Es opcional y se instala aparte (decisión del usuario). La app lo encuentra con
``rkbx_practice.addons`` y llama a las funciones de :mod:`rkbx_lights.addon`.
"""

from .addon import (ICON, ID, NAME, attach, before_app, install_ui, register_cli,  # noqa: F401
                    setup)
