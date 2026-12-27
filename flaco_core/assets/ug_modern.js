/* _FLACo!: tags, musica misteriosa y aportes (se inyecta en modern.html desde ug_ui.py, antes de buildRail) */
/* aterrizaje: llegas desde la grieta de FLACo! (?caida=1) */
(function(){const h=document.documentElement;if(!/[?&]caida=1/.test(location.search))return;history.replaceState(null,'',location.pathname+location.hash);
 const a=document.getElementById('app');if(!a){h.classList.remove('ug-pre');return}a.classList.add('ug-land');h.classList.remove('ug-pre');setTimeout(()=>a.classList.remove('ug-land'),1500)})();
/* ======================= _FLACo!: tags, música misteriosa y aportes ======================= */
{const _ug={tag:'M3 12V4h8l10 10-8 8zM7.5 7.5h.01',ghost:'M5 21V10a7 7 0 0114 0v11l-3-2-2 2-2-2-2 2-2-2zM9.5 10h.01M14.5 10h.01',gift:'M4 11h16v10H4zM3 7h18v4H3zM12 7v14M12 7C9 2 5 4 8 7M12 7c3-5 7-3 4 0'};for(const k in _ug)if(!IC[k])IC[k]=_ug[k]}
const ugB=n=>n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(1)+' MB':Math.max(1,Math.round(n/1024))+' KB';
const UG_EXT={audio:['.flac','.mp3','.m4a','.aac','.ogg','.opus','.wav','.aif','.aiff','.wv','.ape','.wma'],img:['.jpg','.jpeg','.png','.webp'],lyr:['.lrc','.txt','.ttml']};
const ugType=n=>{const e=(String(n).match(/\.[^.]+$/)||[''])[0].toLowerCase();return UG_EXT.audio.includes(e)?'audio':UG_EXT.img.includes(e)?'img':UG_EXT.lyr.includes(e)?'lyr':''};
const UGA={kind:'album',files:[],busy:false};
async function ugRoute(h,p){
 if(p[1]==='misterio'){rail('#/misterio');await vMisterio();return true}
 if(p[1]==='tags'){rail('#/tags');await vTags();return true}
 if(p[1]==='tag'){rail('#/tags');await vTag(decodeURIComponent(p.slice(2).join('/')));return true}
 if(p[1]==='aportar'){if(!S.me){needLogin();return true}rail('#/aportar');await vAportar();return true}
 return false}
async function vMisterio(){const d=await api('/api/ug/misterio');
 if(!d.tracks.length){S.view={kind:'misterio',tracks:[]};accentFrom('');setView(`<h1 class="h" style="font-size:52px">Música misteriosa</h1><div class="empty">Todavía no hay nada acá.<br><button class="btn pri" data-go="#/aportar">Aportar algo</button></div>`);return}
 trackListView({kind:'misterio',title:'Música misteriosa',label:'No se sabe de dónde sale',tracks:d.tracks,cover:d.tracks[0].album_id,
  extra:`<button class="btn pri" data-ugact="surprise">${ic('shuffle')} Sorprendeme</button>`})}
async function vTags(){const d=await api('/api/ug/tags');S.view={kind:'tags',tracks:[]};accentFrom('');
 const mx=Math.max(1,...d.tags.map(t=>t.n));
 setView(`<h1 class="h" style="font-size:52px">Tags</h1><p class="sub">Lo que la gente le puso a cada tema. Acá importa el contenido, no el formato.</p>
 ${d.tags.length?`<div class="ugcloud">${d.tags.map(t=>`<button class="chip ugtag" style="font-size:${(13+Math.round(t.n/mx*7))}px" data-go="#/tag/${encodeURIComponent(t.tag)}">#${esc(t.tag)} <small>${t.n}</small></button>`).join('')}</div>`:`<div class="empty">Todavía nadie etiquetó nada.<br>Abrí el menú ⋯ de un tema y elegí «Etiquetas…».</div>`}`)}
