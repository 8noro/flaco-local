# FLACo! Local Plugins

A plugin is a folder that adds stuff to FLACo! without touching its code.

**Heads up:** a plugin runs with the same permissions as the app: it can read and delete files and use the internet.
Only install plugins you wrote yourself or that come from someone you trust.

## Make one

```
plugins/
  my-plugin/        only a-z, 0-9, - and _
    plugin.json     required
    main.py         optional (Python, server side)
    early.js        optional (JavaScript that runs before the app)
    ui.js           optional (JavaScript, interface)
    ui.css          optional (styles)
```

`plugin.json` (`api` is the plugin system version, currently 1):

```json
{"api": 1, "name": "My plugin", "version": "1.0"}
```

## Where it goes

- In the `plugins` folder, where FLACo! is installed (next to `flaco.py`). It is created on first start.
- On Windows that is usually `%LOCALAPPDATA%\Programs\FLACoLocal\plugins\`.
- Since 3.36, yours go in `~/.local/share/flaco-local/addons` (folder button in Plugins). The app's own are kept apart; if two share a name, the higher `version` wins.
- Back up the `plugins` folder before reinstalling the app.

Plugins load on start: after any change, quit FLACo! completely (tray too) and open it again.
To disable one, put `_` in front of its folder name.

## main.py

Define `setup(flaco)`. It is called once on start.

| What | For |
|---|---|
| `flaco.id` | folder name |
| `flaco.folder` | plugin folder |
| `flaco.data_dir` | where to save data (survives plugin updates) |
| `flaco.log(text)` | writes to `flaco.log` |
| `flaco.on(event, function)` | listens for an event |
| `@flaco.route("/path", methods=("GET",))` | creates `/_plugins/<id>/path` (Flask) |
| `flaco.app` | the Flask app, for advanced cases (may break between versions) |

## Events

| Event | When | Arguments |
|---|---|---|
| `start` | the app finished starting | none |
| `track` | the track changed | `state` |
| `play` / `pause` | playback started or stopped | `state` |
| `dvd_open` | a DVD was opened (Windows only) | `device` |
| `dvd_close` | the DVD was closed (Windows only) | none |

Events run on another thread and don't slow the app down.

## Change the interface

- `ui.js` is injected into the web interface as a regular script. Talk to your `main.py` with `fetch('/_plugins/<id>/...')`.
- Wrap your code in `(() => { ... })();` so you don't overwrite the app's variables.
- `ui.js` can touch the whole DOM and replace the app's global functions.
- `ui.css` overrides any style.
- `early.js` can intercept things before the app starts (`fetch`, events, etc.).
- `ui.js` does not show on top of the DVD player, which is a native window.

## DVD player (Windows)

| What | For |
|---|---|
| `flaco.dvd_button(text, f)` | top right button; `f(osd)` |
| `flaco.dvd_key("N", f)` | key (can override the app's keys); `f(screen)` |
| `flaco.dvd_draw(f)` | draw on top; `f(canvas, osd)` |
| `flaco.filter("dvd_time_text", f)` | time text; `f(text, osd)` |
| `flaco.filter("dvd_seek_label", f)` | seek bar label; `f(text, osd, chapter)` |

`osd.screen.player.mp` is the libVLC player and `osd.chapter` the chapter (starting at 0).

## Patch anything else

`flaco.patch("module:Class", "method", wrapper)` wraps or replaces app functions:

```python
def no_guide(original, osd, *args):
    original(osd, *args)
    osd.guide = False

flaco.patch("local.osd:Osd", "start", no_guide)
```

You also get `flaco.module(name)` and `flaco.app` (routes, `before_request`, `view_functions`).
Internal names can change between versions and a patch can break the app. If it does,
put `_` in front of the plugin folder.

## Settings

Add `"settings"` to `plugin.json` and a "Configure" button shows up:

```json
"settings": [{"key": "enabled", "type": "bool", "label": "Enabled", "default": true}]
```

- Types: `text`, `bool`, `number`, `select` (with `"options": [{"value": "a", "label": "A"}]`). `help` is optional.
- `flaco.settings()` returns the values and `flaco.on_settings(function)` tells you when they are saved.
- If your plugin starts threads, stop them in `flaco.on_unload(function)` so it can update without a restart.

## Themes

A theme is a `.flacth` file (the same zip as a `.flacpl`) with `"type": "theme"`: colors, CSS, assets and, optionally, a `ui.js`. It runs no Python.

```json
{"api": 1, "type": "theme", "name": "Marea", "version": "1.0", "min_app": "3.73", "base": "dark",
 "colors": {"bg": "#0a141c", "s1": "#101e29", "s2": "#182a38", "s3": "#24394a",
            "tx": "#e8f4f8", "mu": "#8fabb9", "acc": "#3fd0c9"}}
```

- Colors are `#rrggbb`: `bg` background, `s1` to `s3` surfaces, `tx` text, `mu` secondary text, `acc` accent (leave it out to keep the cover color), `like`.
- `base` is `dark`, `light` or `auto` (keeps the theme the person picked in Settings). The store preview is drawn from the colors.
- Optional `theme.css` (next to `plugin.json`) for anything else; `url(...)` works with files in the package.
- Optional `ui.js` for new elements and behavior. It runs only while the theme is active, with the same access as a plugin's `ui.js`: the person is warned before installing, switching to or from the theme asks to reload, and its store entry needs `"js": true`.
- One theme is active at a time. Themes without `ui.js` change without reloading.

## Native code (Rust)

Plugins and themes can ship a native program. See [NATIVO.md](./NATIVO.md).

## Publish it in the store

- **Requirements:** `"os": ["windows"]` (or `linux`, `macos`; leave it out to support all) and `"min_app": "3.46"`.
- **Icon:** square `icon.svg` inside the plugin and in `media/<id>/`.
- **Info in `plugin.json`:** `"author"`, `"author_url"` (https), `"created"` and `"updated"` (YYYY-MM-DD), `"description"`.
- **Several authors:** `"authors": [{"name": "Ana", "url": "https://..."}]`
- **Links:** `"links": [{"label": "Code", "url": "https://..."}]`
- Authors and links can also go in `media/<id>/credits.json`, which takes priority.
- **In the store repo:** `media/<id>/about.md` (headings, lists, bold and links) and screenshots (png, jpg, webp or gif, up to 5 MB, shown in alphabetical order). Then run `build.py` and push.

Uninstalling removes the plugin and its data.

## Examples and help

- Copy `ejemplos/contador-dvd.flacpl` into the plugins folder: it shows how many times you opened a DVD.
- `plugins/nombres-capitulos` adds a DVD button (and the N key) to name each chapter.
- If something fails, the error goes to `flaco.log` and the app keeps running. `/_plugins` lists the loaded plugins.