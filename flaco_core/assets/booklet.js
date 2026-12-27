/* ---------- cuadernillo del CD (3.8): páginas OPCIONALES que se hojean ----------
   El álbum trae `bk` (versión de cada página, en orden). Sin páginas no cambia nada.
   bkReader: el librito (tapa → hojas → contratapa) con vista de todas las páginas, zoom y teclado
   bkManage: subir muchas páginas de una, ordenarlas, reemplazarlas y quitarlas (admins y personalizadores)
   bkOpen:   abrirlo desde la página del álbum (chip «Cuadernillo»)
   Usa $, $$, esc, ic, S, api, post, rm, upImg, toast, emsg, oc, confirm2 de modern.html. */
const bkList=al=>Array.isArray(al&&al.bk)?al.bk:[];
const bkSrc=(id,n,v,w)=>`/api/bookpage/${id}/${n}?v=${v||0}${w?'&w='+w:''}`;
const bkNat=(a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true,sensitivity:'base'});
const bkEd=()=>!!(S.me&&(S.me.admin||S.me.cust));
const bkChipHtml=al=>{const n=bkList(al).length;return n?`<button type="button" class="chip bkc" onclick="bkOpen(${al.id})" title="Hojear el cuadernillo del CD">${ic('albums')}Cuadernillo · ${n} ${n===1?'página':'páginas'}</button>`:''};
async function bkOpen(id){try{const d=await api('/api/album/'+id);if(!bkList(d.album).length){toast('Este álbum no tiene cuadernillo');return}bkReader(id,d.album)}catch(e){toast('No se pudo abrir el cuadernillo')}}

