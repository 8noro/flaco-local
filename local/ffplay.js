/* Edge reproduce lo que soporta; lo demás deja su <audio> de fachada (mudo) y suena por ffplay. */
(()=>{
const P=HTMLMediaElement.prototype,RE=/\/(?:s|_fc)\/(\d+)\/source\./,API='/_local/api/ffplay/';
const master=a=>{try{if(typeof S.vol==='number')return S.vol}catch(e){}return a._vol??1};
const nat={};['src','currentSrc','currentTime','duration','paused','ended','volume','readyState','buffered'].forEach(k=>nat[k]=Object.getOwnPropertyDescriptor(P,k));
const play0=P.play,pause0=P.pause,load0=P.load,rm0=Element.prototype.removeAttribute;
let owner=null,up=null,chain=null;   /* up: el <audio> precargado; chain: tema que el servidor ya empalmó */
const post=(u,b)=>fetch(API+u,{method:'POST',headers:{'Content-Type':'application/json'},body:b&&JSON.stringify(b)});
const xfading=()=>{try{if(!XF.on())return false;const a=S.queue[S.idx],b=up&&up._t;
  return !(b&&(xfConsec(a,b)||VS.isC(a)&&a.album_id===b.album_id))}catch(e){return false}};
const gapless=()=>{try{return XF.on()?0:1}catch(e){return 1}};
let sending=false;   /* un solo pedido a la vez: siempre gana el último valor */
function sendVol(){const a=owner,f=a&&a._ff;if(!f||sending)return;const v=master(a);if(v===f.vol)return;
  f.vol=v;sending=true;post('volume',{volume:v}).catch(()=>{}).finally(()=>{sending=false;sendVol()})}
function queue(){const o=owner&&owner._ff;if(up&&up!==owner&&up._ff&&o&&!o.paused&&o.id&&!xfading())post('next',{id:o.id,track:up._ff.track})}
const ev=(a,n)=>a.dispatchEvent(new Event(n));
const pos=f=>f.paused?f.pos:Math.min(f.pos+(performance.now()-f.t0)/1000,f.dur||1e9);
async function start(a){const f=a._ff,n=++f.n;f.vol=master(a);
  if(owner&&owner!==a&&owner._ff){const o=owner._ff;o.pos=pos(o);o.paused=true;o.n++}
  owner=a;f.pos=pos(f);f.t0=performance.now();f.paused=false;ev(a,'play');
  if(up===a)up=null;
  const c=chain;chain=null;
  if(c&&c.track===f.track&&f.pos<.05){f.id=c.id;f.t0=c.t0}   /* ya está sonando: solo se adopta */
  else{const r=await post('play',{track:f.track,pos:f.pos,volume:f.vol});
    if(!r.ok){f.paused=true;ev(a,'error');throw new Error('ffplay no arrancó')}
    const j=await r.json();
    if(a._ff!==f||f.n!==n){post('stop?id='+j.id);return}
    f.id=j.id;f.paused=false;f.t0=performance.now()}
  ['durationchange','playing'].forEach(e=>ev(a,e));queue();
  wait(a,f,n);
}
async function wait(a,f,n){
  const w=await(await fetch(API+'wait?id='+f.id)).json();
  if(!w.ended||a._ff!==f||f.n!==n){if(w.next)post('stop?id='+w.next.id);return}
  if(w.next)chain={...w.next,t0:performance.now()};
  f.pos=f.dur;f.paused=true;f.ended=true;ev(a,'timeupdate');ev(a,'pause');ev(a,'ended');
  if(w.next)setTimeout(()=>{if(chain&&chain.id===w.next.id){chain=null;post('stop?id='+w.next.id)}},400);  /* la app no siguió */
}
function halt(a){const f=a._ff;f.pos=pos(f);f.paused=true;f.n++;if(owner===a)fetch(API+'stop?id='+f.id,{method:'POST'})}
function drop(a){if(up===a){up=null;const o=owner&&owner._ff;if(o&&o.id)post('next',{id:o.id,track:0})}if(a._ff){halt(a);if(owner===a)owner=null;a._ff=null}}
const def=(k,get,set)=>Object.defineProperty(P,k,{configurable:true,enumerable:true,get:function(){return this._ff?get(this._ff):nat[k].get.call(this)},set:set});
def('src',f=>f.url,function(u){const m=RE.exec(String(u));drop(this);let i=null;
  if(m){const x=new XMLHttpRequest();x.open('GET',API+'info?track='+m[1]+'&gapless='+gapless(),false);x.send();i=JSON.parse(x.responseText)}
  this._rg=i?i.gain??1:1;nat.volume.set.call(this,(this._vol??nat.volume.get.call(this))*this._rg);
  if(!i||i.native){nat.src.set.call(this,u);return}
  rm0.call(this,'src');load0.call(this);
  const f=this._ff={url:new URL(u,location.href).href,track:+m[1],pos:0,t0:0,dur:i.dur,paused:true,ended:false,n:0,id:0,vol:master(this)};
  if(owner&&owner!==this){up=this;queue()}
  setTimeout(()=>{if(this._ff===f)['durationchange','loadedmetadata','loadeddata','canplay','canplaythrough','progress'].forEach(e=>ev(this,e))})});
def('currentSrc',f=>f.url);
def('paused',f=>f.paused);
def('ended',f=>f.ended);
def('duration',f=>f.dur||NaN);
def('readyState',f=>f.dur?4:0);
def('buffered',f=>({length:f.dur?1:0,start:()=>0,end:()=>f.dur}));
def('currentTime',pos,function(t){const f=this._ff;if(!f){nat.currentTime.set.call(this,t);return}
  const was=!f.paused;f.pos=Math.max(0,+t||0);f.t0=performance.now();f.ended=false;ev(this,'seeking');
  if(was){f.paused=true;start(this).catch(()=>{})}
  ev(this,'seeked');ev(this,'timeupdate')});
Object.defineProperty(P,'volume',{configurable:true,enumerable:true,get:function(){return this._ff?this._ff.vol:this._vol??nat.volume.get.call(this)},
  set:function(v){nat.volume.set.call(this,v*(this._rg??1));this._vol=+v;if(this._ff)queueMicrotask(sendVol)}});
P.play=function(){const f=this._ff;if(!f)return play0.call(this);if(!f.paused)return Promise.resolve();if(f.ended){f.ended=false;f.pos=0}return start(this)};
P.pause=function(){const f=this._ff;if(!f)return pause0.call(this);if(!f.paused){halt(this);ev(this,'timeupdate');ev(this,'pause')}else f.n++};
P.load=function(){if(!this._ff)return load0.call(this)};
P.removeAttribute=function(n){if(n==='src')drop(this);return rm0.call(this,n)};
/* reloj en un Worker: no se frena con la ventana oculta */
const Au=window.Audio,all=[];window.Audio=function(...x){const a=new Au(...x);all.push(a);return a};window.Audio.prototype=Au.prototype;
new Worker(URL.createObjectURL(new Blob(['setInterval(()=>postMessage(0),100)']))).onmessage=()=>all.forEach(a=>{const f=a._ff;if(!f||f.paused)return;ev(a,'timeupdate');
  sendVol()});
addEventListener('pagehide',()=>navigator.sendBeacon(API+'stop'));
})();
