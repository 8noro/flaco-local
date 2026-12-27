/* ======================= _FLACo!: «Contenido extra» — pestaña del artista, soportes, pantalla de la pieza, fotos ======================= */
const UGX={id:0,data:null};
const ugMName=k=>(UGM[k]||UGM.file).n;
/* pestaña elegida: #/artist/ID/extra o /disc; sin nada, discografia (o el extra si el artista solo tiene extra) */
const ugArtistTab=d=>{if(!d.extra||!Object.keys(d.extra).length)return 'disc';if(/\/extra\/?$/.test(location.hash))return 'extra';if(/\/disc\/?$/.test(location.hash))return 'disc';return d.albums.length?'disc':'extra'};
function ugArtistTabs(d,id){const e=d.extra||{};if(!Object.keys(e).length)return '';const on=ugArtistTab(d),n=(e.songs||0)+(e.albums||0)+(e.photos||0)+(e.videos||0)+(e.dvds||0)+(e.docs||0);
 return `<div class="seg xtabs ugxt"><button class="${on==='disc'?'on':''}" data-go="#/artist/${id}/disc">Discografía</button><button class="${on==='extra'?'on':''}" data-go="#/artist/${id}/extra">Contenido extra${n?` <small>${n}</small>`:''}</button></div>${on==='extra'?'<style>.vbar,.vsent{display:none}</style>':''}`}
function ugArtistBody(d,id){if(ugArtistTab(d)==='extra')return `<div id="ugxb" class="ugxb"><div class="empty">Cargando…</div></div>`;
 return d.albums.length?(typeof ugDisco==='function'?ugDisco(d.albums):discoHtml(d.albums)):`<h2 class="s">Discografía</h2><div class="empty">Sin álbumes.</div>`}
function ugArtistAfter(d,id){if(ugArtistTab(d)==='extra')ugXRender(+id)}
const ugTile=(t,i,ed)=>`<div class="ugxt2${S.cur&&S.cur.id===t.id?' on':''}" role="button" tabindex="0" data-ugxs="${i}" aria-label="${esc(t.title)} — ${esc(ugMName(t.medium))}"><div class="ugxv">${ugMSvg(t.medium,{title:t.title,artist:t.artist,label:t.mlabel,year:t.myear})}</div><b>${esc(t.title)}</b><span>${esc(ugMName(t.medium))}${t.myear?' · '+esc(t.myear):''}</span>${ed?`<button class="ibtn ugxe" data-ugxe="${i}" aria-label="Cambiar soporte" title="Cambiar soporte">${ic('more')}</button>`:''}</div>`;
async function ugXRender(id){const box=$('#ugxb');if(!box)return;let d,m={};
 try{[d,m]=await Promise.all([api('/api/ug/extra/'+id),api('/api/ug/extra/'+id+'/more').catch(()=>({}))])}catch(e){box.innerHTML='<div class="empty">No se pudo cargar el contenido extra.</div>';return}
 if(!$('#ugxb'))return;UGX.id=id;UGX.data=d;UGX.more=m;const ed=!!m.can;let h='',has=false;
 if(d.songs.length){has=true;h+=`<h2 class="s">Canciones sueltas</h2><p class="sub">Cada una vive en su soporte original. Tocá una para escucharla.</p><div class="ugxs">${d.songs.map((t,i)=>ugTile(t,i,ed)).join('')}</div>`}
 if(d.albums.length){has=true;h+=`<h2 class="s">Álbumes y demos</h2><div class="grid">${d.albums.map(albumCard).join('')}</div>`}
 if(typeof xupSections==='function'){const x=xupSections(m,id);if(x){has=true;h+=x}}
 if(d.photos.length){has=true;h+=`<h2 class="s">Fotos</h2><div class="ugxp">${d.photos.map(p=>`<button class="ugph" data-ugph="${p.n}" aria-label="Foto: ${esc(p.name)}"><img loading="lazy" src="/api/ug/extra/${id}/photo/${p.n}?s=360" alt=""></button>`).join('')}</div>`}
 if(typeof xupDocs==='function'){const x=xupDocs(m,id);if(x){has=true;h+=x}}
 const bar=ed&&has&&typeof xupBar==='function'?xupBar():'';
 box.innerHTML=bar+(has?h:(ed?xupEmpty(d.artist.name):'<div class="empty">No hay nada acá todavía.</div>'));if(typeof xupPoll==='function')xupPoll(id,m)}
