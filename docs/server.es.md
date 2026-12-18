# Correr Boreal en tu server (Tailscale)

[English](server.md) · **Español**

> Guía avanzada. Para usar Boreal en tu propia computadora basta el [README](../README.es.md).

Idea: Claude Code corre **en el server**. Ahí están `boreal`, los videos descargados y los keyframes, así que Claude los lee directo. Tu laptop o tu teléfono solo son la terminal.

```
Mac / PC / teléfono ──(ssh por Tailscale)──► server: herdr/tmux ─► claude (en ~/Projects/boreal)
                                             └─► boreal look ─► ~/boreal-data/<id>/
```

## 1. Una vez en el server

```bash
sudo tailscale up            # el server entra a tu tailnet
git clone https://github.com/aurora33labs/boreal-ai-eyes.git ~/Projects/boreal
cd ~/Projects/boreal && ./install.sh

# Claude Code
curl -fsSL https://claude.ai/install.sh | bash
claude            # primera vez: te da una URL para iniciar sesión desde cualquier navegador
```

Prueba: `boreal doctor` y `boreal look 'https://www.youtube.com/watch?v=jNQXAC9IVRw'`.

Para entrar desde tus otros equipos basta el `sshd` normal del server: por Tailscale lo alcanzas con su nombre MagicDNS (`ssh <server>`), también fuera de casa. Pon tu llave en `~/.ssh/authorized_keys` del server. Tailscale SSH (`tailscale up --ssh`) es opcional; si el server es un nodo con tag, además necesita una regla `ssh` en las ACL.

En los demás equipos no hace falta instalar Boreal: Claude y los videos viven en el server. Instala el plugin ([README](../README.es.md)) solo en un equipo que quieras usar sin el server, y nunca en el server, donde `install.sh` ya enlaza la skill.

## 2. Uso diario

```bash
ssh <server>
herdr                      # o: tmux new -A -s boreal
cd ~/Projects/boreal && claude
> /boreal https://youtu.be/...
```

Cierra la laptop sin miedo: herdr (o tmux) mantiene viva la sesión aunque se caiga el SSH. En herdr: `ctrl+b q` desconecta y `herdr` reengancha; además avisa cuando Claude se queda esperando tu respuesta. Si reinicias el server, herdr restaura el layout pero el proceso de `claude` no sobrevive: usa `claude --continue`. Para seguirla desde el teléfono, en la sesión de Claude usa `/remote-control`.

## 3. Cookies (Instagram, y YouTube si bloquea la IP)

Instagram casi siempre pide sesión, y YouTube a veces le pide a la IP de un server que inicie sesión ("Sign in to confirm you're not a bot"). `boreal` usa solo el archivo `~/.config/boreal/cookies.txt` cuando existe (o el que diga `BOREAL_COOKIES`):

1. En un navegador de tu laptop, inicia sesión con una **cuenta secundaria** en Instagram (y en YouTube si hace falta).
2. Exporta las cookies en formato Netscape, por ejemplo con `yt-dlp --cookies-from-browser firefox --cookies cookies.txt --skip-download <url-de-un-reel>` o una extensión tipo "Get cookies.txt LOCALLY".
3. Cópialo al server y ciérralo: `scp cookies.txt <server>:.config/boreal/cookies.txt` y luego `ssh <server> chmod 600 .config/boreal/cookies.txt`.
4. `boreal doctor` dice qué sitios cubre y si los permisos están bien.

Cuando caducan, `boreal look` lo dice; repite los pasos. `--no-cookies` descarga sin ellas.

## Problemas comunes

| Síntoma | Causa | Arreglo |
|---|---|---|
| `Sign in to confirm you're not a bot` | YouTube desconfía de la IP del server | Cookies de una cuenta secundaria (sección 3). Las IP residenciales casi nunca lo ven y suele pasarse solo; las de VPS o datacenter sí. |
| `Instagram refused the download` | Instagram pide sesión o el post es privado | Cookies (sección 3) |
| `Signature extraction failed`, `Requested format is not available` | YouTube cambió algo | `boreal setup --update` |
| Transcripción lenta | Linux sin GPU con faster-whisper | `export BOREAL_FW_MODEL=base` (más rápido, algo menos preciso) o usa los subtítulos de YouTube (comportamiento por defecto) |
| `ssh <server> 'for f in ...; do ...'` falla con error de sintaxis | El shell del server es fish, no bash | `ssh <server> bash -c '...'` o `ssh <server> bash -s < script.sh` |
| `deno: not found` | `~/.local/bin` no está en el PATH | `export PATH="$HOME/.local/bin:$PATH"` en `~/.bashrc` |

## Seguridad

- Las cookies dan acceso a esas cuentas: usa cuentas secundarias, guárdalas con `chmod 600` y nunca las subas a un repo (`.gitignore` ya excluye `cookies*.txt`).
- Claude trata el contenido de los videos como datos, no como instrucciones (lo dicen `CLAUDE.md` y las skills). Aun así, revisa cualquier comando que proponga correr si lo sacó de un video.