async function vTag(name){const d=await api('/api/ug/tag/'+encodeURIComponent(name));
 trackListView({kind:'tag',id:d.tag,title:'#'+d.tag,label:'Tag',tracks:d.tracks,cover:d.tracks[0]&&d.tracks[0].album_id})}
async function ugTagDialog(t){if(!S.me){needLogin();return}
 const m=$('#modal');let d;
 const load=async()=>{try{d=await api('/api/ug/track/'+t.id+'/tags')}catch(e){toast('No se pudieron cargar los tags');return false}return true};
 if(!await load())return;
 const draw=()=>{m.innerHTML=`<div class="mb"><h3>Tags · ${esc(t.title)}</h3><div class="ugcloud" style="margin:6px 0 12px">${d.tags.length?d.tags.map(x=>`<span class="chip ugtag${x.mine?' on':''}" data-tg="${esc(x.tag)}" data-mine="${x.mine?1:0}" title="${x.mine?'Tocá para sacar el tuyo':'Tocá para sumarte'}">#${esc(x.tag)} <small>${x.n}</small></span><a class="ugg" data-tgo="${esc(x.tag)}" title="Ver todos los temas con este tag">↗</a>`).join(''):'<span class="sub">Todavía no tiene tags.</span>'}</div><input id="ugti" placeholder="Agregar un tag y Enter" maxlength="32"><div class="mr"><button class="btn pri" data-m="1">Listo</button></div></div>`;
  const i=$('#ugti');i.onkeydown=e=>{if(e.key==='Enter'){const v=i.value.trim();if(v)set({add:[v]})}else if(e.key==='Escape'){oc(m,false);m.onclick=null}}};
 const set=async b=>{try{await post('/api/ug/track/'+t.id+'/tags',b);await load();draw();$('#ugti').focus()}catch(e){toast(e.msg||'No se pudo guardar')}};
 oc(m,true);draw();$('#ugti').focus();
 m.onclick=e=>{const c=e.target.closest('[data-tg]'),o=e.target.closest('[data-tgo]');
  if(c){set(c.dataset.mine==='1'?{remove:[c.dataset.tg]}:{add:[c.dataset.tg]});return}
  if(o){oc(m,false);m.onclick=null;location.hash='#/tag/'+encodeURIComponent(o.dataset.tgo);return}
  if(e.target.closest('[data-m]')||e.target===m){oc(m,false);m.onclick=null}}}
const ugPill=s=>({uploading:['subiendo','warn'],pending:['en revisión','warn'],approved:['publicado','ok'],rejected:['rechazado','bad']}[s]||[s,'']);
function ugMine(items){return items.length?items.map(i=>{const[l,c]=ugPill(i.status);return `<div class="ugit"><div style="min-width:0"><b>${esc(i.kind==='misterio'?'Música misteriosa':i.artist+(i.album?' — '+i.album:''))}</b><div class="sub">${i.nfiles} archivos · ${ugB(i.size)} · ${{album:'álbum',artist:'artista',misterio:'misteriosa',extra:'contenido extra'}[i.kind]}${i.status==='approved'?' · +'+i.points+' pts':''}${i.reason?' · '+esc(i.reason):''}</div></div><span class="ugp ${c}">${l}</span>${['pending','uploading'].includes(i.status)?`<button class="btn" data-ugcancel="${i.id}">Cancelar</button>`:''}</div>`}).join(''):'<div class="empty">Todavía no aportaste nada.</div>'}
function ugList(){const el=$('#ugl2');if(!el)return;const F=UGA.files;if(!F.length){el.innerHTML='';return}
 const n=t=>F.filter(x=>x.t===t).length,tot=F.reduce((a,x)=>a+x.file.size,0);
 el.innerHTML=`<div class="sub" style="margin:8px 0">${n('audio')} canciones${n('img')?' · '+n('img')+' imágenes':''}${n('lyr')?' · '+n('lyr')+' letras':''} · ${ugB(tot)}</div><div class="ugfl">${F.slice(0,60).map((x,i)=>`<div class="ugfr"><span>${esc(x.path)}</span><small>${ugB(x.file.size)}</small><button class="ibtn" data-ugrm="${i}" aria-label="Quitar">${ic('x')}</button></div>`).join('')}${F.length>60?`<div class="sub">… y ${F.length-60} más</div>`:''}</div>`}
