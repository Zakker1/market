/* Live 3D background of the home hero: goods drift at the edges, ribbons carry the қошқар мүйіз ornament.
   Seamless 20 s loop. Loaded only on the home page when SAUDA_HERO_3D is on; if WebGL is missing or fails,
   the old CSS background stays. With prefers-reduced-motion it drifts at a third of the speed. Sleeps when the hero is
   off screen or the tab is hidden, and uses a lighter mode on phones and weak devices. */
import * as T from "/static/vendor/three/three.module.min.js";
import { GLTFLoader } from "/static/vendor/three/addons/loaders/GLTFLoader.js";

const hero = document.querySelector("[data-hero3d]");
const host = hero && hero.querySelector(".hero__bg");
/* Real textured goods (CC0 / CC-BY models from Poly Haven and Khronos, compressed to ~5.7 MB in
   static/models/hero, credits in static/models/hero/CREDITS.txt). Each one falls back to its simple drawn
   stand-in when it fails to load; phones and weak devices never download them and keep the drawn goods. */
const REAL = { camera_01: "phone", materialsvariantsshoe: "tshirt", classic_laptop: "laptop", boombox: "headphones",
  gamepad: "gamepad", digital_wrist_watch: "phone", sheenchair: "chair", vintage_electric_kettle: "kettle",
  gaming_console: "laptop", ukulele_01: "bicycle", glamvelvetsofa: "chair", binoculars: "headphones" };
const GLB = {};
const liteDevice = () => innerWidth < 820 || (navigator.hardwareConcurrency || 8) <= 4 || (navigator.deviceMemory || 8) <= 4;
function loadReal() {
  if (liteDevice()) return Promise.resolve();
  const L = new GLTFLoader();
  const one = (id) => L.loadAsync(`/static/models/hero/${id}.glb?v=1`).then((g) => { GLB[id] = g.scene; }, () => {});
  const timeout = new Promise((ok) => setTimeout(ok, 12000)); // a stuck download must not hold the scene back
  return Promise.race([Promise.all(Object.keys(REAL).map(one)), timeout]);
}
if (host) {
  loadReal().then(() => { try { start(); } catch (e) { console.warn("hero3d off:", e); } });
}

