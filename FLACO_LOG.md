# Log FLACo! Local

## 3.76
- «Me gusta»: los temas de CD van en la misma lista que el resto, con la misma fila y la calidad «CD 44.1/16». Sin el disco puesto, solo portada y texto en gris.
- Esos temas cuentan en el total y entran en Reproducir, Aleatorio y la cola; los que no tienen su disco puesto se saltean.

## 3.75
- Los temas usan la extensión `.flacth` (mismo zip que `.flacpl`). Los temas `.flacpl` ya instalados siguen andando.

## 3.74
- Temas: pueden traer `ui.js` (corre solo mientras el tema está puesto). Avisan antes de instalarse y piden recargar al ponerlos o sacarlos.
- Temas: `"base": "auto"` respeta el tema elegido en Ajustes (claro, oscuro, medianoche, abismo).
- Tienda: un tema con código necesita `"js": true` en index.json.
- Textos nuevos traducidos al inglés.

## 3.73
- Tienda con dos pestañas: Plugins y Temas (también en lo instalado). Vista previa dibujada con los colores de cada tema.
- Temas: paquetes "type": "theme" (colors, base, theme.css). Uno activo a la vez, se cambia sin recargar (local/temas.py).
- Parte nativa (Rust) para plugins y temas: proceso aparte con JSON por línea (local/nativo.py, sdk-rust/, NATIVO.md). Un tema nativo avisa antes de instalarse y corre solo mientras está puesto.
- Repo flaco-plugins: build.py entiende temas y nativos; temas Marea, Baquelita y Vereda.
- Probado en Linux x86_64 con Chromium. Sin probar: Windows, WebKitGTK y CD/DVD real.

## 3.72
- El aviso se va con animación. Página de autor: botón con el logo de GitHub y foto de perfil.
- Aviso «Reanudar» como ficha según el brand kit: carátula, «Estabas escuchando», tema, artista y minuto; ya se ve bien en el tema claro.
- Tienda: página por autor, «Más de este autor», orden y filtro de compatibles.
- Tienda: una entrada con "os" o "images" en null ya no rompe toda la lista.

## 3.69
- Sin pausa entre temas: el reloj del cruce ya no dispara sobre temas del motor de audio (cortaba el final y tiraba el empalme).
- FLAC y WAV van por el motor cuando el crossfade está apagado. Las pistas consecutivas se precargan siempre.
- Codekk+ 2.2: ALAC, AIFF, WavPack, APE, TTA, TAK y WMA quedan en el motor si hay ffmpeg.
- Probado en Linux comparando muestra a muestra. Pendiente: probar en Windows (waveOut).

## 3.68
- API: un token válido ya no queda bloqueado cuando otro cliente falla el token.
- MPRIS: la tapa del tema actual se ve en el widget y la barra de tareas.

## 3.67
- Idiomas: corregidos el título de CD, la tienda de plugins, el reproductor en Ajustes y el aviso «Reanudar», revisando la app abierta.

## 3.66
- Idiomas: traducidos términos de donación, Novedades viejas y mensajes técnicos.

## 3.65
- Idiomas: traducidos cuenta, verificación y parte de términos y Novedades.

## 3.64
- Idiomas: traducidos reproductor, menús, playlists y subida de imágenes.

## 3.63
- Idiomas: traducidos Ajustes, diálogos y avisos.

## 3.62
- Idiomas: traducidos «Acerca de» y buena parte de CD/DVD y plugins. El porcentaje ahora cuenta las frases que faltan.

## 3.61
- Ajustes → Idioma: llega Shakespearean English (estilo Minecraft) y una primera base de italiano, francés, alemán, chino y japonés. Lo que todavía no está traducido se ve en inglés.

## 3.60
- Ajustes → Idioma: menú propio de FLACo! en vez del desplegable del sistema, con la bandera dentro de cada opción.

## 3.57
- Idioma en Ajustes: muestra el porcentaje de traducción (Español 100%, English 75%) con banderas SVG y catálogo extensible (`FLACO_I18N`) para sumar más idiomas en el futuro.

## 3.56
- Developer Mode solo para colaboradores: se entra con GitHub y se comprueba el permiso de escritura.
- Bug: una versión con la ventana rota quedaba instalada; ahora se confirma recién cuando la ventana carga.
- Bug: un doble clic al estrenar versión la revertía con la app abriéndose.
- Bug: cerrar mientras cargaba, o abrir un .flacpl, revertía una actualización buena.

## 3.55
- Actualizador (Linux y Windows): avisa al abrir, «Actualizar y reiniciar», baja el commit de main, verifica, cambia al reiniciar y vuelve atrás si no arranca.
- Bug: la app no arrancaba (la ruta de updates estaba 8 veces) y GET /_local/api/resume quedaba sin respuesta.
- Hace falta instalar una vez a mano (install.sh o instalar-windows.bat). Sin probar en Windows ni en una PC real.

## 3.54
- Bug (Franche, Windows): [WinError 5] al desinstalar/actualizar un plugin con DLL (Codek Pack +). Cada paquete se descomprime en _unpacked/<origen>/<id>/<hash>-n; lo trabado se borra en otro arranque.
- Bug: crujidos al mover el volumen con Morph encendido (GainNode sin rampa).
- Crujidos sin Morph (MP3, FLAC y Codek Pack en el <audio>): el volumen llega a su valor en pasos cortos. Causa no confirmada.
- Sin probar en Windows ni de oído.