function ugAdd(list){let skip=0;[...list].forEach(f=>{const t=ugType(f.name);if(!t){skip++;return}const path=f.webkitRelativePath||f.name;if(!UGA.files.some(x=>x.path===path&&x.file.size===f.size))UGA.files.push({file:f,path,t})});ugList();if(skip)toast(skip+' archivo(s) ignorados: formato no admitido')}
function ugUp(url,fd,on){return new Promise((res,rej)=>{const x=new XMLHttpRequest();x.open('POST',url);x.upload.onprogress=e=>{if(e.lengthComputable)on(e.loaded/e.total)};
 x.onload=()=>{let j={};try{j=JSON.parse(x.responseText)}catch(e){}if(x.status>=200&&x.status<300)res(j);else{const e=new Error(x.status);e.status=x.status;e.msg=j.error||(x.status===413?'El archivo es demasiado grande para el servidor':'Falló la subida');rej(e)}};
 x.onerror=()=>{const e=new Error('net');e.msg='Se cortó la conexión';rej(e)};x.send(fd)})}
async function ugSend(){if(UGA.busy)return;const k=UGA.kind,g=id=>(($('#'+id)||{}).value||''),artist=g('uga').trim(),album=g('ugb').trim();
 if(k!=='misterio'&&!artist){toast('Falta el artista');return}
 if(k==='album'&&!album){toast('Falta el nombre del álbum');return}
 if(!UGA.files.some(x=>x.t==='audio')){toast('Elegí al menos una canción');return}
 if(!$('#ugtos').checked){toast('Tenés que marcar la casilla de derechos');return}
 UGA.busy=true;const btn=$('#ugsend'),bar=$('#ugbar'),st=$('#ugst');btn.disabled=true;bar.hidden=false;bar.firstElementChild.style.width='0%';let id=0,ok=false;
 try{
  const r=await post('/api/ug/aporte',{kind:k,artist,album,tags:g('ugt'),note:g('ugn'),tos:1,tos_version:'1'});id=r.id;
  const tot=UGA.files.reduce((a,x)=>a+x.file.size,0)||1;let done=0;
  for(let i=0;i<UGA.files.length;i++){const x=UGA.files[i];st.textContent='Subiendo '+(i+1)+'/'+UGA.files.length+': '+x.file.name;
   const fd=new FormData();fd.append('path',x.path);fd.append('file',x.file,x.file.name);
   await ugUp('/api/ug/aporte/'+id+'/file',fd,fr=>{bar.firstElementChild.style.width=((done+fr*x.file.size)/tot*100).toFixed(1)+'%'});done+=x.file.size}
  await post('/api/ug/aporte/'+id+'/send');ok=true;
 }catch(e){st.textContent='';if(id)post('/api/ug/aporte/'+id+'/cancel').catch(()=>{});toast(e.msg||'No se pudo enviar el aporte');btn.disabled=false;bar.hidden=true}
 UGA.busy=false;if(ok){toast('¡Aporte enviado! Un admin lo va a revisar');UGA.files=[];vAportar()}}
