/* ======================= _FLACo!: soportes del contenido extra — arte SVG simple + animacion =======================
   Soportes: reel, LP, 45, cassette, 8 pistas, CD, MiniDisc, MP3 (iPod), pendrive y archivo. Cada uno es un SVG inline plano (viewBox 440x320).
   Las piezas animables llevan atributos data-*: data-spin (gira), data-pack (carrete de cinta), data-arm (brazo), data-pw (ancho segun progreso), data-led, data-txt (tiempo).
   El motor (ugMBind) los mueve con el progreso REAL del reproductor; ugMSvg arma el SVG; ugMInsert hace la animacion de «meter la pieza».
   Claves y orden: MISMOS que UG_MEDIA de ug.py. */
const UGM={};let _ugmU=0;
const UG_MKEYS=['reel','lp','vinyl45','cassette','8track','cd','minidisc','mp3player','usb','file'];
const ugSeed=s=>{let h=7;for(const c of String(s||''))h=(h*31+c.charCodeAt(0))>>>0;return h};
const ugT=(s,n)=>{s=String(s||'');return esc(s.length>n?s.slice(0,Math.max(1,n-1))+'…':s)};
const UGF="'Segoe Script','Bradley Hand','Segoe Print','Comic Sans MS','Chalkboard SE','Noteworthy',cursive";
const UGS="Arial,'Helvetica Neue',sans-serif";
const UGM_MONO="'Courier New',monospace";
const UGP=[['#ece6d4','#c0392b','#f4f0e2'],['#202026','#f1c40f','#ece8d8'],['#c9d3d8','#1e88e5','#f6f6f0'],['#f2eddc','#2e7d32','#fbf8ec'],['#2b2b33','#ec407a','#ece8dc'],['#d9cfc4','#ef6c00','#f7f1e3'],['#3b2f2a','#ffb300','#efe6d0']];
const ugPal=o=>UGP[o.seed%UGP.length];
/* ---------------------------------------------------------------- motor de animacion */
function ugMBind(svg,key){
 const A=(sel,fn)=>[...svg.querySelectorAll(sel)].map(fn);const n=(e,k)=>(e.dataset[k]||'').split(',').map(Number);
 const q={sp:A('[data-spin]',e=>{const a=n(e,'spin');return{e,rpm:a[0],cx:a[1],cy:a[2],a:0}}),
  pk:A('[data-pack]',e=>{const a=e.dataset.pack.split(',');return{e,side:a[0],lo:+a[1],hi:+a[2]}}),
  arm:A('[data-arm]',e=>{const a=n(e,'arm');return{e,a0:a[0],a1:a[1],px:a[2],py:a[3]}}),
  pr:A('[data-prog]',e=>{const a=e.dataset.prog.split(',');return{e,ax:a[0],f:+a[1],t:+a[2]}}),
  pw:A('[data-pw]',e=>{const a=n(e,'pw');return{e,f:a[0],t:a[1]}}),
  led:A('[data-led]',e=>({e,k:e.dataset.led,ph:(ugSeed(e.outerHTML.length+e.getAttribute('x'))%100)/10})),
  vu:A('[data-vu]',e=>{const a=n(e,'vu');return{e,ch:a[0],i:a[1],n:a[2]}}),
  ndl:A('[data-ndl]',e=>{const a=n(e,'ndl');return{e,px:a[0],py:a[1],lo:a[2],hi:a[3],ch:a[4]||0}}),
  txt:A('[data-txt]',e=>({e,k:e.dataset.txt,last:''})),
  pat:A('[data-pat]',e=>{const a=e.dataset.pat.split(',');return{e,ax:a[0],sp:+a[1],o:0}}),
  key:A('[data-key]',e=>({e,i:+e.dataset.key}))};
 const m=UGM[key]||{};
 const lvl=(ch,s)=>s.v<.05?0:Math.max(0,Math.min(1,s.v*(.3+.5*(.5+.5*Math.sin(s.t*6.7+ch*1.9)*Math.sin(s.t*2.9+ch*.7))+.17*Math.sin(s.t*17+ch*3))));
 return s=>{
  const mv=s.v>.002;
  if(mv)for(const k of q.sp){k.a=(k.a+k.rpm*6*s.v*s.dt)%360;k.e.setAttribute('transform','rotate('+k.a.toFixed(2)+' '+k.cx+' '+k.cy+')')}
  for(const k of q.pk)k.e.setAttribute('r',(k.lo+(k.hi-k.lo)*(k.side==='L'?1-s.p:k.side==='R'?s.p:1)).toFixed(2));
  for(const k of q.arm)k.e.setAttribute('transform','rotate('+(k.a0+(k.a1-k.a0)*s.p).toFixed(2)+' '+k.px+' '+k.py+')');
  for(const k of q.pr){const d=(k.f+(k.t-k.f)*s.p).toFixed(2);k.e.setAttribute('transform',k.ax==='x'?'translate('+d+' 0)':'translate(0 '+d+')')}
  for(const k of q.pw)k.e.setAttribute('width',Math.max(0,k.f+(k.t-k.f)*s.p).toFixed(2));
  for(const k of q.led){const o=k.k==='play'?(s.playing?1:0):k.k==='pause'?(s.playing?0:1):k.k==='blink'?(s.playing?(Math.sin(s.t*21+k.ph)>-.25?1:.12):.12):k.k==='pulse'?(.55+.45*Math.sin(s.t*3+k.ph)*(s.playing?1:.25)):1;k.e.setAttribute('opacity',o.toFixed(2))}
  if(q.vu.length){const L=[lvl(0,s),lvl(1,s)];for(const k of q.vu)k.e.setAttribute('opacity',(k.i<L[k.ch]*k.n?1:.16).toString())}
  for(const k of q.ndl){const l=lvl(k.ch,s);k.e.setAttribute('transform','rotate('+(k.lo+(k.hi-k.lo)*l).toFixed(2)+' '+k.px+' '+k.py+')')}
  for(const k of q.pat){if(mv){k.o=(k.o+k.sp*s.v*s.dt)%1000;k.e.setAttribute('patternTransform',k.ax==='x'?'translate('+k.o.toFixed(2)+' 0)':'translate(0 '+k.o.toFixed(2)+')')}}
  for(const k of q.txt){const v=k.k==='time'?fmt(s.cur):k.k==='left'?'-'+fmt(Math.max(0,s.dur-s.cur)):k.k==='trk'?'TRK '+String(1+Math.floor(s.p*9)).padStart(2,'0'):'';if(v!==k.last){k.last=v;k.e.textContent=v}}
  for(const k of q.key){const on=s.playing&&Math.sin(s.t*5.1+k.i*2.3)*Math.sin(s.t*1.7+k.i)>.35;k.e.setAttribute('transform',on?'translate(0 3)':'')}
  if(m.tick)m.tick(svg,s,q)}}
