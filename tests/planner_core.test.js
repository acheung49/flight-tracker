// Planning logic and merging. Run: node tests/planner_core.test.js   (pytest runs it too when Node.js is installed)
const assert=require('assert'),C=require('../flight_tracker/tracker/static/planner-core.js');
let bad=0;const eq=(n,a,b)=>{try{assert.deepStrictEqual(a,b)}catch{bad++;console.log('FAIL',n,JSON.stringify(a),'want',JSON.stringify(b))}};
const mon=new Date(2026,2,2),tue=new Date(2026,2,3),sat=new Date(2026,2,7),jul=new Date(2026,6,6);
const H=(s,d)=>C.hoursOn(s,d);
eq('osm',H('Mo-Fr 09:00-18:00; Sa 10:00-14:00; Su off',mon),[[540,1080]]);
eq('osm sa',H('Mo-Fr 09:00-18:00; Sa 10:00-14:00; Su off',sat),[[600,840]]);
eq('comma',H('Mo-Fr 09:00-18:00, Sa 10:00-14:00',sat),[[600,840]]);
eq('split',H('Mo-Fr 09:00-12:00,14:00-18:00',mon),[[540,720],[840,1080]]);
eq('human',H('Tue-Sun 9am-5pm, closed Monday',mon),[]);
eq('human2',H('Tue-Sun 9am-5pm, closed Monday',tue),[[540,1020]]);
eq('human3',H('9am - 5pm (closed Mon)'.replace(/[()]/g,''),mon),[]);
eq('closed first',H('Closed Monday, 9-17',mon),[]);
eq('9-5',H('9-5',mon),[[540,1020]]);eq('9:00-5:00',H('9:00-5:00',mon),[[540,1020]]);
eq('late',H('18:00-02:00',mon),[[1080,1560]]);eq('wrap days',H('Sa-Mo 10:00-12:00',mon),[[600,720]]);
eq('season w',H('Apr-Oct 09:00-21:00; Nov-Mar 09:00-18:00',mon),[[540,1080]]);eq('season s',H('Apr-Oct 09:00-21:00; Nov-Mar 09:00-18:00',jul),[[540,1260]]);
eq('season dates',H('Apr 01-Sep 30: Mo-Su 09:00-20:00; Oct 01-Mar 31: Mo-Su 09:00-17:00',mon),[[540,1020]]);
eq('ph',H('Mo-Su 10:00-18:00; PH off',mon),[[600,1080]]);eq('ph,mo',H('Tu-Su,PH 10:00-18:00',tue),[[600,1080]]);
eq('dec25',H('09:00-18:00; Dec 25 off',mon),[[540,1080]]);eq('dec25b',H('09:00-18:00; Dec 25 off',new Date(2026,11,25)),[]);
eq('247',H('24/7',mon),[[0,1440]]);eq('junk',H('ask at desk',mon),undefined);eq('sunset',H('sunrise-sunset',mon),undefined);
eq('plus',H('10:00+',mon),[[600,1440]]);eq('two',H('Mon, Wed 10:00-12:00',mon),[[600,720]]);eq('MonFri space',H('Mon-Fri 10am-6pm Sat 11am-4pm',sat),[[660,960]]);
eq('date iso',C.parseDate('2026-03-04',2026),'2026-03-04');eq('date us',C.parseDate('3/4/26',2026),'2026-03-04');eq('date eu',C.parseDate('24/3',2026),'2026-03-24');eq('date txt',C.parseDate('Wed, Mar 4',2026),'2026-03-04');eq('date txt2',C.parseDate('4 March 2027',2026),'2027-03-04');
eq('dur',['1.5h','90 min','2','45','1h 30m','1:15',''].map(C.parseDur),[90,90,120,45,90,75,null]);
eq('ideal',['9:30 AM','Morning','sunset','7pm','lunch','','10:00-12:00','Afternoon'].map(C.parseIdeal),['09:30','morning','sunset','19:00','midday','any','10:00','afternoon']);
let r=C.parseTable('My Kyoto trip,,,\nDay,Attraction,City,Time,Notes\nDay 1,"Kinkaku-ji, Golden Pavilion",Kyoto,9:00 AM,"say ""hi"""\n,Nishiki Market,Kyoto,lunch,\nDay 2,Fushimi Inari,Kyoto,early,\n');
let mp=C.mapColumns(r);eq('head',[mp.head,mp.map],[1,['day','name','address','time','notes']]);
let o=C.rowsToPlaces(r,mp.head,mp.map,{fill:true,year:2026});eq('rows',o.places.map(p=>[p.name,p.day,p.ideal]),[['Kinkaku-ji, Golden Pavilion',1,'09:00'],['Nishiki Market',1,'midday'],['Fushimi Inari',2,'early']]);eq('q',o.places[0].notes,'say "hi"');
r=C.parseTable('Date\tPlace\tOpens\tCloses\n3/4/2026\tA\t9:00\t17:00\n3/6/2026\tB\t\t');mp=C.mapColumns(r);o=C.rowsToPlaces(r,mp.head,mp.map,{year:2026});eq('dates',[o.start,o.places.map(p=>p.day),o.places[0].hours],['2026-03-04',[1,3],'9:00-17:00']);
r=C.parseTable('Eiffel Tower\nLouvre\nMusee d\'Orsay');mp=C.mapColumns(r);eq('no head',C.rowsToPlaces(r,mp.head,mp.map,{}).places.length,3);
r=C.parseTable('Place Name,Opening Hours,Google Maps Link,Duration\nX,9-5,"https://www.google.com/maps/place/X/@38.1,-9.1,17z/data=!3d38.2!4d-9.2",2h');mp=C.mapColumns(r);eq('map',mp.map,['name','hours','link','dur']);eq('ll',C.rowsToPlaces(r,0,mp.map,{}).places.map(p=>[p.lat,p.lng,p.dur]),[[38.2,-9.2,120]]);
// ordering
const mk=(id,lng,x={})=>({id,name:id,lat:38.7,lng,day:1,dur:60,ideal:'any',hours:'',...x});
const T=ps=>({start:'2026-03-02',days:3,dayStart:'09:00',starts:{},far:'transit',walkMax:1.5,legs:{},places:ps});
let ps=[mk('c',-9.10),mk('a',-9.20),mk('d',-9.05),mk('b',-9.15)],t=T(ps);const ids=a=>a.map(p=>p.id).join('');
eq('dist',['abcd','dcba'].includes(ids(C.optimise(t,1,ps,'distance'))),true);
const big=Array.from({length:12},(_,i)=>mk('p'+i,-9.2+((i*5)%12)*.01));t=T(big);eq('dist big',C.schedule(t,1,C.optimise(t,1,big,'distance')).km<13*.88*1.3,true);
ps=[mk('s',-9.20,{ideal:'sunset'}),mk('m',-9.15,{hours:'09:00-10:30'}),mk('x',-9.10)];t=T(ps);let w=C.optimise(t,1,ps,'smart');eq('smart',[w[0].id,w[2].id],['m','s']);let sc=C.schedule(t,1,w);eq('sunset wait',[sc.issues,sc.rows[2].begin],[0,1020]);
eq('hours',C.optimise(t,1,ps,'hours')[0].id,'m');eq('ideal',C.optimise(t,1,ps,'ideal')[2].id,'s');
// grouping: 3 clusters, one closed on Monday (day 1)
const cl=[[38.70,-9.2],[38.8,-9.0],[38.6,-9.4]].flatMap(([a,b],k)=>[0,1,2].map(i=>({...mk('g'+k+i,b+i*.002),lat:a,hours:k===0?'Tu-Su 09:00-18:00':''})));t=T(cl);const g=C.group(t,cl,3);
eq('group',[0,1,2].map(k=>new Set([0,1,2].map(i=>g.get('g'+k+i))).size),[1,1,1]);eq('group closed',g.get('g00')!==1,true);
// an older style of trip workbook: Name + Location tabs, hotels by "Location", and an hourly calendar with every hour filled in
{const day=(...c)=>c,book=[{name:'Stays',rows:[['Start date','Check-in Time','End date','Check-out Time','Location','City'],['2026-06-01','15:00','2026-06-03','11:00','Hotel Alpha','Rome (6/1-6/3)']]},
 {name:'Rome (61-63)',rows:[['Name','Location','Description','Accommodation','Walk Time','Category','Person','Notes'],['Castle garden','Royal Castle Garden','Park','Hotel Alpha','4 mins','Sights','Sam','Go early'],['Dotonburi','Dōtonbori','Street','','','Food','',''],['Old Mill','','','','','Food','','']]},
 {name:'Plan',rows:[['','2026-06-01','2026-06-02','2026-06-03','','2026-06-02'],['08:00','Monday','Tuesday','Wednesday','','Our old plan:'],['09:00','Travel to Rome','Castle garden (10 min walk)','','','Zoo'],['10:00','Head to castle garden','Castle garden (leave by 11)','','','Zoo'],['11:00','Dinner at Old Mill','Lunch','','',''],['12:00','Curry Castle Garden Shop','Dotonbori + Noodles','','',''],['13:00','Hair appt?','Dotonbori','','',''],['22:00','Sleep','Sleep','Sleep','','']]},
 {name:'Older plan',rows:[['','2026-06-01','2026-06-02'],['09:00','Zoo','Zoo'],['10:00','Zoo','Zoo'],['11:00','','']]}],b=C.readBook(book),at=n=>b.places.filter(p=>p.name===n).map(p=>[p.day,p.ideal,p.dur]);
 eq('tabs',b.found.map(f=>f.kind),['hotels','places','calendar','calendar']);eq('hotel',b.stays.map(p=>[p.name,p.stay.in,p.stay.out,p.grp]),[['Hotel Alpha','2026-06-01','2026-06-03','Rome (61-63)']]);
 eq('hours in a row are one stop, less the way to the next',at('Castle garden'),[[2,'09:00',90]]);eq('spelled differently',at('Dotonburi'),[[2,'12:00',120]]);eq('meal at a place',at('Old Mill'),[[1,'11:00',60]]);
 eq('similar name is another place',at('Curry Castle Garden Shop').length,1);eq('old plans left out',at('Zoo'),[]);
 eq('notes',b.places[0].notes,'Park • Go early • 10 min walk • leave by 11');eq('map name',b.places[0].addr,'Royal Castle Garden');
 eq('plans become day notes',b.events.map(e=>e.date.slice(8)+' '+e.text),['01 Travel to Rome','01 Head to castle garden','01 Hair appt?','02 Lunch']);eq('days',b.days,3)}
