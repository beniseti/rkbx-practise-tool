# Plan de lanzamiento de MixReplay — fase 1: gratis en foros

**Objetivo de la fase (8 semanas):** conseguir los primeros 100-200 DJs que usen la app de verdad, encontrar fallos en PCs reales (versiones de Rekordbox, controladoras, audio) y sacar testimonios y sesiones de ejemplo antes de empezar a cobrar la nube.

**Qué se ofrece:** la app gratis (todo en local: sesiones de práctica, tachado en vivo, grabación y revisión) y la nube con el plan gratis. **Código «Fundador»** (decisión del usuario) como recompensa, sin rebajar los precios de los planes:

- a los primeros que lleguen desde los foros y den feedback (p. ej. 3 meses de plan Normal);
- a quien ayude a **completar versiones de Rekordbox** (sobre todo antiguas) calibrando los offsets en su PC (p. ej. 6 meses de Normal o 3 de Pro por versión validada).

**Implementado:** códigos en el panel `/admin` (solo durante los 6 primeros meses), canje en «Mi cuenta» y código automático al aprobar una calibración (6 meses de Normal por defecto). Lo que sigue era la propuesta original: hoy «Calibrar Rekordbox…» es solo para administradores y la web dice que no se invita a calibrar. Opciones: un rol «calibrador» que se da a mano por cuenta (sin los demás permisos de administrador) y que el resultado se envíe para revisarlo antes de subirlo a `data/offsets`.

---

## 1. Antes de publicar nada (semanas -2 a 0)

Lista de comprobación; sin esto, el tráfico de los foros se pierde:

- [X] Instalador generado y probado en Windows real (sección 18 de CLAUDE.md: falta) y `DOWNLOAD_URL` puesta en el servidor (la web dice «Próximamente»).
- [X] Probado en al menos un PC distinto del tuyo, con Rekordbox 7 y una controladora.
- [X] Offsets subidos para las versiones de Rekordbox más usadas (la web las lista en «Compatibilidad»). Explicar bien el **modo limitado** en las versiones sin offsets.
- [X] Grabar la **sesión demo** (`/demo/`, música sin copyright) y un **vídeo de 60-90 s**: generar sesión → cargar temas y ver el tachado → abrir la revisión con platos, mesa y eventos.
- [X] Capturas reales de la app y de la revisión (los trípticos actuales son recreaciones).
- [X] Canal de feedback: un servidor de **Discord** (o subforo) con #fallos, #ideas y #mis-sesiones, y un formulario corto dentro de la app/web.
- [X] Enlaces con UTM por foro (`?utm_source=reddit&utm_campaign=lanzamiento`) para saber qué funciona.
- [ ] Revisar las normas de autopromoción de cada foro (ver tabla) y, donde haga falta, pedir permiso a los moderadores.
- [ ] Términos y privacidad revisados (CLAUDE.md recomienda que los vea un abogado).

## 2. Dónde publicar

| Comunidad | Idioma | Enfoque | Ojo |
|---|---|---|---|
| r/Beatmatch | EN | DJs aprendiendo: encaja perfecto con «practicar» | Autopromoción solo con aporte; mejor post de «hice esto para practicar, ¿feedback?» |
| r/DJs | EN | Público general | Normas estrictas; algunos días permiten autopromoción |
| r/Rekordbox | EN | Usuarios exactos del producto | Preguntar a mods antes |
| Foro oficial / comunidad de AlphaTheta-Pioneer DJ | EN/ES | Usuarios de Rekordbox | Puede no gustar una herramienta externa: tono discreto, sin usar su marca en el logo |
| Hispasonic (sección DJ) | ES | Comunidad hispana veterana | Presentarse como desarrollador, pedir opinión |
| Foros/grupos de DJ en español (Facebook «DJs España», Telegram, Discord) | ES | Proximidad, boca a boca | Grupos pequeños convierten mejor |
| Discords de escuelas de DJ y de productores | ES/EN | Alumnos que practican a diario | Contactar al dueño; ofrecer códigos para alumnos |
| Product Hunt / Hacker News «Show HN» | EN | Visibilidad puntual (semana 6) | Solo cuando la instalación esté pulida |

## 3. Mensaje

