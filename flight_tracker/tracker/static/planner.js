/* The trip planner's page: list, map, search, import, and saving to the tracker (see trips.py). */
{
const{IDEAL,FIELDS,hm,iso,addDays,has,km}=Core;
const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const uid=()=>Math.random().toString(36).slice(2,10),COL=['#d1342f','#1261b5','#1d7a46','#7a3fa8','#c2570c','#0c7c86','#b0246f','#5b5f1a'];
const colour=d=>d?COL[(d-1)%COL.length]:'#4b535c',MODES={walk:'Walk',transit:'Transit',drive:'Drive',bike:'Bike'};
const dateText=(d,o={weekday:'short',day:'numeric',month:'short'})=>d.toLocaleDateString(undefined,o);
const clock=new Intl.DateTimeFormat(undefined,{hour:'numeric',minute:'2-digit'}),ht=m=>clock.format(new Date(2000,0,1,0,Math.round(m))),ts=s=>s&&Core.toMin(s)!=null?ht(Core.toMin(s)):'';Core.showAs(ht);
const dur=m=>m<60?m+' min':Math.floor(m/60)+' h'+(m%60?' '+m%60+' min':'');
const dist=k=>k<1?Math.round(k*100)*10+' m':k.toFixed(1)+' km';
const newTrip=(o={})=>({id:uid(),name:'New trip',start:iso(addDays(iso(new Date()),1)),days:3,dayStart:'09:00',starts:{},base:{},far:'transit',walkMax:1.5,legs:{},events:[],places:[],...o});
const newPlace=o=>({id:uid(),type:'',name:'',addr:'',lat:null,lng:null,day:0,hours:'',ideal:'any',dur:60,notes:'',...o});

function sample(){
 const d=new Date();d.setDate(d.getDate()+21);while(d.getDay()!==6)d.setDate(d.getDate()+1);
 const P=(name,lat,lng,day,hours,ideal,dur,notes='')=>newPlace({name,lat,lng,day,hours,ideal,dur,notes});
 const t=newTrip({name:'Lisbon long weekend (sample)',start:iso(d),days:3});
 t.places=[P('Jerónimos Monastery',38.6979,-9.2068,1,'Tu-Su 09:30-18:00','morning',75,'Queues build after 11'),P('Pastéis de Belém',38.6975,-9.2032,1,'08:00-21:00','any',30),P('MAAT',38.6959,-9.1945,1,'We-Mo 10:00-19:00','any',75),P('LX Factory',38.7035,-9.1786,1,'','any',75,'Bookshop and lunch'),P('Time Out Market',38.7070,-9.1459,1,'10:00-24:00','evening',75),
 P('São Jorge Castle',38.7139,-9.1335,2,'09:00-18:00','morning',90),P('Miradouro da Senhora do Monte',38.7191,-9.1327,2,'24/7','sunset',45),P('Lisbon Cathedral',38.7098,-9.1326,2,'Mo-Sa 10:00-18:00','any',40),P('Praça do Comércio',38.7075,-9.1364,2,'24/7','any',30),
 P('Lisbon Oceanarium',38.7635,-9.0937,3,'10:00-20:00','any',120),P('Gulbenkian Museum',38.7372,-9.1545,3,'We-Mo 10:00-18:00','any',120)];
 return t}

/* ---------- Trips, saved on the tracker ----------
   M holds what the tracker last told us about each trip (its version, who it's shared with, and "base", the copy we
   started from). Edits show at once and are sent a moment later. If someone else saved first, the tracker answers 409
   with their copy and Core.merge combines the two. Edits not yet sent are also kept in this browser. */
const M=new Map(),S={trips:[],cur:null},undo=[],USER=document.body.dataset.user,DRAFT='ft-trip-drafts-'+USER,CUR='ft-trip-'+USER;
let view=1,sel=null,groups=[],problem='',routes=new Map(),pinFor=null,pinning=false;
const trip=id=>S.trips.find(t=>t.id===id),T=()=>trip(S.cur)||S.trips[0],isSample=t=>t.id==='sample',copy=o=>JSON.parse(JSON.stringify(o));
const put=t=>{const i=S.trips.findIndex(x=>x.id===t.id);if(i<0)S.trips.push(t);else S.trips[i]=t};
const dirty=id=>M.has(id)&&!Core.same(M.get(id).base,trip(id));
const local={get:k=>{try{return JSON.parse(localStorage.getItem(k))}catch{return null}},set:(k,v)=>{try{v==null?localStorage.removeItem(k):localStorage.setItem(k,JSON.stringify(v))}catch{}}};
function show(id){pop?.remove();S.cur=id;view=1;sel=null;local.set(CUR,id);render()}
function commit(fn){const t=T(),before=JSON.stringify(t);fn();const after=JSON.stringify(t);if(before!==after){undo.push({id:t.id,before,after});if(undo.length>40)undo.shift();push(t.id)}draw()}

/* Answers {ok,status,data}, or null after telling the person what went wrong. */
async function call(method,url,body,keepalive){
 try{const r=await fetch(url,{method,keepalive,signal:AbortSignal.timeout?.(20000),headers:body?{'content-type':'application/json'}:{},body:body&&JSON.stringify(body)});
  return{ok:r.ok,status:r.status,data:await r.json().catch(()=>null)}}catch{return{ok:false,status:0,data:null}}}
const why=r=>r.status===401?'You were signed out. Reload the page to sign in again.':r.status===0?'No connection.':typeof r.data?.detail==='string'?r.data.detail:'';
async function api(method,url,body,fail){const r=await call(method,url,body);if(r.ok)return r;toast((fail+' '+why(r)).trim());return null}

/* Takes in a copy from the tracker, keeping any edits of ours that it doesn't have yet. */
function adopt(r,sent){
 const m=M.get(r.id),theirs={...r.data,id:r.id},{data,...info}=r;
 if(m&&r.version<=m.version)return false;
 put(m?Core.merge(sent||m.base,trip(r.id),theirs):theirs);M.set(r.id,{...m,...info,base:copy(theirs)});return true}
function forget(id){M.delete(id);S.trips=S.trips.filter(t=>t.id!==id);for(let i=undo.length;i--;)if(undo[i].id===id)undo.splice(i,1);keepDrafts();fallback();if(S.cur!==id)return;S.cur=S.trips[0].id;view=1;sel=null}
/* With no trips yet there is a sample to look around in. It is never saved. */
function fallback(){
 if(M.size)S.trips=S.trips.filter(t=>!isSample(t));
 else if(!S.trips.length){const t=sample();t.id='sample';for(let d=1;d<=t.days;d++)orderDay(t,d,'smart');S.trips=[t];S.cur=t.id}}
function keepDrafts(){const d={};for(const id of M.keys())if(dirty(id))d[id]={base:M.get(id).base,mine:trip(id)};local.set(DRAFT,Object.keys(d).length?d:null)}
function push(id,wait=700){const m=M.get(id);if(!m)return;keepDrafts();clearTimeout(m.timer);m.timer=setTimeout(()=>send(id),wait);state()}
async function send(id,leaving){
 const m=M.get(id);if(!m||m.busy||!dirty(id))return state();
 m.busy=true;clearTimeout(m.timer);const sent=copy(trip(id)),body={version:m.version,data:sent};
 const r=await call('PUT','/api/trips/'+id,body,leaving&&JSON.stringify(body).length<60000);
 const now=M.get(id);if(!now)return;now.busy=false;problem='';
 if(r.ok){adopt(r.data,sent);keepDrafts();if(dirty(id))push(id);else draw()}
 else if(r.status===409){adopt(r.data);keepDrafts();if(r.data.by)toast(`${r.data.by} changed this trip too. Both sets of changes were kept.`);draw();push(id,50)}
 else if(r.status===404){const n=trip(id).name;forget(id);draw();toast(`“${n}” was deleted or is no longer shared with you.`)}
 else{problem=why(r)||'Your changes are not saved yet.';if(r.status!==401&&r.status!==422)push(id,8000)}
 state()}
/* Looks for other people's changes: a tiny request every 20 seconds while the page is open, then the trips if one changed. */
let made=0;
async function check(first){
 if(!first){if(document.hidden)return;const v=await call('GET','/api/trips/versions');if(!v.ok)return;
  const ids=Object.keys(v.data);if(ids.length===M.size&&ids.every(id=>M.get(id)?.version>=v.data[id]))return}
 const n=made,r=await call('GET','/api/trips');if(!r.ok)return r;
 groups=r.data.groups;const here=new Set(r.data.trips.map(t=>t.id));let news='';
 for(const t of r.data.trips){const had=M.has(t.id);if(!adopt(t)||first)continue;if(had&&t.by)news=`${t.by} changed “${t.data.name}”.`;else if(!had&&!t.mine)news=`${t.owner} shared “${t.data.name}” with you.`}
 // A trip made while this request was on its way isn't in the answer, so only then skip looking for removed ones.
 if(n===made)for(const id of[...M.keys()])if(!here.has(id)){news=`“${trip(id).name}” was deleted or is no longer shared with you.`;forget(id)}
 fallback();if(!first){draw();if(news)toast(news)}return r}
async function create(t,group=null){
 const{id,...data}=t,r=await api('POST','/api/trips',{data,group_id:group},'The trip could not be saved.');if(!r)return false;
 made++;adopt(r.data);fallback();view=1;sel=null;S.cur=r.data.id;local.set(CUR,S.cur);return true}
function state(){
 const t=T(),m=t&&M.get(t.id),e=$('state');if(!t)return;
 e.className=problem&&dirty(t.id)?'bad':'';
 e.textContent=isSample(t)?'A sample to look around in. Changes to it are not saved. Import a sheet or pick “New trip…” to start yours.':
  [m.group?'Shared with '+m.group:'Only you',m.mine?'':'made by '+m.owner,!dirty(t.id)?'saved':problem||'saving…'].filter(Boolean).join(' · ')}
async function start(){
 const r=await check(true);
 if(!r.ok){if(r.status===401){location='/login';return}$('state').className='bad';$('state').textContent='Your trips could not be loaded. '+(why(r)||'Reload the page to try again.');$('panel').querySelectorAll('button,select,input').forEach(x=>x.disabled=true);return}
 const d=local.get(DRAFT)||{};
 for(const id in d)if(M.has(id)&&d[id].base&&d[id].mine){put(Core.merge(d[id].base,d[id].mine,trip(id)));push(id)}
 const q=new URLSearchParams(location.search),want=q.get('trip'),group=+q.get('group');
 S.cur=[want,local.get(CUR),S.trips.at(-1).id].find(trip);local.set(CUR,S.cur);if(want||group)history.replaceState(null,'','/trips');
 render();initMap();if(groups.some(g=>g.id===group))settings(newTrip(),group);
 setInterval(check,20000);
 addEventListener('visibilitychange',()=>{if(document.hidden)for(const id of M.keys())send(id,true);else check()});
 addEventListener('online',()=>{for(const id of M.keys())send(id)})}
function onDay(t,d){return t.places.filter(p=>!p.stay&&(d?p.day===d:!(p.day>=1&&p.day<=t.days)))}
const fixed=p=>/^\d/.test(p.ideal||'');
function orderDay(t,d,mode){const o=Core.optimise(t,d,onDay(t,d),mode);setOrder(t,o)}
function setOrder(t,o){const ids=new Set(o.map(p=>p.id));let i=0;t.places=t.places.map(p=>ids.has(p.id)?o[i++]:p)}
let tt;function toast(m){$('toast').textContent=m;$('toast').hidden=false;clearTimeout(tt);tt=setTimeout(()=>$('toast').hidden=true,5000)}
/* A field's change event fires between pressing and releasing a button; redrawing then would swallow the click. */
let down=false,wait=false,drag=null;addEventListener('pointerdown',()=>down=true,true);for(const e of['pointerup','pointercancel','dragend'])addEventListener(e,()=>{down=false;if(wait){wait=false;setTimeout(render)}},true);
/* Someone else's change can arrive while you type. Redrawing would lose the half-typed text, so wait until you leave the box. */
const typing=()=>{const a=document.activeElement;return a&&$('list').contains(a)&&a.defaultValue!==undefined&&a.type!=='checkbox'&&a.value!==a.defaultValue};
$('list').addEventListener('focusout',()=>setTimeout(()=>{if(wait&&!down&&!drag&&!typing()){wait=false;render()}}));
function draw(){if(down||drag||typing())wait=true;else setTimeout(render)}

/* ---------- Outside services ---------- */
const queue=(gap=>{let next=0;return fn=>{const at=Math.max(Date.now(),next);next=at+gap;return new Promise(r=>setTimeout(r,at-Date.now())).then(fn)}});
const qRoute=queue(1100),qNom=queue(1100),qPhoton=queue(350);
async function getJSON(u){const r=await fetch(u,{signal:AbortSignal.timeout?.(15000)});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
/* Photon answers while you type. Nominatim is slower and does not allow that, so it only steps in for whole searches. */
let photonBad=0;
const kind=(k,v)=>k==='shop'||v==='marketplace'?'Shopping':/restaurant|cafe|fast_food|food_court|^bar$|pub|ice_cream|bakery/.test(v||'')?'Food':/theme_park|zoo|aquarium|cinema|theatre|stadium|sports|water_park/.test(v||'')?'Activity':k==='tourism'&&!/hotel|hostel|guest_house|apartment|motel/.test(v||'')||k==='historic'||/place_of_worship|^park$|garden|viewpoint/.test(v||'')?'Sight Seeing':'';
async function photon(q,near,limit){
 const j=await qPhoton(()=>getJSON('https://photon.komoot.io/api/?limit='+limit+'&q='+encodeURIComponent(q)+(near?'&lat='+near.lat.toFixed(3)+'&lon='+near.lng.toFixed(3):'')));
 return(j.features||[]).map(f=>{const p=f.properties,a=[[p.housenumber,p.street].filter(Boolean).join(' '),p.district,p.city||p.county,p.state,p.country].filter(Boolean);
  return{name:p.name||a[0]||q,addr:[...new Set(a)].filter(x=>x!==p.name).join(', '),lng:f.geometry.coordinates[0],lat:f.geometry.coordinates[1],osm:p.osm_type&&p.osm_id?p.osm_type+p.osm_id:null,type:kind(p.osm_key,p.osm_value)}})}
async function nominatim(q,near,limit){
 const box=near?`&viewbox=${near.lng-1},${near.lat+1},${near.lng+1},${near.lat-1}`:'';
 const j=await qNom(()=>getJSON('https://nominatim.openstreetmap.org/search?format=jsonv2&extratags=1&limit='+limit+'&q='+encodeURIComponent(q)+box));
 return j.map(p=>({name:p.name||p.display_name.split(',')[0],addr:p.display_name.split(', ').slice(p.name?1:0).join(', '),lng:+p.lon,lat:+p.lat,osm:p.osm_type?p.osm_type[0].toUpperCase()+p.osm_id:null,hours:p.extratags?.opening_hours||'',type:kind(p.category,p.type)}))}
async function find(q,near,limit=6,typing=false){
 let got=[];if(photonBad<2)try{got=await photon(q,near,limit);photonBad=0}catch(e){photonBad++;if(typing)throw e}else if(typing)throw Error('typing');
 return got.length||typing?got:nominatim(q,near,limit)}
const openKnown=p=>p.hours&&!/^closed [^;:\d]*$/i.test(p.hours);
async function fillHours(tripId,ids){
 const t=trip(tripId),ps=t?.places.filter(p=>ids.includes(p.id)&&p.osm&&!p.stay&&!openKnown(p))||[];
 for(let i=0;i<ps.length;i+=40){const b=ps.slice(i,i+40);
  try{const j=await qNom(()=>getJSON('https://nominatim.openstreetmap.org/lookup?format=jsonv2&extratags=1&addressdetails=0&osm_ids='+b.map(p=>p.osm).join(',')));
   const now=trip(tripId);for(const r of j){const h=r.extratags?.opening_hours;if(h)now?.places.filter(p=>p.osm===r.osm_type[0].toUpperCase()+r.osm_id&&!openKnown(p)).forEach(p=>p.hours=h+(p.hours?', '+p.hours:''))}
   draw();push(tripId)}catch{toast('Opening hours could not be looked up. You can type them in.')}}}
/* One request per run of stops that share a travel mode. Transit has no open worldwide source, so it stays an estimate. */
const rkey=(a,b,m)=>[a.lat,a.lng,b.lat,b.lng].map(x=>x.toFixed(5))+m,routed=(a,b,m)=>{const r=routes.get(rkey(a,b,m));return r&&r.min!=null?r:null};
function loadRoutes(t,d){
 const s=Core.schedule(t,d,onDay(t,d)),pts=[];if(s.base)pts.push({p:s.base});s.rows.forEach(r=>has(r.p)&&pts.push({p:r.p,m:r.leg?.mode}));if(s.back)pts.push({p:s.home,m:s.back.mode});
 for(let i=1;i<pts.length;){const m=pts[i].m;let j=i;while(j<pts.length&&pts[j].m===m)j++;
  const run=pts.slice(i-1,j).map(x=>x.p);i=j;if(!m||m==='transit'||m==='far')continue;
  const need=run.slice(1).some((b,k)=>!routes.has(rkey(run[k],b,m)));if(!need)continue;
  run.slice(1).forEach((b,k)=>routes.set(rkey(run[k],b,m),{}));
  const host=m==='drive'?'https://router.project-osrm.org/route/v1/driving/':'https://routing.openstreetmap.de/routed-'+(m==='walk'?'foot/route/v1/foot/':'bike/route/v1/bike/');
  qRoute(()=>getJSON(host+run.map(p=>p.lng.toFixed(5)+','+p.lat.toFixed(5)).join(';')+'?overview=full&geometries=geojson&steps=true')).then(j=>{
   const r=j.routes?.[0];if(!r)return;r.legs.forEach((l,k)=>routes.set(rkey(run[k],run[k+1],m),{min:l.duration/60+(m==='drive'?5:0),km:l.distance/1000,line:l.steps.flatMap(s=>s.geometry.coordinates)}));draw()}).catch(()=>{})}}

/* ---------- Google Maps links ---------- */
const gmode={walk:'walking',transit:'transit',drive:'driving',bike:'bicycling'},ll=p=>p.lat+','+p.lng;
const gdir=(a,b,m)=>'https://www.google.com/maps/dir/?api=1&origin='+ll(a)+'&destination='+ll(b)+'&travelmode='+gmode[m];
const gfind=p=>'https://www.google.com/maps/search/?api=1&query='+encodeURIComponent([p.name,p.addr||(has(p)?ll(p):'')].filter(Boolean).join(', '));
function gday(s){const p=[s.base,...s.rows.map(r=>r.p),s.back&&s.home].filter(has).slice(0,11);if(p.length<2)return'';
 return'https://www.google.com/maps/dir/?api=1&origin='+ll(p[0])+'&destination='+ll(p.at(-1))+(p.length>2?'&waypoints='+encodeURIComponent(p.slice(1,-1).map(ll).join('|')):'')+'&travelmode='+(T().far==='drive'?'driving':'walking')}

/* ---------- List ---------- */
const plan=(t,d)=>Core.schedule(t,d,onDay(t,d),routed);
function hoursText(p,date){const h=Core.hoursOn(p.hours,date);return!p.hours?'Hours not known':h===undefined?'Hours: '+p.hours:!h.length?'Closed '+dateText(date,{weekday:'long'}):h[0][0]===0&&h[0][1]===1440?'Always open':'Open '+h.map(x=>ht(x[0])+' to '+(x[1]===1440?'midnight':ht(x[1]))).join(', ')}
const idealText=p=>/^\d/.test(p.ideal)?'Set for '+ts(p.ideal):p.ideal&&p.ideal!=='any'?'Best: '+IDEAL[p.ideal][0].toLowerCase():'';
function legRow(a,b,l){if(!l||l.none)return'';if(l.long)return`<div class="gap">Long journey to ${esc(b.name)}, ${Math.round(l.long).toLocaleString()} km. Its travel time is not counted.</div>`;const k=a.id+'>'+b.id;
 return`<div class="leg ${l.mode==='transit'?'dash':''}"><select data-leg="${k}" id="lm-${k}" aria-label="How to get to ${esc(b.name)}"><option value="">${l.auto?MODES[l.mode]+' (auto)':'Auto'}</option>${Object.entries(MODES).map(([v,n])=>`<option value="${v}" ${!l.auto&&l.mode===v?'selected':''}>${n}</option>`).join('')}</select>
 <input data-legmin="${k}" id="ln-${k}" inputmode="numeric" value="${l.min}" aria-label="Minutes to ${esc(b.name)}"><span>min · ${dist(l.km)}${l.set?' · your time':l.real?'':' · rough guess'}</span> <a href="${gdir(a,b,l.mode)}" target="_blank" rel="noopener">${l.mode==='transit'?'Find trains and buses':'Directions'}</a></div>`}
function editor(p){const t=T(),fx=fixed(p);
 return`<div class="edit"><label class="wide">Name<input data-e="name" id="e-name" value="${esc(p.name)}"></label>
 ${p.stay?`<label>Check in<input type="date" data-e="in" id="e-in" value="${p.stay.in}"></label><label>Check out<input type="date" data-e="out" id="e-out" value="${p.stay.out}"></label>`:`<label>Day<select data-e="day" id="e-day"><option value="0">Not planned</option>${Array.from({length:t.days},(_,i)=>`<option value="${i+1}" ${p.day===i+1?'selected':''}>Day ${i+1}, ${dateText(addDays(t.start,i))}</option>`).join('')}</select></label>
 <label>Minutes there<input data-e="dur" id="e-dur" type="number" min="5" step="5" value="${p.dur}"></label>
 <label>Ideal time<select data-e="ideal" id="e-ideal">${Object.entries(IDEAL).map(([k,v])=>`<option value="${k}" ${p.ideal===k?'selected':''}>${v[0]}</option>`).join('')}<option value="fixed" ${fx?'selected':''}>Exact time</option></select></label>
 ${fx?`<label>At<input data-e="at" id="e-at" type="time" value="${p.ideal}"></label>`:'<span></span>'}
 <label class="wide">Opening hours<input data-e="hours" id="e-hours" value="${esc(p.hours)}" placeholder="Tue-Sun 9am-5pm, closed Mon"></label>
 <label>Kind<select data-e="type" id="e-type"><option value="">Other</option>${Object.entries(CATS).map(([k,c])=>`<option value="${KINDS[k]}" ${Core.catOf(p)===k?'selected':''}>${c[1]}</option>`).join('')}</select></label><span></span>
 <label class="check wide"><input type="checkbox" data-e="book" id="e-book" ${p.book?'checked':''}>Still needs booking</label>`}
 <label class="wide">Notes<textarea data-e="notes" id="e-notes" rows="2">${esc(p.notes)}</textarea></label>
 <div class="wide row"><button data-a="locate">${has(p)?'Move pin':'Place on map'}</button><button data-a="base">${p.stay?'Not a hotel':'Use as hotel'}</button><button data-a="del">Remove</button></div>
 <a class="wide" href="${esc(gfind(p))}" target="_blank" rel="noopener">Check it on Google Maps</a></div>`}
function stopRow(p,n,r,date){
 return`<li><div class="stop" data-id="${p.id}"><span class="num" draggable="true" title="Drag to reorder">${n}</span><div><button class="name" data-a="sel" id="n-${p.id}" aria-expanded="${sel===p.id}">${esc(p.name)}</button>
 <div class="meta">${[p.must?'Must-do':'',p.type,r?hoursText(p,date):p.hours,p.stay?dateText(addDays(p.stay.in,0))+' to '+dateText(addDays(p.stay.out,0)):'',idealText(p),p.stay?'':dur(p.dur)].filter(Boolean).map(esc).join(' · ')}</div>${p.notes?`<div class="meta">${esc(p.notes)}</div>`:''}
 ${(r?r.issues:has(p)?[]:['Not on the map yet']).map(i=>`<span class="warn">${esc(i)}</span>`).join('')}${p.check?`<span class="warn">${p.check==='area'?'Only the area was found. Check this pin.':'Far from the other places. Check this pin.'}</span>`:''}${p.book?'<span class="warn">Needs booking</span>':''}</div>
 <div class="when">${r?ht(r.begin)+'<br>'+ht(r.end):''}${p.stay?'':`<div class="mv"><button data-a="up" id="up-${p.id}" aria-label="Move ${esc(p.name)} up">▲</button><button data-a="down" id="dn-${p.id}" aria-label="Move ${esc(p.name)} down">▼</button></div>`}</div>${sel===p.id?editor(p):''}</div></li>`}
function eventsOf(t,d){const k=iso(addDays(t.start,d-1)),e=(t.events||[]).filter(e=>e.date===k).sort((a,b)=>a.time<b.time?-1:1);return e.length?`<ul class="ev">${e.map(e=>`<li><b>${esc(ts(e.time))}</b> ${esc(e.text)}</li>`).join('')}</ul>`:''}
function renderDay(t,d){
 const s=plan(t,d);let h=eventsOf(t,d)+hotelPick(t,d);
 if(!s.rows.length)return h+`<p class="empty">Nothing planned for this day. Search for a place above, drop a pin on the map, or import a sheet.</p>`+extraList(t,d);
 h+=extraList(t,d);if(filtering())h+='<h2>This day</h2>';
 h+=`<p class="sum"><b>${ht(s.rows[0].leg?Core.toMin(t.starts[d]||t.dayStart):s.rows[0].begin)} to ${ht(s.end)}</b> · ${s.rows.length} stop${s.rows.length>1?'s':''} · ${dur(s.travel)} travelling · ${dist(s.km)}${s.issues?` · <span class="err">${s.issues} timing problem${s.issues>1?'s':''}</span>`:''}</p>`;
 h+=`<fieldset><legend>Order this day by</legend><div class="seg"><button data-o="smart" title="Balances travel, opening hours and ideal times">Best mix</button><button data-o="distance" title="Shortest way round from your hotel and back">Shortest route</button><button data-o="hours" title="Arrive while places are open">Opening hours</button><button data-o="ideal" title="Match each place's ideal time">Ideal time</button></div></fieldset><ol class="stops">`;
 let prev=s.base;s.rows.forEach((r,i)=>{if(prev&&r.leg)h+=`<li>${legRow(prev,r.p,r.leg)}</li>`;
  if(r.wait>=5)h+=`<li class="gap">${dur(Math.round(r.wait))} free before this stop</li>`;
  h+=stopRow(r.p,i+1,r,s.date);if(has(r.p))prev=r.p});
 if(s.back)h+=`<li>${legRow(prev,s.home,s.back)}</li>${s.back.long?'':`<li class="gap">At ${esc(s.home.name)} by ${ht(s.end)}</li>`}`;
 const g=gday(s);
 return h+`</ol><div class="tools"><label class="row">Start at <input type="time" id="daystart" value="${t.starts[d]||t.dayStart}" style="width:auto"></label>${g?`<a class="btn" href="${g}" target="_blank" rel="noopener">Open route in Google Maps</a>`:''}</div>`}
/* ---------- Kinds of place, and what is already planned ---------- */
const CATS=Core.CATS,KINDS={food:'Food',sights:'Sight Seeing',activity:'Activity',shop:'Shopping'};
let cats=new Set(),hidePlanned=false,lost=false,pop=null;
const planned=(t,p)=>p.day>=1&&p.day<=t.days,filtering=()=>cats.size>0||hidePlanned||lost&&view==='all';
const passes=(t,p)=>lost&&view==='all'?!has(p):!p.stay&&(!cats.size||cats.has(Core.catOf(p)))&&(!hidePlanned||!planned(t,p));
const badge=(t,p)=>planned(t,p)?`<span class="badge">📅 ${dateText(addDays(t.start,p.day-1),{day:'numeric',month:'short'})}</span>`:'';
const extras=(t,d)=>filtering()?Core.nearby(d>0?onDay(t,d):[],t.places.filter(p=>passes(t,p)&&!(d>0&&p.day===d))):[];
function renderChips(t){
 const there=new Set(t.places.filter(p=>!p.stay).map(Core.catOf)),b=(on,k,x)=>`<button data-c="${k}" id="chip-${k}" aria-pressed="${on}">${x}</button>`;
 for(const c of cats)if(!there.has(c))cats.delete(c);
 const gone=t.places.filter(p=>!has(p)).length;if(!gone)lost=false;
 $('chips').innerHTML=(gone?b(lost&&view==='all','lost',`⚠️ ${gone} not on the map`):'')+Object.entries(CATS).filter(([k])=>there.has(k)).map(([k,c])=>b(cats.has(k),k,c[0]+' '+c[1])).join('')+(view!==0&&t.places.some(p=>planned(t,p))?b(hidePlanned,'planned','Hide planned'):'')}
function extraList(t,d){
 if(!filtering())return'';const x=extras(t,d),what=lost&&view==='all'?'Not on the map':cats.size?[...cats].map(c=>CATS[c][1]).join(' and '):'Places';
 return`<h2>${what}${lost&&view==='all'?'':hidePlanned?' left to plan':d?' not on this day':''}</h2>${lost&&view==='all'?'<p class="sum">The search didn’t find these. Open one, then press “Place on map”.</p>':''}${x.length?`<ul class="extra">${x.slice(0,d?6:500).map(({p,near})=>`<li data-pin="${p.id}"><button class="name" data-open="${p.id}">${CATS[Core.catOf(p)]?.[0]||'📍'} ${esc(p.name)}</button>${badge(t,p)}<div class="meta">${near?`${dist(near.km)} from stop ${near.n}`:has(p)?'':'Not on the map yet'}</div>${d?`<button data-add="${p.id}" id="add-${p.id}">${planned(t,p)?'Move here':'Add'}</button>`:''}</li>`).join('')}</ul>${d&&x.length>6?`<p class="sum">The 6 closest. ${x.length-6} more are on the map or under “All days”.</p>`:''}`:'<p class="sum">None.</p>'}`}
/* Puts a place on this day, right after the stop it is closest to. */
function addHere(id){
 if(!(view>0))return;pop?.remove();commit(()=>{const t=T(),p=t.places.find(p=>p.id===id);if(!p)return;const on=onDay(t,view),near=Core.nearby(on,[p])[0].near,i=near?near.n:on.length;p.day=view;on.splice(i,0,p);
  // The place has to sit inside the day's slots before they are reordered.
  setOrder(t,on)});toast('Added to this day. Undo takes it out again.')}
function openPlace(id){const p=T().places.find(p=>p.id===id);if(!p)return;sel=id;view=p.stay?'all':planned(T(),p)?p.day:0;pop?.remove();render();$('n-'+id)?.scrollIntoView({block:'nearest'})}
function hotelPick(t,d){const hs=t.places.filter(p=>p.stay&&has(p));if(hs.length<2)return'';const b=Core.bases({...t,base:{}},d),auto=[...new Set([b.from,b.to].filter(Boolean).map(p=>p.name))].join(', then ')||'none';
 return`<label class="hotel">Start and end at<select id="dayhotel"><option value="">By dates: ${esc(auto)}</option>${hs.map(p=>`<option value="${p.id}" ${t.base?.[d]===p.id?'selected':''}>${esc(p.name)}</option>`).join('')}</select></label>`}
function renderAll(t){if(filtering())return extraList(t,0);const st=t.places.filter(p=>p.stay),nb=t.places.filter(p=>p.book).length;let h=nb?`<p class="sum err">${nb} place${nb>1?'s':''} still to book</p>`:'';
 if(st.length)h+=`<h2>Hotels</h2><ol class="stops" style="--day:${colour(0)}">${st.map(p=>stopRow(p,'H')).join('')}</ol>`;
 for(let d=1;d<=t.days;d++){const s=plan(t,d);h+=`<section style="--day:${colour(d)}"><h2><button data-v="${d}">Day ${d}, ${dateText(s.date)}</button></h2>${eventsOf(t,d)}${s.rows.length?`<p class="sum">${s.rows.length} stop${s.rows.length>1?'s':''} · ${dist(s.km)}${s.issues?` · <span class="err">${s.issues} timing problem${s.issues>1?'s':''}</span>`:''}</p><ol class="mini">${s.rows.map((r,i)=>`<li data-pin="${r.p.id}"><i>${i+1}</i><span>${esc(r.p.name)}</span><span>${ht(r.begin)}</span></li>`).join('')}</ol>`:eventsOf(t,d)?'':'<p class="sum">Nothing planned</p>'}</section>`}
 return h+`<div class="tools"><button data-g="all">Regroup all days by area</button><button data-print>Print</button></div>`}
function renderIdeas(t){const ps=onDay(t,0).filter(p=>!cats.size||cats.has(Core.catOf(p)));if(!ps.length&&cats.size)return'<p class="empty">None of this kind is waiting for a day.</p>';
 return ps.length?`<p class="sum">${ps.length} place${ps.length>1?'s':''} without a day.</p><div class="tools" style="margin:0 0 12px"><button class="main" data-g="fit">Fit these into days</button></div><ol class="stops">${ps.map((p,i)=>stopRow(p,i+1)).join('')}</ol>`:'<p class="empty">Every place has a day. Anything you save without a day shows up here.</p>'}
function render(){
 const t=T(),foc=document.activeElement?.id,car=foc&&document.activeElement.selectionStart;
 if(view!=='all'&&view>t.days)view=t.days;
 $('trip').innerHTML=S.trips.map(x=>`<option value="${x.id}" ${x===t?'selected':''}>${esc(x.name)}</option>`).join('')+'<option value="+">New trip…</option>';
 const n=onDay(t,0).length;
 $('tabs').innerHTML=[['all','All days',(n=>n+' place'+(n===1?'':'s'))(t.places.filter(p=>!p.stay).length)],...Array.from({length:t.days},(_,i)=>[i+1,'Day '+(i+1),dateText(addDays(t.start,i))]),[0,'Not planned',n+' place'+(n===1?'':'s')]].map(([v,a,b])=>`<button data-v="${v}" id="tab-${v}" aria-pressed="${view===v}" style="--c:${v==='all'?'#15181c':colour(v)}">${a}<small>${b}</small></button>`).join('');
 $('list').style.setProperty('--day',colour(view==='all'?0:view));
 $('list').innerHTML=(view==='all'?renderAll(t):view?renderDay(t,view):renderIdeas(t))+`<footer>${isSample(t)?'':M.get(t.id)?.group_id?'Everyone in the group can see and change this trip. ':'Only you can see this trip. Share it from the Trip button. '}Search by Photon and Nominatim, routes by OSRM and FOSSGIS, all from <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> data. <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener">Fix the map</a>. Check opening hours before you go.</footer>`;
 $('b-undo').disabled=!undo.length;state();renderChips(t);
 if(foc&&$(foc)&&document.activeElement===document.body){$(foc).focus({preventScroll:true});try{$(foc).setSelectionRange(car,car)}catch{}}
 if(view>0)loadRoutes(t,view);drawMap()}

/* ---------- Map ---------- */
let map,ready=false,marks=[],fitted='';
const RASTER={version:8,sources:{osm:{type:'raster',tiles:['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],tileSize:256,maxzoom:19,attribution:'© OpenStreetMap contributors'}},layers:[{id:'osm',type:'raster',source:'osm'}]};
function initMap(){
 try{if(!window.maplibregl)throw 0;map=new maplibregl.Map({container:'map',style:'https://tiles.openfreemap.org/styles/liberty',center:[0,25],zoom:1.5})}catch{$('nomap').hidden=false;return}
 map.addControl(new maplibregl.NavigationControl({showCompass:false}));map.addControl(new maplibregl.GeolocateControl({trackUserLocation:true}));map.addControl(new maplibregl.ScaleControl());
 const layers=()=>{if(map.getSource('r'))return;map.addSource('r',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
  map.addLayer({id:'r0',type:'line',source:'r',layout:{'line-cap':'round','line-join':'round'},paint:{'line-color':'#fff','line-width':8,'line-opacity':.85}});
  map.addLayer({id:'r1',type:'line',source:'r',filter:['==',['get','dash'],false],layout:{'line-cap':'round','line-join':'round'},paint:{'line-color':['get','c'],'line-width':4.5}});
  map.addLayer({id:'r2',type:'line',source:'r',filter:['==',['get','dash'],true],paint:{'line-color':['get','c'],'line-width':4,'line-dasharray':[1.6,1.2]}});ready=true;drawMap()};
 map.on('style.load',layers);map.on('zoom',fitPills);
 let swapped=false;map.on('error',()=>{if(!swapped&&!map.isStyleLoaded()&&!ready){swapped=true;map.setStyle(RASTER)}});
 const drop=e=>dropPin(e.lngLat);map.on('contextmenu',drop);map.on('click',e=>pinning&&drop(e));
 drawMap()}
function setPinning(on,id=null){pinning=on;pinFor=id;$('pinmode').setAttribute('aria-pressed',on);$('pinmode').textContent=on?'Click the map, or cancel':'Drop a pin';if(map)map.getCanvas().style.cursor=on?'crosshair':''}
function dropPin(l){const id=pinFor;setPinning(false);
 commit(()=>{const t=T();if(id){const p=t.places.find(p=>p.id===id);if(p){p.lat=l.lat;p.lng=l.lng;delete p.check}}else{const p=newPlace({name:'Dropped pin',lat:l.lat,lng:l.lng,day:view==='all'?0:view});t.places.push(p);if(view==='all')view=0;sel=p.id}})}
const BED='<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 19V6M3 16h18v3M21 16v-3a3 3 0 0 0-3-3h-7v6"/><circle cx="7" cy="11.5" r="1.6"/></svg>',ICON={walk:'🚶',transit:'🚆',drive:'🚗',bike:'🚲'};
/* Travel time on each part of the route. Left out where the two pins are too close to fit it. */
let legs=[];
function pills(t,d){const s=plan(t,d);let prev=s.base;const add=(a,b,l)=>{if(!a||!has(b)||!l||l.long||l.none)return;const line=routed(a,b,l.mode)?.line,c=line?.length>2?along(line):[(a.lng+b.lng)/2,(a.lat+b.lat)/2],el=document.createElement('div');
  el.className='pill';el.textContent=ICON[l.mode]+' '+dur(l.min);const m=new maplibregl.Marker({element:el}).setLngLat(c).addTo(map);marks.push(m);legs.push([el,a,b])};
 for(const r of s.rows){add(prev,r.p,r.leg);if(has(r.p))prev=r.p}if(s.back)add(prev,s.home,s.back);fitPills()}
function along(line){const d=line.slice(1).map((q,i)=>Math.hypot((q[0]-line[i][0])*Math.cos(q[1]*Math.PI/180),q[1]-line[i][1]));let half=d.reduce((a,x)=>a+x,0)/2;for(let i=0;i<d.length;i++){if(half<=d[i]){const f=d[i]?half/d[i]:0;return[0,1].map(k=>line[i][k]+(line[i+1][k]-line[i][k])*f)}half-=d[i]}return line.at(-1)}
function fitPills(){for(const[el,a,b]of legs){const p=map.project([a.lng,a.lat]),q=map.project([b.lng,b.lat]);el.style.visibility=Math.hypot(p.x-q.x,p.y-q.y)<90?'hidden':''}}
/* A place that isn't on this day: what it is, when it's planned, and a button to put it here. */
function card(t,p){pop?.remove();const el=document.createElement('div'),near=Core.nearby(onDay(t,view),[p])[0].near;el.className='card';
 el.innerHTML=`<b>${esc(p.name)}</b> ${badge(t,p)}<p>${[p.type,near?`${dist(near.km)} from stop ${near.n}`:'',hoursText(p,addDays(t.start,view-1))].filter(Boolean).map(esc).join(' · ')}</p><button class="main" data-x="add">${planned(t,p)?'Move to':'Add to'} day ${view}</button> <button data-x="open">Details</button>`;
 el.onclick=e=>{const x=e.target.dataset.x;if(x==='add')addHere(p.id);else if(x)openPlace(p.id)};
 pop=new maplibregl.Popup({offset:18,maxWidth:'270px'}).setLngLat([p.lng,p.lat]).setDOMContent(el).addTo(map)}
function drawMap(){
 if(!map)return;const t=T(),days=view==='all'?Array.from({length:t.days+1},(_,i)=>i):[view],feats=[],show=[];
 marks.forEach(m=>m.remove());marks=[];legs=[];
 for(const d of days){const ps=onDay(t,d);ps.forEach((p,i)=>has(p)&&(view>0||lost||!filtering()||passes(t,p))&&show.push([p,i+1,d]));if(!d)continue;
  const s=plan(t,d);let prev=s.base;const add=(a,b,l)=>{if(!a||!has(b)||!l||l.long)return;const r=routed(a,b,l.mode);feats.push({type:'Feature',properties:{c:colour(d),dash:l.mode==='transit'},geometry:{type:'LineString',coordinates:r?.line?.length>1?r.line:[[a.lng,a.lat],[b.lng,b.lat]]}})};
  for(const r of s.rows){add(prev,r.p,r.leg);if(has(r.p))prev=r.p}if(s.back)add(prev,s.home,s.back)}
 if(view>0)pills(t,view);
 const homes=view==='all'?t.places.filter(p=>p.stay):view?Object.values(Core.bases(t,view)).filter(Boolean):[];for(const h of new Set(homes))if(has(h))show.push([h,'H',0]);
 for(const[p,n,d]of show){const el=document.createElement('button');el.dataset.p=p.id;el.className='pin'+(sel===p.id?' sel':'')+(n==='H'?' hotel':'');el.onmouseenter=()=>light(p.id);el.onmouseleave=()=>light(null);el.style.setProperty('--day',colour(d));el.setAttribute('aria-label',p.name);
  el.innerHTML=`<b><span>${n==='H'?BED:n}</span></b>${view==='all'&&sel!==p.id?'':`<em>${esc(p.name)}</em>`}`;
  el.onclick=e=>{e.stopPropagation();sel=p.id;view=p.stay?'all':p.day<=t.days?p.day:0;render();document.querySelector(`[data-id="${p.id}"]`)?.scrollIntoView({block:'nearest'})};
  marks.push(new maplibregl.Marker({element:el,anchor:'bottom',offset:[0,-5]}).setLngLat([p.lng,p.lat]).addTo(map))}
 if(view>0)for(const{p}of extras(t,view)){if(!has(p))continue;const el=document.createElement('button');el.dataset.p=p.id;el.className='dot'+(planned(t,p)?' done':'');el.textContent=CATS[Core.catOf(p)]?.[0]||'📍';el.setAttribute('aria-label',p.name);
  el.onmouseenter=()=>light(p.id);el.onmouseleave=()=>light(null);el.onclick=e=>{e.stopPropagation();card(t,p)};marks.push(new maplibregl.Marker({element:el}).setLngLat([p.lng,p.lat]).addTo(map))}
 if(ready)map.getSource('r')?.setData({type:'FeatureCollection',features:feats});
 const k=t.id+view+show.map(x=>x[0].id).sort();if(show.length&&k!==fitted){const first=!fitted;fitted=k;const b=new maplibregl.LngLatBounds();show.forEach(x=>b.extend([x[0].lng,x[0].lat]));map.fitBounds(b,{padding:innerWidth<760?{top:105,right:65,bottom:45,left:45}:90,maxZoom:15,duration:first||matchMedia('(prefers-reduced-motion:reduce)').matches?0:600})}}

/* ---------- Search box ---------- */
let sq=0,st,hits=[];
$('q').oninput=()=>{clearTimeout(st);sq++;if($('q').value.trim().length<3){$('hits').hidden=true;return}st=setTimeout(()=>look(true),400)};
async function look(typing){const q=$('q').value.trim(),me=++sq;if(!q)return;const near=near0();try{const r=await find(q,near,6,typing);if(me!==sq)return;hits=r;$('hits').innerHTML=r.length?r.map((h,i)=>`<button data-h="${i}">${esc(h.name)}<small>${esc(h.addr)}</small></button>`).join(''):'<p>No match. Try adding the city, or drop a pin on the map.</p>'}
  catch{if(me!==sq)return;$('hits').innerHTML=typing?'<p>Press Enter to search.</p>':'<p>Search is not responding. Try again in a moment, or drop a pin on the map.</p>'}$('hits').hidden=false}
const near0=()=>{const p=T().places.find(has);if(map&&map.getZoom()>5){const c=map.getCenter();return{lat:c.lat,lng:c.lng}}return p||null};
$('hits').onclick=e=>{const b=e.target.closest('[data-h]');if(!b)return;const h=hits[b.dataset.h],id=pinFor;$('q').value='';$('hits').hidden=true;
 if(id){setPinning(false);commit(()=>{const p=T().places.find(p=>p.id===id);if(p){Object.assign(p,{lat:h.lat,lng:h.lng,osm:h.osm,addr:h.addr,type:p.type||h.type||''});delete p.check}});fillHours(S.cur,[id]);return}
 const p=newPlace({...h,day:view==='all'?0:view});commit(()=>{T().places.push(p);if(view==='all')view=0;sel=p.id});fillHours(S.cur,[p.id])};
addEventListener('click',e=>{if(!e.target.closest('.search'))$('hits').hidden=true});
$('q').onkeydown=e=>{if(e.key==='Escape')$('hits').hidden=true;if(e.key==='Enter'){const b=!$('hits').hidden&&$('hits').querySelector('button');if(b)b.click();else{clearTimeout(st);look(false)}}};

/* ---------- List actions ---------- */
$('tabs').onclick=e=>{const b=e.target.closest('[data-v]');if(b){pop?.remove();view=b.dataset.v==='all'?'all':+b.dataset.v;sel=null;render();$('list').scrollTop=0;$('tab-'+view).focus()}};
$('list').onclick=e=>{const b=e.target.closest('button');if(!b)return;const t=T(),id=b.closest('[data-id]')?.dataset.id;
 if(b.dataset.v){view=+b.dataset.v;render();return}
 if(b.dataset.add){addHere(b.dataset.add);return}
 if(b.dataset.open){openPlace(b.dataset.open);return}
 if(b.dataset.o){const before=plan(t,view);commit(()=>orderDay(T(),view,b.dataset.o));const a=plan(T(),view);toast(`${dist(before.km)} is now ${dist(a.km)}, ${a.issues||'no'} timing problem${a.issues===1?'':'s'}`);return}
 if('print'in b.dataset){print();return}
 if(b.dataset.g){commit(()=>regroup(T(),b.dataset.g));toast(b.dataset.g==='all'?'Days regrouped by area. Undo puts them back.':'Added to the days they fit best');return}
 const p=t.places.find(p=>p.id===id);if(!p)return;
 switch(b.dataset.a){
  case'sel':sel=sel===id?null:id;render();if(sel&&has(p)&&map)map.easeTo({center:[p.lng,p.lat]});break;
  case'up':case'down':commit(()=>{const o=onDay(T(),view),i=o.findIndex(x=>x.id===id),j=i+(b.dataset.a==='up'?-1:1);if(o[j]){[o[i],o[j]]=[o[j],o[i]];setOrder(T(),o)}});break;
  case'del':commit(()=>{const t=T();t.places=t.places.filter(x=>x.id!==id);sel=null});toast('Removed. Undo brings it back.');break;
  case'base':commit(()=>{const t=T(),q=t.places.find(x=>x.id===id);if(q.stay){delete q.stay;q.dur=q.dur||60;view=0}else{q.stay={in:t.start,out:iso(addDays(t.start,Math.max(1,t.days-1)))};q.day=0;view='all'}});toast(T().places.find(x=>x.id===id).stay?'Days now start and end here. Set the check-in and check-out dates.':'No longer a hotel');break;
  case'locate':setPinning(true,id);$('q').value=p.name;$('q').focus();$('q').oninput();toast('Pick a search result, or click the map');break}};
$('chips').onclick=e=>{const c=e.target.closest('[data-c]')?.dataset.c;if(!c)return;if(c==='lost'){lost=!(lost&&view==='all');if(lost){view='all';sel=null}}else if(c==='planned')hidePlanned=!hidePlanned;else cats.has(c)?cats.delete(c):cats.add(c);pop?.remove();render();$('chip-'+c)?.focus()};
/* Pointing at a place in the list lifts its pin, and the other way round. */
function light(id){for(const m of marks){const e=m.getElement();e.classList.toggle('hot',!!id&&e.dataset.p===id)}document.querySelectorAll('#list .lit').forEach(x=>x.classList.remove('lit'));if(id)document.querySelector(`#list [data-id="${id}"],#list [data-pin="${id}"]`)?.classList.add('lit')}
const rowOf=e=>{const r=e.target.closest?.('[data-id],[data-pin]');return r&&(r.dataset.id||r.dataset.pin)};
$('list').onmouseover=e=>light(rowOf(e));$('list').onmouseleave=()=>light(null);
$('list').onchange=e=>{const x=e.target,d=x.dataset,v=x.value;
 if(x.id==='daystart'){if(v)commit(()=>T().starts[view]=v);return}
 if(x.id==='dayhotel'){commit(()=>{const t=T();t.base={...t.base};if(v)t.base[view]=v;else delete t.base[view]});return}
 if(d.leg!==undefined){commit(()=>{const l=T().legs;if(v)l[d.leg]={mode:v};else delete l[d.leg]});return}
 if(d.legmin!==undefined){const n=parseInt(v,10);commit(()=>{const l=T().legs,[a,b]=d.legmin.split('>').map(i=>T().places.find(p=>p.id===i)),o=l[d.legmin]||{};if(n>=0)l[d.legmin]={mode:Core.leg(T(),a,b).mode,min:n};else{delete o.min}});return}
 if(d.e){commit(()=>{const p=T().places.find(p=>p.id===sel);if(!p)return;
  if(d.e==='day')p.day=+v,view=p.day;else if(d.e==='dur')p.dur=Math.max(5,parseInt(v,10)||60);else if(d.e==='ideal')p.ideal=v==='fixed'?'12:00':v;else if(d.e==='at')p.ideal=v||'any';else if(d.e==='book'){if(x.checked)p.book=true;else delete p.book}else if(d.e==='in'||d.e==='out'){if(v)p.stay[d.e]=v}else p[d.e]=v})
  if(d.e==='hours'&&v&&Core.hoursOn(v,new Date())===undefined)toast('Those hours could not be read. Try "Tue-Sun 9am-5pm".')}};
$('list').ondragstart=e=>{const r=e.target.closest?.('[data-id]');if(!r)return;drag=r.dataset.id;e.dataTransfer.setData('text/plain',drag);e.dataTransfer.effectAllowed='move'};
$('list').ondragover=e=>{const r=e.target.closest('[data-id]');if(!drag||!r)return;e.preventDefault();document.querySelectorAll('.over').forEach(x=>x.classList.remove('over'));r.classList.add('over')};
$('list').ondrop=e=>{const r=e.target.closest('[data-id]');if(!drag||!r)return;e.preventDefault();const to=r.dataset.id,id=drag;drag=null;down=false;if(to!==id)commit(()=>{const o=onDay(T(),view),i=o.findIndex(p=>p.id===id),[x]=o.splice(i,1);let j=o.findIndex(p=>p.id===to);if(i<=j)j++;o.splice(j,0,x);setOrder(T(),o)})};
$('list').ondragend=()=>{drag=null;document.querySelectorAll('.over').forEach(x=>x.classList.remove('over'))};
function regroup(t,how){
 if(how==='all'||!t.places.some(p=>p.stay||p.day>=1&&p.day<=t.days)){const m=Core.group(t,t.places.filter(p=>!p.stay&&!(fixed(p)&&p.day)),t.days);t.places.forEach(p=>{if(m.has(p.id))p.day=m.get(p.id)})}
 else for(const p of onDay(t,0).filter(has)){let best=1,bs=1e9;for(let d=1;d<=t.days;d++){const ps=onDay(t,d),b=Core.bases(t,d),o=[...ps.filter(has),b.from,b.to].filter(Boolean),near=o.length?Math.min(...o.map(q=>km(p,q))):30,shut=Core.hoursOn(p.hours,addDays(t.start,d-1))?.length===0,load=ps.reduce((a,q)=>a+q.dur,p.dur),s=near+ps.length*.6+(load>480?20:0)+(Core.busy(t,d)?25:0)+(shut?1000:0);if(s<bs){bs=s;best=d}}p.day=best}
 for(let d=1;d<=t.days;d++)orderDay(t,d,'smart')}

/* ---------- Dialogs ---------- */
const dlg=$('dlg');let D=null;
function open(html){$('dlgbody').innerHTML=html;if(!dlg.open)dlg.showModal()}
$('trip').onchange=e=>{const v=e.target.value;if(v==='+'){e.target.value=T().id;settings(newTrip())}else show(v)};
$('b-undo').onclick=()=>{const u=undo.pop(),t=u&&trip(u.id);if(!t)return render();
 put(Core.merge(JSON.parse(u.after),JSON.parse(u.before),t));if(S.cur!==u.id)show(u.id);else render();push(u.id)};
$('pinmode').onclick=()=>setPinning(!pinning);
$('b-settings').onclick=()=>settings();
/* Details of the current trip, or of a new one (fresh) that is only saved when you press Create. */
function settings(fresh,group=null){const t=copy(fresh||T()),m=fresh?null:M.get(t.id),can=fresh||m?.can_manage,now=m?m.group_id:group;D={kind:'settings'};
 const list=[...groups,...(now&&!groups.some(g=>g.id===now)?[{id:now,name:m?.group||'A group'}]:[])];
 open(`<h1 id="dlgh">${fresh?'New trip':'Trip details'}</h1><form id="sf"><div class="form"><label class="wide">Name<input id="s-name" maxlength="120" value="${esc(t.name)}"></label>
 <label>First day<input id="s-start" type="date" required value="${t.start}"></label><label>Number of days<input id="s-days" type="number" min="1" max="60" value="${t.days}"></label>
 <label>Days usually start at<input id="s-ds" type="time" required value="${t.dayStart}"></label><label>Walk when it is under (km)<input id="s-walk" type="number" min="0" max="20" step="0.1" value="${t.walkMax}"></label>
 <label>Otherwise go by<select id="s-far">${['transit','drive','bike','walk'].map(m=>`<option value="${m}" ${t.far===m?'selected':''}>${MODES[m]}</option>`).join('')}</select></label>
 ${can?`<label>Who can see and change it<select id="s-group"><option value="">Only you</option>${list.map(g=>`<option value="${g.id}" ${g.id===now?'selected':''}>${esc(g.name)}</option>`).join('')}</select></label>`:''}
 ${can&&!groups.length?'<p class="wide" style="margin:0">To share a trip, first <a href="/groups">make a group</a> and add people to it.</p>':''}</div><p class="err" id="s-err" role="alert"></p>
 <div class="tools"><button class="main" id="s-ok">${fresh?'Create':'Done'}</button>${fresh?'<button type="button" data-d="close">Cancel</button>':'<button type="button" data-d="csv">Download as spreadsheet</button><button type="button" data-d="json">Save a backup</button>'}<button type="button" data-d="restore">Open a backup</button>${!fresh&&can?'<button type="button" data-d="drop">Delete trip</button>':''}</div></form>`);
 $('sf').onsubmit=async e=>{e.preventDefault();const n=copy(t),to=$('s-group')?+$('s-group').value||null:now;
  n.name=$('s-name').value.trim()||'Untitled trip';n.start=$('s-start').value||t.start;n.days=Math.min(60,Math.max(1,parseInt($('s-days').value,10)||1));n.dayStart=$('s-ds').value||'09:00';n.walkMax=Math.max(0,parseFloat($('s-walk').value)||0);n.far=$('s-far').value;
  if(fresh){$('s-ok').disabled=true;if(await create(n,to)){dlg.close();render()}else $('s-ok').disabled=false;return}
  // Someone else may have changed the trip while this was open: put in only what was changed here.
  if(trip(t.id))commit(()=>Object.assign(T(),Core.merge(t,n,T())));
  if(can&&m&&to!==now){const r=await api('POST',`/api/trips/${t.id}/share`,{group_id:to},'Sharing was not changed.');if(!r)return;
   if(r.data)adopt(r.data);else{forget(t.id)}
   toast(to?'Everyone in the group can now see and change this trip.':'This trip is no longer shared.')}
  dlg.close()}}
function download(name,type,text){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)}
/* A leading = + - @ would run as a formula when the file is opened in a spreadsheet. */
const cell=v=>{v=String(v??'');if(/^[=+@\t]|^-(?!\d)/.test(v))v="'"+v;return/[",\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v};
function csv(t){const out=[['Day','Date','Arrive','Leave','Place','Address','Opening hours','Ideal time','Duration (min)','Notes','Latitude','Longitude']];
 for(let d=1;d<=t.days;d++)for(const r of plan(t,d).rows)out.push([d,iso(addDays(t.start,d-1)),hm(r.begin),hm(r.end),r.p.name,r.p.addr,r.p.hours,IDEAL[r.p.ideal]?.[0]||r.p.ideal,r.p.dur+' min',r.p.notes,r.p.lat,r.p.lng]);
 for(const p of onDay(t,0))out.push(['','','','',p.name,p.addr,p.hours,IDEAL[p.ideal]?.[0]||p.ideal,p.dur+' min',p.notes,p.lat,p.lng]);
 return out.map(r=>r.map(cell).join(',')).join('\r\n')}
const file=(accept,fn)=>{const i=document.createElement('input');i.type='file';i.accept=accept;i.onchange=()=>i.files[0]?.text().then(x=>fn(x,i.files[0]));i.click()};

$('b-import').onclick=()=>importer();
function importer(err=''){D={kind:'import'};open(`<h1 id="dlgh">Import places</h1><div class="form"><label class="wide">Google Sheets link<input id="i-url" type="url" placeholder="https://docs.google.com/spreadsheets/d/…"></label>
 <p class="wide meta" style="margin:0">All tabs are read: places, hotels, calendar and flights. The sheet has to be shared as “Anyone with the link”. For a private one, download it as Excel and choose the file here.</p>
 <label class="wide">Or paste rows from any spreadsheet<textarea id="i-text" rows="5" placeholder="Day, Place, City, Time, Notes"></textarea></label></div>
 ${err?`<p class="err" role="alert">${esc(err)}</p>`:''}<div class="tools"><button class="main" data-d="load">Continue</button><button data-d="file">Choose an Excel or CSV file</button><button data-d="close">Cancel</button></div>`)}
/* Small .xlsx reader: unzips in the browser and turns date cells into plain text. */
async function xlsx(buf){
 const v=new DataView(buf),u8=new Uint8Array(buf),dec=new TextDecoder();let e=buf.byteLength-22;while(e>=0&&v.getUint32(e,true)!==0x06054b50)e--;if(e<0)throw Error('That is not an Excel file.');
 const files=new Map();let o=v.getUint32(e+16,true);
 for(let i=v.getUint16(e+10,true);i>0;i--){const n=v.getUint16(o+28,true);files.set(dec.decode(u8.subarray(o+46,o+46+n)),{m:v.getUint16(o+10,true),size:v.getUint32(o+20,true),at:v.getUint32(o+42,true)});o+=46+n+v.getUint16(o+30,true)+v.getUint16(o+32,true)}
 const xml=async n=>{const f=files.get(n);if(!f)return null;const s=f.at+30+v.getUint16(f.at+26,true)+v.getUint16(f.at+28,true),raw=u8.subarray(s,s+f.size);
  const t=f.m?await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text():dec.decode(raw);return new DOMParser().parseFromString(t,'application/xml')};
 const all=(d,t)=>d?[...d.getElementsByTagNameNS('*',t)]:[],textOf=n=>all(n,'t').filter(x=>x.parentNode.localName!=='rPh').map(x=>x.textContent).join('');
 const wb=await xml('xl/workbook.xml'),rel=new Map(all(await xml('xl/_rels/workbook.xml.rels'),'Relationship').map(r=>[r.getAttribute('Id'),r.getAttribute('Target').replace(/^\/?(xl\/)?/,'xl/')]));
 const str=all(await xml('xl/sharedStrings.xml'),'si').map(textOf),st=await xml('xl/styles.xml'),fmt=new Map(all(st,'numFmt').map(n=>[n.getAttribute('numFmtId'),n.getAttribute('formatCode')]));
 const isDate=all(all(st,'cellXfs')[0],'xf').map(x=>{const id=x.getAttribute('numFmtId'),f=fmt.get(id);return f?/[ymdhs]/i.test(f.replace(/"[^"]*"|\[[^\]]*\]|\\./g,'')):(id>=14&&id<=22)||(id>=45&&id<=47)});
 const date=n=>{const d=new Date(Date.UTC(1899,11,30)+Math.round(n*1440)*6e4),x=d.toISOString();return n<1?x.slice(11,16):n%1?x.slice(0,16).replace('T',' '):x.slice(0,10)};
 const out=[];
 for(const sh of all(wb,'sheet')){if((sh.getAttribute('state')||'visible')!=='visible')continue;
  const id=sh.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships','id'),d=await xml(rel.get(id));if(!d)continue;const rows=[];
  for(const r of all(d,'row').slice(0,2000)){const row=[];for(const c of all(r,'c')){const a=/^[A-Z]+/.exec(c.getAttribute('r')||'')?.[0];const i=a?[...a].reduce((n,x)=>n*26+x.charCodeAt(0)-64,0)-1:row.length;if(i>200)continue;
    const ty=c.getAttribute('t'),raw=all(c,'v')[0]?.textContent??'';row[i]=(ty==='s'?str[+raw]??'':ty==='inlineStr'?textOf(c):ty==='e'?'':ty==='str'?raw:raw!==''&&isDate[+(c.getAttribute('s')||0)]?date(+raw):raw).trim()}
   if(row.some(Boolean))rows.push(row)}
  const w=Math.max(0,...rows.map(r=>r.length));out.push({name:sh.getAttribute('name'),rows:rows.map(r=>Array.from({length:w},(_,i)=>r[i]||''))})}
 return out}
/* A workbook with one plain list goes to the column check; anything richer is read tab by tab. */
function openBook(sheets,force){
 sheets=sheets.filter(s=>s.rows.length);if(!sheets.length)return importer('That spreadsheet is empty.');
 const b=Core.readBook(sheets,force);
 if(!force&&(sheets.length===1&&b.found[0].kind!=='calendar'||b.found.every(f=>f.kind==='skip')))return preview(sheets[0].rows);
 const KIND={skip:'Skip',places:'Places',hotels:'Hotels',calendar:'Calendar',transit:'Flights and trains'};D={kind:'book',sheets,force:force||{},book:b};
 open(`<h1 id="dlgh">Check what was found</h1><p>${b.places.length} places, ${b.stays.length} hotel${b.stays.length===1?'':'s'} and ${b.events.length} flights, trains and day notes${b.start?`, starting ${dateText(addDays(b.start,0),{day:'numeric',month:'long',year:'numeric'})}`:''}. Change any tab that was read wrong.</p>
 <div class="scroll"><table>${b.found.map((f,i)=>`<tr><td>${esc(f.name)}</td><td><select data-tab="${i}" id="i-tab${i}" aria-label="${esc(f.name)}">${Object.entries(KIND).map(([k,n])=>`<option value="${k}" ${k===f.kind?'selected':''}>${n}</option>`).join('')}</select></td><td>${f.kind==='skip'?'':f.n+' found'}</td></tr>`).join('')}</table></div>
 <div class="form" style="margin-top:14px"><label>Add to<select id="i-to"><option value="new">A new trip</option>${isSample(T())?'':`<option value="cur">${esc(T().name)}</option>`}</select></label><label id="i-nl">New trip name<input id="i-name" value="${esc(b.title||'Imported trip')}"></label></div>
 <p class="err" id="i-err" role="alert"></p><div class="tools"><button class="main" data-d="gobook">Put them on the map</button><button data-d="back">Back</button></div>`)}
async function sheet(url){
 const id=/\/spreadsheets\/d\/(?!e\/)([\w-]+)/.exec(url)?.[1],pub=/\/spreadsheets\/d\/e\/([\w-]+)/.exec(url)?.[1];
 if(!id&&!pub)throw Error('That does not look like a Google Sheets link.');
 // Google does not let web pages download the whole file, so the tracker fetches it for us.
 const r=await fetch('/api/sheet?'+(pub?'pub=':'id=')+(pub||id)).catch(()=>null);
 if(r?.ok)return xlsx(await r.arrayBuffer());
 throw Error(r?.status===404?'Google would not share that sheet. Set it to “Anyone with the link”, or paste the cells instead.':(await r?.json().catch(()=>0))?.detail||'The sheet could not be downloaded. Try again in a moment.')}
function preview(rows){
 if(!rows.length)return importer('There were no rows in that.');
 const m=Core.mapColumns(rows),di=m.map.indexOf('day'),body=rows.slice(m.head+1),blank=di>=0&&body.some(r=>!r[di])&&!!body[0]?.[di];
 D={kind:'map',rows,head:m.head,map:m.map};
 open(`<h1 id="dlgh">Check the columns</h1><p>${body.length} rows found. Change any heading that was read wrong.</p><div class="scroll"><table><thead><tr>${D.map.map((k,i)=>`<th><select data-col="${i}" aria-label="Column ${i+1}"><option value="">Skip</option>${Object.entries(FIELDS).map(([v,n])=>`<option value="${v}" ${v===k?'selected':''}>${n}</option>`).join('')}</select>${m.head>=0?esc(rows[m.head][i]):''}</th>`).join('')}</tr></thead><tbody>${body.slice(0,5).map(r=>`<tr>${r.map(c=>`<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
 <div class="form" style="margin-top:14px"><label class="wide">City or region, to help find the right places<input id="i-area" placeholder="Kyoto, Japan"></label>
 <label>Add to<select id="i-to"><option value="new">A new trip</option>${isSample(T())?'':`<option value="cur">${esc(T().name)}</option>`}</select></label><label id="i-nl">New trip name<input id="i-name" value="Imported trip"></label>
 <label class="check wide"><input type="checkbox" id="i-fill" ${blank?'checked':''}>A blank day means the same day as the row above</label></div>
 <p class="err" id="i-err" role="alert"></p><div class="tools"><button class="main" data-d="go">Put them on the map</button><button data-d="back">Back</button></div>`)}
async function runImport(){
 if(!D.map.includes('name')){$('i-err').textContent='Choose which column holds the place name.';return}
 const r=Core.rowsToPlaces(D.rows,D.head,D.map,{fill:$('i-fill').checked,year:+T().start.slice(0,4)});
 if(!r.places.length){$('i-err').textContent='No place names were found in that column.';return}
 place(r.places,{start:r.start,days:r.days,area:$('i-area').value.trim()})}
async function place(list,{start,days,area='',events=[]}){
 const to=$('i-to').value,into=S.cur,ps=list.map(newPlace),name=$('i-name').value.trim()||'Imported trip',job=D={kind:'run'},near=new Map();
 open(`<h1 id="dlgh">Finding your places</h1><p id="pt" role="status"></p><progress id="pb" max="${ps.length}" value="0"></progress><div class="tools"><button data-d="stop">Skip the rest</button></div>`);
 let i=0,fails=0;const g=p=>p.grp||'';ps.filter(has).forEach(p=>near.has(g(p))||near.set(g(p),p));
 if(area)try{const[a]=await find(area,null,1);if(a&&!near.has(''))near.set('',a)}catch{}
 // Hotels first: they tell which part of the world the other places in the same city tab are in.
 for(const p of[...ps].sort((a,b)=>!!b.stay-!!a.stay)){if(job.stop||fails>=3)break;$('pt').textContent=p.name;$('pb').value=i++;if(has(p))continue;
  const n=near.get(g(p))||null,inner=/\(([^)]+)\)/.exec(p.name)?.[1],alias=p.addr&&!/[,\d]/.test(p.addr)&&p.grp?p.addr:'',street=alias?'':p.addr,names=[...new Set([p.name.replace(/\s*\([^)]*\)/g,'').trim(),inner,p.name,alias].filter(Boolean))],city=(street||'').split(',').at(-1).trim();
  const tries=[...names.flatMap(x=>[[x,street,area],[x,city,area]]),...(n||p.stay?names.map(x=>[x]):[]),...(n?names.filter(x=>x.split(' ').length>2).map(x=>[x.split(' ').slice(0,-1).join(' '),city]):[])].map(a=>[...new Set(a.filter(Boolean))].join(', '));
  const use=(h,check)=>{Object.assign(p,{lat:h.lat,lng:h.lng,osm:check?null:h.osm,addr:p.addr||h.addr});if(h.hours&&!check&&!openKnown(p)&&!p.stay)p.hours=h.hours+(p.hours?', '+p.hours:'');if(check)p.check=check;else if(!near.has(g(p)))near.set(g(p),h)};
  try{for(const q of new Set(tries)){if(job.stop)break;const hs=await find(q,n,3);fails=0;const h=n?hs.find(h=>km(h,n)<150):hs[0];if(h&&(!p.addr||alike(names,h)||q===names[0])){use(h);break}}
   if(!has(p)&&p.addr){const plain=p.addr.normalize('NFKC').replace(/〒\s*[\d-]+\s*/,'').replace(/^日本、?/,'').replace(/[−–]/g,'-').replace(/丁目/g,'-');const[h]=await find([plain,area].filter(Boolean).join(', '),n,1);if(h&&(!n||km(h,n)<150))use(h,'area')}}catch{fails++}}
 for(const k of new Set(ps.map(g))){const on=ps.filter(p=>has(p)&&g(p)===k),mid=c=>on.map(p=>p[c]).sort((a,b)=>a-b)[on.length>>1];if(on.length<4)continue;
  const c={lat:mid('lat'),lng:mid('lng')},ds=on.map(p=>km(p,c)).sort((a,b)=>a-b)[on.length>>1];on.forEach(p=>{if(km(p,c)>Math.max(150,ds*6))p.check=true})}
 const add=t=>{t.places.push(...ps);t.events=[...(t.events||[]),...events];for(let d=1;d<=t.days;d++){setOrder(t,onDay(t,d).sort((a,b)=>Core.windowOf(a).a-Core.windowOf(b).a));
   // Leave early enough for a first stop that has a set time.
   const r=Core.schedule(t,d,onDay(t,d)).rows[0];if(r&&fixed(r.p)&&r.off>0&&!t.starts[d])t.starts[d]=hm(Math.max(0,Math.floor((Core.toMin(r.p.ideal)-(r.leg?.min||0))/5)*5))}};
 if(to==='new'||!trip(into)){const t=newTrip({name,days:Math.max(1,days||3),...(start?{start}:{})});add(t);
  // Finding the places can take a minute, so keep them if saving fails.
  if(!await create(t)){open(`<h1 id="dlgh">Not saved yet</h1><p>Your places were found, but the trip could not be saved.</p><div class="tools"><button class="main" data-d="again">Try again</button></div>`);D={kind:'retry',go:async()=>{if(await create(t))done()}};return}}
 else{S.cur=into;commit(()=>{const t=T();
   if(start){const sh=Math.round((addDays(start,0)-addDays(t.start,0))/864e5);ps.forEach(p=>{if(p.day)p.day=p.day+sh>0?p.day+sh:0})}t.days=Math.min(60,Math.max(t.days,...ps.map(p=>p.day)));add(t)})}
 done();
 function done(){view=days?'all':0;sel=null;
 dlg.close();const on=ps.filter(has).length,left=ps.filter(p=>!p.stay&&!p.day).length;toast(`${on} of ${ps.length} places are on the map.`+(fails>=3?' The search service stopped responding.':'')+(left?` ${left} still need a day: open “Not planned”.`:''));fillHours(S.cur,ps.map(p=>p.id));render()}}
/* Guards against a search that ignored the name and returned the district instead. */
const words=s=>s.normalize('NFKD').toLowerCase().match(/[\p{L}\p{N}]{2,}/gu)||[];
const alike=(names,h)=>{const b=words(h.name).join(' ');return names.some(n=>words(n).some(w=>w.length>2&&b.includes(w))||/[^\u0000-\u024f]/.test(h.name)!==/[^\u0000-\u024f]/.test(n))};
dlg.onclose=()=>{if(D?.kind==='run')D.stop=true;render()};
dlg.onchange=e=>{const c=e.target.dataset.col;if(c!==undefined){const v=e.target.value;D.map=D.map.map((k,i)=>i==c?v:v&&k===v?'':k);dlg.querySelectorAll('[data-col]').forEach((s,i)=>s.value=D.map[i])}if(e.target.dataset.tab!==undefined){openBook(D.sheets,{...D.force,[D.sheets[e.target.dataset.tab].name]:e.target.value});return}if(e.target.id==='i-to')$('i-nl').hidden=e.target.value!=='new'};
dlg.onclick=async e=>{const b=e.target.closest('[data-d]');if(!b)return;const t=T(),slug=t.name.replace(/[^\p{L}\p{N}]+/gu,'-').toLowerCase()||'trip';
 switch(b.dataset.d){
  case'close':dlg.close();break;case'back':importer();break;case'again':D.go();break;case'go':runImport();break;case'stop':D.stop=true;break;
  case'gobook':{const k=D.book;if(!k.places.length&&!k.stays.length){$('i-err').textContent='No places were found yet. Set at least one tab to Places.';break}place([...k.stays,...k.places],{start:k.start,days:k.days,events:k.events});break}
  case'file':file('.xlsx,.csv,.tsv,.txt,text/csv',async(x,f)=>{if(!/\.xlsx$/i.test(f.name))return preview(Core.parseTable(x));try{openBook(await xlsx(await f.arrayBuffer()))}catch(er){importer(er.message)}});break;
  case'load':{const u=$('i-url').value.trim(),x=$('i-text').value;if(x.trim())return preview(Core.parseTable(x));if(!u)return importer('Add a link or paste some rows first.');b.disabled=true;b.textContent='Loading…';try{openBook(await sheet(u))}catch(er){importer(er.message);$('i-url').value=u}break}
  case'csv':download(slug+'.csv','text/csv;charset=utf-8','\uFEFF'+csv(t));break;
  case'json':download(slug+'.trip.json','application/json',JSON.stringify(t,null,1));break;
  case'restore':file('.json',x=>{try{const j=JSON.parse(x);if(!Array.isArray(j.places)||!/^\d{4}-\d\d-\d\d$/.test(j.start))throw 0;
    const ids=new Map(),id=o=>{if(!ids.has(o))ids.set(o,uid());return ids.get(o)},n=v=>typeof v==='number'&&isFinite(v)?v:null,safe=newTrip({name:String(j.name||'Trip'),start:j.start,days:Math.min(60,Math.max(1,j.days|0)),dayStart:Core.toMin(j.dayStart)!=null?hm(Core.toMin(j.dayStart)):'09:00',far:MODES[j.far]?j.far:'transit',walkMax:n(j.walkMax)??1.5});
    safe.places=j.places.map(p=>newPlace({id:id(p.id),name:String(p.name||''),addr:String(p.addr||''),lat:n(p.lat),lng:n(p.lng),day:p.day|0,hours:String(p.hours||''),ideal:IDEAL[p.ideal]||/^\d\d:\d\d$/.test(p.ideal)?p.ideal:'any',dur:Math.max(5,p.dur|0)||60,notes:String(p.notes||''),osm:/^[NWR]\d+$/.test(p.osm)?p.osm:null}));
    const D8=/^\d{4}-\d\d-\d\d$/;safe.places.forEach((p,i)=>{const o=j.places[i];p.type=String(o.type||'');if(o.must===true)p.must=true;if(o.book===true)p.book=true;if(D8.test(o.stay?.in)&&D8.test(o.stay?.out))p.stay={in:o.stay.in,out:o.stay.out}});
    safe.events=(Array.isArray(j.events)?j.events:[]).filter(e=>D8.test(e?.date)).map(e=>({date:e.date,time:String(e.time||''),text:String(e.text||'')}));
    for(const[k,l]of Object.entries(j.legs||{})){const[a,b]=k.split('>');if(ids.has(a)&&ids.has(b)&&MODES[l?.mode])safe.legs[ids.get(a)+'>'+ids.get(b)]={mode:l.mode,...(n(l.min)!=null?{min:l.min}:{})}}
    for(const[d,v]of Object.entries(j.starts||{}))if(+d>0&&/^\d\d:\d\d$/.test(v))safe.starts[+d]=v;
    for(const[d,v]of Object.entries(j.base||{}))if(+d>0&&ids.has(v))safe.base[+d]=ids.get(v);
    create(safe).then(ok=>{if(ok){view='all';dlg.close();render()}})}catch{toast('That file is not a trip backup.')}});break;
  case'drop':if(!b.dataset.sure){b.dataset.sure=1;b.className='err';b.textContent=M.get(t.id).group_id?'Delete it for everyone?':'Really delete it?';break}
   if(await api('DELETE','/api/trips/'+t.id,null,'The trip could not be deleted.')){forget(t.id);dlg.close();render();toast('Trip deleted.')}}};
start();
}
