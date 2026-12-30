import { post, track, waitForJob } from './jobs.js';
import './style.css';
import { createStage } from './stage.js';
import { SKIN_TONES, DEFAULT_SKIN, makeSkinMaterial } from './skin-material.js';
import { wardrobePosition } from './wardrobe-position.js';
import { imagePicker } from './image-picker.js';
import { avatarThumbnail } from './avatar-thumbnail.js';
import { createGarmentWorkflow } from './garment-workflow.js';
import { createMenuTransition, revealMenuItems } from './menu-transition.js';
import * as THREE from 'three';
import { GPUComputationRenderer } from 'three/addons/misc/GPUComputationRenderer.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { MeshSurfaceSampler } from 'three/addons/math/MeshSurfaceSampler.js';

// The FitMe server supplies the OBJ list at runtime; models load on selection.
const shapeEntries=[];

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

// A transparent chamber stands on the existing center plate. The stage and
// particles use different cameras, so its base is aligned in screen space below.
const chamber = new THREE.Group(); scene.add(chamber);
const chamberHeight=3.55;
const chamberWall=new THREE.Mesh(
  new THREE.CylinderGeometry(1,1,chamberHeight,96,1,true),
  new THREE.MeshBasicMaterial({color:0xe4f4ff,transparent:true,opacity:0,depthWrite:false,side:THREE.DoubleSide})
);
chamberWall.position.y=chamberHeight/2;chamber.add(chamberWall);
// Three separate glowing pipe sections form the rotating overhead ring.
const lightArms=new THREE.Group(); lightArms.position.y=chamberHeight; chamber.add(lightArms);
const pipeMaterial=new THREE.MeshBasicMaterial({color:0xe5f7ff});
for(let i=0;i<3;i++){
  const angle=i*Math.PI*2/3;
  const pipeGeometry=new THREE.TorusGeometry(.98,.02,10,48,Math.PI*2/3-.08);
  pipeGeometry.rotateX(Math.PI/2);
  const pipe=new THREE.Mesh(pipeGeometry,pipeMaterial);
  pipe.rotation.y=angle+.04;lightArms.add(pipe);

}
scene.add(new THREE.HemisphereLight(0xffffff,0x88817c,1.15));
const skinKey = new THREE.DirectionalLight(0xfff8f2, 1.55); skinKey.position.set(-3,4,5); scene.add(skinKey);
const skinFill = new THREE.DirectionalLight(0xffffff, 0.65); skinFill.position.set(4,2,3); scene.add(skinFill);
function alignChamber(){
  const rect=canvas.getBoundingClientRect();
  if(!rect.height) return;
  const screenY=stage?.centerScreenY() ?? document.querySelector('.disc-6').getBoundingClientRect().top;
  const pixelsPerUnit=rect.height/(2*Math.tan(THREE.MathUtils.degToRad(camera.fov*.5))*camera.position.z);
  const radiusPixels=stage?.centerRadiusPixels() ?? document.querySelector('.disc-6').getBoundingClientRect().width/2;
  const radius=radiusPixels/pixelsPerUnit;
  chamber.position.y=camera.position.y+(rect.top+rect.height/2-screenY)/pixelsPerUnit;
  // Match the top ring to the current avatar with 20% clearance.
  function heightFor(bottom,top,avatarY){
    const avatarHeight=Number.isFinite(top) && Number.isFinite(bottom) ? top-bottom : chamberHeight/1.2;
    const avatarTopAboveBase=Number.isFinite(top) ? avatarY+top-chamber.position.y : avatarHeight;
    return Math.max(.1,avatarHeight*1.2,avatarTopAboveBase+avatarHeight*.2);
  }
  let height=heightFor(avatarBottom,avatarTop,group.position.y);
  if(transition){
    const targetY=avatarPositionForBottom(transition.targetBottom);
    const targetHeight=heightFor(transition.targetBottom,transition.targetTop,targetY);
    const progress=THREE.MathUtils.smoothstep(transition.elapsed/transition.duration,0,1);
    height=THREE.MathUtils.lerp(transition.startHeight,targetHeight,progress);
  }
  chamber.scale.set(radius,height/chamberHeight,radius);
}

