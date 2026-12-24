import { icon, flower } from './icons.js';

const $ = s => document.querySelector(s);
const main=$('#main'), drawer=$('#drawer');
const escapeHTML=value=>String(value).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const menu=[
  ['THALI','Rajasthani Thali','Mains','Dal, two sabzis, roti, rice, papad and a sweet.'],
  ['BAATI','Dal Baati Churma','Mains','Ghee-roasted baatis, panchmel dal and sweet churma.'],
  ['KACHORI','Pyaaz Kachori','Snacks','Flaky pastry with spiced onion and two chutneys.'],
  ['GATTE','Gatte ki Sabzi','Mains','Gram flour dumplings in a spiced yoghurt curry.'],
  ['MIRCHI','Mirchi Vada','Snacks','Potato-stuffed green chilli in crisp besan batter.'],
  ['POHA','Jodhpuri Poha','Snacks','Flattened rice, crunchy sev, peanuts and lemon.'],
  ['GHEWAR','Rabri Ghewar','Sweets','Honeycomb sweet with rabri, pistachio and rose.'],
  ['CHAI','Kulhad Chai','Drinks','Cardamom and ginger tea served in a clay cup.']
].map(([sku,name,category,description])=>({sku,name,category,description}));
const dish=k=>menu.find(d=>d.sku===k);
const types=[['All dishes','all'],['Mains','meal'],['Snacks','snack'],['Sweets','sweet'],['Drinks','tea'],['Saved','heart']];
const places=[['Ratanada',26.2811,73.0360],['Sardarpura',26.2747,73.0124],['Paota',26.2983,73.0442]];
const roles={customer:['Customer','user'],restaurant:['Restaurant','kitchen'],rider:['Rider','rider'],admin:['Admin','admin']};
const stage={PLACED:'Order placed',ACCEPTED:'Preparing your food',READY:'Ready for pickup',PICKED_UP:'On the way',DELIVERED:'Delivered',CANCELLED:'Cancelled'};
const storage='tomato.site.v1';
let cache={};try{cache=JSON.parse(localStorage.getItem(storage))||{}}catch{}
let {cart={},saved=[],place=0,session=null,retryKey=null}=cache;
if(session?.expires_at<=Date.now()/1000+5)session=null;
function persist(){try{localStorage.setItem(storage,JSON.stringify({cart,saved,place,session,retryKey}))}catch{}}
let prices={}, kitchen=[], category='All dishes',query='',auto=true,busy=false;
let overview={orders:[],offer:null}, chatHistory={}, activePanel='', stream=null, streamId='', lastPing=0, lastRef=0, gen=0, netError=false;
let simulation=null, simTimer, toastTimer, reportBusy=false;
let page=location.hash.slice(1)||'menu';
const current=()=>overview.orders.find(o=>!['CANCELLED','DELIVERED'].includes(o.status));
const isFinal=o=>['DELIVERED','CANCELLED'].includes(o.status);
const money=n=>!Number.isFinite(n)?'—':'₹'+(n/100).toLocaleString('en-IN',{maximumFractionDigits:2});
const lines=()=>menu.filter(d=>cart[d.sku]>0);
const total=()=>lines().reduce((t,d)=>t+prices[d.sku]*cart[d.sku],0);
const count=()=>lines().reduce((t,d)=>t+cart[d.sku],0);
const short=o=>'#'+o.id.slice(0,7).toUpperCase();
const when=o=>new Date(o.created_at*1000).toLocaleString('en-IN',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
const timeText=o=>o.stale?'Waiting for GPS':o.status==='DELIVERED'?'Delivered':o.status==='CANCELLED'?'Cancelled':o.eta_seconds==null?'Awaiting rider':o.eta_seconds<60?'Under a minute':Math.ceil(o.eta_seconds/60)+' min';
function toast(t){let el=$('#toast');el.textContent=t;el.classList.add('on');clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove('on'),4000)}
function btn(label,action,variant='primary',id='',extra=''){
 return `<button type="button" class="btn ${variant}" data-do="${action}" data-id="${id}" ${extra}>${label}</button>`;
}
function nav(){
 const role=Object.hasOwn(roles,page)?page:'customer';
 const n=current();
 $('#header').innerHTML=`<div class="wrap head">
 <div class="brand-zone"><button class="logo" data-do="menu" aria-label="Tomato home"><img src="/ui/art/mark.svg" alt="">Tomato</button><span class="divider"></span>
 <button class="place" data-do="place" title="Select delivery area">${icon('pin',19)}<span>${place===0?'Jodhpur':places[place][0]}</span>${icon('down',15)}</button></div>
 <nav><a class="${page==='menu'?'active':''}" href="#menu">Menu</a>
 <a class="${page==='orders'?'active':''}" href="#orders">My orders${n?'<i class="dot"></i>':''}</a>
 <button data-do="chat">Support</button></nav>
 <div class="tools"><button class="role" data-do="roles" aria-label="Switch view, currently ${roles[role][0]}">${icon(roles[role][1],22)}<span>${roles[role][0]}</span>${icon('down',15)}</button>
 <button class="bag" data-do="cart" aria-label="Cart, ${count()} items">${icon('bag',19)}<span>Cart</span><b>${count()}</b></button></div></div>`;
 $('#chat-launch').innerHTML=icon('help',26)+icon('spark',13);
}
function stepper(sku){
 const q=cart[sku]||0, name=dish(sku).name;
 return q?`<div class="stepper"><button data-do="minus" data-id="${sku}" aria-label="Remove one ${name}">${icon('minus',16)}</button><strong>${q}</strong><button data-do="add" data-id="${sku}" aria-label="Add one ${name}">${icon('add',16)}</button></div>`:`<button class="add" data-do="add" data-id="${sku}" aria-label="Add ${name}" ${prices[sku]?'':'disabled'}>Add ${icon('add',16)}</button>`;
}
function card(d){
 const f=saved.includes(d.sku);
 return `<article class="dish">
 <div class="photo"><button class="open-dish" data-do="food" data-id="${d.sku}" aria-label="View ${d.name}"><img src="/ui/art/${d.sku}.webp" alt="${d.name}"></button>
 <button data-do="heart" data-id="${d.sku}" aria-label="Save ${d.name}" aria-pressed="${f}" class="heart">${icon('heart',18)}</button></div>
 <div class="dish-copy"><h3><i class="veg" title="Vegetarian"></i><button data-do="food" data-id="${d.sku}">${d.name}</button></h3>
 <p>${d.description}</p>
 <div class="line"><strong class="price">${prices[d.sku]?money(prices[d.sku]):'—'}</strong>${stepper(d.sku)}</div></div></article>`;
}
function listMenu(){
 const grid=$('#food-grid');if(!grid)return;
 const visible=menu.filter(d=>(category==='All dishes'||d.category===category||(category==='Saved'&&saved.includes(d.sku)))&&
   (d.name+' '+d.description+' '+d.category).toLowerCase().includes(query.trim().toLowerCase()));
 grid.innerHTML=visible.map(card).join('')||empty(category==='Saved'&&!saved.length?'No saved dishes yet':'No matching dishes', category==='Saved'&&!saved.length?'Tap the heart on a dish to save it.':'Try another name or category.', btn('Show all dishes','clear','secondary'),'heart');
 document.querySelectorAll('.category').forEach(b=>b.setAttribute('aria-pressed',b.dataset.id===category));
}
function shop(){
 main.innerHTML=`<section class="hero">
 <div class="headline">
 <div class="script"><span></span>Flavours of<span></span></div>
 <h1>Jodhpur</h1>
 <p>Rajasthani favourites, delivered to your door.</p>
 <a class="explore" href="#dishes" data-do="explore">Explore menu ${icon('arrow',17)}</a>
 </div></section><div class="ribbon"></div>
 <section class="wrap menu" id="dishes"><div id="ribbon-status"></div><div class="line section-title">
 <h2>Our menu ${flower}</h2>
 <label class="search">${icon('search',20)}<input id="query" type="search" placeholder="Search dishes" aria-label="Search dishes" maxlength="64" value="${escapeHTML(query)}"></label></div>
 <div class="categories" aria-label="Menu categories">${types.map(([name,i])=>`<button data-do="category" data-id="${name}" class="category">${icon(i,18)}${name}</button>`).join('')}</div>
 <div class="food-grid" id="food-grid"></div></section>`;
 listMenu();banner();
}
function banner(){
 const el=$('#ribbon-status'),o=current();if(!el)return;
 el.innerHTML=netError?`<div class="callout">Can't reach the demo API. ${btn('Retry','retry','secondary')}</div>`:o?`<button class="callout" data-do="orders">${icon('rider',24)} ${short(o)} · ${stage[o.status]} <span>Track order ${icon('next',17)}</span></button>`:'';
}
function empty(title,subtitle,act,ic='bag'){
 return `<div class="empty"><div class="empty-icon">${icon(ic,36)}</div><h3>${title}</h3><p>${subtitle}</p>${act}</div>`;
}
function closeDrawer(){drawer.close();activePanel=''}
function panel(name,title,body){
 activePanel=name;
 drawer.innerHTML=`<div class="drawer-title line"><h2 id="drawer-title">${title}</h2><button class="circle" data-do="close" aria-label="Close">${icon('close')}</button></div><div class="drawer-body">${body}</div>`;
 if(!drawer.open)drawer.showModal();
}
function switchView(){
 panel('roles','Switch view',`<p>Try each side of your demo delivery. All four views share your orders in this browser.</p>
 <div class="choices">${Object.entries(roles).map(([id,[name,i]],j)=>`<button class="choice" data-do="go" data-id="${id==='customer'?'menu':id}">${icon(i,24)}<span>${name}<small>${['Browse dishes and track deliveries','Accept orders and mark food ready','Pick up and deliver orders','Monitor your demo and run simulations'][j]}</small></span>${icon('next',18)}</button>`).join('')}</div><a class="doclink" href="/docs" target="_blank" rel="noopener">API documentation ↗</a>`)
}
function locationPanel(back){
 panel('place','Deliver to',`<p>Choose a simulated delivery area in Jodhpur. No personal address is needed.</p><div class="choices">${places.map(([p],i)=>`<button data-do="select-place" data-id="${i}" data-back="${back?'cart':''}" class="choice ${place===i?'chosen':''}">${icon('pin')}<span>${p}<small>Jodhpur, Rajasthan</small></span>${place===i?icon('check'):''}</button>`).join('')}</div>`)
}
function foodPanel(sku){
 const d=dish(sku);panel('food',d.name,`<img class="big-food" src="/ui/art/${sku}.webp" alt="${d.name}"><p>${d.description}</p><div class="line"><span class="hflex"><i class="veg"></i>Vegetarian</span><b>${money(prices[sku])}</b></div><div class="line space">${stepper(sku)}${btn('View cart '+icon('next',17),'cart')}</div>`)
}
function basket(){
 if(!count()){panel('cart','Your cart',empty('Your cart is empty','Choose a dish from the Jodhpur menu.',btn('Explore menu','browse')));return}
 const active=current();
 panel('cart','Your cart',`<button class="choice compact" data-do="edit-place">${icon('pin')}<span>${places[place][0]}, Jodhpur<small>Demo delivery area</small></span><b>Change</b></button>
 ${lines().map(d=>`<div class="basket-row"><img src="/ui/art/${d.sku}.webp" alt=""><div>${d.name}<small>${money(prices[d.sku]*cart[d.sku])}</small></div>${stepper(d.sku)}</div>`).join('')}
 <div class="line space"><strong>Order total</strong><b class="price">${money(total())}</b></div>
 <div class="demo-box"><label><input id="auto" type="checkbox" ${auto?'checked':''}> Automatic demo delivery</label>
 <p>Keep this on to see a full delivery in about 45 seconds. Turn it off to run the restaurant and rider yourself.</p></div>
 ${active?btn('View current order','orders','primary wide'):btn('Place demo order · '+money(total()),'checkout','primary wide')}<p class="fine">${active?'Complete the current delivery before placing another.':'Simulated payment only. No money will be charged.'}</p>`);
}
function chat(){
 const order=current()||overview.orders[0];
 if(!order){panel('chat','Tomato support',empty('How can we help?','Place a demo order to ask about its location or a delay.',btn('Browse menu','browse'),'help'));return}
 const id=order.id;
 panel('chat','Tomato support',`<div class="chat"><div class="line"><strong>Order ${short(order)}</strong><small>AI support</small></div>
 <div id="messages"><div class="message">Ask about this order’s location, arrival time or delays.</div>${(chatHistory[id]||[]).map(([who,msg])=>`<div class="message ${who}">${escapeHTML(msg)}</div>`).join('')}</div>
 <div class="suggest">${['Where is my order?','Why is it late?'].map(q=>btn(q,'ask','secondary',q)).join('')}</div>
 <form id="question"><input aria-label="Ask a question" placeholder="Ask about your order…" required maxlength="500"><button type="submit" aria-label="Send message">${icon('send')}</button></form></div>`);
 $('#messages').scrollTop=$('#messages').scrollHeight;
}
async function ask(question){
 const o=current()||overview.orders[0];if(!o||!question.trim()||busy)return;
 const thread=chatHistory[o.id]??=[];thread.push(['mine',question]);chat();busy=true;
 try{const result=await api('support/ask','customer',{order_id:o.id,question});thread.push(['',result.answer])}
 catch(e){thread.push(['',e.message])}
 finally{busy=false;if(activePanel==='chat')chat()}
}
function routeMap(o){
 const target=places.find(p=>Math.abs(p[1]-o.dropoff.lat)<.00001)||places[0];
 const raw=o.location&&o.status==='PICKED_UP'?(o.location.lat-kitchen[0])/(o.dropoff.lat-kitchen[0]):0;
 const t=o.status==='DELIVERED'?1:Math.max(0,Math.min(1,raw||0));
 const route=[[66,185],[150,146],[195,162],[250,112],[345,112],[390,70],[465,72]];
 const n=Math.min(5,Math.floor(t*6)), f=t*6-n;
 const [x,y]=route[n].map((a,i)=>a+(route[n+1][i]-a)*f);
 return `<div class="map"><svg viewBox="0 0 540 258" role="img" aria-label="Illustrated delivery route to ${target[0]} with simulated rider position">
 <defs><pattern id="lanes" width="79" height="53" patternUnits="userSpaceOnUse" patternTransform="rotate(-22)"><rect width="79" height="53" fill="#f1ede2"/><path d="M0 0H79V53H0ZM0 24H79M34 24V53M55 0V24" fill="none" stroke="white" stroke-width="3"/></pattern></defs>
 <rect width="540" height="258" fill="url(#lanes)"/>
 <path d="M0 93 Q65 50 90 68T183 32L220 0H0ZM540 170 496 209 430 193 390 260H540" fill="#dce6ce"/>
 <path d="M303 236q-18-42 28-66t27-44q48 48-17 80-22 12-38 30" fill="#aed9e5"/>
 <path d="M-5 220 126 157 211 193 265 131 351 133 413 67 548 50M109 260 230 108 281 83 333-9M10 125 164 83 312 161 549 194M363 260 304 155 435-20" fill="none" stroke="#fff" stroke-width="10"/>
 <path d="M85 54V35H98V26H112V33H125V22H139V46H156V54Z" stroke="#b7a985" fill="#e6d4a1" stroke-width="2"/>
 <g font-size="11" text-anchor="middle" fill="#8a7f68"><text x="123" y="69">Mehrangarh</text><text x="275" y="183" letter-spacing="2">JODHPUR</text></g>
 <polyline points="${route.map(p=>p.join(',')).join(' ')}" stroke="white" stroke-width="10" stroke-linejoin="round" fill="none"/>
 <polyline points="${route.map(p=>p.join(',')).join(' ')}" stroke="#0e49ba" stroke-width="4" stroke-linejoin="round" stroke-dasharray="7 4" fill="none"/>
 <g fill="#0a3380" font-size="13" font-weight="bold" text-anchor="middle"><text x="78" y="219">Blue City Kitchen</text><text x="463" y="39">${target[0]}</text></g>
 <circle cx="66" cy="185" r="9" stroke="white" stroke-width="3" fill="#e37232"/><circle cx="465" cy="72" r="9" fill="#0b419e" stroke="white" stroke-width="3"/>
 </svg>${o.location?`<span id="moving" style="left:${x/5.4}%;top:${y/2.58}%">${icon("rider",23)}</span>`:''}
 <small>Simulated route</small></div>`;
}
function emptyOrders(){
 return empty('No orders yet','Add a dish and place a demo order to see how the delivery works.',btn('Browse menu','browse'),'receipt')
}
function itemText(o){return o.items.map(it=>it.quantity+' × '+(dish(it.sku)?.name||'Dish')).join(', ')}
function orderRows(data,admin=false){
 return data.map(o=>`<button class="history-row" data-do="details" data-id="${o.id}"><img src="/ui/art/${dish(o.items[0]?.sku)?.sku||'THALI'}.webp" alt=""><div><b>${short(o)} · ${stage[o.status]}</b><small>${admin?o.evidence:when(o)}</small></div><strong>${money(o.total)}</strong>${icon('next',16)}</button>`).join('');
}
function details(id){
 const o=overview.orders.find(o=>o.id===id);if(!o)return;
 panel('details','Order '+short(o),`<p>${stage[o.status]} · ${when(o)}</p><div class="stack">${o.items.map(it=>`<div class="line"><b>${it.quantity} × ${dish(it.sku)?.name||'Dish'}</b>${money(it.quantity*prices[it.sku])}</div>`).join('')}</div><div class="line space"><strong>Order total</strong><b class="price">${money(o.total)}</b></div><p>${o.paid?'Mock payment confirmed':'Payment pending'}</p>${isFinal(o)?btn('Add items to cart','again','primary',id):btn('Track order','orders')}`);
}
function tracker(o){
 const steps=['PLACED','ACCEPTED','READY','PICKED_UP','DELIVERED'],index=steps.indexOf(o.status);
 return `<div class="tracker box"><div class="line"><h3>${o.rider_id&&o.status==='READY'?'Rider assigned':stage[o.status]}</h3><strong class="eta">${timeText(o)}</strong></div>
 <p>${short(o)} · ${itemText(o)} · ${money(o.total)}</p>
 ${routeMap(o)}
 <div class="timeline">${steps.map((s,i)=>`<div class="${i<=index?'completed':''}"><span>${i<=index?icon('check',14):''}</span>${['Placed','Cooking','Ready','Picked up','Delivered'][i]}</div>`).join('')}</div></div>`;
}
function actions(o){
 const available=page==='restaurant'||page==='rider';
 const who=page==='rider'?'Restaurant':'Rider';
 const open=overview.offer;
 const seconds=open?Math.max(0,Math.ceil(open.expires_at-overview.now)):0;
 const payment=!o.paid?btn('Confirm mock payment','pay'):'';
 let action='',note='';
 if(o.paid && page==='restaurant'){
    if(o.status==='PLACED')action=btn('Accept order','change','primary','ACCEPTED');
    else if(o.status==='ACCEPTED')action=btn('Mark food ready','change','primary','READY');
    else note=o.rider_id?'The rider is handling this order.':'Dispatch is finding a rider.';
 }else if(o.paid && page==='rider'){
    if(o.status==='READY'&&!o.rider_id&&open)action=btn('Accept offer · '+seconds+'s','take','primary',open.offer_id);
    else if(o.status==='READY'&&o.rider_id)action=btn('Pick up order','change','primary','PICKED_UP');
    else if(o.status==='PICKED_UP') action=btn('Move rider','move','secondary')+btn('Mark delivered','change','primary','DELIVERED');
    else note=o.status==='READY'?'Waiting for the next offer.':'Waiting for the restaurant to mark food ready.';
 }
 return `<aside class="box actions"><div class="eyebrow">${o.automatic?'Automatic demo':'Manual demo'}</div><h3>${available?roles[page][0]+' controls':'Delivery details'}</h3>
 <p>${places.find(p=>p[1]===o.dropoff.lat)?.[0]||'Jodhpur'}, Jodhpur<br>${o.paid?'Mock payment confirmed':'Payment pending'}</p>
 ${o.automatic?'<p class="fine">This demo takes about 45 seconds. The ETA shows travel time at normal speed.</p>':''}
 ${page==='rider'?`<div class="online">${overview.online?'Online · GPS connected':'Awaiting rider signal'}</div>`:''}
 ${note?`<p>${note}</p>`:''}
 <div class="stack">${payment}${action}
 ${o.paid?btn(o.automatic?'Switch to manual':'Resume automatic demo','mode','secondary'):''}
 ${available?btn('View as '+who,'go','secondary',who.toLowerCase()):btn(icon('help',18)+' Ask about this order','chat','secondary')}
 ${!available&&!o.automatic&&o.paid?btn('Open '+(['PLACED','ACCEPTED'].includes(o.status)?'restaurant':'rider')+' view','go','primary',['PLACED','ACCEPTED'].includes(o.status)?'restaurant':'rider'):''}
 ${(page!=='rider'&&(['ACCEPTED','PLACED'].includes(o.status)||page==='restaurant'&&o.status==='READY'))?btn('Cancel order','confirm-cancel','plain'):''}</div></aside>`;
}
function dashboard(){
 const o=current(),recent=overview.orders[0];
 const previous=$('#moving')?.style;
 const admin=page==='admin';
 const title={admin:'Admin overview',restaurant:'Restaurant orders',rider:'Rider dashboard',orders:'My orders'}[page];
 const delivered=overview.orders.filter(o=>o.status==='DELIVERED');
 const activeOrder=o||((recent?.status==='DELIVERED'&&Date.now()/1000-recent.stage_at<150)?recent:null);
 main.innerHTML=`<section class="minor-hero"><div class="wrap"><div class="eyebrow">Jodhpur &nbsp; / &nbsp; Demo</div><h1>${title}</h1></div></section><div class="ribbon"></div>
 <section class="wrap workspace"><div class="line role-tabs">${Object.entries(roles).map(([id,[label,i]])=>btn(icon(i,17)+label,'go',page===id||(id==='customer'&&page==='orders')?'primary':'secondary',id==='customer'?'orders':id)).join('')}</div>
 <div id="ribbon-status"></div>
 ${admin?`<p class="subtle">Showing up to 50 orders from this browser’s demo session.</p>
 <div class="stats">${[['Orders',overview.orders.length],['Active',o?1:0],['Delivered',delivered.length],['Rider',overview.online?'Online':'Offline']].map(([k,v])=>`<div class="box"><small>${k}</small><b>${v}</b></div>`).join('')}</div>
 <div class="box sim"><div class="eyebrow">Dispatch simulator</div><h3>200 orders · 100 riders</h3><p>This shared test runs in a temporary database. It leaves your order history unchanged. One run is available every two minutes.</p><div id="sim-result">${simResult()}</div></div>`:''}
 ${activeOrder&&!admin?`<div class="work-grid">${tracker(activeOrder)}${o?actions(o):`<aside class="box"><div class="eyebrow">Complete</div><h3>Order delivered</h3><p>Live location sharing has ended.</p>${btn('Back to the menu','menu')}</aside>`}</div>`:''}
 ${!o&&!admin&&page!=='orders'&&!activeOrder?empty('No active deliveries','Start in the customer menu and turn off automatic delivery to control each step.',btn('Open menu','menu'),roles[page][1]):''}
 ${overview.orders.length?`<div class="box record"><h3>${admin?'Orders & delay reports':'Order history'}</h3>${orderRows(overview.orders,admin)}</div>`:admin||page==='orders'?emptyOrders():''}</section>`;
 const rider=$('#moving');
 if(rider&&previous&&previous.left!==rider.style.left&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
  rider.animate([{left:previous.left,top:previous.top},{left:rider.style.left,top:rider.style.top}],{duration:1250,easing:'ease-in-out'});
 }
 if(admin&&!simTimer)report();
 if(netError)banner();
}
function simResult(){
 const job=simulation||{};
 if(job.state==='running')return `<progress max="200" value="${job.delivered||0}"></progress><p>${job.created||0} placed · ${job.delivered||0} of 200 delivered</p>`;
 const result=job.state==='done'?`<p class="result">${job.delivered} delivered · ${job.duplicates} double assignments · ${job.overflows} capacity violations · ${job.seconds}s</p>`:job.state==='error'?'<p>Test could not finish. Please try again later.</p>':'';
 return result+btn('Run simulation','simulate');
}
async function report(){
 clearTimeout(simTimer);simTimer=null;
 if(reportBusy||page!=='admin'||!session)return;
 reportBusy=true;
 try{simulation=await api('demo/simulation','customer');if($('#sim-result'))$('#sim-result').innerHTML=simResult();if(simulation.state==='running')simTimer=setTimeout(report,1500)}
 catch(e){toast(e.message)}finally{reportBusy=false}
}
function render(){
 nav();
 if(!['orders','restaurant','rider','admin'].includes(page)){page='menu';shop()}else dashboard()
}
function go(to){
 closeDrawer();if(location.hash==='#'+to){page=to;render();scrollTo(0,0)}else location.hash=to;
}
window.addEventListener('hashchange',()=>{page=location.hash.slice(1)||'menu';render();scrollTo(0,0);ensurePage()});