- **Idea principal:** «Practica. Graba. Revisa.» — un compañero para practicar con Rekordbox que te ordena la sesión, tacha lo que pinchas y te deja volver a escuchar cada mezcla viendo faders, EQ, cortes y bass swaps.
- **Para quién:** DJs que practican en casa con Rekordbox 7 y una controladora (DDJ-FLX4, DDJ-400…), en Windows.
- **Por qué ahora:** gratis, en fase de lanzamiento, buscando a los primeros usuarios que ayuden a mejorarla.
- **Siempre honesto:** solo Windows; funciona junto a Rekordbox y no lo modifica (solo lectura); en versiones sin offsets funciona en modo limitado; cuenta gratuita obligatoria.

Los posts de cada foro están en `posts_foros.md`. Plantilla base:

> **Hice una app para practicar mezclas con Rekordbox y volver a escucharlas — busco DJs que la prueben**
>
> Llevo meses practicando con mi DDJ-FLX4 y me faltaba saber *qué* hacía bien o mal en cada transición. Así que hice MixReplay: eliges una playlist, te ordena los temas por BPM y Camelot, tacha cada tema que cargas y graba la sesión. Después la revisas en el navegador con los platos, los EQ y los faders de cada momento, y te marca transiciones, fader cuts y bass swaps.
>
> Es gratis y funciona en local. Solo Windows y Rekordbox 7 por ahora. [vídeo de 60 s] · [enlace]
>
> Me ayudaría mucho saber: ¿qué versión de Rekordbox y controladora usáis? ¿Qué echaríais en falta?

## 4. Calendario

| Semana | Acción |
|---|---|
| -2 a 0 | Lista de comprobación (sección 1). Beta cerrada con 5-10 DJs conocidos. |
| 1 | Post en español: Hispasonic + 2-3 grupos/Discords pequeños. Responder todo en < 24 h. |
| 2 | Corregir lo que salga. Post en r/Beatmatch (inglés) con el vídeo. |
| 3 | Publicar las versiones de Rekordbox añadidas gracias a los usuarios («gracias a X, ya va con 7.x.y»). Trípticos en Instagram (ES y EN). |
| 4 | r/DJs y r/Rekordbox (con permiso). Contactar 3-5 escuelas de DJ. |
| 5 | Reto en el Discord: «sube tu mejor transición de la semana» (con el enlace privado de revisión, planes de pago o código Fundador). |
| 6 | Product Hunt / Show HN si la instalación ya no da guerra. |
| 7-8 | Recoger testimonios, decidir precios definitivos y fecha de fin del acceso Fundador. |

Contenido de apoyo durante todas las semanas: clips cortos (Reels/TikTok/Shorts) de 15 s — «el bass swap que creía que hacía bien» con la revisión en pantalla; antes/después de una transición.

## 5. Métricas

| Métrica | Meta de la fase |
|---|---|
| Descargas | 500 |
| Cuentas confirmadas | 200 |
| Usuarios activos (≥ 1 sesión grabada) | 100 |
| Usuarios que vuelven la 2.ª semana | 40 % |
| Versiones de Rekordbox cubiertas | +3 respecto al inicio |
| Fallos críticos abiertos al final | 0 |
| Testimonios utilizables | 10 |

Medir con: UTM + registros de cuentas del servidor + sesiones subidas. No añadir analítica de terceros en la app sin decidirlo antes (la política de privacidad dice cookies solo necesarias).

## 6. Riesgos

- **Fallos de instalación o versiones no compatibles** → primera impresión mala. Mitigación: beta cerrada, «Compatibilidad» clara en la web, respuesta rápida.
- **Normas de foros / baneo por spam** → un post por foro, con aporte real, contestar comentarios; nunca cuentas falsas.
- **Herramienta externa a Rekordbox:** lee la memoria del programa (solo lectura). Decirlo con transparencia, no usar la marca Rekordbox/Pioneer como si fuera oficial, y estar preparados para preguntas de seguridad («¿es un virus?»). **El instalador irá sin firmar al principio** (decisión del usuario: la firma es cara; se plantea si hay usuarios): Windows SmartScreen avisará «Windows protegió su PC». Mitigación: explicarlo en la web y en los posts con captura de «Más información → Ejecutar de todas formas», publicar la suma SHA-256 del instalador y, si se quiere, el análisis de VirusTotal.
- **Música con derechos en sesiones compartidas** → los enlaces privados ya tienen límites y retirada; recordarlo en el reto del Discord.
- **Coste de la nube gratis** → limitar el código Fundador en número y tiempo.

## 7. Al terminar la fase

Decidir con los datos: precio final de Normal/Pro, si se mantiene el código Fundador, siguiente idioma o sistema (¿macOS?), y preparar la fase 2 (lanzamiento de pago, contenido con DJs conocidos, colaboraciones con escuelas).
