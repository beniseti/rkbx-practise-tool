# Servidor web (nube)

Servicio de pago para **guardar en la nube** las sesiones grabadas con la app, **revisarlas** en
cualquier navegador y **compartirlas de forma privada** por enlace. La app de escritorio sigue
siendo gratuita y funciona igual sin cuenta: lo que se vende es el almacenamiento y la consulta.

Decisiones del usuario:

| Tema | Decisión |
|---|---|
| Tecnología | Python + FastAPI, login propio, PostgreSQL (SQLite en pruebas), audio en almacenamiento S3 (Cloudflare R2) |
| Planes | Gratis 1 sesión · Normal 10 (3,99 €) · Pro 30 (9,99 €), **pago mensual** |
| Precios | Nunca por debajo de lo que cuesta mantener el plan: el servidor **no arranca** si un precio se queda corto (`python -m rkbx_cloud prices`) |
| Pagos | **Paddle** (merchant of record: cobra y declara el IVA de cada país) |
| Duración | Máximo **1 h** por sesión en el plan gratis y **3 h** en los de pago (como Rekordbox); el servidor lo comprueba con la cabecera del FLAC |
| Audio | **Sin pérdida** (FLAC; un WAV se convierte a FLAC antes de subir; OGG no se admite) |
| Privacidad | Almacenamiento **privado**. Compartir solo por **enlace privado con límites** (sin correo), **solo en los planes de pago** |
| Equipos | La cuenta se activa en **2 PCs** con la app como mucho; el tercero se rechaza; el navegador no cuenta |

## Qué hace

- **Cuentas**: correo + contraseña (scrypt). Cookie de sesión en el navegador; la app de escritorio
  recibe un token propio (se ve y se revoca en «Mi cuenta»). Términos aceptados al registrarse.
- **2 equipos por cuenta** (decisión del usuario): como mucho `MAX_APP_DEVICES` (2) PCs con la app
  conectados a la vez; el tercero se rechaza («desconecta uno en Mi cuenta»). Cada PC manda un
  identificador propio (`device_id`), así volver a entrar desde el mismo PC no ocupa otro hueco.
  El navegador no cuenta. Cambiar de equipo es libre.
- **Planes y cuota**: el plan sale de la suscripción de Paddle (o de `set-plan` del administrador).
  Si el usuario baja de plan o deja de pagar y tiene más sesiones de las que caben, quedan en **solo
  lectura** durante `GRACE_DAYS` (60) y después se borran las más antiguas (se conservan las más
  recientes que quepan). La web avisa con la fecha.
- **Subida** (desde la app): 1) `POST /api/v1/sessions` (cuota, 3 h, tamaños) → URLs firmadas;
  2) `PUT` de cada archivo (con R2 va directo al almacenamiento: el servidor no mueve el audio);
  3) `POST /api/v1/sessions/<id>/complete` (comprueba tamaños y la duración real del FLAC).
  Subidas abandonadas se borran a las 24 h.
- **Revisión** (`/r/`): la misma página que en el PC (`src/rkbx_practice/review/review.html`, con
  rutas relativas): forma de onda, transiciones, fader cuts, bass swaps, faders y EQ por deck.
  El audio se escucha desde una URL firmada que caduca.
- **Enlaces privados** (`/s/<token>/`): secretos (256 bits), revocables, caducan (máx. 30 días),
  máximo de visitas (50 por defecto, máx. 200), como mucho 5 activos por sesión, solo escucha
  (sin botón de descarga), `noindex`, `Referrer-Policy: no-referrer`. El audio solo se sirve tras
  una visita contada (cookie firmada), así un enlace agotado no sirve para descargar.
- **RGPD**: descargar mis datos (JSON), borrar la cuenta (borra todos sus archivos; antes hay que
  cancelar la suscripción), descargar el audio propio sesión a sesión.
- **Seguridad**: protección CSRF (cabecera `X-Requested-With: rkbx` en peticiones con cookie),
  límite de intentos por IP en login/registro/enlaces, cabeceras `nosniff`, `X-Frame-Options`.

## Landing