## 3.53
- Doble clic en un .flacpl: pregunta si querés instalarlo (asociación en Linux y Windows).
- Botón «Reanudar»: lo que suena se guarda en disco cada 3 s (reanudar.json). CD, DVD y jam no.
- Sin probar en Windows.

## 3.52
- Bug: tras actualizar un plugin, Mis plugins podía mostrar el icono anterior (misma URL). Ahora la URL cambia con el archivo.
- Si la tienda republica un plugin con el mismo número de versión (otro sha256), ofrece "Actualizar".

## 3.51
- Tienda y Mis plugins usan todo el ancho (antes, tope de 3 columnas). El filtro "Todos" salía como "All".

## 3.50
- Tienda: botón "Actualizar tienda" (vuelve a bajar la lista, los iconos y las capturas).

## 3.49
- Descripciones y fichas de plugins con Markdown completo (local/md.js: markdown-it 14.3.3, footnote 4.0.0, DOMPurify 3.5.1; funciona sin internet).

## 3.48
- Mis plugins en tarjetas, centrado, con descripción, botón Info (#/plugins/info/<id>, anda sin internet), actualización a mano y "Más en la tienda".

## 3.47
- Desinstalar es de un clic (sin confirmación).
- Tienda: varios autores ("authors": [{name, url}]) y botones de links ("links": [{label, url}]) en la ficha; solo https. Sigue leyendo author/author_url.
- Plugins en caliente: instalar no recarga; si hace falta, aviso para recargar la página o reiniciar (parches o hilos sin on_unload). Las rutas de plugins pasan por /_plugins/<id>/<path>.

## 3.46
- plugin.json: "os" (windows, linux, macos) y "min_app"; si no se cumplen no se instala ni se carga. Iconos en local/os/.
- Los tres plugins piden 3.46. Al cambiar la numeración de versiones hay que actualizar min_app.

## 3.45
- Plugins y Tienda rediseñadas: iconos (icon.svg en el plugin y en media/<id>/), animaciones; volver a la tienda arreglado.
- Desinstalar borra archivos y datos (.desinstalados.json solo para los incluidos).

## 3.44
- Bug de 3.43: plColor repetido (ya existía en modern.html) impedía cargar extra.js: sin fuente ni botón de Plugins. Renombrado a plTono; probado en Chromium.

## 3.43
- Tienda: autor y fechas (plugin.json: author, author_url, created, updated) y ficha por plugin (#/plugins/tienda/<id>) con galería y texto desde media/<id>/ del repo flaco-plugins.
- Plugins incluidos: discogs-arte 1.2 (base 1.1), discord-rpc 1.1, nombres-capitulos 1.1.
- Pendiente: subir el repo actualizado y agregar capturas.

## 3.42
- DVD Linux: libVLC (local/vlclib.py = python-vlc 3.0.21203) embebido por XID, OSD en ventana popup transparente; se fuerza GDK_BACKEND=x11. Se quitó GStreamer del DVD.
- Pendiente: probar con DVD real en KDE/Wayland.

## 3.41
- DVD Linux usa local/osd.py sobre cairo (dvdgtk.py); mouse reenviado al menú con send_mouse_event.
- Pendiente: probar con un DVD real. Audio/subtítulos siguen sin selector en Linux; botones de plugins solo en Windows.

## 3.40
- Bug: la barra mostraba la tapa del CD anterior (dirección fija /api/cover/album/-1). Ahora cov() usa cdCov().

## 3.39
- Cabecera de la tienda con lockup del brand kit, sin caja; desinstalados con nombre real.

## 3.38
- Desinstalar/restaurar plugins (plugins.py, tienda.py, extra.js); título de la tienda.

## 3.37
- local/salida.py nuevo (Pulse simple / waveOut por ctypes, 80 ms); ffplay.py lo usa, rampa de volumen; ffplay.js manda el volumen al instante.
- Tienda en #/plugins/tienda (extra.js).
- Pendiente: probar el sonido en PC real (Linux y sobre todo Windows).

## 3.36
- local/ffplay.py y ffplay.js: corte instantáneo (segundo ffplay en espera), empalme sin hueco (/_local/api/ffplay/next), reloj desde el primer audio, -autoexit.
- Pendiente: probar en la PC real; crossfade no anda en temas que van por ffplay.
- Plugins: incluidos en app/plugins, del usuario en DATA_DIR/addons (gana la versión más alta); eventos track/play/pause; MPRIS; ReplayGain.
- Futuro: tienda de plugins (repo de GitHub) y actualizador (Windows instala; Linux solo avisa, se actualiza por pacman).
- Bug (Franche): los atajos (/, f, l, q, m, s, flechas) se disparaban al escribir en campos de texto. Arreglado en modern.html.
- ffplay en Windows (retraso en ALAC): el repuesto se prepara en segundo plano, tiempos en flaco.log, el instalador cierra la app abierta. Falta confirmar en Windows.
- ffplay abierto desde el arranque (44,1 kHz) para que el primer play no espere 300 ms.
- Tienda de plugins (local/tienda.py) contra github.com/8noro/flaco-plugins; instala en addons, verifica sha256 y min_app.
- Bug: la forma de Artaud iba al álbum con id 39. Ahora se reconoce por artista y nombre (shapes.py). El plugin forma-vinilo ya no hace falta.

## Temas "malditos"
- flaco_core/maldito.py: Horror Skunx (artista) y Verity / Aura farmer (nombre) suenan saturados y tardan 9 s; sin avisos en la app. Los archivos no se tocan.
- Pendiente: probar a oido en la PC real (navegador y ffplay).
