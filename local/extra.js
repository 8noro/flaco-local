'use strict';
/* FLACo! local: carpetas y letras dentro de Ajustes, con los mismos componentes de FLACo! Local. */
const LC={st:null,timer:0};
async function lcLoad(){LC.st=await api('/_local/api/status');return LC.st}

function localPanelsInner(){const s=LC.st;
 if(!s){lcLoad().then(()=>{if(S.view.kind==='settings')lcRefreshPanels()}).catch(()=>{});return ''}
 const c=s.custom_api,name=p=>p.split(/[\\/]/).filter(Boolean).pop()||p;
 const inp=(k,label,ph)=>`<label class="sub" style="display:block;font-size:12.5px;margin-top:10px">${label}<input data-lapi="${k}" value="${esc(c[k]||'')}" placeholder="${esc(ph)}" autocomplete="off" spellcheck="false" style="width:100%;box-sizing:border-box;margin-top:4px;padding:10px 12px;border-radius:10px;border:1px solid var(--ln);background:var(--s1);color:inherit"${k==='header_value'?' type="password"':''}></label>`;
 const sw=(attr,on,label)=>`<button class="sw${on?' on':''}" ${attr} role="switch" aria-checked="${on}" aria-label="${label}"></button>`;
 return `<div class="panel2"><h3>Tu música</h3>${s.folders.map((f,i)=>setRow(esc(name(f)),esc(f)+(s.offline.includes(f)?' · <b style="color:var(--warn)">desconectada</b>':''),`<button class="btn" data-la="del" data-i="${i}">Quitar</button>`)).join('')||setRow('Sin carpetas','Agregá la carpeta o el disco donde tenés tu música','')}
  ${setRow('Biblioteca',s.scanning?'Escaneando…':'Tus archivos no se copian ni se modifican',`<div><button class="btn" data-la="scan">${ic('refresh','sm')} Reescanear</button> <button class="btn pri" data-la="add">${ic('plus','sm')} Agregar carpeta</button></div>`)}</div>
 ${archivePanel(s,setRow)}
 ${apiPanel(s,sw,setRow)}
 ${updatePanel(s,sw,setRow)}
 <div class="panel2"><h3>Letras</h3>${setRow('Buscar en LRCLIB','Solo si no hay .lrc ni letra incrustada. Manda artista y título',sw('data-la="lrclib"',s.lrclib,'LRCLIB'))}
  <details class="mi2"${c.enabled?' open':''}><summary>Tu API de letras</summary>
  ${setRow('Usar mi API','Se hace un GET a tu dirección',sw('data-la="apion"',c.enabled,'Usar mi API'))}
  ${setRow('Probarla antes que LRCLIB','',sw('data-la="apifirst"',c.first,'Probar primero'))}
  ${inp('url','Dirección','https://mi.api/letra?a={artist}&t={title}')}${inp('header_name','Cabecera (opcional)','Authorization')}${inp('header_value','Valor de la cabecera','')}${inp('synced_field','Campo con la letra sincronizada','syncedLyrics')}${inp('plain_field','Campo con la letra sin tiempos','plainLyrics')}
  <p><button class="btn pri" data-la="apisave">Guardar API</button></p></details></div>`}
function localPanels(){return `<div id="lc-panels" style="display:contents">${localPanelsInner()}</div>`}
function lcRefreshPanels(){const el=document.getElementById('lc-panels');if(el){el.innerHTML=localPanelsInner();return true}return false}

/* ---------- Archivo FLACo!: comparar la biblioteca y bajar lo que falta ---------- */
function archivePanel(s,row){return `<div class="panel2"><h3>Archivo FLACo!</h3>${row('Arte, letras y datos','Compara tus álbumes con el archivo y baja lo que te falta: imágenes, letras, biografías, fechas y formatos. Tus carpetas no se tocan',`<button class="btn pri" data-ar="open">${ic('refresh','sm')} Comparar</button>`)}
  <details class="mi2"><summary>Dirección del archivo</summary><p style="display:flex;gap:8px"><input id="arurl" value="${esc(s.archive_url)}" aria-label="Dirección del archivo" autocomplete="off" spellcheck="false" style="flex:1;min-width:0;padding:10px 12px;border-radius:10px;border:1px solid var(--ln);background:var(--s1);color:inherit"><button class="btn" data-ar="url">Guardar</button></p></details></div>`}

const AR={d:null,dlg:null,replace:false,busy:false,job:null};
function arDraw(msg){const g=AR.dlg;if(!g)return;const d=AR.d,j=AR.job,run=j&&j.running,y=g.querySelector('[data-arlist]'),top=y?y.scrollTop:0;
 const head=`<h3 style="margin:0 0 4px">Archivo FLACo!</h3>`,close=`<button class="btn" data-ar="close">Cerrar</button>`;
 if(msg||!d){g.innerHTML=head+`<p class="sub">${esc(msg||'Comparando…')}</p><p style="text-align:right;margin:0">${close}</p>`;return}
 const row=a=>`<div style="display:flex;gap:10px;align-items:center;padding:8px 0;border-bottom:1px solid var(--ln)"><div style="flex:1;min-width:0"><b>${esc(a.name)}</b> <span class="sub">${esc(a.artist)}${a.year?' · '+esc(a.year):''}</span>
  <div class="sub" style="font-size:12.5px">${a.match==='edition'?'En el archivo: '+esc(a.remote)+' ('+esc(a.remoteYear)+') · ':''}${a.missing?'Falta: '+esc(a.summary):a.total?'Ya tenés todo':'El archivo todavía no tiene nada de este disco'}</div>
  ${a.match==='same'&&a.notHereTracks.length?`<div class="sub" style="font-size:12.5px" title="${esc(a.notHereTracks.join(', '))}">${a.notHereTracks.length>1?'Temas que no tenés':'Tema que no tenés'}: ${esc(a.notHereTracks.slice(0,3).join(', '))}${a.notHereTracks.length>3?' y '+(a.notHereTracks.length-3)+' más':''}</div>`:''}</div>
  ${a.missing?`<button class="btn" data-ar="one" data-id="${a.id}"${run?' disabled':''}>Bajar</button>`:''}</div>`;
 const same=d.albums.filter(a=>a.match==='same'),other=d.albums.filter(a=>a.match==='edition'),n=same.reduce((t,a)=>t+a.missing,0)+d.artistItems;
 g.innerHTML=head+`<p class="sub" style="margin:0 0 8px">${same.length} de tus ${d.library} álbumes están igual en el archivo${other.length?', '+other.length+' en otra edición o año':''}. El archivo tiene ${d.notHere} que no tenés.</p>
  <label class="sub" style="display:flex;gap:8px;align-items:center;margin-bottom:8px"><input type="checkbox" data-arrep${AR.replace?' checked':''}${run?' disabled':''}> Reemplazar lo que ya tengo</label>
  <div data-arlist style="max-height:50vh;overflow:auto">${same.map(row).join('')}${other.length?`<h4 style="margin:16px 0 4px">Otra edición o año</h4><p class="sub" style="font-size:12.5px;margin:0">Solo se bajan si tocás «Bajar». Las letras pueden quedar corridas.</p>`+other.map(row).join(''):''}${d.albums.length?'':'<p class="sub">Ningún álbum tuyo coincide.</p>'}</div>
  ${j&&!run&&j.total?`<p class="sub" style="margin:8px 0 0">Bajados ${j.ok} de ${j.total}${j.errors.length?'. Fallaron: '+esc(j.errors.slice(0,3).join(' · ')):''}</p>`:''}
  <p style="display:flex;gap:8px;justify-content:flex-end;margin:14px 0 0">${close}<button class="btn pri" data-ar="all"${run||!n?' disabled':''}>${run?`Bajando ${j.done} de ${j.total}…`:n?`Bajar todo (${n})`:'Nada para bajar'}</button></p>`;
 const l=g.querySelector('[data-arlist]');if(l)l.scrollTop=top}
async function arCompare(fresh){try{AR.d=await api('/_local/api/archive/compare?replace='+(AR.replace?1:0)+(fresh?'&fresh=1':''));arDraw()}catch(e){AR.d=null;arDraw(e.msg||'No pude comparar')}}
async function arWatch(){if(AR.busy)return;AR.busy=true;
 try{for(;;){AR.job=await api('/_local/api/archive/job');if(!AR.job.running)break;arDraw();await new Promise(r=>setTimeout(r,700))}
  await arCompare(false);toast(AR.job.errors.length?'Terminó con errores':'Listo: recargá la página del álbum para verlo')}
 catch(e){}AR.busy=false}
async function arOpen(){const d=AR.dlg=document.createElement('dialog');d.style.cssText='width:min(92vw,640px);box-sizing:border-box;border:0;border-radius:18px;padding:18px;background:var(--s2);color:var(--tx);box-shadow:0 30px 80px rgba(0,0,0,.6)';document.body.appendChild(d);
 d.addEventListener('close',()=>{d.remove();if(AR.dlg===d)AR.dlg=null});
 d.addEventListener('change',e=>{if(e.target.matches('[data-arrep]')){AR.replace=e.target.checked;arCompare(false)}});
 AR.d=null;AR.job=null;arDraw();d.showModal();
 try{AR.job=await api('/_local/api/archive/job')}catch(e){}
 await arCompare(true);if(AR.job&&AR.job.running)arWatch()}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-ar]');if(!b)return;const a=b.dataset.ar;e.stopPropagation();
 if(a==='open')return arOpen();
 if(a==='close')return AR.dlg.close();
 if(a==='url'){if(await lcSave({archive_url:$('#arurl').value}))toast('Dirección guardada');return route()}
 if(a==='all'&&AR.replace&&!await confirm2('¿Reemplazar las imágenes, letras y datos que ya tenés por los del archivo?',{ok:'Reemplazar',danger:1}))return;
 b.disabled=true;
 try{await post('/_local/api/archive/get',{albums:a==='one'?[+b.dataset.id]:null,replace:AR.replace});arWatch()}
 catch(x){b.disabled=false;toast(x.msg||'No se pudo bajar')}},true);

const API_UI={tok:'',show:false};
const UPD_UI={res:null,busy:false,job:null,timer:0};
async function lcCheckUpdates(fresh,notify){
 if(UPD_UI.busy)return;UPD_UI.busy=true;
 if(S.view.kind==='settings')lcRefreshPanels();
 try{UPD_UI.res=await api('/_local/api/updates'+(fresh?'?fresh=1':''));
  if(notify)toast(UPD_UI.res.ok?(UPD_UI.res.update_available?'Hay una actualización disponible':(UPD_UI.res.ahead?'Estás probando una versión más nueva que GitHub':'Estás en la última versión')):'No se pudo comprobar')}
 catch(e){UPD_UI.res={ok:false,error:e.msg||'Error al comprobar'};if(notify)toast('No se pudo comprobar')}
 UPD_UI.busy=false;if(S.view.kind==='settings')lcRefreshPanels()}
const updName=u=>u.channel==='dev'?`${u.latest.version} (dev ${u.latest.dev_version})`:u.latest.version;
const updJob=j=>j.error?'No se pudo actualizar: '+j.error:j.step+(j.step==='Descargando'&&j.percent?' '+j.percent+'%':'');
/* ventana de aviso: cambios, botón y progreso */
function updDialog(){const u=UPD_UI.res;if(!u||!u.ok||!u.update_available||document.getElementById('upd-dlg'))return;
 const d=document.createElement('dialog');d.id='upd-dlg';d.style.cssText='width:min(92vw,520px);box-sizing:border-box;border:0;border-radius:18px;padding:18px;background:var(--s2);color:var(--tx);box-shadow:0 30px 80px rgba(0,0,0,.6)';
 d.innerHTML=`<h3 style="margin:0 0 4px">FLACo! Local ${esc(updName(u))}</h3>
  <p class="sub" style="margin:0 0 10px">${u.failed?'Esta versión ya se probó y no arrancó: se volvió a la anterior. ':''}${u.can_install?'La app se reinicia sola al terminar.':'Esta copia no está instalada: actualizala con git pull.'}</p>
  ${u.notes?`<div style="max-height:40vh;overflow:auto;white-space:pre-wrap;font-size:13px">${esc(u.notes)}</div>`:''}
  <p data-st class="sub" role="status" style="margin:10px 0 0;word-break:break-word;user-select:text"></p>
  <p style="display:flex;gap:8px;justify-content:flex-end;margin:14px 0 0"><button class="btn" data-x>Después</button>${u.can_install?'<button class="btn pri" data-up>Actualizar y reiniciar</button>':''}</p>`;
 document.body.appendChild(d);
 d.addEventListener('close',()=>{clearInterval(UPD_UI.timer);d.remove()});
 d.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;e.stopPropagation();
  if('x' in b.dataset){try{localStorage.setItem('updLater',u.latest.sha)}catch(x){}return d.close()}
  const st=d.querySelector('[data-st]');b.disabled=true;
  try{await post('/_local/api/updates/install')}catch(x){st.textContent=x.msg||'No se pudo actualizar';b.disabled=false;return}
  UPD_UI.timer=setInterval(async()=>{let j;try{j=await api('/_local/api/updates/job')}catch(x){return}
   st.textContent=updJob(j);if(!j.running){clearInterval(UPD_UI.timer);if(j.error)b.disabled=false}},500)});
 d.showModal()}
/* al abrir: comprobar en segundo plano; "Después" no vuelve a preguntar por la misma versión */
setTimeout(async()=>{await lcCheckUpdates(false);const u=UPD_UI.res;if(!u||!u.ok)return;
 if(u.rolled_back&&u.failed)return toast('La actualización no arrancó: seguís en la versión anterior');
 let later='';try{later=localStorage.getItem('updLater')}catch(x){}
 if(u.update_available&&!u.failed&&later!==u.latest.sha)updDialog()},4000);
function devRow(s,sw,row){
 if(!s.dev_available)return row('Developer Mode','Solo para colaboradores del proyecto. Todavía no está configurado en esta versión','');
 if(!s.dev_signed_in)return row('Developer Mode','Solo para colaboradores del proyecto','<button class="btn" data-la="devlogin">Entrar con GitHub</button>');
 return row('Developer Mode','Recibí también actualizaciones de desarrollo, no solo las de usuario',`<div style="display:flex;gap:8px;align-items:center"><button class="btn" data-la="devlogout">Cerrar sesión</button>${sw('data-la="devmode"',s.developer_mode,'Developer Mode')}</div>`)}
/* código para ingresar en github.com y espera de la respuesta */
async function devDialog(){if(document.getElementById('dev-dlg'))return;
 let j;try{j=await post('/_local/api/dev/login')}catch(x){return toast(x.msg||'No se pudo conectar con GitHub')}
 const d=document.createElement('dialog');d.id='dev-dlg';d.style.cssText='width:min(92vw,420px);box-sizing:border-box;border:0;border-radius:18px;padding:18px;background:var(--s2);color:var(--tx);box-shadow:0 30px 80px rgba(0,0,0,.6)';
 d.innerHTML=`<h3 style="margin:0 0 4px">Entrar con GitHub</h3><p class="sub" style="margin:0">Abrí <b style="user-select:text">${esc(j.url)}</b> e ingresá este código:</p>
  <p style="font-size:28px;letter-spacing:3px;text-align:center;user-select:text;margin:14px 0">${esc(j.code)}</p>
  <p data-st class="sub" role="status" style="margin:0">Esperando que lo autorices…</p>
  <p style="display:flex;justify-content:flex-end;margin:14px 0 0"><button class="btn" data-x>Cancelar</button></p>`;
 document.body.appendChild(d);let done=false,timer=0;
 d.addEventListener('close',()=>{clearInterval(timer);d.remove();if(!done)post('/_local/api/dev/cancel').catch(()=>{})});
 d.addEventListener('click',e=>{if(e.target.closest('[data-x]'))d.close()});
 timer=setInterval(async()=>{let j;try{j=await api('/_local/api/dev/job')}catch(x){return}
  if(j.running)return;clearInterval(timer);done=true;
  if(j.error){d.querySelector('[data-st]').textContent=j.error;d.querySelector('[data-x]').textContent='Cerrar';return}
  d.close();toast('Developer Mode activado');await lcLoad();route();if(UPD_UI.res)lcCheckUpdates(false)},1500);
 d.showModal()}
/* la ventana cargó: si es una versión recién instalada, queda confirmada */
addEventListener('load',()=>setTimeout(()=>post('/_local/api/updates/ready').catch(()=>{}),1500));
function updatePanel(s,sw,row){
 const baseVer=s.developer_mode?`${esc(s.version)} (dev ${esc(s.dev_version)})`:esc(s.version);
 const u=UPD_UI.res;
 const ver=(u&&u.ok&&u.ahead&&!u.update_available)?`${baseVer} · <span style="opacity:.75">Probando versión local</span>`:baseVer;
 let msg='Tocá «Buscar» para comprobar';
 if(UPD_UI.busy)msg='Comprobando…';
 else if(u){
  if(!u.ok)msg='No se pudo comprobar: '+esc(u.error||'sin conexión');
  else if(u.update_available)msg=`<b>Hay una versión nueva: ${esc(updName(u))}</b>`;
  else if(u.ahead)msg=`Estás probando una versión más nueva que GitHub (local ${esc(s.dev_version)} vs ${esc(u.latest.dev_version)} en git)`;
  else msg='Estás al día ('+(s.developer_mode?'canal dev':'canal usuario')+')';
 }
 return `<div class="panel2"><h3>Actualizaciones</h3>
  ${row('Versión instalada',ver,'')}
  ${devRow(s,sw,row)}
  ${row('Estado',msg,`<div>${u&&u.ok&&u.update_available?'<button class="btn pri" data-la="upd">Ver y actualizar</button> ':''}<button class="btn" data-la="checkupd"${UPD_UI.busy?' disabled':''}>${ic('refresh','sm')} Buscar</button></div>`)}</div>`}
function apiPanel(s,sw,row){const a=s.api;
 return `<div class="panel2"><h3>Ventana</h3>${row('Seguir en la bandeja al cerrar','La música sigue sonando. Para salir: «Salir» en el ícono, o Ctrl+Q',sw('data-la="tray"',s.close_to_tray,'Seguir en la bandeja'))}${row('Volumen parejo (ReplayGain)','Usa las etiquetas de tus archivos. Vale desde el próximo tema',sw('data-la="rg"',s.replaygain,'Volumen parejo'))}</div>
 <div class="panel2"><h3>API local</h3>${row('Activar la API local','Otras apps de tu PC ven qué suena y lo controlan. Solo en 127.0.0.1 y con token',sw('data-la="apilocal"',a.enabled,'API local'))}
  ${row('Estado',esc(a.listening?'Escuchando en '+a.url:a.error||'Desactivada'),'')}
  ${row('Puerto','',`<div><input id="apiport" inputmode="numeric" value="${a.port}" aria-label="Puerto" style="width:6em;padding:9px 10px;border-radius:10px;border:1px solid var(--ln);background:var(--s1);color:inherit"> <button class="btn" data-la="apiport">Guardar</button></div>`)}
  ${row('Token',API_UI.show?`<code style="word-break:break-all;user-select:all">${esc(API_UI.tok)}</code>`:'También está en '+esc(a.infoFile),`<div><button class="btn" data-la="tokshow">${API_UI.show?'Ocultar':'Ver'}</button> <button class="btn" data-la="tokcopy">Copiar</button> <button class="btn" data-la="tokregen">Generar nuevo</button></div>`)}</div>`}

async function lcSave(body){try{await post('/_local/api/config',body)}catch(e){toast(e.msg||'No se pudo guardar');return false}await lcLoad();return true}

/* al cambiar carpetas: esperar el escaneo y redibujar */
function lcWatch(){clearInterval(LC.timer);LC.timer=setInterval(async()=>{const s=await lcLoad();if(s.scanning)return;clearInterval(LC.timer);toast('Biblioteca actualizada');route()},1000)}

