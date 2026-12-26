import './style.css';
import { createStage } from './stage.js';
import mascotDepthUrl from './assets/mascot-depth.png';
import characterUrl from './assets/character.png';
import penguinObjUrl from '../EmperorSketchfab.obj?url';
import * as THREE from 'three';
import { GPUComputationRenderer } from 'three/addons/misc/GPUComputationRenderer.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { MeshSurfaceSampler } from 'three/addons/math/MeshSurfaceSampler.js';

const canvas = document.querySelector('#scene');
const notice = document.querySelector('#notice');
let renderer;
try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }); }
catch (error) { notice.hidden = false; notice.textContent = 'This experience requires a browser with WebGL support.'; throw error; }
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setClearColor(0x000000, 0);
let stage=null;
try {
  stage=createStage(document.querySelector('#stage'));
  document.querySelector('.floor').classList.add('stage-ready');
} catch (error) { console.warn('Using CSS pedestal fallback:',error); }
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35, 1, .1, 100);
camera.position.set(0, .15, 6.8);
const group = new THREE.Group(); scene.add(group);
const WIDTH = 160, COUNT = WIDTH * WIDTH;
const gpu = new GPUComputationRenderer(WIDTH, WIDTH, renderer);
const initial = gpu.createTexture();
const data = initial.image.data;
// Inflate an image silhouette into a rounded front-and-back relief.
async function sampleImage(url) {
  const image = new Image(); image.src = url; await image.decode();
  const surface = document.createElement('canvas');
  const factor = Math.min(1, 800 / Math.max(image.naturalWidth, image.naturalHeight));
  surface.width = Math.max(1, Math.round(image.naturalWidth * factor));
  surface.height = Math.max(1, Math.round(image.naturalHeight * factor));
  const context = surface.getContext('2d', { willReadFrequently: true });
  context.drawImage(image, 0, 0, surface.width, surface.height);
  const pixels = context.getImageData(0, 0, surface.width, surface.height).data;
  const corner = [pixels[0], pixels[1], pixels[2], pixels[3]];
  const transparentBackground = corner[3] < 64;
  const backgroundBrightness = (corner[0]+corner[1]+corner[2])/3;
  const candidates = [];
  const mask = new Uint8Array(surface.width * surface.height);
  for (let y=0; y<surface.height; y+=2) for (let x=0; x<surface.width; x+=2) {
    const k=(y*surface.width+x)*4, alpha=pixels[k+3]/255;
    const brightness=(pixels[k]+pixels[k+1]+pixels[k+2])/3;
    const contrast=Math.abs(brightness-backgroundBrightness);
    if (alpha > .15 && (transparentBackground || contrast > 20)) {
      if (url===mascotDepthUrl && y>surface.height*.91 && x>surface.width*.84) continue;
      candidates.push([x,y,brightness/255]);
      mask[y*surface.width+x]=1;
    }
  }
  if (!candidates.length) throw new Error('No visible shape found. Try an image with a plain background or transparency.');
  let minX=surface.width, maxX=0, minY=surface.height, maxY=0;
  for (const [x,y] of candidates) { minX=Math.min(minX,x); maxX=Math.max(maxX,x); minY=Math.min(minY,y); maxY=Math.max(maxY,y); }
  const span=Math.max(maxX-minX,maxY-minY,1);
  // Approximate the distance to the outline on the sampled grid. This creates
  // curved sides and a substantial rounded back rather than a flat slab.
  const w=surface.width, h=surface.height, distance=new Float32Array(w*h);
  for(let y=0;y<h;y+=2) for(let x=0;x<w;x+=2) distance[y*w+x]=mask[y*w+x]?1e6:0;
  for(let y=0;y<h;y+=2) for(let x=0;x<w;x+=2) if(mask[y*w+x]) {
    const k=y*w+x;
    distance[k]=Math.min(distance[k],x>=2?distance[k-2]+2:0,y>=2?distance[k-2*w]+2:0);
  }
  for(let y=(h-1)-(h-1)%2;y>=0;y-=2) for(let x=(w-1)-(w-1)%2;x>=0;x-=2) if(mask[y*w+x]) {
    const k=y*w+x;
    distance[k]=Math.min(distance[k],x+2<w?distance[k+2]+2:0,y+2<h?distance[k+2*w]+2:0);
  }
  for (let i=0;i<COUNT;i++) {
    const [x,y,brightness]=candidates[Math.floor(Math.random()*candidates.length)];
    const j=i*4;
    data[j]=(x-(minX+maxX)/2)/span*2.72;
    data[j+1]=((minY+maxY)/2-y)/span*2.72;
    const roundedDepth=Math.min(.62, Math.sqrt(distance[y*w+x]/span)*1.3);
    data[j+2]=(Math.random()<.5?-1:1)*roundedDepth*(.88+.12*brightness);
    data[j+3]=Math.random();
  }
  initial.needsUpdate=true;
}
// The built-in animals are sampled from volumetric ellipsoid sculptures, not
// image cards. Overlapping parts form the torso, head, limbs, ears and muzzle.
function sampleSculpture(kind) {
  const bear=kind==='bear';
  const parts=bear ? [
    [0,-.18,0,.62,.83,.46,0], [0,.83,0,.42,.42,.34,0],
    [-.32,1.12,0,.16,.16,.14,0],[.32,1.12,0,.16,.16,.14,0],
    [0,.73,.31,.24,.17,.18,0],
    [-.61,-.12,0,.19,.60,.20,-.22],[.61,-.12,0,.19,.60,.20,.22],
    [-.29,-1.02,0,.25,.38,.29,-.06],[.29,-1.02,0,.25,.38,.29,.06]
  ] : [
    [0,-.12,0,.62,.92,.44,0], [0,.84,0,.37,.40,.33,0],
    [-.62,-.14,0,.14,.68,.15,-.32],[.62,-.14,0,.14,.68,.15,.32],
    [-.26,-1.12,.12,.25,.12,.30,0],[.26,-1.12,.12,.25,.12,.30,0],
    [0,.76,.35,.14,.09,.20,0]
  ];
  const meshes=parts.map(([x,y,z,sx,sy,sz,rotation])=>{
    const geometry=new THREE.SphereGeometry(1,32,24);
    geometry.scale(sx,sy,sz); geometry.rotateZ(rotation); geometry.translate(x,y,z);
    const mesh=new THREE.Mesh(geometry);
    // Knud Thomsen's ellipsoid area approximation for sampling weights.
    const p=1.6075, area=4*Math.PI*Math.pow((Math.pow(sx*sy,p)+Math.pow(sx*sz,p)+Math.pow(sy*sz,p))/3,1/p);
    return {geometry,sampler:new MeshSurfaceSampler(mesh).build(),area};
  });
  const area=meshes.reduce((sum,item)=>sum+item.area,0), point=new THREE.Vector3();
  for(let i=0;i<COUNT;i++) {
    let choice=Math.random()*area, part=meshes[meshes.length-1];
    for(const item of meshes){choice-=item.area;if(choice<=0){part=item;break;}}
    part.sampler.sample(point);
    const j=i*4; data[j]=point.x;data[j+1]=point.y;data[j+2]=point.z;data[j+3]=Math.random();
  }
  meshes.forEach(item=>item.geometry.dispose()); initial.needsUpdate=true;
}
await sampleImage(mascotDepthUrl);
const variable = gpu.addVariable('texturePosition', `
uniform sampler2D original; uniform float delta; uniform float time; uniform float selectedParticles[35];
void main(){
 vec2 uv=gl_FragCoord.xy/resolution.xy;
 vec4 base=texture2D(original,uv); vec4 current=texture2D(texturePosition,uv);
 // Thirty-five staggered origins drag particles in random tangent directions,
 // generating moving surface waves without pulling particles off the body.
 vec2 radial=normalize(base.xz+vec2(.0001));
 vec3 around=normalize(vec3(-radial.y,0.0,radial.x));
 vec3 vertical=vec3(0.0,1.0,0.0);
 vec3 flow=vec3(0.0);
 for(int i=0;i<35;i++){
   float id=selectedParticles[i];
   vec2 sampleUv=(vec2(mod(id,resolution.x),floor(id/resolution.x))+.5)/resolution.xy;
   vec3 origin=texture2D(original,sampleUv).xyz;
   float localPhase=fract(time*.903474+float(i)/35.0);
   float envelope=pow(sin(3.14159265*localPhase),2.0);
   float d=length(base.xyz-origin);
   float falloff=1.0-smoothstep(.08,.48,d);
   float randomAngle=fract(sin(id*12.9898+78.233)*43758.5453)*6.2831853;
   vec3 drag=around*cos(randomAngle)+vertical*sin(randomAngle);
   float wave=sin(localPhase*6.2831853-d*18.0)*envelope*falloff;
   flow+=drag*wave*.065;
 }
 float flowLength=length(flow);
 if(flowLength>.11) flow*=.11/flowLength;
 vec3 target=base.xyz+flow;
 current.xyz+=(target-current.xyz)*min(1.0,delta*6.0);
 gl_FragColor=vec4(current.xyz,base.w);
}`, initial);
gpu.setVariableDependencies(variable, [variable]);
variable.material.uniforms.original = { value: initial };
variable.material.uniforms.delta = { value: .016 };
variable.material.uniforms.time = { value: 0 };
const selectedParticles = new Float32Array(35).fill(-1);
variable.material.uniforms.selectedParticles = { value: selectedParticles };
const circulationCycles = new Int32Array(35).fill(-1);
const error = gpu.init();
if (error) { notice.hidden = false; notice.textContent = 'GPU particle simulation is unavailable on this device.'; console.error(error); }
// Sample mesh surfaces in proportion to their area, preserving the model's
// actual 3D geometry while normalizing its overall size for the stage.
function sampleObject(root) {
    root.updateMatrixWorld(true);
    const meshes = [], box = new THREE.Box3();
    root.traverse(object => {
      if (!object.isMesh || !object.geometry?.attributes.position) return;
      // Bake node transforms before sampling so multiple meshes align correctly.
      const geometry = object.geometry.clone();
      geometry.applyMatrix4(object.matrixWorld);
      const mesh = new THREE.Mesh(geometry);
      const position = geometry.getAttribute('position');
      const idx = geometry.index;
      const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
      let area = 0;
      const length = idx ? idx.count : position.count;
      for (let n = 0; n + 2 < length; n += 3) {
        a.fromBufferAttribute(position, idx ? idx.getX(n) : n);
        b.fromBufferAttribute(position, idx ? idx.getX(n+1) : n+1);
        c.fromBufferAttribute(position, idx ? idx.getX(n+2) : n+2);
        area += new THREE.Triangle(a,b,c).getArea();
      }
      geometry.computeBoundingBox(); box.union(geometry.boundingBox);
      if (area > 0) meshes.push({ mesh, area, sampler: new MeshSurfaceSampler(mesh).build() });
      else geometry.dispose();
    });
    if (!meshes.length || box.isEmpty()) throw new Error('No usable mesh surface found in this file.');
    const size = box.getSize(new THREE.Vector3()), center = box.getCenter(new THREE.Vector3());
    const scale = 2.72 / Math.max(size.x, size.y, size.z);
    const totalArea = meshes.reduce((sum, item) => sum + item.area, 0);
    const point = new THREE.Vector3();
    for (let i = 0; i < COUNT; i++) {
      let choice = Math.random() * totalArea, selected = meshes[meshes.length - 1];
      for (const item of meshes) { choice -= item.area; if (choice <= 0) { selected = item; break; } }
      selected.sampler.sample(point); point.sub(center).multiplyScalar(scale);
      const j = i * 4; data[j] = point.x; data[j+1] = point.y; data[j+2] = point.z; data[j+3] = Math.random();
    }
    initial.needsUpdate = true;
    if (!error) {
      gpu.renderTexture(initial, variable.renderTargets[0]);
      gpu.renderTexture(initial, variable.renderTargets[1]);
    }
    meshes.forEach(item => item.mesh.geometry.dispose());
}
const shapeSelect=document.querySelector('#shape-select');
const imageInput=document.querySelector('#image-file');
const shapeUrls={mascot:mascotDepthUrl,character:characterUrl};
let lastShape='mascot', loadVersion=0;
async function applyShape(url, selected) {
  const version=++loadVersion;
  try {
    notice.hidden=false; notice.textContent='Loading shape…';
    if(selected==='penguin') {
      const model=await new OBJLoader().loadAsync(penguinObjUrl);
      if(version!==loadVersion) {model.traverse(o=>{if(o.geometry)o.geometry.dispose();});return;}
      try { sampleObject(model); } finally { model.traverse(o=>{if(o.geometry)o.geometry.dispose();if(o.material){(Array.isArray(o.material)?o.material:[o.material]).forEach(m=>m.dispose());}}); }
    } else if(selected==='bear') {
      sampleSculpture(selected);
    } else {
      const image=new Image(); image.src=url; await image.decode();
      if(version!==loadVersion) return;
      await sampleImage(url);
    }
    if(version!==loadVersion) return;
    if(!error){gpu.renderTexture(initial,variable.renderTargets[0]);gpu.renderTexture(initial,variable.renderTargets[1]);}
    lastShape=selected; notice.hidden=true;
  } catch(err){ if(version===loadVersion){notice.hidden=false;notice.textContent=`Could not load shape: ${err.message}`;shapeSelect.value=lastShape;} }
}
shapeSelect.addEventListener('change',()=>{
  if(shapeSelect.value==='custom'){ imageInput.click(); return; }
  applyShape(shapeUrls[shapeSelect.value],shapeSelect.value);
});
imageInput.addEventListener('change',async()=>{
  const file=imageInput.files?.[0];
  if(!file){shapeSelect.value=lastShape;return;}
  const url=URL.createObjectURL(file);
  try { await applyShape(url,'custom'); } finally {URL.revokeObjectURL(url);imageInput.value='';}
});
imageInput.addEventListener('cancel',()=>{shapeSelect.value=lastShape;});