const WIDTH = 160, COUNT = WIDTH * WIDTH;
const AVATAR_TRANSITION_SECONDS = 3.1;
const gpu = new GPUComputationRenderer(WIDTH, WIDTH, renderer);
const initial = gpu.createTexture();
const data = initial.image.data;
const variable = gpu.addVariable('texturePosition', `
uniform sampler2D original; uniform float delta; uniform float time; uniform float whirl; uniform float chamberRadius; uniform float chamberBottom; uniform float chamberHeight; uniform float selectedParticles[35];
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
 // Scatter across the actual chamber wall and spin there before reforming.
 float seed=fract(sin(dot(uv,vec2(127.1,311.7)))*43758.5453);
 float seed2=fract(sin(dot(uv,vec2(269.5,183.3)))*24634.6345);
 float height=chamberBottom+mix(.025,.975,seed2)*chamberHeight;
 float angle=seed*6.2831853+height*1.5-time*1.5;
 float radius=chamberRadius * mix(.985,1.015,fract(seed*37.91));
 vec3 wall=vec3(cos(angle)*radius,height,sin(angle)*radius);
 vec3 target=mix(base.xyz+flow,wall,whirl);
 current.xyz+=(target-current.xyz)*min(1.0,delta*(whirl>.5?8.0:4.0));
 gl_FragColor=vec4(current.xyz,base.w);
}`, initial);
gpu.setVariableDependencies(variable, [variable]);
variable.material.uniforms.original = { value: initial };
variable.material.uniforms.delta = { value: .016 };
variable.material.uniforms.time = { value: 0 };
variable.material.uniforms.whirl = { value: 0 };
variable.material.uniforms.chamberRadius = { value: 1 };
variable.material.uniforms.chamberBottom = { value: 0 };
variable.material.uniforms.chamberHeight = { value: chamberHeight };
const selectedParticles = new Float32Array(35).fill(-1);
variable.material.uniforms.selectedParticles = { value: selectedParticles };
const circulationCycles = new Int32Array(35).fill(-1);
const error = gpu.init();
if (error) { notice.hidden = false; notice.textContent = 'GPU particle simulation is unavailable on this device.'; console.error(error); }
// Sample mesh surfaces in proportion to their area, preserving the model's
// actual 3D geometry while normalizing its overall size for the stage.
function sampleObject(root, sizeFactor = 1) {
    const result = new Float32Array(COUNT * 4);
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
      const triangle = new THREE.Triangle();
      let area = 0;
      const length = idx ? idx.count : position.count;
      for (let n = 0; n + 2 < length; n += 3) {
        a.fromBufferAttribute(position, idx ? idx.getX(n) : n);
        b.fromBufferAttribute(position, idx ? idx.getX(n+1) : n+1);
        c.fromBufferAttribute(position, idx ? idx.getX(n+2) : n+2);
        area += triangle.set(a,b,c).getArea();
      }
      geometry.computeBoundingBox(); box.union(geometry.boundingBox);
      if (area > 0) meshes.push({ mesh, area, sampler: new MeshSurfaceSampler(mesh).build() });
      else geometry.dispose();
    });
    if (!meshes.length || box.isEmpty()) throw new Error('No usable mesh surface found in this file.');
    const size = box.getSize(new THREE.Vector3()), center = box.getCenter(new THREE.Vector3());
    const scale = 2.72 * sizeFactor / Math.max(size.x, size.y, size.z);
    let totalArea=0;
    const cumulative=new Float64Array(meshes.length);
    meshes.forEach((item,i)=>{totalArea+=item.area;cumulative[i]=totalArea;});
    const point = new THREE.Vector3();
    for (let i = 0; i < COUNT; i++) {
      const choice=Math.random()*totalArea;
      let low=0, high=meshes.length-1;
      while(low<high){const mid=(low+high)>>>1;if(choice<cumulative[mid])high=mid;else low=mid+1;}
      meshes[low].sampler.sample(point); point.sub(center).multiplyScalar(scale);
      const j = i * 4; result[j] = point.x; result[j+1] = point.y; result[j+2] = point.z; result[j+3] = Math.random();
    }
    meshes.forEach(item => item.mesh.geometry.dispose());
    return result;
}
const avatarButtons = [...document.querySelectorAll('[data-avatar]')];
const entryOptions=document.querySelector('#entry-options');
const avatarOptions=document.querySelector('#avatar-options');
const avatarSelect=document.querySelector('#wardrobe-avatar');
let wardrobeOrigin='avatar';
let cachedAvatars=[];
const avatarPicker=imagePicker({container:document.querySelector('#avatar-picker'),select:avatarSelect,
  imageFor:row=>row.ready ? avatarThumbnail(row.value) : null,
  labelFor:row=>row.label,emptyText:'No saved avatars — create one first.'});
