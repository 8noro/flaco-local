/* ---------- formatos físicos (3.6): 2×LP, gatefold, 7″, 10″, doble CD, digipak ----------
   Aquí viven el selector de formato, los textos / íconos y el visor 3D `fmt3d` de los formatos nuevos.
   El LP de siempre sigue en cover3d (modern.html), el jewel case (CD y doble CD) en jewel.js, y «solo digital» en coverFlat.
   Usa CV3, cv3Gen y las clases .cv3 / .jw del visor de vinilo y del jewel case. */
const FMTS={
 lp:{n:'LP de 12″',d:'Vinilo de siempre, con su funda interior',g:'v',l:'LP'},
 lp2:{n:'2×LP',d:'Dos discos en una funda simple',g:'v',l:'2×LP'},
 lp2g:{n:'2×LP gatefold',d:'Tapa que se abre como un libro, con dos discos adentro',g:'v',l:'2×LP gatefold'},
 s10:{n:'EP de 10″',d:'Disco chico de 10 pulgadas',g:'v',l:'EP de 10″'},
 s7:{n:'Single de 7″',d:'45 rpm, con el agujero grande',g:'v',l:'Single de 7″'},
 cd:{n:'CD',d:'Jewel case clásico',g:'c',l:'CD'},
 cd2:{n:'Doble CD',d:'Jewel case doble con dos discos',g:'c',l:'doble CD'},
 dgp:{n:'CD en digipak',d:'Cartón plegable con bandeja de plástico',g:'c',l:'digipak'},
 dgp2:{n:'Doble digipak',d:'Dos bandejas, una en cada lado',g:'c',l:'doble digipak'},
 dig:{n:'Solo digital',d:'Sin soporte físico: solo la portada',g:'d',l:'digital'}
};
/* N×LP (3 a 10): todos los discos juntos en una funda, dentro de la misma caja; el número lo elige quien carga el álbum */
const NLP_MIN=3,NLP_MAX=10,isNlp=f=>/^lp([3-9]|10)$/.test(f);
for(let n=NLP_MIN;n<=NLP_MAX;n++)FMTS['lp'+n]={n:n+'×LP',d:n+' discos en una sola funda, en caja',g:'v',l:n+'×LP'};
const fmtOf=al=>al.digonly?'dig':(al.fmt&&FMTS[al.fmt]?al.fmt:al.cdonly?'cd':'lp');
const fmtDiscs=f=>isNlp(f)?+f.slice(2):f==='lp2'||f==='lp2g'||f==='cd2'||f==='dgp2'?2:1;
const FXCFG={   /* book: la tapa se abre; fz: tamaño respecto del LP; fd: grosor; cd: discos compactos */
 lp2:{book:0,fz:1,fd:0.022,n:2},lp2g:{book:1,fz:1,fd:0.028,n:2},s10:{book:0,fz:.83,fd:0.016,n:1},s7:{book:0,fz:.62,fd:0.014,n:1},
 ...Object.fromEntries(Array.from({length:NLP_MAX-NLP_MIN+1},(_,i)=>i+NLP_MIN).map(n=>['lp'+n,{book:0,fz:1,fd:0.022+0.008*(n-2),n}])),
 dgp:{book:1,fz:.98,fd:0.045,n:1,cd:1},dgp2:{book:1,fz:.98,fd:0.055,n:2,cd:1}};
/* ícono de cada formato (40×40, usa el color del texto) */
function fmtIcon(f){
 if(isNlp(f))f='lpn';
 const d=(x,y,r,h)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="currentColor" opacity=".88"/><circle cx="${x}" cy="${y}" r="${r*.36}" fill="var(--s2)" opacity=".9"/><circle cx="${x}" cy="${y}" r="${h||r*.09}" fill="currentColor"/>`,
  sq=(x,y,w,h)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2.5" fill="none" stroke="currentColor" stroke-width="2"/>`;
 const B={
  lp:d(21,20,13)+sq(4,5,26,30),
  lp2:d(27,20,11)+d(23,20,11)+sq(4,5,24,30),
  lp2g:sq(3,8,17,24)+sq(20,8,17,24)+d(12,18,8)+d(29,18,8),
  lpn:d(29,20,10)+d(26,20,10)+d(23,20,10)+sq(4,5,23,30),
  s10:d(21,21,10)+sq(8,8,24,26),
  s7:`<circle cx="21" cy="21" r="8.5" fill="currentColor" opacity=".88"/><circle cx="21" cy="21" r="3.4" fill="var(--s2)"/>`+sq(10,10,22,22),
  cd:sq(4,6,31,28)+`<circle cx="22" cy="20" r="10" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="22" cy="20" r="2.6" fill="currentColor"/><path d="M7 6v28" stroke="currentColor" stroke-width="2"/>`,
  cd2:sq(7,6,29,28)+sq(3,9,29,28)+`<circle cx="19" cy="23" r="8" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="19" cy="23" r="2.2" fill="currentColor"/>`,
  dgp:sq(3,8,34,24)+`<path d="M20 8v24" stroke="currentColor" stroke-width="2"/><circle cx="29" cy="20" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="29" cy="20" r="1.8" fill="currentColor"/>`,
  dgp2:sq(3,8,34,24)+`<path d="M20 8v24" stroke="currentColor" stroke-width="2"/><circle cx="11.5" cy="20" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="28.5" cy="20" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/>`,
  dig:`<path d="M7 24c3-8 5-8 8 0s5 8 8 0 5-8 8 0" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/><rect x="5" y="9" width="30" height="22" rx="4" fill="none" stroke="currentColor" stroke-width="2"/>`};
 return `<svg viewBox="0 0 40 40" aria-hidden="true">${B[f]||''}</svg>`}