function ugMInsert(svg,key,calm){const g=svg.querySelector('.xm-ins');if(!g||calm)return;const v=(UGM[key]||{}).ins||[0,-120];
 g.style.transition='none';g.style.transform='translate('+v[0]+'px,'+v[1]+'px)';g.style.opacity='0';void g.getBoundingClientRect();
 g.style.transition='transform .9s cubic-bezier(.2,.85,.25,1),opacity .4s ease';g.style.transform='translate(0px,0px)';g.style.opacity='1'}
let _ugmUU=0;
function ugMSvg(key,o){const m=UGM[key]||UGM.file;o=Object.assign({title:'',artist:'',label:'',year:'',seed:ugSeed((o&&o.title)||key)},o||{});o.u='ugm'+(++_ugmUU);o.y=o.year||m.y;
 return `<svg class="ugm ugm-${key}" viewBox="0 0 440 320" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${esc(m.n)}" data-m="${key}">${m.svg(o)}</svg>`}

/* ---------------------------------------------------------------- helpers de arte (todo plano y simple: colores lisos, un brillo, una sombra) */
const ugWave=(seed,n)=>{let h=seed||1;return Array.from({length:n},(_,i)=>{h=(Math.imul(h,1103515245)+12345)>>>0;const a=.25+.75*((h>>>8)%1000)/1000;return a*(.55+.45*Math.sin(i/n*Math.PI))})};
function ugWvTick(r,s){const els=r.querySelectorAll('[data-wv]');const n=els.length;els.forEach((e,i)=>{const b=+e.dataset.h,y0=+e.dataset.y0,H=+e.dataset.hh;const on=i/n<s.p;const k=on&&s.playing?1+.12*Math.sin(s.t*9+i*.7):1;const h=Math.max(2,Math.min(H,b*H*k));e.setAttribute('height',h.toFixed(1));e.setAttribute('y',(y0-h/2).toFixed(1));e.setAttribute('fill',on?'#ff7a45':'#6e6a78')})}
/* angulo del brazo para que la aguja caiga a radio r del centro del disco (el giro es alrededor del pivote P, el brazo apunta hacia -x) */
const ugArmA=(P,L,C,r)=>{let b=0,bd=1e9;for(let a=-70;a<=70;a+=.1){const t=a*Math.PI/180,x=P[0]-L*Math.cos(t),y=P[1]-L*Math.sin(t),d=Math.abs(Math.hypot(x-C[0],y-C[1])-r);if(d<bd){bd=d;b=a}}return +b.toFixed(1)};
const ugWedge=(cx,cy,R,a1,a2,fill,op)=>{const f=a=>[cx+R*Math.cos(a*Math.PI/180),cy+R*Math.sin(a*Math.PI/180)];const p=f(a1),q=f(a2);return `<path d="M${cx} ${cy}L${p[0].toFixed(1)} ${p[1].toFixed(1)}A${R} ${R} 0 0 1 ${q[0].toFixed(1)} ${q[1].toFixed(1)}Z" fill="${fill}" fill-opacity="${op}"/>`};
const ugShadow=(cx,cy,rx,ry=8)=>`<ellipse cx="${cx}" cy="${cy}" rx="${rx}" ry="${ry}" fill="#000" opacity=".22"/>`;

