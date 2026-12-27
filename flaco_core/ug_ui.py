"""_FLACo! (underground): parches de interfaz sobre las paginas de FLACo!.

En vez de mantener una copia de modern.html / admin.html (que se desactualiza con cada version), la variante las toma tal cual y les aplica
una lista corta de parches en memoria al arrancar. Cada parche busca un trozo exacto; si FLACo! cambia ese trozo en una version futura, el parche
no se aplica y queda un aviso en el log («ug_ui: ancla no encontrada ...») en vez de romper el arranque: se ajusta la ancla y listo.

Los textos grandes (CSS / JS propios) viven en assets/ug_modern.css, ug_modern.js y ug_admin.js.
"""
from __future__ import annotations

import logging
import re

log = logging.getLogger("flaco")

_BRAND_RE = re.compile(r"(?<![_\w])FLACo!(?!\w)")

CHANGELOG_UG = (
    "{v:'u2.6',t:'Todo junto',now:1,s:[\n"
    "  ['Mejorado',['El <b>contenido extra</b>, los <b>23 soportes</b> y las <b>marcas de álbum</b> conviven con la bienvenida, las preferencias y el actualizador conjunto de la base nueva.']]]},\n"
    "{v:'u2.5',t:'Pantalla de la pieza más limpia',s:[\n"
    "  ['Mejorado',['El título y el artista pasaron <b>arriba</b>, se sacaron los botones y el texto de ayuda: queda la pieza, una <b>×</b> para cerrar y la barra de abajo. Esc, espacio y las flechas siguen andando.']]]},\n"
    "  {v:'u2.4',t:'Un cassette más simple',s:[\n"
    "  ['Mejorado',['El <b>cassette</b> se rehízo como pieza sola (sin reproductor): dibujo simple y limpio, de un color fuerte según el título, con etiqueta, ventana y dos bobinas que giran y se vacían con la canción.']]]},\n"
    "  {v:'u2.3',t:'Soportes más lindos',s:[\n"
    "  ['Mejorado',['Los <b>23 soportes</b> fueron redibujados con más detalle: metal cepillado, madera, plástico, vidrio, sombras, medidores VU, perillas y pantallitas.']]]},\n"
    "  {v:'u2.2',t:'Contenido extra y soportes',s:[\n"
    "  ['Nuevo',['En la página de un artista hay una pestaña <b>Contenido extra</b>: álbumes y demos, <b>fotos</b> y <b>canciones sueltas</b>. Vive en una carpeta aparte (<code>_extra/Artista</code>) y no aparece en Inicio, Explorar ni la búsqueda.',\n"
    "   'Cada canción suelta se muestra en su <b>soporte original</b>: cilindro de cera, disco de pizarra, reel to reel, cassette, 8 pistas, vinilo, CD, MiniDisc, DAT, disquete, pendrive… (23 en total). Al tocarla se abre una pantalla con la pieza dibujada junto a su reproductor, que gira y avanza con la música, y una barra abajo.',\n"
    "   'Los admins eligen el soporte (menú ⋯ de la canción, o <code>[cassette]</code> en el nombre del archivo). También se puede <b>aportar</b> contenido extra.']]]},\n"
    "  {v:'u2.1b',t:'Demos y rarezas',s:[\n"
    "  ['Nuevo',['Los admins pueden <b>marcar álbumes</b> como <b>Demo</b>, <b>Sin publicar</b>, <b>Lost media</b>, <b>Bootleg</b> o <b>Descarte</b> (botón «Marcar como…» en el álbum, o un archivo vacío <code>.demo</code> dentro de la carpeta).',\n"
    "   'En la página del artista salen en una sección aparte, <b>Demos y rarezas</b>, pero siguen en la misma carpeta que el resto.']]]},\n"
    "{v:'u2.1',t:'Bienvenida y tus preferencias',s:[\n"
    "  ['Nuevo',['La <b>primera vez</b> que entrás (o la primera desde esta versión) aparece una bienvenida que explica qué es <b>_FLACo!</b>.',\n"
    "   '<b>Traer preferencias de FLACo!</b>: si querés, copiás a esta cuenta la barra del reproductor y los botones, la apariencia, la calidad y transiciones, las letras y la privacidad. Se copia: tu FLACo! no cambia. También lo encontrás en <b>Ajustes</b>.']],\n"
    "  ['Admin',['El actualizador del panel (<b>Actualizar</b>) ahora actualiza e instala <b>FLACo! y _FLACo! juntos</b>: para, instala, prueba y arranca los dos, y si algo falla vuelve atrás los dos.']]]},\n"
    "  {v:'u2.0',t:'El sótano, ahora modular (base FLACo! 3.1)',s:[\n"
    "  ['Nuevo',['<b>_FLACo!</b> ahora comparte el código de <b>FLACo! 3.1</b>: todo lo que se suma allá (Morph, crossfade, «Para vos», avisos, estado de cuenta…) llega también acá.',\n"
    "   'Lo propio del sótano sigue igual: tema <b>abismo</b> fijo, <b>Aportar</b>, <b>Música misteriosa</b> y <b>Tags</b>.']],\n"
    "  ['Cuentas',['Tus cuentas de FLACo! se siguen copiando al entrar (solo ida: nada de lo de acá vuelve a FLACo!).']]]},\n"
    "  {v:'u1.0',t:'Bienvenido al sótano',s:[\n"
    "  ['Nuevo',['<b>_FLACo!</b>: la versión rara de FLACo!, otro archivo y otra base. Tema <b>abismo</b> fijo, más oscuro que medianoche.',\n"
    "   'Tus cuentas de FLACo! se copian acá al entrar (solo ida: nada de lo de acá vuelve a FLACo!).',\n"
    "   '<b>Aportar</b>: se donan álbumes y artistas completos (y música misteriosa), con revisión de un admin.',\n"
    "   '<b>Música misteriosa</b>: temas sin artista ni álbum, de los que no se sabe de dónde salen.',\n"
    "   '<b>Tags</b>: cualquiera etiqueta los temas y se navega por tags. La calidad pasa a segundo plano.']]]},\n  "
)