/* chip de la cabecera del álbum */
const fmtChipHtml=al=>{const f=fmtOf(al);if(f==='lp')return '';const m=FMTS[f],tip='FLACo! Local solo indica el formato con el que salió el álbum; puede existir en otros formatos';
 return `<span class="chip fmtb" title="${tip}">${m.g==='v'?esc(m.l):'Salió en '+esc(m.l)}</span>`};
/* discos de la cabecera (los que asoman de la portada) */
function fmtHeroDiscs(al){const f=fmtOf(al);if(f==='dig')return '';const two=fmtDiscs(f)>1,v=vcol(al.vcolor);
 const st=v&&FMTS[f].g==='v'?` style="--vc0:${v[0]};--vc1:${v[1]}"`:'',cl=v&&FMTS[f].g==='v'?' vc':'';
 const gal=FMTS[f].g==='v'&&al.disc;   /* galleta subida: el disco que asoma muestra la imagen real y gira con ella */
 return (two?`<div class="disc d2${cl}"${st}><i></i></div>`:'')+(gal?`<div class="disc gal"><i style="background-image:url('/api/disc/${+al.id}?v=${+al.disc}')"></i></div>`:FMTS[f].g==='v'&&al.center?`<div class="disc lb${cl}"${st}><i style="--lb:url('/api/center/${+al.id}?v=${+al.center}')"></i></div>`:`<div class="disc${cl}"${st}><i></i></div>`)}