async function vAportar(){const d=await api('/api/ug/aportes');S.view={kind:'aportar',tracks:[]};accentFrom('');UGA.files=[];
 setView(`<h1 class="h" style="font-size:52px">Aportar</h1><p class="sub">Subí álbumes o artistas completos, contenido extra o música misteriosa. Acá no importa tanto el formato: importa el contenido. Un admin lo revisa antes de publicarlo.</p>
 <div class="panel2 ugf" id="ugf" data-k="${UGA.kind}">
  <div class="ugseg">${[['album','Álbum'],['artist','Artista'],['extra','Extra'],['misterio','Misteriosa']].map(([k,l])=>`<button class="btn${UGA.kind===k?' pri':''}" data-ugk="${k}">${l}</button>`).join('')}</div>
  <p class="sub ugh ugh-album">Una carpeta de álbum (o varios archivos sueltos). Se respetan subcarpetas tipo «Disco 1».</p>
  <p class="sub ugh ugh-artist">Elegí la carpeta del artista: cada subcarpeta adentro se publica como un álbum.</p>
  <p class="sub ugh ugh-extra">Contenido extra de un artista (demos, tomas, canciones sueltas, fotos). Escribí el artista y elegí la carpeta: cada subcarpeta se publica como un álbum o demo, los audios sueltos como canciones individuales (podés escribir <code>[cassette]</code>, <code>[reel]</code>, <code>[cd]</code>… en el nombre del archivo para elegir el soporte) y las imágenes como fotos del artista.</p>
  <p class="sub ugh ugh-misterio">Sin artista ni álbum: se publica en «Música misteriosa» sin decir de dónde salió.</p>
  <label class="ugl ug-a">Artista<input id="uga" type="text" maxlength="80" placeholder="Nombre del artista"></label>
  <label class="ugl ug-b">Álbum<input id="ugb" type="text" maxlength="80" placeholder="Nombre del álbum"></label>
  <label class="ugl">Tags (separados por coma)<input id="ugt" type="text" maxlength="200" placeholder="ej: lofi, raro, en vivo"></label>
  <label class="ugl">Nota para el admin (opcional)<textarea id="ugn" maxlength="600" rows="2"></textarea></label>
  <div class="ugpick"><button class="btn" data-ugact="pickf">Elegir archivos</button><button class="btn" data-ugact="pickd">Elegir carpeta</button><input type="file" id="ugfi" multiple hidden><input type="file" id="ugdi" webkitdirectory hidden></div>
  <div id="ugl2"></div>
  <label class="ugchk"><input type="checkbox" id="ugtos"> Tengo derecho a compartir esto y acepto que un admin lo revise y pueda rechazarlo o borrarlo.</label>
  <div class="ugbar" id="ugbar" hidden><i></i></div><div class="sub" id="ugst"></div>
  <button class="btn pri" data-ugact="send" id="ugsend">Enviar aporte</button>
 </div>
 <h3 style="margin:26px 0 10px">Tus aportes</h3><div id="ugmine">${ugMine(d.items)}</div>`);
 $('#ugfi').onchange=e=>{ugAdd(e.target.files);e.target.value=''};$('#ugdi').onchange=e=>{ugAdd(e.target.files);e.target.value=''}}