function start() {
const V = (x, y, z) => new T.Vector3(x, y, z), LOOP = 20, TAU = Math.PI * 2;
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const lite = liteDevice();
const cv = document.createElement("canvas");
cv.className = "hero__gl";
cv.setAttribute("aria-hidden", "true");
const R = new T.WebGLRenderer({ canvas: cv, antialias: !lite, alpha: true, powerPreference: "low-power" });
host.appendChild(cv);
R.setClearColor(0, 0); R.outputColorSpace = T.SRGBColorSpace; R.toneMapping = T.ACESFilmicToneMapping;
R.toneMappingExposure = Object.keys(GLB).length ? 1.2 : 1.05;
R.shadowMap.enabled = !lite; R.shadowMap.type = T.VSMShadowMap;
R.shadowMap.autoUpdate = false; // the shadow pass is redrawn on a schedule the quality governor sets (see loop)
/* The goods drift slowly, so 30 frames a second look almost the same as 60 and cost half; the full rate comes back
   while the pointer moves over the hero, because the camera follows it. Above 1.25 pixels per CSS pixel the scene
   gets much heavier and barely sharper. */
const CALM_FPS = 30, LIVELY_MS = 1500;
/* quality the governor can lower step by step on a slow GPU: pixel ratio, shadow refresh, frame rate */
let dprCap = Math.min(devicePixelRatio || 1, lite ? 1 : 1.25), fpsCap = lite ? 30 : 60, shadowEvery = 2;
const S = new T.Scene(), cam = new T.PerspectiveCamera(30, 1, .1, 100); cam.position.set(0, 0, 14);

/* environment for soft reflections */
{const pm=new T.PMREMGenerator(R),es=new T.Scene();
 es.add(new T.Mesh(new T.SphereGeometry(10,32,16),new T.ShaderMaterial({side:T.BackSide,vertexShader:'varying vec3 p;void main(){p=normalize(position);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'varying vec3 p;void main(){vec3 a=vec3(.93,.95,1.),b=vec3(.72,.68,.95),c=vec3(.62,.75,1.);vec3 col=mix(mix(c,b,p.x*.5+.5),a,smoothstep(-.2,.9,p.y));gl_FragColor=vec4(col,1.);}'})));
 for(const [x,y,z,w,h] of [[-4,5,4,5,3],[5,2,3,3,4],[0,-6,2,8,1]]){const m=new T.Mesh(new T.PlaneGeometry(w,h),new T.MeshBasicMaterial({color:new T.Color(3,3,3.2),side:T.DoubleSide}));m.position.set(x,y,z);m.lookAt(0,0,0);es.add(m)}
 S.environment=pm.fromScene(es,.03).texture;pm.dispose();}
const hemi=new T.HemisphereLight(0xffffff,0x16264d,.7);S.add(hemi);
const sun=new T.DirectionalLight(0xffffff,2.1);sun.position.set(-1.6,2.6,14);
if(!lite){sun.castShadow=true;sun.shadow.mapSize.set(1024,1024);Object.assign(sun.shadow.camera,{left:-10,right:10,top:7,bottom:-7,near:1,far:30});sun.shadow.radius=10;sun.shadow.blurSamples=16;sun.shadow.bias=-.0005}
S.add(sun);
const shMat=new T.ShadowMaterial({opacity:.22});const back=new T.Mesh(new T.PlaneGeometry(80,50),shMat);back.position.z=-1;back.receiveShadow=true;S.add(back);

/* textures */
function screenTex(){const c=document.createElement('canvas');c.width=256;c.height=512;const g=c.getContext('2d');const l=g.createLinearGradient(0,0,256,512);l.addColorStop(0,'#8ee9ff');l.addColorStop(.55,'#00c2e0');l.addColorStop(1,'#ffc83d');g.fillStyle=l;g.fillRect(0,0,256,512);
 for(const [x,y,r,col] of [[60,120,140,'rgba(255,255,255,.55)'],[210,400,160,'rgba(150,180,255,.6)']]){const rg=g.createRadialGradient(x,y,0,x,y,r);rg.addColorStop(0,col);rg.addColorStop(1,'rgba(255,255,255,0)');g.fillStyle=rg;g.fillRect(0,0,256,512)}
 g.fillStyle='rgba(255,255,255,.55)';for(let i=0;i<3;i++){g.beginPath();g.roundRect(28,250+i*62,200,46,14);g.fill()}
 const t=new T.CanvasTexture(c);t.colorSpace=T.SRGBColorSpace;return t}
function hornPair(g,s){ // қошқар мүйіз: stem with two outward-curling ram horns, plus small base curls
 g.beginPath();g.moveTo(0,.5*s);g.lineTo(0,.05*s);
 for(const k of [1,-1]){g.moveTo(0,.05*s);g.bezierCurveTo(0,-.38*s,k*.58*s,-.48*s,k*.58*s,-.05*s);g.bezierCurveTo(k*.58*s,.3*s,k*.22*s,.3*s,k*.22*s,.04*s);g.bezierCurveTo(k*.22*s,-.13*s,k*.42*s,-.13*s,k*.41*s,.02*s);
  g.moveTo(0,.36*s);g.bezierCurveTo(k*.1*s,.26*s,k*.34*s,.27*s,k*.33*s,.44*s);g.bezierCurveTo(k*.32*s,.53*s,k*.2*s,.53*s,k*.2*s,.45*s)}
 g.stroke()}
function ornTex(){const c=document.createElement('canvas');c.width=1024;c.height=256;const g=c.getContext('2d');
 const l=g.createLinearGradient(0,0,0,256);l.addColorStop(0,'rgba(255,255,255,.34)');l.addColorStop(.5,'rgba(255,255,255,.12)');l.addColorStop(1,'rgba(255,255,255,.34)');g.fillStyle=l;g.fillRect(0,0,1024,256);
 g.strokeStyle='rgba(255,255,255,.95)';g.lineCap='round';g.lineJoin='round';
 g.lineWidth=4;for(const y of [20,236]){g.beginPath();g.moveTo(0,y);g.lineTo(1024,y);g.stroke()}
 g.lineWidth=11;
 for(const [x,f] of [[256,1],[768,-1]]){g.save();g.translate(x,128);g.scale(1,f);hornPair(g,170);g.restore()}
 g.fillStyle='rgba(255,255,255,.9)';for(const x of [0,512,1024]){g.beginPath();g.moveTo(x,96);g.lineTo(x+22,128);g.lineTo(x,160);g.lineTo(x-22,128);g.closePath();g.fill()}
 const t=new T.CanvasTexture(c);t.wrapS=T.RepeatWrapping;t.colorSpace=T.SRGBColorSpace;t.anisotropy=8;return t}
const SCR=screenTex(),ORN=ornTex();

/* rim lights from behind: pastel blue on the left, lavender on the right, so goods glow on the dark hero */
for(const [x,c,i] of [[-9,0x00c2e0,2.6],[9,0xffc83d,1.8]]){const l=new T.DirectionalLight(c,i);l.position.set(x,3,-6);S.add(l)}
const fill=new T.PointLight(0xffe7b0,10,18,2);fill.position.set(0,-5,6);S.add(fill); // warm hint of the Sauda yellow

/* dust: soft points drifting up along the side bands, seamless over the loop */
function dotTex(){const c=document.createElement('canvas');c.width=c.height=64;const g=c.getContext('2d');const r=g.createRadialGradient(32,32,0,32,32,32);
 r.addColorStop(0,'rgba(255,255,255,1)');r.addColorStop(.35,'rgba(255,255,255,.45)');r.addColorStop(1,'rgba(255,255,255,0)');g.fillStyle=r;g.fillRect(0,0,64,64);return new T.CanvasTexture(c)}
const HALO=dotTex(),haloCol=[new T.Color(0x22d3ee),new T.Color(0xffc83d)];
const DUST=lite?70:200,dust=[];
for(let i=0;i<DUST;i++){const side=i%2?1:-1;dust.push({nx:side*(.55+Math.random()*.45),ny:Math.random()*2-1,z:-1+Math.random()*4,k:1+Math.floor(Math.random()*2),p:Math.random()*TAU})}
const dGeo=new T.BufferGeometry();dGeo.setAttribute('position',new T.Float32BufferAttribute(new Float32Array(DUST*3),3));
const dCol=new Float32Array(DUST*3);dust.forEach((d,i)=>{const c=new T.Color(i%3?0x8ee9ff:0xffd56b);dCol.set([c.r,c.g,c.b],i*3)});
dGeo.setAttribute('color',new T.Float32BufferAttribute(dCol,3));
const dMat=new T.PointsMaterial({size:.17,map:dotTex(),vertexColors:true,transparent:true,opacity:.85,depthWrite:false,blending:T.AdditiveBlending,sizeAttenuation:true});
const dPts=new T.Points(dGeo,dMat);S.add(dPts);
function drift(t){const pos=dGeo.attributes.position,u=t/LOOP;
 dust.forEach((d,i)=>{const [hw,hh]=halfAt(d.z);let nx=d.nx,ny=((d.ny+1+2*d.k*u)%2)-1;if(portrait){const q=nx;nx=ny;ny=q>0?.55+(q-.55)*.6:-.55+(q+.55)*.6}
  pos.setXYZ(i,nx*hw+.15*Math.sin(TAU*u+d.p),ny*hh,d.z)});
 pos.needsUpdate=true;dMat.opacity=.85;dMat.size=.17*(1+.18*Math.sin(TAU*u*4))}

/* geometry helpers */
function rr(w,h,r){const s=new T.Shape(),x=-w/2,y=-h/2;s.moveTo(x+r,y);s.lineTo(x+w-r,y);s.quadraticCurveTo(x+w,y,x+w,y+r);s.lineTo(x+w,y+h-r);s.quadraticCurveTo(x+w,y+h,x+w-r,y+h);s.lineTo(x+r,y+h);s.quadraticCurveTo(x,y+h,x,y+h-r);s.lineTo(x,y+r);s.quadraticCurveTo(x,y,x+r,y);return s}
function rbox(w,h,d,r){const b=Math.min(d*.45,r*.7,.07);const g=new T.ExtrudeGeometry(rr(w-2*b,h-2*b,Math.max(r-b,.004)),{depth:Math.max(d-2*b,.002),bevelEnabled:true,bevelThickness:b,bevelSize:b,bevelSegments:5,curveSegments:12});g.center();return g}
const mat=(c,o={})=>new T.MeshPhysicalMaterial(Object.assign({color:c,roughness:.32,metalness:0,clearcoat:.7,clearcoatRoughness:.18,envMapIntensity:1.25,iridescence:.15},o));
function M(g,m,p=[0,0,0],r=[0,0,0],sc){const x=new T.Mesh(g,m);x.position.set(...p);x.rotation.set(...r);if(sc)x.scale.set(...sc);x.castShadow=true;return x}
function tube(a,b,r,m){const d=b.clone().sub(a);const x=new T.Mesh(new T.CylinderGeometry(r,r,d.length(),14),m);x.position.copy(a).add(b).multiplyScalar(.5);x.quaternion.setFromUnitVectors(V(0,1,0),d.normalize());x.castShadow=true;return x}
const C={white:'#f7f9fd',lav:'#2ccbe8',lav2:'#c4f2fb',blue:'#ffc83d',blue2:'#dff7fd',silver:'#e3e8f2',dark:'#16264d',yellow:'#ffc83d',mint:'#8ee9ff',wood:'#e2b98b'};

const BUILD={
 phone(){const g=new T.Group(),scr=mat('#fff',{map:SCR,emissive:'#fff',emissiveMap:SCR,emissiveIntensity:.35,roughness:.08,clearcoat:1});
  g.add(M(rbox(.8,1.62,.11,.15),mat(C.lav,{metalness:.55,roughness:.3,clearcoat:1})));
  g.add(M(rbox(.72,1.52,.012,.11),scr,[0,0,.056]));
  g.add(M(rbox(.3,.3,.05,.09),mat(C.lav2,{metalness:.4}),[-.2,.56,-.07]));
  g.rotation.set(.12,-.35,.08);return g},
 headphones(){const g=new T.Group(),w=mat(C.white,{roughness:.3}),l=mat(C.lav,{roughness:.35,clearcoat:.8}),cu=mat(C.lav2,{roughness:.9,clearcoat:0,sheen:1,sheenColor:new T.Color('#fff')});
  g.add(M(new T.TorusGeometry(.62,.07,18,64,Math.PI),w,[0,.05,0]));
  for(const k of [1,-1]){g.add(M(new T.CylinderGeometry(.045,.045,.3,12),l,[k*.62,-.08,0]));g.add(M(new T.CylinderGeometry(.28,.28,.2,40),l,[k*.64,-.34,0],[0,0,Math.PI/2]));g.add(M(new T.TorusGeometry(.2,.07,16,40),cu,[k*.52,-.34,0],[0,Math.PI/2,0]))}
  g.rotation.set(.1,.5,0);return g},
 laptop(){const g=new T.Group(),s=mat(C.silver,{metalness:.7,roughness:.25,clearcoat:.6}),scr=mat('#fff',{map:SCR,emissive:'#fff',emissiveMap:SCR,emissiveIntensity:.3,roughness:.08,clearcoat:1});
  g.add(M(rbox(1.8,1.2,.07,.09),s,[0,0,0],[-Math.PI/2,0,0]));
  g.add(M(rbox(1.55,.55,.012,.04),mat('#c9cede',{roughness:.6}),[0,.04,-.18],[-Math.PI/2,0,0]));
  g.add(M(rbox(.55,.28,.01,.04),mat('#d3d8e6',{roughness:.3}),[0,.04,.33],[-Math.PI/2,0,0]));
  const lid=new T.Group();lid.position.set(0,.035,-.6);lid.rotation.x=-.28;lid.add(M(rbox(1.8,1.2,.05,.09),s,[0,.6,0]));
  const sc=M(new T.PlaneGeometry(1.64,1.04),scr,[0,.6,.027]);lid.add(sc);g.add(lid);
  g.rotation.set(.42,-.45,0);return g},
 bicycle(){const g=new T.Group(),f=mat(C.blue,{clearcoat:1,roughness:.25}),ti=mat(C.dark,{roughness:.85,clearcoat:0}),m=mat(C.silver,{metalness:.8,roughness:.25});
  const Rr=V(-.66,-.28,0),BB=V(0,-.28,0),Sx=V(-.18,.4,0),H=V(.5,.42,0),HB=V(.55,.16,0),F=V(.66,-.28,0);
  for(const p of [Rr,F]){g.add(M(new T.TorusGeometry(.44,.045,14,56),ti,[p.x,p.y,0]));g.add(M(new T.TorusGeometry(.38,.012,8,48),m,[p.x,p.y,0]));g.add(M(new T.CylinderGeometry(.05,.05,.1,16),m,[p.x,p.y,0],[Math.PI/2,0,0]))}
  for(const [a,b,r] of [[Rr,BB,.03],[Rr,Sx,.026],[BB,Sx,.04],[Sx,H,.04],[BB,HB,.045],[HB,F,.03],[HB,H,.04]])g.add(tube(a,b,r,f));
  g.add(tube(H,V(.47,.6,0),.03,m));g.add(tube(V(.47,.6,-.26),V(.47,.6,.26),.03,m));
  g.add(tube(Sx,V(-.21,.52,0),.025,m));g.add(M(rbox(.34,.08,.14,.04),mat(C.lav,{roughness:.6}),[-.24,.56,0]));
  g.add(M(new T.TorusGeometry(.11,.025,10,32),m,[0,-.28,.04]));
  g.rotation.set(.05,.4,0);return g},
 gamepad(){const g=new T.Group(),w=mat(C.white,{roughness:.32,clearcoat:.7}),d=mat('#3f4460',{roughness:.5});
  g.add(M(rbox(1.3,.62,.34,.28),w,[0,.06,0]));
  for(const k of [1,-1])g.add(M(new T.SphereGeometry(.3,32,20),w,[k*.48,-.18,0],[0,0,k*.35],[1,1.25,.95]));
  for(const [x,y] of [[-.3,.06],[.2,-.18]]){g.add(M(new T.CylinderGeometry(.1,.11,.14,24),d,[x,y,.2],[Math.PI/2,0,0]));g.add(M(new T.SphereGeometry(.1,20,12),d,[x,y,.27],[0,0,0],[1,1,.35]))}
  g.add(M(rbox(.24,.075,.05,.02),d,[-.25,-.18,.18]));g.add(M(rbox(.075,.24,.05,.02),d,[-.25,-.18,.18]));
  [[C.yellow,.44,.16],[C.blue,.56,.05],[C.lav,.32,.05],[C.mint,.44,-.06]].forEach(([c,x,y])=>g.add(M(new T.SphereGeometry(.05,16,10),mat(c,{clearcoat:1}),[x-.08,y+.03,.18])));
  g.rotation.set(.55,-.25,.12);return g},
 tshirt(){const g=new T.Group(),s=new T.Shape();
  const pts=[[.18,.62],[.5,.55],[.86,.26],[.68,.04],[.48,.2],[.48,-.7],[-.48,-.7],[-.48,.2],[-.68,.04],[-.86,.26],[-.5,.55],[-.18,.62]];
  s.moveTo(-.18,.62);s.quadraticCurveTo(0,.42,.18,.62);pts.slice(1).forEach(p=>s.lineTo(...p));
  const geo=new T.ExtrudeGeometry(s,{depth:.06,bevelEnabled:true,bevelThickness:.07,bevelSize:.05,bevelSegments:6,curveSegments:16});geo.center();
  g.add(M(geo,mat(C.blue2,{roughness:.9,clearcoat:0,sheen:1,sheenRoughness:.5,sheenColor:new T.Color('#ffffff')})));
  g.add(M(rbox(.92,.08,.2,.03),mat(C.lav,{roughness:.8,clearcoat:0}),[0,-.55,0]));
  g.rotation.set(.05,-.3,-.06);return g},
 chair(){const g=new T.Group(),fb=mat(C.lav,{roughness:.92,clearcoat:0,sheen:1,sheenColor:new T.Color('#f3eeff')}),wd=mat(C.wood,{roughness:.5});
  g.add(M(rbox(1.1,.24,.9,.1),fb,[0,-.05,0]));g.add(M(rbox(.86,.14,.72,.07),mat(C.lav2,{roughness:.95,clearcoat:0,sheen:1}),[0,.12,.06]));
  g.add(M(rbox(1.1,.8,.22,.1),fb,[0,.4,-.36],[-.12,0,0]));
  for(const k of [1,-1])g.add(M(rbox(.2,.48,.9,.09),fb,[k*.6,.12,0]));
  for(const [x,z] of [[.55,.36],[-.55,.36],[.55,-.36],[-.55,-.36]])g.add(M(new T.CylinderGeometry(.035,.022,.34,12),wd,[x,-.32,z],[z>0?.15:-.15,0,x>0?-.15:.15]));
  g.rotation.set(.3,.55,0);return g},
 kettle(){const g=new T.Group(),w=mat(C.white,{roughness:.22,clearcoat:1}),l=mat(C.lav,{roughness:.35,clearcoat:.8});
  const prof=[[0,-.5],[.4,-.5],[.47,-.44],[.5,-.15],[.46,.15],[.34,.36],[.2,.44],[0,.45]].map(p=>new T.Vector2(...p));
  g.add(M(new T.LatheGeometry(prof,56),w));g.add(M(new T.CylinderGeometry(.41,.43,.08,48),mat(C.blue,{clearcoat:1}),[0,-.5,0]));
  g.add(M(new T.SphereGeometry(.07,20,12),l,[0,.5,0]));
  g.add(M(new T.TorusGeometry(.32,.05,14,40,Math.PI),l,[0,.36,0],[0,Math.PI/2,0],[1,.85,1]));
  g.add(tube(V(.4,-.18,0),V(.74,.2,0),.055,w));
  g.rotation.set(.18,-.4,0);return g}
};
/* normalise each item to ~2 units */
function make(type){const real=GLB[type]&&GLB[type].clone(true);const inner=real||BUILD[REAL[type]||type]();
 if(real)real.traverse(o=>{if(!o.isMesh)return;o.castShadow=true;const m=o.material;if('envMapIntensity' in m)m.envMapIntensity=1.6;
  // a map that asks for a second UV set the compressed mesh no longer has would break the shader: read the first set
  for(const k in m){const t=m[k];if(t&&t.isTexture&&t.channel>0&&!o.geometry.attributes['uv'+t.channel])t.channel=0}});
 const box=new T.Box3().setFromObject(inner),sz=box.getSize(V()),c=box.getCenter(V());inner.position.sub(c);
 // flat or thin goods (a watch, a ukulele) are sized by their two larger sides, not only the longest one
 const d3=[sz.x,sz.y,sz.z].sort((a,b)=>a-b);const k=real?2/(.6*d3[2]+.4*d3[1]):2/Math.max(sz.x,sz.y,sz.z*1.2);const outer=new T.Group(),mid=new T.Group();mid.scale.setScalar(k);mid.add(inner);outer.add(mid);
 const mats=[];outer.traverse(o=>{if(o.isMesh){o.material=o.material.clone();mats.push(o.material)}});outer.userData.mats=mats;
 const halo=new T.Sprite(new T.SpriteMaterial({map:HALO,color:haloCol[(haloN++)%2],transparent:true,opacity:0,depthWrite:false,blending:T.AdditiveBlending}));
 halo.scale.set(3.4,3.4,1);halo.position.z=-.9;halo.renderOrder=-2;outer.add(halo);outer.userData.halo=halo;
 S.add(outer);return outer}
let haloN=0;

/* slots: 3 per side, each swaps between two goods twice per 20 s loop */
const SL=[
 {a:'camera_01',b:'materialsvariantsshoe',nx:-.76,ny:.6,z:.1,o:0},{a:'classic_laptop',b:'boombox',nx:-.84,ny:0,z:1.1,o:6.6},{a:'gamepad',b:'digital_wrist_watch',nx:-.75,ny:-.62,z:.5,o:13.3},
 {a:'sheenchair',b:'vintage_electric_kettle',nx:.77,ny:.6,z:.6,o:3.3},{a:'gaming_console',b:'ukulele_01',nx:.85,ny:.02,z:.2,o:10},{a:'glamvelvetsofa',b:'binoculars',nx:.76,ny:-.62,z:1,o:16.6}];
const realGoods=Object.keys(GLB).length>0;
SL.forEach((s,i)=>{s.A=make(s.a);s.B=make(s.b);s.i=i});
let portrait=false,base=1;
function halfAt(z){const h=Math.tan(cam.fov*Math.PI/360)*(cam.position.z-z);return [h*cam.aspect,h]}
const sm=x=>{x=Math.min(1,Math.max(0,x));return x*x*(3-2*x)};
function presence(u,s,e,w){return sm((u-s)/w)*sm((e-u)/w)}
function place(s,t){const ph=TAU*t/LOOP,[hw,hh]=halfAt(s.z);let nx=s.nx,ny=s.ny;
 // Upright phones and tablets: the copy fills the whole width, any good would sit on the text or be a sliver
 // under the header, so there only the ornament ribbons and the sparkles move.
 if(portrait){s.A.visible=s.B.visible=false;return}
 if(!portrait)nx=realGoods?(nx<0?-.91:.86):Math.sign(nx)*.94; // real goods sit a little inward so the edge cuts less of them
 const x=nx*hw+(portrait?.42*Math.sin(ph+s.i*1.7):Math.sign(nx)*(.22+.22*Math.sin(ph+s.i*1.7))),y=ny*hh+(portrait?.12:1)*(.5*Math.sin(2*ph+s.i*2.3)+.18*Math.sin(3*ph+s.i));
 const u=(((t+s.o)%LOOP)+LOOP)%LOOP/LOOP,w=.11;
 for(const [obj,st,en,dir] of [[s.A,0,.5,1],[s.B,.5,1,-1]]){
  const p=presence(u,st,en,w);
  obj.visible=p>.003;if(!obj.visible)continue;const e=sm(p);
  obj.position.set(x,y-(1-e)*.5,s.z);obj.scale.setScalar((realGoods?.78:1)*base*(.55+.45*e));
  obj.rotation.set(.22*Math.sin(ph+s.i),ph*dir+.5*Math.sin(ph+s.i*.9)+(1-e)*1.4,.1*Math.sin(2*ph+s.i));
  for(const m of obj.userData.mats){m.transparent=e<.999;m.opacity=e}
  obj.userData.halo.material.opacity=.32*e*(.85+.15*Math.sin(2*ph+s.i))}}

/* ornament ribbons along both side bands */
const RIB=[{pts:[[-1.25,1.1],[-.78,.62],[-.98,.05],[-.72,-.5],[-1.2,-1.12]],w:.62,z:-1.6,ph:0,col:'#00c2e0'},
 {pts:[[-1.2,.25],[-.88,.9],[-.68,1.25]],w:.34,z:-1.9,ph:2,col:'#ffc83d'},
 {pts:[[1.25,-1.1],[.8,-.6],[.97,0],[.74,.55],[1.22,1.1]],w:.62,z:-1.6,ph:3,col:'#00c2e0'},
 {pts:[[1.2,-.2],[.9,-.9],[.7,-1.25]],w:.34,z:-1.9,ph:5,col:'#ffc83d'}];
const N=160;
RIB.forEach(r=>{const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(new Float32Array(N*2*3),3));const uv=new Float32Array(N*4);g.setAttribute('uv',new T.Float32BufferAttribute(uv,2));
 const idx=[];for(let i=0;i<N-1;i++){const a=i*2;idx.push(a,a+1,a+2,a+1,a+3,a+2)}g.setIndex(idx);
 r.mat=new T.MeshStandardMaterial({color:r.col,map:ORN,transparent:true,side:T.DoubleSide,depthWrite:false,roughness:.35,metalness:.1,emissive:r.col,emissiveMap:ORN,emissiveIntensity:.15});
 r.mesh=new T.Mesh(g,r.mat);r.mesh.renderOrder=-1;S.add(r.mesh)});
const tmp=V(),nrm=V(),bin=V(),Z=V(0,0,1);
function ribbons(t){const ph=TAU*t/LOOP;
 for(const r of RIB){const [hw,hh]=halfAt(r.z);
  const pts=r.pts.map(([nx,ny],j)=>{let X=nx,Y=ny;if(portrait){X=-ny;Y=nx>0?-Math.abs(nx):Math.abs(nx)}return V(X*hw+.25*Math.sin(ph+j*1.3+r.ph),Y*hh+.2*Math.cos(ph+j*1.1+r.ph),r.z+.3*Math.sin(ph+j+r.ph))});
  const cu=new T.CatmullRomCurve3(pts,false,'centripetal'),pos=r.mesh.geometry.attributes.position,uv=r.mesh.geometry.attributes.uv;
  if(!r.L)r.L=cu.getLength();const reps=Math.round(r.L/(r.w*4))||1;
  for(let i=0;i<N;i++){const s=i/(N-1),P=cu.getPointAt(s),Tn=cu.getTangentAt(s);
   nrm.crossVectors(Tn,Z).normalize();bin.crossVectors(Tn,nrm);const a=.75*Math.sin(TAU*s*1.5+ph+r.ph);tmp.copy(nrm).multiplyScalar(Math.cos(a)).addScaledVector(bin,Math.sin(a));
   const hwid=(portrait?.5:1)*r.w/2*Math.pow(Math.sin(Math.PI*Math.min(1,Math.max(0,s*1.0))),.35);
   pos.setXYZ(i*2,P.x+tmp.x*hwid,P.y+tmp.y*hwid,P.z+tmp.z*hwid);pos.setXYZ(i*2+1,P.x-tmp.x*hwid,P.y-tmp.y*hwid,P.z-tmp.z*hwid);
   const U=s*reps-t/LOOP;uv.setXY(i*2,U,1);uv.setXY(i*2+1,U,0)}
  pos.needsUpdate=true;uv.needsUpdate=true;r.mesh.geometry.computeVertexNormals();r.mesh.geometry.computeBoundingSphere()}}

for(const r of RIB){r.mat.emissiveIntensity=.42;r.mat.opacity=.62}

let px=0,py=0,tx=0,ty=0,lively=-1e9;
if(!reduce)hero.addEventListener("pointermove",e=>{lively=performance.now();const b=hero.getBoundingClientRect();tx=(e.clientX-b.left)/b.width-.5;ty=(e.clientY-b.top)/b.height-.5});
function resize(){const w=cv.clientWidth,h=cv.clientHeight;if(!w||!h)return;R.setPixelRatio(dprCap);R.setSize(w,h,false);cam.aspect=w/h;cam.updateProjectionMatrix();portrait=cam.aspect<1;
 const [hw,hh]=halfAt(0);const band=portrait?hh*.4:hw*.4;base=.72*Math.min(1.05,Math.max(.35,band*.42))*(w<1280&&!portrait?.62+.38*Math.max(0,(w-820)/460):1);if(portrait)base=Math.min(base,hw*.13,hh*.07)}
new ResizeObserver(resize).observe(host);resize();
let sy=scrollY; // eased scroll position: the camera glides back after a pause instead of jumping
/* dt keeps the easing equally fast at any frame rate */
function frame(t,dt=1/60){const ph=TAU*t/LOOP,ease=k=>1-Math.pow(1-k,dt*60);px+=(tx-px)*ease(.04);py+=(ty-py)*ease(.04);sy+=(scrollY-sy)*ease(.08);
 cam.position.set(.3*Math.sin(ph)+px*1.2,.18*Math.sin(2*ph)-py*.8+sy*.003,14);cam.lookAt(0,sy*.0015,0);
 SL.forEach(s=>place(s,t));ribbons(t);drift(t);
 if(R.shadowMap.enabled&&drawn%shadowEvery===0)R.shadowMap.needsUpdate=true;drawn++;R.render(S,cam)}
let drawn=0;

frame(5);
hero.classList.add("hero--3d");
let visible=true,clock=5,last=performance.now(),raf=0,frozen=false,samples=[];
/* Governor: every 45 drawn frames compare the real frame time with the target; if the device falls behind,
   step the quality down. At the last step the scene stops on a still frame, which still looks the same. */
const steps=[
 ()=>{if(fpsCap<=30)return false;fpsCap=30},
 ()=>{if(dprCap<=1)return false;dprCap=1;resize()},
 ()=>{if(!R.shadowMap.enabled||shadowEvery>2)return false;shadowEvery=4},
 ()=>{if(dprCap<=.75)return false;dprCap=.75;resize()},
 // the still frame is only for a device that cannot keep up from the start, never as a reaction to later hiccups
 ()=>{if(performance.now()-born>20000)return false;frozen=true;hero.classList.add("hero--still");dispatchEvent(new Event("sauda:hero3d-slow"))},
];
/* Frames right after a pause (scrolling, hidden tab) are not counted: the browser is busy with the scroll then,
   not with the scene, and counting them used to step quality down to the still frame after a few scrolls.
   The median ignores single hiccups; quality steps down only after two slow windows in a row. */
let settle=0,slow=0;const born=performance.now();
function govern(ms,fps){if(settle>0){settle--;return}samples.push(ms);if(samples.length<45)return;
 const med=samples.sort((a,b)=>a-b)[samples.length>>1];samples=[];
 if(med<=1000/fps*1.3){slow=0;return}
 if(++slow<2)return;slow=0;
 for(const s of steps){if(s()!==false)return}}
let rate=0;
const loop=now=>{raf=requestAnimationFrame(loop);const gap=now-last;
 const fps=now-lively<LIVELY_MS?fpsCap:Math.min(CALM_FPS,fpsCap);
 if(gap<1000/fps-(fps>30?2:7))return; // frame-rate cap; the wider margin keeps 75 and 144 Hz screens at 30 or more
 if(fps!==rate){rate=fps;samples=[];slow=0;settle=Math.max(settle,3)} // never judge one rate by frames of the other
 last=now;const dt=Math.min(.1,gap/1000);clock=(clock+dt*(reduce?.35:1))%LOOP;frame(clock,dt);govern(gap,fps);
 if(frozen)cancelAnimationFrame(raf)};
/* The scene sleeps while the page is being scrolled and once most of the hero has left the screen:
   scrolling then gets the whole frame budget, and the scene resumes a moment after the scroll stops. */
let scrolling=false,still=0;
const wake=()=>{cancelAnimationFrame(raf);samples=[];settle=30;if(lost)return;if(!frozen&&visible&&!scrolling&&!document.hidden){last=performance.now();raf=requestAnimationFrame(loop)}};
new IntersectionObserver(([e])=>{visible=e.isIntersecting&&e.intersectionRatio>.3;wake()},{threshold:[0,.3,.6]}).observe(hero);
let lost=false;
cv.addEventListener("webglcontextlost",ev=>{ev.preventDefault();lost=true;cancelAnimationFrame(raf);hero.classList.remove("hero--3d")});
cv.addEventListener("webglcontextrestored",()=>{lost=false;resize();frame(clock);hero.classList.add("hero--3d");wake()});
addEventListener("scroll",()=>{if(!scrolling){scrolling=true;cancelAnimationFrame(raf)}clearTimeout(still);still=setTimeout(()=>{scrolling=false;wake()},160)},{passive:true});
document.addEventListener("visibilitychange",wake);
wake();
}