// kinds, what is close by, and a hotel picked by hand
eq('kinds',['Food','Sight Seeing','Activity','Shopping','Theme park','Coffee shop','',undefined].map(type=>C.catOf({type})),['food','sights','activity','shop','activity','food','','']);
{const at=(id,lng,o={})=>({id,name:id,lat:38.7,lng,day:1,hours:'',ideal:'any',dur:30,...o}),near=C.nearby([at('a',-9.2),at('b',-9.1)],[at('far',-9.0),at('close',-9.101),{id:'none',lat:null}]);
 eq('nearest first',near.map(x=>[x.p.id,x.near?.n]),[['close',2],['far',2],['none',undefined]]);
 const h=(id,a,b)=>at(id,-9.3,{stay:{in:a,out:b}}),t={start:'2027-02-01',days:2,starts:{},legs:{},base:{},places:[h('h1','2027-02-01','2027-02-03'),h('h2','2027-02-01','2027-02-03')]};
 eq('hotel by dates',C.bases(t,2).from.id,'h1');t.base={2:'h2'};eq('hotel by hand',[C.bases(t,2).from.id,C.bases(t,2).to.id,C.bases(t,1).to.id],['h2','h2','h1']);t.base={2:'gone'};eq('picked hotel removed',C.bases(t,2).from.id,'h1')}
