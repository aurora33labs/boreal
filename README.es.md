![Boreal: ojos para que las IA vean videos](docs/img/boreal-hero.gif)

<p align="center"><a href="README.md">English</a> · <b>Español</b></p>

# Boreal

Ojos para que las IA vean videos. Pega un enlace de YouTube, Instagram, TikTok, X, Vimeo o Pinterest, o dale un archivo de video, y tu IA lo puede ver: lee la transcripción, mira los fotogramas clave y ve dónde se mueve algo en pantalla. Con eso lo resume, responde tus preguntas o saca los pasos de un tutorial.

Todo corre en tu computadora. No usa APIs de pago ni pide crear cuentas.

![De un video a lo que responde tu IA: transcripción, fotogramas y mapa de movimiento](docs/img/boreal-pipeline.png)

> **Dónde funciona:** Boreal es una herramienta de línea de comandos, así que la puede usar cualquier agente de IA que corra comandos en tu computadora y abra imágenes: [Claude Code](https://claude.com/claude-code), Codex, Gemini CLI, Cursor y otros. La instalación con un prompt y la skill lista para usar están hechas y probadas para Claude Code. Las apps de chat que no corren comandos en tu computadora (claude.ai, ChatGPT o Gemini en la web, las apps del teléfono) no pueden usarla.

## Instálalo con un prompt

Pega esto en tu agente (Claude Code, Codex…) y lo instala todo, preguntándote antes de tocar tu sistema:

```text
Instálame Boreal siguiendo https://github.com/aurora33labs/boreal-ai-eyes/blob/main/INSTALL.md. Muéstrame cada comando antes de correr algo que instale paquetes del sistema.
```

El agente instala `uv`, el comando `boreal`, ffmpeg, yt-dlp y un Whisper local (más el plugin, en Claude Code), y lo prueba con un video corto. Al terminar, reinicia tu agente.

## Instálalo a mano

1. Instala [uv](https://docs.astral.sh/uv/getting-started/installation/):
   - macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
2. Instala Boreal y lo que usa:
   ```bash
   uv tool install git+https://github.com/aurora33labs/boreal-ai-eyes
   boreal setup     # instala ffmpeg, yt-dlp, deno y Whisper; muestra los comandos y pregunta antes
   boreal doctor    # revisa que todo esté en su lugar
   ```
3. Enséñale a tu agente a usarlo:
   - **Claude Code:** agrega la skill.
     ```bash
     claude plugin marketplace add aurora33labs/boreal-ai-eyes
     claude plugin install boreal@boreal
     ```
   - **Otros agentes:** indícales [skills/boreal/SKILL.md](skills/boreal/SKILL.md), las instrucciones en texto para ver un video. O pídeselo directo: "corre `boreal look <enlace>`, lee el `index.md` que escribe y abre las imágenes que lista".

`boreal setup` usa winget en Windows, Homebrew en macOS y pacman, apt o dnf en Linux. Boreal está probado en Linux; en macOS y Windows la instalación está escrita pero todavía no se prueba en equipos reales. Si lo pruebas ahí, [cuéntanos cómo te fue](https://github.com/aurora33labs/boreal-ai-eyes/issues).

## Úsalo

Pega un enlace en tu agente y pide:

```text
mira https://youtu.be/VIDEO y dime cómo configura X
resume este reel en pasos: https://www.instagram.com/reel/…
revisa mi render, busca fallos: ~/renders/mi-video.mp4
```

En Claude Code la skill se carga sola cuando compartes un video; también la puedes llamar por nombre: `/boreal:boreal <enlace>`.

### Instagram

Instagram casi siempre pide una sesión iniciada. Exporta las cookies de una **cuenta secundaria** en formato Netscape a `~/.config/boreal/cookies.txt` y déjalas con `chmod 600`. Boreal usa ese archivo por su cuenta, y `boreal doctor` te dice qué sitios cubre. Los pasos están en [docs/server.es.md](docs/server.es.md#3-cookies-instagram-y-youtube-si-bloquea-la-ip).

## Cómo funciona

```
URL ─► yt-dlp ─┬─► subtítulos (manuales o automáticos) ───────────┐
               ├─► audio ─► Whisper local (si no hay subtítulos) ─┤─► transcript.md
               └─► video ─► ffmpeg (cambios de escena) ─► frames/*.jpg + frames.md
                                                       │
                              tu IA lee todo ─► responde / resume / revisa
```

Quien ve el video es tu IA: Boreal solo prepara el material. Usa los subtítulos del sitio cuando existen, y Whisper en tu computadora cuando no. La salida va a `~/boreal-data/<id>/` (cámbiala con `BOREAL_DIR`): `index.md`, `transcript.md`, `frames.md`, `frames/`, `activity.md` y `focus.md`.

- **Dónde poner atención:** `activity.md` es un mapa segundo a segundo de cuánto se mueve la imagen y qué se oye (voz, música, silencio), más las frases donde el autor señala la pantalla ("como pueden ver"). Los 3 momentos más intensos se extraen a 4 fps como **hojas de contacto** (cuadrículas de 4x3 con su tiempo) que la IA abre para ver el movimiento.
- **Storyboard y tramos:** Boreal arma un **storyboard** del video completo (unos 100 cuadros en hojas de 5x4) que la IA mira primero para distinguir una lección de un b-roll, un recorte de noticias o una venta. También descarta los cuadros vacíos de los fundidos.
- **Caché:** el video (720p, AV1 si existe) y el audio se guardan en `<id>/media/` hasta que pasan 15 días sin usarse (`BOREAL_CACHE_DAYS`). `--no-cache` los borra al terminar.

### Usarlo tú directamente

```bash
boreal look URL                               # transcripción + fotogramas
boreal look URL --no-frames                   # solo transcripción (rápido)
boreal look URL --max-frames 60 --interval 15 # tutoriales con mucho código en pantalla
boreal look URL --whisper                     # ignora los subtítulos del sitio
boreal look URL --focus 1:20-1:35             # cuadros densos + hojas de contacto de un tramo
boreal look URL --burst 0:12-0:16             # cuadros sueltos a resolución completa (detalle fino)
boreal look ~/renders/mi-video.mp4            # un archivo local
boreal look -h                                # todas las opciones
```

`boreal ver` es lo mismo que `boreal look`. `--cookies ARCHIVO` usa otro archivo de cookies y `--no-cookies` ninguno.

## Mantenimiento

- Los sitios cambian y a veces rompen yt-dlp. Si fallan las descargas, corre `boreal setup --update`.
- Para actualizar Boreal: `uv tool upgrade boreal33`. El plugin se actualiza solo.

## Para desarrolladores

```bash
git clone https://github.com/aurora33labs/boreal-ai-eyes.git && cd boreal-ai-eyes
./install.sh
```

Corre `boreal setup`, deja `boreal` en `~/.local/bin` y enlaza la skill en `${CLAUDE_CONFIG_DIR:-~/.claude}/skills`. Funciona con el `python3` del sistema, sin instalar nada más. No instales también el plugin en ese equipo, o la skill aparece dos veces.

**Avanzado:** para tener Boreal en un server de casa y usarlo desde tus otros equipos por Tailscale, ve [docs/server.es.md](docs/server.es.md).

## Aviso

Descargar contenido puede ir contra los términos de servicio de YouTube, Instagram y otros sitios. Boreal está pensado para estudio personal: no redistribuyas lo descargado.

## Licencia

Copyright (C) 2026 Aurora33

Boreal es software libre: puedes redistribuirlo y modificarlo bajo los términos de la [GNU Affero General Public License v3.0](LICENSE). Si lo ofreces como servicio por red, debes publicar el código fuente de tu versión.