/* ---------------------------------------------------------------- CASSETTE (pieza sola) — dibujo simple y limpio: cuerpo de color, etiqueta, ventana con 2 bobinas */
function ugCassette(u,o){const pal=ugPal(o),shell=pal[1],ink='#1f2748',paper='#f6f1e4',win='#1d1b22';
 const H=[[132,122],[268,122]],LO=17,HI=31,shape='M20 0H380A20 20 0 0 1 400 20V234A20 20 0 0 1 380 254H20A20 20 0 0 1 0 234V20A20 20 0 0 1 20 0Z';
 const hub=(cx,cy,rpm)=>`<g data-spin="${rpm},${cx},${cy}"><circle cx="${cx}" cy="${cy}" r="17" fill="${paper}"/><circle cx="${cx}" cy="${cy}" r="10.5" fill="${win}"/>${[0,60,120,180,240,300].map(a=>`<rect x="${cx-2}" y="${cy-10.5}" width="4" height="6" rx="1" fill="${paper}" transform="rotate(${a} ${cx} ${cy})"/>`).join('')}</g>`;
 return `<defs><clipPath id="${u}bd"><path d="${shape}"/></clipPath><clipPath id="${u}cw"><rect x="86" y="98" width="228" height="48" rx="24"/></clipPath></defs>
 <ellipse cx="220" cy="297" rx="165" ry="8" fill="#000" opacity=".22"/>
 <g class="xm-ins"><g transform="translate(20 27)">
  <path d="${shape}" fill="${shell}"/>
  <path d="M20 1.5H380" stroke="#fff" stroke-opacity=".3" stroke-width="3" stroke-linecap="round"/>
  <rect x="28" y="22" width="344" height="128" rx="10" fill="${paper}"/><rect x="28" y="22" width="344" height="16" rx="10" fill="${shell}" opacity=".9"/><rect x="28" y="30" width="344" height="8" fill="${shell}" opacity=".9"/>
  <text x="46" y="68" font-size="27" fill="${ink}" font-family="${UGF}">${ugT(o.label||o.title,22)}</text>
  <text x="46" y="90" font-size="15" fill="${ink}" fill-opacity=".7" font-family="${UGF}">${ugT(o.artist,32)}</text>
  <rect x="86" y="98" width="228" height="48" rx="24" fill="${win}"/>
  <g clip-path="url(#${u}cw)"><circle data-pack="L,${LO},${HI}" cx="${H[0][0]}" cy="${H[0][1]}" r="${HI}" fill="#7a5238"/><circle data-pack="R,${LO},${HI}" cx="${H[1][0]}" cy="${H[1][1]}" r="${LO}" fill="#7a5238"/></g>
  ${hub(H[0][0],H[0][1],70)}${hub(H[1][0],H[1][1],70)}
  <path d="M62 170H338L360 254H40Z" fill="#000" opacity=".2"/>
  <circle cx="96" cy="226" r="9" fill="${win}"/><circle cx="304" cy="226" r="9" fill="${win}"/><rect x="150" y="208" width="100" height="46" rx="6" fill="${win}"/>
 </g></g>`}
