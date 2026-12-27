/* ---------- álbumes «solo salió en CD»: marca y visor 3D de jewel case ----------
   Tocar la tapa la abre (o se tira de su borde derecho), tocar el CD lo saca al centro, doble clic da vuelta.
   Usa CV3, cv3Gen y las clases .cv3 del visor de vinilo (modern.html). */
const CDT={cdart:'Cara del CD',cdart2:'Cara del CD 2',cdbook:'Interior del cuadernillo',cdinlay:'Lámina bajo el CD'};
const cdIs=id=>S.view.kind==='album'&&S.view.id===id?!!S.view.cd:S.view.kind==='pend'&&PD.items.some(e=>e.kind==='album'&&e.id===id&&e.cdonly);
const cdRefresh=()=>{if(S.view.kind==='pend')pdLoad(true,true);else if(S.view.kind==='album')route()};
async function cdSet(id,on,after){try{await post('/api/admin/album/'+id+'/cdonly',{on});toast(on?'Marcado: salió en CD':'Formato «CD» quitado');if(after)after()}catch(e){toast(emsg(e)||'No se pudo guardar')}}
async function cdAsk(id,after,name){if(!await confirm2('El visor 3D lo muestra como un jewel case con su CD y ya no se piden las piezas de vinilo (las que haya subidas no se borran). Aquí solo se indica el formato de salida: no significa que no exista en otros formatos. Lo podés quitar cuando quieras.',{title:'¿El formato de salida de este álbum fue el CD?'+(name?' ('+name+')':''),ok:'Sí, salió en CD'}))return;await cdSet(id,true,after)}
/* «solo digital»: no es un soporte físico (ni vinilo ni caja de CD); se muestra solo la portada y no se piden piezas físicas */
const digIs=id=>S.view.kind==='album'&&S.view.id===id?!!S.view.dig:S.view.kind==='pend'&&PD.items.some(e=>e.kind==='album'&&e.id===id&&e.digonly);
async function digSet(id,on,after){try{await post('/api/admin/album/'+id+'/digonly',{on});toast(on?'Marcado: salió en digital':'Formato «digital» quitado');if(after)after()}catch(e){toast(emsg(e)||'No se pudo guardar')}}
async function digAsk(id,after,name){if(!await confirm2('Se muestra solo la portada (sin vinilo ni jewel case) y no se piden piezas físicas: las que haya subidas no se borran. Lo podés quitar cuando quieras. Si estaba marcado «salió en CD», se cambia por esta marca.',{title:'¿El formato de salida de este álbum fue solo digital?'+(name?' ('+name+')':''),ok:'Sí, salió en digital'}))return;await digSet(id,true,after)}
function cdMenu(cover,uncover,bk){const it=[{label:'Cambiar portada',icon:'albums',fn:cover},{label:'Volver a la portada original',icon:'x',fn:uncover}];
 [['back','contraportada'],['cdart','cara del CD'],['cdbook','interior del cuadernillo'],['cdinlay','lámina bajo el CD']].forEach(([k,n])=>it.push({sep:1},{label:'Subir '+n+'…',icon:'albums',fn:()=>bk(k,0)},{label:'Quitar '+n,icon:'x',fn:()=>bk(k,1)}));return it}
