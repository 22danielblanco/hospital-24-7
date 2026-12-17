import * as T from './three.js';
import {batch,build,center,character,dusk} from './models.js';
const $=id=>document.getElementById(id), clamp=(n,a,b)=>Math.max(a,Math.min(n,b));
const vec=(x,y,z)=>new T.Vector3(x,y,z),floors=['PB','P1','P2'];
const home={x:0,z:0,yaw:.155,pitch:.823,zoom:1};
const reduce=matchMedia('(prefers-reduced-motion: reduce)');
function route(start,end,from,to){
 if(from===to)return [end];
 const [ax,az]=center(from),[bx,bz]=center(to);
 const lane=az===bz?0:ax===bx?ax+(ax>0?-4.8:4.8):(ax+Math.sign(bx-ax)*4.8);
 const points=[[start.x,az+3.68]];
 if(az!==bz)points.push([lane,az+3.68],[lane,bz+3.68]);
 points.push([end.x,bz+3.68]);
 return [...points.map(([x,z])=>vec(x,0,z)),end];
}
export function start(lost){
 const host=$('gameWindow'),canvas=$('gameCanvas'),tags=$('gameTags'),tools=$('gameTools'),bar=$('dispatch');
 const renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'low-power'});
 renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFShadowMap;renderer.shadowMap.autoUpdate=false;
 const scene=new T.Scene(),camera=new T.OrthographicCamera(-16,16,11,-11,.1,180);
 scene.background=new T.Color(0xb8d79b);
 const sky=new T.HemisphereLight(0xfff8ec,0xffd0b9,1.78);scene.add(sky);
 const sun=new T.DirectionalLight(0xffead0,1.99);
 sun.position.set(-11,24,10);sun.castShadow=true;sun.shadow.mapSize.set(2048,2048);
 Object.assign(sun.shadow.camera,{left:-21,right:21,top:21,bottom:-21,near:1,far:65});
 sun.shadow.normalBias=.023;sun.shadow.bias=-.00015;sun.shadow.radius=2;
 scene.add(sun);
 const rim=new T.DirectionalLight(0xfff5ec,.73);rim.position.set(1,4,-5);scene.add(rim);
 // Cache opaque scenery and its depth. Moving people still pass behind furniture.
 const background=new T.WebGLRenderTarget(1,1,{depthTexture:new T.DepthTexture(1,1),samples:2});
 const screen=new T.Mesh(new T.PlaneGeometry(2,2),new T.ShaderMaterial({
  uniforms:{image:{value:background.texture},depth:{value:background.depthTexture}},
  vertexShader:'varying vec2 coord;void main(){coord=uv;gl_Position=vec4(position.xy,0.,1.);}',
  fragmentShader:`uniform sampler2D image,depth;
   varying vec2 coord;
   void main(){
    gl_FragDepth=texture2D(depth,coord).r;
    gl_FragColor=texture2D(image,coord);
    #include <colorspace_fragment>
   }`
 }));
 screen.frustumCulled=false;screen.renderOrder=-5;scene.add(screen);
 let sunset=false,previous='',quality=Math.min(window.devicePixelRatio,1.6);
 function paint(){
  const key=[level,viewW,viewH,quality,...Object.values(cam).map(n=>n.toFixed(3))].join('/');
  if(previous!==key){
   previous=key;
   screen.visible=false;model.object.visible=true;actorsMesh.object.visible=false;
   background.setSize(canvas.width,canvas.height);
   renderer.setRenderTarget(background);renderer.render(scene,camera);renderer.setRenderTarget(null);
   screen.visible=true;model.object.visible=false;actorsMesh.object.visible=true
  }
  renderer.render(scene,camera)
 }
 const cam={...home},target={...home},crowd=new T.Group(),actors=new Map(),rooms=[];
 let lastTick,model,actorsMesh,level=-1,labels=true,expanded=false,following=false,selected='',eventKey='',lastFlow,info,packet,viewW=0,viewH=0,span=32,visible=false,raf=0,then=0,t=0,hover,queue=[],slow=0;
 const envelope=tag('✉','packet');envelope.tabIndex=-1;
 function tag(text,cls){
  const b=document.createElement('button');b.type='button';b.className=cls;b.textContent=text;b.hidden=true;tags.append(b);return b
 }
 function announce(title,body){
  bar.firstElementChild.textContent=title;bar.lastElementChild.textContent=body;bar.title=title+' · '+body
 }
 function message(){
  const p=actors.get(hover);
  if(p)return announce(p.d.name,p.d.task||'Disponible');
  if(info)return announce(info.title,info.body);
  announce('Explora','Arrastra para moverte · Pulsa una sala para entrar o un personaje para ver su actividad')
 }
 function focus(x,z,zoom=2.65){Object.assign(target,{x,z,zoom});following=false}
 function reset(){Object.assign(target,home);following=false}
 function clearPacket(){packet=null;envelope.hidden=true;queue=[]}
 function update(s){
  const {staff,patients,frame,units,zones}=s;
  const floorOf=k=>Math.floor(units.indexOf(k)/9)+1;
  const slot=k=>units.includes(k)?units.indexOf(k)%9:(zones[k]??6);
  
  const changed=level!==s.level, fresh=lastFlow!==frame?.flow;
  const movement=!fresh&&frame&&frame.tick>lastTick&&frame.tick<=lastTick+3;
  const scrub=frame&&lastTick!=null&&(frame.tick<lastTick||frame.tick-lastTick>3);
  lastTick=frame?.tick;
  lastFlow=frame?.flow;
  if(changed||fresh){
   clearPacket();info=null;hover=null;
   if(changed){
    level=s.level;model?.dispose();model=build(level);scene.add(model.object);renderer.shadowMap.needsUpdate=true;
    $('level3').textContent=floors[level]+' · '+['Hospital general','Especialidades','UCI y consultas'][level];
    rooms.splice(0).forEach(b=>b.remove());
    s.labels.forEach((text,i)=>{
     const b=tag(text,'room');rooms.push(b);
     b.onclick=()=>{const [x,z]=center(i);focus(x,z);if(!level&&i===8)$('pdesk').click()};
    });
   }
   if(fresh)reset();
  }
  const people=[],counts=Array(9).fill(0),addresses={};
  for(const a of staff){
   const work=frame?.rows.findLast(r=>r.actor===a.id);
   let place=a.id==='doctor'?'consultas':a.location;
   if(work&&['doctor','nurse','porter','welcome'].includes(a.id)&&work.location in zones)place=work.location;
   if(a.asked)place='direccion';
   const room=['records','auditor'].includes(a.id)&&!a.asked?7:slot(place);
   const f=floorOf(place);
   addresses[a.id]=addresses[a.name]={id:'a:'+a.id,name:a.name,level:f,room};
   if(f!==level)continue;
   people.push({id:'a:'+a.id,name:a.name,room,task:a.asked?'Consulta en tu despacho':a.task,busy:a.status!=='idle',art:a.art,asked:a.asked});
  }
  for(const p of patients)if(floorOf(p.location)===level)people.push({id:'p:'+p.journey_id,room:slot(p.location),pid:p.pid,name:p.name,task:p.current_stage,patient:true,art:p.art,focus:p.focus});
  const focusPerson=people.find(d=>d.focus);
  const old=selected;selected=focusPerson?.id;
  if(!s.follow)following=false;
  if(!focusPerson&&following){reset()}
  if(changed&&!following)reset();
  if(focusPerson&&s.follow&&target.zoom>1.18&&(old!==selected||following||changed))following=true;
  const keep=new Set(people.map(d=>d.id));let dirty=false;
  for(const [id,a] of actors)if(!keep.has(id)||fresh){
   dirty=true;a.tag.remove();crowd.remove(a.p);actors.delete(id)
  }
  for(const d of people){
   const [x,z]=center(d.room),k=counts[d.room]++;
   const slots=[[-.49,.18],[1.10,.32],[-1.93,1.42],[.01,1.58],[1.84,1.58],[-.07,-1.23],[1.05,-1.09],[-3.29,2.38]];
   const total=people.filter(person=>person.room===d.room).length;
   const scale=total<=2?1:total<=5?.85:total<=9?.73:.58;
   const dense=[[-.54,-.58],[.72,-.58],[-1.62,1.58],[.04,1.66],[1.68,1.58],[-.47,-1.89],[.72,-1.92],[-3.13,2.06],[2.59,2.24]];
   const [dx,dz]=(total>2?dense:slots)[k]||[(k-9)%9*.88-3.55,2.88+Math.floor((k-9)/9)*.78];
   const dest=vec(x+dx,0,z+dz);
   if(!d.patient && d.busy && k<2){
    dest.x+=k?-.09:.09;dest.z+=total>2?.16:.48;
   }
   let a=actors.get(d.id);
   if(!a){
    dirty=true;
    a=character(crowd,d);a.tag=tag('','actor');a.tag.dataset.p=d.id;
    a.tag.onmouseenter=()=>{hover=d.id;message()};a.tag.onmouseleave=()=>{hover=null;message()};
    
    a.p.position.copy(dest);a.path=[];actors.set(d.id,a);
    if(d.patient && (movement||(!frame&&!changed))){
     a.p.position.set(x,0,z+3.64);a.path=[dest]
    }
   }else if(scrub){a.p.position.copy(dest);a.path=[]}
   else if(!a.dest.equals(dest)){
    a.path=route(a.p.position,dest,a.d.room,d.room);
    a.velocity=a.path.reduce((sum,v,i)=>sum+v.distanceTo(i?a.path[i-1]:a.p.position),0)/1.52;
   }
   a.dest=dest;a.d=d;a.p.scale.setScalar(scale);
   a.tag.title=d.name+' · '+d.task;
   a.tag.textContent=(d.asked?'! ':d.busy?'● ':'')+d.name.split(' ').slice(0,/^Dr/.test(d.name)?2:1).join(' ');
   a.tag.className='actor'+(d.patient?' guest':'')+(d.focus?' chosen':'');
   a.ring.scale.setScalar(.0001);
   if(d.focus||d.busy||d.asked)a.ring.scale.set(1.82,1.82,.52);
   a.rate=frame?.speed||1
  }
  if(dirty||!actorsMesh){actorsMesh?.dispose();actorsMesh=batch(crowd,true);scene.add(actorsMesh.object)}
  const last=s.messages?.at(-1),key=frame?[frame.flow,frame.tick,frame.replay].join(':'):String(last?.id);
  if(eventKey!==key||changed){
   clearPacket();eventKey=key;info=null;
   const rows=frame?frame.rows.slice().sort((a,b)=>Number(b.eid===frame.selected)-Number(a.eid===frame.selected)):
    last?[{actor:last.sender,to:last.recipient,detail:last.body,stage:last.subject}]:[];
   for(const r of rows){
    const from=addresses[r.actor],to=addresses[r.to];
    if(!from||(from.level!==level&&to?.level!==level))continue;
    const title=from.name+(from.level!==level?' · '+floors[from.level]:'')+(to?' → '+to.name+(to.level!==level?' · '+floors[to.level]:''):'');
    const body=[r.hl7,r.stage,r.detail?.startsWith(r.stage)?r.detail.slice(r.stage.length).replace(/^[. ·]+/,''):r.detail].filter(Boolean).join(' · ');
    const entry={title,body,from,to};
    info??=entry;
    if(to&&to!==from)queue.push(entry)
   }
  }
  message();visible=true;wake()
 }
 function hide(){hover=null;visible=false;cancelAnimationFrame(raf);raf=0;then=0;expand(false)}
 function expand(on){
  expanded=on;$('planta').classList.toggle('wide3',on);tools.querySelector('[data-cam=expand]').textContent=on?'Reducir':'Ampliar';
  if(on)tools.scrollIntoView({block:'start'})
 }
 function zoom(factor){target.zoom=clamp(target.zoom*factor,.78,4.2);following=target.zoom>1.2&&!!selected&&!!document.querySelector('[data-floor=auto][aria-pressed=true]')}
 tools.onclick=e=>{
  switch(e.target.dataset.cam){
   case 'out':zoom(1/1.35);break;
   case 'in':zoom(1.35);break;
   case 'left':target.yaw-=Math.PI/8;break;
   case 'right':target.yaw+=Math.PI/8;break;
   case 'home':reset();break;
   case 'names':labels=!labels;e.target.setAttribute('aria-pressed',String(labels));break;
   case 'light':{
    sunset=!sunset;dusk(sunset);previous='';
    sky.color.set(sunset?0xc2b3f5:0xfff8ec);sky.intensity=sunset?1.24:1.78;
    sun.color.set(sunset?0xffad6a:0xffead0);sun.position.set(-11,sunset?10:24,10);
    sun.intensity=sunset?2.45:1.99;rim.color.set(sunset?0xf69993:0xfff5ec);
    renderer.shadowMap.needsUpdate=true;
    e.target.setAttribute('aria-pressed',String(sunset));e.target.textContent=sunset?'Luz de día':'Atardecer';break
   }
   case 'expand':expand(!expanded);break
  }
 };
 function pan(dx,dy){
  const c=Math.cos(cam.yaw),s=Math.sin(cam.yaw),scale=span/viewW;
  target.x=clamp(target.x-(dx*c+dy*s/Math.sin(cam.pitch))*scale,-14,14);
  target.z=clamp(target.z+(dx*s-dy*c/Math.sin(cam.pitch))*scale,-11,11);following=false
 }
 canvas.onkeydown=e=>{
  const delta={ArrowLeft:[60,0],ArrowRight:[-60,0],ArrowUp:[0,60],ArrowDown:[0,-60]}[e.key];
  if(delta)pan(...delta);else if(['+','=','-'].includes(e.key))zoom(e.key==='-'?.8:1.25);else if(e.key==='Escape')reset();else return;
  e.preventDefault()
 };
 window.addEventListener('click',e=>{
  if(!visible)return;
  if(e.target.closest('#gameTags .guest')||e.target.closest('[data-floor=auto]')){
   following=true;target.zoom=Math.max(target.zoom,1.84)
  }
  if(e.target.closest('#gameTags .actor:not(.guest)')){
   const a=actors.get(e.target.dataset.p);
   if(a)focus(...center(a.d.room),2.3)
  }
 },true);
 const touches=new Map();let moved=false;
 const distance=()=>{const [a,b]=touches.values();return b?Math.hypot(a.x-b.x,a.y-b.y):0};
 canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);touches.set(e.pointerId,{x:e.clientX,y:e.clientY});moved=touches.size>1};
 function hit(e){
  const rect=canvas.getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top;
  let choice=null,best=Infinity;
  for(const [key,a] of actors){
   const r=Math.hypot(x-a.sx,(y-a.sy)*.64);
   if(r<Math.max(14,.72*viewW/span)&&r<best){best=r;choice=key}
  }
  return choice
 }
 canvas.onpointermove=e=>{
  const a=touches.get(e.pointerId);
  if(!a){hover=hit(e);canvas.style.cursor=hover?'pointer':'grab';message();return}
  const dist=distance(),dx=e.clientX-a.x,dy=e.clientY-a.y;
  if(!moved&&Math.hypot(dx,dy)<4)return;moved=true;
  a.x=e.clientX;a.y=e.clientY;
  if(dist)zoom(distance()/dist);
  else if(e.buttons===2||e.shiftKey){target.yaw+=dx*.009;target.pitch=clamp(target.pitch+dy*.007,.44,1.3)}
  else pan(dx,dy)
 };
 canvas.onpointerleave=()=>{hover=null;message()};
 canvas.oncontextmenu=e=>e.preventDefault();
 canvas.onpointercancel=e=>touches.delete(e.pointerId);
 canvas.onpointerup=e=>{
  touches.delete(e.pointerId);
  if(!moved){
   const a=actors.get(hit(e));if(a){a.tag.click();return}
   const r=canvas.getBoundingClientRect(),ray=new T.Raycaster();
   ray.setFromCamera(new T.Vector2((e.clientX-r.left)/r.width*2-1,1-(e.clientY-r.top)/r.height*2),camera);
   const p=ray.ray.intersectPlane(new T.Plane(vec(0,1,0),0),vec(0,0,0));
   if(p&&Math.abs(p.x)<14.4&&Math.abs(p.z)<11.1)focus(...center(Math.round(p.x/9.6)+1+3*(Math.round(p.z/7.4)+1)))
  }
 };
 canvas.onwheel=e=>{if(e.ctrlKey||e.shiftKey||expanded){e.preventDefault();zoom(e.deltaY>0?.88:1.14)}};
 function animate(a,dt){
  const {body,head,arms,legs,p,d,path,phase}=a;
  const walking=path.length>0;
  let speed=Math.max(4,a.velocity||4)*Math.min(a.rate,3),budget=reduce.matches?1000:speed*dt;
  while(path.length&&budget>0){
   const next=path[0],dist=p.position.distanceTo(next);
   if(dist>.001)p.rotation.y=Math.atan2(next.x-p.position.x,next.z-p.position.z);
   if(dist>budget){p.position.lerp(next,budget/dist);break}
   p.position.copy(path.shift());budget-=dist
  }
  const time=reduce.matches?0:t,cycle=time*3+phase,stride=walking?Math.sin(time*16):0;
  if(!walking)p.rotation.y=cam.yaw+.21*Math.sin(cycle*.47)+(d.busy&&!d.patient?-.35:.04);
  body.position.y=walking?.066*Math.abs(stride):.024*Math.sin(cycle);
  head.rotation.x=(d.busy?.19:.035)+.06*Math.sin(cycle);
  head.rotation.z=.052*Math.sin(cycle*.5);
  for(let k=0;k<2;k++){
   const swing=(k?1:-1)*stride;
   legs[k].rotation.x=.64*swing;
   arms[k].rotation.x=walking?-.56*swing:d.busy?-.95+.34*Math.sin(cycle*3+k):-.13+.08*Math.sin(cycle+k);
   arms[k].rotation.z=(k?1:-1)*(d.asked&&k?2.45+.32*Math.sin(cycle*2):.14)
  }
 }
 // Actors receive the same click event as their illustrated counterparts.
 const point=vec(0,0,0);
 function project(x,y,z){point.set(x,y,z).project(camera);return [(1+point.x)*viewW/2,(1-point.y)*viewH/2]}
 const used=[];
 function show(b,x,y,allow=true,force=false){
  const w=Math.min(viewW*.31,b.textContent.length*6.4+19);
  b.hidden=!allow||x<0||x>viewW||y<0||y>viewH||(!force&&used.some(r=>Math.abs(x-r[0])<(w+r[2])/2&&Math.abs(y-r[1])<23));
  if(!b.hidden){
   b.style.transform='translate('+Math.round(x)+'px,'+Math.round(y)+'px) translate(-50%,-50%)';used.push([x,y,w])
  }
 }
 function render(now){
  raf=0;if(!visible||!inView||document.hidden)return;
  wake();if(now-then<(reduce.matches?105:slow>8?46:32))return;
  if(then&&now-then>115)slow++;else slow=Math.max(0,slow-1);
  if(slow>=10&&quality>.86){quality=Math.max(.85,quality*.8);viewW=0;slow=0}
  const dt=Math.min(.24,(now-then)/1000);then=now;t+=dt;
  const w=host.clientWidth,h=host.clientHeight;if(!w||!h)return;
  if(viewW!==w||viewH!==h){
   viewW=w;viewH=h;renderer.setPixelRatio(quality);renderer.setSize(w,h,false)
  }
  for(const a of actors.values())animate(a,dt);
  actorsMesh.update();
  const tracked=actors.get(selected);
  if(following&&tracked){target.x=tracked.p.position.x;target.z=tracked.p.position.z}
  for(const k in cam)cam[k]+=(target[k]-cam[k])*(reduce.matches?1:1-Math.exp(-dt*9));
  const ax=Math.abs(Math.sin(cam.yaw)),az=Math.abs(Math.cos(cam.yaw)),sy=Math.sin(cam.pitch),cy=Math.cos(cam.pitch);
  span=Math.max(30*az+23*ax,((30*ax+23*az)*sy+4.9*cy)*w/h)/cam.zoom;
  camera.left=-span/2;camera.right=span/2;camera.top=span*h/w/2;camera.bottom=-camera.top;
  camera.position.set(cam.x+60*Math.sin(cam.yaw)*cy,1+60*sy,cam.z+60*Math.cos(cam.yaw)*cy);
  camera.lookAt(cam.x,1,cam.z);camera.updateProjectionMatrix();camera.updateMatrixWorld();
  used.length=0;
  const sorted=[...actors.values()].sort((a,b)=>Number(!!b.d.focus)-Number(!!a.d.focus));
  for(const a of sorted){
   const pos=a.p.position;[a.sx,a.sy]=project(pos.x,1.17*a.p.scale.x,pos.z);
   show(a.tag,...project(pos.x,3.09*a.p.scale.x,pos.z),labels&&(a.d.focus||a.d.busy||a.d.asked||cam.zoom>1.43||hover===a.d.id))
  }
  rooms.forEach((b,i)=>{const [x,z]=center(i);show(b,...project(x,3.13,z-2.6),labels&&(w>550||cam.zoom>1.48||tracked?.d.room===i))});
  if(!packet&&queue.length){packet=queue.shift();packet.start=t;info=packet;message()}
  if(packet){
   const f=clamp((t-packet.start)/1.08,0,1);
   const uv=endpoint=>{const a=actors.get(endpoint.id);return a?[a.sx,a.sy-1.6*w/span]:[w-48,32]};
   const [x,y]=uv(packet.from),[u,v]=uv(packet.to);
   envelope.textContent=packet.to.level!==level?'✉ '+floors[packet.to.level]:'✉';
   show(envelope,x+(u-x)*f,y+(v-y)*f-54*Math.sin(Math.PI*f),!reduce.matches&&f<1,true);
   if(f>=1)packet=null
  }
  paint()
 }
 let inView=true;
 function wake(){if(!raf&&visible&&inView&&!document.hidden)raf=requestAnimationFrame(render)}
 new IntersectionObserver(([entry])=>{inView=entry.isIntersecting;wake()}).observe(host);
 document.addEventListener('visibilitychange',wake);
 canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();hide();lost()});
 canvas.addEventListener('webglcontextrestored',()=>{previous="";renderer.shadowMap.needsUpdate=true});
 return {update,hide};
}
