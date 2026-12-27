/* ======================= Contenido extra 4.0: subir desde la web (canciones, álbumes, fotos, videos, menús de DVD, PDF) ======================= */
const XUP={poll:0,run:null};
const xupEnc=encodeURIComponent;
const xupMb=n=>n>=1073741824?(n/1073741824).toFixed(1)+' GB':n>=10485760?Math.round(n/1048576)+' MB':n>=1048576?(n/1048576).toFixed(1)+' MB':Math.max(1,Math.round(n/1024))+' KB';
const xupNat=(a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true,sensitivity:'base'});
const xupPause=()=>{try{if(S.cur&&!A().paused)toggle()}catch(e){}};
const xupSrc=(id,k,f)=>`/api/ug/extra/${id}/file/${k}/${f.split('/').map(xupEnc).join('/')}`;
const XT=[
 {k:'song',n:'Canciones sueltas',d:'Cada una en su soporte: cassette, reel, CD…',g:'♪'},
 {k:'album',n:'Álbum o demo',d:'Varios temas con su portada',g:'◉'},
 {k:'video',n:'Videos',d:'Videoclips, en vivo, entrevistas, documentales',g:'▶'},
 {k:'dvd',n:'Menú de DVD',d:'Un DVD navegable: fondo, música y títulos',g:'⦿'},
 {k:'dvdimp',n:'Importar un DVD ripeado',d:'La carpeta VIDEO_TS o un .iso: con sus menús, botones y capítulos',g:'⦿'},
 {k:'photo',n:'Fotos',d:'Del artista, de la banda, escaneos',g:'▣'},
 {k:'doc',n:'Documentos PDF',d:'Revistas, programas, letras, cuadernillos',g:'☰'}];
const XACC={song:'audio/*,.flac,.ape,.wv,.opus,.aif,.aiff',album:'audio/*,.flac,.ape,.wv,.opus,.lrc',photo:'image/*',video:'video/*,.mkv,.vob,.avi,.mpg,.mpeg,.ts,.m2ts,.wmv,.flv,.3gp,.ogv',doc:'application/pdf,.pdf'};

/* ---------------------------------------------------------------- secciones de la pestaña */
function xupBar(){return `<div class="xupbar"><button class="btn pri" data-xup="add">+ Agregar contenido extra</button><button class="btn" data-xup="manage">Administrar</button></div>`}
function xupEmpty(name){return `<div class="xupe"><div class="xupe-g">⦿</div><h3>Todavía no hay contenido extra${name?' de '+esc(name):''}</h3><p>Acá van las demos, los videos, los menús de DVD, las fotos, los PDF y las canciones sueltas en su soporte original. Agregalo desde acá.</p><button class="btn pri" data-xup="add">+ Agregar contenido extra</button></div>`}
function xupSections(m,id){let h='';const v=m.videos||[],dv=m.dvds||[];
 if(v.length)h+=`<h2 class="s">Videos</h2><div class="xvg">${v.map((x,i)=>{const cv=x.conv;
  const th=cv?`<div class="xvc"><b>${cv.state==='error'?'Falló la conversión':cv.state==='queued'?'En cola para convertir…':'Convirtiendo… '+Math.round(cv.pct)+'%'}</b>${cv.state==='error'?`<small>${esc(cv.msg)}</small>`:''}</div>`:`<video muted preload="metadata" playsinline tabindex="-1" src="${xupSrc(id,'video',x.f)}#t=0.8"></video><i class="xvp">▶</i>`;
  return `<div class="xvd${cv?' off':''}" ${cv?'':`role="button" tabindex="0" data-xv="${i}"`} aria-label="${esc(x.title)}"><div class="xvth">${th}</div><b>${esc(x.title)}</b><span>${esc((m.cats||{})[x.cat]||'Video')}${x.size?' · '+xupMb(x.size):''}</span></div>`}).join('')}</div>`;
 if(dv.length)h+=`<h2 class="s">Menús de DVD</h2><div class="xdg">${dv.map((x,i)=>x.imp?`<div class="xdc off" aria-label="${esc(x.title)}"><span class="xdcv"><em>DVD VIDEO</em><b>${esc(x.title)}</b></span><small class="${x.imp.state==='error'?'xer':''}">${x.imp.state==='error'?esc(x.imp.stage):'Importando… '+Math.round(x.imp.pct||0)+' %<br>'+esc(x.imp.stage)}</small></div>`:`<button class="xdc" data-xd="${i}" aria-label="${esc(x.title)}"><span class="xdcv"${x.bg&&!x.bgv?` style="background-image:url('${xupSrc(id,'dvd',x.slug+'/'+x.bg)}')"`:''}><em>DVD VIDEO</em><b>${esc(x.title)}</b></span><small>${x.ext&&!x.items.length?'Desde tu disco':x.items.length+' título'+(x.items.length===1?'':'s')}${x.year?' · '+esc(x.year):''}</small></button>`).join('')}</div>`;
 return h}
function xupDocs(m,id){const d=m.docs||[];if(!d.length)return '';
 return `<h2 class="s">Documentos</h2><div class="xdl">${d.map(x=>`<a class="xdoc" target="_blank" rel="noopener" href="${xupSrc(id,'doc',x.f)}"><i>PDF</i><b>${esc(x.title)}</b><span>${xupMb(x.size)}</span></a>`).join('')}</div>`}