const avatarForm=document.querySelector('#avatar-form');
const garmentPanel=document.querySelector('#garment-panel');
const ageInput=document.querySelector('#avatar-age');
const skinSelect=document.querySelector('#avatar-skin');
const skinMaterial=makeSkinMaterial();
for(const [label, tones] of SKIN_TONES){
  const section=document.createElement('optgroup'); section.label=label;
  for(const [undertone,color] of tones) section.append(new Option(`${label} — ${undertone}`,color));
  skinSelect.append(section);
}
skinSelect.value=DEFAULT_SKIN;
skinSelect.addEventListener('change',()=>skinMaterial.color.set(skinSelect.value));
const humanModels=new Map();
let solidAvatar=null, garmentActive=false;
const clothingMaterials={
  shirt:new THREE.MeshStandardMaterial({color:'#aaa9a4',roughness:.9}),
  shorts:new THREE.MeshStandardMaterial({color:'#6c7075',roughness:.92}),
  shoe:new THREE.MeshStandardMaterial({color:'#44484c',roughness:.87}),
  hair:new THREE.MeshStandardMaterial({color:'#322722',roughness:.82}),
  eye:new THREE.MeshStandardMaterial({color:'#ddd5cd',roughness:.45}),
};
function prepareHuman(model, factor){
  model.updateMatrixWorld(true);
  const bounds=new THREE.Box3().setFromObject(model);
  const size=bounds.getSize(new THREE.Vector3()), center=bounds.getCenter(new THREE.Vector3());
  const scale=2.72*factor/Math.max(size.x,size.y,size.z);
  const wrapper=new THREE.Group();
  model.scale.multiplyScalar(scale); model.position.sub(center.multiplyScalar(scale));
  model.traverse(node=>{
    if(!node.isMesh)return;
    const convert=old=>{
      const name=(old?.name || '').toLowerCase();
      const match=Object.keys(clothingMaterials).find(key=>name.includes(key));
      old?.dispose();
      return match ? clothingMaterials[match] : skinMaterial;
    };
    node.material=Array.isArray(node.material)?node.material.map(convert):convert(node.material);
  });
  wrapper.add(model);wrapper.visible=false;group.add(wrapper);return wrapper;
}