RAIL_UG = (
    "<button class=\"rb\" data-go=\"#/tags\" data-l=\"Tags\" aria-label=\"Tags\" title=\"Tags\">${ic('tag')}</button>"
    "<button class=\"rb\" data-go=\"#/misterio\" data-l=\"Misteriosa\" aria-label=\"Música misteriosa\" title=\"Música misteriosa\">${ic('ghost')}</button>"
    "${S.me?`<button class=\"rb\" data-go=\"#/aportar\" data-l=\"Aportar\" aria-label=\"Aportar música\" title=\"Aportar música\">${ic('gift')}</button>`:''}"
)


def _rep(s, old, new, what):
    """Reemplaza `old` (debe aparecer exactamente una vez). Si no, avisa y deja todo como estaba."""
    if s.count(old) != 1:
        log.warning("ug_ui: ancla no encontrada (%s): aparece %d veces; el parche no se aplica", what, s.count(old))
        return s
    return s.replace(old, new)


def _brand(s):
    return _BRAND_RE.sub("_FLACo!", s)


def _patch_extra(s):
    """Parches del «Contenido extra» sobre modern.html (los usan FLACo! y _FLACo!): «Sueltas» redirige y pestañas del artista."""
    s = _rep(s, "const d=await api('/api/album/'+id),al=d.album,ts=d.tracks,",
             "const d=await api('/api/album/'+id),al=d.album,ts=d.tracks;if(d.xs){location.replace('#/artist/'+al.artist_id+'/extra');return}const ", "extra: sueltas redirige")
    s = _rep(s, "${vBar()}\n ${discoHtml(d.albums)}`);vBarInit();pinSync()}",
             "${ugArtistTabs(d,id)}${vBar()}\n ${ugArtistBody(d,id)}`);vBarInit();pinSync();ugArtistAfter(d,id)}", "extra: pestañas y discografia")
    return s


def patch_extra(html, css, js):
    """FLACo! normal: solo el contenido extra (sin tags, misteriosa, aportes ni marcas)."""
    s = _patch_extra(html)
    s = _rep(s, "</style>\n</head>\n<body>", css + "</style>\n</head>\n<body>", "extra: css")
    s = _rep(s, "function buildRail(){\n", js + "function buildRail(){\n", "extra: js (antes de buildRail)")
    return s




