<div align="center">
  <img src="local/icon.svg" alt="FLACo! Local logo" width="140">
  <h1>FLACo! Local</h1>
  <p>La interfaz de <strong>FLACo! 4.0</strong> corriendo 100% en tu PC: tu biblioteca, CD, DVD, letras, visualizadores y plugins, sin servidor ni cuenta.</p>
  <p>
    <img src="https://img.shields.io/badge/Linux-disponible-8b5cf6?style=for-the-badge&logo=linux&logoColor=white" alt="Linux disponible">
    <img src="https://img.shields.io/badge/Windows-experimental-0078D4?style=for-the-badge&logo=windows&logoColor=white" alt="Windows experimental">
    <img src="https://img.shields.io/badge/macOS-sin%20soporte-555?style=for-the-badge&logo=apple&logoColor=white" alt="macOS sin soporte">
    <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+">
    <img src="https://img.shields.io/badge/Versi%C3%B3n-1.0-8b5cf6?style=for-the-badge" alt="Versión 1.0">
    <a href="./LICENSE"><img src="https://img.shields.io/badge/Licencia-OCL%201.1-47848f?style=for-the-badge" alt="Licencia OCL 1.1"></a>
  </p>
</div>

---

**FLACo! Local** toma la experiencia de FLACo! 4.0 y la convierte en una app de escritorio independiente para tu colección local. No sube, no copia ni modifica tus archivos de música: lee tus carpetas directamente y guarda toda tu biblioteca, playlists y preferencias en tu propia computadora.