function positionMenus(){
  const rect=canvas.getBoundingClientRect();
  if(!rect.width || !rect.height) return;
  // Project the actual mesh transform after camera and chamber changes, so
  // the menu follows the lid while the avatar switches or the viewport resizes.
  camera.updateMatrixWorld();
  chamber.updateMatrixWorld(true);
  const lidPoint=chamber.localToWorld(new THREE.Vector3(1, chamberHeight, 0)).project(camera);
  const lidX=(lidPoint.x+1)*rect.width*.5, lidY=(1-lidPoint.y)*rect.height*.5;
  // Both menus follow the lid; the wardrobe is constrained to its separate rail.
  for(const menu of [entryOptions,avatarOptions,avatarForm]){
    if(menu.hidden) continue;
    const bounds=menu.getBoundingClientRect();
    menu.style.left=`${THREE.MathUtils.clamp(lidX+20,12,Math.max(12,rect.width-bounds.width-12))}px`;
    menu.style.top=`${THREE.MathUtils.clamp(lidY,12,Math.max(12,rect.height-bounds.height-12))}px`;
  }
  if(!garmentPanel.hidden){
    const main=document.querySelector('main').getBoundingClientRect();
    const bounds=garmentPanel.getBoundingClientRect();
    const {left,top,maxHeight}=wardrobePosition({lidX,lidY,canvasRect:rect,mainRect:main,panelWidth:bounds.width});
    garmentPanel.style.left=`${left}px`;
    garmentPanel.style.top=`${top}px`;
    garmentPanel.style.maxHeight=`${maxHeight}px`;
  }
}
const transitionMenu=createMenuTransition(document.querySelector('main'),positionMenus);
let chosenAvatar=null, currentAvatar=null;
const sampledShapes=new Map();
const pendingShapes=new Map();
let lastShape=null, loadVersion=0, transition=null;
function setSelected(file) {
  avatarButtons.forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.avatar===file)));
}
function disposeModel(model){
  model.traverse(object=>{
    if(object.geometry)object.geometry.dispose();
    if(object.material)(Array.isArray(object.material)?object.material:[object.material]).forEach(material=>material.dispose());
  });
}
// Deduplicate background preloads and selections; keep sampled surfaces for this page session.
function getSampledShape(entry){
  if(sampledShapes.has(entry.file)) return Promise.resolve(sampledShapes.get(entry.file));
  if(pendingShapes.has(entry.file)) return pendingShapes.get(entry.file);
  const promise=(async()=>{
    const model=await new OBJLoader().loadAsync(entry.url);
    try{
      const factor=/^(boy|girl)\.obj$/i.test(entry.file)?2/3:1;
      const sampled=sampleObject(model,factor);
      if(!/^emperorsketchfab\.obj$/i.test(entry.file)){
        humanModels.set(entry.file,prepareHuman(model,factor));
      } else disposeModel(model);
      sampledShapes.set(entry.file,sampled);
      return sampled;
    }catch(error){disposeModel(model);throw error;}
  })().finally(()=>pendingShapes.delete(entry.file));
  pendingShapes.set(entry.file,promise);
  return promise;
}
function preloadSelectableAvatars(){
  const entries=avatarButtons.map(button=>shapeEntries.find(entry=>entry.file===button.dataset.avatar)).filter(Boolean);
  let next=0;
  const schedule=callback=>{
    if('requestIdleCallback' in window) window.requestIdleCallback(callback,{timeout:3000});
    else setTimeout(callback,100);
  };
  function preloadNext(){
    if(next>=entries.length)return;
    getSampledShape(entries[next++]).catch(err=>console.warn('Avatar preload failed:',err)).finally(()=>schedule(preloadNext));
  }
  schedule(preloadNext);
}
async function applyShape(selected, measurements=null, onStart=()=>{}){
  let signaled=false;
  const signalStart=(activeTransition=null)=>{if(!signaled){signaled=true;onStart(activeTransition);}};
  const entry=shapeEntries.find(item=>item.file===selected);
  if(!entry){notice.hidden=false;notice.textContent=`Avatar ${selected} is unavailable.`;signalStart();return false;}
  const version=++loadVersion;
  try{
    notice.hidden=false;notice.textContent=`Loading ${entry.file.replace(/\.obj$/i,'')}…`;
    let sampled=await getSampledShape(entry);
    if(version!==loadVersion)return false;
    let heightScale=1, widthScale=1;
    if(measurements){
      // Approximate dimensions without changing or pretending to regenerate the OBJ.
      const child=/^(boy|girl)\.obj$/i.test(entry.file);
      heightScale=THREE.MathUtils.clamp(measurements.height/(child?110:170),.5,1.5);
      const bmi=measurements.weight/Math.pow(measurements.height/100,2);
      widthScale=heightScale*THREE.MathUtils.clamp(Math.sqrt(bmi/(child?16:22)),.7,1.4);
      sampled=new Float32Array(sampled);
      for(let i=0;i<sampled.length;i+=4){sampled[i]*=widthScale;sampled[i+1]*=heightScale;sampled[i+2]*=widthScale;}
    }
    if(solidAvatar) solidAvatar.visible=false;
    solidAvatar=humanModels.get(entry.file) || null;
    if(solidAvatar) solidAvatar.scale.set(widthScale,heightScale,widthScale);
    setSelected(entry.file); notice.hidden=true;
    if(!lastShape || error){
      data.set(sampled);initial.needsUpdate=true;
      if(!error){gpu.renderTexture(initial,variable.renderTargets[0]);gpu.renderTexture(initial,variable.renderTargets[1]);}
      lastShape=entry.file;points.visible=true;signalStart();
    }else if(entry.file!==lastShape || transition || measurements){
      if(transition){transition.elapsed=transition.duration;transition.resolve();}
      variable.material.uniforms.whirl.value=1;
      let targetBottom=Infinity,targetTop=-Infinity;
      for(let i=0;i<COUNT;i++){
        targetBottom=Math.min(targetBottom,sampled[i*4+1]);
        targetTop=Math.max(targetTop,sampled[i*4+1]);
      }
      await new Promise(resolve=>{
        transition={sampled,file:entry.file,elapsed:0,duration:AVATAR_TRANSITION_SECONDS,reforming:false,resolve,
          targetBottom,targetTop,startHeight:chamber.scale.y*chamberHeight,startY:group.position.y};
        signalStart(transition);
      });
    }
    return true;
  }catch(err){
    if(version===loadVersion){notice.hidden=false;notice.textContent=`Could not load ${entry.file}: ${err.message}`;setSelected(lastShape);}
    return false;
  }finally{signalStart();}
}
document.querySelector('#open-avatar').addEventListener('click',()=>transitionMenu(entryOptions,avatarOptions));
document.querySelector('#options-back').addEventListener('click',()=>transitionMenu(avatarOptions,entryOptions));
document.querySelector('#open-wardrobe').addEventListener('click',async()=>{
  wardrobeOrigin='direct'; currentAvatar=null; garmentWorkflow.setAvatar(null); avatarSelect.disabled=true; avatarPicker.setDisabled(false);
  avatarPicker.render([]);
  document.querySelector('#avatar-picker').hidden=true;
  const avatarMessage=document.querySelector('#avatar-picker-message');
  avatarMessage.hidden=false; avatarMessage.textContent='Loading avatars…';
  document.querySelector('#avatar-lock-note').hidden=true;
  avatarSelect.replaceChildren(new Option('Loading avatars…',''));
  setWardrobeLayout(true);
  await transitionMenu(entryOptions,garmentPanel);
  garmentWorkflow.activate();
  try {
    const response=await fetch('/api/avatars');
    if(!response.ok)throw new Error('Could not load avatars.');
    cachedAvatars=await response.json();
    if(wardrobeOrigin!=='direct' || garmentPanel.hidden)return;
    avatarSelect.disabled=cachedAvatars.length===0;
    document.querySelector('#avatar-picker').hidden=cachedAvatars.length===0;
    avatarMessage.hidden=cachedAvatars.length>0;
    avatarMessage.textContent='No saved avatars — create one first.';
    avatarSelect.replaceChildren(new Option(cachedAvatars.length?'Choose an avatar':'No saved avatars — create one first',''));
    for(const row of cachedAvatars) avatarSelect.add(new Option(`${row.avatar_id} · ${row.sex} · ${row.age} yrs`,row.avatar_id));
    avatarPicker.render(cachedAvatars.map(row=>({value:row.avatar_id,label:`${row.avatar_id} · ${row.sex} · ${row.age} yrs`,ready:(row.artifacts||[]).includes('avatar.glb')})));
  } catch(error) {avatarSelect.disabled=true;document.querySelector('#avatar-picker').hidden=true;avatarMessage.hidden=false;avatarMessage.textContent='Could not load avatars.';document.querySelector('#garment-status').textContent=error.message;}
});
avatarSelect.addEventListener('change',()=>{
  if(wardrobeOrigin!=='direct')return;
  const row=cachedAvatars.find(item=>item.avatar_id===avatarSelect.value);
  currentAvatar=row?{avatar_id:row.avatar_id,sex:row.sex,age:Number(row.age),type:row.sex==='male'?(Number(row.age)<18?'boy':'man'):(Number(row.age)<18?'girl':'woman')}:null;
  garmentWorkflow.setAvatar(currentAvatar);
});
avatarButtons.forEach(button=>button.addEventListener('click',()=>{
  chosenAvatar=button.dataset.avatar;
  let signalStart;
  const started=new Promise(resolve=>{signalStart=resolve;});
  const ready=applyShape(chosenAvatar,null,signalStart);
  transitionMenu(avatarOptions,avatarForm,ready,started);
}));
for(const [id, output, unit] of [['avatar-height','height-value',' cm'],['avatar-weight','weight-value',' kg'],['avatar-age','age-value','']]){
  const input=document.getElementById(id), value=document.getElementById(output);
  input.addEventListener('input',()=>{value.value=input.value+unit;});
}
document.querySelector('#avatar-back').addEventListener('click',()=>{
  chosenAvatar=null;currentAvatar=null;
  for(const [id, output, unit] of [['avatar-height','height-value',' cm'],['avatar-weight','weight-value',' kg'],['avatar-age','age-value','']]){
    const input=document.getElementById(id);
    input.value=input.defaultValue;
    document.getElementById(output).value=input.value+unit;
  }
  let signalStart;
  const started=new Promise(resolve=>{signalStart=resolve;});
  const ready=applyShape('EmperorSketchfab.obj',null,signalStart);
  transitionMenu(avatarForm,avatarOptions,ready,started);
});
avatarForm.addEventListener('submit',async event=>{
  event.preventDefault();
  if(!chosenAvatar || !avatarForm.reportValidity() || avatarForm.inert)return;
  const measurements={height:Number(document.querySelector('#avatar-height').value),weight:Number(document.querySelector('#avatar-weight').value),age:Number(ageInput.value)};
  const type=chosenAvatar.replace(/\.obj$/i,'');
  const sex=['man','boy'].includes(type)?'male':'female';
  avatarForm.inert=true;
  try {
    const job=await post('/api/upgrade/avatar-job',{sex,...measurements,skin:skinSelect.value});
    currentAvatar={...job,type,sex,age:measurements.age}; garmentWorkflow.setAvatar(currentAvatar);track(job,'avatar');
    const success=await applyShape(chosenAvatar,measurements);
    if(success){
      wardrobeOrigin='avatar';
      avatarSelect.replaceChildren(new Option(`${type} · ${job.avatar_id}`,job.avatar_id));
      avatarSelect.value=job.avatar_id; avatarSelect.disabled=true;
      document.querySelector('#avatar-picker').hidden=false;
      document.querySelector('#avatar-picker-message').hidden=true;
      avatarPicker.render([{value:job.avatar_id,label:`${type} · ${job.avatar_id}`,ready:false}]);
      avatarPicker.setDisabled(true);
      waitForJob(job.job_id).then(()=>{
        if(currentAvatar?.job_id===job.job_id && wardrobeOrigin==='avatar')
          avatarPicker.render([{value:job.avatar_id,label:`${type} · ${job.avatar_id}`,ready:true}]);
      }).catch(()=>{});
      document.querySelector('#avatar-lock-note').hidden=false;
      setWardrobeLayout(true);
      await transitionMenu(avatarForm,garmentPanel);
      garmentWorkflow.activate();
    }
  }catch(error){notice.hidden=false;notice.textContent=`Could not submit avatar: ${error.message}`;}
  finally{avatarForm.inert=false;}
});