document.addEventListener('click',e=>{const T=e.target;let el;
 if(el=T.closest('[data-ugxe]')){e.stopPropagation();const t=UGX.data&&UGX.data.songs[+el.dataset.ugxe];if(t)ugMediumDialog(t,()=>route());return}
 if(el=T.closest('[data-ugxs]')){const d=UGX.data;if(d)ugXmOpen(d.songs,+el.dataset.ugxs);return}
 if(el=T.closest('[data-ugph]')){const d=UGX.data;if(d)ugPhotos(UGX.id,d.photos,+el.dataset.ugph);return}
},true);
document.addEventListener('keydown',e=>{const el=e.target&&e.target.closest&&e.target.closest('[data-ugxs]');if(el&&(e.key==='Enter'||e.key===' ')&&!XM.el){e.preventDefault();el.click()}});

/* ---------------------------------------------------------------- la pantalla de la pieza (calcada del visor del disco, pero en 2D) */
const XM={el:null};
function ugXmOpen(list,i){if(XM.el||(typeof CV3!=='undefined'&&CV3.el))return;const t=list[i];if(!t)return;
 if(!(S.cur&&S.cur.id===t.id))setQueue(list,i);else if(A().paused)toggle();
 ugXmMount(t)}
function ugXmMount(t0){
 const calm=document.body.classList.contains('noanim')||!!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches),ed=!!(S.me&&(S.me.admin||S.me.cust)),pf=document.activeElement,coarse=matchMedia('(pointer:coarse)').matches;
 const el=document.createElement('div');el.id='xm';el.className='xm'+(calm?' calm':'');el.tabIndex=-1;el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label','Pieza de contenido extra');
 el.innerHTML=`<div class="xmtop"><div class="xmc"><b></b><span></span><em class="xmh"></em></div><div class="xmx">${ed?'<button class="xmed" data-xm="med">Soporte…</button>':''}<button class="xmcl" data-xm="close" aria-label="Cerrar">×</button></div></div>
  <div class="xmw"><div class="xmo" title="Tocá para pausar o seguir"></div></div>
  <div class="xmbar"><span class="xmt" data-t="cur">0:00</span><div class="xmpr" role="slider" tabindex="0" aria-label="Posición" aria-valuemin="0" aria-valuemax="100"><i></i><u></u><s></s></div><span class="xmt" data-t="dur">0:00</span>
   <button class="ibtn" data-xm="prev" aria-label="Anterior">${ic('prev')}</button><button class="ibtn xmpl" data-xm="play" aria-label="Reproducir o pausar">${ic('pause')}</button><button class="ibtn" data-xm="next" aria-label="Siguiente">${ic('next')}</button>
   <input class="xmv" type="range" min="0" max="1" step="0.01" aria-label="Volumen"></div>`;
 document.body.appendChild(el);XM.el=el;
 const st={v:0,t:0,last:0,tid:0,step:null,raf:0,closing:false,pl:null,dragging:false,key:''};
 const $o=$('.xmo',el),$t=$('.xmc b',el),$s=$('.xmc span',el),$h=$('.xmh',el),$pr=$('.xmpr',el),$u=$('u',$pr),$sg=$('s',$pr),$pi=$('.xmpl',el),$ct=$('[data-t=cur]',el),$dt=$('[data-t=dur]',el),$vol=$('.xmv',el);
 $vol.value=S.vol;$vol.oninput=e=>setVol(+e.target.value);
 const fill=t=>{st.tid=t.id;st.key=t.medium;$o.innerHTML=ugMSvg(t.medium,{title:t.title,artist:t.artist,label:t.mlabel,year:t.myear});const svg=$o.firstElementChild;st.step=ugMBind(svg,t.medium);ugMInsert(svg,t.medium,calm);
  $t.textContent=t.mlabel||t.title;$s.textContent=[t.artist,ugMName(t.medium),t.myear].filter(Boolean).join(' · ');
  $h.textContent=t.mnote||''};
 const seek=f=>{const c=S.cur,d=(c&&c.dur)||A().duration||0;if(d)seekTo(Math.max(0,Math.min(d-.2,d*f)))};
 const rel=dx=>{const c=S.cur,d=(c&&c.dur)||A().duration||0;seekTo(Math.max(0,Math.min(d?d-.2:1e9,A().currentTime+dx)))};
 const frame=ts=>{st.raf=requestAnimationFrame(frame);if(st.closing)return;const a=A(),c=S.cur;
  if(!c||!c.xs){close();return}
  if(c.id!==st.tid)fill(c);
  const dt=st.last?Math.min(.05,(ts-st.last)/1000):.016;st.last=ts;
  const pl=!a.paused&&!!a.src&&!a.ended,dur=c.dur||a.duration||0,pos=a.currentTime||0,p=dur?Math.max(0,Math.min(1,pos/dur)):0;
  st.v+=((pl&&!calm?1:0)-st.v)*(1-Math.exp(-dt*3.2));st.t+=dt;
  if(st.step)st.step({p,v:st.v,dt:calm?0:dt,t:st.t,playing:pl,cur:pos,dur});
  if(pl!==st.pl){st.pl=pl;$pi.innerHTML=ic(pl?'pause':'play')}
  if(!st.dragging){$u.style.width=(p*100).toFixed(2)+'%';$sg.style.left=(p*100).toFixed(2)+'%';$pr.setAttribute('aria-valuenow',Math.round(p*100))}
  const ct=fmt(pos),dd=fmt(dur);if($ct.textContent!==ct)$ct.textContent=ct;if($dt.textContent!==dd)$dt.textContent=dd};
 const fx=e=>{const r=$pr.getBoundingClientRect();return Math.max(0,Math.min(1,(e.clientX-r.left)/(r.width||1)))};
 $pr.addEventListener('pointerdown',e=>{st.dragging=true;try{$pr.setPointerCapture(e.pointerId)}catch(x){}const f=fx(e);$u.style.width=f*100+'%';$sg.style.left=f*100+'%'});
 $pr.addEventListener('pointermove',e=>{if(!st.dragging)return;const f=fx(e);$u.style.width=f*100+'%';$sg.style.left=f*100+'%'});
 const pu=e=>{if(!st.dragging)return;st.dragging=false;try{$pr.releasePointerCapture(e.pointerId)}catch(x){}if(e.type!=='pointercancel')seek(fx(e))};
 $pr.addEventListener('pointerup',pu);$pr.addEventListener('pointercancel',pu);
 $pr.addEventListener('keydown',e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();e.stopPropagation();rel(e.key==='ArrowRight'?5:-5)}});
 const close=quick=>{if(st.closing)return;st.closing=true;cancelAnimationFrame(st.raf);document.removeEventListener('keydown',kd,true);removeEventListener('hashchange',hc);
  const done=()=>{el.remove();XM.el=null;try{pf&&pf.focus&&pf.focus()}catch(x){}};
  if(quick===true||calm){done();return}el.classList.remove('on');setTimeout(done,260)};
 const kd=e=>{if($('#cfm')||$('#cropm')||$('#menu').classList.contains('open')||($('#modal')&&$('#modal').classList.contains('open')))return;
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close()}
  else if((e.key===' '||e.code==='Space')&&!(e.target&&e.target.tagName==='INPUT')){e.preventDefault();e.stopPropagation();toggle()}
  else if(e.key==='ArrowRight'&&!(e.target&&e.target.tagName==='INPUT')){e.preventDefault();e.stopPropagation();rel(10)}
  else if(e.key==='ArrowLeft'&&!(e.target&&e.target.tagName==='INPUT')){e.preventDefault();e.stopPropagation();rel(-10)}};
 const hc=()=>close(true);
 document.addEventListener('keydown',kd,true);addEventListener('hashchange',hc);
 el.addEventListener('click',e=>{const b=e.target.closest('[data-xm]');
  if(b){e.stopPropagation();const k=b.dataset.xm;if(k==='play')toggle();else if(k==='back')rel(-10);else if(k==='fwd')rel(10);else if(k==='next')next();else if(k==='prev')prev();else if(k==='close')close();
   else if(k==='med'&&S.cur)ugMediumDialog(S.cur,()=>{fill(S.cur);UGX.dirty=1});return}
  if(e.target.closest('.xmo')){toggle();return}
  if(e.target===el||e.target.classList.contains('xmw'))close()});
 fill(t0);requestAnimationFrame(()=>{el.classList.add('on');st.raf=requestAnimationFrame(frame)});
 try{el.focus({preventScroll:true})}catch(x){}}

