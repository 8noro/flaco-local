'use strict';
/* FLACo! Local: visualizadores. Los números salen de local/viz.py; el audio no pasa por acá. */
(()=>{
const BANDS=48,WAVE=128,REC=BANDS+2+WAVE,FPS=30;
const MODES=[['barras','Barras'],['hifi','Hi-Fi'],['disco','Disco'],['osc','Osciloscopio'],['vu','Vúmetros']];
const V={on:false,mode:store.get('viz','barras'),key:'',data:null,loading:false,at:0,raf:0,last:0,idle:0,
 b:new Float32Array(BANDS),pk:new Float32Array(BANDS),hold:new Float32Array(BANDS),w:new Float32Array(WAVE),vu:[0,0],vv:[0,0],clip:[0,0],rot:0,art:null,artSrc:''};
IC.viz='M4 20v-6M9 20V6M14 20v-10M19 20V4';
document.head.insertAdjacentHTML('beforeend',`<style>
#viz{position:fixed;inset:0;z-index:2147483000;background:#08070c;color:#f2f0f8}
#viz canvas{position:absolute;inset:0;width:100%;height:100%;display:block}
#viz .vzt,#viz .vzn{position:absolute;left:0;right:0;display:flex;gap:8px;justify-content:center;align-items:center;flex-wrap:wrap;padding:16px;transition:opacity .5s}
#viz .vzt{top:0}#viz .vzn{bottom:0;text-align:center;pointer-events:none;flex-direction:column;gap:2px}
#viz button{border:0;border-radius:99px;padding:8px 16px;background:rgba(255,255,255,.1);color:inherit;font:inherit;cursor:pointer}
#viz button.on{background:#f2f0f8;color:#14121c}
#viz .vzn small{opacity:.6}
#viz.idle{cursor:none}#viz.idle .vzt{opacity:0}
</style>`);
let el,cv,g,W=0,H=0;

function open(){if(V.on)return;V.on=true;el=document.createElement('div');el.id='viz';el.setAttribute('role','dialog');el.setAttribute('aria-label','Visualizador');
 el.innerHTML=`<canvas></canvas><div class="vzt">${MODES.map(([k,n])=>`<button data-vz="${k}" class="${k===V.mode?'on':''}">${n}</button>`).join('')}<button data-vz="x" aria-label="Cerrar">✕</button></div><div class="vzn" aria-live="polite"><b></b><small></small></div>`;
 document.body.appendChild(el);cv=el.querySelector('canvas');g=cv.getContext('2d');size();
 el.addEventListener('click',e=>{e.stopPropagation();const b=e.target.closest('[data-vz]');if(b){b.dataset.vz==='x'?close():mode(b.dataset.vz)}wake()});
 el.addEventListener('mousemove',wake);wake();V.last=performance.now();V.raf=requestAnimationFrame(frame)}
function close(){if(!V.on)return;V.on=false;cancelAnimationFrame(V.raf);clearTimeout(V.idle);el.remove()}
function wake(){el.classList.remove('idle');clearTimeout(V.idle);V.idle=setTimeout(()=>el.classList.add('idle'),2600)}
function mode(k){V.mode=k;store.set('viz',k);el.querySelectorAll('[data-vz]').forEach(b=>b.classList.toggle('on',b.dataset.vz===k));g.clearRect(0,0,W,H)}
function size(){if(!V.on)return;const r=Math.min(2,devicePixelRatio||1);W=innerWidth;H=innerHeight;cv.width=W*r;cv.height=H*r;g.setTransform(r,0,0,r,0,0)}
addEventListener('resize',size);

/* ---------- datos ---------- */
async function load(t){const key=t.cd?'cd/'+t.cd:String(t.id);
 if(V.key!==key){V.key=key;V.data=null;V.at=0;V.loading=false}
 /* un tema del CD se va completando a medida que se lee: se vuelve a pedir cada tanto */
 if(V.loading||(V.data&&!t.cd)||(t.cd&&performance.now()-V.at<2000))return;
 V.loading=true;V.at=performance.now();
 try{const r=await fetch('/_local/api/viz/'+key);if(V.key===key){V.data=r.ok?new Uint8Array(await r.arrayBuffer()):new Uint8Array(0)}}
 catch(e){}if(V.key===key)V.loading=false}

function update(dt){const t=S.cur,a=A();if(t)load(t);
 const d=V.data,n=d?d.length/REC|0:0,play=t&&a.src&&!a.paused,i=play?Math.min(n-1,Math.round((a.currentTime||0)*FPS)):-1,o=i>=0?i*REC:-1;
 const up=1-Math.exp(-dt*40),down=1-Math.exp(-dt*9);
 for(let b=0;b<BANDS;b++){const v=o<0?0:d[o+b]/255;V.b[b]+=(v-V.b[b])*(v>V.b[b]?up:down);
  if(V.b[b]>=V.pk[b]){V.pk[b]=V.b[b];V.hold[b]=.5}else if((V.hold[b]-=dt)<0)V.pk[b]=Math.max(V.b[b],V.pk[b]-dt*.55)}
 for(let k=0;k<WAVE;k++)V.w[k]=o<0?0:(d[o+BANDS+2+k]-128)/127;
 /* aguja: resorte amortiguado, como un VU de verdad */
 for(let c=0;c<2;c++){const v=o<0?0:d[o+BANDS+c]/255,h=Math.min(dt,.033);for(let s=0;s<3;s++){V.vv[c]+=((v-V.vu[c])*260-V.vv[c]*24)*h/3;V.vu[c]+=V.vv[c]*h/3}
  V.clip[c]=db(v)>-6?.6:Math.max(0,V.clip[c]-dt)}
 if(play)V.rot+=dt*.6}
const db=v=>v*48-48;
const acc=()=>getComputedStyle(document.documentElement).getPropertyValue('--acc').trim()||'179,136,255';
const clear=c=>{g.fillStyle=c;g.fillRect(0,0,W,H)};

/* ---------- dibujos ---------- */
const DRAW={
 barras(){clear('#08070c');const c=acc(),m=W*.06,gap=Math.max(2,W/400),bw=(W-2*m-gap*(BANDS-1))/BANDS,base=H*.7,hh=H*.54;
  const gr=g.createLinearGradient(0,base-hh,0,base);gr.addColorStop(0,'#fff');gr.addColorStop(.45,`rgb(${c})`);gr.addColorStop(1,`rgba(${c},.55)`);
  for(let b=0;b<BANDS;b++){const x=m+b*(bw+gap),h=Math.max(2,V.b[b]*hh);g.fillStyle=gr;g.fillRect(x,base-h,bw,h);
   g.globalAlpha=.16;g.fillRect(x,base+3,bw,h*.3);g.globalAlpha=1;g.fillStyle='#fff';g.fillRect(x,base-V.pk[b]*hh-5,bw,2)}},
 hifi(){clear('#050607');const N=BANDS/2,SEG=22,w=Math.min(W*.9,1100),x0=(W-w)/2,h=Math.min(H*.6,520),y0=(H-h)/2,cw=w/N,sh=h/SEG;
  g.fillStyle='#0d0f12';g.fillRect(x0-18,y0-18,w+36,h+52);
  for(let k=0;k<N;k++){const v=Math.max(V.b[k*2],V.b[k*2+1]),p=Math.max(V.pk[k*2],V.pk[k*2+1]),lit=Math.round(v*SEG),top=Math.min(SEG-1,Math.round(p*SEG));
   for(let s=0;s<SEG;s++){const col=s>=SEG-3?'255,66,66':s>=SEG-8?'255,184,40':'54,235,140';g.fillStyle=`rgba(${col},${s<lit||(s===top&&p>.02)?1:.09})`;
    g.fillRect(x0+k*cw+2,y0+h-(s+1)*sh+1.5,cw-5,sh-3)}}
  g.fillStyle='#6d7682';g.font='11px system-ui';g.textAlign='center';[[0,'40 Hz'],[6,'180'],[12,'800'],[18,'3.6k'],[23,'16k']].forEach(([k,s])=>g.fillText(s,x0+k*cw+cw/2,y0+h+22))},
 disco(){clear('#0a0810');const c=acc(),cx=W/2,cy=H/2,R=Math.min(W,H)*.22,bass=(V.b[0]+V.b[1]+V.b[2]+V.b[3])/4,r=R*(1+bass*.05);
  const halo=g.createRadialGradient(cx,cy,r,cx,cy,r*2.3);halo.addColorStop(0,`rgba(${c},${.1+bass*.3})`);halo.addColorStop(1,'rgba(0,0,0,0)');g.fillStyle=halo;g.fillRect(0,0,W,H);
  g.lineCap='round';g.lineWidth=Math.max(2,R*.035);
  for(let i=0;i<BANDS*2;i++){const b=i<BANDS?i:BANDS*2-1-i,an=(i+.5)/(BANDS*2)*Math.PI*2-Math.PI/2,v=V.b[b],r0=r*1.1,r1=r0+4+v*v*R*.95;
   g.strokeStyle=`rgba(${c},${.35+v*.65})`;g.beginPath();g.moveTo(cx+Math.cos(an)*r0,cy+Math.sin(an)*r0);g.lineTo(cx+Math.cos(an)*r1,cy+Math.sin(an)*r1);g.stroke()}
  g.save();g.translate(cx,cy);g.rotate(V.rot);g.fillStyle='#101014';g.beginPath();g.arc(0,0,r,0,7);g.fill();
  g.strokeStyle='#24242c';g.lineWidth=1;for(let k=.66;k<.97;k+=.06){g.beginPath();g.arc(0,0,r*k,0,7);g.stroke()}
  g.beginPath();g.arc(0,0,r*.6,0,7);g.save();g.clip();if(V.art&&V.art.complete&&V.art.naturalWidth)g.drawImage(V.art,-r*.6,-r*.6,r*1.2,r*1.2);else{g.fillStyle=`rgb(${c})`;g.fill()}g.restore();
  g.fillStyle='#0a0810';g.beginPath();g.arc(0,0,r*.04,0,7);g.fill();g.restore()},
 osc(){g.fillStyle='rgba(2,12,7,.38)';g.fillRect(0,0,W,H);const s=Math.min(W/10,H/8),x0=W/2-5*s,y0=H/2-4*s;
  g.strokeStyle='rgba(80,255,160,.07)';g.lineWidth=1;g.beginPath();for(let i=0;i<=10;i++){g.moveTo(x0+i*s,y0);g.lineTo(x0+i*s,y0+8*s)}for(let i=0;i<=8;i++){g.moveTo(x0,y0+i*s);g.lineTo(x0+10*s,y0+i*s)}g.stroke();
  const line=(wd,col)=>{g.strokeStyle=col;g.lineWidth=wd;g.lineJoin='round';g.beginPath();for(let k=0;k<WAVE;k++){const x=x0+k/(WAVE-1)*10*s,y=H/2-Math.max(-1,Math.min(1,V.w[k]*1.4))*3.8*s;k?g.lineTo(x,y):g.moveTo(x,y)}g.stroke()};
  line(9,'rgba(60,255,150,.12)');line(2.2,'#7dffb4')},
 vu(){clear('#1b1612');const two=W>H*1.1,w=Math.min(two?W*.44:W*.86,two?H*.95:H*.6,560),h=w*.62,gp=w*.08;
  for(let c=0;c<2;c++){const x=two?W/2+(c?gp/2:-w-gp/2):(W-w)/2,y=two?(H-h)/2:H/2+(c?gp/2:-h-gp/2);vumeter(x,y,w,h,c)}}};
/* 0 VU = -14 dB RMS; la escala va de -20 a +3 como las de siempre */
function vumeter(x,y,w,h,c){const lamp=g.createRadialGradient(x+w/2,y+h,h*.1,x+w/2,y+h*.6,w*.75);lamp.addColorStop(0,'#ffeec2');lamp.addColorStop(1,'#d9b878');
 g.fillStyle='#0c0a08';g.fillRect(x-10,y-10,w+20,h+20);g.fillStyle=lamp;g.fillRect(x,y,w,h);
 const cx=x+w/2,cy=y+h*1.04,R=h*.8,span=.82,pos=vu=>Math.pow(10,vu/20)/Math.pow(10,3/20),ang=p=>-Math.PI/2+(p*2-1)*span;
 const arc=(a,b,col,wd)=>{g.strokeStyle=col;g.lineWidth=wd;g.beginPath();g.arc(cx,cy,R,ang(a),ang(b));g.stroke()};
 arc(0,pos(0),'#2a2118',2);arc(pos(0),1,'#b3261e',7);
 g.textAlign='center';g.font=`${Math.round(w*.038)}px system-ui`;
 [-20,-10,-7,-5,-3,0,3].forEach(v=>{const a=ang(pos(v)),co=Math.cos(a),si=Math.sin(a);g.strokeStyle=g.fillStyle=v>0?'#b3261e':'#2a2118';g.lineWidth=1.6;
  g.beginPath();g.moveTo(cx+co*R,cy+si*R);g.lineTo(cx+co*(R+h*.06),cy+si*(R+h*.06));g.stroke();g.fillText(v>0?'+'+v:-v||'0',cx+co*(R+h*.13),cy+si*(R+h*.13)+4)});
 g.fillStyle='#2a2118';g.font=`700 ${Math.round(w*.09)}px system-ui`;g.fillText('VU',cx,y+h*.64);g.font=`${Math.round(w*.038)}px system-ui`;g.fillText(c?'DERECHA':'IZQUIERDA',cx,y+h*.76);
 g.fillStyle=V.clip[c]?'#ff3b30':'#6b3a2c';g.beginPath();g.arc(x+w*.9,y+h*.13,w*.018,0,7);g.fill();
 const p=Math.max(0,Math.min(1.06,pos(db(V.vu[c])+14))),a=ang(p);g.save();g.beginPath();g.rect(x,y,w,h);g.clip();
 g.strokeStyle='#15100c';g.lineWidth=2.2;g.beginPath();g.moveTo(cx,cy);g.lineTo(cx+Math.cos(a)*R*1.08,cy+Math.sin(a)*R*1.08);g.stroke();
 g.fillStyle='#15100c';g.beginPath();g.arc(cx,cy,h*.13,0,7);g.fill();g.restore()}

function frame(now){if(!V.on)return;V.raf=requestAnimationFrame(frame);const dt=Math.min(.1,(now-V.last)/1000);V.last=now;
 const t=S.cur,src=t?cov('album',t.album_id,640):'';if(src!==V.artSrc){V.artSrc=src;V.art=src?new Image():null;if(V.art)V.art.src=src}
 update(dt);(DRAW[V.mode]||DRAW.barras)();
 const nm=el.querySelector('.vzn b'),sub=el.querySelector('.vzn small'),a=t?t.title:'Nada sonando',
  b=!t?'':V.data&&V.data.length?t.artist+' · '+t.album:V.data?'No pude analizar este tema':'Analizando…';
 if(nm.textContent!==a)nm.textContent=a;if(sub.textContent!==b)sub.textContent=b}

/* ---------- botón en la barra y teclas ---------- */
function button(){const br=$('#br');if(br&&!br.querySelector('[data-viz]'))br.insertAdjacentHTML('afterbegin',`<button class="ibtn" data-viz aria-label="Visualizador" title="Visualizador (V)">${ic('viz')}</button>`)}
const ctl=ui.ctl;ui.ctl=function(){ctl.apply(this,arguments);button()};button();
document.addEventListener('click',e=>{if(e.target.closest('[data-viz]')){e.stopPropagation();open()}},true);
addEventListener('keydown',e=>{if(e.ctrlKey||e.metaKey||e.altKey||/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))return;const k=e.key;
 if(!V.on){if(k==='v'||k==='V'){e.preventDefault();e.stopPropagation();open()}return}
 if(k==='Escape'||k==='v'||k==='V')close();
 else if(k==='ArrowUp'||k==='ArrowDown'){const i=MODES.findIndex(m=>m[0]===V.mode);mode(MODES[(i+(k==='ArrowDown'?1:MODES.length-1))%MODES.length][0])}
 else return;      /* espacio, flechas de tema, etc.: siguen como siempre */
 e.preventDefault();e.stopPropagation()},true);
})();