const positions = new Float32Array(COUNT * 3), refs = new Float32Array(COUNT * 2);
for (let i = 0; i < COUNT; i++) { refs[i*2] = (i % WIDTH + .5) / WIDTH; refs[i*2+1] = (Math.floor(i / WIDTH) + .5) / WIDTH; }
const geometry = new THREE.BufferGeometry();
geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
geometry.setAttribute('reference', new THREE.BufferAttribute(refs, 2));
const material = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { positions: { value: initial }, original: { value: initial }, penguinStyle: { value: 0 }, transitionGlow: { value: 0 }, focusTime: { value: 0 }, focusBase: { value: 0 }, focusHeight: { value: chamberHeight }, garmentMode: { value: 0 }, garmentBounds: { value: new THREE.Vector2(0,1) },
 garmentColor0: {value:new THREE.Color('#cbbdaa')}, garmentColor1: {value:new THREE.Color('#938579')},
 garmentColor2: {value:new THREE.Color('#a9a39a')}, garmentColor3: {value:new THREE.Color('#65594f')}, garmentSelected: {value:new THREE.Vector4()}, pixelRatio: { value: Math.min(devicePixelRatio, 2) } }, vertexShader: `
 attribute vec2 reference; uniform sampler2D positions; uniform sampler2D original; uniform float pixelRatio; uniform float penguinStyle; uniform float transitionGlow; uniform float focusTime; uniform float focusBase; uniform float focusHeight; uniform float garmentMode; uniform vec2 garmentBounds; uniform vec3 garmentColor0; uniform vec3 garmentColor1; uniform vec3 garmentColor2; uniform vec3 garmentColor3; uniform vec4 garmentSelected; varying vec3 regionColor; varying float regionMix; varying vec3 danceLight; varying float shade; varying float alpha; varying float formLight;
 void main(){ vec4 p=texture2D(positions,reference); vec4 mv=modelViewMatrix*vec4(p.xyz,1.); gl_Position=projectionMatrix*mv;
 vec3 world=(modelMatrix*vec4(p.xyz,1.0)).xyz;
 // Rotating RGB bands travel in a spiral over the particle surface.
 float y=(world.y-focusBase)/max(focusHeight,.01);
 float spiral=atan(world.z,world.x)+y*9.0-focusTime*1.5;
 float band=pow(.5+.5*cos(spiral),5.0);
 float pulse=.62+.38*(.5+.5*sin(focusTime*4.0));
 vec3 rgb=.5+.5*cos(vec3(0.0,2.0944,4.1888)+focusTime*1.6+y*3.0);
 danceLight=rgb*band*pulse;
 vec4 rest=texture2D(original,reference);
 float bodyY=(rest.y-garmentBounds.x)/max(.001,garmentBounds.y-garmentBounds.x);
 bool inside=world.x>=0.0;
 bool upper=bodyY>=.48;
 regionColor=upper ? (inside ? garmentColor1 : garmentColor0) : (inside ? garmentColor3 : garmentColor2);
 float chosen=upper ? (inside ? garmentSelected.y : garmentSelected.x) : (inside ? garmentSelected.w : garmentSelected.z);
 regionColor*=inside ? .70 : 1.0;
 regionColor=mix(regionColor,vec3(1.0),chosen*.12);
 regionMix=garmentMode*step(.02,bodyY)*(1.0-step(.82,bodyY))*(.68+chosen*.14);
 float moving=smoothstep(.02,.10,length(p.xyz-rest.xyz));
 float coreSize=mix(2.0+p.w*1.9,1.5+p.w*1.5,penguinStyle);
 gl_PointSize=coreSize*(1.0+moving*.65)*mix(1.0,1.0/80.0,transitionGlow)*pixelRatio*(6.5/-mv.z);
 shade=clamp(.58+p.z*.55+p.x*.22+p.y*.09+moving*.18,0.,1.);
 formLight=clamp(.48+rest.y*.20+rest.z*.28-rest.x*.08,0.,1.);
 alpha=mix(.5+p.w*.5,.84+p.w*.16,penguinStyle); }
`, fragmentShader: `
 uniform float penguinStyle; uniform float transitionGlow; varying vec3 regionColor; varying float regionMix; varying vec3 danceLight; varying float shade; varying float alpha; varying float formLight;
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
   ice=mix(ice,danceLight,clamp(length(danceLight)*.65,0.0,.7));
   ice=mix(ice,regionColor,regionMix);
   float edge=1.0-smoothstep(.82,1.0,r);
   // Crisp neon-white transition points, retaining the normal soft shading at rest.
   float sharpEdge=1.0-smoothstep(.97,1.0,r);
   vec3 luminous=vec3(1.0);
   ice=mix(ice,luminous,transitionGlow);
   float opacity=mix(alpha*edge,sharpEdge,transitionGlow);
   gl_FragColor=vec4(ice,opacity);
 }
` });
const points = new THREE.Points(geometry, material); points.frustumCulled = false; points.visible=false; group.add(points);
const garmentWorkflow=createGarmentWorkflow({camera,canvas,group,async onFit(outfitId,video,walkType){
  if(!currentAvatar)throw new Error('Choose a saved avatar first.');
  const avatar=currentAvatar;
  document.querySelector('#garment-status').textContent='Waiting for avatar to finish…';
  if(avatar.job_id) await waitForJob(avatar.job_id);
  if(avatar!==currentAvatar)throw new Error('The avatar changed; please submit again.');
  const request={avatar_id:avatar.avatar_id,avatar_type:avatar.type,outfit_id:outfitId,video};
  if(video && walkType)request.walk_type=walkType;
  const job=await post('/api/upgrade/fit-job',request);
  track(job,'fit');
},onRegionsChange({active,colors,selected}){
  garmentActive=active;
  material.uniforms.garmentMode.value=active?1:0;
  colors.forEach((color,index)=>material.uniforms[`garmentColor${index}`].value.set(color));
  material.uniforms.garmentSelected.value.set(...[0,1,2,3].map(index=>selected[index]?1:0));
}});
document.querySelector('#garment-back').addEventListener('click',async()=>{
  garmentWorkflow.deactivate();
  await transitionMenu(garmentPanel,wardrobeOrigin==='direct'?entryOptions:avatarForm);
  setWardrobeLayout(false);
});
let elapsed = 0, last = performance.now();
let boundsVersion=-1, avatarBottom=0, avatarTop=NaN, avatarRadius=0;
function avatarPositionForBottom(avatarBase){
  const rect=canvas.getBoundingClientRect();
  if(!rect.height || !Number.isFinite(avatarBase)) return 0;
  const center=stage?.centerScreenY() ?? document.querySelector('.disc-6').getBoundingClientRect().top;
  const projected=new THREE.Vector3(0,avatarBase,0).project(camera);
  const bottom=rect.top+(1-projected.y)*rect.height*.5;
  const gap=Math.max(0,center-bottom);
  const pixelsPerUnit=rect.height/(2*Math.tan(THREE.MathUtils.degToRad(camera.fov*.5))*camera.position.z);
  return -(gap*.8)/pixelsPerUnit;
}
function placeAvatarNearStage(){
  if(boundsVersion!==initial.version){
    avatarBottom=Infinity;avatarTop=-Infinity;avatarRadius=0;
    for(let i=0;i<COUNT;i++){
      avatarBottom=Math.min(avatarBottom,data[i*4+1]);avatarTop=Math.max(avatarTop,data[i*4+1]);
      avatarRadius=Math.max(avatarRadius,Math.hypot(data[i*4],data[i*4+2]));
    }
    boundsVersion=initial.version;
  }
  if(transition){
    const progress=THREE.MathUtils.smoothstep(transition.elapsed/transition.duration,0,1);
    group.position.y=THREE.MathUtils.lerp(transition.startY,avatarPositionForBottom(transition.targetBottom),progress);
  }else{
    group.position.y=avatarPositionForBottom(avatarBottom);
  }
}
function setWardrobeLayout(enabled){
  document.querySelector('main').classList.toggle('wardrobe-open',enabled);
  resize();
}
function resize(){
  // The wardrobe rail is outside the particle canvas. Project into the actual
  // remaining scene area, not the window, so narrow screens cannot overlap it.
  const rect=canvas.getBoundingClientRect(),w=rect.width,h=rect.height;
  if(!w||!h)return;
  renderer.setSize(w,h,false);camera.aspect=w/h;
  const baseZ=innerWidth<700?8.6:6.8;
  const radius=Number.isFinite(avatarRadius)?avatarRadius:0;
  const fitZ=(radius+.3)/(Math.tan(THREE.MathUtils.degToRad(camera.fov*.5))*camera.aspect);
  camera.position.z=document.querySelector('main').classList.contains('wardrobe-open')?Math.max(baseZ,fitZ):baseZ;
  camera.position.y=innerWidth<700?-.25:.15;
  camera.updateProjectionMatrix();stage?.resize();
}
window.addEventListener('resize',resize); resize();
function animate(now){
 requestAnimationFrame(animate);
 const dt=Math.min((now-last)/1000,.05); last=now;
 {
   elapsed+=dt;
   lightArms.rotation.y=elapsed*.7;
   material.uniforms.transitionGlow.value=THREE.MathUtils.damp(material.uniforms.transitionGlow.value,transition&&!transition.reforming?1:0,3,dt);
   if(transition){
     transition.elapsed+=dt;
     if(transition.elapsed>=2.2 && !transition.reforming){
       data.set(transition.sampled);initial.needsUpdate=true;
       lastShape=transition.file;transition.reforming=true;
       variable.material.uniforms.whirl.value=0;
     }
     if(transition.elapsed>=transition.duration){
       const complete=transition.resolve;transition=null;complete();
     }
   }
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
   // Preserve particle scatter/reform while showing a stable studio-lit human at rest.
   group.rotation.y=solidAvatar && !garmentActive ? 0 : elapsed*.25;
 }
 if(solidAvatar) solidAvatar.visible=!transition && !garmentActive && lastShape !== 'EmperorSketchfab.obj';
 points.visible=Boolean(lastShape) && (!solidAvatar || Boolean(transition) || garmentActive);
 placeAvatarNearStage();
 alignChamber();
 positionMenus();
 if(Number.isFinite(avatarBottom) && Number.isFinite(avatarTop)) material.uniforms.garmentBounds.value.set(avatarBottom,avatarTop);
 garmentWorkflow.layout(avatarBottom,avatarTop,avatarRadius);
 variable.material.uniforms.chamberRadius.value=chamber.scale.x;
 variable.material.uniforms.chamberHeight.value=chamberHeight*chamber.scale.y;
 variable.material.uniforms.chamberBottom.value=chamber.position.y-group.position.y;
 stage?.render(dt);
 material.uniforms.focusTime.value=elapsed;
 material.uniforms.focusBase.value=chamber.position.y;
 material.uniforms.focusHeight.value=chamberHeight*chamber.scale.y;
 material.uniforms.penguinStyle.value=lastShape?.toLowerCase()==='emperorsketchfab.obj'?1:0;
 renderer.render(scene,camera);
}
requestAnimationFrame(animate);

