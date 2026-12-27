# Plugins de FLACo! Local

Un plugin es una carpeta que agrega cosas a FLACo! sin tocar su código.

**Ojo:** un plugin corre con los mismos permisos que la app: puede leer y borrar archivos y usar internet.
Instalá solo los que hayas escrito vos o de alguien en quien confíes.

## Dónde van
En la carpeta `plugins`, dentro de donde está instalado FLACo! (al lado de `flaco.py`). Se crea sola al arrancar.
En Windows suele ser `%LOCALAPPDATA%\Programs\FLACoLocal\plugins\`.
Si reinstalás la app, guardá antes una copia de esa carpeta.

Se cargan al arrancar: después de cualquier cambio, cerrá FLACo! del todo (también de la bandeja) y abrilo de nuevo.
Para desactivar uno, poné `_` delante del nombre de la carpeta.

Desde 3.36 los tuyos van en `~/.local/share/flaco-local/addons` (botón de la carpeta en Plugins). Los de la app quedan aparte; con el mismo nombre gana la `version` más alta.

## Estructura
    plugins/
      mi-plugin/        solo a-z, 0-9, - y _
        plugin.json     obligatorio
        main.py         opcional (Python, parte del servidor)
        early.js        opcional (JavaScript que corre antes que la app)
        ui.js           opcional (JavaScript, parte de la interfaz)
        ui.css          opcional (estilos)

`plugin.json`:

    {"api": 1, "name": "Mi plugin", "version": "1.0"}

`api` es la versión del sistema de plugins (hoy, 1).

## main.py
Tiene que definir `setup(flaco)`, que se llama una vez al arrancar.

| Qué | Para qué |
|---|---|
| `flaco.id` | nombre de la carpeta |
| `flaco.folder` | carpeta del plugin |
| `flaco.data_dir` | dónde guardar datos (sobrevive si actualizás el plugin) |
| `flaco.log(texto)` | escribe en `flaco.log` |
| `flaco.on(evento, función)` | escucha un evento |
| `@flaco.route("/ruta", methods=("GET",))` | crea `/_plugins/<id>/ruta` (Flask) |
| `flaco.app` | la app Flask, para casos avanzados (puede romperse entre versiones) |

## Eventos
| Evento | Cuándo | Argumentos |
|---|---|---|
| `start` | la app terminó de arrancar | ninguno |
| `track` | cambió el tema | `state` |
| `play` / `pause` | empezó o se frenó | `state` |
| `dvd_open` | se abrió un DVD (solo Windows) | `device` |
| `dvd_close` | se cerró el DVD (solo Windows) | ninguno |

Los eventos corren en otro hilo y no frenan la app.

## ui.js
Se inserta en la interfaz web como un script común. Habla con tu `main.py` usando `fetch('/_plugins/<id>/...')`.
No aparece encima del reproductor de DVD, que es una ventana nativa.
Envolvé el código en `(() => { ... })();` para no pisar variables de la app.

## Cambiar la interfaz normal
- `ui.css` pisa cualquier estilo.
- `ui.js` puede tocar todo el DOM y reemplazar funciones globales de la app.
- `early.js` sirve para interceptar cosas antes de que la app arranque (`fetch`, eventos, etc.).

## Cambiar el reproductor de DVD (Windows)
| Qué | Para qué |
|---|---|
| `flaco.dvd_button(texto, f)` | botón arriba a la derecha; `f(osd)` |
| `flaco.dvd_key("N", f)` | tecla (puede pisar las de la app); `f(screen)` |
| `flaco.dvd_draw(f)` | dibujar encima; `f(canvas, osd)` |
| `flaco.filter("dvd_time_text", f)` | texto del tiempo; `f(texto, osd)` |
| `flaco.filter("dvd_seek_label", f)` | cartel de la barra; `f(texto, osd, capitulo)` |

`osd.screen.player.mp` es el reproductor de libVLC y `osd.chapter` el capítulo (desde 0).

## Cambiar cualquier otra cosa
`flaco.patch("modulo:Clase", "metodo", envoltura)` envuelve o reemplaza funciones de la app:

    def sin_guia(original, osd, *args):
        original(osd, *args)
        osd.guide = False

    flaco.patch("local.osd:Osd", "start", sin_guia)

También están `flaco.module(nombre)` y `flaco.app` (rutas, `before_request`, `view_functions`).
Los nombres internos pueden cambiar entre versiones y un parche puede romper la app: si pasa,
poné `_` delante de la carpeta del plugin.

## Ejemplo
Copiá `ejemplos/contador-dvd.flacpl` a la carpeta de plugins. Muestra cuántas veces abriste un DVD.

## Si algo falla
El error queda en `flaco.log` y la app sigue andando. `/_plugins` devuelve la lista de los cargados.

`plugins/nombres-capitulos` agrega al DVD un botón (y la tecla N) para ponerle nombre a cada capítulo.

## Configuración

Agregá `"settings"` a plugin.json y aparece el botón "Configurar":

    "settings": [{"key": "activo", "type": "bool", "label": "Activado", "default": true}]

Tipos: text, bool, number, select (con `"options": [{"value": "a", "label": "A"}]`). `help` es opcional.
Si tu plugin crea hilos, frenalos en `flaco.on_unload(funcion)` para que se pueda actualizar sin reiniciar.
En main.py: `flaco.settings()` devuelve los valores y `flaco.on_settings(funcion)` avisa al guardar.

## Autor y ficha en la tienda
Requisitos: `"os": ["windows"]` (o `linux`, `macos`; sin esto sirve en todos) y `"min_app": "3.46"`.
Icono: `icon.svg` cuadrado dentro del plugin y en `media/<id>/`. Desinstalar borra el plugin y sus datos.
En plugin.json: `"author"`, `"author_url"` (https), `"created"` y `"updated"` (AAAA-MM-DD), `"description"`.
Varios autores: `"authors": [{"name": "Ana", "url": "https://..."}]`. Links: `"links": [{"label": "Código", "url": "https://..."}]`.
En la tienda también se pueden poner en `media/<id>/credits.json`, que tiene prioridad.
En el repo de la tienda: `media/<id>/about.md` (títulos, listas, negrita y enlaces) y las capturas
(png, jpg, webp o gif, hasta 5 MB, en orden alfabético). Después corré `build.py` y subí los cambios.