async function lcPick(){const d=document.createElement('dialog');d.style.cssText='width:min(92vw,520px);box-sizing:border-box;border:0;border-radius:18px;padding:18px;background:var(--s2);color:var(--tx);box-shadow:0 30px 80px rgba(0,0,0,.6)';document.body.appendChild(d);
 d.addEventListener('close',()=>d.remove());
 const draw=async path=>{const r=await api('/_local/api/dirs'+(path?'?path='+encodeURIComponent(path):''));
  d.innerHTML=`<h3 style="margin:0 0 4px">Agregar carpeta</h3><p class="sub" style="margin:0 0 10px;word-break:break-all">${esc(r.path)}</p>
  <p style="display:flex;gap:6px;flex-wrap:wrap;margin:0 0 8px"><button class="btn" data-p="${esc(r.parent)}">${ic('up','sm')} Carpeta anterior</button>${r.places.map(([n,p])=>`<button class="btn" data-p="${esc(p)}">${esc(n)}</button>`).join('')}</p>
  <p style="display:flex;gap:6px;margin:0 0 8px"><input data-path placeholder="O pegá una ruta (otro disco o una carpeta de red)" autocomplete="off" spellcheck="false" style="flex:1;min-width:0;padding:8px 12px;border-radius:10px;border:1px solid var(--ln);background:var(--s1);color:inherit"><button class="btn" data-go>Ir</button></p>
  <div style="max-height:45vh;overflow:auto">${r.dirs.map(n=>`<button class="mi" style="width:100%;text-align:left" data-p="${esc(r.path.replace(/\/$/,'')+'/'+n)}">${esc(n)}</button>`).join('')||'<p class="sub">No hay subcarpetas</p>'}</div>
  <p style="display:flex;gap:8px;justify-content:flex-end;margin:14px 0 0"><button class="btn" data-x>Cancelar</button><button class="btn pri" data-ok="${esc(r.path)}">Usar esta carpeta</button></p>`};
 d.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;e.stopPropagation();
  if('go' in b.dataset){const v=d.querySelector('[data-path]').value.trim().replace(/^"|"$/g,'');if(v)draw(v)}
  else if(b.dataset.p)draw(b.dataset.p);else if('x' in b.dataset)d.close();
  else if(b.dataset.ok){const s=await lcLoad();if(await lcSave({folders:[...s.folders,b.dataset.ok]})){d.close();toast('Escaneando…');lcWatch();route()}}});
 d.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('[data-path]')){e.preventDefault();d.querySelector('[data-go]').click()}});
 await draw();d.showModal()}

document.addEventListener('click',async e=>{const b=e.target.closest('[data-la]');if(!b)return;const a=b.dataset.la;
 if(a==='add')return lcPick();
 const s=await lcLoad();
 if(a==='scan'){await post('/_local/api/rescan');toast('Escaneando…');lcWatch()}
 else if(a==='del'){const f=s.folders[+b.dataset.i];if(!await confirm2('¿Quitar «'+f+'»? Sus temas salen de la biblioteca; los archivos quedan donde están.',{ok:'Quitar',danger:1}))return;if(await lcSave({folders:s.folders.filter(x=>x!==f)}))lcWatch()}
 else if(a==='lrclib')await lcSave({lrclib:!s.lrclib});
 else if(a==='rg')await lcSave({replaygain:!s.replaygain});
 else if(a==='tray')await lcSave({close_to_tray:!s.close_to_tray});
 else if(a==='devmode'){if(await lcSave({developer_mode:!s.developer_mode})&&UPD_UI.res)lcCheckUpdates(false)}
 else if(a==='devlogin')return devDialog();
 else if(a==='devlogout'){try{await post('/_local/api/dev/logout')}catch(x){toast('No se pudo cerrar la sesión')}await lcLoad();if(UPD_UI.res)lcCheckUpdates(false)}
 else if(a==='checkupd')return lcCheckUpdates(true,true);
 else if(a==='upd')return updDialog();
 else if(a==='apilocal')await lcSave({api:{enabled:!s.api.enabled}});
 else if(a==='apiport'){if(await lcSave({api:{port:$('#apiport').value}}))toast('Puerto guardado')}
 else if(a==='tokshow'||a==='tokcopy'){API_UI.tok=(await post('/_local/api/apitoken')).token;if(a==='tokshow')API_UI.show=!API_UI.show;else{try{await navigator.clipboard.writeText(API_UI.tok);toast('Token copiado')}catch(x){API_UI.show=true;toast('No pude copiar: seleccionalo a mano')}}}
 else if(a==='tokregen'){if(!await confirm2('¿Generar un token nuevo? Las apps que usaban el anterior dejan de funcionar.',{ok:'Generar',danger:1}))return;API_UI.tok=(await post('/_local/api/apitoken',{act:'regenerate'})).token}
 else if(a==='apion'||a==='apifirst'||a==='apisave'){const api_={};$$('[data-lapi]').forEach(i=>api_[i.dataset.lapi]=i.value.trim());
  if(a==='apion')api_.enabled=!s.custom_api.enabled;if(a==='apifirst')api_.first=!s.custom_api.first;
  if(await lcSave({custom_api:api_})&&a==='apisave')toast('API guardada')}
 if(!lcRefreshPanels())route()});

/* ---------- CD de audio: las pistas entran a la cola de FLACo! y suenan en la barra de siempre ---------- */
const CD={d:null,disc:'',edit:false,busy:false,was:false,anim:false,run:0,shown:false,leaving:false,left:0,note:''};
const CD_RIP=false;   /* «Copiar a FLAC» oculto por ahora: poner true para que vuelva */
IC.cd='M12 3a9 9 0 100 18 9 9 0 000-18zM12 9.6a2.4 2.4 0 100 4.8 2.4 2.4 0 000-4.8zM6.4 10.5a5.8 5.8 0 014.1-4.1M17.6 13.5a5.8 5.8 0 01-4.1 4.1';
IC.compass='M12 3a9 9 0 100 18 9 9 0 000-18zM15.8 8.2l-2.3 5.3-5.3 2.3 2.3-5.3z'; /* Explorar en la barra, para no confundirlo con el CD */
document.head.insertAdjacentHTML('beforeend',`<style>

.cdi{min-width:240px;flex:1}.cdi h1{margin:0 0 6px;font-size:clamp(32px,5vw,64px);line-height:1.05}
.cded{display:inline-flex;align-items:center;gap:8px;max-width:100%}.cded span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:240px}.cded .i:last-child{opacity:.6}
.cdb{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.cdt{display:flex;gap:14px;align-items:center;width:100%;padding:11px 12px;border:0;border-radius:10px;background:none;color:inherit;font:inherit;text-align:left;cursor:pointer}
.cdt:hover{background:rgba(255,255,255,.06)}.cdt.on{background:rgba(var(--acc),.18)}
.cdt small{width:2.5em;opacity:.6}.cdt span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wii{position:relative;display:flex;flex-direction:column;align-items:center;padding-top:12px;text-align:center}
.wiiclip{width:100%;height:270px;overflow:hidden}
.wiimove{width:200px;height:200px;margin:20px auto 0;transition:transform 1.1s cubic-bezier(.55,0,.85,.45)}
.wiicd{position:relative;width:200px;height:200px;border-radius:50%;box-shadow:0 10px 30px rgba(0,0,0,.5)}
.wiiface{position:relative;width:100%;height:100%;border-radius:50%;background:linear-gradient(rgba(214,217,230,calc(var(--mb,0)*.5)),rgba(214,217,230,calc(var(--mb,0)*.5))),conic-gradient(from 20deg,#c3c6d1,#f3b3c9 7%,#fbe7ac 11%,#b4eac6 15%,#b0cdf4 19%,#d3d6df 27%,#9c9fac 45%,#c3c6d1 50%,#f3b3c9 57%,#fbe7ac 61%,#b4eac6 65%,#b0cdf4 69%,#d3d6df 77%,#9c9fac 95%,#c3c6d1)}
.wiihub{position:absolute;inset:0;border-radius:50%;background:radial-gradient(circle closest-side,var(--bg,#0f0d13) 0 12%,#f4f5fa 12.6% 14%,#c9ccd8 14.6% 26%,#f4f5fa 26.6% 28%,#a9adbd 28.6% 34%,#eef0f6 34.6% 36%,transparent 36.8%)}
.wiicd::after{content:'';position:absolute;inset:0;border-radius:50%;pointer-events:none;opacity:calc(var(--mb,0)*.85);background:conic-gradient(from 35deg,transparent 0 6%,rgba(255,255,255,.7) 11%,transparent 17% 52%,rgba(255,255,255,.5) 58%,transparent 64%);-webkit-mask:radial-gradient(circle closest-side,transparent 0 36%,#000 37%);mask:radial-gradient(circle closest-side,transparent 0 36%,#000 37%)}
.wiitx h1{white-space:pre}.wiitx h1 span{display:inline-block}
.wiislot{width:260px;height:2px;border-radius:2px;background:currentColor;opacity:0;transform:scaleX(.2);transition:opacity .3s,transform .4s}
.wiitx{margin-top:26px}.wiitx h1{font-size:44px;margin:0 0 6px}.wiitx p{min-height:1.4em;margin:0}
.wii.slot .wiislot{opacity:.7;transform:none}.wii.gone .wiislot{opacity:0}.wii.gone .wiimove{visibility:hidden}
.wii.drop .wiimove{transform:translateY(260px)}
.sleeve.cd.wiiin .cov{animation:wiicov .7s cubic-bezier(.2,.8,.2,1) both}
.sleeve.cd.wiiin .disc{animation:wiidisc 1s cubic-bezier(.2,.8,.2,1) .8s both}
@keyframes wiicov{from{opacity:0;transform:scale(.82)}}
@keyframes wiidisc{0%{opacity:0;transform:translateX(0)}1%{opacity:1;transform:translateX(0)}}
@font-face{font-family:"FLACo Inter";src:url(/_local/font/latin) format("woff2");font-weight:100 900;font-display:swap;unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:"FLACo Inter";src:url(/_local/font/latin-ext) format("woff2");font-weight:100 900;font-display:swap;unicode-range:U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF}
/* la fuente va con la app: «Segoe UI» no existe en Linux y cada PC ponía otra */
body{font-family:"FLACo Inter",system-ui,sans-serif}
.cdtl [data-more]{visibility:hidden}
/* temas de CD en «Me gusta»: filas normales; sin el disco puesto, solo portada y texto en gris */
.tr.cdtr [data-more]{visibility:hidden}
.tr.cdtr .tci,.tr.cdtr .ttx{transition:opacity .4s,filter .4s}
.tr.cdtr.off .tci,.tr.cdtr.off .ttx{opacity:.45;filter:grayscale(1)}
.wiiclose{margin-top:18px;padding:6px 10px;border:0;border-radius:8px;background:none;color:inherit;font:inherit;font-size:12px;opacity:.38;cursor:pointer;display:inline-flex;align-items:center;gap:6px;transition:opacity .25s,visibility .25s}
.wiiclose .i{width:13px;height:13px;transform:rotate(180deg)}
.wiiclose:hover,.wiiclose:focus-visible{opacity:.85}
.wii:not([data-mode="empty"]) .wiiclose{visibility:hidden;opacity:0}
.wii.dvd .wiiface,.dvddisc .wiiface{filter:sepia(.5) hue-rotate(205deg) saturate(1.7)}
/* pantalla del DVD: el logo al costado */
.dvdv{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:48px 88px;min-height:calc(100vh - 240px);padding:24px 0;box-sizing:border-box}
.dvdlogo{flex:none;width:clamp(200px,24vw,320px);aspect-ratio:391/225;background:var(--tx);-webkit-mask:url(data:image/png;base64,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) center/contain no-repeat;mask:url(data:image/png;base64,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) center/contain no-repeat}
.dvdinfo{flex:1 1 320px;max-width:520px;min-width:0}
.dvdinfo h1.h{font-size:clamp(38px,5vw,68px);font-weight:850;line-height:1.02;letter-spacing:-.03em;margin:10px 0 14px;overflow-wrap:anywhere}
.dvdv.l2 .dvdinfo h1.h{font-size:clamp(32px,4vw,50px)}.dvdv.l3 .dvdinfo h1.h{font-size:clamp(26px,3vw,38px)}
.dvdinfo p{margin:0;font-size:16px;color:var(--mu)}
.dvdacts{display:flex;flex-wrap:wrap;gap:12px;margin:28px 0}
.dvdplay,.dvdout{display:inline-flex;align-items:center;gap:10px;height:52px;border-radius:99px;font:inherit;font-weight:700;cursor:pointer;transition:transform .18s,background .18s}
.dvdplay{padding:0 30px 0 24px;border:0;background:var(--tx);color:var(--s1);font-size:16px}.dvdplay svg{width:22px;height:22px;fill:currentColor}
.dvdout{padding:0 22px;border:1px solid var(--ln);background:rgba(var(--fg),.06);color:var(--tx);font-size:14px}.dvdout:hover{background:rgba(var(--fg),.12)}
.dvdplay:hover,.dvdout:hover{transform:translateY(-2px)}
.dvdv.in .dvdlogo{animation:wiicov .7s cubic-bezier(.2,.8,.2,1) both}
@media(max-width:700px){.dvdv{gap:32px;text-align:center}.dvdlogo{width:min(56vw,230px)}.dvdacts{justify-content:center}}
@media(prefers-reduced-motion:reduce){.dvdv.in .dvdlogo{animation:none}}
.rb.disc-in{position:relative}.rb.disc-in::after{content:"";position:absolute;top:9px;right:9px;width:8px;height:8px;border-radius:50%;background:rgb(var(--acc))}
</style>`);
const CDNOART='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" fill="#1d1a25"/><circle cx="12" cy="12" r="5" fill="none" stroke="#55506a" stroke-width=".6"/><circle cx="12" cy="12" r="1.2" fill="#55506a"/></svg>');
const cdTime=s=>fmt(Math.round(s));
const cdTitle=n=>((CD.d.meta||{}).titles||{})[n]||'Pista '+n;
const cdData=()=>!!(CD.d&&CD.d.meta&&CD.d.meta.data);
const cdEd=o=>[o.album,o.year,o.discs>1?'caja de '+o.discs+' discos':''].filter(Boolean).join(' · ');
IC.eject='M12 5l7 9H5zM5 19h14';IC.tick='M5 12.5l4.5 4.5L19 7.5';IC.down='M6 9.5l6 6 6-6';
const cdKeepNames=()=>post('/_local/api/cd/names',{disc:CD.d.disc,meta:CD.d.meta}).catch(()=>{});
function cdEditions(btn){const m=CD.d.meta,r=btn.getBoundingClientRect();
 menu(m.options.map(o=>({label:cdEd(o),icon:o.id===m.id?'tick':'cd',fn:()=>{CD.d.meta={...o,options:m.options,source:m.source};cdRename();cdDraw();cdKeepNames()}})),r.left,r.bottom+6)}
const DVDART='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#8f8bff"/><stop offset="1" stop-color="#2a1d52"/></linearGradient></defs><rect width="100" height="100" fill="url(#g)"/><g fill="none" stroke="#fff"><circle cx="50" cy="44" r="27" stroke-width=".8" opacity=".55"/><circle cx="50" cy="44" r="8" stroke-width="2"/></g><path d="M47 40l7 4-7 4z" fill="#fff"/><text x="50" y="90" fill="#fff" font-family="sans-serif" font-weight="800" font-size="14" letter-spacing="3" text-anchor="middle">DVD</text></svg>');
const cdHas=d=>!!(d&&(d.dvd||d.tracks.length));
function cdDvd(d){const name=d.dvd.title,len=name.length>28?' l3':name.length>14?' l2':'';S.view={kind:'cd',tracks:[]};accentFrom(DVDART);
 setView(`<div class="dvdv${len}${CD.shown?' in':''}">
 <div class="dvdlogo" role="img" aria-label="DVD Video"></div>
 <div class="dvdinfo"><div class="sub kick">Película en DVD</div><h1 class="h">${esc(name)}</h1><p>Se abre acá mismo, con los menús del disco.</p>
  <div class="dvdacts"><button class="dvdplay" data-cd="dvd"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>Ver película</button><button class="dvdout" data-cd="eject">${ic('eject','sm')} Expulsar</button></div></div></div>`);cdDrives()}
function cdDraw(){if(S.view.kind!=='cd')return;const d=CD.d,r=d.rip,m=d.meta||{};
 if(CD.leaving)return;
 if(!cdHas(d)){if(!$('#wiist')&&$('#view .sleeve.cd,#view .dvdv')&&!spinCalm()&&!document.hidden)cdLeave();else{wiiStage(cdIdle());cdDrives()}return}
 if(CD.anim){if(spinCalm())CD.anim=false;else{wiiStage(CD.busy?'search':'found');cdDrives();return}}
 if(d.dvd){cdDvd(d);return}
 const q=new URLSearchParams({id:m.id||'',artist:m.artist||'',album:m.album||''}),total=d.tracks.reduce((a,t)=>a+t.dur,0),opts=m.options||[],tracks=cdTracks();
 const art=m.id||(m.artist&&m.album)?'/_local/api/cd/cover?'+q:CDNOART,name=m.album||'CD de audio';
 const field=(k,label)=>`<input class="inp" data-cdf="${k}" placeholder="${label}" value="${esc(m[k]||'')}" aria-label="${label}">`;
 /* solo se avisa de los datos cuando hay algo para revisar */
 const note=CD.busy?'Buscando datos del disco…':m.data?'':m.source?(m.source==='MusicBrainz'?'':'Datos: '+m.source):m.error||'No encontré este disco. Tocá el lápiz, escribí artista y álbum y buscalo.';
 S.view={kind:'cd',tracks};accentFrom(art);
 setView(`<div class="hero alh"><div class="sleeve cd${CD.shown?' wiiin':''}${cdOn()?' now':''}" data-al="-1"><div class="disc"><i></i></div><span class="cov jc"><img src="${esc(art)}" alt="" onerror="this.onerror=null;this.src=CDNOART"><i class="jwrib"></i><i class="jwshine"></i></span></div>
 <div class="ht"><div class="sub kick">Álbum</div><h1 class="h ${hl(name)}">${esc(name)}</h1><div><b>${esc(m.artist||'Artista desconocido')}</b>${m.year?' · '+esc(m.year):''} · ${d.tracks.length} canciones, ${totalTime(total)}</div>
 <div class="chips"><span class="chip">${m.data?'CD de archivos · '+esc([...new Set(d.tracks.map(t=>t.ext.toUpperCase()))].join(', ')):'CD · 44.1 kHz · 16-bit · estéreo'}</span></div>${note?`<p class="sub">${esc(note)}</p>`:''}
 <div class="acts sec">${m.album?wikiBtn('',(m.artist||'')+' '+m.album+' álbum',''):''}${m.data?'':`<button class="ibtn" data-cd="edit" aria-label="${CD.edit?'Listo':'Editar'}" title="${CD.edit?'Listo':'Editar'}">${ic(CD.edit?'tick':'edpen')}</button>`}${!CD.busy&&!m.source?`<button class="btn" data-cd="retry">${ic('refresh','sm')} Reintentar</button>`:''}${opts.length>1?`<button class="btn cded" data-cd="ed" aria-haspopup="menu" title="Cambiar de edición">${ic('cd','sm')}<span>${esc(cdEd(opts.find(o=>o.id===m.id)||opts[0]))}</span>${ic('down','sm')}</button>`:''}${CD_RIP&&!m.data?`<button class="btn" data-cd="rip"${r.running?' disabled':''}>${r.running?`Copiando ${r.done} de ${r.total}…`:'Copiar a FLAC'}</button>`:''}</div></div></div>
 ${r.error?`<p style="color:var(--bad)">${esc(r.error)}</p>`:''}
 ${CD.edit?`<div class="panel2"><div class="flex" style="flex-wrap:wrap;gap:8px">${field('artist','Artista')}${field('album','Álbum')}${field('year','Año')}<button class="btn" data-cd="search">Buscar</button></div></div>
 <div style="margin-top:22px">${d.tracks.map(t=>`<div class="cdt"><small>${t.n}</small><input class="inp" style="flex:1;max-width:none" data-cdt="${t.n}" value="${esc(cdTitle(t.n))}" aria-label="Título de la pista ${t.n}"></div>`).join('')}</div>`
 :`${vBar(`<button class="ibtn" data-cd="eject" aria-label="Expulsar CD" title="Expulsar CD">${ic('eject','sm')}</button>`)}<div class="tl cdtl">${tracks.map((t,i)=>trow(t,i,false)).join('')}</div>`}`);
 if(!CD.edit)vBarInit();cdDrives()}