/* mientras algo se convierte, la pestaña se refresca sola */
function xupPoll(id,m){clearTimeout(XUP.poll);const busy=[...(m.videos||[]),...(m.dvds||[]).flatMap(x=>x.items)].some(x=>x.conv&&x.conv.state!=='error')||(m.dvds||[]).some(x=>x.imp&&x.imp.state!=='error');
 if(busy&&!XUP.run)XUP.poll=setTimeout(()=>{if($('#ugxb')&&!document.querySelector('.xv,.xd')&&!XUP.run)ugXRender(id)},4000)}

/* ---------------------------------------------------------------- reproductor de video */
function xvOpen(src,title){xupPause();const el=document.createElement('div');el.className='xv';el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label',title);
 el.innerHTML=`<div class="xvt"><b>${esc(title)}</b><button class="xmcl" data-xvx aria-label="Cerrar">×</button></div><video controls autoplay playsinline src="${src}"></video>`;
 document.body.appendChild(el);const v=el.querySelector('video');
 const close=()=>{try{v.pause()}catch(e){}el.remove();document.removeEventListener('keydown',kd,true)};
 const kd=e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close()}};document.addEventListener('keydown',kd,true);
 el.onclick=e=>{if(e.target.closest('[data-xvx]')||e.target===el)close()};v.onerror=()=>toast('Este video no se puede reproducir en el navegador')}