/* ---------------------------------------------------------------- selector de soporte (solo admins) */
function ugMediumDialog(t,done){const m=$('#modal');let sel=t.mset?t.medium:'';
 const grid=()=>UG_MKEYS.map(k=>`<button class="ugmo${sel===k?' on':''}" data-ugmo="${k}" title="${esc(ugMName(k))}"><span>${ugMSvg(k,{title:t.title,artist:t.artist})}</span><b>${esc(ugMName(k))}</b><small>${esc(UGM[k].y||'')}</small></button>`).join('');
 m.innerHTML=`<div class="mb ugmd"><h3>Soporte · ${esc(t.title)}</h3><p class="sub" style="margin:0 0 10px">${sel?'Elegido a mano.':'Ahora: '+esc(ugMName(t.medium))+' (automático: marca <code>[cassette]</code> en el nombre del archivo, o «Archivo digital»).'}</p>
  <div class="ugmg">${grid()}</div>
  <div class="ugmf"><label>Etiqueta (lo que dice la pieza)<input id="ugml" maxlength="60" value="${esc(t.mlabel||'')}" placeholder="${esc(t.title)}"></label><label>Año<input id="ugmy" maxlength="12" value="${esc(t.myear||'')}" placeholder="1984"></label></div>
  <label class="ugmn">Nota (se ve abajo en la pantalla de la pieza)<input id="ugmnote" maxlength="240" value="${esc(t.mnote||'')}" placeholder="ej: grabado en vivo desde la radio"></label>
  <div class="mr"><button class="btn" data-ugmx="clear">Volver a automático</button><button class="btn" data-ugmx="no">Cancelar</button><button class="btn pri" data-ugmx="ok">Guardar</button></div></div>`;
 oc(m,true);
 const close=()=>{oc(m,false);m.onclick=null};
 const save=async med=>{try{await post('/api/admin/ug/track/'+t.id+'/medium',{medium:med,label:($('#ugml')||{}).value||'',year:($('#ugmy')||{}).value||'',note:($('#ugmnote')||{}).value||''});
   if(!med&&!(($('#ugml')||{}).value||'')&&!(($('#ugmy')||{}).value||'')&&!(($('#ugmnote')||{}).value||'')){t.mset=false;t.mlabel=t.myear=t.mnote=''}else{t.mset=!!med;t.mlabel=($('#ugml')||{}).value||'';t.myear=($('#ugmy')||{}).value||'';t.mnote=($('#ugmnote')||{}).value||''}
   if(med)t.medium=med;close();toast('Soporte guardado');if(done)done()}catch(e){toast(emsg(e)||'No se pudo guardar')}};
 m.onclick=e=>{const o=e.target.closest('[data-ugmo]'),x=e.target.closest('[data-ugmx]');
  if(o){sel=o.dataset.ugmo;$$('.ugmo',m).forEach(b=>b.classList.toggle('on',b.dataset.ugmo===sel));return}
  if(x){const k=x.dataset.ugmx;if(k==='ok')save(sel);else if(k==='clear'){sel='';save('')}else close();return}
  if(e.target===m)close()}}