UGM.cassette={n:'Cassette',y:'1963',ins:[0,-130],svg:o=>ugCassette(o.u,o)};

/* ---------------------------------------------------------------- REEL TO REEL: solo los dos carretes y la cinta, sobre una placa lisa */
UGM.reel={n:'Reel to reel',y:'1935',ins:[0,-150],svg:o=>{const u=o.u,cy=150,cxL=120,cxR=320,R=84,LO=22,HI=75,pal=ugPal(o);
 const circ=(x,y,r)=>`M${x-r} ${y}a${r} ${r} 0 1 0 ${2*r} 0a${r} ${r} 0 1 0 ${-2*r} 0Z`;
 const holes=cx=>[0,120,240].map(a=>{const t=(a-90)*Math.PI/180;return circ(cx+R*.56*Math.cos(t),cy+R*.56*Math.sin(t),R*.26)}).join('');
 const reel=(cx,side)=>`<circle data-pack="${side},${LO},${HI}" cx="${cx}" cy="${cy}" r="${(LO+HI)/2}" fill="#6b4a33"/>
  <g data-spin="30,${cx},${cy}"><path fill-rule="evenodd" d="${circ(cx,cy,R)}${holes(cx)}" fill="#d3d6dd" stroke="#8d909a" stroke-width="2"/><circle cx="${cx}" cy="${cy}" r="${R-6}" fill="none" stroke="#fff" stroke-opacity=".6" stroke-width="1.5"/>
   <circle cx="${cx}" cy="${cy}" r="13" fill="${pal[1]}"/><circle cx="${cx}" cy="${cy}" r="4.5" fill="#1d1b22"/></g>`;
 return `${ugShadow(220,292,190)}<g class="xm-ins"><rect x="10" y="44" width="420" height="236" rx="26" fill="#2a2a31"/><rect x="10" y="44" width="420" height="236" rx="26" fill="none" stroke="#fff" stroke-opacity=".09" stroke-width="2"/>
  ${reel(cxL,'L')}${reel(cxR,'R')}
  <path data-tape="1" d="M${cxL} ${cy+HI} L175 254 L265 254 L${cxR} ${cy+LO}" fill="none" stroke="#6b4a33" stroke-width="3" stroke-linejoin="round"/>
  ${[175,265].map(x=>`<circle cx="${x}" cy="254" r="6" fill="#d3d6dd" stroke="#8d909a" stroke-width="1.5"/>`).join('')}</g>`},
 tick(r,s){const t=r.querySelector('[data-tape]');if(!t)return;const rL=22+53*(1-s.p),rR=22+53*s.p;t.setAttribute('d','M120 '+(150+rL).toFixed(1)+' L175 254 L265 254 L320 '+(150+rR).toFixed(1))}};

