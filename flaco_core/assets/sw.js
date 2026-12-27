const C='flaco-shell-v1',AC='flaco-audio-v1',CH=1048576,SWV=2;
self.addEventListener('install',e=>{self.skipWaiting()});
self.addEventListener('activate',e=>{e.waitUntil(clients.claim())});
self.addEventListener('message',e=>{if(e.data&&e.data.t==='ping'&&e.source)e.source.postMessage({t:'pong',v:SWV})});
/* Cache de temas hi-res pesados: la pagina baja el archivo por trozos de 1 MiB a Cache Storage (/_fc/<id>/<calidad>/<n> + /meta)
   y este worker se lo sirve al <audio> en /_fc/<id>/<calidad>.<ext> como respuestas 206. Lo que falta lo espera o lo pide a la red. */
const FCRE=/^\/_fc\/(\d+)\/([A-Za-z0-9_]+)\.([A-Za-z0-9]+)$/;
const nap=ms=>new Promise(r=>setTimeout(r,ms));
const cu=(t,q,n)=>'/_fc/'+t+'/'+q+'/'+n;
async function frontier(ca,t,q,cap){let i=0;while(i<cap&&await ca.match(cu(t,q,i)))i++;return i}
async function fcServe(r,m){
 const tid=m[1],qid=m[2],net='/s/'+tid+'/'+qid+'.'+m[3],rg=r.headers.get('Range'),mt=rg&&/^bytes=(\d*)-(\d*)$/.exec(rg);
 const ca=await caches.open(AC),mr=await ca.match('/_fc/'+tid+'/'+qid+'/meta');
 if(!mr||!mt)return fetch(net,{headers:rg?{Range:rg}:{},credentials:'same-origin'});
 const meta=await mr.json(),size=meta.size,ch=meta.ch||CH;let s,en;
 if(mt[1]===''){s=Math.max(0,size-(+mt[2]));en=size-1}else{s=+mt[1];en=mt[2]===''?size-1:Math.min(+mt[2],size-1)}
 if(!(s<=en)||s>=size)return new Response(null,{status:416,headers:{'Content-Range':'bytes */'+size}});
 en=Math.min(en,s+8*ch-1);
 const c0=Math.floor(s/ch);let first=await ca.match(cu(tid,qid,c0));
 if(!first&&!meta.done){/* si es el trozo que la pagina esta por bajar, se espera (hasta 25 s); si es un salto lejano, va a la red */
  const f=await frontier(ca,tid,qid,Math.ceil(size/ch));
  if(c0<=f+3){for(let w=0;w<100&&!first;w++){await nap(250);first=await ca.match(cu(tid,qid,c0))}}}
 if(!first)return fetch(net,{headers:{Range:'bytes='+s+'-'+Math.min(en,s+2*ch-1)},credentials:'same-origin'});
 const parts=[];let last=c0-1;
 for(let c=c0;c<=Math.floor(en/ch);c++){const x=c===c0?first:await ca.match(cu(tid,qid,c));if(!x)break;parts.push(new Uint8Array(await x.arrayBuffer()));last=c}
 en=Math.min(en,Math.min(size,(last+1)*ch)-1);
 const all=new Uint8Array(parts.reduce((a,p)=>a+p.length,0));let o=0;for(const p of parts){all.set(p,o);o+=p.length}
 const body=all.subarray(s-c0*ch,en-c0*ch+1);
 return new Response(body,{status:206,headers:{'Content-Type':meta.type||'audio/flac','Content-Range':'bytes '+s+'-'+en+'/'+size,'Content-Length':String(body.length),'Accept-Ranges':'bytes','Cache-Control':'no-store'}});
}
self.addEventListener('fetch',e=>{const r=e.request;
 if(r.method==='GET'){const u=new URL(r.url);if(u.origin===self.location.origin){
  /* abrir el audio directo en una pestana (navegacion) no se atiende nunca: si no, este worker lo re-pedia con fetch() como si fuera del <audio> y saltaba el bloqueo del servidor */
  if(r.mode==='navigate'&&/^\/(s|_fc|wiimc\/s)\//.test(u.pathname.replace(/\/{2,}/g,'/'))){e.respondWith(new Response('No permitido',{status:403,headers:{'Content-Type':'text/plain; charset=utf-8','Cache-Control':'no-store'}}));return}
  const m=FCRE.exec(u.pathname);
  if(m&&r.mode!=='navigate'){e.respondWith(fcServe(r,m).catch(()=>fetch('/s/'+m[1]+'/'+m[2]+'.'+m[3],{credentials:'same-origin'})));return}}}
 if(r.method!=='GET'||r.mode!=='navigate')return;
 e.respondWith(fetch(r).then(res=>{if(res.ok){const c=res.clone();caches.open(C).then(x=>x.put('/shell',c))}return res})
  .catch(()=>caches.match('/shell').then(x=>x||new Response('Sin conexi\u00f3n con el servidor',{status:503,headers:{'Content-Type':'text/plain; charset=utf-8'}}))))});