/* con más de una lectora: botones para pasar de una a otra */
function cdDrives(){const old=$('#cddrv');if(old)old.remove();const d=CD.d;if(S.view.kind!=='cd'||!d||!d.drives||d.drives.length<2)return;
 $('#view').insertAdjacentHTML('afterbegin',`<div id="cddrv" role="group" aria-label="Lectora" style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center;margin:0 0 18px">${d.drives.map(x=>`<button class="btn${x.id===d.current?' pri':''}" data-cddrv="${esc(x.id)}" aria-pressed="${x.id===d.current}">${ic('cd','sm')} ${esc(x.name)} · ${x.disc?'con disco':'vacía'}</button>`).join('')}</div>`)}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-cddrv]');if(!b)return;const id=b.dataset.cddrv;if(!CD.d||id===CD.d.current)return;
 cdKeep();CD.edit=false;
 try{await post('/_local/api/cd/drive',{id})}catch(x){toast(x.msg||'No se pudo cambiar de lectora');return}
 cdEject('Cambiaste de lectora');CD.d.current=id;cdDrives()});
/* sin disco: justo después de sacarlo la lectora puede decir un momento «cargando», y no hay que girar por eso */
const cdIdle=()=>CD.d.drive&&Date.now()<(CD.reading||0)?'read':CD.d.loading&&Date.now()-CD.left>4000?'read':CD.d.drive?'empty':'nodrive';
/* se cerró la bandeja: el disco gira como leyendo; si no aparece nada, para y vuelve el texto */
function cdRead(ms=6000){CD.reading=Date.now()+ms;cdDraw();clearTimeout(CD.readT);
 const fin=()=>{if(CD.d&&CD.d.loading){CD.reading=Date.now()+2000;CD.readT=setTimeout(fin,2000)}else{CD.reading=0;cdDraw()}};   /* mientras la lectora siga cargando, sigue girando */
 CD.readT=setTimeout(fin,ms)}
/* del menú del disco a «Poné un CD»: el álbum se desvanece y el disco asoma por la ranura */
function cdLeave(){const v=$('#view');CD.leaving=true;CD.left=Date.now();closeMenu();accentFrom('');v.style.pointerEvents='none';
 const out=v.animate([{opacity:1,transform:'none'},{opacity:0,transform:'translateY(18px) scale(.98)'}],{duration:420,easing:'cubic-bezier(.4,0,.6,1)',fill:'forwards'});
 out.onfinish=()=>{CD.leaving=false;v.style.pointerEvents='';
  if(S.view.kind==='cd'){if(cdHas(CD.d))cdDraw();else{S.view={kind:'cd',tracks:[]};wiiStage(cdIdle());wiiBack($('#wiist'));cdDrives()}}
  out.cancel()}}
function wiiBack(el){const o={duration:1000,easing:'cubic-bezier(.2,.8,.2,1)',fill:'backwards'};
 el.querySelector('.wiimove').animate([{transform:'translateY(260px)'},{transform:'none'}],o);
 el.querySelector('.wiislot').animate([{opacity:.7,transform:'none'},{opacity:.7,transform:'none',offset:.6},{opacity:0,transform:'scaleX(.2)'}],{duration:1300});
 el.querySelector('.wiitx').animate([{opacity:0,transform:'translateY(10px)'},{opacity:1,transform:'none'}],{...o,duration:700,delay:250})}
/* guarda lo que se haya escrito antes de redibujar */
function cdKeep(){const d=CD.d;if(!d||!$('[data-cdf],[data-cdt]'))return;d.meta=d.meta||{};d.meta.titles={...d.meta.titles};
 $$('[data-cdf]').forEach(i=>d.meta[i.dataset.cdf]=i.value.trim());$$('[data-cdt]').forEach(i=>d.meta.titles[i.dataset.cdt]=i.value)}

/* ---------- animación del disco, como el canal de discos de la Wii ----------
   quieto y sin disco -> gira mientras se lee y se busca -> baja por la ranura -> destello -> el CD.
   La escena no se vuelve a dibujar mientras exista, así el giro no salta. */
const WII={a:0,v:0,to:0,el:null,since:0};
const WIIPONE=['Poné un CD o DVD','Lo detecto solo apenas lo metas.'];
const WIITXT={empty:WIIPONE,nodrive:['No hay lectora','No encontré ninguna lectora de discos.'],read:WIIPONE,search:WIIPONE,found:WIIPONE};
function wiiStage(mode){
 let el=$('#wiist');
 if(!el){setView(`<div id="wiist" class="wii"><div class="wiiclip"><div class="wiimove"><div class="wiicd" aria-hidden="true"><div class="wiiface"></div><i class="wiihub"></i></div></div></div><div class="wiislot"></div><div class="wiitx" role="status"><h1 class="h"></h1><p class="sub"></p><button class="wiiclose" data-cd="close">${ic('eject','sm')} Cerrar bandeja</button></div></div>`);
  el=$('#wiist');WII.el=el;WII.v=0;WII.since=0;let prev=performance.now();
  const step=t=>{if(WII.el!==el||!el.isConnected)return;const dt=Math.min(.05,(t-prev)/1000);prev=t;
   WII.v+=(WII.to-WII.v)*Math.min(1,dt*2.6);WII.a=(WII.a+WII.v*dt)%360;
   el.style.setProperty('--mb',(spinCalm()?0:WII.v/3000).toFixed(2));
   const f=el.querySelector('.wiiface');if(!spinCalm())f.style.transform=`rotate(${WII.a.toFixed(2)}deg)`;requestAnimationFrame(step)};
  requestAnimationFrame(step)}
 const spin=mode==='read'||mode==='search'||mode==='found';
 WII.to=spin?3000:0   /* 500 rpm, un CD real a 1x leyendo cerca del centro */;if(spin&&!WII.since)WII.since=Date.now();if(!spin)WII.since=0;
 const bt=el.querySelector('.wiiclose'),open=!CD.blind&&!!(CD.d&&CD.d.tray),act=open?'close':'open';
 if(bt.dataset.cd!==act||!bt.dataset.on){bt.dataset.on='1';bt.dataset.cd=act;bt.innerHTML=`${ic('eject','sm')} ${open?'Cerrar':'Abrir'} bandeja`}
 /* si Windows no dice cómo está la bandeja, quedan los dos botones */
 let otro=el.querySelector('#wii-cerrar');
 if(CD.blind&&!otro){otro=document.createElement('button');otro.id='wii-cerrar';otro.className='wiiclose';otro.dataset.cd='close';otro.innerHTML=`${ic('eject','sm')} Cerrar bandeja`;bt.after(otro)}
 if(!CD.blind&&otro){otro.remove();otro=null}
 for(const x of [bt,otro])if(x)x.style.visibility=spin||mode==='nodrive'?'hidden':'';
 el.dataset.mode=mode;el.classList.toggle('dvd',!!(CD.d&&CD.d.dvd));wiiText(el,mode,spin);
 if(mode==='found'&&!el.dataset.go){el.dataset.go='1';wiiReveal(el)}}
/* al detectar el disco, el CD se chupa el texto letra por letra */
function wiiText(el,mode,spin){const [tt,sb]=WIITXT[mode].map(x=>window.FLACO_T?window.FLACO_T(x):x),h=el.querySelector('h1'),p=el.querySelector('p');
 if(el.dataset.txt!==tt){el.dataset.txt=tt;h.innerHTML=[...tt].map(c=>`<span aria-hidden="true">${c}</span>`).join('');h.setAttribute('aria-label',tt);p.textContent=sb}
 const parts=[...h.children,p];
 if(!spin){delete el.dataset.out;parts.forEach(n=>n.getAnimations().forEach(a=>a.cancel()));return}
 if(el.dataset.out||spinCalm())return;el.dataset.out='1';
 const c=el.querySelector('.wiicd').getBoundingClientRect(),cx=c.x+c.width/2,cy=c.y+c.height/2;
 p.animate([{opacity:getComputedStyle(p).opacity},{opacity:0,transform:'translateY(14px)'}],{duration:350,fill:'forwards'});
 [...h.children].forEach((n,i)=>{const r=n.getBoundingClientRect(),dx=cx-r.x-r.width/2,dy=cy-r.y-r.height/2;
  n.animate([{transform:'none',opacity:1},{transform:'translateY(10px) scale(1.12)',opacity:1,offset:.25},
   {transform:`translate(${dx*.55+dy*.25}px,${dy*.55}px) rotate(200deg) scale(.7)`,opacity:1,offset:.65},
   {transform:`translate(${dx}px,${dy}px) rotate(540deg) scale(0)`,opacity:0}],
   {duration:850,delay:150+i*55,easing:'cubic-bezier(.45,0,.75,.5)',fill:'forwards'})})}
const wiiWait=ms=>new Promise(r=>setTimeout(r,ms));
function wiiCover(){const m=CD.d.meta||{};if(!m.id&&!(m.artist&&m.album))return Promise.resolve();
 const q=new URLSearchParams({id:m.id||'',artist:m.artist||'',album:m.album||''}),i=new Image();
 return Promise.race([new Promise(r=>{i.onload=i.onerror=r;i.src='/_local/api/cd/cover?'+q}),wiiWait(5000)])}
async function wiiReveal(el){const run=CD.run,alive=()=>CD.run===run&&el.isConnected;
 /* gira un rato aunque el disco ya se conozca, y espera la tapa para que no aparezca de golpe */
 await Promise.all([wiiCover(),wiiWait(Math.max(0,2800-(Date.now()-WII.since)))]);if(!alive())return;
 el.classList.add('slot');await wiiWait(450);if(!alive())return;
 el.classList.add('drop');await wiiWait(1150);if(!alive())return;
 el.classList.add('gone');await wiiWait(380);if(!alive())return;
 CD.anim=false;CD.shown=true;cdDraw();setTimeout(()=>{CD.shown=false},2600)}

/* mira la lectora cada 3 s: detecta el disco solo y sigue la copia */
/* cartel «¡detectado!»: sube desde abajo y se va, 2 s en total */
function cdFound(text){const v=$('#view').getBoundingClientRect(),el=document.createElement('div');
 el.textContent=text;el.setAttribute('role','status');
 el.style.cssText=`position:fixed;left:${v.left+v.width/2}px;top:${Math.max(v.top,0)+24}px;translate:-50% 0;z-index:999;pointer-events:none;white-space:nowrap;font-size:26px;font-weight:800;text-shadow:0 2px 12px #0006`;
 document.body.append(el);
 const y=n=>spinCalm()?'none':`translateY(${n}px)`;
 el.animate([{opacity:0,transform:y(40)},{opacity:1,transform:y(0),offset:.25},{opacity:1,transform:y(0),offset:.8},{opacity:0,transform:y(-12)}],
  {duration:2000,easing:'ease-out',fill:'forwards'}).onfinish=()=>el.remove()}
async function cdPoll(){try{const s=await api('/_local/api/cd'),btn=$('#rail [data-go="#/cd"]');
  if(btn)btn.classList.toggle('disc-in',!!s.disc);
  if((s.note||'')!==CD.note){CD.note=s.note||'';if(CD.note)toast(CD.note)}
  if(CD.closing&&!s.disc)s.tray=false;   /* la bandeja todavía está entrando: que no corte la animación */
  const closed=CD.was&&CD.d&&CD.d.tray&&!s.tray&&!s.disc&&s.current===CD.d.current;
  if(s.tray||s.disc){CD.reading=0;clearTimeout(CD.readT)}
  if(s.disc!==CD.disc&&S.view.kind==='liked')setTimeout(cdLikedDraw,0);
  if(s.disc!==CD.disc){const inserted=!!s.disc&&CD.was;cdEject();CD.edit=false;CD.disc=s.disc;CD.d=s;CD.run++;CD.anim=!!s.disc;CD.shown=false;
   const st=$('#wiist');if(st&&st.dataset.go){delete st.dataset.go;st.classList.remove('slot','drop','gone')}   /* lo sacaron a mitad de la animación */
   if(inserted){if(S.view.kind==='cd')cdFound(s.dvd?'DVD detectado!':'CD detectado!');else toast(s.dvd?'Se detectó un DVD':'Se detectó un CD')}
   if(s.disc&&!s.dvd)cdNames();else{CD.busy=false;cdDraw()}}
  else if(CD.d&&(s.rip.running||CD.d.rip.running)){cdKeep();CD.d.rip=s.rip;if(!s.rip.running)toast(s.rip.error?'No se pudo copiar el disco':'Disco copiado');cdDraw()}
  else if(!s.disc&&(!CD.d||s.loading!==CD.d.loading||s.drive!==CD.d.drive||s.tray!==CD.d.tray)){CD.d=s;cdDraw()}
  if(closed)cdRead();
  CD.d=CD.d||s;CD.was=true;
  const k=JSON.stringify([s.drives,s.current]);if(k!==CD.drk||(S.view.kind==='cd'&&!$('#cddrv')&&!CD.leaving)){CD.drk=k;CD.d.drives=s.drives;CD.d.current=s.current;cdDrives()}}catch(e){}
 setTimeout(cdPoll,S.view.kind==='cd'?1500:3000)}
/* la bandeja se mira aparte, cada 1,5 s, para que el botón cambie enseguida */
async function cdTray(){
 try{if(S.view.kind==='cd'&&CD.d&&!cdHas(CD.d)&&!CD.closing){const t=await api('/_local/api/cd/tray');
  if(!CD.closing){const antes=!!CD.d.tray,cambio=antes!==t.open||CD.blind!==!t.known;CD.blind=!t.known;CD.d.tray=t.open;
   if(t.busy)cdRead(5000);else if(t.known&&antes&&!t.open)cdRead();else{if(t.open){CD.reading=0;clearTimeout(CD.readT)}if(cambio||t.open)cdDraw()}}}}catch(e){}
 setTimeout(cdTray,600)}
async function cdNames(){const disc=CD.disc;CD.busy=true;cdDraw();
 try{const d=await api('/_local/api/cd?names=1');if(d.disc===disc&&CD.disc===disc)CD.d=d}catch(e){CD.d.meta={error:'La búsqueda de datos falló. Probá con «Reintentar».'}}
 CD.busy=false;cdRename();cdDraw()}
function vCd(){rail('#/cd');accentFrom('');S.view={kind:'cd',tracks:[]};
 if(CD.d){cdDraw();cdDrives()}else wiiStage('empty')}
const cdOn=()=>!!(S.cur&&S.cur.cd);
/* cada tema de cada disco tiene su número propio (negativo, para no chocar con la biblioteca) */
const cdId=(disc,n)=>{let h=0;for(const c of disc)h=(h*31+c.charCodeAt(0))%1000000007;return-(h*100+n)};
/* la tapa del CD lleva el disco en la dirección: con una fija, la ventana reusaba la del disco anterior */
window.cdCov=()=>{const m=(CD.d&&CD.d.meta)||{};return '/_local/api/cd/cover?'+new URLSearchParams({id:m.id||'',artist:m.artist||'',album:m.album||'',disc:CD.disc||'',ph:1})};
const cdTracks=()=>{const m=CD.d.meta||{};return CD.d.tracks.map(t=>({id:cdId(CD.disc,t.n),cd:t.n,no:t.n,std:true,src:'CD · 16 bit / 44,1 kHz',src_short:'CD 44.1/16',title:cdTitle(t.n),artist:t.artist||m.artist||'Artista desconocido',album:m.album||'CD de audio',album_id:-1,artist_id:0,dur:t.dur,
 ...(m.data?{ext:t.ext,std:false,src:'CD · '+t.ext.toUpperCase(),src_short:'CD '+t.ext.toUpperCase()}:{})}))};
/* al cambiar de edición o corregir nombres, la cola se actualiza sin cortar el audio */
function cdRename(){if(!CD.d||!CD.d.tracks.length)return;const now=cdTracks(),was=cdOn()?S.cur.artist+'|'+S.cur.title:'';cdLikeNames(now);S.queue.forEach(t=>{const u=t.cd&&now.find(x=>x.cd===t.cd);if(u)Object.assign(t,u)});
 if(cdOn()){$('#npt').textContent=S.cur.title;$('#npa').textContent=S.cur.artist+' · '+S.cur.album;$('#npc').src=cov('album',-1,128)+'&t='+Date.now();document.title=S.cur.title+' · '+S.cur.artist;if(was!==S.cur.artist+'|'+S.cur.title)cdLyrics(S.cur)}}
/* letras de un CD: la pista no está en la base, así que se piden por nombre (Archivo FLACo! y después LRCLIB o tu API) */
const cdFetch=window.fetch.bind(window);
window.fetch=function(u,o){const m=typeof u==='string'&&u.match(/^\/api\/lyrics\/(-\d+)$/),t=m&&S.queue.find(x=>x.cd&&x.id===+m[1]);
 if(!t)return cdFetch(u,o);
 /* sin nombres todavía («Pista 1», «Artista desconocido») no hay nada que buscar */
 const known=t.artist!=='Artista desconocido'&&t.title!=='Pista '+t.cd;
 return cdFetch('/_local/api/cd/lyrics?'+new URLSearchParams(known?{artist:t.artist,title:t.title,album:t.album==='CD de audio'?'':t.album,no:t.cd,dur:t.dur}:{}),o)};
function cdLyrics(t){S.lyr=null;S.lyrIdx=-1;S.fsLine=-2;ui.panel();api('/api/lyrics/'+t.id).then(l=>{if(S.cur===t){S.lyr=l;S.fsLine=-2;ui.panel();fsTick()}}).catch(()=>{if(S.cur===t){S.lyr={synced:false,lines:[]};ui.panel()}})}
/* sin disco no quedan pistas en la cola */
function cdEject(msg){if(!S.queue.some(t=>t.cd))return;
 if(cdOn()){D.forEach(a=>{a.pause();a.removeAttribute('src');a.load();a._t=null});S.queue=[];S.order=[];S.idx=-1;S.cur=null;$('#npt').textContent=msg||'Sacaste el CD';$('#npa').textContent='';ui.playState();syncHearts()}
 else{const cur=S.queue[S.idx];S.queue=S.queue.filter(t=>!t.cd);S.idx=S.queue.indexOf(cur);buildOrder(S.idx)}
 qChanged()}
/* ---------- me gusta de temas de CD: se guardan aparte y en «Me gusta» se ven apagados si el disco no está puesto ---------- */
const CDL={all:{}};
const cdLikeData=t=>{const m=CD.d.meta||{};return{id:t.id,disc:CD.disc,n:t.cd,title:t.title,artist:t.artist,album:t.album,dur:t.dur,mbid:m.id||''}};
async function cdLikesLoad(){CDL.all=(await api('/_local/api/cd/likes')).likes;syncHearts();if(S.view.kind==='liked')cdLikedDraw();else if(S.view.kind==='cd')cdDraw()}
const cdLikePost=(id,data)=>post('/_local/api/cd/likes',{id,data});
function cdLikeNames(now){now.forEach(t=>{const o=CDL.all[t.id];if(!o)return;const d=cdLikeData(t);
 if(o.title!==d.title||o.artist!==d.artist||o.album!==d.album){CDL.all[t.id]=d;cdLikePost(t.id,d).catch(()=>{})}})}
