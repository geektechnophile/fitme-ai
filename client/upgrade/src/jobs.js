import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const $=selector=>document.querySelector(selector);
const key='fitme-upgrade-jobs-v1';
let tracked=[];
try {tracked=JSON.parse(localStorage.getItem(key)||'[]');if(!Array.isArray(tracked))tracked=[];} catch {}
function save(){try{localStorage.setItem(key,JSON.stringify(tracked.map(({id,kind,avatarId,status})=>({id,kind,avatarId,status}))));}catch{}}
export async function api(url,options={}){
  const response=await fetch(url,options);let data;
  try{data=await response.json();}catch{throw new Error(`Server error (${response.status})`);}
  if(!response.ok)throw new Error(data.error||data.message||`Server error (${response.status})`);
  return data;
}
export function post(url,data){return api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});}
export function track(job,kind){tracked.unshift({id:job.job_id,kind,avatarId:job.avatar_id||null,status:'RUNNING'});save();refresh();$('#submitted-dialog').showModal();}
export async function waitForJob(id){
  for(;;){
    const job=await api(`/api/jobs/${encodeURIComponent(id)}`);
    if(job.status==='DONE')return job;
    if(['BROKE','REFUSED','NEEDS_REVIEW','CANCELLED'].includes(job.status))throw new Error(job.error||`Avatar job ${job.status.toLowerCase()}.`);
    await new Promise(resolve=>setTimeout(resolve,2500));
  }
}
const dialog=$('#result-dialog'), content=$('#result-content');let stopViewer=()=>{};
$('#result-close').addEventListener('click',()=>dialog.close());
dialog.addEventListener('close',()=>{stopViewer();stopViewer=()=>{};content.replaceChildren();});
$('#submitted-close').addEventListener('click',()=>$('#submitted-dialog').close());
$('#notification-trigger').addEventListener('click',()=>{const panel=$('#notification-panel');panel.hidden=!panel.hidden;$('#notification-trigger').setAttribute('aria-expanded',String(!panel.hidden));if(!panel.hidden)refresh();});
async function showOutput(id,file){
  stopViewer();content.replaceChildren();$('#result-title').textContent=file.endsWith('.mp4')?'Ramp walk':'Avatar output';
  dialog.showModal();const url=`/api/jobs/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(file)}`;
  if(file.endsWith('.mp4')){const video=document.createElement('video');video.controls=true;video.src=url;content.append(video);return;}
  const message=document.createElement('p');message.textContent='Loading 3D avatar…';content.append(message);
  try{
    const model=await new GLTFLoader().loadAsync(url);if(!dialog.open)return;
    const scene=new THREE.Scene();scene.background=new THREE.Color(0xe8edf2);scene.add(model.scene);
    const box=new THREE.Box3().setFromObject(model.scene),size=box.getSize(new THREE.Vector3()),center=box.getCenter(new THREE.Vector3());
    model.scene.position.sub(center);const extent=Math.max(size.x,size.y,size.z)||1;
    const camera=new THREE.PerspectiveCamera(35,1,.01,extent*100);camera.position.set(0,0,extent*2.5);camera.lookAt(0,0,0);
    scene.add(new THREE.HemisphereLight(0xffffff,0x667788,2));const light=new THREE.DirectionalLight(0xffffff,2);light.position.set(2,4,5);scene.add(light);
    const renderer=new THREE.WebGLRenderer({antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.setSize(600,400);camera.aspect=1.5;camera.updateProjectionMatrix();message.remove();content.append(renderer.domElement);
    let frame;const animate=()=>{model.scene.rotation.y+=.004;renderer.render(scene,camera);frame=requestAnimationFrame(animate);};animate();
    stopViewer=()=>{cancelAnimationFrame(frame);model.scene.traverse(o=>{o.geometry?.dispose();if(o.material)(Array.isArray(o.material)?o.material:[o.material]).forEach(m=>m.dispose());});renderer.dispose();};
  }catch(error){message.textContent=`Cannot display this 3D output: ${error.message}`;}
}
async function refresh(){
  const list=$('#notification-list');
  await Promise.all(tracked.map(async entry=>{try{entry.job=await api(`/api/jobs/${encodeURIComponent(entry.id)}`);entry.status=entry.job.status;}catch{entry.job=null;}}));
  save();list.replaceChildren();$('#notification-count').textContent=tracked.filter(e=>e.status==='DONE').length||'';
  if(!tracked.length){list.textContent='No jobs submitted from this browser yet.';return;}
  for(const entry of tracked){
    const box=document.createElement('div');box.className='notification-item';
    const label=document.createElement('div');label.textContent=`${entry.kind==='avatar'?'Avatar':'Outfit'} · ${entry.status||'unavailable'}`;box.append(label);
    if(entry.job?.error){const error=document.createElement('p');error.textContent=entry.job.error;box.append(error);}
    for(const file of (entry.job?.artifacts||[]).filter(f=>['avatar.glb','output2.glb','output3.mp4'].includes(f))){
      const button=document.createElement('button');button.textContent=file==='output3.mp4'?'Open video':file==='output2.glb'?'Open fitted avatar':'Open avatar';button.addEventListener('click',()=>showOutput(entry.id,file));box.append(button,document.createElement('br'));
    }
    list.append(box);
  }
}
refresh();setInterval(refresh,5000);