async function revealInitialMenu(){
  positionMenus();
  entryOptions.classList.remove('menu-waiting');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  if(!reduced && entryOptions.animate){
    const animation=entryOptions.animate([
      {opacity:.2,filter:'blur(16px)'},{opacity:1,filter:'blur(0px)'}
    ],{duration:500,easing:'cubic-bezier(0.22, 1, 0.36, 1)'});
    await Promise.all([animation.finished,revealMenuItems(entryOptions)]);
  }
  entryOptions.inert=false;
}
async function initializeModels(){
  try {
    const base=import.meta.env.BASE_URL;
    const response=await fetch(`${base}models.json`);
    if(!response.ok) throw new Error(`Model list unavailable (${response.status}).`);
    const manifest=await response.json();
    if(!Array.isArray(manifest.models)) throw new Error('Invalid model list.');
    shapeEntries.push(...manifest.models.filter(file=>typeof file==='string' && /\.obj$/i.test(file))
      .map(file=>({file,url:`${base}assets-obj/${encodeURIComponent(file)}`})));
    const defaultShape=shapeEntries.find(entry=>entry.file.toLowerCase()==='emperorsketchfab.obj');
    if(!defaultShape) throw new Error('Penguin avatar not found in assets-obj.');
    await applyShape(defaultShape.file);
    revealInitialMenu();preloadSelectableAvatars();
  } catch(err) {
    notice.hidden=false;notice.textContent=`Could not load avatars: ${err.message}`;
    revealInitialMenu();
  }
}
initializeModels();