/* ---------------------------------------------------------------- LP y simple de 45: el disco girando sobre una base lisa, con su brazo */
function ugRecord(u,o,c){const pal=ugPal(o),C=[186,170],P=[388,66],L=196,lab=c.lab,R=c.R;
 const aOut=ugArmA(P,L,C,R-6),aIn=ugArmA(P,L,C,lab+7),ink=c.ink||'#fff',fs=lab>34?11:8.5;
 const rings=Array.from({length:8},(_,i)=>`<circle cx="${C[0]}" cy="${C[1]}" r="${(lab+9+(R-lab-14)*i/7).toFixed(1)}" fill="none" stroke="#fff" stroke-opacity="${i%3?.05:.09}" stroke-width="1"/>`).join('');
 return `<defs><radialGradient id="${u}vr" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#2a2a31"/><stop offset=".5" stop-color="#15151a"/><stop offset="1" stop-color="#0d0d10"/></radialGradient></defs>
 ${ugShadow(220,312,190)}<g class="xm-ins"><rect x="14" y="14" width="412" height="292" rx="26" fill="#2a2a31"/><rect x="14" y="14" width="412" height="292" rx="26" fill="none" stroke="#fff" stroke-opacity=".09" stroke-width="2"/>
  <circle cx="${C[0]}" cy="${C[1]+4}" r="${R+4}" fill="#000" opacity=".3"/>
  <g data-spin="${c.rpm},${C[0]},${C[1]}"><circle cx="${C[0]}" cy="${C[1]}" r="${R}" fill="url(#${u}vr)" stroke="#000" stroke-opacity=".5" stroke-width="1.5"/>${rings}
   <circle cx="${C[0]}" cy="${C[1]}" r="${lab}" fill="${c.labcol||pal[1]}"/><circle cx="${C[0]}" cy="${C[1]}" r="${lab-3}" fill="none" stroke="${ink}" stroke-opacity=".3" stroke-width=".8"/>
   <text x="${C[0]}" y="${C[1]-lab*.22}" text-anchor="middle" font-size="${fs}" fill="${ink}" font-family="${UGF}">${ugT(o.label||o.title,lab>34?14:10)}</text>
   <text x="${C[0]}" y="${C[1]+lab*.42}" text-anchor="middle" font-size="${fs-2}" fill="${ink}" fill-opacity=".8" font-family="${UGF}">${ugT(o.artist,lab>34?16:11)}</text>
   <circle cx="${C[0]}" cy="${C[1]-lab*.8}" r="2.6" fill="${ink}" fill-opacity=".55"/></g>
  ${ugWedge(C[0],C[1],R-2,-68,-48,'#fff',.1)}${ugWedge(C[0],C[1],R-2,112,132,'#fff',.1)}<circle cx="${C[0]}" cy="${C[1]}" r="4" fill="#d3d6dd"/>
  <g data-arm="${aOut},${aIn},${P[0]},${P[1]}"><rect x="${P[0]-L}" y="${P[1]-3}" width="${L+22}" height="6" rx="3" fill="#cfd2d9"/><rect x="${P[0]-L-18}" y="${P[1]-6}" width="26" height="13" rx="3" fill="#8d909a"/><rect x="${P[0]+10}" y="${P[1]-9}" width="20" height="18" rx="5" fill="#8d909a"/></g>
  <circle cx="${P[0]}" cy="${P[1]}" r="17" fill="#cfd2d9" stroke="#8d909a" stroke-width="2"/><circle cx="${P[0]}" cy="${P[1]}" r="6" fill="#2a2a31"/></g>`}
UGM.lp={n:'Vinilo LP',y:'1948',ins:[0,-140],svg:o=>ugRecord(o.u,o,{R:114,lab:40,rpm:33})};
UGM.vinyl45={n:'Simple de 45 rpm',y:'1949',ins:[0,-140],svg:o=>ugRecord(o.u,o,{R:82,lab:28,rpm:45,labcol:'#f1c40f',ink:'#222'})};

/* ---------------------------------------------------------------- CD: solo el disco */
UGM.cd={n:'CD',y:'1982',ins:[0,-150],svg:o=>{const u=o.u,pal=ugPal(o),C=[220,160],R=138,lab=36;
 return `<defs><radialGradient id="${u}cd" cx=".5" cy=".5" r=".5"><stop offset=".25" stop-color="#e9ebf0"/><stop offset=".9" stop-color="#c9ccd4"/><stop offset="1" stop-color="#9ea2ad"/></radialGradient></defs>
 ${ugShadow(220,304,120)}<g class="xm-ins"><g data-spin="24,${C[0]},${C[1]}"><circle cx="${C[0]}" cy="${C[1]}" r="${R}" fill="url(#${u}cd)"/>
  <circle cx="${C[0]}" cy="${C[1]}" r="${R-9}" fill="${pal[1]}"/><circle cx="${C[0]}" cy="${C[1]}" r="${R-9}" fill="#000" opacity=".12"/>
  <circle cx="${C[0]}" cy="${C[1]}" r="${lab+10}" fill="#e9ebf0"/><circle cx="${C[0]}" cy="${C[1]}" r="${lab-4}" fill="#fff" fill-opacity=".55" stroke="#9ea2ad"/><circle cx="${C[0]}" cy="${C[1]}" r="9" fill="#17171c"/>
  <text x="${C[0]}" y="${C[1]+lab+34}" text-anchor="middle" font-size="22" fill="#fff" font-family="${UGF}">${ugT(o.label||o.title,20)}</text>
  <text x="${C[0]}" y="${C[1]+lab+56}" text-anchor="middle" font-size="14" fill="#fff" fill-opacity=".8" font-family="${UGF}">${ugT(o.artist,26)}</text>
  <text x="${C[0]}" y="${C[1]-lab-22}" text-anchor="middle" font-size="10" font-weight="800" letter-spacing="3" fill="#fff" fill-opacity=".6" font-family="${UGS}">COMPACT DISC</text></g>
  ${ugWedge(C[0],C[1],R-1,-66,-40,'#fff',.2)}${ugWedge(C[0],C[1],R-1,114,140,'#fff',.14)}</g>`}};