function jewel3d(id,src,al,ts){
 const front=(al.x&&al.x.front)||cov('album',id,1000,al.img),ed=!al.x&&!!(S.me&&(S.me.admin||S.me.cust)),prev=document.activeElement,touch=matchMedia('(pointer:coarse)').matches,
  calm=document.body.classList.contains('noanim')||matchMedia('(prefers-reduced-motion: reduce)').matches,
  img=(r,v)=>`<img src="${al.x?al.x[r]:`/api/${r}/${id}?v=${v}`}" alt="" draggable="false">`,
  spine=esc(al.artist+'  ·  '+al.name),
  backHtml=()=>al.back?`<div class="jwbart full">${img('backcover',al.back)}</div><i class="jwshine"></i>`:`<div class="jwbart">${cv3Gen(al,ts,front)}</div><div class="jwsp l"><span>${spine}</span></div><div class="jwsp r"><span>${spine}</span></div><i class="jwshine"></i>`,
  bookHtml=()=>al.cdbook?img('cdbook',al.cdbook):bkList(al).length?`<img src="${bkSrc(id,bkList(al).length,bkList(al)[bkList(al).length-1],640)}" alt="" draggable="false">`:cv3Gen(al,ts,front),
  trayHtml=()=>`${al.cdinlay?img('cdinlay',al.cdinlay):''}<div class="jwwell"><div class="jwhub"></div></div><i class="jwrib"></i>`,
  two=al.fmt==='cd2',cdk=i=>i&&al.cdart2?'cdart2':al.cdart?'cdart':'',
  cdHtml=(i=0)=>`<div class="jwdk f"><div class="jwdd${cdk(i)?'':' gen'}"${cdk(i)?'':` style="background-image:url('${esc(front)}')"`}>${cdk(i)?img(cdk(i),al[cdk(i)]):`<b>${esc(al.name)}${i?' · CD 2':''}</b>`}</div><i class="jwring"></i></div><div class="jwdk k"><div class="jwdata"></div></div>`;
 const el=document.createElement('div');el.id='cv3';el.className='cv3 jw'+(two?' two':'')+(calm?' calm':'');if(al.back){el.classList.add('hasbk');el.style.setProperty('--bk',`url(${al.x?al.x.backcover:`/api/backcover/${id}?v=${al.back}`})`)}el.tabIndex=-1;el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label','Caja del CD en 3D');
 el.innerHTML=`<div class="cv3w"><div class="cv3fly"><div class="cv3s"><div class="cv3o"><div class="jwm">
   <div class="jwf jwtray">${trayHtml()}</div><div class="jwf jwback">${backHtml()}</div>
   <i class="jwe r"></i><i class="jwe l"><span>${spine}</span></i><i class="jwe t"></i><i class="jwe b"></i>
   ${two?`<div class="jwcd jwcd2">${cdHtml(1)}</div>`:''}<div class="jwflap">${two?'<div class="jwf jwfl"><div class="jwwell"><div class="jwhub"></div></div><i class="jwrib"></i></div><div class="jwf jwfl b"></div>':''}<div class="jwcd">${cdHtml()}</div></div>
   <div class="jwlid"><div class="jwf jwfront"><div class="jwart"><img src="${esc(front)}" alt="" draggable="false"></div><i class="jwrib"></i><i class="jwshine"></i></div>
    <div class="jwf jwin"><div class="jwart">${bookHtml()}</div><i class="jwrib"></i><i class="jwtab a l"></i><i class="jwtab a r"></i><i class="jwtab b l"></i><i class="jwtab b r"></i></div></div>
  </div></div><div class="cv3sh"></div></div></div>
  <div class="cv3c"><b>${esc(al.name)}</b><span>${esc(al.artist)}</span></div>
  <div class="cv3b"><button data-cv="flip">Dar vuelta</button><button data-cv="step" class="jwstep">Abrir caja</button>${two?'<button data-cv="alt" class="jwalt" hidden>Sacar CD 2</button>':''}<button data-cv="shut" hidden>Cerrar caja</button><button data-cv="book" hidden>Hojear cuadernillo</button>${ed?'<button data-cv="ed">Personalizar…</button>':''}${al.play?'<button data-cv="play">▶ Reproducir</button>':''}<button data-cv="close">Cerrar</button></div>
  <div class="cv3h">${touch?'Arrastrá para girar · tocá la tapa para abrirla · tocá el CD para sacarlo · doble toque para dar vuelta':'Arrastrá para girar · clic en la tapa para abrirla (o tirá de su borde) · clic en el CD para sacarlo · doble clic para dar vuelta'}</div></div>`;
 document.body.appendChild(el);CV3.el=el;
 if(al.x&&al.x.spine){el.querySelectorAll('.jwe.l,.jwe.r,.jwsp').forEach(n=>{n.style.background=`center/100% 100% url("${al.x.spine}")`;n.textContent=''})}
 const slv=src&&src.closest?src.closest('.sleeve'):null;if(slv)slv.classList.add('cv3hold');
 const $e=q=>$(q,el),fly=$e('.cv3fly'),stg=$e('.cv3s'),o=$e('.cv3o'),m=$e('.jwm'),lid=$e('.jwlid'),cd=$e('.jwcd:not(.jwcd2)'),flap=$e('.jwflap'),cd2=two?$e('.jwcd2'):null,art=$e('.jwfront .jwart'),box=$e('.jwfront'),boxed=!!(src&&src.classList&&src.classList.contains('jc')),bStep=$e('.jwstep'),bShut=$e('[data-cv=shut]'),bBook=$e('[data-cv=book]'),bAlt=two?$e('.jwalt'):null,
  /* proporción real de la lámina subida (--ia, para no estirarla) y ancho del doblez según ella (150×118 mm ≈ 1,27 → 6,5 mm por lado) */
  bkFit=()=>{if(!al.back)return;const im=new Image();im.onload=()=>{const a=im.naturalWidth/(im.naturalHeight||1);if(a>0){const f=Math.max(0,Math.min(.0433,(1-1.161/a)/2));el.style.setProperty('--ia',a.toFixed(4));el.style.setProperty('--fs',f.toFixed(4));el.classList.toggle('nofold',f<.004)}};im.src=`${al.x?al.x.backcover:`/api/backcover/${id}?v=${al.back}`}`},
  bkSet=()=>{bkFit();el.classList.toggle('hasbk',!!al.back);if(!al.back)el.classList.remove('nofold');if(al.back)el.style.setProperty('--bk',`url(${al.x?al.x.backcover:`/api/backcover/${id}?v=${al.back}`})`);else el.style.removeProperty('--bk')},
  inner=[$e('.jwtray'),$e('.jwin'),flap].concat(cd2?[cd2]:[]),clamp=(v,a,b)=>Math.max(a,Math.min(b,v)),ease=v=>v*v*(3-2*v),
  /* o: tapa (0 cerrada, 1 abierta) · c: CD (0 en la bandeja, 1 afuera) */
  st={c2:0,tc2:0,cry2:0,tcry2:0,rx:calm?0:10,ry:calm?0:-30,bx:0,by:0,hx:0,hy:0,o:0,to:0,c:0,tc:0,cry:0,tcry:0,raf:0,last:0,down:null,closing:false};
 const paint=()=>{
  const W=stg.offsetWidth||1,H=stg.offsetHeight||1,D=W*(two?.105:.07),T=W*.02,op=ease(st.o),c1=ease(st.c),c2=ease(st.c2),c=Math.max(c1,c2),spread=op*(1-c),
   k=clamp(innerWidth*.95/(W*(1+spread)),.3,1),n=Math.round(st.ry/180),loc=st.ry-n*180;
  stg.style.transform=k<.999?`scale(${k.toFixed(4)})`:'';
  o.style.transform=`rotateX(${st.rx.toFixed(2)}deg) rotateY(${st.ry.toFixed(2)}deg)`;
  m.style.transform=`translateX(${(W/2*spread).toFixed(1)}px)`;   /* abierta: la bisagra queda al medio */
  const z=D/2-T/2;
  lid.style.transform=`translateZ(${z}px) rotateY(${(-180*op).toFixed(2)}deg) translateZ(${-z}px)`;
  /* el CD sale de la bandeja, se adelanta y queda en el centro */
  const pose=(cc,cry,dz)=>`translate3d(${(W*.048*(1-cc)).toFixed(1)}px,0,${(D*(.17+dz)*(1-cc)+Math.sin(Math.PI*cc)*W*.3).toFixed(1)}px) rotateY(${(cry*cc).toFixed(2)}deg)`;
  /* doble: el CD 1 va en una bandeja plástica con bisagra; al levantarla queda a la vista el CD 2 */
  const fl=ease(clamp(c2*2,0,1)),c2p=ease(clamp(c2*2-1,0,1)),zp=D*.35+1;
  flap.style.transform=two?`translateZ(${zp.toFixed(1)}px) rotateY(${(-180*fl).toFixed(2)}deg) translateZ(${(-zp).toFixed(1)}px)`:'';
  cd.style.transform=pose(c1,st.cry,two?.1:0);cd.style.opacity=two&&c2>.02?clamp(1-(c2-.5)/.4,0,1).toFixed(3):1;
  if(cd2){cd2.style.transform=pose(c2p,st.cry2,-.04);cd2.style.opacity=c2>.02?1:clamp(1-(c-.35)/.6,0,1)}
  stg.style.setProperty('--oc',clamp(1-(c-.35)/.6,0,1).toFixed(3));
  stg.style.setProperty('--gx',(50+loc*1.1).toFixed(1)+'%');stg.style.setProperty('--dg',(st.ry*1.4+st.rx+st.cry*c).toFixed(1)+'deg');
  inner.forEach(x=>x.style.visibility=st.o>.002?'':'hidden');
  el.classList.toggle('out',c>.97);el.classList.toggle('vo',c>.9);
  $$('.jwf,.jwe',el).forEach(x=>{if(!inner.includes(x))x.style.visibility=c>.97?'hidden':''});
  if(c>.97){$e('.jwtray').style.visibility=$e('.jwin').style.visibility='hidden'}
  const o2=st.tc2>.5,lb=st.to<.5?'Abrir caja':o2?'Guardar CD 2':st.tc<.5?(two?'Sacar CD 1':'Sacar CD'):(two?'Guardar CD 1':'Guardar CD');if(bStep.textContent!==lb)bStep.textContent=lb;bShut.hidden=!(st.to>.5&&st.tc<.5&&st.tc2<.5);
  if(bAlt){bAlt.hidden=st.to<.5;bAlt.textContent=o2?'Cambiar al CD 1':st.tc>.5?'Cambiar al CD 2':'Sacar CD 2'}};
 const tick=t=>{st.raf=0;if(st.closing)return;const dt=st.last?Math.min(.05,(t-st.last)/1000):.016;st.last=t;let go=0;
  const to=(key,target,sp,eps)=>{const d=target-st[key];if(Math.abs(d)<eps)st[key]=target;else{st[key]+=d*(1-Math.exp(-dt*sp));go=1}};
  if(!st.down||st.down.mode!=='lid'){if(!(st.to<.5&&Math.max(st.c,st.c2)>.04))to('o',st.to,7,.002)}   /* la tapa espera a que el CD vuelva a la bandeja */
  if(st.to<.5||st.o>.9){to('c',st.tc,7,.002);to('c2',st.tc2,7,.002)}
  to('cry',st.tcry,9,.1);to('cry2',st.tcry2,9,.1);
  if(!st.down||st.down.mode!=='turn'){to('ry',st.by+st.hy,8,.05);to('rx',st.bx+st.hx,8,.05)}
  paint();if(go)st.raf=requestAnimationFrame(tick);else st.last=0};
 const kick=()=>{if(calm){st.o=st.to;st.c=st.tc;st.c2=st.tc2;st.cry2=st.tcry2;st.cry=st.tcry;if(!st.down){st.ry=st.by;st.rx=0}paint();return}if(!st.raf)st.raf=requestAnimationFrame(tick)};
 const face=()=>{st.by=Math.round(st.ry/360)*360;st.bx=0};   /* abrir o sacar siempre se ve de frente */
 const open=v=>{st.to=v?1:0;if(!v)st.tc=st.tc2=0;face();navigator.vibrate&&navigator.userActivation&&navigator.userActivation.hasBeenActive&&navigator.vibrate(14);kick()};
 const take=(v,i)=>{if(i===2){st.tc2=v?1:0;if(v){st.tc=0;st.to=1;st.tcry2=st.cry2=0}else st.tcry2=Math.round(st.cry2/360)*360}else{st.tc=v?1:0;if(v){st.tc2=0;st.to=1;st.tcry=st.cry=0}else st.tcry=Math.round(st.cry/360)*360}face();navigator.vibrate&&navigator.userActivation&&navigator.userActivation.hasBeenActive&&navigator.vibrate(14);kick()};
 const step=()=>{if(st.to<.5)open(1);else if(st.tc2>.5)take(0,2);else if(st.tc<.5)take(1);else take(0)};
 const alt=()=>{if(st.tc2>.5)take(1);else take(1,2)};
 const flip=dir=>{if(st.tc2>.5)st.tcry2+=180*dir;else if(st.tc>.5)st.tcry+=180*dir;else st.by=(Math.round(st.by/180)+dir)*180;kick()};
 stg.addEventListener('pointerdown',e=>{if(e.button>0)return;const t=e.target,onCd=!!t.closest('.jwcd'),onLid=!!t.closest('.jwlid');
  let mode='turn';
  if(onLid&&st.tc<.5&&Math.abs(st.ry%360)<50){const r=art.getBoundingClientRect(),opened=st.o>.5;if(opened||e.clientX>r.right-r.width*.2)mode='lid'}
  st.down={mode,x:e.clientX,y:e.clientY,lx:e.clientX,ly:e.clientY,mv:0,o0:st.o,part:onCd?'cd':onLid?'lid':t.closest('.jwtray')?'tray':'',type:e.pointerType};if(onCd)st.hx=st.hy=0;
  try{stg.setPointerCapture(e.pointerId)}catch(x){}el.classList.add('dr');kick()});
 el.addEventListener('pointermove',e=>{const d=st.down;
  if(d){if(Math.hypot(e.clientX-d.x,e.clientY-d.y)>7)d.mv=1;if(!d.mv)return;
   if(d.mode==='lid'){st.o=clamp(d.o0-(e.clientX-d.x)/((stg.offsetWidth||1)*1.5),0,1);st.to=st.o>.5?1:0;paint()}
   else{const dx=e.clientX-d.lx,dy=e.clientY-d.ly;if(st.c>.97){st.cry+=dx*.6;st.tcry=st.cry}else{st.ry+=dx*.55;st.rx=clamp(st.rx-dy*.35,-55,55)}paint()}
   d.lx=e.clientX;d.ly=e.clientY;return}
  if(e.pointerType==='mouse'&&!calm){const q=(st.to>.5?.4:1)*(e.target.closest&&e.target.closest('.jwcd')?.3:1);st.hy=(e.clientX/innerWidth-.5)*28*q;st.hx=-(e.clientY/innerHeight-.5)*22*q;kick()}});
 let tapT=0,tapTimer=0;
 const up=e=>{const d=st.down;if(!d)return;st.down=null;el.classList.remove('dr');try{stg.releasePointerCapture(e.pointerId)}catch(x){}
  if(d.mv||e.type==='pointercancel'){if(d.mv&&d.mode==='turn'){if(st.c>.97)st.tcry=Math.round(st.cry/180)*180;else{st.by=Math.round(st.ry/180)*180;st.bx=0}}else if(d.mode==='lid'&&d.mv)open(st.o>.5);
   if(d.type!=='mouse')st.hx=st.hy=0;kick();return}
  /* toque sin arrastrar: esperamos un instante por si es doble (dar vuelta) */
  const n=Date.now();if(n-tapT<300){clearTimeout(tapTimer);tapT=0;flip(1);return}tapT=n;
  tapTimer=setTimeout(()=>{if(st.closing||Math.abs(st.by%360)>1)return;
   if(d.part==='cd'&&st.o>.9)take(st.tc<.5);else if(d.part==='lid'&&st.tc<.5)open(st.to<.5);else if(d.part==='tray'&&st.tc>.5)take(0)},260)};
 stg.addEventListener('pointerup',up);stg.addEventListener('pointercancel',up);
 el.addEventListener('pointerleave',()=>{if(!st.down){st.hx=st.hy=0;kick()}});
 el.addEventListener('wheel',e=>e.preventDefault(),{passive:false});
 const flyTo=(r)=>{const a=(boxed?box:art).getBoundingClientRect(),f=fly.getBoundingClientRect(),s=r.width/(a.width||1);
  return `translate(${(r.left+r.width/2-(f.left+f.width/2)-(a.left+a.width/2-f.left-f.width/2)*s).toFixed(1)}px,${(r.top+r.height/2-(f.top+f.height/2)-(a.top+a.height/2-f.top-f.height/2)*s).toFixed(1)}px) scale(${s.toFixed(4)})`};
 const close=quick=>{if(st.closing)return;st.closing=true;cancelAnimationFrame(st.raf);clearTimeout(tapTimer);document.removeEventListener('keydown',kd,true);removeEventListener('hashchange',hc);removeEventListener('resize',paint);
  const done=()=>{el.remove();if(src)src.style.visibility='';if(slv)slv.classList.remove('cv3hold');CV3.el=null;try{prev&&prev.focus&&prev.focus()}catch(x){}};
  el.classList.remove('on');
  if(quick!==true&&!calm&&src&&src.isConnected&&st.o<.05){st.ry=st.rx=0;paint();fly.style.transition='transform .42s cubic-bezier(.5,0,.2,1)';fly.style.transform=flyTo(src.getBoundingClientRect())}
  setTimeout(done,quick===true||calm?0:400)};
 const hc=()=>close(true);
 const kd=e=>{
  if($('#cfm')||$('#cropm')||$('#bkr')||$('#menu').classList.contains('open')||($('#modal')&&$('#modal').classList.contains('open')))return;
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close()}
  else if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();e.stopPropagation();flip(e.key==='ArrowRight'?1:-1)}
  else if((e.key==='v'||e.key==='V')&&!e.ctrlKey&&!e.metaKey&&!e.altKey){e.preventDefault();e.stopPropagation();step()}
  else if((e.key==='c'||e.key==='C')&&two&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&st.to>.5){e.preventDefault();e.stopPropagation();alt()}
  else if((e.key==='b'||e.key==='B')&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&bkList(al).length){e.preventDefault();e.stopPropagation();bkReader(id,al)}};
 document.addEventListener('keydown',kd,true);addEventListener('hashchange',hc);addEventListener('resize',paint);
 const bkRefresh=()=>{bBook.hidden=!bkList(al).length;bBook.textContent='Hojear cuadernillo ('+bkList(al).length+')';$e('.jwin .jwart').innerHTML=bookHtml()},
  redraw=()=>{bkSet();$e('.jwback').innerHTML=backHtml();$e('.jwin .jwart').innerHTML=bookHtml();$e('.jwtray').innerHTML=trayHtml();cd.innerHTML=cdHtml();if(cd2)cd2.innerHTML=cdHtml(1);bkRefresh();paint()},
  put=async k=>{const T=k==='back'?'Contraportada del álbum':CDT[k];try{const f=await pickImage(k==='back'?null:{ar:1,title:T});if(!f)return;toast('Subiendo…');const j=await upImg(`/api/admin/album/${id}/${k}`,f);al[k]=j.v||Date.now()/1000|0;redraw();toast('Listo')}catch(e){toast(emsg(e)||'No se pudo subir')}},
  del=async k=>{try{await rm(`/api/admin/album/${id}/${k}`);al[k]=0;redraw();toast('Quitada')}catch(e){toast(emsg(e)||'No se pudo quitar')}};
 const edit=b=>{const r=b.getBoundingClientRect(),items=[];
  [['back','contraportada'],['cdart','cara del CD']].concat(two?[['cdart2','cara del CD 2']]:[]).concat([['cdbook','interior del cuadernillo'],['cdinlay','lámina bajo el CD']]).forEach(([k,n])=>{items.push({label:'Subir '+n+'…',icon:'albums',fn:()=>put(k)});if(al[k])items.push({label:'Quitar '+n,icon:'x',danger:1,fn:()=>del(k)})});
  items.push({sep:1},{label:bkList(al).length?'Cuadernillo: '+bkList(al).length+' páginas…':'Agregar páginas del cuadernillo…',icon:'albums',fn:()=>bkManage(id,al,bkRefresh)});
  items.push({sep:1},{label:'Cambiar formato de salida…',icon:'albums',fn:()=>fmtDialog(id,al,()=>{close(true);setTimeout(()=>{cover3d(id,src);cdRefresh()},90)})},{label:'Quitar «salió en CD» (volver al vinilo)',icon:'x',fn:()=>cdSet(id,false,()=>{close(true);setTimeout(()=>{cover3d(id,src);cdRefresh()},90)})});
  menu(items,r.left,r.bottom+4)};
 el.addEventListener('click',e=>{const b=e.target.closest('[data-cv]');
  if(b){e.stopPropagation();const k=b.dataset.cv;if(k==='flip')flip(1);else if(k==='step')step();else if(k==='alt')alt();else if(k==='shut')open(0);else if(k==='book')bkReader(id,al);else if(k==='play'){close();al.play()}else if(k==='close')close();else if(k==='ed')edit(b);return}
  if(e.target===el||e.target.classList.contains('cv3w'))close()});
 bkFit();bkRefresh();paint();
 if(!calm&&src&&src.isConnected&&src.getBoundingClientRect().width>8){const ry=st.ry,rx=st.rx;st.ry=st.rx=0;paint();fly.style.transition='none';fly.style.transform=flyTo(src.getBoundingClientRect());st.ry=ry*.01;st.rx=rx*.01;void fly.offsetWidth;
  fly.style.transition='transform .6s cubic-bezier(.2,.85,.25,1)';fly.style.transform='none';src.style.visibility='hidden'}
 requestAnimationFrame(()=>{el.classList.add('on');kick()});
 try{el.focus({preventScroll:true})}catch(x){}}
