# Parte nativa (Rust) en plugins y temas

Desde FLACo! Local 3.73 un plugin o un tema puede traer un programa nativo. FLACo! lo abre como un
proceso aparte y le habla por stdin/stdout. Si se cae, la app sigue; se actualiza sin reiniciar.

**Corre con tus mismos permisos**: puede leer y borrar archivos y usar internet.

## En plugin.json

```json
{"api": 1, "name": "Escuchas", "version": "1.0", "native": "escuchas",
 "platforms": ["linux-x86_64", "windows-x86_64"], "min_app": "3.73"}
```

Los binarios van en `bin/<sistema>-<procesador>/<native>` (`.exe` en Windows).
`platforms` lo completa `empaquetar.py`. Un plugin puede tener también `main.py`, `ui.js` y `ui.css`;
desde Python se le habla con `flaco.native.request("GET", "/ruta")`.

## En Rust

Usá el SDK de `sdk-rust/flaco-plugin` e implementá `Plugin`:

| Método | Cuándo |
|---|---|
| `init` | al arrancar; `host.data_dir` y `host.settings` ya están |
| `event` | `start`, `track`, `play`, `pause`, `dvd_open`, `dvd_close` |
| `settings` | se guardaron los ajustes |
| `request` | pedido a `/_plugins/<id>/<ruta>` (si `main.py` no tiene esa ruta) |
| `shutdown` | antes de cerrar |

No uses `println!` (stdout es del protocolo): usá `host.log`.

```bash
cd sdk-rust
python3 empaquetar.py ejemplo-escuchas      # compila y deja dist/escuchas.flacpl
python3 empaquetar.py ejemplo-escuchas --bin windows-x86_64=escuchas.exe
```

Para tu propio plugin copiá `ejemplo-escuchas`, sumalo a `members` en `sdk-rust/Cargo.toml` y cambiá
`native` en `plugin.json` para que sea igual al nombre del paquete.

El binario de Linux pide una glibc igual o más nueva que la de la máquina donde lo compilaste.
El de Windows hay que compilarlo en Windows o en CI (`runs-on: windows-latest`, `cargo build --release`)
y sumarlo con `--bin`.

## Temas nativos

Con `"type": "theme"`, el programa corre solo mientras el tema está puesto, recibe los eventos y puede
cambiar los colores en vivo con `host.set_colors(&[("acc", "#ff8800")])`. Ver `ejemplo-atardecer`.

## Protocolo (para otros lenguajes)

Una línea JSON por mensaje, en UTF-8.

| FLACo! manda | El programa contesta |
|---|---|
| `{"type":"init","id","data_dir","settings"}` | nada |
| `{"type":"event","event","state"}` | nada |
| `{"type":"settings","settings"}` | nada |
| `{"type":"request","id","method","path","query","body"}` | `{"type":"response","id","status","content_type","body"}` |
| `{"type":"shutdown"}` | termina (a los 1,5 s se lo cierra) |

Cuando quiera puede mandar `{"type":"log","message"}` o, si es un tema, `{"type":"vars","vars":{}}`.
Si se cierra stdin, tiene que terminar. El código está en `local/nativo.py`.