/* ---------------------------------------------------------------- MiniDisc: solo el cartucho, con el disco asomando por la ventana */
UGM.minidisc={n:'MiniDisc',y:'1992',ins:[0,-150],svg:o=>{const u=o.u,pal=ugPal(o),X=112,Y=36,W=216,H=236;
 return `<defs><clipPath id="${u}mw"><rect x="${X+14}" y="${Y+14}" width="${W-28}" height="136" rx="8"/></clipPath></defs>
 ${ugShadow(220,292,110)}<g class="xm-ins"><rect x="${X}" y="${Y}" width="${W}" height="${H}" rx="16" fill="#3a3f4b"/><rect x="${X}" y="${Y}" width="${W}" height="${H}" rx="16" fill="none" stroke="#fff" stroke-opacity=".14" stroke-width="2"/>
  <rect x="${X+14}" y="${Y+14}" width="${W-28}" height="136" rx="8" fill="#15161a"/>
  <g clip-path="url(#${u}mw)"><g data-spin="40,220,${Y+96}"><circle cx="220" cy="${Y+96}" r="76" fill="#d9dce3"/>${[['#ff3b30',-90],['#ffb300',-18],['#35d36b',54],['#26c6da',126],['#7c4dff',198]].map(x=>ugWedge(220,Y+96,74,x[1],x[1]+60,x[0],.28)).join('')}<circle cx="220" cy="${Y+96}" r="16" fill="#eef0f4" stroke="#9ea2ad"/><circle cx="220" cy="${Y+96}" r="5" fill="#17171c"/></g></g>
  <rect x="${X+W-84}" y="${Y}" width="56" height="22" rx="4" fill="#cfd2d9" stroke="#8d909a"/>
  <rect x="${X+14}" y="${Y+162}" width="${W-28}" height="58" rx="6" fill="${pal[2]}"/><rect x="${X+14}" y="${Y+162}" width="${W-28}" height="8" rx="4" fill="${pal[1]}"/>
  <text x="${X+26}" y="${Y+196}" font-size="18" fill="#1f2748" font-family="${UGF}">${ugT(o.label||o.title,17)}</text><text x="${X+26}" y="${Y+214}" font-size="12" fill="#1f2748" fill-opacity=".7" font-family="${UGF}">${ugT(o.artist,24)}</text></g>`}};

/* ---------------------------------------------------------------- 8 pistas: solo el cartucho */
UGM['8track']={n:'Cartucho de 8 pistas',y:'1964',ins:[0,-150],svg:o=>{const u=o.u,pal=ugPal(o),X=70,Y=40,W=300,H=232;
 return `${ugShadow(220,292,140)}<g class="xm-ins"><rect x="${X}" y="${Y}" width="${W}" height="${H}" rx="14" fill="#3a342e"/><rect x="${X}" y="${Y}" width="${W}" height="${H}" rx="14" fill="none" stroke="#fff" stroke-opacity=".12" stroke-width="2"/>
  <rect x="${X+16}" y="${Y+16}" width="${W-32}" height="122" rx="6" fill="${pal[2]}"/><rect x="${X+16}" y="${Y+16}" width="${W-32}" height="30" rx="6" fill="${pal[1]}"/><rect x="${X+16}" y="${Y+34}" width="${W-32}" height="12" fill="${pal[1]}"/>
  <text x="${X+30}" y="${Y+38}" font-size="16" font-weight="900" letter-spacing="1" fill="#fff" font-family="${UGS}">STEREO 8</text><text x="${X+W-30}" y="${Y+38}" text-anchor="end" font-size="11" font-weight="700" fill="#fff" fill-opacity=".85" font-family="${UGS}">8 TRACK</text>
  <text x="${X+30}" y="${Y+84}" font-size="23" fill="#1f2748" font-family="${UGF}">${ugT(o.label||o.title,20)}</text><text x="${X+30}" y="${Y+110}" font-size="15" fill="#1f2748" fill-opacity=".75" font-family="${UGF}">${ugT(o.artist,28)}</text>
  <rect x="${X+16}" y="${Y+152}" width="${W-32}" height="64" rx="8" fill="#1a1714"/>
  <circle cx="${X+88}" cy="${Y+184}" r="26" fill="#6b4a33"/><g data-spin="40,${X+88},${Y+184}"><circle cx="${X+88}" cy="${Y+184}" r="14" fill="#d3d6dd"/><circle cx="${X+88}" cy="${Y+184}" r="5" fill="#1a1714"/>${[0,120,240].map(a=>`<rect x="${X+86}" y="${Y+171}" width="4" height="7" rx="1" fill="#1a1714" transform="rotate(${a} ${X+88} ${Y+184})"/>`).join('')}</g>
  <circle cx="${X+W-76}" cy="${Y+190}" r="11" fill="#cfd2d9" stroke="#8d909a" stroke-width="2"/><path d="M${X+118} ${Y+182}L${X+W-88} ${Y+188}" stroke="#6b4a33" stroke-width="3"/></g>`}};

