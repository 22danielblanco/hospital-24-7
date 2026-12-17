import * as T from './three.js';
export const center=i=>[(i%3-1)*9.6,(Math.floor(i/3)-1)*7.4];
const pi=Math.PI, cream=0xfff4db, wood=0xb36a40,oak=0xe6a765,pine=0x346763,ink=0x253d49,rose=0xf27666, gold=0xffbc47;
const geometries={box:new T.BoxGeometry(),soft:new T.RoundedBoxGeometry(1,1,1,1,.115),ball:new T.SphereGeometry(.5,10,7),disc:new T.CylinderGeometry(.5,.5,1,12),pot:new T.CylinderGeometry(.5,.35,1,12),ring:new T.TorusGeometry(.41,.09,8,24),shadow:new T.PlaneGeometry()};
const surface=new T.MeshLambertMaterial();
const tex=document.createElement('canvas');tex.width=tex.height=64;
const ctx=tex.getContext('2d'),g=ctx.createRadialGradient(32,32,1,32,32,32);
g.addColorStop(0,'#50251ac9');g.addColorStop(.58,'#542a205e');g.addColorStop(1,'#68351400');ctx.fillStyle=g;ctx.fillRect(0,0,64,64);
const aura=document.createElement('canvas');aura.width=aura.height=64;
const ac=aura.getContext('2d'),glow=ac.createRadialGradient(32,32,1,32,32,32);
glow.addColorStop(0,'#fff6bb');glow.addColorStop(.24,'#ffb541ab');glow.addColorStop(1,'#ff821000');ac.fillStyle=glow;ac.fillRect(0,0,64,64);
const shine=new T.MeshBasicMaterial({map:new T.CanvasTexture(aura),transparent:true,opacity:.08,depthWrite:false});
export function dusk(on){shine.opacity=on?.54:.055}
geometries.glow=geometries.shadow;
const shade=new T.MeshBasicMaterial({map:new T.CanvasTexture(tex),transparent:true,opacity:.65,depthWrite:false});
// Keep the articulated transform hierarchy on the CPU. One draw call per primitive.
export function batch(root,dynamic=false){
 root.updateMatrixWorld(true);
 const groups={},object=new T.Group();
 root.traverse(n=>{if(n.form)(groups[n.form]??=[]).push(n)});
 const refresh=[];
 for(const [key,items] of Object.entries(groups)){
  const shadow=key==='shadow'||key==='glow',mesh=new T.InstancedMesh(geometries[key],key==='glow'?shine:shadow?shade:surface,items.length);
  object.add(mesh);
  mesh.castShadow=!shadow&&!dynamic;mesh.receiveShadow=!shadow;
  mesh.frustumCulled=!dynamic;
  if(dynamic)mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
  items.forEach((v,i)=>mesh.setColorAt(i,new T.Color(v.tint)));
  refresh.push(()=>{items.forEach((v,i)=>mesh.setMatrixAt(i,v.matrixWorld));mesh.instanceMatrix.needsUpdate=true});
 }
 const update=()=>{root.updateMatrixWorld(true);refresh.forEach(fn=>fn())};
 update();
 return {object,update,dispose(){object.removeFromParent();object.children.forEach(m=>m.dispose())}};
}
export function node(parent,x=0,y=0,z=0){
 const n=new T.Object3D();n.position.set(x,y,z);parent.add(n);return n;
}
function part(p,form,x,y,z,w,h,d,c,rx=0,ry=0,rz=0){
 const n=node(p,x,y,z);n.form=form;n.tint=c;n.scale.set(w,h,d);n.rotation.set(rx,ry,rz);return n;
}
const box=(p,...v)=>part(p,'box',...v),soft=(p,...v)=>part(p,'soft',...v),ball=(p,...v)=>part(p,'ball',...v),cyl=(p,...v)=>part(p,'disc',...v);
const shadow=(p,x,z,w,d,y=.026)=>part(p,'shadow',x,y,z,w,d,1,0xffffff,-pi/2);
function plus(p,x,y,z,size,c){
 soft(p,x,y,z,size,.31*size,.08,c);soft(p,x,y,z,.31*size,size,.09,c)
}
function plant(p,x,z,s=1,y=0){
 const a=node(p,x,y,z);a.scale.setScalar(s);
 shadow(a,0,0,1.3,1);part(a,'pot',0,.32,0,.7,.64,.7,0xd9754d);
 cyl(a,0,.6,0,.76,.14,.76,0xffad74);cyl(a,0,.68,0,.61,.04,.61,wood);
 for(let i=0;i<8;i++){
  const n=node(a);n.rotation.y=i*2.39;
  ball(n,.27,.91+i*.073,0,.32,.88,.25,[0x298668,0x81b44f,0x4ca369][i%3],0,0,-1.12+i*.11)
 }
}
function bed(a,x,z,c){
 const n=node(a,x,0,z);
 shadow(n,0,0,2.9,4.2);
 for(const u of [-.74,.74])for(const v of [-1.22,1.22])cyl(n,u,.26,v,.16,.51,.16,pine);
 soft(n,0,.52,0,1.86,.24,3.35,wood);soft(n,0,.78,0,1.86,.37,3.25,cream);
 soft(n,0,.96,.46,1.93,.28,2.18,c);soft(n,0,1.11,-.52,1.94,.09,.28,0xfff8ec);
 soft(n,0,1.06,-1.13,1.41,.29,.69,0xffffff);soft(n,0,.92,-1.67,1.98,1.32,.16,oak);
 soft(n,0,.75,1.65,1.98,.86,.14,oak);plus(n,0,.81,1.735,.49,cream);
 cyl(n,1.14,1.18,-.99,.062,2.32,.062,ink);box(n,1.14,2.33,-.99,.63,.055,.05,ink);
 soft(n,1.37,1.97,-.99,.36,.53,.2,0xe6ffff);box(n,1.37,1.88,-.88,.31,.16,.025,0x63c6c6)
}
function monitor(n,x,y,z){
 box(n,x,y+.27,z,.16,.51,.18,ink);soft(n,x,y+.64,z,1.12,.8,.16,ink);box(n,x,y+.64,z+.09,.97,.64,.025,0x225661);
 for(let i=0;i<5;i++)box(n,x-.36+i*.175,y+.64,z+.11,.19,.04,.035,0x86ffd1,0,0,[0,1,-1.25,.78,0][i])
}
function desk(p,x,z,c,cross=false){
 const n=node(p,x,0,z);shadow(n,0,0,3.45,2);
 soft(n,0,.52,0,2.74,1.02,1.12,c);soft(n,0,1.08,0,2.93,.16,1.28,oak);
 for(let i=-5;i<=5;i++)box(n,i*.228,.51,.568,.036,.89,.036,cream);
 if(cross){cyl(n,0,.57,.61,.86,.08,.86,cream,pi/2);plus(n,0,.57,.68,.59,rose)}
 monitor(n,-.57,1.15,-.14);soft(n,-.52,1.2,.37,1,.08,.32,cream);
 cyl(n,.8,1.32,.23,.27,.32,.27,rose);cyl(n,.8,1.49,.23,.22,.02,.22,wood);
 plant(n,1,-.28,.48,1.17);
}
function cabinet(p,x,z,c,med){
 const n=node(p,x,0,z);shadow(n,0,0,2.5,1.9);
 soft(n,0,1.25,0,1.94,2.46,.75,wood);
 for(let j=0;j<3;j++){
  const y=.53+j*.78;
  box(n,0,y,.4,1.81,.69,.1,0x855338);box(n,0,y-.34,.48,1.94,.11,.44,oak);
  for(let k=0;k<6;k++){
   const h=.29+((k+2*j)%3)*.095,cl=[cream,c,pine,gold,rose,0x7f9bbb][(k+j)%6];
   if(med){cyl(n,-.73+k*.29,y-.27+h/2,.53,.23,h,.23,cream);cyl(n,-.73+k*.29,y-.26+h,.53,.225,.1,.225,cl)}
   else box(n,-.73+k*.29,y-.27+h/2,.52,.245,h,.25,cl)
  }
 }
}
function seat(p,x,z,c){
 shadow(p,x,z,2.38,1.86);soft(p,x,.46,z,1.69,.75,1.18,c);soft(p,x,1,z-.47,1.72,.97,.43,c);
 soft(p,x,.84,z+.16,1.38,.29,.92,cream);
 for(const i of [-1,1])soft(p,x+i*.8,.79,z,.29,.67,1.25,c)
}
function windowFrame(p,c){
 const n=node(p,0,1.91,-2.61);
 box(n,0,0,0,3.34,1.98,.14,oak);box(n,0,0,.08,3.1,1.77,.08,0xabdef1);
 for(let k=0;k<6;k++)ball(n,-1.26+k*.49,-.62,.12,.6,.51+.16*(k%3),.09,[0x8cbe74,0xc0d670][k%2]);
 ball(n,.86,.39,.14,.55,.55,.08,0xffe994);
 for(let i=-1;i<=1;i++)box(n,i*1.52,0,.18,.1,1.82,.095,cream);
 box(n,0,.15,.19,3.1,.08,.1,cream);box(n,0,-.96,.21,3.59,.13,.47,cream);
 for(const sign of [-1,1])for(let i=0;i<3;i++)cyl(n,sign*(1.54-i*.13),.04,.26,.218,1.95-i*.11,.23,c,0,0,-sign*.12);
}
function light(n,x,y,z){
 cyl(n,x,y,z,.07,.82,.07,wood);part(n,'pot',x,y-.45,z,.73,.47,.73,gold,pi);ball(n,x,y-.66,z,.52,.29,.52,0xfffbd7)
}
function room(p,i,level){
 const [x,z]=center(i),n=node(p,x,0,z),j=9*level+i;
 const [paint,c]=[[0xffdcc0,0xe47752],[0xbce0d4,0x278c80],[0xc5dcea,0x568cb7],[0xffbfb0,0xe85950],[0xd3caec,0x9475ba],[0xd0e5a1,0x73a154],[0x9dcdd7,0x257788],[0xf5c1d2,0xc96485],[0xffdf96,0xc6853c]][(i+level*3)%9];
 box(n,0,-.085,0,8.52,.17,5.84,0xbd8459);
 const planks=[0xf1ba80,0xe7a76c,0xf2bb85,0xf8c891,0xedb276];
 for(let k=0;k<12;k++)for(let m=0;m<4;m++)box(n,(m-1.5)*2.12,.006,(k-5.5)*.484,2.11,.018,.475,planks[(k*7+m*m+i)%5]);
 box(n,0,1.52,-2.81,8.58,3.12,.31,paint);soft(n,0,3.1,-2.81,8.69,.19,.41,wood);
 box(n,0,.56,-2.61,8.55,1.09,.16,oak);box(n,0,1.11,-2.55,8.5,.1,.2,wood);
 for(const sign of [-1,1]){
  const side=sign*4.18;
  box(n,side,1.52,-2.23,.21,3.12,1.31,paint);box(n,side,3.1,-2.23,.32,.19,1.38,wood);
  box(n,side,.54,-.48,.21,1.08,2.3,paint);box(n,side,1.09,-.48,.3,.13,2.34,oak);
  box(n,side,1.55,-1.6,.24,3.16,.19,oak);
 }
 if([4,6,10,12,18,19,22,25].includes(j)){
  // Diagnostic lightboxes and wall displays.
  soft(n,0,1.99,-2.52,3.62,1.89,.16,cream);
  box(n,0,1.99,-2.414,3.39,1.68,.06,ink);
  if([10,12,18,19].includes(j)){
   const waves=[0,0,.1,.12,-.22,.58,-.38,.05,0,.15,.13,0,0,0,0];
   waves.slice(1).forEach((v,k)=>{
    const delta=v-waves[k];box(n,-1.43+.22*k,1.98+v-delta/2,-2.37,Math.hypot(.22,delta)+.035,.059,.03,0x68f7be,0,0,Math.atan2(delta,.22))
   });
  }else{
   for(let k=0;k<4;k++){
    box(n,-.64,2.48-k*.3,-2.37,1.56,.092,.03,[0xf78e72,0x85e0d1,cream,gold][k]);
    box(n,.48+k*.27,1.56+k*.12,-2.37,.17,.4+k*.24,.03,0x83dbc7)
   }
  }
 }else windowFrame(n,c);
 // Analog clock, framed cross and warm pendant lights.
 cyl(n,-2.72,2.26,-2.51,.94,.13,.94,wood,pi/2);cyl(n,-2.72,2.26,-2.425,.81,.07,.81,cream,pi/2);
 box(n,-2.72,2.4,-2.374,.055,.29,.04,ink);box(n,-2.61,2.2,-2.374,.27,.05,.04,ink,0,0,-.51);
 soft(n,2.78,2.19,-2.55,1.29,1.34,.16,cream);plus(n,2.78,2.19,-2.42,.89,c);
 if(j%3!==1)light(n,-1.91,3.05,-1.46);
 else {
  for(const k of [-1,1]){
   box(n,2*k,2.47,-2.48,.14,.72,.19,wood);
   ball(n,2*k,2.53,-2.23,.47,.59,.47,0xfff5aa)
  }
 }
 if(j%2===0){
  for(let k=0;k<7;k++)ball(n,3.91+Math.sin(k*2)*.15,3.19-k*.19,-1.33,.36,.33,.32,k%2?0x5ca548:0x91c744);
 }
 for(const sign of [-1,1]){
  part(n,'glow',sign*2.02,2.35,-1.46,3.8,3.5,1,0xffffff,-.73);
  part(n,'glow',sign*1.95,.078,-.23,5.2,5.22,1,0xffcf76,-pi/2)
 }
 // Round woven rug with contrasting border.
 cyl(n,0,.035,.8,3.83,.028,2.96,cream);cyl(n,0,.054,.8,3.61,.022,2.76,c);
 const medical=[2,3,12,13,14,16,18,19,20,21,23].includes(j);
 if(medical){
  bed(n,-2.59,.2,c);
  if([12,18,21].includes(j)){
   cyl(n,-2.63,2.74,.39,.08,1.48,.08,ink);
   cyl(n,-2.63,2.52,.39,1.11,.26,1.11,pine,.55);
   for(let a=-1;a<=1;a++)ball(n,-2.63+a*.29,2.38,.55,.25,.19,.22,cream)
  }
 }else if(j===15||j===11){
  soft(n,-2.5,.51,0,2.35,.96,1.35,pine);part(n,'ring',-2.5,1.52,-.17,2.75,2.75,4,cream);part(n,'ring',-2.5,1.52,.14,2.21,2.21,2,c);
  soft(n,-2.5,1,1,1.1,.17,2.39,cream)
 }else if(j===4||j===22||j===5||j===6){
  cabinet(n,-2.91,-2.04,c,j!==6);soft(n,-2.72,.6,.23,2.34,1.16,1.08,cream);
  box(n,-2.72,1.23,.23,2.51,.15,1.23,oak);
  for(let k=0;k<5;k++){cyl(n,-3.53+k*.36,1.55,.29,.2,.52,.2,k%2?rose:c);cyl(n,-3.53+k*.36,1.85,.29,.22,.12,.22,cream)}
 }else if(j===17){
  for(const z of [-.41,.67]){
   for(const x of [-3.6,-1.71])cyl(n,x,.63,z,.11,1.21,.11,ink);
   box(n,-2.66,1.25,z,2.12,.12,.12,wood)
  }
  ball(n,-3,.59,1.68,1.1,1.1,1.1,rose)
 }else {
  desk(n,-2.44,-.06,j===8?wood:c,j===0||j===9);
  if(j===8||j===7)cabinet(n,-2.99,-2.02,c,false);
 }
 if([4,5,6,8,13,22,23].includes(j))cabinet(n,2.97,-2.02,c,j===5||j===23);
 else if([2,10,12,15,18,20,21,24,25].includes(j))desk(n,2.47,-1.05,c);
 else seat(n,2.72,-1.1,c);
 plant(n,3.45,1.45,.95);plant(n,-.96,-1.9,.75);
 if([6,10,11,18,19,20,22].includes(j)){
  cyl(n,.52,.46,-1.54,.08,1,.08,ink);monitor(n,.52,.47,-1.54)
 }
 if([1,7,9,16,24,26].includes(j)){
  // Cushions and a low table.
  soft(n,2.34,1.24,-1.23,.54,.56,.27,rose,-.16,.19,.3);
  cyl(n,2.63,.37,.31,.16,.72,.16,wood);cyl(n,2.63,.74,.31,1.05,.12,1.05,oak);
  soft(n,2.64,.85,.39,.61,.082,.39,pine,0,.38)
 }
 if(j===8){
  // A director's reading nook.
  cyl(n,2.55,1.3,-.4,.09,2.61,.09,wood);
  part(n,'pot',2.55,2.53,-.4,1.03,.76,1.03,0xffc362,pi);
  ball(n,2.55,2.14,-.4,.52,.32,.52,cream)
 }
 if(j===4||j===22){
  const m=node(n,-2.35,1.29,.17);
  soft(m,0,.08,0,.63,.14,.48,ink);box(m,0,.41,0,.12,.61,.12,ink);
  cyl(m,.15,.75,0,.22,.79,.22,cream,0,0,-.52);
  cyl(m,.33,1.06,0,.24,.14,.24,ink,0,0,-.52)
 }
 if(j===0||j===3||j===8||j===16){
  cyl(n,2.84,.39,.46,.17,.79,.17,wood);cyl(n,2.84,.81,.46,1,.13,1,oak);
  plant(n,2.84,.46,.52,.88)
 }
}
export function build(level){
 const p=new T.Group();
 box(p,0,-1.34,0,240,.3,240,0xa4cd87);
 soft(p,0,-.84,0,28.86,.88,21.88,0x85482e);
 soft(p,0,-.42,0,28.95,.31,21.93,oak);
 box(p,0,-.188,0,28.63,.32,21.61,0xfce2b0);
 for(let i=0;i<9;i++)room(p,i,level);
 for(const sign of [-1,1]){
  for(let m=-11;m<=11;m++)box(p,m*1.22,-.01,sign*3.7,1.19,.042,1.31,m%2?0xf9dcad:0xffe6be);
  for(let m=-8;m<=8;m++)box(p,sign*4.8,-.012,m*1.22,.96,.04,1.18,m%2?0xf9dcad:0xffe6be);
  for(let i=0;i<9;i++)soft(p,sign*15.3,-1.11,(i-4)*2.12,1.49,.16,1.92,0xffe2bd);
  for(let i=-6;i<7;i++){
   const x=sign*(17.24+Math.sin(i*84)*.54),z=i*2.99;
   tree(p,x,z,1.23+.46*Math.cos(i*107),i);
  }
  for(let i=-5;i<=5;i++){
   const x=i*3.18,z=sign*(13.9+Math.cos(i)*.78);
   if(sign<0||Math.abs(i)>1)tree(p,x,z,sign>0?.58:1.55,i+1)
  }
  for(let i=-5;i<=5;i++)soft(p,i*2.4,-1.15,sign*11.83,2.29,.21,1.49,0xead6ad)
 }
 // Front garden and pathway lanterns.
 for(const sign of [-1,1]){
  for(let i=0;i<3;i++){
   const x=(3.33+i*4.77)*sign;
   cyl(p,x,-.03,11.67,.128,2.29,.128,pine);
   cyl(p,x,1.06,11.67,.52,.153,.52,pine);
   ball(p,x,1.41,11.67,.645,.77,.645,0xffedb5);
   cyl(p,x,1.79,11.67,.45,.12,.45,pine);
   part(p,'glow',x,1.51,11.98,2.78,2.78,1,0xffffff,-.73)
  }
 }
 for(let i=0;i<4;i++)soft(p,0,-.19-i*.27,11.02+i*.48,4.62+i*.32,.31,.54,cream);
 for(let k=0;k<8;k++)soft(p,0,-1.13,13.55+k*1.46,4.65,.18,1.38,0xffe4be);
 for(let i=-11;i<12;i++){
  if(Math.abs(i)<3)continue;
  const x=i*1.17;
  ball(p,x,-.89,11.06,1.56,1.36,1.15,i%2?0x609755:0x78b55c);
  for(let j=0;j<3;j++)ball(p,x-.31+j*.29,-.37+(j%2)*.14,11.38,.25,.24,.25,[cream,gold,rose][(Math.abs(i)+j)%3])
 }
 return batch(p)
}
function tree(p,x,z,s,i){
 const n=node(p,x,-1.18,z);n.scale.setScalar(s);
 shadow(n,0,0,3.8,3.5);
 cyl(n,0,.92,0,.33,1.85,.33,wood);
 const c=i%4===0?[0xfa9287,0xffb5a1,0xffcab3]:i%3===0?[0x327258,0x559b63,0x7aae5c]:[0x629c47,0x8abc54,0xb6d565];
 for(let k=0;k<5;k++)ball(n,.54*Math.cos(k*2),1.52+k*.24,.54*Math.sin(k*2),1.68,1.82,1.68,c[Math.floor(k/2)]);
 ball(n,0,2.71,0,1.69,1.82,1.65,c[2])
}
export function character(root,d){
 const seed=d.art||0,variant=d.patient?[...(d.pid||d.name)].reduce((a,c)=>a+c.charCodeAt(0),0):seed,p=node(root),body=node(p),head=node(body,0,1.53,0),arms=[],legs=[];
 const skin=[0xffcea0,0xbb744d,0xffc595,0xf3b080,0x905637,0xe89d70][variant%6];
 const hair=seed===11?0xc2b5ae:[0x502e24,0x322323,0x71351b,0x2d2526,0x392524,0xae5024,0x6a3823][variant%7];
 const female=[0,1,3,6,10,11,12,15,16,18,19,21,23,25,27,28,30,31,33].includes(seed);
 const color=d.patient?[0xd97639,0xb85383,0x9463aa,0xdb524d,0x75844d][variant%5]:[0x288e83,0x447cb8,0x1d8d9a,0xd36566,0x655998,0x2e7967][seed%6];
 const coat=!d.patient&&![0,2,6,7,8,12,13,14,15,19,20,21,24,25].includes(seed);
 shadow(p,0,.04,1.96,1.34,.097);shadow(p,.16,-.19,1.97,1.29,.095);
 part(body,'pot',0,.758,0,.78,.71,.64,coat?0xfffcf4:color,pi);
 soft(body,0,.897,.324,.25,.49,.038,color);
 ball(body,0,1.08,0,.44,.28,.46,skin);
 for(const s of [-1,1]){
  let leg=node(p,s*.194,.51,0);legs.push(leg);
  cyl(leg,0,-.219,0,.279,.43,.27,d.patient?0x435075:ink);
  soft(leg,0,-.368,.069,.334,.21,.478,d.patient?wood:cream);
  let arm=node(body,s*.363,1.005,0);arms.push(arm);
  cyl(arm,0,-.193,0,.25,.4,.25,coat?cream:color);
  ball(arm,0,-.41,0,.256,.269,.261,skin);
  ball(head,s*.535,-.03,0,.221,.257,.231,skin)
 }
 ball(head,0,0,0,1.19,1.14,1.056,skin);
 ball(head,0,.161,-.105,1.28,1.17,1.12,hair);
 for(const s of [-1,1]){
  ball(head,.216*s,.008,.481,.106,.157,.068,0x301f24);
  ball(head,.216*s-.015,.046,.514,.037,.048,.022,0xffffff);
  ball(head,.332*s,-.109,.408,.152,.073,.043,0xf28269);
  ball(head,.486*s,.162,.183,.199,.48,.37,hair,0,0,s*.14);
  if(female)ball(head,s*.451,-.21,-.2,.39,.91,.56,hair);
  if([1,6,7,8,11,13,17,26,29].includes(seed))part(head,'ring',s*.216,.009,.537,.402,.36,.25,ink);
 }
 if([1,6,7,8,11,13,17,26,29].includes(seed))box(head,0,.007,.543,.14,.037,.036,ink);
 ball(head,0,-.177,.49,.123,.048,.039,0x954236);
 for(let k=0;k<4;k++)ball(head,-.391+k*.232,.389+.06*Math.sin(k*2+seed),.301,.402,.36,.395,hair,0,0,-.33);
 if(female&&seed%3!==0)ball(head,.25,.631,-.23,.57,.53,.56,hair);
 if([2,19,20,21,25].includes(seed)){
  ball(head,0,.489,-.015,1.35,.67,1.16,color);soft(head,0,.485,.548,.425,.354,.08,cream);plus(head,0,.485,.611,.247,rose)
 }
 if(!d.patient){
  soft(body,.215,.806,.322,.195,.214,.065,gold);box(body,.215,.792,.361,.151,.093,.017,cream);
  if(coat)part(body,'ring',-.066,.969,.339,.396,.529,.21,ink);
  else soft(arms[0],.11,-.347,.148,.39,.48,.072,pine,.12)
 }
 const ring=part(p,'ring',0,.102,0,1.83,1.83,.48,gold,pi/2);
 return {p,body,head,arms,legs,ring,phase:seed*1.7};
}