`/` es la landing (`web/landing.html`): solo funciones reales de la app (sin luces). Nombre
«MixReplay» (`BRAND_NAME`), botón de descarga con `DOWNLOAD_URL` («Próximamente» si
falta), y entrar / crear cuenta en `/entrar`. La demo de sesiones usa `web/demo_sessions.json`,
generado con el motor de sesiones de la app y su biblioteca de ejemplo:
`python cloud/tools/make_landing_demo.py` (desde la raíz; hay que rehacerlo si cambia el motor).

## Idiomas

La web está en **español** (`/`, `/entrar`, `/cuenta`…) e **inglés** (`/en/`, `/en/login`, `/en/account`…),
con selector ES · EN en la cabecera. La primera visita a `/` sigue el idioma del navegador. Los
enlaces compartidos (`/s/…`) se ven en el idioma de quien los abre. Las páginas se escriben en
español y se traducen con `rkbx_cloud/web/i18n/<página>.en.json` (la revisión, con
`src/rkbx_practice/review/review.en.json`); los textos legales en inglés son `terms.en.html` y
`privacy.en.html`; los mensajes del servidor, `rkbx_cloud/i18n.py` (`EN`). Al cambiar un texto en
español hay que cambiar su pareja: `pytest tests/test_cloud_i18n.py` avisa de lo que falte.

## Demo pública

`/demo/` enseña una sesión de ejemplo a cualquiera (sin cuenta). Un administrador
(`python -m rkbx_cloud set-admin CORREO`) la sube como cualquier otra y pulsa «★ Usar como demo»
en «Mi cuenta». Usa solo música sin copyright. La landing enseña «▶ Ver demo en directo» cuando
hay una elegida. Todas las revisiones muestran la mesa (knobs y faders que se mueven al
escuchar).

## Probar en local

```bash
pip install -e "./cloud[dev]"          # o: pip install fastapi uvicorn sqlalchemy boto3 httpx
cd cloud
python -m rkbx_cloud serve --port 8000  # SQLite y archivos en cloud/data/ (SECRET_KEY temporal)
```

Abre http://127.0.0.1:8000, crea una cuenta y, en la app: Archivo → «Cuenta en la nube…» con
servidor `http://127.0.0.1:8000` (o `python -m rkbx_practice cloud login --url http://127.0.0.1:8000`).

Tests (desde la raíz del repositorio): `pytest tests/test_cloud.py tests/test_cloud_client.py`.

## Desplegar

1. Servidor en la UE con Docker y un dominio. Decisión del usuario: **VPS con Rocky Linux 9**
   (Hetzner Cloud recomendado); preparación paso a paso en «Servidor Rocky Linux 9», abajo.
2. **Cloudflare R2**: crea un bucket (jurisdicción UE) y un token de API con permiso de lectura y
   escritura en ese bucket → `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`.
   No hace falta CORS (la app sube con PUT fuera del navegador y el reproductor usa `<audio>`).
3. **Paddle**: ver «Configurar Paddle», abajo (primero en *sandbox*).
4. Copia `.env.example` a `cloud/.env`, rellénalo y comprueba los precios:
   `python -m rkbx_cloud prices` y Paddle: `python -m rkbx_cloud paddle check`.
5. `docker compose -f cloud/docker-compose.yml --env-file cloud/.env up -d --build`
   (servidor + PostgreSQL + Caddy con HTTPS automático).
6. Revisa con un abogado `web/terms.html` y `web/privacy.html` (son borradores con huecos entre
   corchetes) antes de abrir el registro.

## Configurar Paddle