/* ---------------------------------------------------------------- MP3 / iPod: sin partes que giran */
UGM.mp3player={n:'Reproductor MP3',y:'1998',ins:[0,-130],svg:o=>{const u=o.u,pal=ugPal(o),dk=['#202026','#2b2b33','#3b2f2a'].includes(pal[0]),body=dk?'#26262c':'#f1f1f4',edge=dk?'#0f0f12':'#bfc0c8',tx=dk?'#e8e8ee':'#55555d',wh=dk?'#35353d':'#dcdce2',ctr=dk?'#26262c':'#f1f1f4',acc=pal[1];
 return `${ugShadow(220,314,80,6)}<g class="xm-ins"><rect x="134" y="6" width="172" height="304" rx="26" fill="${body}" stroke="${edge}" stroke-width="2"/><rect x="136" y="8" width="168" height="120" rx="24" fill="#fff" opacity="${dk?.06:.5}"/>
  <rect x="148" y="22" width="144" height="122" rx="8" fill="#101014"/><rect x="151" y="25" width="138" height="116" rx="6" fill="#f4f6f8"/>
  <rect x="151" y="25" width="138" height="17" rx="6" fill="#d7dce4"/><rect x="151" y="35" width="138" height="7" fill="#d7dce4"/><text x="220" y="38" text-anchor="middle" font-size="9.5" font-weight="700" fill="#2b2f38" font-family="${UGS}">▶ Reproduciendo</text>
  <rect x="268" y="29" width="14" height="7" rx="1.5" fill="none" stroke="#2b2f38" stroke-width="1"/><rect x="270" y="31" width="8" height="3" fill="#2b2f38"/>
  <text x="162" y="68" font-size="14" font-weight="800" fill="#16181d" font-family="${UGS}">${ugT(o.label||o.title,15)}</text><text x="162" y="85" font-size="11" fill="#555b68" font-family="${UGS}">${ugT(o.artist,20)}</text>
  <rect x="162" y="104" width="116" height="6" rx="3" fill="#cdd2da"/><rect data-pw="0,116" x="162" y="104" width="0" height="6" rx="3" fill="${acc}"/>
  <text data-txt="time" x="162" y="127" font-size="9.5" fill="#555b68" font-family="${UGS}">0:00</text><text data-txt="left" x="278" y="127" text-anchor="end" font-size="9.5" fill="#555b68" font-family="${UGS}">-0:00</text>
  <circle cx="220" cy="232" r="66" fill="${wh}"/><circle cx="220" cy="232" r="27" fill="${ctr}" stroke="${edge}" stroke-width="1.5"/>
  <text x="220" y="196" text-anchor="middle" font-size="9" font-weight="800" fill="${tx}" font-family="${UGS}">MENU</text><text x="220" y="274" text-anchor="middle" font-size="11" fill="${tx}" font-family="${UGS}">▶❚❚</text>
  <text x="178" y="236" text-anchor="middle" font-size="11" fill="${tx}" font-family="${UGS}">◀◀</text><text x="262" y="236" text-anchor="middle" font-size="11" fill="${tx}" font-family="${UGS}">▶▶</text></g>`}};

