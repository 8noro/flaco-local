<div align="center">
  <img src="local/icon.svg" alt="FLACo! Local logo" width="140">
  <h1>FLACo! Local</h1>
  <p><strong>FLACo!</strong> on your PC, with your music. No server, no account.</p>
  <p>
    <img src="https://img.shields.io/badge/Linux-available-8b5cf6?style=for-the-badge" alt="Linux available">
    <img src="https://img.shields.io/badge/Windows-experimental-0078D4?style=for-the-badge" alt="Windows experimental">
    <img src="https://img.shields.io/badge/macOS-cOMING SOON-555?style=for-the-badge" alt="macOS unsupported">
    <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+">
    <img src="https://img.shields.io/badge/Version-1.0-8b5cf6?style=for-the-badge" alt="Version 1.0">
    <a href="./LICENSE"><img src="https://img.shields.io/badge/License-OCL%201.1-47848f?style=for-the-badge" alt="OCL 1.1 License"></a>
  </p>
</div>

---

## What you get

- 0% ADS, NONE 
- Your library (FLAC, MP3, OGG, Opus and more), no need for internet
- Audio CD and DVD-Video
- Cover art, biographies and synced lyrics from the [FLACo! Archive](https://flacoarchive.surge.sh/)
- *For you* mixes and an endless queue
- Plugins, visualizers, media keys and a Plasma widget

## Install

### Linux (Arch / CachyOS / EndeavourOS) (Target OS)

```bash
git clone https://github.com/8noro/flaco-local.git
cd flaco-local
./install.sh
```

Open **FLACo! Local** from your app menu, add your music under *Ajustes, Tu música* (Settings, Your music) and enjoy.

<details>
<summary>Other distros</summary>

Install these with your package manager:

- Python 3.12+, `Flask`, `numpy`, `mutagen`, `PyGObject`, `pycairo`
- `GTK 3`, `WebKitGTK 4.1`, `librsvg`, `curl`, `udisks2`
- `VLC` (`libvlc`), `ffmpeg`, `cdparanoia`, `libcdio`, `libdvdnav`, `libdvdread`, `libdvdcss`
- GStreamer plugins (`base`, `good`, `bad`, `libav`, `gtk`)

Then run `python3 flaco.py ~/Music`.

</details>

### Windows (Not recommended)

1. `winget install Python.Python.3.12`
2. Turn on **Developer Mode** (*Settings → System → For developers*).
3. Double-click `instalar-windows.bat`.

## Anything else?

- **Try it without installing:** `python3 flaco.py ~/Music`
- **Uninstall:** `./install.sh --quitar` (Linux, keeps your playlists and settings) or `instalar-windows.ps1 -Quitar` (Windows)
- **Blank window on Linux (Wayland/NVIDIA)?** Use `flaco-local --navegador`
- **For the curious:** [API and CLI](./API.md) · [Create plugins](./PLUGINS.md) · [Changelog](./FLACO_LOG.md)

---

Based on the original work by [Oron_8 (@Oron8)](https://github.com/Oron8). Licensed under the [8noro Community License (OCL) v1.1](./LICENSE).