const cdToggle=toggleLike;
toggleLike=async function(id){if(id>=0)return cdToggle(id);
 const old=CDL.all[id],t=!old&&((CD.d&&CD.d.tracks.length?cdTracks():[]).find(x=>x.id===id));if(!old&&!t)return;
 if(old){delete CDL.all[id];S.liked.delete(id)}else{CDL.all[id]=cdLikeData(t);S.liked.add(id)}
 syncHearts();if(!old)$$('[data-like="'+id+'"] svg').forEach(s=>s.classList.add('pop'));
 try{await cdLikePost(id,old?null:CDL.all[id])}catch(e){if(old){CDL.all[id]=old;S.liked.add(id)}else{delete CDL.all[id];S.liked.delete(id)}syncHearts();toast('No se pudo guardar el me gusta')}
 if(S.view.kind==='liked')cdLikedDraw()};
function cdLikedDraw(){if(S.view.kind!=='liked')return;const tl=$('#view .tl');if(!tl)return;
 const list=Object.values(CDL.all).sort((a,b)=>a.album.localeCompare(b.album)||a.disc.localeCompare(b.disc)||a.n-b.n);
 $$('.cdtr',tl).forEach(r=>r.remove());
 const lib=S.view.tracks.filter(t=>!t.cdLiked),base=lib.length,puesto=CD.d&&CD.d.tracks&&CD.d.tracks.length?cdTracks():[];
 /* cuentan como un tema más; sin su disco puesto quedan marcados (cdOff) y la cola los saltea */
 const mios=list.map(x=>{const t=x.disc===CD.disc&&puesto.find(p=>p.cd===x.n);
  return t?{...t,id:x.id,cdLiked:true}:{id:x.id,cd:x.n,cdOff:true,cdLiked:true,title:x.title,artist:x.artist,album:x.album,album_id:-1,artist_id:0,dur:x.dur,std:true,src:'CD · 16 bit / 44,1 kHz',src_short:'CD 44.1/16'}});
 S.view.tracks=lib.concat(mios);
 const meta=$$('#view .plmeta span'),n=S.view.tracks.length;
 if(meta.length>1){meta[meta.length-2].textContent=n+(n===1?' canción':' canciones');meta[meta.length-1].textContent=totalTime(S.view.tracks.reduce((a,t)=>a+t.dur,0))}
 const none=$('.empty',tl);if(none)none.style.display=list.length?'none':'';
 if(!list.length)return;
 /* van en la misma lista y con la misma fila que el resto (trow), siguiendo la numeración */
 let html=mios.map((t,k)=>trow(t,base+k,true,true)).join('');
 if(!$('.tr.lh',tl))html=`<div class="tr hd lh cdtr"><span class="ix">#</span><span>Título</span><span></span><span></span><span class="qcw">Calidad</span><span></span><span></span><span class="du">${ic('clock','sm')}</span></div>`+html;
 const box=document.createElement('div');box.innerHTML=html;
 let k=0;[...box.children].forEach(r=>{
  if(!r.classList.contains('hd')){const x=list[k],off=mios[k].cdOff,img=$('.tci',r);
   r.classList.add('cdtr');if(off)r.classList.add('off');r.title=off?'Poné este CD para escucharlo':'';
   r.style.setProperty('--i',Math.min(base+k,20));
   img.removeAttribute('data-go');img.removeAttribute('title');img.onerror=()=>{img.onerror=null;img.src=CDNOART};
   img.src='/_local/api/cd/cover?'+new URLSearchParams({id:x.mbid,artist:x.artist,album:x.album});k++}
  tl.appendChild(r)});
 vSync()}
/* clic en un tema sin su disco: avisa y no toca lo que está sonando */
document.addEventListener('click',e=>{const r=e.target.closest&&e.target.closest('.tr.cdtr.off');if(!r||e.target.closest('button'))return;
 e.stopPropagation();const t=S.view.tracks[+r.dataset.i];if(t)toast('Poné el CD «'+t.album+'» para escucharlo')},true);
/* Reproducir, Aleatorio y «Añadir a la cola» saltean los temas sin disco */
const cdSetQueue=setQueue;
setQueue=function(list,start){const hay=list.filter(t=>!t.cdOff);
 if(hay.length!==list.length){if(!hay.length){toast('Poné el CD para escucharlo');return}
  let t=list[start];if(!t||t.cdOff)t=S.shuffle?hay[Math.random()*hay.length|0]:list.slice(start).find(x=>!x.cdOff)||hay[0];
  start=hay.indexOf(t);list=hay}
 return cdSetQueue(list,start)};
const cdQAdd=qAdd;
qAdd=function(ts,next){const hay=ts.filter(t=>!t.cdOff);if(!hay.length){toast('Poné el CD para escucharlo');return}return cdQAdd(hay,next)};
const cdVLiked=vLiked;
vLiked=async function(){await cdVLiked();cdLikedDraw()};

/* ganchos en el reproductor: una pista de CD no está en la base de datos */
const cdPlan=getPlan;
getPlan=function(t,nw){return t.cd?Promise.resolve({track:t.id,options:[{id:'cd',url:'/_local/cd/'+t.cd+'.wav?d='+encodeURIComponent(CD.disc),ext:t.ext||'wav',codec:t.ext||'pcm',label:t.src,kbps:t.ext?0:1411,score:100,heavy:false,status:'ok'}]}):cdPlan(t,nw)};
for(const [name,skip] of [['countPlay',()=>{}],['countView',()=>{}],['reportNow',()=>{}],['autoFill',()=>Promise.resolve(0)]]){const real=window[name];if(real)window[name]=function(...a){return cdOn()?skip():real(...a)}}
const cdSave=saveQueue;
saveQueue=function(){if(!S.queue.some(t=>t.cd))cdSave()};   /* la cola del CD no se guarda: el disco puede no estar la próxima vez */
addEventListener('beforeunload',()=>{if(S.queue.some(t=>t.cd))store.set('queue',{q:[],idx:0,pos:0})});
const cdHearts=syncHearts;
syncHearts=function(){Object.keys(CDL.all).forEach(id=>S.liked.add(+id));cdHearts()};
const cdUiTrack=ui.track.bind(ui),cdUiState=ui.playState.bind(ui);
ui.track=function(){cdUiTrack();if(cdOn()){$('#npa').textContent=S.cur.artist+' · '+S.cur.album;$('#npc').onclick=()=>{location.hash='#/cd'}}};
ui.playState=function(){cdUiState();if(S.view.kind==='cd')vSync()};
document.addEventListener('click',async e=>{const b=e.target.closest('[data-cd]');if(!b)return;const k=b.dataset.cd;
 if(k==='ed'){e.stopPropagation();cdKeep();cdEditions(b);return}
 if(k==='retry'){cdNames();return}
 if(k==='dvd'){if(!A().paused)toggle();b.disabled=true;try{await post('/_local/api/dvd/play')}catch(x){toast(x.msg||'No se pudo abrir el DVD')}b.disabled=false;return}
 if(k==='close'){b.disabled=true;CD.closing=true;CD.d.tray=false;cdRead();   /* se come las letras desde el clic */
  try{await post('/_local/api/cd/close');if(!CD.d.disc)cdRead()}catch(x){clearTimeout(CD.readT);CD.reading=0;CD.d.tray=true;cdDraw();toast(x.msg||'No se pudo cerrar la bandeja')}CD.closing=false;b.disabled=false;return}
 if(k==='open'){b.disabled=true;try{await post('/_local/api/cd/eject');CD.d.tray=true;CD.reading=0;cdDraw()}catch(x){toast(x.msg||'No se pudo abrir la bandeja')}b.disabled=false;return}
 if(k==='eject'){cdKeep();cdEject();b.disabled=true;   /* primero se corta la música, para que suelte la lectora */
  try{await post('/_local/api/cd/eject')}catch(x){b.disabled=false;toast(x.msg||'No se pudo expulsar')}return}
 if(k==='edit'){cdKeep();CD.edit=!CD.edit;cdRename();cdDraw();if(!CD.edit)cdKeepNames()}
 else if(k==='search'){cdKeep();const m=CD.d.meta||{};if(!m.artist&&!m.album){toast('Escribí el artista o el álbum');return}
  b.disabled=true;b.textContent='Buscando…';
  try{const r=await api('/_local/api/cd/search?'+new URLSearchParams({artist:m.artist||'',album:m.album||''}));
   if(r.options.length){CD.d.meta={...r.options[0],options:r.options,source:'MusicBrainz (búsqueda)'};CD.edit=false;cdRename();cdKeepNames()}else toast('Sin resultados con esa cantidad de pistas')}
  catch(x){toast('No se pudo buscar')}cdDraw()}
 else if(k==='rip'){cdKeep();const m=CD.d.meta||{};try{await post('/_local/api/cd/rip',{disc:CD.d.disc,id:m.id,artist:m.artist,album:m.album,year:m.year,titles:m.titles});CD.d.rip={...CD.d.rip,running:true,done:0,total:CD.d.tracks.length};cdDraw()}catch(x){toast(x.msg||'No se pudo copiar')}}});

eggRoute=p=>p[1]==='cd'?(vCd(),true):false;
const cdRail=buildRail;
buildRail=function(){cdRail();const ex=$('#rail [data-go="#/artists"]');if(ex)ex.innerHTML=ic('compass');const lib=$('#rail [data-go="#/library"]');if(lib)lib.insertAdjacentHTML('beforebegin',`<button class="rb" data-go="#/cd" data-l="Disco" aria-label="CD y DVD" title="CD y DVD">${ic('cd')}</button>`);rail(location.hash||'#/')};
buildRail();if(location.hash==='#/cd'||location.hash==='#/liked')route();cdPoll();cdTray();cdLikesLoad().catch(()=>{});

lcLoad().catch(()=>{});

/* ---------- puente de la API local (ver local/api.py): mismas operaciones que FLACo! Desktop ---------- */
const BR_OPS={
 state(){const a=A(),t=S.cur,q=S.queue||[];
  return{ready:true,id:t?t.id:0,title:t?t.title:'',artist:t?t.artist:'',album:t?t.album:'',album_id:t?t.album_id:0,artist_id:t?(t.artist_id||0):0,year:t?(t.year||0):0,
   dur:(a&&isFinite(a.duration)&&a.duration)||(t&&t.dur)||0,pos:a?(a.currentTime||0):0,playing:!!a&&!a.paused&&!!a.src,
   vol:typeof S.vol==='number'?S.vol:a.volume,shuffle:!!S.shuffle,repeat:S.repeat|0,liked:!!(t&&S.liked&&S.liked.has(t.id)),
   idx:typeof S.idx==='number'?S.idx:-1,qlen:q.length,jam:false,me:S.me?String(S.me.name||''):'',theme:(S.cfg&&S.cfg.theme)||''}},
 queue(){return{idx:typeof S.idx==='number'?S.idx:-1,tracks:(S.queue||[]).slice(0,500).map(t=>({id:t.id,title:t.title||'',artist:t.artist||'',album:t.album||'',album_id:t.album_id||0,dur:t.dur||0}))}},
 play(){if(!S.cur)return{error:'No hay nada en la cola'};if(A().paused)toggle();return{ok:true}},
 pause(){if(!A().paused)toggle();return{ok:true}},
 toggle(){if(!S.cur)return{error:'No hay nada en la cola'};toggle();return{ok:true}},
 next(){next();return{ok:true}},
 prev(){prev();return{ok:true}},
 seek(q){const a=A(),d=(isFinite(a.duration)&&a.duration)||(S.cur&&S.cur.dur)||0;
  let t=q.position!==null?q.position:q.percent!==null?d*q.percent/100:(a.currentTime||0)+q.delta;
  t=Math.max(0,d?Math.min(t,Math.max(0,d-0.5)):t);if(typeof seekTo==='function')seekTo(t);else a.currentTime=t;return{ok:true,pos:t}},
 volume(q){const cur=typeof S.vol==='number'?S.vol:A().volume;
  if(q.mute!==null){const b=$('[data-act=mute]');if((q.mute&&cur>0)||(!q.mute&&cur===0)){if(b)b.click();else setVol(q.mute?0:.9,false)}return{ok:true,vol:S.vol}}
  const v=Math.max(0,Math.min(1,q.volume!==null?q.volume:cur+q.delta));setVol(v);const r=$('#vol');if(r)r.value=v;try{ui.ctl()}catch(e){}return{ok:true,vol:v}},
 shuffle(q){const w=q.on===null?!S.shuffle:q.on;if(w!==!!S.shuffle){S.shuffle=w;store.set('shuffle',w);buildOrder(w?S.idx:null);try{ui.ctl();ui.panel()}catch(e){}}return{ok:true,shuffle:!!S.shuffle}},
 repeat(q){S.repeat=q.mode===null?((S.repeat|0)+1)%3:q.mode;store.set('repeat',S.repeat);try{ui.ctl()}catch(e){}return{ok:true,repeat:S.repeat}},
 async like(q){if(!S.cur)return{error:'No hay nada sonando'};const id=S.cur.id;
  if(q.on===null||q.on!==S.liked.has(id))await toggleLike(id);return{ok:true,liked:S.liked.has(id)}},
 async 'play-track'(q){let ts;try{ts=q.ids.length===1?[await api('/api/track/'+q.ids[0])]:await api('/api/tracks?ids='+q.ids.join(','))}catch(e){}
  if(!ts||!ts.length)return{error:'No encontré ese tema'};setQueue(ts,Math.min(q.start,ts.length-1));return{ok:true,n:ts.length}},
 async 'play-album'(q){try{await api('/api/album/'+q.id);await playAlbum(q.id,q.shuffle)}catch(e){return{error:'No encontré ese álbum'}}return{ok:true}},
 async 'play-playlist'(q){let d;try{d=await api('/api/playlist/'+q.id)}catch(e){return{error:'No encontré esa playlist'}}
  const tr=(d&&d.tracks)||[];if(!tr.length)return{error:'La playlist está vacía'};
  if(q.shuffle){S.shuffle=true;store.set('shuffle',true);try{ui.ctl()}catch(e){}}setQueue(tr,q.shuffle?Math.random()*tr.length|0:0);return{ok:true,n:tr.length}},
 async 'queue-add'(q){let ts;try{ts=await api('/api/tracks?ids='+q.ids.join(','))}catch(e){}
  if(!ts||!ts.length)return{error:'No encontré ese tema'};qAdd(ts,q.next);return{ok:true,n:ts.length}}};
async function bridgeRun(c){let r;try{r=await BR_OPS[c.op](c.args)}catch(e){r={error:'No se pudo hacer ahora'}}
 try{await post('/_local/api/bridge',{id:c.id,result:r})}catch(e){}}
async function bridgeLoop(){const me=Math.random().toString(36).slice(2);let fresh=1;
 for(;;){try{const c=await api('/_local/api/bridge?p='+me+'&new='+fresh);fresh=0;
   if(c.op)bridgeRun(c);else if(!c.id)await new Promise(r=>setTimeout(r,200))}
  catch(e){await new Promise(r=>setTimeout(r,2000))}}}
bridgeLoop();

/* lo que dice el reproductor cuando algo no suena, a flaco.log */
if(typeof D!=='undefined')D.forEach(a=>{const say=m=>post('/_local/api/log',{msg:m+' | '+(a.currentSrc||a.src).replace(location.origin,'')+' | '+navigator.userAgent}).catch(()=>{});
 a.addEventListener('error',()=>{if(a.getAttribute('src'))say('error '+(a.error&&a.error.code)+' '+(a.error&&a.error.message))});
 a.addEventListener('playing',()=>{if(!(a.currentSrc||'').startsWith('data:'))say('sonando')})});

/* contenido extra: nada se sube, se usa desde donde está */
window.xupAdd=function(id){const m=$('#modal'),done=()=>{oc(m,false);m.onclick=null};
 /* mismos dibujos y textos que la ventana original (XT) */
 const T=k=>XT.find(t=>t.k===k),K=[...['song','album'].map(T),{...T('video'),d:'MP4, M4V o WebM'},...['photo','doc'].map(T),
  {k:'dvd',g:T('dvd').g,n:'DVD: carpeta VIDEO_TS',d:'Con los menús del disco, como el real'},{k:'iso',g:T('dvd').g,n:'DVD: archivo .iso',d:'La imagen del disco, sin convertir'}];
 m.innerHTML=`<div class="mb xupm"><h3>Agregar contenido extra</h3><p class="sub">Se usa desde donde está: no se sube ni se copia.</p><input class="inp" id="xlg" maxlength="100" placeholder="Nombre (para álbum o DVD)"><div class="xtg">${K.map(t=>`<button class="xto" data-xl2="${t.k}"><i>${t.g}</i><b>${esc(t.n)}</b><small>${esc(t.d)}</small></button>`).join('')}</div><div class="mr"><button class="btn" data-x2>Cerrar</button></div></div>`;oc(m,true);
 m.onclick=async e=>{if(e.target.closest('[data-x2]'))return done();const b=e.target.closest('[data-xl2]');if(!b)return;
  try{const r=await (await post('/_local/api/extra/add',{aid:id,kind:b.dataset.xl2,group:$('#xlg').value.trim()}));
   if(r&&r.added===0&&!r.skipped)return;done();toast(r&&r.skipped?'Algunos archivos no eran de ese tipo':'Agregado');route()}catch(x){toast(x.msg||'No se pudo agregar')}}};
window.xdOpen=function(dv,id){post('/_local/api/extra/dvd',{aid:id,slug:dv.slug}).catch(x=>toast(x.msg||'No se pudo abrir el DVD'))};

/* tapa, contratapa, interior y disco de los DVD y álbumes extra */
const ARTE=[['tapa','Portada'],['contratapa','Contraportada'],['lomo','Lomo (costado)'],['interior','Interior'],['disco','Disco']];
const arteUrl=(id,k,key)=>`/_local/api/extra/arte/${id}/${k}/${encodeURIComponent(key)}`;
const xupBarBase=window.xupBar;
window.xupBar=()=>xupBarBase().replace('</div>','<button class="btn" data-arte>Tapas y arte</button></div>');
const xupSecBase=window.xupSections;
window.xupSections=(mm,id)=>{setTimeout(()=>(mm.dvds||[]).forEach((d,i)=>{const c=$(`[data-xd="${i}"] .xdcv`),u=arteUrl(id,'dvd',d.slug)+'/tapa',im=new Image();
  im.onload=()=>{if(c){c.classList.add('xart');c.style.background=`center/cover url("${u}")`;[...c.children].forEach(x=>x.style.visibility='hidden')}};im.src=u}),0);return xupSecBase(mm,id)};
async function arteList(id){const m=$('#modal'),d=await api('/api/ug/extra/'+id+'/more');
 const L=[...d.dvds.map(x=>['dvd',x.slug,x.title]),...d.albums.map(x=>['album',String(x.id),x.name])];
 m.innerHTML=`<div class="mb xupm"><h3>Tapas y arte</h3>${L.length?L.map((x,i)=>`<button class="mi" style="width:100%;text-align:left" data-ai="${i}">${x[0]==='dvd'?'DVD':'Álbum'} · ${esc(x[2])}</button>`).join(''):'<p class="sub">Primero agregá un DVD o un álbum.</p>'}<div class="mr"><button class="btn" data-ax>Cerrar</button></div></div>`;oc(m,true);
 m.onclick=e=>{if(e.target.closest('[data-ax]')){oc(m,false);m.onclick=null;route();return}const b=e.target.closest('[data-ai]');if(b)arteItem(id,L[+b.dataset.ai])}}
