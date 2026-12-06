# Instalador para Windows

Genera dos instaladores en `packaging\Output`:

| Archivo | Qué instala |
|---|---|
| `<APP_ID>-Setup-<versión>.exe` | La app de práctica en `Archivos de programa\<APP_NAME>` (menú Inicio, desinstalador). |
| `<APP_ID>-Luces-<versión>.exe` | El **complemento de luces** (opcional; decisión del usuario: módulo aparte). Necesita la app instalada; la añade en `<app>\addons\lights` y al abrir la app aparece el módulo Luces. |

Nombre y versión: `src/rkbx_practice/branding.py` (**provisional**: el nombre aún no está decidido).

## Cómo generarlo (en Windows)

1. Instala **Python 3.11 o más nuevo** (marca «Add python.exe to PATH») e
   **Inno Setup 6** (<https://jrsoftware.org/isinfo.php>, gratis).
2. Doble clic en `packaging\build.bat` (o ejecútalo desde una consola en la carpeta del proyecto).
   Crea un entorno `.venv-build`, instala las dependencias y PyInstaller, empaqueta la app y
   compila los dos instaladores.
3. Prueba el instalador en un PC (o una máquina virtual) sin Python.

## Qué hace cada pieza

- `launcher.py`: arranque del programa. Sin argumentos abre la ventana; sin consola, los
  mensajes van a `%APPDATA%\<APP_ID>\logs\app.log` y un error de arranque sale en una ventana.
- `rkbx_practice.spec` (PyInstaller): la app en una **carpeta** (no un único .exe: la licencia
  LGPL de Qt/PySide6 exige poder sustituir sus bibliotecas). Lleva `config.json`, los offsets,
  la biblioteca de ejemplo y la página de revisión. No lleva el complemento de luces ni el
  navegador integrado de Qt (QtWebEngine, ~150 MB): con el complemento instalado, «Ver luces aquí»
  abre el simulador en el navegador normal.
- `installer.iss` / `lights_addon.iss` (Inno Setup): instaladores de la app y del complemento.
  El identificador `MainGuid` **no debe cambiar** entre versiones.

## Dónde guarda las cosas la app instalada

| Qué | Dónde |
|---|---|
| Ajustes propios (`config.local.json`), token de la nube, efectos de luces | `%APPDATA%\<APP_ID>` |
| Grabaciones de sesiones (audio y datos) | `Música\<APP_NAME>` (si no hay carpeta Música: `Documentos\<APP_NAME>`) |
| Registro de errores | `%APPDATA%\<APP_ID>\logs\app.log` |

Al desinstalar no se borran ni los ajustes ni las grabaciones.

## Firma del instalador (recomendado)

Sin firma, Windows SmartScreen avisa «Windows protegió su PC». Con un certificado de firma de
código (o Azure Trusted Signing) se firma así antes de publicarlo:

```
signtool sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 /a packaging\Output\*.exe
```

## Pendiente de comprobar en real

El empaquetado se ha probado en Linux (mismo archivo .spec: la app arranca, guarda en las
carpetas de usuario y carga el complemento de luces desde `addons\`). Falta generar y probar
los instaladores en Windows.