/* ---------------------------------------------------------------- menú de DVD (simple, y el original de un DVD importado) */
function xdOpen(dv,id){xupPause();
 const base=f=>xupSrc(id,'dvd',dv.slug+'/'+f),all=dv.items.filter(i=>!i.conv),mains=all.filter(i=>i.kind==='main'),extras=all.filter(i=>i.kind!=='main'),withCh=all.filter(i=>(i.ch||[]).length>1);
 const el=document.createElement('div');el.className='xd';el.tabIndex=-1;el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label','Menú de DVD: '+dv.title);
 const aud=dv.audio?new Audio(base('menu_audio.bin')):null;if(aud){aud.loop=true;aud.volume=.85}
 const bg=dv.bg?(dv.bgv?`<video class="xdbg" src="${base(dv.bg)}" autoplay loop muted playsinline></video>`:`<div class="xdbg" style="background-image:url('${base(dv.bg)}')"></div>`):'<div class="xdbg dflt"></div>';
 const M=dv.menus&&dv.menus.list&&dv.menus.list[dv.menus.start]?dv.menus:null;
 let omode=!!M,mid=M?M.start:'',stack=[],bsel=0,screen='main',sel=0,q=null,qi=0,vid=null;
 /* ---- menú simple: Reproducir todo / Títulos / Capítulos / Extras */
 const menu=()=>{const bk={t:'‹ Menú principal',fn:()=>go('main')};
  if(screen==='titles'||screen==='extras'){const L=screen==='titles'?mains:extras;return L.map(i=>({t:i.title,fn:()=>play([i],0)})).concat([bk])}
  if(screen==='chapters'){const multi=withCh.length>1;return withCh.flatMap(it=>it.ch.map(c=>({t:(multi?it.title+' · ':'')+c.n,fn:()=>play([it],0,c.t)}))).concat([bk])}
  const m=[];if(all.length)m.push({t:all.length>1?'Reproducir todo':'Reproducir',fn:()=>play(all,0)});if(mains.length>1||(mains.length&&extras.length))m.push({t:'Títulos',fn:()=>go('titles')});
  if(withCh.length)m.push({t:'Capítulos',fn:()=>go('chapters')});if(extras.length)m.push({t:'Extras',fn:()=>go('extras')});
  if(!m.length)m.push({t:'Este DVD todavía no tiene títulos',fn:()=>{}});return m};
 const draw=()=>{const M2=menu();sel=Math.max(0,Math.min(sel,M2.length-1));
  el.innerHTML=bg+`<div class="xdsh"></div><button class="xmcl xdx" data-xdx aria-label="Cerrar">×</button>${M?'<button class="xdm xds" data-xdorig>Menú original</button>':''}<div class="xdmw"><div class="xdt"><b>${esc(dv.title)}</b>${dv.year?`<small>${esc(dv.year)}</small>`:''}${screen!=='main'?`<em>${screen==='titles'?'Títulos':screen==='extras'?'Extras':'Capítulos'}</em>`:''}</div>
  <div class="xdmn" role="menu">${M2.map((b,i)=>`<button role="menuitem" class="xdb${i===sel?' on':''}" data-xdi="${i}"><i>▶</i><span>${esc(b.t)}</span></button>`).join('')}</div>${dv.note&&screen==='main'?`<p class="xdn">${esc(dv.note)}</p>`:''}</div>`;
  if(aud&&aud.paused)aud.play().catch(()=>{})};
 const go=s=>{screen=s;sel=0;draw()};
 /* ---- menú original del disco: video de fondo + gráficos de los botones + zonas de clic */
 const cur=()=>M.list[mid];
 const pre=()=>Object.values(M.list).forEach(m=>[m.normal].concat(m.buttons.flatMap(b=>[b.sel,b.act])).forEach(u=>{const i=new Image();i.src=base(u)}));
 const setSel=(n,on)=>{const b=cur().buttons.find(x=>x.n===n);if(!b)return;bsel=n;const sp=$('.xdsp',el);if(sp)sp.src=base(on?b.act:b.sel);$$('.xdob',el).forEach(x=>x.classList.toggle('on',+x.dataset.xob===n))};
 const drawO=()=>{const m=cur();el.innerHTML=`<div class="xdo"><div class="xdst" style="--dar:${m.dar}"><video class="xdov" src="${base(m.video)}" autoplay loop playsinline></video><img class="xdsp" src="${base(m.normal)}" alt=""><div class="xdhb">${m.buttons.map(b=>`<button class="xdob" data-xob="${b.n}" style="left:${b.x*100}%;top:${b.y*100}%;width:${b.w*100}%;height:${b.h*100}%" aria-label="Botón ${b.n}"></button>`).join('')}</div></div></div><button class="xmcl xdx" data-xdx aria-label="Cerrar">×</button><button class="xdm xds" data-xdsimple>Menú simple</button>`;
  const v=$('.xdov',el);if(v)v.play().catch(()=>{v.muted=true;v.play().catch(()=>{})});setSel(m.buttons.some(b=>b.n===bsel)?bsel:(m.start||1))};
 const act=b=>{const a=b.do||{t:'none'};
  if(a.t==='title'){const it=all.find(i=>i.f===a.f);if(!it)return toast('Ese título ya no está en el DVD');const t0=a.ch!=null&&it.ch&&it.ch[a.ch]?it.ch[a.ch].t:0;setSel(b.n,true);setTimeout(()=>play([it],0,t0),160)}
  else if(a.t==='menu'&&M.list[a.id]){stack.push([mid,bsel]);mid=a.id;bsel=0;drawO()}
  else toast('Este botón usa comandos del disco que FLACo! no soporta')};
 const paint=()=>omode?drawO():draw();
 /* ---- reproducir títulos */
 const stop=()=>{if(vid){try{vid.pause()}catch(e){}vid.remove();vid=null}el.classList.remove('pl');q=null};
 const back=()=>{stop();paint()};
 const play=(L,i,t0)=>{q=L;qi=i;if(aud)aud.pause();$$('video.xdov',el).forEach(v=>v.pause());el.classList.add('pl');if(vid)vid.remove();const it=L[i];
  vid=document.createElement('div');vid.className='xdv';vid.innerHTML=`<video controls autoplay playsinline src="${base(it.f)}"></video><div class="xdvt"><button class="xdm" data-xdm>☰ Menú</button><b>${esc(it.title)}</b>${L.length>1?`<small>${i+1} / ${L.length}</small>`:''}</div>`;
  el.appendChild(vid);const v=vid.querySelector('video');if(t0)v.addEventListener('loadedmetadata',()=>{try{v.currentTime=t0}catch(e){}},{once:true});
  v.onended=()=>{if(qi+1<q.length)play(q,qi+1);else back()};v.onerror=()=>{toast('Este título no se puede reproducir en el navegador');back()}};
 const close=()=>{stop();if(aud)aud.pause();el.remove();document.removeEventListener('keydown',kd,true)};
 const kd=e=>{if(!el.isConnected)return;const k=e.key;
  if(el.classList.contains('pl')){if(k==='Escape'||k==='Backspace'&&e.target.tagName!=='INPUT'){e.preventDefault();e.stopPropagation();back()}return}
  if(omode){const m=cur(),b=m.buttons.find(x=>x.n===bsel)||m.buttons[0],mv=d=>{const n=b&&b[d];if(n&&m.buttons.some(x=>x.n===n))setSel(n)};
   if(k==='ArrowUp'){e.preventDefault();mv('up')}else if(k==='ArrowDown'){e.preventDefault();mv('down')}else if(k==='ArrowLeft'){e.preventDefault();mv('left')}else if(k==='ArrowRight'){e.preventDefault();mv('right')}
   else if(k==='Enter'||k===' '){e.preventDefault();e.stopPropagation();if(b)act(b)}
   else if(k==='Escape'||k==='Backspace'){e.preventDefault();e.stopPropagation();if(stack.length){[mid,bsel]=stack.pop();drawO()}else close()}
   return}
  const M2=menu();if(k==='ArrowDown'||k==='ArrowRight'){e.preventDefault();sel=(sel+1)%M2.length;draw()}else if(k==='ArrowUp'||k==='ArrowLeft'){e.preventDefault();sel=(sel-1+M2.length)%M2.length;draw()}
  else if(k==='Enter'||k===' '){e.preventDefault();e.stopPropagation();M2[sel]&&M2[sel].fn()}
  else if(k==='Escape'||k==='Backspace'){e.preventDefault();e.stopPropagation();if(screen!=='main')go('main');else close()}};
 document.addEventListener('keydown',kd,true);
 el.onclick=e=>{const T=e.target;if(T.closest('[data-xdx]'))return close();if(T.closest('[data-xdm]'))return back();
  if(T.closest('[data-xdsimple]')){omode=false;draw();return}if(T.closest('[data-xdorig]')){omode=true;drawO();return}
  let b=T.closest('[data-xob]');if(b){const n=+b.dataset.xob,x=cur().buttons.find(y=>y.n===n);if(x){setSel(n);act(x)}return}
  b=T.closest('[data-xdi]');if(b){sel=+b.dataset.xdi;const M2=menu();M2[sel]&&M2[sel].fn()}};
 el.onmouseover=e=>{if(el.classList.contains('pl'))return;let b=e.target.closest('[data-xob]');if(b){if(+b.dataset.xob!==bsel)setSel(+b.dataset.xob);return}
  b=e.target.closest('[data-xdi]');if(b&&+b.dataset.xdi!==sel){sel=+b.dataset.xdi;$$('.xdb',el).forEach((x,i)=>x.classList.toggle('on',i===sel))}};
 document.body.appendChild(el);paint();if(M)pre();el.focus()}