/* ---------- lector ---------- */
function bkReader(id,al,o){
 o=o||{};if($('#bkr'))return;
 const pg=bkList(al).slice(),N=pg.length;if(!N)return;
 const ed=bkEd(),calm=document.body.classList.contains('noanim')||!!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches),
  prev=document.activeElement,L=Math.ceil(N/2),MX=N>>1,   /* L hojas de dos caras; MX = última vista (la 0 es la tapa sola) */
  clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
 let cur=clamp(o.start||0,0,MX),ar=o.ar||1,zm=1,px=0,py=0,gone=0,kz=1;   /* kz: cuánto se agranda una página sola (tapa / contratapa) */
 const face=(i,c)=>`<div class="bkr-fc ${c}" data-p="${i}">${i<N?(pg[i]?`<img alt="" draggable="false" data-s="${bkSrc(id,i+1,pg[i])}">`:`<span class="bkr-no">Falta la página ${i+1}</span>`):''}</div>`,
  lab=i=>i===0?'Tapa':i===N-1&&N>1?'Contratapa':String(i+1);
 const el=document.createElement('div');el.id='bkr';el.className='bkr'+(calm?' calm':'');el.tabIndex=-1;el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label','Cuadernillo del CD');
 el.innerHTML=`<div class="bkr-top"><div class="bkr-t"><b>${esc(al.name)}</b><span>Cuadernillo · ${N} ${N===1?'página':'páginas'}</span></div>
  <div class="bkr-tb"><button data-b="zoom">Acercar</button>${N>2?'<button data-b="grid">Todas</button>':''}${ed?'<button data-b="edit">Editar…</button>':''}<button data-b="x" class="pri">Cerrar</button></div></div>
  <div class="bkr-st"><div class="bkr-pan"><div class="bkr-sh"><div class="bkr-book">${Array.from({length:L},(_,i)=>`<div class="bkr-lf" data-i="${i}">${face(2*i,'fr')}${face(2*i+1,'bk')}</div>`).join('')}</div></div></div>
   <button class="bkr-nav p" data-b="prev" aria-label="Página anterior">‹</button><button class="bkr-nav n" data-b="next" aria-label="Página siguiente">›</button></div>
  <div class="bkr-bot"><span class="bkr-cap" aria-live="polite"></span>${MX?`<input class="bkr-sl" type="range" min="0" max="${MX}" step="1" value="${cur}" aria-label="Ir a otra página">`:''}</div>
  <div class="bkr-gr" hidden><div class="bkr-gh"><b>Todas las páginas</b><button data-b="gx">Volver</button></div><div class="bkr-gg">${pg.map((v,i)=>`<button class="bkr-gt" data-g="${i}">${v?`<img loading="lazy" alt="" draggable="false" src="${bkSrc(id,i+1,v,240)}">`:'<i></i>'}<span>${lab(i)}</span></button>`).join('')}</div></div>`;
 document.body.appendChild(el);
 const st=$('.bkr-st',el),pan=$('.bkr-pan',el),sh=$('.bkr-sh',el),cap=$('.bkr-cap',el),sl=$('.bkr-sl',el),gr=$('.bkr-gr',el),zb=$('[data-b=zoom]',el),bp=$('[data-b=prev]',el),bn=$('[data-b=next]',el),lvs=$$('.bkr-lf',el);
 const fit=()=>{const r=st.getBoundingClientRect(),aw=Math.max(120,r.width-(innerWidth<700?20:132)),ah=Math.max(120,r.height-14),ph=Math.min(ah,aw/2/ar);
  el.style.setProperty('--pw',(ph*ar).toFixed(1)+'px');el.style.setProperty('--ph',ph.toFixed(1)+'px');kz=clamp(Math.min(r.width-(innerWidth<700?20:132),r.height-14)*.94/Math.max(ph*ar,ph),1,2.2);if(typeof paint==='function')paint()};
 const quick=()=>{el.classList.add('jmp');requestAnimationFrame(()=>requestAnimationFrame(()=>el.classList.remove('jmp')))};
 const ensure=i=>{if(i<0||i>=N)return;const im=$(`[data-p="${i}"] img`,el);if(!im||im.src)return;
  im.onload=()=>{if(i===0&&im.naturalWidth&&Math.abs(im.naturalWidth/im.naturalHeight-ar)>.02){ar=im.naturalWidth/im.naturalHeight;quick();fit()}};
  im.onerror=()=>{const f=im.parentNode;f.classList.add('bad');f.insertAdjacentHTML('beforeend',`<span class="bkr-no">No se pudo cargar la página ${i+1}</span>`);im.remove()};im.src=im.dataset.s};
 const shift=()=>cur===0?-.5:(N%2===0&&cur===MX?.5:0);   /* tapa sola o contratapa sola: se centra */
 const paint=()=>{
  lvs.forEach((lf,i)=>{const t=i<cur;lf.style.transform=`translateZ(${(t?i*.2:(L-i)*.2).toFixed(1)}px) rotateY(${t?-180:0}deg)`;lf.style.visibility=i>=cur-3&&i<=cur+2?'':'hidden'});
  const one=cur===0||(N%2===0&&cur===MX),k=one?kz:1;sh.style.transform=`translateX(calc(var(--pw) * ${(shift()*k).toFixed(3)})) scale(${k.toFixed(3)})`;
  const lp=cur>0?2*cur-1:-1,rp=2*cur<N?2*cur:-1;
  cap.textContent=N===1?'Tapa':cur===0?'Tapa · 1 de '+N:lp>=0&&rp<0?(lp===N-1&&N>1?'Contratapa':'Página '+(lp+1))+' de '+N:'Páginas '+(lp+1)+'–'+(rp+1)+' de '+N;
  if(sl)sl.value=cur;bp.disabled=cur===0;bn.disabled=cur>=MX;
  [lp,rp,2*cur-3,2*cur-2,2*cur+1,2*cur+2,2*cur+3,2*cur+4].forEach(ensure);
  $$('.bkr-gt',el).forEach((b,i)=>b.classList.toggle('on',i===lp||i===rp))};
 const zapply=()=>{pan.style.transform=zm>1?`translate(${px.toFixed(1)}px,${py.toFixed(1)}px) scale(${zm})`:'';el.classList.toggle('zm',zm>1);zb.textContent=zm>1?'Alejar':'Acercar'},
  zclamp=()=>{const r=st.getBoundingClientRect(),mx=(zm-1)*r.width/2,my=(zm-1)*r.height/2;px=clamp(px,-mx,mx);py=clamp(py,-my,my)},
  zset=z=>{zm=clamp(z,1,4);if(zm===1)px=py=0;zclamp();zapply()};
 const go=s=>{s=clamp(s,0,MX);if(s===cur)return;if(Math.abs(s-cur)>1||calm)quick();cur=s;zset(1);paint()};
 const showGrid=on=>{gr.hidden=!on;if(on){const b=$('.bkr-gt.on',el)||$('.bkr-gt',el);if(b)try{b.focus({preventScroll:false});b.scrollIntoView({block:'center'})}catch(x){}}else{try{el.focus({preventScroll:true})}catch(x){}}};
 const close=fast=>{if(gone)return;gone=1;document.removeEventListener('keydown',kd,true);removeEventListener('hashchange',hc);removeEventListener('resize',fit);el.classList.remove('on');
  setTimeout(()=>{el.remove();try{prev&&prev.focus&&prev.focus()}catch(x){}},fast===true||calm?0:220)};
 const hc=()=>close(true);
 const edit=()=>{const at=cur;close(true);bkManage(id,al,()=>{const n=bkList(al).length;if(n)setTimeout(()=>bkReader(id,al,{start:Math.min(at,n>>1),ar}),60)})};
 const kd=e=>{if($('#cfm')||$('#cropm')||($('#modal')&&$('#modal').classList.contains('open')))return;
  const k=e.key,stop=()=>{e.preventDefault();e.stopPropagation()};
  if(k==='Escape'){stop();if(!gr.hidden)showGrid(false);else if(zm>1)zset(1);else close()}
  else if(e.ctrlKey||e.metaKey||e.altKey)return;
  else if(k==='ArrowRight'||k==='PageDown'){stop();if(gr.hidden)go(cur+1)}
  else if(k==='ArrowLeft'||k==='PageUp'){stop();if(gr.hidden)go(cur-1)}
  else if(k==='Home'&&gr.hidden){stop();go(0)}else if(k==='End'&&gr.hidden){stop();go(MX)}
  else if(k==='+'||k==='='){stop();zset(zm*1.4)}else if(k==='-'){stop();zset(zm/1.4)}
  else if((k==='g'||k==='G')&&N>2){stop();showGrid(gr.hidden)}};
 document.addEventListener('keydown',kd,true);addEventListener('hashchange',hc);addEventListener('resize',fit);
 /* tocar la mitad derecha pasa de hoja, la izquierda vuelve; arrastrar hacia los costados también; con zoom, arrastrar mueve la página */
 let d=null;
 st.addEventListener('pointerdown',e=>{if(e.button>0||e.target.closest('button'))return;d={x:e.clientX,y:e.clientY,lx:e.clientX,ly:e.clientY,mv:0};try{st.setPointerCapture(e.pointerId)}catch(x){}});
 st.addEventListener('pointermove',e=>{if(!d)return;if(Math.hypot(e.clientX-d.x,e.clientY-d.y)>8)d.mv=1;if(zm>1&&d.mv){px+=e.clientX-d.lx;py+=e.clientY-d.ly;zclamp();zapply();el.classList.add('dr')}d.lx=e.clientX;d.ly=e.clientY});
 const up=e=>{if(!d)return;const q=d;d=null;el.classList.remove('dr');try{st.releasePointerCapture(e.pointerId)}catch(x){}if(e.type==='pointercancel'||zm>1)return;
  const dx=e.clientX-q.x,dy=e.clientY-q.y;
  if(q.mv){if(Math.abs(dx)>40&&Math.abs(dx)>Math.abs(dy)*1.3)go(cur+(dx<0?1:-1));return}
  const r=st.getBoundingClientRect();go(cur+(e.clientX<r.left+r.width/2?-1:1))};
 st.addEventListener('pointerup',up);st.addEventListener('pointercancel',up);
 st.addEventListener('wheel',e=>{if(!e.ctrlKey)return;e.preventDefault();zset(zm*(e.deltaY<0?1.15:1/1.15))},{passive:false});
 if(sl)sl.oninput=()=>go(+sl.value);
 el.addEventListener('click',e=>{const b=e.target.closest('[data-b],[data-g]');if(!b)return;e.stopPropagation();
  if(b.dataset.g!==undefined){const i=+b.dataset.g;showGrid(false);go(i===0?0:Math.ceil(i/2));return}
  const k=b.dataset.b;if(k==='prev')go(cur-1);else if(k==='next')go(cur+1);else if(k==='zoom')zset(zm<1.5?2:zm<2.5?3.2:1);
  else if(k==='grid')showGrid(true);else if(k==='gx')showGrid(false);else if(k==='x')close();else if(k==='edit')edit()});
 fit();quick();paint();requestAnimationFrame(()=>{el.classList.add('on');try{el.focus({preventScroll:true})}catch(x){}})}