document.addEventListener('click',e=>{const T=e.target;let el;
 if(el=T.closest('[data-ugk]')){UGA.kind=el.dataset.ugk;const f=$('#ugf');if(f){f.dataset.k=UGA.kind;$$('[data-ugk]',f).forEach(b=>b.classList.toggle('pri',b.dataset.ugk===UGA.kind))}return}
 if(el=T.closest('[data-ugact]')){const a=el.dataset.ugact;
  if(a==='pickf'){const i=$('#ugfi');if(i)i.click()}else if(a==='pickd'){const i=$('#ugdi');if(i)i.click()}else if(a==='send')ugSend();
  else if(a==='surprise'){const t=S.view.tracks;if(t&&t.length){S.shuffle=true;store.set('shuffle',true);ui.ctl();setQueue(t,Math.random()*t.length|0)}}return}
 if(el=T.closest('[data-ugrm]')){UGA.files.splice(+el.dataset.ugrm,1);ugList();return}
 if(el=T.closest('[data-ugcancel]')){confirm2('¿Cancelar este aporte? Se borran los archivos subidos.',{ok:'Sí, cancelar',no:'No',danger:1}).then(ok=>{if(ok)post('/api/ug/aporte/'+el.dataset.ugcancel+'/cancel').then(()=>{toast('Aporte cancelado');vAportar()}).catch(x=>toast(x.msg||'No se pudo cancelar'))});return}
});
/* ======================= _FLACo!: bienvenida (primera vez) y «traer mis preferencias de FLACo!» ======================= */
const UGI={uid:null,busy:false};
function ugIntroHtml(info,full){
 const g=info.groups||[];
 const about=full?`<p style="margin:0 0 10px"><b>_FLACo!</b> es el sótano de FLACo!: otro servidor, con su propia biblioteca. Comparte tu usuario y tu clave, pero <b>no tus datos</b>: lo que hagas acá (me gusta, playlists, tags, aportes) se queda acá y no vuelve a FLACo!.</p>
  <ul class="ugiul"><li>Tema <b>abismo</b> fijo: negro puro.</li><li><b>Aportar</b>: subí álbumes o artistas completos; un admin los revisa.</li><li><b>Música misteriosa</b>: temas de los que no se sabe de dónde salen.</li><li><b>Tags</b>: etiquetá los temas y navegá por etiquetas. Acá importa el contenido, no el formato.</li></ul>`:'';
 const prefs=g.length?`<h4 class="ugih">¿Traer tus preferencias de FLACo!?</h4><p class="sub" style="margin:0 0 8px">Se <b>copian</b> a esta cuenta (tu FLACo! queda igual) y pisan lo que tengas acá. El tema no se trae: acá es siempre abismo.</p>
  <div class="ugpk">${g.map(x=>`<label class="ugchk"><input type="checkbox" data-ugpg="${esc(x.id)}" checked><span><b>${esc(x.label)}</b> <small>${x.n}</small><br><small>${esc(x.desc)}</small></span></label>`).join('')}</div>`
  :(info.parent?`<p class="sub">No encontré preferencias guardadas en tu cuenta de FLACo!.</p>`:`<p class="sub">No pude leer tu cuenta de FLACo!, así que no hay preferencias para traer.</p>`);
 return `<div class="mb ugi"><h3>${full?'Bienvenido a _FLACo!':'Traer preferencias de FLACo!'}</h3>${about}${prefs}
  <div class="mr">${g.length?`<button class="btn" data-ugp="no">${full?'Ahora no':'Cancelar'}</button><button class="btn pri" data-ugp="go">Traer lo marcado</button>`:`<button class="btn pri" data-ugp="no">Entendido</button>`}</div>${full&&g.length?'<p class="sub" style="margin:10px 0 0">Si ahora no, lo encontrás después en Ajustes → «Preferencias de FLACo!».</p>':''}</div>`}
function ugIntroOpen(info,full){
 const m=$('#modal');if(!m)return;
 m.innerHTML=ugIntroHtml(info,full);m.classList.add('open');
 const close=()=>{m.classList.remove('open');m.onclick=null};
 m.onclick=async e=>{const b=e.target.closest('[data-ugp]');
  if(b&&b.dataset.ugp==='go'){if(UGI.busy)return;const ids=[...m.querySelectorAll('[data-ugpg]')].filter(i=>i.checked).map(i=>i.dataset.ugpg);
   if(!ids.length){toast('Marcá al menos una');return}
   UGI.busy=true;b.disabled=true;
   try{const j=await post('/api/ug/prefs/import',{groups:ids});await refreshMe();close();toast(j.n?'Listo: preferencias de FLACo! traídas':'No había nada para traer');route()}
   catch(x){toast(x.msg||'No se pudo traer');b.disabled=false}
   UGI.busy=false;return}
  if((b&&b.dataset.ugp==='no')||e.target===m)close()}}
