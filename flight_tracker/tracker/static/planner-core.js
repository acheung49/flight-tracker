/* Planning logic for the trip planner: no page or network access, so it can be tested alone
   (node tests/planner_core.test.js). */
const Core=(()=>{
const DAYS=['mo','tu','we','th','fr','sa','su'],MON=['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'];
const IDEAL={any:['Any time',0,1440],early:['Early morning',360,540],morning:['Morning',480,690],midday:['Midday',690,840],afternoon:['Afternoon',840,1020],sunset:['Around sunset',1020,1200],evening:['Evening',1110,1380]};
const hm=m=>{m=Math.round(m);const x=((m%1440)+1440)%1440;return String(Math.floor(x/60)).padStart(2,'0')+':'+String(x%60).padStart(2,'0')};
let show=hm;const showAs=f=>{show=f};
const toMin=s=>{const m=/^\s*(\d{1,2})(?::|\.|h)?(\d{2})?\s*(am|pm|a\.m\.|p\.m\.)?\s*$/i.exec(s||'');if(!m)return null;let h=+m[1];const n=+(m[2]||0);if(h>24||n>59)return null;if(m[3]){if(h>12)return null;h=h%12+(/^p/i.test(m[3])?12:0)}return h*60+n};
const pad=n=>String(n).padStart(2,'0');
const iso=d=>d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate());
const addDays=(s,n)=>{const[y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d+n)};
const wd=d=>(d.getDay()+6)%7;

/* Reads "Mo-Fr 09:00-18:00; Sa off", "Tue-Sun 9am-5pm, closed Monday", "24/7".
   Returns undefined when unknown, [] when closed that date, else [[open,close],...] in minutes. */
function hoursOn(str,date){
 if(!str||!str.trim())return undefined;
 let s=str.toLowerCase().replace(/"[^"]*"/g,'').replace(/[–—−]/g,'-').replace(/\bnoon\b/g,'12:00').replace(/\bmidnight\b/g,'24:00').replace(/a\.m\.?/g,'am').replace(/p\.m\.?/g,'pm')
  .replace(/\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?/g,(_,d)=>d.slice(0,2)).replace(/\bclosed\b/g,'off').replace(/\b(daily|every ?day|open|hours?)\b:?/g,'')
  .replace(/\s+(to|until|till)\s+/g,'-').replace(/&|\band\b/g,',').replace(/\b(mo|tu|we|th|fr|sa|su)\s*\/\s*(?=(mo|tu|we|th|fr|sa|su)\b)/g,'$1,');
 if(/24\s*\/\s*7|24 ?h/.test(s))return[[0,1440]];
 const start='(?:mo|tu|we|th|fr|sa|su|ph|sh|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|off)\\b';
 s=s.replace(new RegExp('(\\d|am|pm|off|\\+)\\s*[,/|]?\\s+(?='+start+')','g'),(m,a,i,all)=>{
  const next=all.slice(i+m.length);
  // keep "dec 25 off" and "apr 1-oct 31" together: only split after a time or "off"
  const before=all.slice(0,i+a.length);
  if(/(^|[;,\n]|am|pm|\d)\s*off$/.test(before))return m; // "closed Monday" stays together
  return /(\d:\d\d|am|pm|off|\+|-\s*\d{1,2})$/.test(before)&&!/(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s*\d{1,2}$/.test(before)?a+';':m});
 s=s.replace(/((?:\d|am|pm|off)),(?=(?:mo|tu|we|th|fr|sa|su|off)\b)/g,'$1;');
 const rules=[],last=[];
 for(let r of s.split(/[;\n]|\|\|/)){
  r=r.trim();if(!r)continue;
  if(/\bph\b|\bsh\b/.test(r)){r=r.replace(/,?\s*\b(ph|sh)\b\s*,?/g,' ').trim();if(!new RegExp('\\b('+DAYS.join('|')+')\\b').test(r))continue}
  const offFirst=/^off\s+\S/.test(r);
  const rule={off:/\boff\b/.test(r)};r=r.replace(/\boff\b/g,' ').trim();
  const mre='('+MON.join('|')+')[a-z]*\\s*(\\d{1,2}(?!:\\d|\\d|\\s*(?:am|pm)))?';
  const mm=new RegExp('^'+mre+'(?:\\s*-\\s*(?:'+mre+'|(\\d{1,2})(?!:\\d|\\d)))?\\s*:?').exec(r);
  if(mm){const a=MON.indexOf(mm[1])*100+(+mm[2]||1),b=mm[3]?MON.indexOf(mm[3])*100+(+mm[4]||31):MON.indexOf(mm[1])*100+(+mm[5]||+mm[2]||31);
   rule.range=[a,b];r=r.slice(mm[0].length).trim()}
  const dm=/^((?:(?:mo|tu|we|th|fr|sa|su)(?:\s*-\s*(?:mo|tu|we|th|fr|sa|su))?\s*,?\s*)+):?/.exec(r);
  if(dm){rule.days=new Set();for(const part of dm[1].split(',')){const[a,b]=part.trim().split(/\s*-\s*/).map(x=>DAYS.indexOf(x));if(a<0)continue;
    for(let i=a,k=0;k<7;i=(i+1)%7,k++){rule.days.add(i);if(b===undefined||i===b)break}}r=r.slice(dm[0].length).trim()}
  if(!rule.off){rule.iv=[];
   for(const t of r.split(',')){if(!t.trim())continue;
    const x=/^\s*(\d{1,2}(?::\d{2})?)\s*(am|pm)?\s*(?:-\s*(\d{1,2}(?::\d{2})?)\s*(am|pm)?|(\+))\s*$/.exec(t);if(!x)return undefined;
    if(x[5]){rule.iv.push([toMin(x[1]+(x[2]||'')),1440]);continue}
    let o=toMin(x[1]+(x[2]||'')),c=toMin(x[3]+(x[4]||''));if(o==null||c==null)return undefined;
    if(!x[2]&&x[4]==='pm'&&o<720&&o+720<c&&+x[1].split(':')[0]<8)o+=720;
    if(c<=o)c+=(!x[4]&&!/^\d\d:/.test(x[3])&&c<720&&o<720)?720:1440;
    rule.iv.push([o,c])}
   if(!rule.iv.length)return undefined}
  (offFirst?last:rules).push(rule)}
 const all=[...rules,...last];if(!all.length)return undefined;
 // Only closing days are known: say nothing about the other days.
 let out=all.every(r=>r.off)?undefined:[];const md=date.getMonth()*100+date.getDate(),w=wd(date);
 for(const r of all){
  if(r.range){const[a,b]=r.range;if(!(a<=b?md>=a&&md<=b:md>=a||md<=b))continue}
  if(r.days&&!r.days.has(w))continue;
  out=r.off?[]:r.iv}
 return out}

const km=(a,b)=>{const r=Math.PI/180,x=Math.sin((b.lat-a.lat)*r/2)**2+Math.cos(a.lat*r)*Math.cos(b.lat*r)*Math.sin((b.lng-a.lng)*r/2)**2;return 12742*Math.asin(Math.sqrt(x))};
const has=p=>p&&p.lat!=null&&p.lng!=null;
/* Rough door-to-door guesses: straight line stretched 30%, plus waiting or parking time. */
const SPEED={walk:[4.7,0],bike:[14,2],transit:[20,9],drive:[28,6]};
function leg(trip,a,b){
 if(!has(a)||!has(b))return{mode:'walk',min:0,km:0,none:true};
 if(km(a,b)>300)return{mode:'far',min:0,km:0,long:km(a,b)};
 const o=trip.legs?.[a.id+'>'+b.id]||{},d=km(a,b)*1.3,mode=o.mode||(d<=trip.walkMax?'walk':trip.far);
 return{mode,auto:!o.mode,km:d,min:o.min!=null?o.min:Math.max(1,Math.round(d/SPEED[mode][0]*60+SPEED[mode][1])),set:o.min!=null}}
function windowOf(p){const t=/^\d/.test(p.ideal||'')?toMin(p.ideal):null;if(t!=null)return{a:t,b:t+15,fixed:true};const w=IDEAL[p.ideal]||IDEAL.any;return{a:w[1],b:w[2],any:w===IDEAL.any}}
/* Hotels carry check-in and check-out dates: a day starts where you woke up and ends where you sleep. */
function bases(trip,day){const d=iso(addDays(trip.start,day-1)),h=trip.places.filter(p=>p.stay&&has(p)),set=h.find(p=>p.id===trip.base?.[day]);
 if(set)return{from:set,to:set,set:true}; // chosen by hand for this day
 return{from:h.find(p=>p.stay.in<d&&d<=p.stay.out)||null,to:h.find(p=>p.stay.in<=d&&d<p.stay.out)||null}}
/* A day with a flight or a change of hotel. */
const busy=(trip,day)=>{const d=iso(addDays(trip.start,day-1)),b=bases(trip,day);return(trip.events||[]).some(e=>e.date===d)||trip.places.some(p=>p.stay)&&b.from!==b.to};
const startOf=(trip,day)=>toMin(trip.starts?.[day]||trip.dayStart)??540;

function schedule(trip,day,stops,routed){
 const date=addDays(trip.start,day-1),{from:base,to:home}=bases(trip,day);
 const L=(a,b)=>{const l=leg(trip,a,b),r=!l.set&&!l.long&&routed&&routed(a,b,l.mode);return r?{...l,min:Math.max(1,Math.round(r.min)),km:r.km,real:true}:l};
 let t=startOf(trip,day),prev=base,travel=0,dist=0;const rows=[];
 stops.forEach((p,i)=>{
  const l=prev?L(prev,p):null;if(l){t+=l.min;travel+=l.min;dist+=l.km}
  const arrive=t,h=hoursOn(p.hours,date),w=windowOf(p),issues=[];let begin=t;
  // Hold for a fixed time, or for the ideal window when nothing later could fill the gap.
  if(!w.any&&begin<w.a&&(w.fixed||stops.slice(i+1).every(q=>windowOf(q).a>=w.a&&!windowOf(q).any)))begin=w.a;
  let closed=false,over=0;
  if(h){if(!h.length){closed=true;issues.push('Closed this day')}
   else{const iv=h.find(x=>x[1]-Math.min(p.dur,20)>=begin&&x[1]>begin);
    if(!iv){closed=true;issues.push('Closes at '+show(h[h.length-1][1])+', before you arrive')}
    else{begin=Math.max(begin,iv[0]);if(begin+p.dur>iv[1]){over=begin+p.dur-iv[1];issues.push('Closes at '+show(iv[1])+', '+over+' min short')}}}}
  const off=w.any?0:begin<w.a?w.a-begin:Math.max(0,begin-w.b);
  if(w.fixed&&off>15)issues.push('Later than your '+show(toMin(p.ideal))+' time');
  if(!has(p))issues.push('Not on the map yet');
  rows.push({p,leg:l,arrive,begin,end:begin+p.dur,wait:begin-arrive,hours:h,closed,over,off,early:begin<w.a,issues});
  t=begin+p.dur;if(has(p))prev=p});
 const back=stops.length&&home&&prev&&prev!==home?L(prev,home):null;if(back){t+=back.min;travel+=back.min;dist+=back.km}
 return{date,rows,back,base,home,end:t,travel,km:dist,issues:rows.reduce((n,r)=>n+(r.closed||r.over>0||(r.p.ideal&&/^\d/.test(r.p.ideal)&&r.off>15)?1:0),0)}}

const WEIGHT={distance:{k:1},hours:{t:.3,h:1,w:.6},ideal:{t:.3,h:.5,i:1,w:.05},smart:{t:1,h:1,i:.7,w:.4}};
function cost(trip,day,stops,mode){const w=WEIGHT[mode],s=schedule(trip,day,stops);let c=(w.k||0)*s.km*100+(w.t||0)*s.travel;
 for(const r of s.rows)c+=(w.h||0)*(r.closed?600:r.over?60+r.over*2:0)+(w.w||0)*Math.min(r.wait,600)+(w.i||0)*r.off*(/^\d/.test(r.p.ideal||'')?4:1);
 return c}
function optimise(trip,day,stops,mode){
 const n=stops.length;if(n<2)return stops.slice();
 let best=stops.slice(),bc=cost(trip,day,best,mode)-1e-6;
 const tryIt=a=>{const c=cost(trip,day,a,mode);if(c<bc-1e-6){bc=c;best=a.slice();return true}};
 if(n<=7){const a=stops.slice(),go=k=>{if(k===n)return tryIt(a);for(let i=k;i<n;i++){[a[k],a[i]]=[a[i],a[k]];go(k+1);[a[k],a[i]]=[a[i],a[k]]}};go(0);return best}
 const improve=seed=>{let cur=seed.slice(),cc=cost(trip,day,cur,mode),go=true,guard=0;
  while(go&&guard++<60){go=false;
   for(let i=0;i<n;i++)for(let j=0;j<n;j++){if(i===j)continue;
    const a=cur.slice(),[x]=a.splice(i,1);a.splice(j,0,x);const c=cost(trip,day,a,mode);if(c<cc-1e-6){cur=a;cc=c;go=true}
    if(i<j){const b=cur.slice(0,i).concat(cur.slice(i,j+1).reverse(),cur.slice(j+1)),d=cost(trip,day,b,mode);if(d<cc-1e-6){cur=b;cc=d;go=true}}}}
  tryIt(cur)};
 improve(stops);improve(stops.slice().sort((a,b)=>windowOf(a).a-windowOf(b).a));
 for(let s=0;s<Math.min(n,8);s++){const left=stops.slice(),o=[left.splice(s,1)[0]];
  while(left.length){const z=o[o.length-1];let k=0,d=1e9;left.forEach((p,i)=>{const e=has(p)&&has(z)?km(z,p):1e6;if(e<d){d=e;k=i}});o.push(left.splice(k,1)[0])}improve(o)}
 return best}

/* Groups nearby places into days of similar size, then gives each group the day it is most open. */
function group(trip,places,days){
 const pts=places.filter(has),k=Math.min(days,pts.length);if(!k)return new Map();
 const cap=Math.ceil(pts.length/k)+(pts.length>k*2?1:0);let best=null;
 for(let s=0;s<Math.min(pts.length,10);s++){
  let c=[pts[s]];while(c.length<k)c.push(pts.reduce((a,p)=>{const d=Math.min(...c.map(q=>km(p,q)));return d>a[0]?[d,p]:a},[-1,null])[1]);
  c=c.map(p=>({lat:p.lat,lng:p.lng}));let g;
  for(let it=0;it<15;it++){g=c.map(()=>[]);
   const q=pts.map(p=>{const d=c.map(x=>km(p,x)),o=d.slice().sort((a,b)=>a-b);return{p,d,r:(o[1]??o[0])-o[0]}}).sort((a,b)=>b.r-a.r);
   for(const{p,d}of q){const i=d.map((_,i)=>i).filter(i=>g[i].length<cap).sort((a,b)=>d[a]-d[b])[0];g[i].push(p)}
   c=g.map((m,i)=>m.length?{lat:m.reduce((a,p)=>a+p.lat,0)/m.length,lng:m.reduce((a,p)=>a+p.lng,0)/m.length}:c[i])}
  const sc=g.reduce((a,m,i)=>a+m.reduce((b,p)=>b+km(p,c[i]),0),0);if(!best||sc<best.sc)best={sc,g}}
 const shut=(m,d)=>m.filter(p=>hoursOn(p.hours,addDays(trip.start,d-1))?.length===0).length;
 const b=Array.from({length:days+1},(_,d)=>d?bases(trip,d):{});
 const away=(m,d)=>{const h=[b[d].from,b[d].to].filter(Boolean),c={lat:m.reduce((a,p)=>a+p.lat,0)/m.length,lng:m.reduce((a,p)=>a+p.lng,0)/m.length};return h.length&&Math.min(...h.map(x=>km(x,c)))>80?100:0},shutOr=(m,d)=>shut(m,d)+away(m,d)+(busy(trip,d)?.5:0);
 const out=new Map(),free=Array.from({length:days},(_,i)=>i+1);
 let gs=best.g.filter(m=>m.length);
 if(days<=7){let bs=1e9,ba;const go=(i,left,sc,a)=>{if(sc>=bs)return;if(i===gs.length){bs=sc;ba=a;return}left.forEach(d=>go(i+1,left.filter(x=>x!==d),sc+shutOr(gs[i],d),[...a,d]))};go(0,free,0,[]);gs.forEach((m,i)=>m.forEach(p=>out.set(p.id,ba[i])))}
 else gs.forEach(m=>{free.sort((a,b)=>shutOr(m,a)-shutOr(m,b)||a-b);const d=free.shift();m.forEach(p=>out.set(p.id,d))});
 return out}

/* ---------- Spreadsheet reading ---------- */
function parseTable(text){
 text=text.replace(/^\uFEFF/,'');const first=text.split('\n',1)[0],sep=first.includes('\t')?'\t':(first.split(';').length>first.split(',').length?';':',');
 const rows=[];let r=[],c='',q=false;
 for(let i=0;i<text.length;i++){const x=text[i];
  if(q){if(x==='"'){if(text[i+1]==='"'){c+='"';i++}else q=false}else c+=x}
  else if(x==='"'&&c==='')q=true;else if(x===sep){r.push(c);c=''}else if(x==='\n'){r.push(c);rows.push(r);r=[];c=''}else if(x!=='\r')c+=x}
 r.push(c);rows.push(r);
 const out=rows.map(r=>r.map(c=>c.trim())).filter(r=>r.some(Boolean));const w=Math.max(0,...out.map(r=>r.length));out.forEach(r=>{while(r.length<w)r.push('')});return out}
const FIELDS={name:'Place name',address:'Address or city',day:'Day or date',time:'Time or ideal time',type:'Type',priority:'Priority',booking:'Booking',dur:'Time to spend',hours:'Opening hours',open:'Opens at',close:'Closes at',lat:'Latitude',lng:'Longitude',link:'Google Maps link',notes:'Notes'};
const GUESS=[['skip',/\b(transit|walk|walking|drive|driving|travel|station|status|check|raw|cost|price|paid)\b/],['type',/^(type|category|kind)$/],['priority',/priority|must/],['booking',/book|reserv/],['lat',/^lat/],['lng',/^(lng|lon)/],['link',/^(.*\b)?(link|url)$|^(google )?maps?$|website/],['open',/^(opens?|opening)( at| time)?$/],['close',/^(closes?|closing)( at| time)?$/],['hours',/hours|open/],['dur',/duration|length|time (to )?spen|how long|minutes|mins|time there/],['day',/^day|date|^when$/],['time',/time|ideal|arriv|start/],['address',/address|city|town|area|neighbou?rhood|region|country/],['notes',/note|comment|description|detail|info|tips/],['name',/name|place|location|attraction|activit|sight|stop|where|spot|venue|destination|what|landmark|poi|restaurant/]];
const clean=s=>String(s??'').replace(/^[^\p{L}\p{N}]+/u,'').trim();
function mapColumns(rows){
 let best={head:-1,map:[],n:0};
 rows.slice(0,10).forEach((r,ri)=>{const used=new Set(),map=r.map(c=>{const t=clean(c.replace(/\([^)]*\)/g,'')).toLowerCase();if(!t||t.length>40)return'';const g=GUESS.find(([k,re])=>!used.has(k)&&re.test(t));if(g&&g[0]!=='skip'){used.add(g[0]);return g[0]}return''});
  const n=used.size;if(n>best.n&&(n>1||r.filter(Boolean).length===1&&used.has('name')&&ri===0))best={head:ri,map,n}});
 if(best.head<0){const w=rows[0]?.length||0;return{head:-1,map:Array.from({length:w},(_,i)=>i?'':'name')}}
 if(!best.map.includes('name')){const i=best.map.findIndex(x=>x==='address');if(i>=0)best.map[i]='name';else{const j=best.map.indexOf('');if(j>=0)best.map[j]='name'}}
 // "Name" is what people call it and "Location" how the map knows it, whichever comes first.
 const h=rows[best.head].map(c=>clean(c).toLowerCase()),n=h.indexOf('name'),l=h.findIndex(c=>/^(location|maps? name|place)$/.test(c));
 if(n>=0&&l>=0&&!best.map.includes('address')&&['name',''].includes(best.map[n])&&['name',''].includes(best.map[l])){best.map[n]='name';best.map[l]='address'}
 return best}
function parseDate(s,year){s=(s||'').trim();let m;
 const mk=(y,mo,d)=>{const x=new Date(y,mo-1,d);return x.getMonth()===mo-1?iso(x):null};
 if(m=/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/.exec(s))return mk(+m[1],+m[2],+m[3]);
 if(m=/^(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?(?=\s|$)/.exec(s)){let y=m[3]?+m[3]:year;if(y<100)y+=2000;return+m[1]>12?mk(y,+m[2],+m[1]):mk(y,+m[1],+m[2])}
 const l=s.toLowerCase();m=new RegExp('\\b('+MON.join('|')+')[a-z]*\\.?\\s+(\\d{1,2})(?:st|nd|rd|th)?\\b(?:,?\\s*(\\d{4}))?').exec(l);
 if(m)return mk(m[3]?+m[3]:year,MON.indexOf(m[1])+1,+m[2]);
 m=new RegExp('\\b(\\d{1,2})(?:st|nd|rd|th)?[\\s-]+('+MON.join('|')+')[a-z]*\\.?(?:[\\s,-]+(\\d{4}))?').exec(l);
 return m?mk(m[3]?+m[3]:year,MON.indexOf(m[2])+1,+m[1]):null}
function parseDur(s){s=(s||'').toLowerCase().trim();let m;if(!s)return null;
 if(m=/^(\d+):(\d{2})(?::\d\d)?$/.exec(s))return+m[1]*60+ +m[2];
 const h=/([\d.]+)\s*h/.exec(s),n=/(\d+)\s*m/.exec(s);if(h||n)return Math.round((h?+h[1]*60:0)+(n?+n[1]:0));
 m=/^([\d.]+)/.exec(s);return m?(+m[1]<=8?+m[1]*60:+m[1]):null}
function parseIdeal(s){const t=(s||'').toLowerCase().trim();if(!t)return'any';
 const f=toMin(t.split(/\s*(?:-|–|to)\s*/)[0]);if(f!=null&&/[:apm]/.test(t))return hm(f);
 if(/sunset|golden|dusk/.test(t))return'sunset';if(/early|sunrise|dawn/.test(t))return'early';if(/morning|breakfast|\bam\b/.test(t))return'morning';if(/midday|noon|lunch/.test(t)&&!/after/.test(t))return'midday';if(/afternoon/.test(t))return'afternoon';if(/evening|night|dinner/.test(t))return'evening';return'any'}
function fromLink(s){let m=/!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)/.exec(s)||/[?&](?:q|query|ll|destination)=(-?\d+\.\d+)(?:,|%2C)\s*(-?\d+\.\d+)/i.exec(s)||/@(-?\d+\.\d+),(-?\d+\.\d+)/.exec(s);return m?{lat:+m[1],lng:+m[2]}:null}
const noteIdeal=s=>/sunset/i.test(s)?'sunset':/sunrise|before\s+[5-9](:\d\d)?\s*am/i.test(s)?'early':'any';
const fromName=s=>{const m=/\/maps\/place\/([^/@?]+)/.exec(s);if(!m)return s;try{return decodeURIComponent(m[1].replace(/\+/g,' '))}catch{return s}};
function rowsToPlaces(rows,head,map,opt){
 const at=k=>map.indexOf(k),out=[],days=[];let last='';
 for(const r of rows.slice(head+1)){const g=k=>at(k)<0?'':r[at(k)]||'';
  let raw=g('day');if(raw)last=raw;else if(opt.fill)raw=last;
  const name=g('name')||(g('link')?'':g('address'));if(!name)continue;
  const more=opt.allNotes?(rows[head]||[]).flatMap((c,i)=>!map[i]&&/^(notes?|comments?)$/i.test(clean(c))&&r[i]?[r[i]]:[]):[],notes=[g('notes'),...more].filter(Boolean).join(' • '),shut=/\bclosed\s+(?:on\s+)?((?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?(?:\s*(?:[\/,&]|and)\s*)?)+)/i.exec(notes);
  const lat=parseFloat(g('lat')),lng=parseFloat(g('lng')),ok=Math.abs(lat)<=90&&Math.abs(lng)<=180,l=fromLink(Object.values(r).join(' '))||{};
  const hours=g('hours')||(g('open')&&g('close')?g('open')+'-'+g('close'):shut?'Closed '+shut[1].trim():'');
  days.push(raw);const book=/need|to book|🔴|not booked|^no$/i.test(g('booking'));out.push({name:fromName(name),type:g('type'),...(/must|high|⭐/i.test(g('priority'))?{must:true}:{}),...(book?{book:true}:{}),addr:g('name')?g('address'):'',lat:ok?lat:l.lat??null,lng:ok?lng:l.lng??null,hours,ideal:g('time')?parseIdeal(g('time')):noteIdeal(notes),dur:parseDur(g('dur'))||60,notes,day:0})}
 const uniq=[...new Set(days.filter(Boolean))],num=uniq.map(d=>/^(?:day\s*)?#?(\d{1,2})\b(?![/.-]\d)(?!\s*(?:st|nd|rd|th)?\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))/i.exec(d)),dates=uniq.map(d=>parseDate(d,opt.year));
 let start=null,of=new Map();
 if(uniq.length&&num.every(Boolean))uniq.forEach((d,i)=>of.set(d,+num[i][1]));
 else if(uniq.length&&dates.every(Boolean)){start=dates.slice().sort()[0];const z=addDays(start,0);uniq.forEach((d,i)=>of.set(d,Math.round((addDays(dates[i],0)-z)/864e5)+1))}
 else uniq.forEach((d,i)=>of.set(d,i+1));
 out.forEach((p,i)=>{const d=of.get(days[i])||0;p.day=d>60?0:d});
 return{places:out,start,days:Math.max(0,...out.map(p=>p.day))}}
/* ---------- Whole workbooks: each tab is recognised by its headings, never by its name or position ---------- */
const norm=s=>String(s||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').normalize('NFC').toLowerCase().replace(/[^\p{L}\p{N}]/gu,'');
const timeIn=s=>{const m=/(\d{1,2}:\d{2})\s*([ap]m)?/i.exec(s||'');const t=m&&toMin(m[1]+(m[2]||''));return t==null?null:hm(t)};
const PLACEY=/\b(place|places|attractions?|activity|activities|sights?|spots?|restaurants?|venue|destination|location|landmark|things to do)\b/,MONEY=/\b(paid|owes?|amount|balance|venmo|split|payer|currency)\b/;
function kindOf(rows,year){
 for(let i=0;i<Math.min(rows.length,12);i++){const t=rows[i].map(c=>c.length>60?'':clean(c).toLowerCase()),any=re=>t.some(c=>re.test(c));
  if(t.filter(Boolean).length<2||any(MONEY))continue;
  if(any(/check.?in/)&&(any(/hotel|property|lodging|accommodation|airbnb|hostel/)||any(/check.?out/)&&any(/^(location|name|place)$/)))return{kind:'hotels',head:i};
  if(any(/depart/)&&any(/arriv/))return{kind:'transit',head:i};
  if(rows[i].slice(1).filter(c=>c.length<30&&parseDate(c,year)).length>=2&&rows.slice(i+1).filter(r=>toMin(r[0])!=null).length>=3)return{kind:'calendar',head:i}}
 const m=mapColumns(rows),h=m.head>=0?rows[m.head].map(c=>clean(c).toLowerCase()):[];
 if(m.head>=0&&!h.some(c=>MONEY.test(c))&&m.map.filter(Boolean).length>=2&&(PLACEY.test(h[m.map.indexOf('name')])||/^(name|title)$/.test(h[m.map.indexOf('name')])&&m.map.includes('type')&&(m.map.includes('address')||m.map.includes('link'))))return{kind:'places',head:m.head,map:m.map};
 return{kind:'skip',head:-1}}
/* Calendars mix places with plans. These are kept as notes on the day, or left out when they say nothing. */
const IDLE=/^(sleep|sleeping|home|hotel|rest|nap|(mon|tues|wednes|thurs|fri|satur|sun)day|.{0,30}:)$/i;
const PLAN=/^(breakfast|brunch|lunch|dinner|snacks?|drinks|food|shopping|free( time| day)?|chill|relax|explore|pack|tbd|buffer)\b[\s\W]*(\/|\+|at|with|w\/|for|on|$)|^(travel|transit|transfer|head|go|going|leave|drop|pick ?up|check.?(in|out)|meet|hang|wait|return|airport|pack|call|facetime|buy|get|random)\b(?! go)|^arrive \+|\b(class|lesson|concert|appt|appointment)\b|\bw\/|\b(shinkansen|train|bus|flight|ferry) to\b|^any /i;
/* "Fuunji (Tsukemen) reservation @ 8" is the place "Fuunji"; the rest becomes its note. */
function splitTitle(s){const extra=[];
 let n=s.replace(/\(([^)]*)\)?/g,(_,x)=>{extra.push(x.trim());return' '}).replace(/\s+(?:-\s*(?:breakfast|brunch|lunch|dinner)\s*)?(?:(?:reservation|reserved|leave (?:by|before))\b.*|@\s*\d.*)$/i,x=>{extra.push(x.trim().replace(/^-\s*/,''));return''});
 n=n.replace(/^(breakfast|brunch|lunch|dinner|drinks|coffee|visit|see|tour|explore)\s*[:–-]\s*/i,'').replace(/^get there at \d{1,2}(:\d\d)?\s*([ap]m)?\s+/i,x=>{extra.push(x.trim());return''}).replace(/^(explore|visit|see|tour)\s+(?=\S)/i,'').replace(/^(eat|eating|skiing|hiking|biking|shopping|walk|swim(ming)?|dinner|lunch|breakfast) (at|in|around)\s+/i,'');
 return{name:n.replace(/\s+/g,' ').trim()||s,extra:extra.filter(Boolean)}}
function readBook(sheets,force={}){
 const label=re=>{for(const{rows}of sheets)for(const r of rows.slice(0,40)){const i=r.findIndex(c=>re.test(clean(c)));if(i>=0){const v=r.slice(i+1).find(Boolean);if(v)return v}}return''};
 let start=parseDate(label(/^(trip )?start( date)?:?$/i)||'',new Date().getFullYear()),end=parseDate(label(/^(trip )?end( date)?:?$/i)||'',new Date().getFullYear());
 const year=start?+start.slice(0,4):new Date().getFullYear(),places=[],stays=[],events=[],found=[],cal=[];
 const tabs=sheets.map(s=>{const k=kindOf(s.rows,year),f=force[s.name];return{s,...(f&&f!==k.kind?{kind:f,head:f==='places'?mapColumns(s.rows).head:Math.max(0,k.head),map:mapColumns(s.rows).map}:k),n:0}});
 const col=(h,...res)=>{for(const re of res){const i=h.findIndex(c=>re.test(c));if(i>=0)return i}return-1},heads=t=>(t.s.rows[t.head]||[]).map(c=>clean(c).toLowerCase());
 // "Tokyo 2/16-2/18" in the hotel list and a tab called "Tokyo 216-218" are the same place.
 const cityTab=c=>c?sheets.find(s=>norm(s.name)===norm(c))?.name||c:'';
 for(const t of tabs.filter(t=>t.kind==='hotels')){const h=heads(t),n=col(h,/hotel|property|lodging|accommodation|name/,/^(location|place)$/),a=col(h,/check.?in( date)?$/,/^(start( date)?|from)$/),b=col(h,/check.?out( date)?$/,/^(end( date)?|to|until)$/),ad=col(h,/address/),c=col(h,/city|area|town/),no=col(h,/note|conf/);
  for(const r of t.s.rows.slice(t.head+1)){const i=parseDate(r[a],year),o=parseDate(r[b],year);if(n<0||!r[n]||!i||!o)continue;t.n++;stays.push({name:r[n],addr:r[ad]||'',grp:cityTab(r[c]),stay:{in:i,out:o},lat:null,lng:null,hours:'',ideal:'any',dur:0,notes:r[no]||'',day:0})}}
 const hot=new Set(stays.map(p=>norm(p.name))),byName=new Map();
 // The tab with the most detail wins; a place listed again elsewhere is not added twice.
 for(const t of tabs.filter(t=>t.kind==='places').sort((a,b)=>b.map.filter(Boolean).length-a.map.filter(Boolean).length)){
  const got=rowsToPlaces(t.s.rows,t.head,t.map,{fill:false,year,allNotes:true});if(got.start&&!start)start=got.start;
  for(const p of got.places){const k=norm(p.name);if(!k||hot.has(k)||byName.has(k))continue;p.grp=t.s.name;if(p.day&&got.start)p.date=iso(addDays(got.start,p.day-1));byName.set(k,p);places.push(p);t.n++}}
 for(const t of tabs.filter(t=>t.kind==='transit')){const h=heads(t),f=col(h,/start|from|origin/),to=col(h,/final|destination|^to\b/),d=col(h,/depart/),a=col(h,/arriv/),ty=col(h,/type|mode/),nu=col(h,/#|number|flight|train/);
  for(const r of t.s.rows.slice(t.head+1)){const dd=parseDate(r[d],year),ad=parseDate(r[a],year);if(!dd)continue;t.n++;const what=[clean(r[ty]),r[nu]].filter(Boolean).join(' '),at=timeIn(r[a]);
   events.push({date:dd,time:timeIn(r[d])||'',text:`${what}: ${r[f]||''} to ${r[to]||''}${ad===dd&&at?', arrives '+at:''}`});if(ad&&ad!==dd)events.push({date:ad,time:at||'',text:`${what} arrives at ${r[to]||''}`})}}
 const hasTransit=events.length>0;
 const seen=new Set(),filled=new Set();
 for(const t of tabs.filter(t=>t.kind==='calendar')){
  const head=t.s.rows[t.head],body=t.s.rows.slice(t.head+1).filter(r=>toMin(r[0])!=null),mins=body.map(r=>toMin(r[0])),dates=head.map((c,i)=>i?parseDate(c,year):null),used=[],len=Math.min(60,...mins.slice(1).map((m,k)=>(m-mins[k]+1440)%1440).filter(Boolean));
  dates.forEach((day,i)=>{if(!day||dates.indexOf(day)!==i||filled.has(day))return; // a date shown again, further right or in a later tab, is an old plan
   // The same thing in cells one below the other is one longer stop.
   const blocks=[];let open=null;
   body.forEach((r,k)=>{const c=r[i];if(!c){open=null;return}const[one,...rest]=c.split('\n'),title=clean(one);if(!title){open=null;return}
    const{name,extra}=splitTitle(title),notes=rest.map(x=>x.replace(/^note:\s*/i,'')).join(' ').trim(),id=norm(name);
    if(open&&open.id===id){open.dur+=len;open.cells++;for(const x of[...extra,notes])if(x&&!open.extra.includes(x))open.extra.push(x);return}
    blocks.push(open={id,title,name,extra:[...extra,notes].filter(Boolean),m:mins[k],small:mins[k]<300&&k>0&&mins[k]<mins[0],dur:len,cells:1})});
   // Hours filled back to back include the way to the next stop, so take that off the stay.
   blocks.forEach((b,j)=>{const nx=blocks[j+1];b.stay=b.dur;if(b.cells<2||!nx||IDLE.test(nx.title)||(nx.m-b.m+1440)%1440!==b.dur)return;
    const go=/(\d+)\s*(?:hour|hr)?s?\s*(?:min)?\w*\s*(travel|walk|bus|train|drive)/i.exec(nx.title),n=go?+go[1]*(/\d\s*h/i.test(go[0])?60:1):30;b.stay=Math.max(30,Math.round((b.dur-Math.max(15,n))/5)*5)});
   for(const b of blocks){
    if(IDLE.test(b.title))continue;
    if(!used.includes(day))used.push(day);
    // Small hours at the foot of a day's column belong to the next date.
    const date=b.small?iso(addDays(day,1)):day,m=b.m,notes=b.extra.join(' • ');
    if(/^check.?(in|out)\b/i.test(b.title))continue;
    const once=date+m+b.id;if(seen.has(once))continue;seen.add(once);
    if(/^(depart|arriv(?!e \+)|flight|fly|train|land)/i.test(b.title)){if(!hasTransit){t.n++;events.push({date,time:hm(m),text:b.title})}continue}
    t.n++;
    const known=p=>[p.name,p.name.replace(/\([^)]*\)/g,''),/[,\d]/.test(p.addr)?'':p.addr].map(norm).filter(Boolean),k=b.id;
    // Part of a longer name counts only from its start, so "Go Go Curry Shinjuku Gyoen" isn't the park.
    const fit=(a,c)=>Math.min(a.length,c.length)>=5&&(a.startsWith(c)||c.startsWith(a)||Math.min(a.length,c.length)/Math.max(a.length,c.length)>=.6&&(a.includes(c)||c.includes(a)));
    const moving=/^(travel|head|drop|wait|meet)\b/i.test(b.name);let p=moving?null:places.find(p=>known(p).includes(k))||places.find(p=>known(p).some(x=>fit(x,k)));
    if(moving||!p&&PLAN.test(b.name)){events.push({date,time:hm(m),text:[b.title,...b.extra.filter(x=>!b.title.includes(x))].join(' • ')});continue}
    const on=p&&places.find(q=>q.date===date&&q.until===m&&norm(q.name)===norm(p.name));
    if(on){on.dur=Math.min(720,m-toMin(on.ideal)+b.stay);if(notes&&!on.notes.includes(notes))on.notes=[on.notes,notes].filter(Boolean).join(' • ');on.until=m+b.dur;continue}
    if(!p||p.date&&(p.date!==date||p.ideal!==hm(m))){const h=stays.find(h=>h.stay.in<=date&&date<h.stay.out),q=p;p={...(q||{name:b.name,addr:'',lat:null,lng:null,hours:'',dur:60,grp:h?.grp||''}),notes};places.push(p)}
    if(b.cells>1)p.dur=Math.min(720,b.stay);
    p.until=m+b.dur;p.date=date;p.ideal=hm(m);if(notes&&!p.notes.includes(notes))p.notes=[p.notes,notes].filter(Boolean).join(' • ')}});
  // Empty columns before and after the trip don't make it longer.
  used.forEach(d=>filled.add(d));used.length?cal.push(...used):cal.push(...dates.filter(Boolean))}
 const all=[...stays.flatMap(p=>[p.stay.in,p.stay.out]),...places.map(p=>p.date),...events.map(e=>e.date),...cal].filter(Boolean).sort();
 start=start||all[0]||null;const last=[end,all.at(-1)].filter(Boolean).sort().at(-1);const diff=d=>Math.round((addDays(d,0)-addDays(start,0))/864e5)+1;
 places.forEach(p=>{if(p.date){const d=diff(p.date);p.day=d>=1&&d<=60?d:0;delete p.date;delete p.until}});
 tabs.forEach(t=>found.push({name:t.s.name,kind:t.kind,n:t.n}));
 return{title:label(/^trip name:?$/i),start,days:start&&last?Math.min(60,Math.max(1,diff(last))):Math.max(0,...places.map(p=>p.day)),found,places,stays,events}}

/* Sheets and map services use many words for the same few kinds of place. */
const CATS={food:['🍽️','Food',/food|restaurant|caf[eé]|coffee|bar\b|pub|bakery|dessert|drink|eat|dining|breakfast|lunch|dinner|snack|ice.?cream/],shop:['🛍️','Shop',/shop|store|mall|market|retail|outlet/],activity:['⚡','Activity',/activit|experience|tour|class|theme|amusement|sport|show|entertain|nightlife|leisure|zoo|aquarium/],sights:['🎯','Sights',/sight|attraction|museum|temple|shrine|park|garden|landmark|view|historic|castle|monument|nature|gallery|church|tourism|beach/]};
const catOf=p=>{const t=(p.type||'').toLowerCase();return t?Object.keys(CATS).find(k=>CATS[k][2].test(t))||'':''};
/* Places that aren't on this day, nearest to one of its stops first. */
function nearby(stops,others){
 const on=stops.map((p,i)=>({p,n:i+1})).filter(x=>has(x.p));
 return others.map(p=>{let best=null;if(has(p))for(const x of on){const d=km(p,x.p);if(!best||d<best.km)best={km:d,n:x.n,id:x.p.id}}return{p,near:best}}).sort((a,b)=>(a.near?a.near.km:1e9)-(b.near?b.near.km:1e9))}

/* ---------- Two people, one trip ---------- */
/* Same content, whatever order the fields come in. */
const tidy=v=>Array.isArray(v)?v.map(tidy):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).filter(k=>v[k]!=null).sort().map(k=>[k,tidy(v[k])])):v;
const same=(a,b)=>a===b||JSON.stringify(tidy(a))===JSON.stringify(tidy(b));
/* My change wins where I made one; everything else is theirs. A field I removed goes away. */
function mergeFields(base,mine,theirs,skip=[]){
 const out={...theirs};
 for(const k of new Set([...Object.keys(base),...Object.keys(mine)])){if(skip.includes(k)||same(base[k],mine[k]))continue;if(mine[k]===undefined)delete out[k];else out[k]=mine[k]}
 return out}
