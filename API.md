# FLACo! Local API

See what's playing and control it from your own apps: Polybar, Stream Deck, scripts, OBS overlays, Home Assistant and more.

## Quick start

Use the included command:

```bash
flaco-local-ctl now
flaco-local-ctl next
flaco-local-ctl volume +0.05
flaco-local-ctl search daft punk
flaco-local-ctl events
```

- **Polybar:** `exec = flaco-local-ctl now`
- **Hyprland / KDE:** bind a shortcut to `flaco-local-ctl toggle`

Or call it over HTTP (fish):

```fish
set F ~/.config/flaco-local/api.json
set T (jq -r .token $F); set U (jq -r .url $F)
curl -H "Authorization: Bearer $T" $U/v1/status
curl -X POST -H "Authorization: Bearer $T" "$U/v1/seek?delta=10"
curl -X POST -H "Authorization: Bearer $T" -d '{"volume":0.4}' $U/v1/volume
```

## The rules

- Listens only on `127.0.0.1` / `::1`, port **7392** by default (change it in *Ajustes → API local*).
- **Every** request needs the token: `Authorization: Bearer <token>`, `X-Flaco-Token: <token>` or `?token=<token>`.
- Token and port are in `~/.config/flaco-local/api.json` (Linux, 0600 permissions). You can also see and copy them in *Ajustes*.
- Requests with an `Origin` header (web pages) are rejected unless listed in `api.origins` in `config.json`. So are requests with a non-local `Host`.
- Parameters go in a JSON body or in the query (`POST /v1/seek?delta=10`).
- Replies are `{"ok":true,...}` or `{"ok":false,"error":"..."}` (401 bad token, 409 the player can't do that now, 503 the window hasn't loaded).

## Read

| Request | Returns |
|---|---|
| `GET /v1/ping` | app version |
| `GET /v1/status` | `ready, id, title, artist, album, album_id, dur, pos, playing, vol, shuffle, repeat (0/1/2), liked, idx, qlen, server ("local"), online, offline, cover, at` |
| `GET /v1/queue` | `idx` and up to 500 queued tracks |
| `GET /v1/search?q=text` | `artists, albums, tracks` |
| `GET /v1/cover/<album_id>` | the cover (its address comes in `cover`; needs the token too) |
| `GET /v1/events` | Server-Sent Events: `status` (when something changes) and `sync` (about every 10 s). Work out the position from `pos` + `at` |

## Control (`POST`)

| Request | Parameters |
|---|---|
| `/v1/play` `/v1/pause` `/v1/toggle` `/v1/next` `/v1/prev` | none |
| `/v1/seek` | `position` (s), `delta` (±s) or `percent` |
| `/v1/volume` | `volume` (0–1), `delta` or `mute` (true/false) |
| `/v1/shuffle` | `on` (omit to toggle) |
| `/v1/repeat` | `mode`: `off`, `all`, `one` (omit to cycle) |
| `/v1/like` | `on` (omit to toggle) |
| `/v1/play-track` | `id` or `ids` (list) and `start` |
| `/v1/play-album` | `id`, `shuffle` |
| `/v1/play-playlist` | `id`, `shuffle` |
| `/v1/queue-add` | `id` or `ids`, `next` (true = play next) |
| `/v1/window` | `action`: `show`, `hide`, `toggle` |

Same routes as FLACo! Desktop (port 7391), so both can be open at once. There is no `/v1/server` (it replies 409).