async function arteItem(id,[kind,key,title]){const m=$('#modal'),u=arteUrl(id,kind,key),got=await api(u),has=got.slots,v=Date.now(),cs=(got.case||(kind==='dvd'?'dvd':'jewel')).replace(/v$/,'');
 m.innerHTML=`<div class="mb xupm"><h3>${esc(title)}</h3><label class="xlb">Tipo de caja<select id="xcaja">${CAJAS.map(([k,n])=>`<option value="${k}"${k===cs?' selected':''}>${n}</option>`).join('')}</select></label><div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;text-align:center">${arteSlots(cs).map(([s,n])=>`<div><b>${n}</b>${has.includes(s)?`<a href="${u}/${s}?v=${v}" target="_blank"><img src="${u}/${s}?v=${v}" alt="${n}" style="display:block;width:100%;${s==='lomo'?'height:220px':'aspect-ratio:1'};object-fit:${s.startsWith('disco')?'cover':'contain'};border-radius:${s.startsWith('disco')?'50%':'6px'}"></a>`:'<p class="sub">Sin imagen</p>'}<button class="btn" data-as="${s}">${has.includes(s)?'Cambiar':'Agregar'}</button></div>`).join('')}</div><div class="mr"><button class="btn" data-ab>‹ Atrás</button></div></div>`;
 $('#xcaja').onchange=async e=>{try{await post('/_local/api/extra/caja',{aid:id,kind,key,case:e.target.value});arteItem(id,[kind,key,title])}catch(x){toast(x.msg||'No se pudo cambiar la caja')}};
 m.onclick=async e=>{if(e.target.closest('[data-ab]'))return arteList(id);const b=e.target.closest('[data-as]');if(!b)return;
  arteElegir(u,b.dataset.as,cs,()=>arteItem(id,[kind,key,title]))}}
/* elegir el archivo y pasarlo por «Encuadrar la foto» de FLACo!, con la proporción de esa cara */
function arteProp(slot,cs){const n=cuerpos(cs),[W,H]=medida(cs);
 if(slot.startsWith('disco'))return 1;
 if(cs==='jewel')return slot==='contratapa'?1.25:slot==='lomo'?12/270:1;
 return slot==='lomo'?(n?Math.max(12,n*12):28)/H:W/H}
function arteElegir(u,slot,cs,listo){const i=document.createElement('input');i.type='file';i.accept='image/*';
 i.onchange=async()=>{const file=i.files[0];if(!file)return;const ar=arteProp(slot,cs),css=document.createElement('style');
  if(ar<.5)css.textContent=`#cropm .cv{width:calc(60vh * ${ar})!important;margin-inline:auto}`;document.head.appendChild(css);
  try{const out=await cropImage(file,{title:'Encuadrar: '+(ARTE.find(a=>a[0]===slot)?.[1]||slot.replace(/(\d)/,' $1')),ar,round:slot.startsWith('disco')});
   if(!out)return;
   const r=await fetch(u+'/'+slot,{method:'POST',headers:{'Content-Type':'image/jpeg'},body:out});
   if(!r.ok)throw 0;listo()}catch(e){toast('No se pudo usar esa imagen')}finally{css.remove()}};
 i.click()}
document.addEventListener('click',e=>{if(e.target.closest('[data-arte]'))arteList(UGX.id).catch(()=>toast('No se pudo cargar'))});

/* sin el marco de «DVD VIDEO» cuando hay portada, y la caja en 3D con botón de reproducir */
document.head.insertAdjacentHTML('beforeend','<style>.xdcv.xart{border:0;border-radius:4px;box-shadow:0 10px 24px rgba(0,0,0,.45)}.xdcv.xart:before{display:none}.cv3 .cv3b button[data-cv=play]{display:inline-block!important}</style>');
async function arte3d(id,kind,key,title,front,play){const u=arteUrl(id,kind,key),got=await api(u).catch(()=>({slots:[]})),v='?v='+Date.now(),f=s=>got.slots.includes(s)?u+'/'+s+v:'',cs=got.case||(kind==='dvd'?'dvd':'jewel');
 if(cs!=='jewel')return caja3d(cs,title,f,front,play);
 jewel3d(kind==='album'?+key:0,null,{name:title,artist:(UGX.data&&UGX.data.artist&&UGX.data.artist.name)||'',back:f('contratapa')?1:0,cdbook:f('interior')?1:0,cdart:f('disco')?1:0,play,
  x:{front:f('tapa')||front,backcover:f('contratapa'),cdbook:f('interior'),cdart:f('disco'),spine:f('lomo')}},[])}
const xdPlay=window.xdOpen;
window.xdOpen=(dv,id)=>arte3d(id,'dvd',dv.slug,dv.title,CDNOART,()=>xdPlay(dv,id));
document.addEventListener('click',e=>{const c=e.target.closest('#ugxb .card[data-go^="#/album/"]');if(!c||e.target.closest('[data-playalbum]'))return;
 e.preventDefault();e.stopPropagation();const key=c.dataset.go.split('/').pop(),img=c.querySelector('img'),name=c.querySelector('.ct');
 arte3d(UGX.id,'album',key,name?name.textContent:'',img?img.src:CDNOART,()=>playAlbum(+key))},true);


/* cajas en 3D: keep case de DVD (simple o doble) y digipaks de 2, 3 o 4 cuerpos */
const CAJAS=[['jewel','Jewel case (CD)'],['dvd','Caja de DVD'],['dvd2','Caja de DVD doble'],['digi2','Digipak CD · 2 cuerpos'],['digi3','Digipak CD · 3 cuerpos'],['digi4','Digipak CD · 4 cuerpos']];
const cuerpos=cs=>cs.startsWith('digi')?+cs[4]:0;
/* proporción con la que se encuadra cada imagen */
function medida(cs){return cs.startsWith('dvd')?[270,380]:[270,270]}
function arteSlots(cs){const n=cuerpos(cs),L=[['tapa','Portada'],['contratapa','Contraportada'],['lomo','Lomo (costado)']];
 if(n>2)L.push(['exterior','Solapa de afuera']);
 if(n===4)L.push(['exterior2','Atrás del disco 3']);
 for(let i=1;i<=(n||1);i++)L.push(['interior'+(i>1?i:''),n?'Interior '+i:'Interior']);
 const d=n?Math.min(n,3):cs==='dvd2'?2:1;for(let i=1;i<=d;i++)L.push(['disco'+(i>1?i:''),d>1?'Disco '+i:'Disco']);
 return L}
document.head.insertAdjacentHTML('beforeend',`<style>
.dvc{position:fixed;inset:0;z-index:2147483000;background:#0b0810f5;display:flex;flex-direction:column;align-items:center;justify-content:center;padding-bottom:90px;color:#fff;outline:0}
.dvc .dvs{position:relative;flex:none;perspective:2200px;touch-action:none;cursor:grab}
.dvc .dvo,.dvc .hoja{position:absolute;top:0;width:var(--w);height:var(--h);transform-style:preserve-3d;transition:transform .65s ease-in-out}
.dvc.drag .dvo{transition:none}
.dvc.quieta *{transition:none!important}
.dvc .cara,.dvc .canto{position:absolute;backface-visibility:hidden;background:#26232c center/cover}
.dvc .canto.lomo{background-size:100% 100%}
.dvc .cara{inset:0}
.dvc .dk{position:absolute;aspect-ratio:1;border-radius:50%;background:conic-gradient(#999,#eee,#aab,#ddd,#999) center/cover}
.dvc .dk:after{content:"";position:absolute;inset:43%;border-radius:50%;background:#222;border:5px solid #fff8}
.dvc b{position:fixed;bottom:80px}
.dvb{position:fixed;left:0;right:0;bottom:24px;display:flex;gap:10px;flex-wrap:wrap;justify-content:center}
.dvb button{font:600 15px system-ui;padding:11px 20px;border:1px solid #fff5;border-radius:999px;background:#2a2533;color:#fff;cursor:pointer}
.dvb button[data-d=play]{background:#fff;color:#111}
</style>`);
function caja3d(cs,title,f,front,play){
 const u=f('tapa')||front,im=new Image();
 im.onload=()=>armarCaja(cs,title,f,front,play,Math.max(220,Math.min(400,Math.round(270*im.naturalHeight/im.naturalWidth))));
 im.onerror=()=>armarCaja(cs,title,f,front,play,0);im.src=u}
function armarCaja(cs,title,f,front,play,alto){
 const n=cuerpos(cs),W=270,H=alto||(cs.startsWith('dvd')?380:270),T=n?5:12,capas=n||2,bg=u=>u?`background-image:url('${u}')`:'';
 const num=(k,i)=>f(k+(i>1?i:'')),disco=(i,pos=`left:50%;top:50%;width:${Math.min(W,H)*.86}px;transform:translate(-50%,-50%)`)=>`<div class="dk" style="${pos};${bg(num('disco',i))}"></div>`;
 /* una hoja con grosor: cara de adelante, cara de atrás y tres cantos */
 const hoja=(cls,x,ox,z,adelante,atras,dentro='',hijas='',disc='')=>`<div class="hoja ${cls}" style="left:${x}px;transform-origin:${ox} 50% ${z}px">
  <div class="cara" style="transform:translateZ(${T/2}px);${bg(adelante)}">${disc}${dentro}</div>
  <div class="cara" style="transform:rotateY(180deg) translateZ(${T/2}px);${bg(atras)}"></div>
  <div class="canto" style="left:0;top:${-T/2}px;width:${W}px;height:${T}px;transform:rotateX(90deg)"></div>
  <div class="canto" style="left:0;top:${H-T/2}px;width:${W}px;height:${T}px;transform:rotateX(-90deg)"></div>
  <div class="canto" style="top:0;left:${(x<0?0:W)-T/2}px;width:${T}px;height:${H}px;transform:rotateY(${x<0?-90:90}deg)"></div>${hijas}</div>`;
 const lomo=`<div class="canto lomo" style="top:0;left:${-capas*T/2}px;width:${capas*T}px;height:${H}px;transform:translateZ(${(capas-1)*T/2}px) rotateY(-90deg);${bg(f('lomo'))}"></div>`;
 let hojas,cerrar={},corre;
 if(!n){ /* keep case: fondo con la bandeja + tapa con bisagra a la izquierda */
  const discos=cs==='dvd2'?disco(1,'left:22%;top:5%;width:58%')+disco(2,'left:22%;top:53%;width:58%'):disco(1);
  hojas=hoja('fondo',0,'left','0','',f('contratapa'),'','',discos)+hoja('h1',0,'left',-T/2,f('tapa')||front,f('interior'));
  corre=W/2;
 }else{ /* digipak: 0 es el cuerpo del medio; 1 cierra encima (lleva la portada); 2 es la solapa izquierda; 3 cuelga de la 1 */
  const d=i=>i<=3?disco(i):'',z1=n>3?1.5*T:n>2?T:T/2,z2=T/2;  // la portada siempre queda arriba
  const h3=n>3?hoja('h3',-W,'right',T/2,num('interior',1),''):'';
  const h1=hoja('h1',-W,'right',z1,num('interior',n>3?2:1),f('tapa')||front,'',h3,d(1));
  const h2=n>2?hoja('h2',W,'left',z2,num('interior',n>3?4:3),f('exterior'),'','',d(3)):'';
  hojas=hoja('fondo',0,'left','0',num('interior',n>3?3:2),f('contratapa'),'',h1+h2,d(2));
  cerrar={h1:180,h2:-180,h3:180};
 }
 if(n===4){
  const a=hoja('h1',-W,'right',1.5*T,num('interior',1),f('tapa')||front);
  const d=hoja('h3',W,'left',T/2,num('interior',4),f('exterior2'),'','',disco(3));
  const b=hoja('h2',W,'left',T,num('interior',3),f('exterior'),'',d,disco(2));
  hojas=hoja('fondo',0,'left','0',num('interior',2),f('contratapa'),'',a+b,disco(1));
  cerrar={h1:180,h2:-180,h3:-180};
 }
 const el=document.createElement('div');el.className='dvc';el.tabIndex=-1;el.setAttribute('role','dialog');el.setAttribute('aria-label','Caja en 3D');
 el.innerHTML=`<div class="dvs" style="--w:${W}px;--h:${H}px;width:${W}px;height:${H}px"><div class="dvo">${lomo}${hojas}</div></div><b>${esc(title)}</b><div class="dvb"><button data-d="flip">Dar vuelta</button><button data-d="open"></button><button data-d="play">▶ Reproducir</button><button data-d="close">Cerrar</button></div>`;
 document.body.appendChild(el);el.focus();
 const stage=el.querySelector('.dvs'),o=el.querySelector('.dvo'),bo=el.querySelector('[data-d=open]');let rx=8,ry=28,down=null,moved=false;
 /* las solapas se abren de a una, en este orden, y se cierran al revés */
 const orden=!n?['h1']:['h1','h2','h3'].slice(0,n-1); /* 4 cuerpos: portada, solapa, disco 3 */let paso=0,ocupada=false,vivo=true;
 const paint=()=>{const v=new Set(orden.slice(0,paso)),izq=n===4?(v.has('h1')?-W:0):v.has('h1')?-W:0,der=n===4?(v.has('h3')?3*W:v.has('h2')?2*W:W):v.has('h2')?2*W:W,x=paso?W/2-(izq+der)/2:0;
  o.style.transformOrigin=`${W/2-x}px 50%`;o.style.transform=`translateX(${x}px) rotateX(${rx}deg) rotateY(${ry}deg)`;
  for(const k of orden){const h=el.querySelector('.'+k);h.style.transform=n?`rotateY(${v.has(k)?0:cerrar[k]}deg)`:`translateZ(${T}px) rotateY(${v.has(k)?-180:0}deg)`}
  bo.textContent=!paso?'Abrir caja':paso<orden.length?'Abrir otro cuerpo':'Cerrar caja'};
 const lomoEl=el.querySelector('.lomo'),espera=()=>new Promise(r=>setTimeout(r,680));
 const open=async()=>{if(ocupada)return;ocupada=true;rx=4;ry=0;
  if(paso<orden.length){lomoEl.style.visibility='hidden';paso++;paint();await espera()}
  else{while(paso&&vivo){paso--;paint();await espera()}lomoEl.style.visibility=''}
  ocupada=false};
 const fit=()=>{stage.style.zoom=Math.max(.3,Math.min(2.2,(innerHeight-190)/(H+30),(innerWidth-40)/(W*Math.max(2,n)+40)))};
 const close=()=>{vivo=false;window.removeEventListener('resize',fit);el.remove()};window.addEventListener('resize',fit);fit();
 /* primera pintada sin animación: tiene que aparecer ya cerrada */
 el.classList.add('quieta');paint();void el.offsetWidth;el.classList.remove('quieta');
 stage.onpointerdown=e=>{down={x:e.clientX,y:e.clientY,rx,ry};moved=false;stage.setPointerCapture(e.pointerId)};
 stage.onpointermove=e=>{if(!down)return;const dx=e.clientX-down.x,dy=e.clientY-down.y;if(Math.hypot(dx,dy)<5&&!moved)return;moved=true;el.classList.add('drag');ry=down.ry+dx*.5;rx=Math.max(-35,Math.min(35,down.rx-dy*.3));paint()};
 stage.onpointerup=()=>{if(down&&!moved)open();down=null;el.classList.remove('drag')};
 el.onclick=e=>{const b=e.target.closest('[data-d]');if(!b){if(e.target===el)close();return}const k=b.dataset.d;
  if(k==='flip'){ry+=180;paint()}else if(k==='open')open();else if(k==='play'){close();play()}else close()};
 el.onkeydown=e=>{if(e.key==='Escape'){e.stopPropagation();close()}}}