async function api(path,role,body,extra={}){
 const headers={...extra};
 if(role)headers.Authorization='Bearer '+session?.[role]?.token;
 if(body!==undefined)headers['Content-Type']='application/json';
 const res=await fetch('/api/'+path,{method:body===undefined?'GET':'POST',headers,body:JSON.stringify(body),cache:'no-store',signal:AbortSignal.timeout(15000)});
 const data=await res.json();
 if(!res.ok){
  if(res.status===401||data.error?.code==='demo_only'){session=null;overview={orders:[],offer:null};persist();listen(null)}
  throw new Error(data.error?.message||'The server could not complete this action.')
 }
 return data;
}
let creating;
async function identify(){
 if(session?.expires_at>Date.now()/1000+5)return;
 if(!creating)creating=api('demo/session',null,{}).then(s=>{session=s;persist()}).finally(()=>creating=null);
 await creating;
}
async function ensurePage(){
 if(page==='menu'&&!session)return;
 try{await identify();await refresh();if(page==='admin')report()}catch(e){netError=true;banner();toast(e.message)}
}
function listen(o){
 if((o?.id||'')===streamId)return;
 if(stream)stream.abort();
 stream=null;streamId=o?.id||'';
 if(!o)return;
 const controller=new AbortController();stream=controller;
 (async()=>{
  try{
   const res=await fetch('/api/orders/'+o.id+'/track',{headers:{Authorization:'Bearer '+session.customer.token},signal:controller.signal});
   if(!res.ok)throw Error('Stream unavailable');
   const reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
   let buf='';
   for(;;){
    const {value,done}=await reader.read();if(done)break;buf+=value;
    let cut;
    while((cut=buf.indexOf('\n\n'))>=0){
     const block=buf.slice(0,cut);buf=buf.slice(cut+2);
     const data=block.split('\n').find(l=>l.startsWith('data:'));
     if(data&&!controller.signal.aborted){
      const state=JSON.parse(data.slice(5));const old=overview.orders.find(r=>r.id===state.id);
      if(!old||old.status!==state.status||old.rider_id!==state.rider_id||old.paid!==state.paid)refresh().catch(()=>{});
      else if(old.seen_at!==state.seen_at||old.stale!==state.stale){
       Object.assign(old,state);if(page!=='menu')dashboard()
      }
     }
    }
   }
  }catch{}finally{if(stream===controller){streamId='';stream=null}}
 })()
}
async function refresh(){
 if(!session)return;
 const seq=++gen;
 const before=JSON.stringify([overview.orders,overview.offer,overview.online]);
 const data=await api('demo/overview','customer');if(seq!==gen)return;
 overview=data;lastRef=Date.now();const recovered=netError;netError=false;
 const o=current();
 if(recovered||before!==JSON.stringify([data.orders,data.offer,data.online])||(data.offer&&page==='rider')){
  nav();if(page==='menu')banner();else dashboard();
 }
 listen(o);
}
async function heartbeat(){
 if(!session||busy||document.hidden)return;
 const o=current();
 if(Date.now()/1000>=session.expires_at){session=null;overview={orders:[],offer:null};persist();listen(null);render();return}
 try{
  if(o&&!o.automatic&&o.paid&&Date.now()-lastPing>4800){
   const pos=o.location||{lat:kitchen[0],lng:kitchen[1]};
   await ping(pos);
  }
  if(Date.now()-lastRef>(o?(page==='rider'?950:2800):18000))await refresh();
 }catch{netError=true;banner()}
}
async function ping(position){
 lastPing=Date.now();
 await api('riders/'+session.rider.id+'/location','rider',position)
}
async function checkout(){
 if(!count())return;
 if(!kitchen.length)throw Error('Menu unavailable. Please reload and try again.');
 await identify();
 if(!retryKey){retryKey=crypto.randomUUID();persist()}
 const [,lat,lng]=places[place];
 const body={restaurant_id:session.restaurant.id,dropoff:{lat,lng},items:lines().map(d=>({sku:d.sku,quantity:cart[d.sku]}))};
 const order=await api('orders','customer',body,{'Idempotency-Key':retryKey});
 cart={};retryKey=null;persist();closeDrawer();
 try{
  if(!order.paid)await api('demo/orders/'+order.id+'/pay','customer',{automatic:auto});
  if(!auto)await ping({lat:kitchen[0],lng:kitchen[1]})
 }finally{await refresh();go('orders')}
}
async function action(a,id,el){
 if(a==='checkout')return checkout();
 if(a==='retry'){await init();await ensurePage();return}
 if(a==='simulate'){
   await identify();simulation=await api('demo/simulation','customer',{});if($('#sim-result'))$('#sim-result').innerHTML=simResult();simTimer=setTimeout(report,1000);return;
 }
 const o=current();if(!o)return;
 const oid=o.id;
 if(a==='change'||a==='cancel'){
    const role=a==='cancel'?(page==='restaurant'?'restaurant':'customer'):page;
    await api('orders/'+oid+'/status',role,{status:a==='cancel'?'CANCELLED':id});
    if(a==='cancel')closeDrawer()
 }else if(a==='mode'){
    await api('demo/orders/'+oid+'/mode','customer',{automatic:!o.automatic});
 }else if(a==='pay'){
    await api('demo/orders/'+oid+'/pay','customer',{automatic:auto});
 }else if(a==='take'){
    await api('riders/'+session.rider.id+'/offers/'+id+'/accept','rider',{});
 }else if(a==='move'){
   const p=o.location||{lat:kitchen[0],lng:kitchen[1]};
   const towards=(x,i,y)=>x+(y-x)*Math.min(1,Math.abs((y-kitchen[i])/(y-x||.000000001))*.25);
   await ping({lat:towards(p.lat,0,o.dropoff.lat),lng:towards(p.lng,1,o.dropoff.lng)});
   toast('Rider location updated')
 }
 await refresh()
}
document.addEventListener('click',async e=>{
 const el=e.target.closest('[data-do]');if(!el)return;e.preventDefault();
 const {do:a,id}=el.dataset;
 if(a==='close')return closeDrawer();
 if(a==='menu'||a==='orders')return go(a);
 if(a==='go')return go(id);
 if(a==='roles')return switchView();
 if(a==='cart')return basket();
 if(a==='chat')return chat();
 if(a==='ask')return ask(id);
 if(a==='food')return foodPanel(id);
 if(a==='details')return details(id);
 if(a==='place'||a==='edit-place')return locationPanel(a==='edit-place');
 if(a==='select-place'){place=Number(id);retryKey=null;persist();nav();return el.dataset.back?basket():closeDrawer()}
 if(a==='browse'||a==='explore'){
    closeDrawer();if(page!=='menu')return go('menu');
    $('#dishes').scrollIntoView({behavior:'smooth'});return;
 }
 if(a==='category'||a==='clear'){
    category=id||'All dishes';if(a==='clear'){query='';$('#query').value=''}listMenu();return;
 }
 if(a==='heart'){saved=saved.includes(id)?saved.filter(s=>s!==id):[...saved,id];persist();listMenu();return}
 if(busy)return;
 if(a==='again'){
    const order=overview.orders.find(o=>o.id===id);
    for(const it of order.items)if(dish(it.sku))cart[it.sku]=it.quantity;
    retryKey=null;persist();nav();basket();return
 }
 if(a==='add'||a==='minus'){
    cart[id]=Math.max(0,Math.min(100,(cart[id]||0)+(a==='add'?1:-1)));
    retryKey=null;persist();nav();listMenu();
    if(activePanel==='cart')basket();if(activePanel==='food')foodPanel(id);
    if(a==='add'&&!drawer.open)toast(dish(id).name+' added to cart');
    return;
 }
 if(a==='confirm-cancel')return panel('cancel','Cancel this order?',`<p>This will end your simulated delivery.</p><div class="stack">${btn('Keep order','close')}${btn('Cancel order','cancel','plain')}</div>`);
 busy=true;el.disabled=true;
 try{await action(a,id,el)}
 catch(err){toast(err.message);if(drawer.open){let area=drawer.querySelector('.problem');if(!area){area=document.createElement('p');area.className='problem';drawer.querySelector('.drawer-body').prepend(area)}area.textContent=err.message}
 await refresh().catch(()=>{})}
 finally{busy=false;el.disabled=false}
});
document.addEventListener('input',e=>{if(e.target.id==='query'){query=e.target.value;listMenu()}if(e.target.id==='auto')auto=e.target.checked});
document.addEventListener('submit',e=>{if(e.target.id==='question'){e.preventDefault();ask(e.target.querySelector('input').value)}});
drawer.addEventListener('click',e=>{if(e.target===drawer&&e.clientX<drawer.getBoundingClientRect().left)closeDrawer()});
drawer.addEventListener('close',()=>{if(!drawer.open)activePanel=''});
window.addEventListener('storage',e=>{if(e.key===storage&&e.newValue){
 const s=JSON.parse(e.newValue);cart=s.cart;saved=s.saved;place=s.place;session=s.session;retryKey=s.retryKey;
 nav();listMenu();ensurePage();
}});
async function init(){
 try{const data=await api('demo/menu');prices=data.prices;kitchen=data.kitchen;netError=false}
 catch{netError=true}
 render()
}
render();await init();await ensurePage();setInterval(heartbeat,1000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)ensurePage()});