/* ---------------------------------------------------------------- fotos del artista */
function ugPhotos(id,list,i){if($('#xph')||!list.length)return;const el=document.createElement('div');el.id='xph';el.className='xm xph';el.tabIndex=-1;el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label','Foto');let k=i;
 el.innerHTML=`<div class="xmtop"><div class="xmc"><b></b><span></span></div><div class="xmx"><button class="xmcl" data-xp="close" aria-label="Cerrar">×</button></div></div><div class="xmw"><button class="xmar l" data-xp="prev" aria-label="Anterior">‹</button><div class="xphi"><img alt="" draggable="false"></div><button class="xmar r" data-xp="next" aria-label="Siguiente">›</button></div>`;
 document.body.appendChild(el);const img=$('img',el);
 const show=n=>{k=(n+list.length)%list.length;img.src='/api/ug/extra/'+id+'/photo/'+list[k].n+'?s=1600';$('.xmc b',el).textContent=list[k].name;$('.xmc span',el).textContent=(k+1)+' de '+list.length};
 const close=()=>{document.removeEventListener('keydown',kd,true);removeEventListener('hashchange',close);el.classList.remove('on');setTimeout(()=>el.remove(),240)};
 const kd=e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close()}else if(e.key==='ArrowRight'){e.preventDefault();e.stopPropagation();show(k+1)}else if(e.key==='ArrowLeft'){e.preventDefault();e.stopPropagation();show(k-1)}};
 document.addEventListener('keydown',kd,true);addEventListener('hashchange',close);
 el.addEventListener('click',e=>{const b=e.target.closest('[data-xp]');if(b){e.stopPropagation();const a=b.dataset.xp;if(a==='close')close();else show(k+(a==='next'?1:-1));return}if(e.target===el||e.target.classList.contains('xmw'))close()});
 show(i);requestAnimationFrame(()=>el.classList.add('on'))}