/* SOPORTES 3D: un modelo por cada soporte de canción suelta, con foto, colores y fuente propios */
document.head.insertAdjacentHTML('beforeend',`<style>
.sp3{position:fixed;inset:0;z-index:2147483000;background:#0b0810f7;color:#fff;display:flex;font-family:system-ui}
.sp-v{flex:1;display:flex;align-items:center;justify-content:center;perspective:1600px;touch-action:none;cursor:grab;overflow:hidden}
.sp-o{position:relative;width:0;height:0;transform-style:preserve-3d}
.sp-o *{position:absolute;box-sizing:border-box;transform-style:preserve-3d}
.sp-f{overflow:hidden;background-size:cover;background-position:center;backface-visibility:hidden}
.sp-t{left:0;right:0;text-align:center;line-height:1.15;white-space:nowrap;overflow:hidden;padding:0 8px}
.sp-spin{animation:sp-g 4s linear infinite}@keyframes sp-g{to{rotate:360deg}}
.sp-p{width:280px;padding:20px;background:#17141d;overflow:auto;display:flex;flex-direction:column;gap:12px}
.sp-p label{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:14px}
.sp-p input[type=text],.sp-p select{width:170px;padding:7px;background:#26222f;color:#fff;border:1px solid #fff3;border-radius:8px}
.sp-p button{padding:10px;border-radius:999px;border:1px solid #fff4;background:#2a2533;color:#fff;font-weight:600;cursor:pointer}
@media(max-width:700px){.sp3{flex-direction:column}.sp-p{width:auto;max-height:45vh}}
</style>`);
const SP_DEF={reel:['#b9bec6','#f4f0e2'],lp:['#2a2630','#e8d9b5'],vinyl45:['#c0392b','#f4f0e2'],cassette:['#2b2b33','#ece6d4'],'8track':['#1f4e79','#f2eddc'],cd:['#cfd6dd','#ffffff'],minidisc:['#3949ab','#f6f6f0'],mp3player:['#e9e9ee','#17141d'],usb:['#d32f2f','#ffffff'],file:['#f7f5ef','#d9d3c3']};
const SP_FONTS=['Segoe UI','Segoe Script','Courier New','Georgia','Impact','Comic Sans MS'];
function spModelo(m,c){
 const px=v=>v+'px',foto=c.foto?`background-image:url('${c.foto}');`:'';
 const el=(w,h,z,css='',inner='',cls='')=>`<div class="${cls}" style="width:${px(w)};height:${px(h)};left:${px(-w/2)};top:${px(-h/2)};transform:translateZ(${px(z)});${css}">${inner}</div>`;
 const at=(x,y,z,html)=>`<div style="left:${px(x)};top:${px(y)};transform:translateZ(${px(z)})">${html}</div>`;
 /* bloque sólido: frente, dorso y cuatro costados */
 const box=(w,h,d,col,front='',fcss='',r=8)=>{const lado=(cw,ch,t)=>`<div style="width:${px(cw)};height:${px(ch)};left:${px(-cw/2)};top:${px(-ch/2)};transform:${t};background:${col};filter:brightness(.65)"></div>`;
  return el(w,h,d/2,`background-color:${col};border-radius:${px(r)};${fcss}`,front,'sp-f')
  +el(w,h,0,'','','').replace('translateZ(0px)',`rotateY(180deg) translateZ(${px(d/2)})`).replace('style="',`class="sp-f" style="background:${col};border-radius:${px(r)};`)
  +lado(d,h-r,`translateX(${px(w/2)}) rotateY(90deg)`)+lado(d,h-r,`translateX(${px(-w/2)}) rotateY(-90deg)`)+lado(w-r,d,`translateY(${px(-h/2)}) rotateX(90deg)`)+lado(w-r,d,`translateY(${px(h/2)}) rotateX(-90deg)`)};
 const txt=(y,size,s,col=c.tinta)=>`<div class="sp-t" style="top:${px(y)};font-size:${px(size)};color:${col};font-family:'${c.fuente}';text-shadow:0 1px 2px #0004">${esc(s)}</div>`;
 const titulos=(y,s=22,col)=>txt(y,s,c.titulo,col)+txt(y+s*1.25,s*.65,c.sub,col);
 /* disco: varias capas para que tenga canto */
 const disco=(r,col,hueco,centro,z=0)=>[-3,-1.5,0,1.5,3].map(k=>el(2*r,2*r,z+k,`border-radius:50%;background:${col};-webkit-mask:radial-gradient(circle,transparent ${px(hueco)},#000 ${px(hueco+1)})`,Math.abs(k)===3&&centro?centro:'','sp-spin')).join('');
 const galleta=r=>`<div style="left:50%;top:50%;width:${px(2*r)};height:${px(2*r)};margin:${px(-r)};border-radius:50%;background:${c.etiqueta} center/cover;${foto}"></div>`;
 const vinilo=(r,hueco,z)=>disco(r,'repeating-radial-gradient(circle,#111 0 2px,#222 2px 4px)',hueco,galleta(r*.38),z);
 const cubo=(x,y,z)=>at(x,y,z,el(54,54,0,'border-radius:50%;background:repeating-conic-gradient(#eee 0 20deg,#222 20deg 60deg);border:9px solid #eee','','sp-spin'));
 switch(m){
  case 'lp':return at(120,0,0,vinilo(142,5,0))+box(300,300,12,c.cuerpo,titulos(240,26),foto,3);
  case 'vinyl45':return at(100,0,0,vinilo(114,26,0))+box(240,240,12,c.cuerpo,'<div style="left:45px;top:20px;width:150px;height:150px;border-radius:50%;background:#0006"></div>'+titulos(188,21),foto,3);
  case 'cassette':return box(340,214,40,c.cuerpo,`<div style="left:18px;top:14px;width:304px;height:150px;border-radius:8px;background:${c.etiqueta}">${c.foto?`<div style="inset:0;background:center/cover;${foto}opacity:.55"></div>`:''}${titulos(6,22)}<div style="left:62px;top:66px;width:180px;height:66px;border-radius:33px;background:#111c"></div></div><div style="left:66px;bottom:0;width:208px;height:40px;background:#0005;clip-path:polygon(10% 0,90% 0,100% 100%,0 100%)"></div>`)+cubo(-56,-9,22)+cubo(56,-9,22);
  case '8track':return box(250,340,52,c.cuerpo,`<div style="left:20px;top:22px;width:210px;height:230px;background:${c.etiqueta} center/cover;${foto}">${titulos(160,22)}</div><div style="left:30px;bottom:14px;width:60px;height:46px;background:#000a;border-radius:6px"></div><div style="right:30px;bottom:14px;width:90px;height:30px;background:#0007"></div>`);
  case 'cd':return at(80,0,0,disco(118,'conic-gradient(#aab,#fff,#9cc,#fbe,#ddd,#aab)',18,'',0))+box(280,250,22,'#ffffff30',`<div style="left:28px;top:6px;right:6px;bottom:6px;background:${c.etiqueta} center/cover;${foto}">${titulos(180,22)}</div><div style="left:0;top:0;bottom:0;width:22px;background:repeating-linear-gradient(#222 0 3px,#444 3px 7px)"></div>`,'border:1px solid #fff8',4);
  case 'minidisc':return box(270,256,24,c.cuerpo,`<div style="left:20px;top:16px;width:230px;height:120px;background:${c.etiqueta} center/cover;${foto}">${titulos(62,20)}</div><div style="left:70px;bottom:0;width:130px;height:100px;background:linear-gradient(100deg,#888,#eee,#999)"><div style="left:22px;top:14px;width:34px;height:72px;background:#222"></div></div>`,'',14);
  case 'mp3player':return box(200,340,34,c.cuerpo,`<div style="left:18px;top:18px;width:164px;height:150px;border-radius:8px;background:#111 center/cover;${foto}">${titulos(100,17,'#fff')}</div><div style="left:35px;top:188px;width:130px;height:130px;border-radius:50%;background:${c.etiqueta}"><div style="inset:40px;border-radius:50%;background:${c.cuerpo}"></div></div>`,'',30);
  case 'usb':return at(0,-175,0,box(76,90,18,'#c8ccd2','<div style="left:14px;top:20px;width:16px;height:18px;background:#444"></div><div style="right:14px;top:20px;width:16px;height:18px;background:#444"></div>','',3))+at(0,0,0,box(140,260,48,c.cuerpo,`<div style="left:12px;top:30px;width:116px;height:150px;border-radius:8px;background:center/cover;${foto||'background-color:'+c.cuerpo}"></div>${titulos(195,17,c.etiqueta)}`,'',24));
  case 'reel':{const ala=z=>el(330,330,z,`border-radius:50%;background:${c.cuerpo};-webkit-mask:radial-gradient(circle,#000 62px,transparent 63px,transparent 66px,#000 67px),conic-gradient(#000 0 0);-webkit-mask:conic-gradient(from 20deg,transparent 0 70deg,#000 0 120deg,transparent 0 190deg,#000 0 240deg,transparent 0 310deg,#000 0),radial-gradient(circle,#000 70px,transparent 71px 150px,#000 151px);`,'','sp-spin');
   return ala(-22)+disco(125,'repeating-radial-gradient(circle,#3a241a 0 3px,#4a2f22 3px 5px)',40,'',0)+ala(22)+el(124,124,30,`border-radius:50%;background:${c.etiqueta} center/cover;${foto}`,'','sp-spin')+`<div style="left:-170px;top:172px;width:340px;height:50px">${titulos(0,22,'#fff')}</div>`}
  default:return box(230,300,8,c.cuerpo,`<div style="right:0;top:0;width:56px;height:56px;background:linear-gradient(225deg,#0b0810 50%,${c.etiqueta} 50%)"></div><div style="left:25px;top:40px;width:180px;height:160px;background:${c.etiqueta} center/cover;${foto}">${c.foto?'':txt(40,70,'♪')}</div>${titulos(220,21)}`,'',4)}}
/* visor + personalización */
async function sp3d(aid,t,play){
 const m=SP_DEF[t.medium]?t.medium:'file',u=`/_local/api/extra/sop/${aid}/${encodeURIComponent(String(t.id??t.title))}`;
 const s=await api(u).catch(()=>({cfg:{}})),base={titulo:t.title,sub:(UGX.data&&UGX.data.artist&&UGX.data.artist.name)||'',cuerpo:SP_DEF[m][0],etiqueta:SP_DEF[m][1],fuente:'Segoe UI',tinta:['lp','vinyl45'].includes(m)?'#ffffff':'#1d1a22'};
 const c={...base,...s.cfg};let v=Date.now(),propia=s.fuente;c.foto=s.foto?u+'/foto?v='+v:'';
 const cargar=async()=>{try{const f=await new FontFace('sp-propia','url('+u+'/fuente?v='+v+')').load();document.fonts.add(f)}catch(e){toast('No se pudo leer esa fuente')}};
 if(propia)await cargar();
 const el=document.createElement('div');el.className='sp3';el.tabIndex=-1;
 const color=(k,n)=>`<label>${n}<input type="color" data-k="${k}" value="${c[k]}"></label>`,fuentes=()=>[...SP_FONTS.map(f=>[f,f]),...(propia?[['sp-propia','Mi fuente']]:[])].map(([k,n])=>`<option value="${k}"${c.fuente===k?' selected':''}>${n}</option>`).join('');
 el.innerHTML=`<div class="sp-v"><div class="sp-o"></div></div><div class="sp-p"><b>${esc(ugMName(m))}</b><label>Título<input type="text" data-k="titulo" value="${esc(c.titulo)}"></label><label>Subtítulo<input type="text" data-k="sub" value="${esc(c.sub)}"></label><label>Fuente<select data-k="fuente">${fuentes()}</select></label><button data-a="fuente">Cargar mi fuente…</button>${color('tinta','Color del texto')}${color('cuerpo','Color del cuerpo')}${color('etiqueta','Color de la etiqueta')}<button data-a="foto">Poner foto…</button><button data-a="guardar">Guardar</button><button data-a="play">▶ Reproducir</button><button data-a="cerrar">Cerrar</button></div>`;
 document.body.appendChild(el);el.focus();
 const o=el.querySelector('.sp-o'),stage=el.querySelector('.sp-v');let rx=-8,ry=-22,down=null;
 const giro=()=>{const k=Math.min(1.7,stage.clientHeight/440,stage.clientWidth/500);o.style.transform=`scale3d(${k},${k},${k}) rotateX(${rx}deg) rotateY(${ry}deg)`},dibujar=()=>{o.innerHTML=spModelo(m,c);giro()};dibujar();
 window.addEventListener('resize',giro);const cerrar=()=>{window.removeEventListener('resize',giro);el.remove()};
 stage.onpointerdown=e=>{down={x:e.clientX,y:e.clientY,rx,ry};stage.setPointerCapture(e.pointerId)};
 stage.onpointermove=e=>{if(!down)return;ry=down.ry+(e.clientX-down.x)*.5;rx=Math.max(-50,Math.min(50,down.rx-(e.clientY-down.y)*.3));giro()};
 stage.onpointerup=()=>down=null;
 el.oninput=e=>{const k=e.target.dataset.k;if(k){c[k]=e.target.value;dibujar()}};
 const subir=async(que,body)=>{const r=await fetch(u+'/'+que,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body});if(!r.ok)throw 0;v=Date.now()};
 const elegir=(accept,fn)=>{const i=document.createElement('input');i.type='file';i.accept=accept;i.onchange=async()=>{if(i.files[0])try{await fn(i.files[0]);dibujar()}catch(e){toast('No se pudo usar ese archivo')}};i.click()};
 el.onclick=async e=>{const a=e.target.closest('[data-a]')?.dataset.a;if(!a)return;
  if(a==='cerrar')cerrar();else if(a==='play'){cerrar();play()}
  else if(a==='foto')elegir('image/*',async f=>{const out=await cropImage(f,{title:'Encuadrar la foto',ar:{mp3player:164/150,cassette:2,minidisc:1.9,usb:116/150,'8track':210/230,file:180/160}[m]||1,round:m==='reel'});if(out){await subir('foto',out);c.foto=u+'/foto?v='+v}});
  else if(a==='fuente')elegir('.ttf,.otf,.woff,.woff2',async f=>{await subir('fuente',f);await cargar();propia=true;c.fuente='sp-propia';el.querySelector('[data-k=fuente]').innerHTML=fuentes()});
  else try{const{foto,...cfg}=c;await post(u,cfg);toast('Guardado')}catch(x){toast('No se pudo guardar')}};
 el.onkeydown=e=>{if(e.key==='Escape'){e.stopPropagation();cerrar()}}}
window.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('[data-ugxs]');if(!b||e.target.closest('[data-ugxe]'))return;const L=UGX.data&&UGX.data.songs,i=+b.dataset.ugxs;if(!L||!L[i])return;
 e.preventDefault();e.stopPropagation();sp3d(UGX.id,L[i],()=>ugXmOpen(L,i))},true);

/* ---- Plugins: sección propia, con su botón debajo de Ajustes ---- */
/* formulario armado a partir de "settings" del plugin.json */
async function plConfig(id,name){const url='/_plugins/'+id+'/settings',d=await api(url);
 $('#plcfg')?.remove();
 const st='style="max-width:260px;padding:7px 10px;border-radius:8px;border:1px solid #8886;background:transparent;color:inherit;font:inherit"';
 const ctl=f=>{const v=d.values[f.key],k=`data-k="${esc(f.key)}"`;
  if(f.type==='bool')return `<input type="checkbox" ${k} ${v?'checked':''}>`;
  if(f.type==='select')return `<select ${k} ${st}>${f.options.map(o=>`<option style="color:#000" value="${esc(o.value)}" ${o.value===v?'selected':''}>${esc(o.label)}</option>`).join('')}</select>`;
  return `<input type="${f.type==='number'?'number':'text'}" ${k} value="${esc(String(v))}" ${st}>`};
 $('#plx-cfg').insertAdjacentHTML('afterbegin',`<div class="panel2" id="plcfg"><h3>${esc(name)}</h3>${d.fields.map(f=>setRow(esc(f.label||f.key),esc(f.help||''),ctl(f))).join('')}<button class="btn pri" id="plsave">Guardar</button></div>`);
 $('#plsave').onclick=async()=>{const out={};$$('#plcfg [data-k]').forEach(e=>out[e.dataset.k]=e.type==='checkbox'?e.checked:e.value);
  try{await post(url,out);toast('Ajustes guardados')}catch(e){toast('No se pudo guardar')}};
 $('#plcfg').scrollIntoView({block:'nearest'})}