/* ---------------------------------------------------------------- PENDRIVE: simple, con su etiqueta y una barra de progreso */
UGM.usb={n:'Pendrive',y:'2000',ins:[160,0],svg:o=>{const u=o.u,pal=ugPal(o),c=pal[1];
 return `${ugShadow(220,222,160,8)}<g class="xm-ins">
  <rect x="34" y="120" width="124" height="68" rx="5" fill="#d3d6dd" stroke="#8d909a" stroke-width="2"/><rect x="46" y="132" width="100" height="44" rx="2" fill="#2a2a31"/><rect x="46" y="150" width="100" height="10" fill="#e9ebf0"/>${[0,1,2,3].map(i=>`<rect x="${54+i*22}" y="152" width="14" height="6" fill="#e0b64a"/>`).join('')}
  <rect x="150" y="104" width="250" height="100" rx="22" fill="${c}"/><rect x="150" y="104" width="250" height="38" rx="22" fill="#fff" opacity=".2"/><rect x="150" y="112" width="250" height="30" fill="#fff" opacity=".0"/>
  <rect x="172" y="122" width="150" height="46" rx="6" fill="#f6f1e4"/><text x="182" y="151" font-size="15" fill="#1f2748" font-family="${UGF}">${ugT(o.label||o.title,15)}</text>
  <rect x="172" y="180" width="150" height="6" rx="3" fill="#000" opacity=".28"/><rect data-pw="0,150" x="172" y="180" width="0" height="6" rx="3" fill="#fff"/>
  <circle cx="366" cy="154" r="12" fill="#17171c"/><circle data-led="blink" cx="352" cy="122" r="3.5" fill="#fff"/></g>`}};

UGM.file={n:'Archivo digital',y:'',ins:[0,-120],svg:o=>{const u=o.u,bars=ugWave(ugSeed(o.title),64);
 return `<g class="xm-ins"><rect x="20" y="26" width="400" height="276" rx="12" fill="#000" opacity=".22"/><rect x="20" y="22" width="400" height="276" rx="12" fill="#1d1d23" stroke="#44444e" stroke-width="2"/><rect x="20" y="22" width="400" height="38" rx="12" fill="#2d2d36"/><rect x="20" y="46" width="400" height="14" fill="#2d2d36"/><rect x="21" y="23" width="398" height="14" rx="11" fill="#fff" opacity=".07"/>
 ${['#ff5f57','#febc2e','#28c840'].map((c,i)=>`<circle cx="${40+i*18}" cy="41" r="5.5" fill="${c}"/><circle cx="${40+i*18}" cy="39.5" r="2.4" fill="#fff" opacity=".35"/>`).join('')}
 <text x="220" y="46" text-anchor="middle" font-size="12" fill="#b9b9c2" font-family="${UGS}">${ugT((o.label||o.title)+'.flac',34)}</text>
 <text x="44" y="102" font-size="22" font-weight="800" fill="#f2f2f6" font-family="${UGS}">${ugT(o.label||o.title,26)}</text><text x="44" y="124" font-size="14" fill="#9a9aa4" font-family="${UGS}">${ugT(o.artist,36)}</text>
 <rect x="40" y="146" width="360" height="90" rx="6" fill="#111116" stroke="#2c2c34"/><path d="M46 191H394" stroke="#fff" stroke-opacity=".06"/>${bars.map((b,i)=>`<rect data-wv="${i}" data-h="${b.toFixed(3)}" data-y0="191" data-hh="76" x="${46+i*5.5}" y="${191-b*38}" width="3.4" height="${b*76}" rx="1.5" fill="#6e6a78"/>`).join('')}
 <text data-txt="time" x="44" y="268" font-size="16" font-weight="700" fill="#f2f2f6" font-family="${UGM_MONO}">0:00</text><text data-txt="left" x="396" y="268" text-anchor="end" font-size="16" fill="#9a9aa4" font-family="${UGM_MONO}">-0:00</text>
 <circle data-led="pulse" cx="220" cy="262" r="6" fill="#ff7a45"/><circle cx="220" cy="262" r="12" fill="#ff7a45" opacity=".15"/><text x="220" y="288" text-anchor="middle" font-size="9" fill="#6e6a78" font-family="${UGS}" letter-spacing="1.5">ARCHIVO DIGITAL · SIN SOPORTE FÍSICO</text></g>`},
 tick:ugWvTick};