/* ---------------------------------------------------------------- subir: asistente en 3 pasos (tipo → archivos → progreso) */
const xupList=(F,role)=>(F[role]||[]).map((f,i)=>`<li><span>${esc(f.name)}</span><small>${xupMb(f.size)}</small><button data-xrm="${role}:${i}" aria-label="Quitar">×</button></li>`).join('');
const xupDrop=(role,label,multi,acc,hint)=>`<div class="xdrop" data-xdrop="${role}"><input type="file" hidden ${multi?'multiple':''} accept="${acc}" data-xin="${role}"><b>${label}</b><small>${hint||'Arrastrá acá o tocá para elegir'}</small><ul class="xfl" data-xl="${role}"></ul></div>`;
async function xupWalk(ens){const out=[];const walk=async en=>{if(en.isFile)await new Promise(r=>en.file(f=>{out.push(f);r()},()=>r()));else if(en.isDirectory){const rd=en.createReader();for(;;){const bt=await new Promise(r=>rd.readEntries(r,()=>r([])));if(!bt.length)break;for(const x of bt)await walk(x)}}};for(const en of ens)await walk(en);return out}
function xupAdd(id,name,kind){const m=$('#modal');const F={files:[],cover:[],bg:[],audio:[],src:[]};
 const close=()=>{oc(m,false);m.onclick=null;m.onchange=null;m.ondragover=null;m.ondrop=null};
 const pick=()=>{m.innerHTML=`<div class="mb xupm"><h3>Agregar contenido extra</h3><p class="sub" style="margin:0 0 12px">${name?'Para '+esc(name)+'. ':''}¿Qué querés subir?</p><div class="xtg">${XT.map(t=>`<button class="xto" data-xk="${t.k}"><i>${t.g}</i><b>${esc(t.n)}</b><small>${esc(t.d)}</small></button>`).join('')}</div><div class="mr"><button class="btn" data-xc>Cancelar</button></div></div>`;oc(m,true)};
 const form=k=>{F.files=[];F.cover=[];F.bg=[];F.audio=[];F.src=[];const t=XT.find(x=>x.k===k);let f='';
  if(k==='song')f=`${xupDrop('files','Canciones',1,XACC.song)}<label class="xlb">Soporte (se puede cambiar después)<select id="xmed"><option value="">Automático (archivo digital, o la marca [cassette] del nombre)</option>${UG_MKEYS.map(x=>`<option value="${x}">${esc(ugMName(x))}</option>`).join('')}</select></label>`;
  else if(k==='album')f=`<label class="xlb">Nombre del álbum o demo<input id="xgrp" maxlength="100" placeholder="ej: Demos 1983"></label>${xupDrop('files','Temas del álbum',1,XACC.album,'Se ordenan por nombre (01, 02…)')}${xupDrop('cover','Portada (opcional)',0,'image/*')}`;
  else if(k==='photo')f=xupDrop('files','Fotos',1,XACC.photo);
  else if(k==='doc')f=xupDrop('files','Documentos PDF',1,XACC.doc);
  else if(k==='video')f=`${xupDrop('files','Videos',1,XACC.video,'MP4 y WebM se ven directo; MKV, AVI, MPG, VOB… se convierten a MP4 solos')}<label class="xlb">Tipo<select id="xcat">${Object.entries((UGX.more&&UGX.more.cats)||{other:'Otro'}).map(([a,b])=>`<option value="${a}">${esc(b)}</option>`).join('')}</select></label>`;
  else if(k==='dvd')f=`<label class="xlb">Título del DVD<input id="xgrp" maxlength="100" placeholder="ej: Live in Tokyo (DVD)"></label>${xupDrop('bg','Fondo del menú (imagen o video en bucle)',0,'image/*,video/*','Opcional')}${xupDrop('audio','Música del menú',0,'audio/*','Opcional, suena en bucle')}${xupDrop('files','Títulos (videos)',1,XACC.video,'Se ordenan por nombre')}<label class="xlb">Los títulos que subís son<select id="xtk"><option value="main">La película / el show principal</option><option value="extra">Extras</option></select></label>`;
  else if(k==='dvdimp'&&window.dvdOrigen)f=`<label class="xlb">Título del DVD<input id="xgrp" maxlength="100" placeholder="ej: Live in Tokyo (DVD)"></label><div class="xdrop"><b>¿De dónde lo saco?</b><small id="xsrc">${F.path?esc(F.path):'El disco puesto, una carpeta VIDEO_TS o un .iso de esta PC'}</small><div class="xdadd"><button class="btn" data-xorigen>Elegir origen…</button></div></div><p class="sub" style="margin:0">Se lee directo de ahí, sin subir ni copiar nada. El disco tiene que estar <b>sin cifrar</b>.</p>`;
  else if(k==='dvdimp')f=`<label class="xlb">Título del DVD<input id="xgrp" maxlength="100" placeholder="ej: Live in Tokyo (DVD)"></label><div class="xdrop" data-xdrop="src"><input type="file" hidden webkitdirectory data-xin="srcdir"><input type="file" hidden multiple accept=".iso,.ifo,.vob" data-xin="src"><b>Carpeta VIDEO_TS del disco (o el .iso)</b><small>Arrastrá la carpeta acá, o elegila con los botones</small><div class="xdadd"><button class="btn" data-xpick="srcdir">Elegir carpeta…</button><button class="btn" data-xpick="src">Elegir archivos o .iso…</button></div><ul class="xfl" data-xl="src"></ul></div><p class="sub" style="margin:0">Se leen los títulos, los capítulos y los menús originales con sus botones. El disco tiene que estar <b>sin cifrar</b> (un rip hecho con MakeMKV o DVD Decrypter). Solo se suben los .IFO y .VOB; es mucho archivo (4 a 8 GB), así que puede tardar.</p>`;
  m.innerHTML=`<div class="mb xupm"><h3>${esc(t.n)}</h3><div class="xupf">${f}</div><div class="mr"><button class="btn" data-xb>‹ Atrás</button><button class="btn pri" data-xgo="${k}">${k==='dvdimp'&&window.dvdOrigen?'Importar':'Subir'}</button></div></div>`;oc(m,true)};
 const refresh=()=>$$('[data-xl]',m).forEach(u=>u.innerHTML=xupList(F,u.dataset.xl));
 const add=(role,fl)=>{if(role==='srcdir')role='src';if(role==='src'){const ok=[...fl].filter(f=>f.size>0&&(/^(video_ts|vts_\d\d_\d)\.(ifo|vob)$/i.test(f.name)||/\.iso$/i.test(f.name)));const mp=new Map(F.src.concat(ok).map(f=>[f.name.toLowerCase(),f]));F.src=[...mp.values()].sort(xupNat);refresh();if(!ok.length)toast('No encontré archivos del disco (VIDEO_TS.IFO, VTS_xx_x.VOB o .iso)');return}const multi=!!$(`[data-xin="${role}"]`,m).multiple;let a=[...fl].filter(x=>x.size>0);if(!multi)a=a.slice(0,1);F[role]=multi?F[role].concat(a):a;refresh()};
 m.onclick=e=>{const T=e.target;let b;
  if(T.closest('[data-xc]'))return close();
  if(b=T.closest('[data-xk]'))return form(b.dataset.xk);
  if(T.closest('[data-xb]'))return pick();
  if(b=T.closest('[data-xrm]')){const[r,i]=b.dataset.xrm.split(':');F[r].splice(+i,1);refresh();return}
  if(T.closest('[data-xin]'))return;
  if(T.closest('[data-xorigen]')){window.dvdOrigen().then(p=>{if(p){F.path=p;const s=$('#xsrc',m);if(s)s.textContent=p}});return}
  if(b=T.closest('[data-xpick]')){$(`[data-xin="${b.dataset.xpick}"]`,m).click();return}
  if(b=T.closest('[data-xdrop]')){if(b.dataset.xdrop==='src')return;const i=$('[data-xin]',b);if(i)i.click();return}
  if(b=T.closest('[data-xgo]')){const k=b.dataset.xgo,g=(($('#xgrp')||{}).value||'').trim(),tasks=[];
   let after=null;
   if((k==='album'||k==='dvd'||k==='dvdimp')&&!g)return toast(k==='album'?'Poné el nombre del álbum':'Poné el título del DVD');
   if(k==='dvdimp'&&window.dvdOrigen){if(!F.path)return toast('Elegí de dónde sacar el DVD');
    b.disabled=true;post('/_local/api/dvd/import',{artist:id,group:g,path:F.path}).then(()=>{close();toast('Importando el DVD…');route()}).catch(e=>{b.disabled=false;toast(e.msg||'No se pudo importar')});return}
   if(k==='dvdimp'){const nm=F.src.map(f=>f.name.toLowerCase());if(!nm.includes('video_ts.ifo')&&!nm.some(n=>n.endsWith('.iso')))return toast('Falta VIDEO_TS.IFO: elegí la carpeta VIDEO_TS entera (o el .iso)')}
   else if(!F.files.length&&!(k==='dvd'&&(F.bg.length||F.audio.length)))return toast('Elegí al menos un archivo');
   const fs=F.files.slice().sort(xupNat),qs=(o)=>Object.entries(o).filter(([,v])=>v!==''&&v!=null).map(([a,v])=>a+'='+xupEnc(v)).join('&');
   if(k==='dvdimp'){F.src.forEach(f=>tasks.push({f,q:qs({kind:'dvd',group:g,role:'src',name:f.name})}));after=()=>post('/api/xup/'+id+'/dvdimport',{group:g})}
   else if(k==='song')fs.forEach(f=>tasks.push({f,q:qs({kind:'song',name:f.name,medium:($('#xmed')||{}).value||''})}));
   else if(k==='album'){fs.forEach(f=>tasks.push({f,q:qs({kind:'album',group:g,name:f.name})}));F.cover.forEach(f=>tasks.push({f,q:qs({kind:'album',group:g,role:'cover',name:f.name})}))}
   else if(k==='photo')fs.forEach(f=>tasks.push({f,q:qs({kind:'photo',name:f.name})}));
   else if(k==='doc')fs.forEach(f=>tasks.push({f,q:qs({kind:'doc',name:f.name})}));
   else if(k==='video')fs.forEach(f=>tasks.push({f,q:qs({kind:'video',cat:($('#xcat')||{}).value||'other',name:f.name})}));
   else{F.bg.forEach(f=>tasks.push({f,q:qs({kind:'dvd',group:g,role:'bg',name:f.name})}));F.audio.forEach(f=>tasks.push({f,q:qs({kind:'dvd',group:g,role:'audio',name:f.name})}));
    fs.forEach(f=>tasks.push({f,q:qs({kind:'dvd',group:g,role:'title',tkind:($('#xtk')||{}).value||'main',name:f.name})}))}
   close();xupRun(id,name,tasks,after)}};
 m.onchange=e=>{const i=e.target.closest&&e.target.closest('[data-xin]');if(i){add(i.dataset.xin,i.files);i.value=''}};
 m.ondragover=e=>{if(e.target.closest&&e.target.closest('[data-xdrop]')){e.preventDefault();e.target.closest('[data-xdrop]').classList.add('ov')}};
 m.ondrop=e=>{const z=e.target.closest&&e.target.closest('[data-xdrop]');if(!z)return;e.preventDefault();z.classList.remove('ov');
  if(z.dataset.xdrop==='src'){const ens=[...(e.dataTransfer.items||[])].map(i=>i.webkitGetAsEntry&&i.webkitGetAsEntry()).filter(Boolean);if(ens.length){xupWalk(ens).then(fl=>add('src',fl));return}}
  add(z.dataset.xdrop,e.dataTransfer.files)};
 if(kind)form(kind);else pick()}