/* Plugins y Tienda (#/plugins, #/plugins/tienda, #/plugins/tienda/<id>) */
const PLT={list:[],f:'todos',q:'',dirty:false,tipo:'plugin',theme:null};
try{PLT.tipo=localStorage.getItem('plt-tipo')==='theme'?'theme':'plugin'}catch(e){}
const PLT_CSS=`.plt [hidden]{display:none}.plt{box-sizing:border-box;max-width:1148px;margin:0 auto;padding:0 24px 80px}.plt.plt-ancho{max-width:none}.plt-top{display:flex;align-items:flex-end;justify-content:space-between;flex-wrap:wrap;gap:14px;padding-top:18px}
.plt-top h1{margin:0;font-size:clamp(40px,6vw,76px);font-weight:800;line-height:1;letter-spacing:-.04em}.plt-top p{margin:8px 0 0;color:var(--mu)}
.plt .btn{transition:transform .25s cubic-bezier(.34,1.56,.64,1),filter .2s}.plt .btn:hover{transform:translateY(-2px);filter:brightness(1.12)}.plt .btn:active{transform:scale(.94)}
.plt-bar{display:flex;flex-wrap:wrap;gap:8px;margin:22px 0;align-items:center}.plt-bar .btn.on{background:var(--tx);color:var(--bg)}
.plt-bar input{margin-left:auto;padding:10px 18px;border-radius:99px;border:1px solid rgba(var(--fg),.18);background:rgba(var(--fg),.05);color:inherit;font:inherit}
.plt-ico{position:relative;flex:none;display:grid;place-items:center;width:var(--z,56px);height:var(--z,56px);border-radius:24%;overflow:hidden;background:var(--color);color:#14101c;font-weight:800;font-size:calc(var(--z,56px)*.45)}.plt-ico img{position:absolute;inset:0;width:100%;height:100%}.plt-ico:has(img){background:none;color:transparent}.plt-ico.plt-cara{border-radius:50%}.plt-cara img{object-fit:cover}
.plt-list{display:flex;flex-direction:column;gap:10px;margin-top:22px}
.plt-row{display:flex;align-items:center;flex-wrap:wrap;gap:16px;padding:14px 16px;border-radius:16px;background:rgba(var(--fg),.06);transition:background .2s,opacity .3s,transform .3s}.plt-row:hover{background:rgba(var(--fg),.1)}.plt-row.fuera{opacity:0;transform:translateX(40px)}
.plt-row>div{flex:1 1 200px}.plt-row b{display:block;font-size:16px}.plt-row small,.plt-card small{color:var(--mu)}
.plt-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:16px}
.plt-card{display:flex;flex-direction:column;gap:14px;padding:18px;border-radius:20px;background:rgba(var(--fg),.06);transition:transform .3s cubic-bezier(.34,1.56,.64,1),background .2s,box-shadow .3s}
.plt-card:hover{transform:translateY(-6px);background:rgba(var(--fg),.1);box-shadow:0 20px 44px #0006}.plt-card:hover .plt-ico{transform:rotate(-6deg) scale(1.08)}.plt-card .plt-ico{transition:transform .35s cubic-bezier(.34,1.56,.64,1)}
.plt-card>a{display:flex;gap:14px;align-items:center;color:inherit;text-decoration:none}.plt-card>a b{display:block;font-size:17px;line-height:1.2}.plt-card p{margin:0;flex:1;color:var(--mu);line-height:1.5}
.plt .plt-gh{width:40px;padding:0}.plt-gh svg{fill:currentColor}.plt-by{margin-top:-6px}.plt-by a{color:var(--tx);text-underline-offset:2px}
.plt-pie{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.plt-pie small{margin-right:auto}
.plt-det{display:flex;gap:24px;flex-wrap:wrap;align-items:center;margin-bottom:28px}.plt-det>div{flex:1 1 280px}.plt-det h1{margin:0 0 6px;font-size:clamp(32px,4.6vw,56px);font-weight:800;line-height:1.05;letter-spacing:-.035em}.plt-det p{margin:0 0 5px;color:var(--mu)}.plt-det a,.plt-txt a{color:var(--tx)}.plt-det .plt-pie{margin-top:14px}
.plt-gal{max-width:880px}.plt-gal>img{width:100%;aspect-ratio:16/9;object-fit:contain;background:#0b0a0e;border-radius:14px}
.plt-th{display:flex;gap:10px;overflow-x:auto;padding:10px 2px}.plt-th button{flex:none;width:112px;aspect-ratio:16/9;padding:0;border:2px solid transparent;border-radius:8px;overflow:hidden;cursor:pointer;background:#0b0a0e}.plt-th button.on{border-color:var(--tx)}.plt-th img{width:100%;height:100%;object-fit:cover}
.plt-os{display:inline-flex;gap:7px;vertical-align:middle;color:var(--mu)}.plt-os i{width:15px;height:15px;background:currentColor;mask:var(--m) center/contain no-repeat;-webkit-mask:var(--m) center/contain no-repeat}
.plt .btn:disabled[data-no]{opacity:.55;cursor:not-allowed;transform:none;filter:none;display:inline-flex;gap:8px;align-items:center}
.plt-links{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}.plt-links a{text-decoration:none}
#plt-aviso{max-width:min(440px,92vw);padding:22px 24px;border-radius:18px;border:1px solid rgba(var(--fg),.18);background:var(--bg);color:var(--tx)}#plt-aviso::backdrop{background:#0009}#plt-aviso h2{margin:0 0 8px}#plt-aviso p{margin:0 0 18px;line-height:1.5}
.plt-txt{max-width:68ch;line-height:1.65;overflow-wrap:break-word}.plt-desc>:first-child{margin-top:0}.plt-desc>:last-child{margin-bottom:5px}
.plt-card p a{color:var(--tx)}.plt-txt a,.plt-card p a{text-decoration:underline;text-underline-offset:2px}.plt img{max-width:100%}.plt-txt img,.plt-txt video{height:auto;border-radius:10px}
.plt-txt pre{overflow-x:auto;padding:14px 16px;border-radius:12px;background:rgba(var(--fg),.08)}.plt code,.plt kbd{font-family:ui-monospace,monospace;font-size:.9em;background:rgba(var(--fg),.08);padding:1px 5px;border-radius:5px}.plt pre code{background:none;padding:0}
.plt-txt blockquote{margin:1em 0;padding:2px 16px;border-left:3px solid rgba(var(--fg),.3);color:var(--mu)}
.md-tabla{overflow-x:auto;margin:1em 0}.plt-txt table{border-collapse:collapse}.plt-txt th,.plt-txt td{border:1px solid rgba(var(--fg),.18);padding:6px 12px}.plt-txt th{background:rgba(var(--fg),.08)}
.plt-txt hr{border:0;border-top:1px solid rgba(var(--fg),.2);margin:24px 0}.plt-txt ul,.plt-txt ol{padding-left:24px}
.plt-in>*{animation:plt-in .45s cubic-bezier(.2,.8,.2,1) backwards}.plt-in>:nth-child(2){animation-delay:.06s}.plt-in>:nth-child(3){animation-delay:.12s}.plt-in>:nth-child(4){animation-delay:.18s}.plt-in>:nth-child(n+5){animation-delay:.24s}
@keyframes plt-in{from{opacity:0;transform:translateY(16px)}}
.plt-mios{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(440px,100%),1fr));gap:16px;margin-top:24px}
.plt-mios .plt-card{padding:24px;gap:16px}.plt-mios .plt-card>a b{font-size:21px}.plt-card.fuera{opacity:0;transform:translateX(40px)}
.plt-pie .plt-fin{margin-left:auto}.plt h2{margin:40px 0 14px;font-size:22px;letter-spacing:-.02em}
.plt-tabs{display:inline-flex;gap:4px;margin-top:22px;padding:4px;border-radius:99px;background:rgba(var(--fg),.07)}
.plt-tabs button{min-width:120px;padding:10px 22px;border:0;border-radius:99px;background:none;color:var(--mu);font:inherit;font-weight:700;cursor:pointer;transition:background .2s,color .2s}
.plt-tabs button:hover{color:var(--tx)}.plt-tabs button[aria-selected=true]{background:var(--tx);color:var(--bg)}
.plt-pv{display:grid;grid-template-columns:16% 1fr;grid-template-rows:1fr 17%;aspect-ratio:16/10;border-radius:12px;overflow:hidden;background:var(--pbg);box-shadow:inset 0 0 0 1px #8884}
.plt-pv>i{background:var(--ps1)}
.plt-pv>span{display:grid;grid-template-columns:repeat(3,1fr);align-content:start;gap:7%;padding:8% 7%}
.plt-pv>span b{grid-column:1/-1;width:46%;height:7px;border-radius:9px;background:var(--ptx)}
.plt-pv>span u{aspect-ratio:1;border-radius:6px;background:var(--ps3)}.plt-pv>span u:nth-of-type(2){background:var(--pacc)}
.plt-pv>span s{height:4px;border-radius:9px;background:var(--pmu);opacity:.8}
.plt-pv>em{grid-column:1/-1;display:flex;align-items:center;gap:4%;padding:0 4%;background:var(--ps2)}
.plt-pv>em:before{content:"";flex:none;width:6%;aspect-ratio:1;border-radius:50%;background:var(--pacc)}
.plt-pv>em:after{content:"";flex:1;height:4px;border-radius:9px;background:linear-gradient(90deg,var(--pacc) 42%,var(--ps3) 0)}
.plt-card>a.plt-tema{flex-direction:column;align-items:stretch;gap:12px}
.plt-det .plt-pv{flex:0 1 420px;min-width:min(280px,100%)}
.plt-nat{display:inline-block;padding:2px 9px;border-radius:99px;border:1px solid rgba(var(--fg),.3);color:var(--tx);font-size:11px;font-weight:700;vertical-align:middle}
.plt-card.en-uso{box-shadow:0 0 0 2px rgb(var(--acc))}
@media (prefers-reduced-motion:reduce){.plt *{animation:none!important;transition:none!important}}`;
const plTono=id=>['#8f8bff','#ff7a9c','#ffb454','#5ee19a','#5cc8ff','#c78bff'][[...id].reduce((n,c)=>n+c.charCodeAt(0),0)%6];
/* el número cambia con "Actualizar tienda": las imágenes quedan una hora en caché */
try{PLT.v=localStorage.getItem('plt-v')||''}catch(e){}
const plMedia=(id,n)=>`/_local/api/store/media/${id}/${encodeURIComponent(n)}${PLT.v?'?v='+PLT.v:''}`;
/* la inicial queda debajo: si no hay imagen, la img se saca sola */
const plIco=(p,z)=>`<span class="plt-ico" style="--color:${plTono(p.id)};--z:${z}px">${esc(p.name[0]||'?')}<img alt="" src="${p.icon?plMedia(p.id,p.icon):`/_plugins/${p.id}/icon.svg?v=${p.icon_v||''}`}" onerror="this.remove()"></span>`;
const plBtn=(id,ac,t,c='')=>`<button class="btn ${c}" data-st="${esc(id)}" data-ac="${ac}">${t}</button>`;
const PL_OS={windows:'Windows',linux:'Linux',macos:'macOS'};
const esTema=p=>p.type==='theme';
/* miniatura de la app pintada con los colores que declara el tema */
const PL_PV={dark:{bg:'#131018',s1:'#1b1722',s2:'#262030',s3:'#342c40',tx:'#f5f1f9',mu:'#a69cb3',acc:'#8f8bff'},light:{bg:'#ebe8f1',s1:'#ffffff',s2:'#f3f0f8',s3:'#e2dded',tx:'#1b1724',mu:'#6c6479',acc:'#6a63d9'}};
const plPrevia=p=>{const c={...PL_PV[p.base==='light'?'light':'dark'],...p.colors};
 return `<span class="plt-pv" role="img" aria-label="Vista previa de ${esc(p.name)}" style="${Object.keys(PL_PV.dark).map(k=>`--p${k}:${/^#[0-9a-f]{6}$/i.test(c[k])?c[k]:PL_PV.dark[k]}`).join(';')}"><i></i><span><b></b><u></u><u></u><u></u><s></s><s></s><s></s></span><em></em></span>`};
const plNat=p=>p.native?' <span class="plt-nat" title="Trae un programa nativo que corre en tu PC">Código nativo</span>':esTema(p)&&p.js?' <span class="plt-nat" title="Trae código que corre dentro de FLACo!">Trae código</span>':'';
const plUsar=p=>!esTema(p)||p.state==='nuevo'||p.blocked||p.aviso?'':PLT.theme===p.id?`<button class="btn" data-tema="">Quitar tema</button>`:`<button class="btn pri" data-tema="${esc(p.id)}">Usar tema</button>`;
const plOs=l=>l&&l.length?`<span class="plt-os">${l.map(s=>`<i role="img" aria-label="${PL_OS[s]}" title="${PL_OS[s]}" style="--m:url(/_local/os/${s}.svg)"></i>`).join('')}</span>`:'';
/* bloqueado: botón apagado con el motivo y el icono del sistema que pide */
const plBtns=p=>p.blocked&&p.state!=='instalado'?`<button class="btn" data-no disabled>${/FLACo/.test(p.blocked)?'':plOs(p.os)}${esc(p.blocked)}</button>`:(p.state==='nuevo'?plBtn(p.id,'install','Instalar','pri'):p.state==='actualizar'?plBtn(p.id,'install','Actualizar','pri'):esTema(p)?'':'<span>Instalado</span>')+plUsar(p)+(p.removable&&p.state!=='nuevo'?plBtn(p.id,'remove','Desinstalar'):'');
const plFecha=f=>/^\d{4}-\d\d-\d\d$/.test(f)?new Date(f+'T12:00').toLocaleDateString('es-AR',{day:'numeric',month:'long',year:'numeric'}):'';
/* Markdown completo (local/md.js) para las descripciones */
const plMd=(t,id)=>flacoMd(t,n=>plMedia(id,n));
const plMdi=(t,id)=>flacoMd(t,n=>plMedia(id,n),true);
const plRecargar=async()=>{if(PLT.dirty==='page')return location.reload();const r=await fetch('/_plugins/restart',{method:'POST'}).catch(()=>null);if(!r||!r.ok)toast('Cerrala y abrila a mano')};
/* lo que se puede aplicar en el momento no pide recargar */
function plAplicar(j){
 if(j.reload==='no'){for(const u of j.assets||[]){const css=u.endsWith('.css'),t=document.createElement(css?'link':'script');
  if(css){t.rel='stylesheet';t.href=u+'?t='+Date.now()}else t.src=u+'?t='+Date.now();document.body.append(t)}return}
 if(PLT.dirty!=='app')PLT.dirty=j.reload;
 const b=$('#plt-recargar');if(b)b.hidden=false;
 plAviso()}
function plAviso(){const app=PLT.dirty==='app';$('#plt-aviso')?.remove();
 const d=document.createElement('dialog');d.id='plt-aviso';
 d.innerHTML=`<h2>${app?'Reiniciar FLACo!':'Recargar'}</h2><p>${app?'Para terminar este cambio hay que reiniciar FLACo!.':'Para terminar este cambio hay que recargar la página.'} Se puede cortar la música.</p><div class="plt-pie"><button class="btn pri" data-ya>${app?'Reiniciar ahora':'Recargar ahora'}</button><button class="btn" data-no>Más tarde</button></div>`;
 d.querySelector('[data-ya]').onclick=()=>{d.close();plRecargar()};
 d.querySelector('[data-no]').onclick=()=>d.close();
 d.onclose=()=>d.remove();document.body.append(d);d.showModal()}
/* un tema normal solo pinta; si además trae código, se pregunta antes de instalarlo */
const plPreguntar=nombre=>new Promise(res=>{const d=document.createElement('dialog');d.id='plt-aviso';
 d.innerHTML=`<h2>Este tema trae código</h2><p>Además de cambiar el aspecto, <b translate="no">${esc(nombre)}</b> ejecuta código en tu PC: puede leer y borrar tus archivos y usar internet.</p><div class="plt-pie"><button class="btn pri" data-si>Instalar igual</button><button class="btn" data-no>Cancelar</button></div>`;
 d.querySelector('[data-si]').onclick=()=>d.close('si');d.querySelector('[data-no]').onclick=()=>d.close();
 d.onclose=()=>{res(d.returnValue==='si');d.remove()};document.body.append(d);d.showModal()});
/* desinstalar es de un clic y borra también los datos */
function plAcciones(box,despues){box.querySelectorAll('[data-st]').forEach(b=>b.onclick=async()=>{const rm=b.dataset.ac==='remove',id=b.dataset.st;
 const p=[...(PLT.todos||[]),...PLT.list].find(x=>x.id===id)||{},cosa=esTema(p)?'Tema':'Plugin';
 if(!rm&&esTema(p)&&(p.native||p.js)&&!await plPreguntar(p.name))return;
 const antes=b.textContent;b.disabled=true;b.textContent=rm?'Borrando…':'Instalando…';
 const r=await fetch('/_local/api/store',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,remove:rm})}).catch(()=>null);
 if(!r||!r.ok){const j=r?await r.json().catch(()=>({})):{};toast(j.error||'No se pudo');b.disabled=false;b.textContent=antes;return despues()}
 const j=await r.json().catch(()=>({reload:'app'}));
 toast(cosa+(rm?' borrado':' instalado'));plAplicar(j);await plTema();
 if(rm){b.closest('.plt-row,.plt-mios .plt-card')?.classList.add('fuera');await new Promise(o=>setTimeout(o,300))}
 despues()});
 box.querySelectorAll('[data-tema]').forEach(b=>b.onclick=async()=>{b.disabled=true;
  const r=await fetch('/_themes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:b.dataset.tema||null})}).catch(()=>null);
  if(!r||!r.ok){const j=r?await r.json().catch(()=>({})):{};toast(j.error||'No se pudo cambiar el tema');b.disabled=false;return}
  plPonerTema(await r.json());toast(b.dataset.tema?'Tema aplicado':'Volviste al tema de FLACo!');despues()})}
/* Tema activo: dos hojas de estilo al final de la página y la clase clara u oscura de la app */
let plTemaActual={active:null},plReloj=0,plJsAvisado=null;
function plClase(){if(!plTemaActual.active)return;if(plTemaActual.base==='auto')return;
 const c=document.body.classList,claro=plTemaActual.base==='light';
 if(c.contains('th-light')!==claro)c.toggle('th-light',claro);
 for(const x of ['th-midnight','th-abyss'])if(c.contains(x))c.remove(x)}
function plPonerTema(s){PLT.theme=s.active;
 /* un ui.js no se puede sacar ni poner en caliente: la página queda como está hasta recargar */
 const js=s.js||'';
 if(js!==(document.querySelector('script[data-tema-js]')?.dataset.temaJs||'')){
  if(plJsAvisado!==js){plJsAvisado=js;if(PLT.dirty!=='app')PLT.dirty='page';const b=$('#plt-recargar');if(b)b.hidden=false;plAviso()}
  return}
 plJsAvisado=null;
 const antes=plTemaActual;plTemaActual=s;
 const hoja=(n,url)=>{let l=document.querySelector(`link[data-tema="${n}"]`);if(!url){l?.remove();return}
  if(!l){l=document.createElement('link');l.rel='stylesheet';l.dataset.tema=n;document.body.append(l)}
  if(l.getAttribute('href')!==url)l.setAttribute('href',url)};
 const u=s.active&&`/_themes/${s.active}`;
 hoja('colores',u&&`${u}/colores.css?v=${s.v}${s.rev?'-'+s.rev:''}`);hoja('hoja',u&&s.css&&`${u}/files/theme.css?v=${s.v}`);
 if(s.active&&s.base!=='auto')plClase();else if(antes.active&&typeof applyCfg==='function')applyCfg();
 clearInterval(plReloj);if(s.live)plReloj=setInterval(plTema,3000)}
async function plTema(){const s=await plJson('/_themes');if(s&&'active' in s)plPonerTema(s)}
new MutationObserver(plClase).observe(document.body,{attributes:true,attributeFilter:['class']});
function plDetalle(box){const id=location.hash.split('/')[3],p=PLT.list.find(x=>x.id===id);if(!p){box.textContent='No lo encontré';return}
 const propio=location.hash.split('/')[2]==='info';
 const ext=(url,texto,cls='')=>/^https:\/\//.test(url)?`<a ${cls}href="${esc(url)}" target="_blank" rel="noopener">${esc(texto)}</a>`:esc(texto);
 const links=(p.links||[]).map(l=>ext(l.url,l.label,'class="btn" ')).join('');
 const fechas=[plFecha(p.created)&&'Publicado el '+plFecha(p.created),p.updated!==p.created&&plFecha(p.updated)&&'actualizado el '+plFecha(p.updated)].filter(Boolean).join(', ');
 const otros=[...new Set(plAutores(p).flatMap(a=>plDe(PLT.todos||[],a.name)))].filter(x=>x.id!==p.id).slice(0,6);
 box.innerHTML=`<div class="plt-det">${esTema(p)?plPrevia(p):plIco(p,128)}<div><h1>${esc(p.name)}</h1>${p.native?`<p>${plNat(p)}</p>`:''}${plAutores(p).length?`<p>de ${plLinkAut(p)}</p>`:''}<div class="plt-txt plt-desc">${plMd(p.description,p.id)}</div>${p.version?`<p>Versión ${esc(p.version)}${p.min_app?`, necesita FLACo! Local ${esc(p.min_app)} o más nueva`:''}</p>`:''}${fechas?`<p>${fechas}</p>`:''}${p.os.length?`<p>Funciona en ${plOs(p.os)} ${p.os.map(s=>PL_OS[s]).join(', ')}</p>`:''}<div class="plt-pie">${plBtns(p)}</div>${links?`<div class="plt-links">${links}</div>`:''}</div></div>
 ${p.images.length?`<div class="plt-gal"><img id="plt-big" src="${plMedia(p.id,p.images[0])}" alt="Captura de ${esc(p.name)}">${p.images.length>1?`<div class="plt-th">${p.images.map((n,i)=>`<button class="${i?'':'on'}" data-img="${plMedia(p.id,n)}" aria-label="Captura ${i+1}"><img src="${plMedia(p.id,n)}" alt="" loading="lazy"></button>`).join('')}</div>`:''}</div>`:''}
 <div class="plt-txt">${plMd(p.about,p.id)}</div>${otros.length?`<h2>Más de ${plAutores(p).length>1?'estos autores':'este autor'}</h2><div class="plt-grid">${otros.map(plTarj).join('')}</div>`:''}`;
 box.querySelectorAll('[data-img]').forEach(b=>b.onclick=()=>{$('#plt-big').src=b.dataset.img;box.querySelectorAll('[data-img]').forEach(x=>x.classList.toggle('on',x===b))});
 plAcciones(box,propio?()=>{PLT.list.some(x=>x.id===id)&&$('#plt-grid')&&vInfoVolver(id)}:plTienda)}