/* Combines my edits and someone else's, both made from the same starting copy (base).
   Undo uses it too: going from "after" back to "before" takes out only that one change. */
function merge(base,mine,theirs){
 if(same(base,theirs))return mine;if(same(base,mine))return theirs;
 const by=l=>new Map(l.map(p=>[p.id,p])),B=by(base.places),M=by(mine.places),H=by(theirs.places),keep=new Map();
 for(const id of new Set([...H.keys(),...M.keys()])){const b=B.get(id),m=M.get(id),h=H.get(id);
  if(b&&(!m||!h))continue; // one of us removed it
  keep.set(id,m&&h?mergeFields(b||{},m,h):m||h)}
 // Whoever moved places decides the order; places only the other has slot in after the same neighbour.
 const kept=l=>l.map(p=>p.id).filter(id=>B.has(id)&&M.has(id)&&H.has(id)).join(),moved=kept(base.places)!==kept(mine.places);
 const[lead,rest]=moved?[mine.places,theirs.places]:[theirs.places,mine.places],order=lead.map(p=>p.id).filter(id=>keep.has(id));
 rest.forEach((p,i)=>{if(!keep.has(p.id)||order.includes(p.id))return;let at=0;for(let j=i-1;j>=0;j--){const k=order.indexOf(rest[j].id);if(k>=0){at=k+1;break}}order.splice(at,0,p.id)});
 const key=e=>JSON.stringify(tidy(e)),keys=l=>new Set((l||[]).map(key)),be=keys(base.events),me=keys(mine.events),he=keys(theirs.events);
 return{...mergeFields(base,mine,theirs,['places','legs','starts','base','events']),places:order.map(id=>keep.get(id)),
  legs:mergeFields(base.legs||{},mine.legs||{},theirs.legs||{}),starts:mergeFields(base.starts||{},mine.starts||{},theirs.starts||{}),base:mergeFields(base.base||{},mine.base||{},theirs.base||{}),
  events:[...(theirs.events||[]).filter(e=>me.has(key(e))||!be.has(key(e))),...(mine.events||[]).filter(e=>!he.has(key(e))&&!be.has(key(e)))]}}
return{CATS,catOf,nearby,same,merge,showAs,bases,busy,readBook,kindOf,clean,IDEAL,FIELDS,hm,toMin,iso,addDays,hoursOn,km,has,leg,windowOf,schedule,cost,optimise,group,parseTable,mapColumns,parseDate,parseDur,parseIdeal,fromLink,rowsToPlaces}})();
if(typeof module!=='undefined')module.exports=Core;