async function xupSend(id,file,q,onp,stop){const CH=16<<20;
 for(let tr=0;tr<2;tr++){let off=0,res=null,desync=false;
  while(off<file.size){if(stop())throw new Error('Cancelado');const end=Math.min(off+CH,file.size),done=end>=file.size?'&done=1':'';let ok=false,err=null;
   for(let k=0;k<4&&!ok;k++){try{res=await api(`/api/xup/${id}/chunk?${q}&off=${off}${done}`,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file.slice(off,end)});ok=true}catch(e){err=e;if(e.status===409){desync=true;break}if(e.status&&e.status<500&&e.status!==429)break;await new Promise(r=>setTimeout(r,1200*(k+1)))}}
   if(desync)break;if(!ok)throw err;off=end;onp(off/file.size)}
  if(!desync)return res||{}}
 throw new Error('La subida se desfasó dos veces')}
async function xupRun(id,name,tasks,after){const m=$('#modal');if(!tasks.length)return;XUP.run={stop:false};
 m.innerHTML=`<div class="mb xupm"><h3>Subiendo…</h3><p class="sub" id="xps" style="margin:0 0 10px">0 de ${tasks.length}</p><div class="xpl">${tasks.map((t,i)=>`<div class="xpr" id="xp${i}"><span>${esc(t.f.name)}</span><small>${xupMb(t.f.size)}</small><div class="xpb"><i></i></div></div>`).join('')}</div><div class="mr"><button class="btn" data-xstop>Cancelar</button></div></div>`;oc(m,true);
 m.onclick=e=>{if(e.target.closest('[data-xstop]')){XUP.run.stop=true;e.target.textContent='Cancelando…'}};
 let okn=0,conv=0,scan=0;const bad=[];
 for(let i=0;i<tasks.length;i++){const t=tasks[i],row=$('#xp'+i),bar=row&&$('.xpb i',row);if(XUP.run.stop){bad.push([t.f.name,'Cancelado']);continue}
  try{const r=await xupSend(id,t.f,t.q,p=>{if(bar)bar.style.width=Math.round(p*100)+'%'},()=>XUP.run.stop);okn++;if(r.converting)conv++;if(r.scan)scan++;if(row)row.classList.add('ok')}
  catch(e){bad.push([t.f.name,emsg(e)||e.message||'Error']);if(row){row.classList.add('bad');row.title=emsg(e)||e.message||''}}
  const s=$('#xps');if(s)s.textContent=(i+1)+' de '+tasks.length}
 let imp=0;if(after&&!bad.length){const s=$('#xps');if(s)s.textContent='Iniciando la importación…';try{await after();imp=1}catch(e){bad.push(['Importar el DVD',emsg(e)||e.message||'Error'])}}
 if(scan){const s=$('#xps');if(s)s.textContent='Indexando en la biblioteca…';try{await post('/api/xup/'+id+'/commit',{})}catch(e){}}
 XUP.run=null;
 m.innerHTML=`<div class="mb xupm"><h3>${bad.length?(okn?'Listo, con problemas':'No se pudo subir'):'Listo'}</h3><p class="sub" style="margin:0 0 8px">${okn} archivo${okn===1?'':'s'} subido${okn===1?'':'s'}${conv?`. ${conv} video${conv===1?' se está':'s se están'} convirtiendo a MP4 (aparece${conv===1?'':'n'} cuando termine${conv===1?'':'n'}; podés seguir usando FLACo!)`:''}.${imp?' <b>El DVD se está importando en el servidor</b>: lee los títulos, los capítulos y los menús originales y convierte todo a MP4. Puede tardar un buen rato; aparece en «Menús de DVD» con su avance y podés seguir usando FLACo!':''}</p>${bad.length?`<div class="xpl">${bad.map(b=>`<div class="xpr bad"><span>${esc(b[0])}</span><small>${esc(b[1])}</small></div>`).join('')}</div>`:''}<div class="mr"><button class="btn" data-xmore>Subir más</button><button class="btn pri" data-xdone>Listo</button></div></div>`;
 m.onclick=e=>{if(e.target.closest('[data-xmore]')){m.onclick=null;xupAdd(id,name)}else if(e.target.closest('[data-xdone]')){oc(m,false);m.onclick=null;route()}}}