const plAutores=p=>p.authors?.length?p.authors:p.author?[{name:p.author,url:p.author_url}]:[];
const plLinkAut=p=>plAutores(p).map(a=>`<a href="#/plugins/autor/${encodeURIComponent(a.name)}" translate="no">${esc(a.name)}</a>`).join(', ').replace(/, (?!.*, )/,' y ');
const plDe=(l,n)=>l.filter(p=>plAutores(p).some(a=>a.name.toLowerCase()===n.toLowerCase()));
const plNombreAut=()=>{try{return decodeURIComponent(location.hash.split('/')[3]||'')}catch(e){return ''}};
function plAutor(box){const n=plNombreAut(),l=plDe(PLT.list,n);
 if(!l.length){box.textContent='No encontré nada de ese autor';return}
 const a=l.flatMap(plAutores).filter(x=>x.name.toLowerCase()===n.toLowerCase()),nom=a[0].name,urls=a.map(x=>x.url).filter(u=>/^https:\/\//.test(u)),url=urls.find(u=>/^https:\/\/(www\.)?github\.com\//i.test(u))||urls[0];
 /* con GitHub, la foto de perfil; si no carga queda la inicial */
 const user=/^https:\/\/(?:www\.)?github\.com\/([a-z\d-]+)\/?$/i.exec(url||'')?.[1];
 box.innerHTML=`<div class="plt-det"><span class="plt-ico plt-cara" style="--color:${plTono(nom)};--z:96px">${esc(nom[0]||'?')}${user?`<img alt="" referrerpolicy="no-referrer" src="https://github.com/${user}.png?size=192" onerror="this.remove()">`:''}</span><div><h1 translate="no">${esc(nom)}</h1><p>${l.length} en la tienda</p>${url?`<div class="plt-links">${/^https:\/\/(www\.)?github\.com\//i.test(url)?`<a class="btn plt-gh" href="${esc(url)}" target="_blank" rel="noopener" aria-label="GitHub" title="GitHub">${PL_GH}</a>`:`<a class="btn" href="${esc(url)}" target="_blank" rel="noopener">Sitio del autor</a>`}</div>`:''}</div></div><div class="plt-grid">${l.map(plTarj).join('')}</div>`;
 plAcciones(box,plTienda)}
/* logo oficial (Invertocat); toma el color del texto */
const PL_GH='<svg viewBox="0 0 98 96" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M41.4395 69.3848C28.8066 67.8535 19.9062 58.7617 19.9062 46.9902C19.9062 42.2051 21.6289 37.0371 24.5 33.5918C23.2559 30.4336 23.4473 23.7344 24.8828 20.959C28.7109 20.4805 33.8789 22.4902 36.9414 25.2656C40.5781 24.1172 44.4062 23.543 49.0957 23.543C53.7852 23.543 57.6133 24.1172 61.0586 25.1699C64.0254 22.4902 69.2891 20.4805 73.1172 20.959C74.457 23.543 74.6484 30.2422 73.4043 33.4961C76.4668 37.1328 78.0937 42.0137 78.0937 46.9902C78.0937 58.7617 69.1934 67.6621 56.3691 69.2891C59.623 71.3945 61.8242 75.9883 61.8242 81.252L61.8242 91.2051C61.8242 94.0762 64.2168 95.7031 67.0879 94.5547C84.4102 87.9512 98 70.6289 98 49.1914C98 22.1074 75.9883 6.69539e-07 48.9043 4.309e-07C21.8203 1.92261e-07 -1.9479e-07 22.1074 -4.3343e-07 49.1914C-6.20631e-07 70.4375 13.4941 88.0469 31.6777 94.6504C34.2617 95.6074 36.75 93.8848 36.75 91.3008L36.75 83.6445C35.4102 84.2188 33.6875 84.6016 32.1562 84.6016C25.8398 84.6016 22.1074 81.1563 19.4277 74.7441C18.375 72.1602 17.2266 70.6289 15.0254 70.3418C13.877 70.2461 13.4941 69.7676 13.4941 69.1934C13.4941 68.0449 15.4082 67.1836 17.3223 67.1836C20.0977 67.1836 22.4902 68.9063 24.9785 72.4473C26.8926 75.2227 28.9023 76.4668 31.2949 76.4668C33.6875 76.4668 35.2187 75.6055 37.4199 73.4043C39.0469 71.7773 40.291 70.3418 41.4395 69.3848Z"/></svg>';
const plTarj=p=>`<article class="plt-card ${esTema(p)&&PLT.theme===p.id?'en-uso':''}" data-id="${esc(p.id)}"><a ${esTema(p)?'class="plt-tema" ':''}href="#/plugins/tienda/${esc(p.id)}">${esTema(p)?plPrevia(p):plIco(p,60)}<span><b>${esc(p.name)}</b></span></a>${plAutores(p).length?`<small class="plt-by">de ${plLinkAut(p)}</small>`:''}<p>${plMdi(p.description,p.id)}</p><div class="plt-pie"><small>Versión ${esc(p.version)} ${plOs(p.os)}${plNat(p)}</small>${plBtns(p)}</div></article>`;
const plTabs=()=>`<div class="plt-tabs" role="tablist">${[['plugin','Plugins'],['theme','Temas']].map(([k,t])=>`<button role="tab" data-tipo="${k}" aria-selected="${PLT.tipo===k}">${t}</button>`).join('')}</div>`;
const plElegir=despues=>$$('[data-tipo]').forEach(b=>b.onclick=()=>{PLT.tipo=b.dataset.tipo;try{localStorage.setItem('plt-tipo',PLT.tipo)}catch(e){}despues()});
const plDelTipo=l=>l.filter(p=>(esTema(p)?'theme':'plugin')===PLT.tipo);
function plPintar(){const box=$('#plt-grid');if(!box)return;const[,,sec,det]=location.hash.split('/');if(sec==='autor')return plAutor(box);if(det)return plDetalle(box);const q=PLT.q.toLowerCase();
 const l=plDelTipo(PLT.list).filter(p=>(PLT.f==='todos'||(PLT.f==='mios'?p.state!=='nuevo':p.state==='actualizar'))&&(!PLT.so||!p.blocked)&&(p.name+' '+p.description+' '+plAutores(p).map(a=>a.name).join(' ')).toLowerCase().includes(q));
 l.sort((a,b)=>PLT.orden==='az'?a.name.localeCompare(b.name,'es'):PLT.orden==='nuevo'?String(b.updated||b.created||'').localeCompare(String(a.updated||a.created||'')):0);
 box.innerHTML=l.map(plTarj).join('')||`<p>${PLT.tipo==='theme'?'No hay temas para mostrar acá.':'No hay plugins para mostrar acá.'}</p>`;
 plAcciones(box,plTienda)}
async function plTienda(){let d;try{d=await(await fetch('/_local/api/store'+(PLT.v?'?v='+PLT.v:''),{cache:'no-store'})).json()}catch(e){d={error:'No pude leer la tienda'}}
 const box=$('#plt-grid');if(!box)return false;if(d.error){box.textContent=d.error;return false}
 PLT.list=PLT.todos=d.plugins;PLT.theme=d.theme||null;plPintar();return true}
async function plRefrescar(e){const b=e.currentTarget;b.disabled=true;b.textContent='Actualizando…';
 PLT.v=String(Date.now());try{localStorage.setItem('plt-v',PLT.v)}catch(x){}
 if(await plTienda())toast('Tienda actualizada');
 b.disabled=false;b.textContent='Actualizar tienda'}
const plCss=()=>{if(!$('#plt-css'))document.head.insertAdjacentHTML('beforeend',`<style id="plt-css">${PLT_CSS}</style>`)};
const PL_ORD={'':'Orden: destacados',nuevo:'Orden: recientes',az:'Orden: A a Z'};
function vTienda(){const det=location.hash.split('/')[3];
 setView(`<div class="plt w ${det?'':'plt-ancho'}">${det?'':`<div class="plt-top"><div><h1>Tienda</h1><p>${PLT.tipo==='theme'?'Un tema cambia cómo se ve FLACo!. Los que traen código lo avisan antes.':'Los plugins pueden leer y borrar tus archivos: instalá solo lo que confíes.'}</p></div></div>${plTabs()}`}
 <div class="plt-bar"><button class="btn" data-go="${det?'#/plugins/tienda':'#/plugins'}">${det?'Volver a la tienda':PLT.tipo==='theme'?'Mis temas':'Mis plugins'}</button>${det?'':[['todos','Ver todos'],['mios','Instalados'],['nuevos','Con actualización']].map(([k,t])=>`<button class="btn ${PLT.f===k?'on':''}" data-pf="${k}">${t}</button>`).join('')}
 ${det?'':`<button class="btn" id="plt-orden">${PL_ORD[PLT.orden||'']}</button><button class="btn ${PLT.so?'on':''}" id="plt-so" aria-pressed="${!!PLT.so}">Solo compatibles</button>`}
 <button class="btn" id="plt-refrescar">Actualizar tienda</button>
 <button class="btn pri" id="plt-recargar" ${PLT.dirty?'':'hidden'}>Recargar FLACo!</button>${det?'':`<input id="plt-q" type="search" placeholder="${PLT.tipo==='theme'?'Buscar temas':'Buscar plugins'}" value="${esc(PLT.q)}">`}</div>
 <div id="plt-grid" class="plt-in ${det?'':'plt-grid'}">Cargando…</div></div>`);
 $$('[data-pf]').forEach(b=>b.onclick=()=>{PLT.f=b.dataset.pf;$$('[data-pf]').forEach(x=>x.classList.toggle('on',x===b));plPintar()});
 if(!det){$('#plt-q').oninput=e=>{PLT.q=e.target.value;plPintar()};
  $('#plt-orden').onclick=e=>{const k=Object.keys(PL_ORD);PLT.orden=k[(k.indexOf(PLT.orden||'')+1)%k.length];e.currentTarget.textContent=PL_ORD[PLT.orden];plPintar()};
  $('#plt-so').onclick=e=>{PLT.so=!PLT.so;e.currentTarget.classList.toggle('on',PLT.so);e.currentTarget.setAttribute('aria-pressed',PLT.so);plPintar()}}
 plElegir(vTienda);$('#plt-refrescar').onclick=plRefrescar;$('#plt-recargar').onclick=plRecargar;plTienda()}
const plJson=async u=>{try{return await(await fetch(u)).json()}catch(e){return null}};
/* los tres tipos de instalado (cargados, bloqueados y fallidos) en una sola lista */
const plLocales=d=>[...d.plugins,...d.blocked.map(p=>({...p,aviso:p.reason})),...d.failed.map(n=>({id:n,name:n,aviso:'No cargó: mirá flaco.log'}))];
/* después de actualizar o desinstalar desde la ficha */
async function vInfoVolver(id){const d=await plJson('/_plugins/status');
 if(d&&plLocales(d).some(p=>p.id===id))vPlugins();else location.hash='#/plugins'}
/* ficha abierta desde Mis plugins: usa la de la tienda y, sin internet o si no está ahí, lo que dice el plugin */
async function vInfo(){const hash=location.hash,id=hash.split('/')[3];
 setView(`<div class="plt w"><div class="plt-bar"><button class="btn" data-go="#/plugins">Volver a mis plugins</button><button class="btn pri" id="plt-recargar" ${PLT.dirty?'':'hidden'}>Recargar FLACo!</button></div><div id="plt-grid" class="plt-in">Cargando…</div></div>`);
 $('#plt-recargar').onclick=plRecargar;
 const[t,d]=await Promise.all([plJson('/_local/api/store'),plJson('/_plugins/status')]);
 if(location.hash!==hash)return;
 let p=t?.plugins?.find(x=>x.id===id);const l=d&&plLocales(d).find(x=>x.id===id);
 if(!p&&l)p={...l,version:String(l.version||''),description:l.aviso||l.description||'',author:l.author||'',state:'instalado',removable:true,os:[],images:[],links:[],about:''};
 PLT.theme=d?.theme||null;
 PLT.todos=t?.plugins||[];PLT.list=p?[p]:[];plPintar()}
async function vPlugins(){rail('#/plugins');accentFrom('');S.view={kind:'plugins',tracks:[]};plCss();
 if(/^#\/plugins\/(tienda|autor)(\/|$)/.test(location.hash))return vTienda();
 if(location.hash.startsWith('#/plugins/info/'))return vInfo();
 const d=await plJson('/_plugins/status');
 if(S.view.kind!=='plugins'||location.hash!=='#/plugins'&&location.hash.startsWith('#/plugins/'))return;
 const fila=p=>`<article class="plt-card ${esTema(p)&&PLT.theme===p.id?'en-uso':''}" data-id="${esc(p.id)}"><a ${esTema(p)?'class="plt-tema" ':''}href="#/plugins/info/${esc(p.id)}">${esTema(p)?plPrevia(p):plIco(p,76)}<span><b>${esc(p.name)}</b><small>${p.version?'versión '+esc(String(p.version)):''}</small></span></a>${p.author?`<small class="plt-by">de ${plLinkAut({author:p.author})}</small>`:''}<p>${p.aviso?esc(p.aviso):plMdi(p.description,p.id)}</p><div class="plt-pie">${plUsar({...p,state:'instalado'})}<button class="btn" data-go="#/plugins/info/${esc(p.id)}">Info</button>${p.configurable?`<button class="btn" data-plcfg="${esc(p.id)}">Configurar</button>`:''}${plNat(p)}${plBtn(p.id,'remove','Desinstalar','plt-fin')}</div></article>`;
 PLT.theme=d?.theme||null;const tema=PLT.tipo==='theme';
 const locales=d?plDelTipo(plLocales(d)):[];PLT.list=locales;
 const lista=!d?'<p>No pude leer los plugins. Mirá flaco.log.</p>':locales.map(fila).join('')||`<p>${tema?'Todavía no instalaste temas. Buscá uno en la tienda.':'Todavía no hay plugins. Buscá uno en la tienda.'}</p>`;
 setView(`<div class="plt w plt-ancho"><div class="plt-top"><div><h1>${tema?'Temas':'Plugins'}</h1><p>Lo que tenés instalado.</p></div><button class="btn pri" data-go="#/plugins/tienda">Abrir la tienda</button></div>${plTabs()}
 <div id="plx-cfg"></div><div class="plt-mios plt-in">${lista}</div>
 <div class="plt-bar"><button class="btn" id="pl-carpeta">Abrir carpeta de plugins</button><button class="btn" id="plt-recargar">Recargar FLACo!</button></div>
 <section id="plt-mas" hidden><h2>Más en la tienda</h2><div class="plt-grid"></div></section></div>`);
 plElegir(vPlugins);
 const mios=$('.plt-mios');plAcciones(mios,vPlugins);
 $$('[data-plcfg]').forEach(x=>x.onclick=()=>{$('#plcfg')?.remove();plConfig(x.dataset.plcfg,x.closest('.plt-card').querySelector('b').textContent)});
 $('#pl-carpeta').onclick=()=>fetch('/_plugins/folder',{method:'POST'});
 $('#plt-recargar').onclick=plRecargar;
 /* la tienda llega después: completa con las actualizaciones y lo que falta instalar */
 const t=await plJson('/_local/api/store'),mas=$('#plt-mas');
 if(!t?.plugins||!mas?.isConnected||!mios.isConnected)return;
 PLT.todos=t.plugins;
 for(const p of t.plugins){const c=p.state==='actualizar'&&!p.blocked&&[...mios.children].find(x=>x.dataset.id===p.id);
  if(c)c.querySelector('.plt-fin').insertAdjacentHTML('beforebegin',plBtn(p.id,'install','Actualizar','pri'))}
 plAcciones(mios,vPlugins);
 const nuevos=plDelTipo(t.plugins).filter(p=>p.state==='nuevo');
 if(nuevos.length){const g=mas.querySelector('.plt-grid');g.innerHTML=nuevos.map(plTarj).join('');mas.hidden=false;plAcciones(g,vPlugins)}}
(()=>{
 const icono='<svg viewBox="0 0 48 48" width="28" height="28" style="fill:none;stroke:none"><circle cx="24" cy="24" r="23" fill="#0b0a0e" stroke="rgba(255,255,255,.35)"/><circle cx="24" cy="24" r="14.3" fill="none" stroke="rgba(255,255,255,.18)"/><circle cx="24" cy="24" r="9" fill="#8f8bff"/><path d="M24 19v10M19 24h10" stroke="#14101c" stroke-width="3" stroke-linecap="round"/></svg>';
 function poner(){
  const riel=document.querySelector('#rail');
  if(!riel||riel.querySelector('#rb-plugins'))return;
  const b=document.createElement('button');b.id='rb-plugins';b.className='rb';b.title='Plugins y temas';b.setAttribute('aria-label','Plugins y temas');
  b.dataset.l='Plugins';b.dataset.go='#/plugins';b.innerHTML=icono;
  const ajustes=riel.querySelector('[data-go="#/settings"]');
  ajustes?ajustes.after(b):riel.append(b);
  if(location.hash.startsWith('#/plugins'))rail('#/plugins');
 }
 poner();plTema();
 const riel=document.querySelector('#rail');
 if(riel)new MutationObserver(poner).observe(riel,{childList:true});
 if(location.hash.startsWith('#/plugins'))vPlugins();
})();

/* Reanudar: guarda en disco lo que suena y ofrece seguir al volver a abrir. */
(()=>{
 const url='/_local/api/resume';
 let bar=null;
 const quitar=()=>{const b=bar;if(!b)return;bar=null;b.classList.add('chau');setTimeout(()=>b.remove(),320)};
 setInterval(()=>{try{
  const a=A();if(!S.cur||S.jam||a.paused||a.currentTime<1||S.queue.some(t=>t.cd))return;
  quitar();
  const q=S.order.map(i=>S.queue[i]).filter(Boolean),p=Math.max(0,S.order.indexOf(S.idx)),from=Math.max(0,p-50);
  fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({q:q.slice(from,from+300),idx:p-from,pos:a.currentTime})}).catch(()=>{});
 }catch(e){}},3000);
 fetch(url).then(r=>r.json()).then(d=>{
  const t=d.q&&d.q[d.idx];if(!t)return;
  if(!document.getElementById('rsm-css'))document.head.insertAdjacentHTML('beforeend',`<style id="rsm-css">
#rsm{position:fixed;left:50%;translate:-50% 0;bottom:calc(var(--bar) + var(--tabs) + 24px);z-index:49;box-sizing:border-box;display:flex;gap:20px;width:460px;max-width:calc(100vw - 32px);padding:21px;color:var(--tx);animation:rsm-pop .45s cubic-bezier(.34,1.56,.64,1) both}
#rsm .fondo{position:absolute;inset:0;width:100%;height:100%;overflow:visible;z-index:-1;pointer-events:none;filter:drop-shadow(0 8px 16px rgba(0,0,0,.35))}
#rsm .fondo path{fill:color-mix(in srgb,rgb(var(--acc)) 16%,var(--s2));stroke:color-mix(in srgb,rgb(var(--acc)) 30%,transparent);transition:fill .25s,stroke .25s}
#rsm img{flex:none;align-self:center;width:128px;height:128px;border-radius:6px;object-fit:cover;background:var(--ph)}
#rsm .col{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:center}
#rsm .sub.kick{margin:0 0 8px;font-size:11px;letter-spacing:.2em;white-space:nowrap}
#rsm b,#rsm .art{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#rsm b{font-size:19px;font-weight:800;letter-spacing:-.02em;line-height:1.3}
#rsm .art{font-size:14px;color:var(--mu);line-height:1.4}
#rsm .pie{display:grid;grid-template-columns:1fr auto;column-gap:20px;align-items:center;margin-top:18px}
#rsm .raya{grid-area:1/1;height:4px;border-radius:9px;background:linear-gradient(90deg,rgb(var(--acc)) var(--p),rgba(var(--fg),.14) 0)}
#rsm .btn{grid-area:1/2}
#rsm .pos{grid-area:2/1;margin-top:-12px;font-size:12px;color:var(--mu);font-variant-numeric:tabular-nums}
#rsm .x{position:absolute;top:-12px;right:-12px;width:32px;height:32px;padding:0;border:0;border-radius:50%;background:none;color:var(--tx);font:inherit;cursor:pointer}
#rsm .x:hover{background:rgba(var(--fg),.12)}
@media (max-width:420px){#rsm{gap:14px;padding:16px}#rsm img{width:88px;height:88px}#rsm .pos,#rsm .raya{display:none}}
#rsm.chau{animation:rsm-chau .3s cubic-bezier(.36,0,.66,-.56) forwards;pointer-events:none}
@keyframes rsm-chau{to{opacity:0;transform:translateY(28px) scale(.9)}}
@keyframes rsm-pop{from{opacity:0;transform:translateY(12px) scale(.94)}}
@media (prefers-reduced-motion:reduce){#rsm,#rsm.chau{animation:none}}</style>`);
  bar=document.createElement('div');bar.id='rsm';bar.setAttribute('role','status');
  const el=(n,c,x)=>{const e=document.createElement(n);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
  const img=el('img'),col=el('div','col'),pie=el('div','pie'),pos=el('div','pos'),raya=el('div','raya'),tit=el('b','',t.title),art=el('span','art',t.artist),si=el('button','',null),no=el('button');
  const m=Math.floor(d.pos/60),s=String(Math.floor(d.pos%60)).padStart(2,'0');
  img.alt='';img.onerror=()=>img.removeAttribute('src');img.src=covf(t.album_id,240);
  tit.title=t.title;tit.translate=art.translate=false;
  si.textContent='Reanudar';
  const dur=+t.dur||0,reloj=x=>`${Math.floor(x/60)}:${String(Math.floor(x%60)).padStart(2,'0')}`;
  raya.style.setProperty('--p',(dur?Math.min(100,d.pos/dur*100):0)+'%');raya.hidden=!dur;
  pos.textContent=`${m}:${s}`+(dur?` / ${reloj(dur)}`:'');pie.append(raya,si,pos);no.textContent='✕';no.setAttribute('aria-label','Descartar');
  si.className='btn pri';no.className='x';
  si.onclick=()=>{S.queue=d.q;S.order=d.q.map((_,i)=>i);S.idx=d.idx;d.q.forEach(x=>S.tcache.set(x.id,x));quitar();playIdx(d.idx,d.pos)};
  no.onclick=quitar;
  col.append(el('span','sub kick','Estabas escuchando'),tit,art,pie);bar.append(img,col,no);
  /* una sola silueta: tarjeta y círculo de cierre unidos con dos curvas cóncavas */
  const NS='http://www.w3.org/2000/svg',svg=document.createElementNS(NS,'svg'),path=document.createElementNS(NS,'path');
  svg.setAttribute('class','fondo');svg.setAttribute('aria-hidden','true');svg.append(path);bar.prepend(svg);
  document.body.append(bar);
  const card=bar,dibujar=()=>{const W=card.offsetWidth,H=card.offsetHeight;
   path.setAttribute('d',`M20 0H${W-29.4}A12 12 0 0 0 ${W-19.24} -5.6A18 18 0 1 1 ${W+5.6} 19.24A12 12 0 0 0 ${W} 29.4V${H-20}A20 20 0 0 1 ${W-20} ${H}H20A20 20 0 0 1 0 ${H-20}V20A20 20 0 0 1 20 0Z`)};
  new ResizeObserver(dibujar).observe(card);dibujar();
  /* el color sale de la carátula, como en la página del álbum */
  dominant(covf(t.album_id,240)).then(c=>{if(c)card.style.setProperty('--acc',c.join(','))});
 }).catch(()=>{});
})();
/* archivos locales: un corte nunca es «conexión inestable», así que no se baja la calidad solo */
downshift=()=>{};