def patch_modern(html, css, js):
    s = html
    s = _rep(s, "if(location.search.indexOf('ui=modern')>-1)return;",
             "if(/[?&]caida=1/.test(location.search))document.documentElement.className+=' ug-pre';\n if(location.search.indexOf('ui=modern')>-1)return;", "pre-aterrizaje")
    s = _rep(s, "</style>\n</head>\n<body>", css + "</style>\n</head>\n<body>", "css")
    s = _rep(s, "function buildRail(){\n", js + "function buildRail(){\n", "js (antes de buildRail)")
    s = _rep(s, "title=\"Explorar\">${ic('albums')}</button>", "title=\"Explorar\">${ic('albums')}</button>" + RAIL_UG, "rail")
    s = _rep(s, "buildRail();syncHearts();if(!first||SOCIAL_KINDS.includes(S.view.kind)||S.view.kind==='settings')route();reportNow();",
             "buildRail();syncHearts();if(!first||SOCIAL_KINDS.includes(S.view.kind)||S.view.kind==='settings')route();reportNow();ugIntroCheck();", "bienvenida")
    s = _rep(s, "(['artist','album'].includes(p[1])&&+p[2]>=1e9);try{",
             "(['artist','album'].includes(p[1])&&+p[2]>=1e9);try{\n if(await ugRoute(h,p))return;", "ruta")
    s = _rep(s, "const th=(c.theme==='abyss'&&!hasUnlock('abyss'))?'dark':c.theme;", "const th='abyss';", "tema abismo fijo")
    s = _patch_extra(s)
    # marcas de album (u2.1): tarjeta con etiqueta, chip en el album, seccion aparte en el artista y boton de admin
    s = _rep(s, "const albumCard=a=>`<div class=\"card\" data-go=\"#/album/${a.id}\"><div class=\"cv\">",
             "const albumCard=a=>`<div class=\"card${a.mark?' ugm':''}\" data-go=\"#/album/${a.id}\"><div class=\"cv\"${a.mark?` data-ugm=\"${ugCatName(a.mark)}\"`:''}>", "marca: tarjeta de album")
    s = _rep(s, "${fmtChip(al)}${kindChip(al.kind)}",
             "${ugChip(al.mark)}${fmtChip(al)}${kindChip(al.kind)}", "marca: chip en el album")
    s = _rep(s, "Agregar tema faltante</button>`:''}`}return h}", "Agregar tema faltante</button>${ugMarkBtn(id)}`:''}`}return h}", "marca: boton de admin")
    # menu ⋯ del tema (Tanda 3 de FLACo!: fila de acciones + lista): «Etiquetas…» va justo antes de «Copiar link»
    s = _rep(s, "{label:'Copiar link',icon:'link',fn:()=>{const u=location.origin+'/share/track/'+t.id;",
             "{label:'Etiquetas…',icon:'tag',fn:()=>ugTagDialog(t)},{label:'Copiar link',icon:'link',fn:()=>{const u=location.origin+'/share/track/'+t.id;", "menu del tema")
    # ajustes: la fila «Tema» pasa a ser informativa
    a = s.find("${setRow('Tema',")
    b = s.find("${setRow('Color de acento'", a)
    if a > 0 and b > a:
        s = s[:a] + "${setRow('Tema','Abismo (fijo): más oscuro que medianoche, no se cambia','')}${ugPrefsRow()}\n  " + s[b:]
    else:
        log.warning("ug_ui: ancla no encontrada (ajustes: fila Tema)")
    # novedades: la entrada del sotano va primero y es la «actual»
    m = re.search(r"(const CHANGELOG=\[\s*)\{v:'([^']+)',t:'((?:[^'\\]|\\.)*)',now:1,", s)
    if m:
        s = s[:m.start()] + m.group(1) + CHANGELOG_UG + "{v:'" + m.group(2) + "',t:'" + m.group(3) + "'," + s[m.end():]
    else:
        log.warning("ug_ui: ancla no encontrada (novedades)")
    # pantalla de acceso (betagate): es privado, no «una beta»
    s = re.sub(r"Instancia beta</h1><p style=\"color:#a69cb3\">La cuenta", "Acceso privado</h1><p style=\"color:#5f586b\">La cuenta", s)
    s = re.sub(r"FLACo! beta</h1>(\s*)<p style=\"[^\"]*\">Copia de prueba.*?betatester\.</p>",
               lambda m: "_FLACo!</h1>" + m.group(1) + "<p style=\"color:#5f586b;text-align:center;font-size:14px;margin:0 0 14px\">Acceso privado. Entrá con tu usuario y clave de FLACo!: la primera vez tu cuenta se copia acá. Lo que hagas en _FLACo! no vuelve a FLACo!.</p>", s)
    return _brand(s)


def patch_admin(html, js):
    s = html
    s = _rep(s, "[['don','Donaciones'],", "[['ug','Aportes'],['don','Donaciones'],", "admin: pestaña")
    s = _rep(s, "({don:vDon,", "({ug:vUg,don:vDon,", "admin: vista")
    s = _rep(s, "boot();\n</script></body></html>", js + "boot();\n</script></body></html>", "admin: js")
    return _brand(s)


def patch_static(html):
    """Paginas chicas (acceso, 404, mantenimiento, docs, emparejado): solo la marca."""
    return _brand(html)