/* ---------------------------------------------------------------- administrar: renombrar y quitar */
async function xupManage(id){const m=$('#modal');let d;
 try{d=await api('/api/ug/extra/'+id+'/more')}catch(e){return toast(emsg(e)||'No se pudo cargar')}
 const row=(kind,key,title,sub,own,edit)=>`<div class="xmr"><div><b>${esc(title)}</b>${sub?`<small>${esc(sub)}</small>`:''}</div>${own?`${edit?`<button class="btn" data-xe="${kind}:${key}">Editar</button>`:''}<button class="btn" data-xq="${kind}:${key}">Quitar</button>`:'<small class="xmo2">de otra cuenta</small>'}</div>`;
 const sec=(t,rows)=>rows.length?`<h4>${t}</h4>${rows.join('')}`:'';
 const body=sec('Canciones sueltas',d.songs.map(x=>row('song',x.id,x.title,'',x.own)))+sec('Álbumes y demos',d.albums.map(x=>row('album',x.id,x.name,'',x.own)))
  +sec('Videos',d.videos.map(x=>row('video',x.f,x.title,(d.cats||{})[x.cat]||'',x.own,1)))+sec('Menús de DVD',d.dvds.map(x=>row('dvd',x.slug,x.title,x.ext&&!x.items.length?'Desde tu disco':x.items.length+' títulos',x.own,1)))
  +sec('Fotos',d.photos.map(x=>row('photo',x.f,x.f,'',x.own)))+sec('Documentos',d.docs.map(x=>row('doc',x.f,x.title,'',x.own,1)));
 m.innerHTML=`<div class="mb xupm xmg"><h3>Administrar contenido extra</h3><p class="sub" style="margin:0 0 10px">Podés editar y quitar lo que subiste vos${S.me&&S.me.admin?' (como admin, todo)':''}.</p><div class="xmgl">${body||'<div class="empty">No hay nada para administrar todavía.</div>'}</div><div class="mr"><button class="btn pri" data-xc>Cerrar</button></div></div>`;oc(m,true);
 m.onclick=async e=>{const T=e.target;if(T.closest('[data-xc]')){oc(m,false);m.onclick=null;route();return}
  let b;if(b=T.closest('[data-xq]')){const[k,key]=b.dataset.xq.split(/:(.*)/s);if(!await confirm2('¿Quitar esto? Se borra del servidor y no se puede deshacer.',{title:'¿Quitar?'}))return;
   const body={kind:k};if(k==='song'||k==='album')body.id=+key;else if(k==='dvd')body.slug=key;else body.f=key;
   try{await post('/api/xup/'+id+'/delete',body);toast('Quitado');xupManage(id)}catch(er){toast(emsg(er)||'No se pudo quitar')}return}
  if(b=T.closest('[data-xe]')){const[k,key]=b.dataset.xe.split(/:(.*)/s);if(k==='dvd')return xupDvdEdit(id,d.dvds.find(x=>x.slug===key),()=>xupManage(id));
   const it=(k==='video'?d.videos:d.docs).find(x=>x.f===key);if(!it)return;
   const t=await prompt2('Título','Título',it.title,120);if(t===null)return;
   try{await post('/api/xup/'+id+'/meta',{kind:k,f:key,title:t,cat:it.cat});toast('Guardado');xupManage(id)}catch(er){toast(emsg(er)||'No se pudo guardar')}}}}