// Import a self-contained Blender-exported GLB and distribute points over all
// mesh surfaces in proportion to their world-space surface area.
const garmentInput = document.querySelector('#garment-file');
garmentInput.addEventListener('change', async () => {
  const file = garmentInput.files?.[0];
  if (!file) return;
  let url;
  try {
    if (!file.name.toLowerCase().endsWith('.glb')) throw new Error('Please choose a self-contained .glb file.');
    notice.hidden = false; notice.textContent = 'Loading garment…';
    url = URL.createObjectURL(file);
    const gltf = await new GLTFLoader().loadAsync(url);
    sampleObject(gltf.scene);
    lastShape=null; shapeSelect.selectedIndex=-1;
    notice.textContent = 'Garment loaded';
    setTimeout(() => { notice.hidden = true; }, 2200);
  } catch (err) { notice.hidden = false; notice.textContent = `Could not load garment: ${err.message}`; }
  finally { if (url) URL.revokeObjectURL(url); garmentInput.value = ''; }
});
const positions = new Float32Array(COUNT * 3), refs = new Float32Array(COUNT * 2);
for (let i = 0; i < COUNT; i++) { refs[i*2] = (i % WIDTH + .5) / WIDTH; refs[i*2+1] = (Math.floor(i / WIDTH) + .5) / WIDTH; }
const geometry = new THREE.BufferGeometry();
geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
geometry.setAttribute('reference', new THREE.BufferAttribute(refs, 2));
const material = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { positions: { value: initial }, original: { value: initial }, penguinStyle: { value: 0 }, pixelRatio: { value: Math.min(devicePixelRatio, 2) } }, vertexShader: `
 attribute vec2 reference; uniform sampler2D positions; uniform sampler2D original; uniform float pixelRatio; uniform float penguinStyle; varying float shade; varying float alpha; varying float formLight;
 void main(){ vec4 p=texture2D(positions,reference); vec4 mv=modelViewMatrix*vec4(p.xyz,1.); gl_Position=projectionMatrix*mv;
 vec4 rest=texture2D(original,reference); float moving=smoothstep(.02,.10,length(p.xyz-rest.xyz));
 float coreSize=mix(2.0+p.w*1.9,1.5+p.w*1.5,penguinStyle);
 gl_PointSize=coreSize*(1.0+moving*.65)*pixelRatio*(6.5/-mv.z);
 shade=clamp(.58+p.z*.55+p.x*.22+p.y*.09+moving*.18,0.,1.);
 formLight=clamp(.48+rest.y*.20+rest.z*.28-rest.x*.08,0.,1.);
 alpha=mix(.5+p.w*.5,.84+p.w*.16,penguinStyle); }
`, fragmentShader: `
 uniform float penguinStyle; varying float shade; varying float alpha; varying float formLight;
 void main(){
   vec2 p=gl_PointCoord*2.0-1.0; float r=length(p); if(r>1.0) discard;
   // A softly lit, rough ice bead rather than a flat point sprite.
   vec3 normal=normalize(vec3(p.x,-p.y,sqrt(max(0.0,1.0-dot(p,p)))));
   vec3 lightDir=normalize(vec3(-.45,.7,1.0));
   float diffuse=max(dot(normal,lightDir),0.0);
   float softSpec=pow(max(dot(normal,normalize(lightDir+vec3(0.,0.,1.))),0.0),8.0);
   float frost=.94+.06*sin(p.x*17.0+p.y*13.0+alpha*19.0);
   vec3 ice=mix(vec3(.30,.37,.44),vec3(.79,.87,.91),shade);
   ice=ice*(.60+.36*diffuse)*frost+vec3(.13,.16,.17)*softSpec;
   // Cool slate shadows, blue-grey midtones and frost-white overhead light.
   // Diffuse impostor shading gives the penguin a powdery, non-metallic finish.
   vec3 shadow=vec3(.239,.267,.298); // #3D444C
   vec3 midtone=vec3(.541,.580,.627); // #8A94A0
   vec3 highlight=vec3(.878,.902,.929); // #E0E6ED
   vec3 matte=mix(shadow,midtone,smoothstep(.1,.67,formLight));
   matte=mix(matte,highlight,smoothstep(.48,.95,formLight)*.7);
   matte*=.72+.28*diffuse;
   ice=mix(ice,matte,penguinStyle);
   float edge=1.0-smoothstep(.82,1.0,r);
   gl_FragColor=vec4(ice,alpha*edge);
 }
` });
const points = new THREE.Points(geometry, material); points.frustumCulled = false; group.add(points);
let index = 0, playing = true, elapsed = 0, last = performance.now();
let boundsVersion=-1, avatarBottom=0;
function placeAvatarNearStage(){
  // Recompute only when the particle source changes (including GLB imports).
  if(boundsVersion!==initial.version){
    avatarBottom=Infinity;
    for(let i=0;i<COUNT;i++) avatarBottom=Math.min(avatarBottom,data[i*4+1]);
    boundsVersion=initial.version;
  }
  const rect=canvas.getBoundingClientRect();
  if(!rect.height || !Number.isFinite(avatarBottom)) return;
  const center=stage?.centerScreenY() ?? document.querySelector('.disc-6').getBoundingClientRect().top;
  const projected=new THREE.Vector3(0,avatarBottom,0).project(camera);
  const bottom=rect.top+(1-projected.y)*rect.height*.5;
  const gap=Math.max(0,center-bottom);
  const pixelsPerUnit=rect.height/(2*Math.tan(THREE.MathUtils.degToRad(camera.fov*.5))*camera.position.z);
  group.position.y=-(gap*.8)/pixelsPerUnit;
}
const names = ['The silhouette', 'The form', 'The detail'];
function select(i) { index = (i + 3) % 3; document.querySelectorAll('.selector button').forEach((b,n)=>b.classList.toggle('active',n===index)); document.querySelector('#scene-name').textContent=names[index]; document.querySelector('#scene-index').textContent=`0${index+1} / 03`; }
document.querySelectorAll('.selector button').forEach(button=>button.addEventListener('click',()=>select(Number(button.dataset.index))));
document.querySelector('#prev').addEventListener('click',()=>select(index-1));
document.querySelector('#next').addEventListener('click',()=>select(index+1));
document.querySelector('#motion').addEventListener('click',event=>{
 playing=!playing;
 event.currentTarget.innerHTML=`<span class="sound-icon">◌</span> ${playing?'ROTATION: ON':'STANDING: REST'}`;
 event.currentTarget.setAttribute('aria-pressed', String(playing));
 if (!playing) {
   group.rotation.y=0; group.position.y=0;
   if (!error) { gpu.renderTexture(initial,variable.renderTargets[0]); gpu.renderTexture(initial,variable.renderTargets[1]); material.uniforms.positions.value=gpu.getCurrentRenderTarget(variable).texture; }
 }
});
const modal = document.querySelector('#modal');
document.querySelector('#about').addEventListener('click',()=>{modal.hidden=false; document.querySelector('#close').focus();});
document.querySelector('#close').addEventListener('click',()=>{modal.hidden=true; document.querySelector('#about').focus();});
modal.addEventListener('click',e=>{if(e.target===modal) modal.hidden=true;});
window.addEventListener('keydown',e=>{if(e.key==='Escape') modal.hidden=true; if(!modal.hidden)return; if(e.key==='ArrowLeft')select(index-1); if(e.key==='ArrowRight')select(index+1);});
function resize(){ const w=innerWidth,h=innerHeight; renderer.setSize(w,h,false); camera.aspect=w/h; camera.position.z=w<700?8.6:6.8; camera.position.y=w<700?-.25:.15; camera.updateProjectionMatrix(); stage?.resize(); }
window.addEventListener('resize',resize); resize();
function animate(now){
 requestAnimationFrame(animate);
 const dt=Math.min((now-last)/1000,.05); last=now;
 if(playing){
   elapsed+=dt;
   variable.material.uniforms.delta.value=dt;
   variable.material.uniforms.time.value=elapsed;
   for(let i=0;i<35;i++){
     const cycle=Math.floor(elapsed*.903474+i/35);
     if(cycle!==circulationCycles[i]){
       circulationCycles[i]=cycle;
       let id;
       do { id=Math.floor(Math.random()*COUNT); } while(selectedParticles.includes(id));
       selectedParticles[i]=id;
     }
   }
   if(!error){gpu.compute(); material.uniforms.positions.value=gpu.getCurrentRenderTarget(variable).texture;}
   group.rotation.y=elapsed*.25;
 }
 placeAvatarNearStage();
 stage?.render(dt);
 material.uniforms.penguinStyle.value=lastShape==='penguin'?1:0;
 renderer.render(scene,camera);
}
requestAnimationFrame(animate);
