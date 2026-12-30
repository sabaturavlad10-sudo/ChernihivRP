const cacheName='cr-rules-3.0.1',assets=['/','/app.webmanifest','/app192.png','/app512.png'];
const mapURL='https://i.ibb.co/rKsLYpds/4d9a8374-8628-4aa5-90ca-0757af14af21.png';
self.addEventListener('install',e=>e.waitUntil((async()=>{
 const c=await caches.open(cacheName);
 await c.addAll(assets.map(url=>new Request(url,{cache:'reload'})));
 await self.skipWaiting()
})()));
self.addEventListener('activate',e=>e.waitUntil((async()=>{
 for(const k of await caches.keys())if(k.startsWith('cr-rules-')&&k!==cacheName)await caches.delete(k);
 await self.clients.claim()
})()));
self.addEventListener('fetch',e=>{
 const req=e.request,u=new URL(req.url);
 if(req.method!=='GET')return;
 const map=req.url===mapURL;
 if(!map&&(u.origin!==location.origin||(!assets.includes(u.pathname)&&u.pathname!=='/index.html')))return;
 const key=map?mapURL:u.pathname==='/index.html'?'/':u.pathname;
 e.respondWith((async()=>{
 const c=await caches.open(cacheName);
 try{
 const r=await fetch(req,{signal:AbortSignal.timeout(5500)});
 if(r.ok||map&&r.type==='opaque'){
 if(key!=='/'||r.headers.get('content-type')?.includes('text/html'))await c.put(key,r.clone()).catch(()=>{});
 return r
 }
 return await c.match(key)||r
 }catch{return await c.match(key)||Response.error()}
 })())
})