/* editor de un menú de DVD: título, año, nota, orden y tipo de cada título, y subir fondo / música / más títulos */
function xupDvdEdit(id,dv,back){if(!dv)return;const m=$('#modal');let items=dv.items.filter(i=>!i.conv).map(i=>({f:i.f,title:i.title,kind:i.kind}));
 const draw=()=>{m.innerHTML=`<div class="mb xupm xmg"><h3>Editar DVD</h3><div class="xupf"><label class="xlb">Título<input id="xdt" maxlength="100" value="${esc(dv.title)}"></label><div class="ugmf"><label>Año<input id="xdy" maxlength="12" value="${esc(dv.year||'')}"></label><label>&nbsp;</label></div><label class="xlb">Nota (se ve en el menú)<input id="xdn" maxlength="300" value="${esc(dv.note||'')}"></label>
  <h4>Títulos</h4>${items.length?items.map((it,i)=>`<div class="xdi"><button data-xu="${i}" aria-label="Subir" ${i?'':'disabled'}>↑</button><button data-xdn="${i}" aria-label="Bajar" ${i<items.length-1?'':'disabled'}>↓</button><input data-xit="${i}" maxlength="100" value="${esc(it.title)}"><select data-xik="${i}"><option value="main"${it.kind==='main'?' selected':''}>Principal</option><option value="extra"${it.kind!=='main'?' selected':''}>Extra</option></select><button data-xdq="${i}" aria-label="Quitar">×</button></div>`).join(''):'<p class="sub">Sin títulos todavía.</p>'}
  <div class="xdadd"><input type="file" id="xdf" hidden><button class="btn" data-xdup="bg">${dv.bg?'Cambiar':'Poner'} fondo…</button><button class="btn" data-xdup="audio">${dv.audio?'Cambiar':'Poner'} música…</button><button class="btn" data-xdup="title">Agregar títulos…</button></div></div>
  <div class="mr"><button class="btn" data-xdc>Cancelar</button><button class="btn pri" data-xds>Guardar</button></div></div>`;oc(m,true)};
 const sync=()=>{$$('[data-xit]',m).forEach(x=>items[+x.dataset.xit].title=x.value);$$('[data-xik]',m).forEach(x=>items[+x.dataset.xik].kind=x.value)};
 draw();let role='';
 m.onchange=async e=>{const i=e.target;if(i.id!=='xdf'||!i.files.length)return;const fs=[...i.files].sort(xupNat),g=dv.slug,qs=r=>`kind=dvd&group=${xupEnc(g)}&role=${r}`;i.value='';
  const tasks=role==='title'?fs.map(f=>({f,q:qs('title')+'&tkind=extra&name='+xupEnc(f.name)})):[{f:fs[0],q:qs(role)+'&name='+xupEnc(fs[0].name)}];xupRun(id,'',tasks)};
 m.onclick=async e=>{const T=e.target;let b;sync();
  if(T.closest('[data-xdc]')){return back?back():(oc(m,false),route())}
  if(b=T.closest('[data-xu]')){const i=+b.dataset.xu;[items[i-1],items[i]]=[items[i],items[i-1]];return draw()}
  if(b=T.closest('[data-xdn]')){const i=+b.dataset.xdn;[items[i+1],items[i]]=[items[i],items[i+1]];return draw()}
  if(b=T.closest('[data-xdq]')){const i=+b.dataset.xdq;if(!await confirm2('¿Quitar este título del DVD? Se borra el video del servidor.',{title:'¿Quitar título?'}))return;
   try{await post('/api/xup/'+id+'/delete',{kind:'dvditem',slug:dv.slug,f:items[i].f});items.splice(i,1);draw()}catch(er){toast(emsg(er)||'No se pudo quitar')}return}
  if(b=T.closest('[data-xdup]')){role=b.dataset.xdup;const f=$('#xdf');f.accept=role==='bg'?'image/*,video/*':role==='audio'?'audio/*':XACC.video;f.multiple=role==='title';f.click();return}
  if(T.closest('[data-xds]')){try{await post('/api/xup/'+id+'/meta',{kind:'dvd',slug:dv.slug,title:$('#xdt').value,year:$('#xdy').value,note:$('#xdn').value,items});toast('Guardado');if(back)back();else{oc(m,false);m.onclick=null;route()}}catch(er){toast(emsg(er)||'No se pudo guardar')}}}}

/* ---------------------------------------------------------------- clics */
document.addEventListener('click',e=>{const T=e.target;let el;
 if(el=T.closest('[data-xup]')){const k=el.dataset.xup,d=UGX.data;if(k==='add')xupAdd(UGX.id,d&&d.artist?d.artist.name:'');else if(k==='manage')xupManage(UGX.id);return}
 if(el=T.closest('[data-xv]')){const v=UGX.more&&UGX.more.videos[+el.dataset.xv];if(v)xvOpen(xupSrc(UGX.id,'video',v.f),v.title);return}
 if(el=T.closest('[data-xd]')){const v=UGX.more&&UGX.more.dvds[+el.dataset.xd];if(v)xdOpen(v,UGX.id);return}
},true);
document.addEventListener('keydown',e=>{const el=e.target&&e.target.closest&&e.target.closest('[data-xv]');if(el&&(e.key==='Enter'||e.key===' ')){e.preventDefault();el.click()}});