Paddle tiene dos cuentas separadas: **sandbox** (pruebas, sin dinero real:
<https://sandbox-vendors.paddle.com>) y **producción** (<https://vendors.paddle.com>). Claves,
precios y avisos de una no valen en la otra: se hace todo una vez en cada una.

1. **A mano, en el panel** (Developer tools → Authentication):
   - *API key* → `PADDLE_API_KEY` (`pdl_sdbx_apikey_…` en sandbox). Permisos: leer y escribir
     Productos, Precios, Notificaciones y Suscripciones; escribir Sesiones del portal del cliente.
   - *Client-side token* → `PADDLE_CLIENT_TOKEN` (`test_…` en sandbox, `live_…` en producción).
   - `PADDLE_ENV=sandbox` (o `production`) y `BASE_URL` con el dominio definitivo en https.
2. **Lo demás lo crea el servidor** con esa API key (no cambia ni archiva nada que ya exista;
   se puede repetir):

   ```bash
   # En el VPS (imprime las líneas que hay que copiar en cloud/.env):
   docker compose -f cloud/docker-compose.yml --env-file cloud/.env run --rm app python -m rkbx_cloud paddle setup
   # O en el PC, desde cloud/ (las guarda directamente en .env):
   python -m rkbx_cloud --env-file .env paddle setup --write
   ```

   - Producto «MixReplay Cloud» (impuesto `standard`; `--tax-category saas` para otro).
   - Un precio mensual en euros por plan, con el importe de `PRICE_NORMAL_EUR` / `PRICE_PRO_EUR`,
     **IVA incluido** (`tax_mode: internal`; la web anuncia el precio final) y cantidad 1 →
     `PADDLE_PRICE_NORMAL`, `PADDLE_PRICE_PRO`.
   - Destino de avisos `BASE_URL/api/paddle/webhook` con los eventos `subscription.*` →
     `PADDLE_WEBHOOK_SECRET`. Necesita un `BASE_URL` https público: con `127.0.0.1` se salta (sin
     avisos los planes no se activan; repítelo al publicar el servidor).
3. **A mano otra vez** (la API no lo permite; `paddle setup` lo recuerda al final):
   - Checkout → Checkout settings → *Default payment link*: `https://TU-DOMINIO/cuenta`.
   - Solo producción: Checkout → *Website approval* (aprobación del dominio), verificación de la
     cuenta y datos de cobro.
4. Reinicia el servidor y comprueba: `python -m rkbx_cloud paddle check` (✓ / ✗ con el motivo).
   En sandbox paga con la tarjeta de prueba 4242 4242 4242 4242 (CVC 100, fecha futura) y mira
   que el plan cambia en «Mi cuenta».

**Cambiar un precio:** cambia `PRICE_*_EUR` y repite `paddle setup`. Crea un precio nuevo; el
antiguo sigue activo en Paddle y quien ya pagaba con él conserva su plan (los precios creados por
`setup` llevan `custom_data.plan`). Archívalo en el panel si no quieres que se use más.

## Servidor Rocky Linux 9

Como root, en un VPS recién creado (Hetzner: imagen Rocky Linux 9 con tu clave SSH):

```bash
dnf -y update && dnf -y install dnf-plugins-core git cronie
systemctl enable --now crond
# Docker oficial (no el podman que trae Rocky)
dnf config-manager --add-repo https://download.docker.com/linux/rhel/docker-ce.repo
dnf -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
# DNS de IPv4 para los contenedores: en Hetzner, /etc/resolv.conf solo trae servidores IPv6 y los
# contenedores (sin IPv6) no los alcanzan («Temporary failure in name resolution» al construir)
mkdir -p /etc/docker
echo '{"dns": ["185.12.64.1", "185.12.64.2", "1.1.1.1"]}' > /etc/docker/daemon.json
systemctl restart docker
# Usuario para desplegar (con sudo y Docker) y SSH solo con clave
useradd -m -G wheel,docker deploy
mkdir -p /home/deploy/.ssh && cp ~/.ssh/authorized_keys /home/deploy/.ssh/
chown -R deploy:deploy /home/deploy/.ssh && chmod 700 /home/deploy/.ssh
passwd deploy        # contraseña para sudo
# (archivo propio en sshd_config.d: la imagen de la nube trae otro que podría volver a permitir contraseñas)
printf 'PasswordAuthentication no\nPermitRootLogin no\nKbdInteractiveAuthentication no\n' > /etc/ssh/sshd_config.d/00-hardening.conf
sshd -t && systemctl restart sshd   # antes, comprueba en otra ventana que entras como deploy
# Cortafuegos (la imagen mínima de Hetzner no trae firewalld)
dnf -y install firewalld
systemctl enable --now firewalld
firewall-cmd --permanent --add-service=ssh --add-service=http --add-service=https && firewall-cmd --reload
# Actualizaciones de seguridad automáticas
dnf -y install dnf-automatic
sed -i 's/^upgrade_type.*/upgrade_type = security/; s/^apply_updates.*/apply_updates = yes/' /etc/dnf/automatic.conf
systemctl enable --now dnf-automatic.timer
```

Después, como `deploy`: `git clone` del repositorio, `cloud/.env` (ver «Desplegar»), comprobar
precios con `docker compose -f cloud/docker-compose.yml --env-file cloud/.env run --rm app python -m
rkbx_cloud prices` y arrancar con el `up -d --build`.

Copia diaria de la base de datos (como `deploy`; guarda 14 días en `~/backups`):

```bash
mkdir -p ~/backups
cat > ~/backup.sh <<'SH'
#!/bin/bash
set -euo pipefail
cd ~/rkbx-practise-tool
docker compose -f cloud/docker-compose.yml --env-file cloud/.env exec -T db pg_dump -U rkbx rkbx \
  | gzip > ~/backups/rkbx-$(date +%F).sql.gz
find ~/backups -name 'rkbx-*.sql.gz' -mtime +14 -delete
SH
chmod +x ~/backup.sh
(crontab -l 2>/dev/null; echo "30 4 * * * $HOME/backup.sh") | crontab -
```

Actualizar: `cd ~/rkbx-practise-tool && git pull && docker compose -f cloud/docker-compose.yml --env-file cloud/.env up -d --build`.

Notas de Rocky:
- **SELinux** se queda activado (`enforcing`). El compose solo usa volúmenes con nombre, que no necesitan
  nada; si algún día se monta una carpeta del servidor, añade `:Z` al montaje.
- **Docker y firewalld:** los puertos publicados por Docker (80 y 443 de Caddy) se abren aunque
  firewalld no los tenga; por eso PostgreSQL no publica ningún puerto. No añadas `ports:` a `db`.
- Si algún contenedor no tiene red tras activar firewalld: `systemctl restart docker`.

## Correo (Brevo)

Decisión del usuario: enviar con **Brevo** (gratis, SMTP) y recibir con Cloudflare Email Routing.
En Brevo: autenticar `mixreplay.com` (DKIM y código de verificación en Cloudflare), remitente
`no-reply@mixreplay.com` y una *SMTP key* (SMTP & API → SMTP). Un solo registro SPF en `@`:
`v=spf1 include:_spf.mx.cloudflare.net include:spf.brevo.com ~all`; DMARC en `_dmarc`:
`v=DMARC1; p=none; rua=mailto:hola@mixreplay.com`. En `cloud/.env`:

```
SMTP_HOST=smtp-relay.brevo.com
SMTP_PORT=587
SMTP_USER=<login SMTP de Brevo>
SMTP_PASSWORD=<SMTP key>
SMTP_FROM=MixReplay <no-reply@mixreplay.com>
```

Hetzner bloquea la salida por los puertos 25 y 465 en cuentas nuevas: usar el 587 (STARTTLS).

## Administración

```bash
python -m rkbx_cloud prices                    # coste máximo de cada plan frente a su precio
python -m rkbx_cloud cleanup                   # limpieza (el servidor ya la hace cada 6 h)
python -m rkbx_cloud set-plan CORREO pro       # plan a mano (free|normal|pro; auto = el de Paddle)
python -m rkbx_cloud reset-password CORREO     # sin correo configurado
python -m rkbx_cloud set-admin CORREO          # puede elegir la demo pública (--off para quitarlo)
python -m rkbx_cloud paddle check              # configuración de Paddle (setup: crea lo que falte)
```

## Configuración

Todo por variables de entorno: ver `.env.example` (precios, límites, almacenamiento, Paddle, SMTP).
El correo (SMTP) es opcional y solo sirve para «He olvidado la contraseña».

## Pendiente de comprobar en real

- Pagos con Paddle *sandbox* (checkout, webhooks, portal y cambio de plan) y `paddle setup|check`:
  implementado según su documentación y probado con webhooks firmados y una API de Paddle simulada,
  sin cuenta real.
- Cloudflare R2 (URLs prefirmadas generadas con boto3 y probadas sin red), PostgreSQL y la imagen
  Docker (no se pudo construir aquí: sin servicio Docker).
- Esquema de base de datos creado con `create_all`; para cambios futuros convendrá Alembic.