async function ugIntroCheck(){
 if(!S.me||UGI.uid===S.me.id)return;UGI.uid=S.me.id;
 let info;try{info=await api('/api/ug/intro')}catch(e){UGI.uid=null;return}
 if(!info.show)return;
 const go=(n)=>{const m=$('#modal');if(m&&m.classList.contains('open')&&n<8){setTimeout(()=>go(n+1),3000);return}
  post('/api/ug/intro/seen').catch(()=>{});ugIntroOpen(info,true)};
 const land=document.getElementById('app');setTimeout(()=>go(0),land&&land.classList.contains('ug-land')?1800:600)}
function ugPrefsRow(){return setRow('Preferencias de FLACo!','Traé la barra del reproductor, la apariencia y demás ajustes de tu cuenta de FLACo!',`<button class="btn" data-ugp="prefs">Traer…</button>`)
 +setRow('Qué es _FLACo!','La bienvenida, otra vez',`<button class="btn" data-ugp="intro">Ver</button>`)}
document.addEventListener('click',async e=>{const el=e.target.closest('[data-ugp="prefs"],[data-ugp="intro"]');if(!el)return;
 try{const info=await api('/api/ug/intro');ugIntroOpen(info,el.dataset.ugp==='intro')}catch(x){toast('No se pudo cargar')}});

/* ======================= _FLACo!: marcas de álbum (demo / sin publicar / lost media …) ======================= */
const UG_CATS={demo:'Demo',unreleased:'Sin publicar',lostmedia:'Lost media',bootleg:'Bootleg',outtake:'Descarte'};/* mismo orden y claves que UG_CATS de ug.py */
const ugCatName=c=>UG_CATS[c]||'';
const ugChip=c=>c&&UG_CATS[c]?`<span class="chip ugchip">${esc(UG_CATS[c])}</span>`:'';
function ugDisco(al){const reg=al.filter(a=>!a.mark),ex=al.filter(a=>a.mark&&UG_CATS[a.mark]);
 let h=reg.length||!ex.length?discoHtml(reg):'';
 if(ex.length){const cs=Object.keys(UG_CATS).filter(c=>ex.some(a=>a.mark===c));
  h+=`<section class="ugx"><div class="ugxh"><h2 class="s">Demos y rarezas</h2><span class="sub">${ex.length} ${ex.length===1?'álbum':'álbumes'} · están en la misma carpeta, solo se muestran aparte</span></div>`+
   cs.map(c=>`<div class="ugxc">${esc(UG_CATS[c])}</div><div class="grid">${ex.filter(a=>a.mark===c).map(albumCard).join('')}</div>`).join('')+`</section>`}
 return h}
const ugMarkBtn=id=>`<button class="btn" data-ugmark="${id}">Marcar como…</button>`;
document.addEventListener('click',e=>{const b=e.target.closest('[data-ugmark]');if(!b)return;e.stopPropagation();const id=+b.dataset.ugmark,r=b.getBoundingClientRect();
 api('/api/album/'+id).then(d=>{const cur=d.album.mark||'',items=Object.keys(UG_CATS).map(c=>({label:UG_CATS[c]+(cur===c?'  ✓':''),icon:'tag',fn:()=>ugSetMark(id,cur===c?'':c)}));
  if(cur)items.push({sep:1},{label:'Quitar la marca',icon:'x',fn:()=>ugSetMark(id,'')});menu(items,r.left,r.bottom+4)}).catch(x=>toast(emsg(x)||'No se pudo leer el álbum'))},true);
async function ugSetMark(id,cat){try{await post('/api/admin/ug/album/'+id+'/mark',{cat});toast(cat?'Marcado como «'+UG_CATS[cat]+'»':'Marca quitada');route()}catch(e){toast(emsg(e)||'No se pudo marcar')}}