/* ---------- administrador de páginas (admins y personalizadores) ---------- */
function bkManage(id,al,after){
 const m=$('#modal'),MAXP=120;let busy=false,last='',gone=0;
 if(!Array.isArray(al.bk))al.bk=[];
 const pg=()=>bkList(al),
  close=()=>{if(gone)return;gone=1;oc(m,0);m.onclick=null;if(after)after()},
  draw=()=>{const P=pg();
   m.innerHTML=`<div class="mb wide bkm"><h3>Cuadernillo del CD</h3>
    <p class="sub bkms">Es opcional: sin páginas, el álbum queda como estaba. Subí las del cuadernillo <b>respetando su orden</b>: la tapa primero y la contratapa al final. Podés elegir muchas a la vez, tantas como tenga el cuadernillo (hasta ${MAXP}); si el nombre trae números (01, 02…) se ordenan solas. Cada imagen puede pesar hasta 5 MB.</p>
    ${P.length?`<div class="bkmg">${P.map((v,i)=>`<div class="bkmc"><img src="${bkSrc(id,i+1,v,240)}" alt="" loading="lazy" draggable="false"><b>${i+1}</b><div class="bkmb"><button data-a="mv" data-n="${i+1}" data-d="-1" title="Mover antes" aria-label="Mover antes"${i?'':' disabled'}>←</button><button data-a="mv" data-n="${i+1}" data-d="1" title="Mover después" aria-label="Mover después"${i<P.length-1?'':' disabled'}>→</button><button data-a="rep" data-n="${i+1}" title="Reemplazar esta página" aria-label="Reemplazar esta página">↻</button><button data-a="del" data-n="${i+1}" title="Quitar esta página" aria-label="Quitar esta página">✕</button></div></div>`).join('')}</div>`:''}
    <label class="amdz bkmz" id="bkdz">${P.length?'Agregar más páginas':'Elegí las páginas'} o <u>arrastralas acá</u><input id="bkf" type="file" accept="image/*" multiple hidden></label>
    <p class="bkmst" aria-live="polite">${esc(last)}</p>
    <div class="mr">${P.length?'<button class="btn" data-a="clear">Quitar todo</button>':''}<button class="btn pri" data-a="done">Listo</button></div></div>`;
   const dz=$('#bkdz',m);$('#bkf',m).onchange=e=>{const f=[...e.target.files];e.target.value='';add(f)};
   dz.ondragover=e=>{e.preventDefault();dz.classList.add('on')};dz.ondragleave=()=>dz.classList.remove('on');dz.ondrop=e=>{e.preventDefault();dz.classList.remove('on');add([...e.dataTransfer.files])};
   m.classList.toggle('bkbusy',busy)},
  run=async fn=>{if(busy)return;busy=true;draw();try{await fn()}catch(e){last=emsg(e)||e.message||'No se pudo completar';toast(last)}finally{busy=false;draw()}},
  add=fl=>{const all=fl.filter(f=>/^image\//.test(f.type)||/\.(jpe?g|png|webp|gif|bmp)$/i.test(f.name)).sort(bkNat),skip=fl.length-all.length;
   if(!all.length){toast('Elegí imágenes (JPG, PNG o WebP)');return}
   run(async()=>{let ok=0;const bad=[];
    for(let i=0;i<all.length;i++){last=`Subiendo ${i+1} de ${all.length}: ${all[i].name}`;draw();
     try{const j=await upImg(`/api/admin/album/${id}/bookpage`,all[i]);al.bk=j.pages||al.bk;ok++}
     catch(e){bad.push(all[i].name+' ('+(e.message||'error')+')');if(/hasta \d+ páginas/.test(e.message||''))break}}
    last=`${ok} ${ok===1?'página subida':'páginas subidas'}`+(bad.length?` · ${bad.length} con error: ${bad.slice(0,3).join(', ')}${bad.length>3?'…':''}`:'')+(skip?` · ${skip} ${skip===1?'archivo ignorado':'archivos ignorados'} (no ${skip===1?'era imagen':'eran imágenes'})`:'');
    toast(last)})};
 oc(m,1);draw();
 m.onclick=async e=>{if(e.target===m){close();return}
  const b=e.target.closest('[data-a]');if(!b||busy)return;const a=b.dataset.a,n=+b.dataset.n;
  if(a==='done')close();
  else if(a==='mv')run(async()=>{const j=await post(`/api/admin/album/${id}/booklet/move`,{from:n,to:n+(+b.dataset.d)});al.bk=j.pages;last=''});
  else if(a==='del')run(async()=>{const r=await rm(`/api/admin/album/${id}/bookpage/${n}`);al.bk=(await r.json()).pages;last='Página '+n+' quitada'});
  else if(a==='rep'){const i=document.createElement('input');i.type='file';i.accept='image/*';i.onchange=()=>{const f=i.files[0];if(f)run(async()=>{const j=await upImg(`/api/admin/album/${id}/bookpage?n=${n}`,f);al.bk=j.pages;last='Página '+n+' reemplazada'})};i.click()}
  else if(a==='clear'){if(!await confirm2('Se quitan las '+pg().length+' páginas del cuadernillo. El resto de las piezas del álbum no se toca.',{title:'¿Quitar todo el cuadernillo?',ok:'Sí, quitarlo'}))return;
   run(async()=>{const r=await rm(`/api/admin/album/${id}/booklet`);al.bk=(await r.json()).pages;last='Cuadernillo quitado'})}}}