// merging: two people start from the same copy
{const J=o=>JSON.parse(JSON.stringify(o)),P=(id,o={})=>({id,name:id,day:1,notes:'',...o}),base={name:'Trip',start:'2027-02-01',days:3,starts:{},legs:{},events:[{date:'2027-02-01',time:'',text:'Fly'}],places:[P('a'),P('b'),P('c')]};
 const edit=f=>{const x=J(base);f(x);return x},names=t=>t.places.map(p=>p.id).join('');
 let mine=edit(t=>{t.places[0].notes='mine';t.places.push(P('m'));t.name='New'}),theirs=edit(t=>{t.places[0].day=2;t.places[1].notes='theirs';t.places.splice(1,0,P('t'));t.days=5;t.legs['a>b']={mode:'walk'}}),r=C.merge(base,mine,theirs);
 eq('both edits kept',[r.name,r.days,r.places[0].notes,r.places[0].day,r.places.find(p=>p.id==='b').notes,r.legs['a>b'].mode],['New',5,'mine',2,'theirs','walk']);eq('both additions kept',names(r),'atbcm');
 eq('merge is the same from the other side',C.same(tidyIds(C.merge(base,theirs,mine)),tidyIds(r)),true);
 eq('removed here',names(C.merge(base,edit(t=>t.places.splice(1,1)),theirs)),'atc');eq('removed there',names(C.merge(base,mine,edit(t=>t.places.splice(2,1)))),'abm');
 eq('my order, their addition',names(C.merge(base,edit(t=>t.places.reverse()),theirs)),'cbat');
 eq('events',C.merge(base,edit(t=>t.events=[]),edit(t=>t.events.push({date:'2027-02-02',time:'',text:'Train'}))).events.map(e=>e.text),['Train']);
 eq('field order does not matter',C.same({a:1,b:null},{a:1}),true);
 // undo: take out only my change, even after someone else edited or reordered
 const after=edit(t=>t.places.splice(1,1)),now=J(after);now.places[0].notes='theirs';now.places.push(P('z'));r=C.merge(after,base,now);eq('undo a removal',[names(r),r.places[0].notes],['abcz','theirs']);
 const same=J(after);eq('undo alone',names(C.merge(after,base,same)),'abc');
 const done=edit(t=>t.places[2].book=true),u=C.merge(done,base,edit(t=>{t.places[2].book=true;t.places[2].notes='x'}));eq('undo a tick',[u.places[2].book,u.places[2].notes],[undefined,'x'])}
function tidyIds(t){return{...t,places:[...t.places].sort((a,b)=>a.id<b.id?-1:1)}}
console.log(bad?bad+' failed':'all core checks passed');process.exit(bad?1:0);
