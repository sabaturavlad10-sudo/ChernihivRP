const cacheName='cr-rules-3.0.7',assets=['/','/app.webmanifest','/app192.png','/app512.png','/winter-wide.webp','/winter-tall.webp','/winter-logo.webp'];
const mapURL='https://i.ibb.co/rKsLYpds/4d9a8374-8628-4aa5-90ca-0757af14af21.png';
self.addEventListener('install',e=>e.waitUntil((async()=>{
 const c=await caches.open(cacheName);
 await c.add(new Request('/',{cache:'reload'}));
 await self.skipWaiting()
})()));
self.addEventListener('activate',e=>e.waitUntil((async()=>{
 await self.clients.claim();
 const c=await caches.open(cacheName);
 for(const k of await caches.keys())if(k.startsWith('cr-rules-')&&k!==cacheName)await caches.delete(k);
 await Promise.allSettled(assets.slice(1).map(url=>c.add(url)))
})()));
self.addEventListener('fetch',e=>{
 const req=e.request,u=new URL(req.url),map=req.url===mapURL;
 if(req.method!=='GET'||(!map&&(u.origin!==location.origin||(!assets.includes(u.pathname)&&u.pathname!=='/index.html'))))return;
 const key=map?mapURL:u.pathname==='/index.html'?'/':u.pathname;
 const cache=caches.open(cacheName);
 const cached=cache.then(c=>c.match(key)).catch(()=>null);
 const network=fetch(req);
 e.waitUntil(network.then(async r=>{
  if((r.ok||map&&r.type==='opaque')&&(key!=='/'||r.headers.get('content-type')?.includes('text/html'))){
   const copy=r.clone();
   await (await cache).put(key,copy)
  }
 }).catch(()=>{}));
 const fresh=network.then(async r=>r.ok||map&&r.type==='opaque'?r:(await cached)||r).catch(async()=>await cached||Response.error());
 e.respondWith(Promise.race([fresh,cached.then(async r=>{
  if(!r)return fresh;
  if(key==='/')await new Promise(resolve=>setTimeout(resolve,350));
  return r
 })]))
});
