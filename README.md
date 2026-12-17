![Boreal: los ojos de Claude para videos](docs/img/boreal-hero.jpg)

# Boreal

Los ojos de Claude para videos: `boreal look` (o `boreal ver`, es lo mismo) convierte un video de YouTube, Instagram, TikTok, X, Vimeo, Pinterest (cualquier sitio que lea yt-dlp) o un archivo local en material que Claude puede estudiar: transcript con timestamps, keyframes que abre como imágenes y un mapa de lo que se mueve en pantalla. No necesita APIs de pago; todo corre en local.

![De un video a lo que Claude responde: transcript, keyframes y mapa de movimiento](docs/img/boreal-pipeline.png)

```
URL ─► yt-dlp ─┬─► subtítulos (manuales o automáticos) ───────────┐
               ├─► audio ─► Whisper local (si no hay subtítulos) ─┤─► transcript.md
               └─► video ─► ffmpeg (cambios de escena) ─► frames/*.jpg + frames.md
                                                       │
                              Claude lee todo ─► responde / resume / revisa
```

## Instalación

Con [uv](https://docs.astral.sh/uv/) (Windows, macOS y Linux):

```bash
uv tool install git+https://github.com/aurora33labs/boreal
boreal setup     # instala ffmpeg, yt-dlp, deno y Whisper con el gestor de tu sistema
boreal doctor    # revisa que todo esté en su lugar
```

`boreal setup` usa winget en Windows, Homebrew en macOS y pacman, apt o dnf en Linux; te muestra los comandos y pregunta antes de correrlos. Whisper es `mlx-whisper` en Apple Silicon y `faster-whisper` bajo demanda en lo demás. Si YouTube deja de descargar: `boreal setup --update`. Para actualizar Boreal: `uv tool upgrade boreal33`.

Para trabajar en el repo (con la skill de Claude Code enlazada):

```bash
git clone https://github.com/aurora33labs/boreal.git && cd boreal
./install.sh
```

Corre `boreal setup`, deja `boreal` en `~/.local/bin` y enlaza la skill en `${CLAUDE_CONFIG_DIR:-~/.claude}/skills`. Funciona con el `python3` del sistema, sin instalar nada de Python.

Si no quieres clonar, instala la skill como plugin de Claude Code. En `~/.claude/settings.json`:

```json
"extraKnownMarketplaces": {
  "boreal": { "source": { "source": "github", "repo": "aurora33labs/boreal" }, "autoUpdate": true }
},
"enabledPlugins": { "boreal@boreal": true }
```

El plugin trae solo la skill; para ver videos ese equipo igual necesita `boreal`. No actives el plugin en el equipo donde corriste `./install.sh`, o la skill aparece dos veces.

## Uso desde Claude Code

![El ojo de Boreal](docs/img/boreal-eye.png)

```
/boreal https://youtu.be/VIDEO                resume, responde preguntas, extrae pasos
/boreal https://www.instagram.com/reel/…      lo mismo con un reel
```

O sin escribir el comando: pega el enlace y pide "mira este video y dime cómo configura X" o "resume este tutorial en pasos".

## Uso directo

```bash
boreal look URL                               # transcript + keyframes
boreal look URL --no-frames                   # solo transcript (rápido)
boreal look URL --max-frames 60 --interval 15 # tutoriales con mucho código en pantalla
boreal look URL --whisper                     # ignora los subtítulos de YouTube
boreal look URL --focus 1:20-1:35             # frames densos + hojas de contacto de un tramo
boreal look URL --burst 0:12-0:16             # cuadros sueltos a resolución completa (detalle fino)
boreal look ~/renders/mi-video.mp4            # un archivo local (tu render, para revisarlo)
```

Instagram, TikTok, X, Vimeo y Pinterest funcionan igual (vía yt-dlp).

### Cookies

Instagram casi siempre pide sesión, y YouTube a veces se la pide a la IP de un server. Si existe `~/.config/boreal/cookies.txt` (o el archivo que diga `BOREAL_COOKIES`), `boreal` lo usa solo; `boreal doctor` dice qué sitios cubre. Exporta las cookies de una **cuenta secundaria** en formato Netscape y déjalas con `chmod 600`; los pasos están en [docs/server.md](docs/server.md#3-cookies-instagram-y-youtube-si-bloquea-la-ip). `--cookies FILE` usa otro archivo y `--no-cookies` ninguno.

Salida en `~/boreal-data/<id>/` (cámbiala con `BOREAL_DIR`): `index.md`, `transcript.md`, `frames.md`, `frames/`, `activity.md` y `focus.md`.

### Dónde poner atención

`activity.md` es un mapa segundo a segundo de cuánto se mueve la imagen y qué suena (voz, música, silencio, picos de sonido), más las frases donde el autor señala la pantalla. De ahí salen las **zonas calientes**: movimiento sin voz, animación fuerte o "como pueden ver". Las 3 mejores se extraen solas a 4 fps como **hojas de contacto** (cuadrículas 4x3 con timestamp), que Claude abre para ver el movimiento; otras se piden con `--focus`.

### Storyboard y tramos

El movimiento solo no distingue una lección de un b-roll de noticias. Por eso Boreal también:
- arma un **storyboard** del video completo (unos 100 cuadros en hojas de 5x4) que Claude mira primero y con el que marca qué es cada tramo (`--segments "0:00-1:09 contexto; 1:09-3:13 tutorial"`);
- lee qué hace la **narración**: pasos en un programa (sube la zona), otras voces o música de fondo (montaje, baja), venta de cursos o packs (promo, baja);
- descarta los **cuadros vacíos** de fundidos y toma el cuadro cuando la toma ya se asentó.

### Caché del video

El video (720p, AV1 si existe) y el audio se guardan en `<id>/media/`. Se borran cuando pasan 15 días sin usarlos (`BOREAL_CACHE_DAYS`); cada uso reinicia el plazo. `--no-cache` los borra al terminar.

## Server propio por Tailscale

Ver [docs/server.md](docs/server.md): Claude Code corre en el server, y tú te conectas por `ssh` + herdr o `tmux` (o `/remote-control` desde el teléfono).

## Mantenimiento

YouTube rompe yt-dlp de vez en cuando. Si fallan las descargas, corre `boreal setup --update`.

## Aviso

Descargar contenido puede ir contra los términos de servicio de YouTube, Instagram y otros sitios. Boreal está pensado para estudio personal: no redistribuyas lo descargado.

## Licencia

Copyright (C) 2026 Aurora33

Boreal es software libre: puedes redistribuirlo y modificarlo bajo los términos de la [GNU Affero General Public License v3.0](LICENSE). Si lo ofreces como servicio por red, debes publicar el código fuente de tu versión.

![BOREAL en pixel art sobre una aurora ASCII](docs/img/boreal-banner.png)