Basado en el trabajo original de [Oron_8 (@Oron8)](https://github.com/Oron8).

## Características

- **Tu biblioteca, intacta:** agregá una o más carpetas desde *Ajustes → Tu música* (también unidades externas o rutas de red en Windows). Los álbumes fuera de una carpeta de artista aparecen agrupados como *Sueltas*.
- **Audio de alta fidelidad y formatos amplios:** reproducción directa y soporte para FLAC, MP3, OGG, Opus, ALAC, APE, WavPack, AIFF y WMA (con salida de baja latencia vía PulseAudio/PipeWire o `waveOut`, corte instantáneo y empalme sin huecos).
- **CD de audio y discos de datos:** detección automática, lectura por MusicBrainz (disco exacto o duraciones) y CD-TEXT, carátulas desde Cover Art Archive o iTunes, soporte para múltiples lectoras y botón **Me gusta** incluso para temas de tus CDs.
- **DVD-Video integrado:** reproducción dentro de la propia ventana usando el motor de libVLC, con menús interactivos (mouse o teclado), selección de audio/subtítulos, cajas 3D y soporte para carpetas `VIDEO_TS` o imágenes `.iso`.
- **Archivo FLACo! y letras:** compará tus álbumes contra el Archivo FLACo! para descargar portadas, arte de vinilo/CD, cuadernillos, biografías y letras sincronizadas; además de `.lrc` locales, letras incrustadas, LRCLIB y tu propia API.
- **Visualizadores en tiempo real:** Barras, Hi-Fi, Disco, Osciloscopio y Vúmetros (`V` para abrir, `↑`/`↓` para cambiar) con análisis separado para no alterar el audio.
- **Recomendaciones locales:** mixes en *Inicio* (*Para vos*) y cola infinita que aprenden de lo que escuchás, saltás y marcás con ♥, todo procesado localmente.
- **Bandeja, MPRIS y widget de Plasma:** seguí escuchando al cerrar la ventana, controlá desde la bandeja del sistema, teclas multimedia o el widget **FLACo! Media** (actualizado automáticamente por el instalador en KDE Plasma).
- **Sistema de plugins y tienda:** extendé la app con archivos `.flacpl` (instalables con doble clic) o desde la tienda integrada conectada a [8noro/flaco-plugins](https://github.com/8noro/flaco-plugins). Ver [PLUGINS.md](./PLUGINS.md).
- **API local y CLI:** controlá la reproducción desde Polybar, Waybar, Hyprland, OBS o scripts con `flaco-local-ctl` o HTTP/SSE en el puerto `7392`. Ver [API.md](./API.md).

## Instalación

### Linux (Arch / CachyOS / EndeavourOS)

```bash
git clone https://github.com/8noro/flaco-local.git
cd flaco-local
./install.sh
```

El script instala las dependencias faltantes con `pacman`, registra **FLACo! Local** en el menú de aplicaciones, instala `flaco-local` y `flaco-local-ctl` en `~/.local/bin`, y actualiza el widget de KDE Plasma si ya lo tenés instalado.

- **Probar sin instalar:** `python3 flaco.py ~/Música`
- **Desinstalar:** `./install.sh --quitar` (conserva tus playlists y ajustes en `~/.local/share/flaco-local` y `~/.config/flaco-local`)

<details>
<summary>Otras distribuciones Linux (dependencias manuales)</summary>

Si no usás `pacman`, instalá los equivalentes de tu distro para:

- Python 3.12+, `Flask`, `numpy`, `mutagen`, `PyGObject`, `pycairo`
- `GTK 3`, `WebKitGTK 4.1`, `librsvg`, `curl`, `udisks2`
- `VLC` (`libvlc`), `ffmpeg`, `cdparanoia`, `libcdio`, `libdvdnav`, `libdvdread`, `libdvdcss`
- Plugins de GStreamer (`base`, `good`, `bad`, `libav`, `gtk`)

</details>

### Windows _(experimental, sin pruebas completas)_

1. Instalá Python 3.12:
   ```powershell
   winget install Python.Python.3.12
   ```
2. Activá el **Modo de desarrollador** de Windows (*Configuración → Sistema → Para programadores*), necesario para crear los enlaces simbólicos de la biblioteca.
3. Hacé doble clic en `instalar-windows.bat` (instala dependencias Python, `ffmpeg` y `VLC` de 64 bits mediante `winget` y crea el acceso directo en el menú Inicio).

- **Desinstalar:** ejecutá `instalar-windows.ps1 -Quitar`.

## Actualizaciones

La app comprueba `main` al abrir y ofrece **Actualizar y reiniciar** (también en *Ajustes → Actualizaciones*). Si la versión nueva no arranca, vuelve sola a la anterior. Solo se actualizan copias instaladas; en un clon usá `git pull`.

### Developer Mode

Solo lo puede activar quien tiene permiso de escritura en el repo: *Ajustes → Actualizaciones → Entrar con GitHub*. La GitHub App ya está configurada. Si hubiera que rehacerla:

1. En GitHub → *Settings → Developer settings → GitHub Apps → New GitHub App*. Activá **Enable Device Flow**, sin webhook, solo *Metadata: Read-only*, instalable en **Any account** (si no, los colaboradores no pueden entrar).
2. Instalá la app en `8noro/flaco-local`.
3. Copiá el **Client ID** en `CLIENT_ID` (`local/desarrollador.py`). El secreto no se usa.

Frena a quien usa la app, no a quien le modifica el código.

### Publicar una versión

1. Poné el mismo número en `local/__init__.py` y `version.json` (si no coinciden, el actualizador la rechaza).
2. `DEV_VERSION` / `dev_version` llega a quienes tienen Developer Mode; `VERSION` / `version`, a todos.
3. Anotá los cambios en `FLACO_LOG.md` bajo `## <dev_version>`: es lo que se muestra en el aviso.
4. Si hay dependencias nuevas, sumalas a `requirements-windows.txt` o `paquetes-arch.txt`.
5. Opcional: `"stable_ref": "<sha de 40 caracteres>"` en `version.json` fija el commit que reciben quienes no usan Developer Mode.

## Uso rápido y atajos

### Opciones de línea de comandos

| Comando | Qué hace |
|---|---|
| `flaco-local --oculta` | Arranca minimizado en la bandeja del sistema |
| `flaco-local --navegador` | Abre la interfaz en tu navegador web en lugar de la ventana propia |
| `flaco-local --importar /ruta/.flaco /ruta/musica` | Importa por única vez datos y biblioteca desde tu servidor FLACo! |
| `flaco-local-ctl now` | Muestra qué está sonando ahora en la terminal |

### Atajos de teclado

- **General:** `Ctrl+Q` cierra la app por completo (incluso de la bandeja).
- **Visualizadores:** `V` abre/cierra · `↑` / `↓` cambia de modo · `Esc` sale.
- **DVD:** `M` menú · `Espacio` pausa · `RePág` / `AvPág` capítulo · `F` pantalla completa · `Esc` volver.

> [!TIP]
> **¿La ventana abre en blanco en Linux (Wayland/NVIDIA)?**
> Probá lanzar la app con `WEBKIT_DISABLE_DMABUF_RENDERER=1 flaco-local`, o usá `flaco-local --navegador`.

## Documentación adicional

- [API.md](./API.md) — Endpoints HTTP/SSE de la API local (puerto `7392`) y ejemplos con `flaco-local-ctl`.
- [PLUGINS.md](./PLUGINS.md) — Guía para crear plugins (`.flacpl`), estructura de `plugin.json` y hooks disponibles.
- [FLACO_LOG.md](./FLACO_LOG.md) — Historial de cambios de desarrollo (hasta `3.53`).

## Qué cambió respecto de FLACo! 4.0

Se removieron las funciones dependientes de servidor y comunidad: cuentas y perfiles, amigos, jams, ranking, donaciones, avisos, eventos, sugerencias, novedades, links compartidos, rachas y secretos, juegos, selector de calidad de red, Wrapped, interfaces heredadas (`/old` y consolas), panel `/admin`, funciones de IA y la CLI del servidor.

## Licencia

Distribuido bajo la **8noro Community License (OCL) v1.1**. Consultá el archivo [LICENSE](./LICENSE) para más detalles.