/* color de vinilo: [oscuro, base] a partir de #rrggbb */
function vcol(h){if(!/^#[0-9a-f]{6}$/i.test(h||''))return null;const n=parseInt(h.slice(1),16),r=n>>16,g=n>>8&255,b=n&255,k=x=>Math.round(x*.5);
 return [`rgb(${k(r)},${k(g)},${k(b)})`,`rgb(${r},${g},${b})`]}
const VCOLS=[['','Negro'],['#b3261e','Rojo'],['#d9622b','Naranja'],['#e0b628','Amarillo'],['#2e8b57','Verde'],['#2a6fb5','Azul'],['#7a3fb0','Violeta'],['#d9d4c7','Blanco hueso'],['#c4467d','Rosa']];

/* ---------- selector de formato ---------- */
function fmtDialog(id,al,after){
 const m=$('#modal');let sel=fmtOf(al),col=al.vcolor||'',nlp=isNlp(sel)?+sel.slice(2):4;
 const grp=(t,ks)=>`<div class="fmtgh">${t}</div>`+ks.map(k=>`<button type="button" class="fmto${k===sel?' on':''}" data-f="${k}">${fmtIcon(k)}<div><b>${esc(FMTS[k].n)}</b><span>${esc(FMTS[k].d)}</span></div></button>`).join('');
 const nbox=()=>`<div class="fmto fmtn${isNlp(sel)?' on':''}" data-f="lp${nlp}" role="button" tabindex="0">${fmtIcon('lp'+nlp)}<div><b>${nlp}×LP</b><span>Varios discos en una sola funda, en caja</span></div><span class="fmtst"><button type="button" data-n="-1" aria-label="Un disco menos">−</button><i>${nlp}</i><button type="button" data-n="1" aria-label="Un disco más">+</button></span></div>`;
 const sw=()=>VCOLS.map(([h,n])=>`<button type="button" class="fmtcs ${h?'':'blk '}${(h||'')===(col||'')?'on':''}" data-c="${h}" title="${n}" style="${h?'background:'+h:''}"></button>`).join('')+`<button type="button" class="fmtcs cu${col&&!VCOLS.some(x=>x[0]===col)?' on':''}" data-c="pick" title="Otro color…"></button><input type="color" id="fmtcp" value="${col||'#b3261e'}" hidden>`;
 m.innerHTML=`<div class="mb fmtm"><h3>Formato de salida</h3><p class="fmts">Aquí solo se indica con qué formato salió el álbum; no quiere decir que no exista en otros. Las piezas que ya subiste no se borran: solo dejan de verse si el formato nuevo no las usa.</p><div class="fmtg">${grp('Vinilo',['lp','lp2','lp2g'])}${nbox()}${['s10','s7'].map(k=>grp('',[k]).replace('<div class="fmtgh"></div>','')).join('')}${grp('CD',['cd','cd2','dgp','dgp2'])}${grp('Sin soporte físico',['dig'])}</div><div class="fmtcol" id="fmtcol"><b>Color del vinilo</b>${sw()}</div><div class="mr"><button class="btn" data-m="0">Cancelar</button><button class="btn pri" data-m="1">Guardar</button></div></div>`;
 oc(m,1);
 const colRow=()=>{const r=$('#fmtcol',m);if(r)r.hidden=FMTS[sel].g!=='v'};colRow();
 const done=async ok=>{oc(m,0);m.onclick=null;if(!ok)return;
  try{await post('/api/admin/album/'+id+'/format',{fmt:sel,color:FMTS[sel].g==='v'?col:''});toast('Formato: '+FMTS[sel].n);if(after)after()}catch(e){toast(emsg(e)||'No se pudo guardar')}};
 m.onclick=e=>{const st=e.target.closest('[data-n]'),o=e.target.closest('.fmto');
  if(st){nlp=Math.max(NLP_MIN,Math.min(NLP_MAX,nlp+ +st.dataset.n));sel='lp'+nlp;$$('.fmto',m).forEach(x=>x.classList.remove('on'));$('.fmtn',m).outerHTML=nbox();colRow();return}
  if(o){sel=o.dataset.f;$$('.fmto',m).forEach(x=>x.classList.toggle('on',x===o));colRow();return}
  const c=e.target.closest('.fmtcs');
  if(c){if(c.dataset.c==='pick'){const p=$('#fmtcp',m);p.oninput=()=>{col=p.value;$$('.fmtcs',m).forEach(x=>x.classList.toggle('on',x.dataset.c==='pick'))};p.click();return}
   col=c.dataset.c;$$('.fmtcs',m).forEach(x=>x.classList.toggle('on',x===c));return}
  const b=e.target.closest('[data-m]');if(b)done(b.dataset.m==='1');else if(e.target===m)done(false)}}

/* ---------- visor 3D de los formatos nuevos ---------- */
function fmt3d(id,src,al,ts){
 const f=fmtOf(al),C=FXCFG[f],BOOK=!!C.book,N=C.n,CD=!!C.cd,front=cov('album',id,1000,al.img),ed=!!(S.me&&(S.me.admin||S.me.cust)),prev=document.activeElement,
  touch=matchMedia('(pointer:coarse)').matches,calm=document.body.classList.contains('noanim')||matchMedia('(prefers-reduced-motion: reduce)').matches,
  url=(k,v)=>`/api/${k==='back'?'backcover':k}/${id}?v=${v}`,img=(k)=>`<img src="${url(k,al[k])}" alt="" draggable="false">`,
  spine=esc(al.artist+'  ·  '+al.name),vc=vcol(al.vcolor),
  SL=!BOOK&&!CD&&N>1&&!al.nosleeve,   /* funda interior compartida por todos los discos */
  discTracks=n=>ts.filter(t=>(t.disc||1)===n),
  nDisc=Math.max(1,...ts.map(t=>t.disc||1)),
  /* interior generado cuando no hay arte: ficha del álbum y lista de temas */
  list=(arr)=>arr.slice(0,14).map((t,i)=>`<li><i>${i+1}</i><span>${esc(t.title)}</span></li>`).join('')+(arr.length>14?`<li><i></i><span>+${arr.length-14} más</span></li>`:''),
  linerInfo=()=>`<div class="fxliner"><img class="fxthumb" src="${esc(front)}" alt="" draggable="false"><h3>${esc(al.name)}</h3><p>${esc(al.artist)}${al.year?' · '+esc(al.year):''}</p>${al.descr?`<p style="opacity:.8;line-height:1.35;display:-webkit-box;-webkit-line-clamp:6;-webkit-box-orient:vertical;overflow:hidden">${esc(al.descr)}</p>`:''}<small>FLACo! Local</small></div>`,
  linerTracks=()=>{const ds=[...new Set(ts.map(t=>t.disc||1))].sort((a,b)=>a-b);return `<div class="fxliner">${(ds.length?ds:[1]).map(n=>`<h4>${esc((al.discnames&&al.discnames[n])||(ds.length>1?(CD?'CD ':'DISCO ')+n:'TEMAS'))}</h4><ol>${list(discTracks(n))}</ol>`).join('')}<small>FLACo! Local</small></div>`},
  linerAll=()=>`<div class="fxliner"><h3>${esc(al.name)}</h3><p>${esc(al.artist)}${al.year?' · '+esc(al.year):''}</p><ol>${list(ts)}</ol><small>FLACo! Local</small></div>`,
  art=(solo)=>`<div class="fxart">${img('gate')}</div>`,
  tray=()=>`<div class="fxtray"><div class="fxwell"><div class="fxhub"></div></div></div>`,
  backHtml=()=>(al.back?img('back'):cv3Gen(al,ts,front))+'<i class="fxshine"></i>',
  /* paneles interiores */
  panelL=()=>!BOOK?'':f==='lp2g'?(al.gate?`<div class="fxart">${img('gate')}</div>`:linerInfo()):f==='dgp'?(al.gate?`<div class="fxart">${img('gate')}</div>`:linerAll()):tray(),
  panelR=()=>!BOOK?'':f==='lp2g'?(al.gate?`<div class="fxart">${img('gate')}</div>`:linerTracks()):tray(),
  classL=()=>'fxf fxin l'+(f==='dgp2'?' dk':'')+(f==='dgp'&&al.gate?' solo':''),
  /* lados: cada disco reparte sus temas en dos caras, por duración */
  len=t=>+(t.duration||t.dur)||1,
  sideName=(i,k)=>'ABCDEFGHIJKLMNOPQRST'[i*2+k],
  sideTracks=(i,k)=>{let l=nDisc>=N?discTracks(i+1):ts.slice(Math.ceil(ts.length/N)*i,Math.ceil(ts.length/N)*(i+1));
   const tot=l.reduce((s,t)=>s+len(t),0);let acc=0,cut=0;while(cut<l.length-1&&acc+len(l[cut])/2<tot/2)acc+=len(l[cut++]);
   return k?l.slice(cut):l.slice(0,cut||l.length)},
  /* caras de los discos */
  vFace=(i,side)=>{const a='center'+(2*i+1),b='center'+(2*i+2),keys=i?(side==='f'?[a,'center']:[b,a,'center2','center']):(side==='f'?['center']:['center2','center']),k=keys.find(x=>al[x]),
   lb=k?`<div class="cv3lb"><img src="${url(k,al[k])}" alt="" draggable="false"></div>`:al.disc?'':`<div class="cv3lb g" style="background-image:url('${esc(front)}')"></div>`;
   return `<div class="cv3dk ${side}"><div class="cv3dd${al.disc?' up':''}">${al.disc?`<img src="/api/disc/${id}?v=${al.disc}" alt="" draggable="false">`:''}${lb}${k||al.disc?'':`<b class="fxside">${sideName(i,side==='f'?0:1)}</b>`}</div><i class="cv3ds"></i></div>`},
  cFace=i=>{const k=(i&&al.cdart2)?'cdart2':al.cdart?'cdart':'';
   return `<div class="jwdk f"><div class="jwdd${k?'':' gen'}"${k?'':` style="background-image:url('${esc(front)}')"`}>${k?img(k):`<b>${esc(al.name)}${i?' · CD 2':''}</b>`}</div><i class="jwring"></i></div><div class="jwdk k"><div class="jwdata"></div></div>`},
  slFace=c=>{const b=c==='k'&&al.sleeve2,v=b?al.sleeve2:al.sleeve;return `<div class="cv3sf ${c}${v?' up':''}">${v?`<img src="/api/sleeve${b?'2':''}/${id}?v=${v}" alt="" draggable="false">`:`<div class="cv3pp"><b>${esc(al.name)}</b><span>${esc(al.artist)}</span><small>${N} discos · FLACo! Local</small></div>`}<i class="cv3g"></i></div>`},
  slHtml=()=>slFace('f')+slFace('k'),
  discHtml=()=>Array.from({length:N},(_,i)=>`<div class="fxdisc${vc&&!CD?' col':''}" data-i="${i}">${CD?cFace(i):vFace(i,'f')+vFace(i,'k')}</div>`).join('');
 const el=document.createElement('div');el.id='cv3';el.className='cv3 fx '+f+(CD?' cdk':'')+(calm?' calm':'');
 if(vc){el.style.setProperty('--vc0',vc[0]);el.style.setProperty('--vc1',vc[1])}
 el.style.setProperty('--art',`url("${front}")`);el.style.setProperty('--fz',C.fz);el.style.setProperty('--fd',C.fd);
 el.tabIndex=-1;el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label',FMTS[f].n+' en 3D');
 el.innerHTML=`<div class="cv3w"><div class="cv3fly"><div class="cv3s"><div class="cv3o"><div class="fxm">
   <div class="fxf fxback">${backHtml()}</div>
   ${BOOK?`<div class="fxf fxin r${f==='dgp2'||f==='dgp'?' dk':''}"><div class="fxbody">${panelR()}</div><i class="fxsh"></i></div>`:''}
   <i class="fxe r"></i><i class="fxe l"><span>${spine}</span></i><i class="fxe t"></i><i class="fxe b"></i>
   ${BOOK?`<div class="fxlid"><div class="fxf fxfront"><img src="${esc(front)}" alt="" draggable="false"><i class="fxshine"></i></div><div class="${classL()}"><div class="fxbody">${panelL()}</div><i class="fxsh"></i></div></div>`
    :`<div class="fxf fxfront"><img src="${esc(front)}" alt="" draggable="false"><i class="fxshine"></i></div>`}
   ${SL?`<div class="fxinner">${slHtml()}</div>`:''}${discHtml()}
  </div></div><div class="cv3sh"></div></div></div>
  <button type="button" class="cv3cn" data-cn="1" aria-label="Guardar el disco"><img src="${esc(front)}" alt="" draggable="false"></button>
  <div class="cv3c"><b>${esc(al.name)}</b><span>${esc(al.artist)} · ${esc(FMTS[f].n)}</span></div>
  <div class="cv3b"><button data-cv="flip">Dar vuelta</button><button data-cv="play" hidden></button><button data-cv="step" class="fxstep">${BOOK?'Abrir tapa':'Sacar disco'}</button>${N>1?'<button data-cv="alt" class="fxalt" hidden>Sacar disco 2</button>':''}${SL?'<button data-cv="all" hidden>Guardar funda</button>':''}${BOOK?'<button data-cv="shut" hidden>Cerrar tapa</button>':''}${CD?'<button data-cv="book" hidden>Hojear cuadernillo</button>':''}${ed?'<button data-cv="ed">Personalizar…</button>':''}<button data-cv="close">Cerrar</button></div>
  <div class="cv3h">${touch?'Arrastrá para girar · doble toque para dar vuelta':'Arrastrá para girar · doble clic para dar vuelta'}${BOOK?(touch?' · tocá la tapa para abrirla':' · clic en la tapa para abrirla (o tirá de su borde)'):''} · ${touch?'tocá':'clic en'} ${N>1?'un disco':'el disco'} para sacarlo</div></div>`;
 document.body.appendChild(el);CV3.el=el;
 const slv=src&&src.closest?src.closest('.sleeve'):null;if(slv)slv.classList.add('cv3hold');
 const $e=q=>$(q,el),fly=$e('.cv3fly'),stg=$e('.cv3s'),o=$e('.cv3o'),m=$e('.fxm'),lid=$e('.fxlid'),fr=$e('.fxfront'),
  discs=$$('.fxdisc',el),bStep=$e('.fxstep'),bAlt=$e('.fxalt'),bShut=$e('[data-cv=shut]'),bBook=$e('[data-cv=book]'),bPlay=$e('[data-cv=play]'),slv2=$e('.fxinner'),bAll=$e('[data-cv=all]'),inner=$$('.fxin',el),
  clamp=(v,a,b)=>Math.max(a,Math.min(b,v)),ease=v=>v*v*(3-2*v),lerp=(a,b,t)=>a+(b-a)*t,
  st={rx:calm?0:10,ry:calm?0:-30,bx:0,by:0,hx:0,hy:0,o:0,to:0,s:0,ts:0,sry:0,tsry:0,c:Array(N).fill(0),tc:Array(N).fill(0),cry:Array(N).fill(0),tcry:Array(N).fill(0),raf:0,last:0,down:null,closing:false},
  anyOut=()=>st.tc.findIndex(v=>v>.5),
  paint=()=>{
   const W=stg.offsetWidth||1,D=W*C.fd,T=D*.3,op=ease(st.o),cs=st.c.slice(),sa=SL?st.s:0,cm=Math.max(0,sa,...cs),spread=BOOK?op:0,
    ext=BOOK?1+spread+Math.sin(Math.PI*cm)*1.6:1+Math.sin(Math.PI*cm)*1.6,k=clamp(innerWidth*.94/(W*ext),.3,1),n=Math.round(st.ry/180),loc=st.ry-n*180,
    mx=BOOK?W/2*spread:0;
   stg.style.transform=k<.999?`scale(${k.toFixed(4)})`:'';
   o.style.transform=`rotateX(${st.rx.toFixed(2)}deg) rotateY(${st.ry.toFixed(2)}deg)`;
   m.style.transform=`translateX(${mx.toFixed(1)}px)`;
   if(lid){const z=D/2-T/2;lid.style.transform=`translateZ(${z.toFixed(2)}px) rotateY(${(-180*op).toFixed(2)}deg) translateZ(${(-z).toFixed(2)}px)`}
    discs.forEach((d,i)=>{
    /* vinilo: 1) desliza en su plano por la boca / bolsillo (el cartón lo tapa solo)  2) ya afuera, viene al frente */
    const c=cs[i],a=ease(clamp(c/.55,0,1)),b=ease(clamp((c-.55)/.45,0,1)),dir=BOOK&&i===0?-1:1;let hx,hz,vis=1;
    if(!BOOK){hx=W*.02;hz=D*(i?-.12:.12);vis=0}   /* como en el LP: nada asoma; sale de a un disco */
    else if(!CD){hx=i===0?-W:0;hz=D/2-T-3;vis=0}
    else{hx=C.n===2&&i===0?-W:0;hz=(C.n===2&&i===0?D/2:D/2-T)+1.4;vis=ease(clamp((st.o-.6)/.4,0,1))}
    if(SL){ /* los discos viajan dentro de la funda: asoman escalonados por la boca y salen de a uno */
     const peek=W*(.2-i*Math.min(.05,.17/N)),inx=W*.02+peek*ease(clamp((sa-.6)/.4,0,1)),sx=sa<.55?lerp(W*.02,W,ease(sa/.55)):lerp(W,0,ease((sa-.55)/.45)),
      sz=lerp(0,W*.22,ease(clamp((sa-.55)*3,0,1))),iz=sz+T*.35*(1-2*(i+.5)/N),
      x=c<.55?lerp(sx+inx-W*.02,W,a):lerp(W,0,b),up=ease(clamp(b*3,0,1)),lift=sz+(d.offsetWidth||W)/2*Math.abs(Math.sin(st.cry[i]*c*Math.PI/180))+W*.1,
      z=Math.max(lerp(iz,W*.34,up),lift*up),see=c>.02||sa>.55;
     d.style.transform=`translate3d(${x.toFixed(1)}px,0,${z.toFixed(1)}px) rotateY(${(st.cry[i]*b).toFixed(2)}deg)`;
     d.style.opacity=1;d.style.visibility=see?'':'hidden';d.classList.toggle('is-out',c>.9);return}
    const front=-mx,out=hx+dir*W,
     x=CD?lerp(hx,front,ease(c)):c<.55?lerp(hx,out,a):lerp(out,front,b),
     up=ease(clamp(CD?c*2:b*3,0,1)),
     z0=lerp(hz,W*.22,up),lift=D/2+(d.offsetWidth||W)/2*Math.abs(Math.sin(st.cry[i]*c*Math.PI/180))+4,z=CD?z0:Math.max(z0,lift*up);
    d.style.transform=`translate3d(${x.toFixed(1)}px,0,${z.toFixed(1)}px) rotateY(${(st.cry[i]*c).toFixed(2)}deg)`;
    d.style.opacity=c>.02?1:vis.toFixed(3);
    d.style.visibility=(c>.02||vis>.01)?'':'hidden';d.classList.toggle('is-out',c>.9)});
   if(SL){const a=ease(clamp(sa/.55,0,1)),b=ease(clamp((sa-.55)/.45,0,1)),x=sa<.55?lerp(W*.02,W,a):lerp(W,0,b),z=W*.22*ease(clamp((sa-.55)*3,0,1)),out=Math.max(0,...cs);
    slv2.style.transform=`translate3d(${x.toFixed(1)}px,0,${z.toFixed(1)}px) rotateY(${st.sry.toFixed(2)}deg)`;
    slv2.style.setProperty('--os',(1-ease(clamp((out-.6)/.35,0,1))).toFixed(3));
    slv2.style.visibility=sa>.02&&out<.95?'visible':'hidden'}   /* con un disco afuera, la funda se va como en el LP */
   stg.style.setProperty('--oc',CD?'1':(1-ease(clamp((cm-.6)/.35,0,1))).toFixed(3));   /* vinilo afuera: la funda / gatefold se va, como en el LP */
   stg.style.setProperty('--gx',(50+loc*1.1).toFixed(1)+'%');stg.style.setProperty('--gy',(34-st.rx*1.5).toFixed(1)+'%');stg.style.setProperty('--go',clamp((Math.abs(loc)+Math.abs(st.rx))/60,0,1).toFixed(2));
   stg.style.setProperty('--dg',(st.ry*1.3+st.rx*.8).toFixed(1)+'deg');
   if(BOOK)inner.forEach(x=>x.style.visibility=st.o>.002?'':'hidden');
   el.classList.toggle('out',cm>.97);el.classList.toggle('vo',cm>.9);
   const po=anyOut();if(SL)bAll.hidden=!(st.ts>.5&&po<0);bPlay.hidden=!(po>=0&&!CD&&st.c[po]>.9);
   if(!bPlay.hidden)bPlay.textContent='Escuchar lado '+sideName(po,Math.abs(Math.round(st.cry[po]/180))%2);
   const out=anyOut(),ready=!BOOK||st.to>.5;el.classList.toggle('fo1',out>=0&&!st.closing);
   bStep.textContent=BOOK&&st.to<.5?'Abrir tapa':SL&&st.ts<.5?'Sacar funda':out>=0?'Guardar disco'+(N>1?' '+(out+1):''):N>1?'Sacar disco 1':'Sacar disco';
   if(bAlt){bAlt.hidden=!ready||(SL&&st.ts<.5);bAlt.textContent=out>=0?'Cambiar al disco '+((out+1)%N+1):'Sacar disco 2'}
   if(bShut)bShut.hidden=!(st.to>.5&&out<0)},
  tick=t=>{st.raf=0;if(st.closing)return;const dt=st.last?Math.min(.05,(t-st.last)/1000):.016;st.last=t;let go=0;
   const to=(arr,key,target,sp,eps)=>{const d=target-arr[key];if(Math.abs(d)<eps)arr[key]=target;else{arr[key]+=d*(1-Math.exp(-dt*sp));go=1}};
   if(BOOK&&(!st.down||st.down.mode!=='lid')){if(!(st.to<.5&&Math.max(...st.c)>.04)){const d=st.to-st.o;if(Math.abs(d)<.002)st.o=st.to;else{st.o+=d*(1-Math.exp(-dt*7));go=1}}}
   if(SL){if(!(st.ts<.5&&Math.max(...st.c)>.04))to(st,'s',st.ts,3.6,.002);to(st,'sry',st.tsry,9,.1)}
   for(let i=0;i<N;i++){if(SL?(st.s>.9||st.tc[i]<.5):(!BOOK||st.to<.5||st.o>.9))to(st.c,i,st.tc[i],3.6,.002);to(st.cry,i,st.tcry[i],9,.1)}
   if(!st.down||st.down.mode!=='turn'){const dy=st.by+st.hy-st.ry,dx=st.bx+st.hx-st.rx;if(Math.abs(dy)<.05)st.ry=st.by+st.hy;else{st.ry+=dy*(1-Math.exp(-dt*8));go=1}if(Math.abs(dx)<.05)st.rx=st.bx+st.hx;else{st.rx+=dx*(1-Math.exp(-dt*8));go=1}}
   paint();if(go)st.raf=requestAnimationFrame(tick);else st.last=0},
  kick=()=>{if(calm){if(BOOK)st.o=st.to;st.s=st.ts;st.sry=st.tsry;for(let i=0;i<N;i++){st.c[i]=st.tc[i];st.cry[i]=st.tcry[i]}if(!st.down){st.ry=st.by;st.rx=0}paint();return}if(!st.raf)st.raf=requestAnimationFrame(tick)},
  face=()=>{st.by=Math.round(st.ry/360)*360;st.bx=0},
  buzz=()=>{navigator.vibrate&&navigator.userActivation&&navigator.userActivation.hasBeenActive&&navigator.vibrate(14)},
  pull=v=>{st.ts=v?1:0;st.tsry=st.sry=0;if(!v)st.tc.fill(0);face();buzz();kick()},
  open=v=>{if(!BOOK)return;st.to=v?1:0;if(!v)st.tc.fill(0);face();buzz();kick()},
  take=(i,v)=>{if(v){if(BOOK)st.to=1;if(SL){st.ts=1;st.tsry=st.sry=0}st.tc=st.tc.map((_,j)=>j===i?1:0);st.tcry[i]=st.cry[i]=0}else st.tc[i]=0;face();buzz();kick()},
  step=()=>{if(BOOK&&st.to<.5)open(1);else if(SL&&st.ts<.5)pull(1);else{const out=anyOut();if(out>=0)take(out,0);else take(0,1)}},
  alt=()=>{const out=anyOut();take(out>=0?(out+1)%N:1,1)},
  flip=dir=>{const out=anyOut();if(out>=0)st.tcry[out]+=180*dir;else if(SL&&st.ts>.5)st.tsry+=180*dir;else st.by=(Math.round(st.by/180)+dir)*180;kick()};
 $e('.cv3cn').addEventListener('click',()=>{const out=anyOut();if(out>=0)take(out,0)});
 stg.addEventListener('pointerdown',e=>{if(e.button>0)return;const t=e.target,dk=t.closest('.fxdisc'),onLid=!!t.closest('.fxlid');let mode='turn';
  if(BOOK&&onLid&&anyOut()<0&&Math.abs(st.ry%360)<50){const r=fr.getBoundingClientRect(),opened=st.o>.5;if(opened||e.clientX>r.right-r.width*.2)mode='lid'}
  const pg=t.closest('.fxin');
  st.down={panel:onLid&&st.o>.9?0:pg&&pg.classList.contains('r')?1:-1,mode,x:e.clientX,y:e.clientY,lx:e.clientX,ly:e.clientY,mv:0,o0:st.o,disc:dk?+dk.dataset.i:-1,slv:!!t.closest('.fxinner'),onLid,type:e.pointerType};if(dk)st.hx=st.hy=0;
  try{stg.setPointerCapture(e.pointerId)}catch(x){}el.classList.add('dr');kick()});
 el.addEventListener('pointermove',e=>{const d=st.down;
  if(d){if(Math.hypot(e.clientX-d.x,e.clientY-d.y)>7)d.mv=1;if(!d.mv)return;
   if(d.mode==='lid'){st.o=clamp(d.o0-(e.clientX-d.x)/((stg.offsetWidth||1)*1.5),0,1);st.to=st.o>.5?1:0;paint()}
   else{const dx=e.clientX-d.lx,dy=e.clientY-d.ly,out=anyOut();if(out>=0&&st.c[out]>.97){st.cry[out]+=dx*.6;st.tcry[out]=st.cry[out]}else if(SL&&st.s>.97){st.sry+=dx*.6;st.tsry=st.sry}else{st.ry+=dx*.55;st.rx=clamp(st.rx-dy*.35,-55,55)}paint()}
   d.lx=e.clientX;d.ly=e.clientY;return}
  if(e.pointerType==='mouse'&&!calm){const q=(st.to>.5?.4:1)*(e.target.closest&&e.target.closest('.fxdisc')?.3:1);st.hy=(e.clientX/innerWidth-.5)*28*q;st.hx=-(e.clientY/innerHeight-.5)*22*q;kick()}});
 let tapT=0,tapTimer=0;
 const up=e=>{const d=st.down;if(!d)return;st.down=null;el.classList.remove('dr');try{stg.releasePointerCapture(e.pointerId)}catch(x){}
  if(d.mv||e.type==='pointercancel'){if(d.mv&&d.mode==='turn'){const out=anyOut();if(out>=0&&st.c[out]>.97)st.tcry[out]=Math.round(st.cry[out]/180)*180;else if(SL&&st.s>.97)st.tsry=Math.round(st.sry/180)*180;else{st.by=Math.round(st.ry/180)*180;st.bx=0}}else if(d.mode==='lid'&&d.mv)open(st.o>.5);
   if(d.type!=='mouse')st.hx=st.hy=0;kick();return}
  const n=Date.now();if(n-tapT<300){clearTimeout(tapTimer);tapT=0;flip(1);return}tapT=n;
  tapTimer=setTimeout(()=>{if(st.closing||Math.abs(st.by%360)>1)return;
   const out=anyOut();
   if(d.disc>=0&&(!BOOK||st.o>.9||st.c[d.disc]>.5))take(d.disc,st.tc[d.disc]<.5);
   else if(BOOK&&!CD&&out<0&&d.panel>=0&&st.o>.9)take(d.panel,1);
   else if(BOOK&&d.onLid&&out<0)open(st.to<.5);
   else if(SL){if(out>=0)take(out,0);else if(st.ts<.5)pull(1);else if(d.slv)take(0,1)}
   else if(!BOOK&&out<0)take(0,1);
   else if(out>=0&&d.disc<0)take(out,0)},260)};
 stg.addEventListener('pointerup',up);stg.addEventListener('pointercancel',up);
 el.addEventListener('pointerleave',()=>{if(!st.down){st.hx=st.hy=0;kick()}});
 el.addEventListener('wheel',e=>e.preventDefault(),{passive:false});
 const flyTo=r=>{const a=fr.getBoundingClientRect(),fl=fly.getBoundingClientRect(),s=r.width/(a.width||1);
  return `translate(${(r.left+r.width/2-(fl.left+fl.width/2)-(a.left+a.width/2-fl.left-fl.width/2)*s).toFixed(1)}px,${(r.top+r.height/2-(fl.top+fl.height/2)-(a.top+a.height/2-fl.top-fl.height/2)*s).toFixed(1)}px) scale(${s.toFixed(4)})`};
 const close=quick=>{if(st.closing)return;st.closing=true;cancelAnimationFrame(st.raf);clearTimeout(tapTimer);document.removeEventListener('keydown',kd,true);removeEventListener('hashchange',hc);removeEventListener('resize',paint);
  const done=()=>{el.remove();if(src)src.style.visibility='';if(slv)slv.classList.remove('cv3hold');CV3.el=null;try{prev&&prev.focus&&prev.focus()}catch(x){}};
  el.classList.remove('on');
  if(quick!==true&&!calm&&src&&src.isConnected&&st.o<.05&&Math.max(st.s,...st.c)<.05){st.ry=st.rx=0;paint();fly.style.transition='transform .42s cubic-bezier(.5,0,.2,1)';fly.style.transform=flyTo(src.getBoundingClientRect())}
  setTimeout(done,quick===true||calm?0:400)};
 const hc=()=>close(true);
 const kd=e=>{
  if($('#cfm')||$('#cropm')||$('#bkr')||$('#menu').classList.contains('open')||($('#modal')&&$('#modal').classList.contains('open')))return;
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close()}
  else if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();e.stopPropagation();flip(e.key==='ArrowRight'?1:-1)}
  else if((e.key==='v'||e.key==='V')&&!e.ctrlKey&&!e.metaKey&&!e.altKey){e.preventDefault();e.stopPropagation();step()}
  else if(CD&&(e.key==='b'||e.key==='B')&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&bkList(al).length){e.preventDefault();e.stopPropagation();bkReader(id,al)}};
 document.addEventListener('keydown',kd,true);addEventListener('hashchange',hc);addEventListener('resize',paint);
 /* edición de piezas (admins y personalizadores) */
 const NM={back:['Contraportada','Contraportada del álbum'],center:['Centro (lado A)','Centro del vinilo, lado A'],center2:['Centro (lado B)','Centro del vinilo, lado B'],center3:['Centro del disco 2 (lado C)','Centro del disco 2, lado C'],center4:['Centro del disco 2 (lado D)','Centro del disco 2, lado D'],disc:['Galleta entera','Galleta entera del vinilo'],sleeve:['Funda interior (frente)','Funda interior, frente'],sleeve2:['Funda interior (dorso)','Funda interior, dorso'],
   gate:['Interior','Interior del '+(f==='lp2g'?'gatefold (imagen ancha, el doble de ancha que alta)':'digipak')],cdart:['Cara del CD','Cara del CD'],cdart2:['Cara del CD 2','Cara del CD 2']},
  moreCenters=()=>{for(let i=5;i<=2*N;i++){const d=Math.ceil(i/2),l='ABCDEFGHIJKLMNOPQRST'[i-1];NM['center'+i]=['Centro del disco '+d+' (lado '+l+')','Centro del disco '+d+', lado '+l]}},
  redraw=()=>{if(slv2)slv2.innerHTML=slHtml();const nu=document.createElement('div');nu.innerHTML=discHtml();discs.forEach((d,i)=>{d.innerHTML=nu.children[i].innerHTML});
   $e('.fxback').innerHTML=backHtml();const pl=$e('.fxin.l .fxbody'),pr=$e('.fxin.r .fxbody');if(pl)pl.innerHTML=panelL();if(pr)pr.innerHTML=panelR();
   const g=$e('.fxin.l');if(g)g.classList.toggle('solo',f==='dgp'&&!!al.gate);paint()},
  put=async k=>{try{const fl=await pickImage(k==='back'?null:{ar:k==='gate'&&f==='lp2g'?2:1,title:NM[k][1]});if(!fl)return;toast('Subiendo…');const j=await upImg(`/api/admin/album/${id}/${k}`,fl);al[k]=j.v||Date.now()/1000|0;redraw();toast(NM[k][0]+' actualizado')}catch(x){toast(emsg(x)||'No se pudo subir')}},
  del=async k=>{try{await rm(`/api/admin/album/${id}/${k}`);al[k]=0;redraw();toast(NM[k][0]+' quitado')}catch(x){toast(emsg(x)||'No se pudo quitar')}},
  bkRefresh=()=>{if(bBook){bBook.hidden=!bkList(al).length;bBook.textContent='Hojear cuadernillo ('+bkList(al).length+')'}},
  edit=b=>{moreCenters();const r=b.getBoundingClientRect(),items=[];
   const ks=['back'].concat(CD?['cdart'].concat(N>1?['cdart2']:[]):['center','center2'].concat(N>1?Array.from({length:2*N-2},(_,i)=>'center'+(i+3)):[]).concat(['disc']).concat(SL?['sleeve','sleeve2']:[])).concat(BOOK&&(f==='lp2g'||f==='dgp')?['gate']:[]);
   ks.forEach((k,i)=>{if(i)items.push({sep:i===1?1:0});items.push({label:'Subir '+NM[k][0].toLowerCase()+'…',icon:'albums',fn:()=>put(k)});if(al[k])items.push({label:'Quitar '+NM[k][0].toLowerCase(),icon:'x',danger:1,fn:()=>del(k)})});
   if(CD)items.push({sep:1},{label:bkList(al).length?'Cuadernillo: '+bkList(al).length+' páginas…':'Agregar páginas del cuadernillo…',icon:'albums',fn:()=>bkManage(id,al,bkRefresh)});
   items.push({sep:1},{label:'Cambiar formato de salida…',icon:'albums',fn:()=>fmtDialog(id,al,()=>{close(true);setTimeout(()=>{cover3d(id,src);cdRefresh()},90)})});
   menu(items,r.left,r.bottom+4)};
 el.addEventListener('click',e=>{const b=e.target.closest('[data-cv]');
  if(b){e.stopPropagation();const k=b.dataset.cv;if(k==='flip')flip(1);else if(k==='play'){const o=anyOut();if(o>=0){const s=Math.abs(Math.round(st.tcry[o]/180))%2;setQueue(sideTracks(o,s).slice(),0);toast('Lado '+sideName(o,s))}}else if(k==='step')step();else if(k==='alt')alt();else if(k==='all')pull(0);else if(k==='shut')open(0);else if(k==='book')bkReader(id,al);else if(k==='close')close();else if(k==='ed')edit(b);return}
  if(e.target===el||e.target.classList.contains('cv3w'))close()});
 bkRefresh();paint();
 if(!calm&&src&&src.isConnected&&src.getBoundingClientRect().width>8){const ry=st.ry,rx=st.rx;st.ry=st.rx=0;paint();fly.style.transition='none';fly.style.transform=flyTo(src.getBoundingClientRect());st.ry=ry*.01;st.rx=rx*.01;void fly.offsetWidth;
  fly.style.transition='transform .6s cubic-bezier(.2,.85,.25,1)';fly.style.transform='none';src.style.visibility='hidden'}
 requestAnimationFrame(()=>{el.classList.add('on');kick()});
 try{el.focus({preventScroll:true})}catch(x){}}

/* ayudas del selector y de «Subir piezas» */
const fmtCur=id=>S.view.kind==='album'&&S.view.id===id?(S.view.fmt||'lp'):S.view.kind==='pend'?((PD.items.find(e=>e.kind==='album'&&e.id===id)||{}).fmt||'lp'):'lp';
function fmtExtraPieces(id){const f=fmtCur(id),r=[];
 if(FMTS[f].g==='v')for(let i=3;i<=2*fmtDiscs(f);i++)r.push(['center'+i,'Centro del disco '+Math.ceil(i/2)+', lado '+'ABCDEFGHIJKLMNOPQRST'[i-1]]);
 if(f==='lp2g'||f==='dgp')r.push(['gate',f==='lp2g'?'Interior del gatefold (ancho)':'Interior del digipak']);
return r}
async function fmtOpen(id){try{const d=await api('/api/album/'+id);fmtDialog(id,d.album,cdRefresh)}catch(e){toast('No se pudo abrir el selector')}}
