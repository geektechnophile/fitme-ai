import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { createPipelineGuide, pipelineGuideText } from './pipeline-guide.js';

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
const dialog=$('#result-dialog'), content=$('#result-content');let stopViewer=()=>{}, logTimer=null, activeLog=null, logGeneration=0, lastLogSnapshot=null;
$('#result-close').addEventListener('click',()=>dialog.close());
dialog.addEventListener('close',()=>{activeLog=null;logGeneration++;clearTimeout(logTimer);stopViewer();stopViewer=()=>{};content.replaceChildren();});
$('#submitted-close').addEventListener('click',()=>$('#submitted-dialog').close());
$('#notification-trigger').addEventListener('click',()=>{const panel=$('#notification-panel');panel.hidden=!panel.hidden;$('#notification-trigger').setAttribute('aria-expanded',String(!panel.hidden));if(!panel.hidden)refresh();});
async function showOutput(id,file){
  activeLog=null;logGeneration++;clearTimeout(logTimer);stopViewer();content.replaceChildren();$('#result-title').textContent=file;
  if(!dialog.open)dialog.showModal();const url=`/api/jobs/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(file)}`;
  if(/\.(svg|png|jpe?g|webp)$/i.test(file)){const image=document.createElement('img');image.src=url;image.alt=`Preview of ${file}`;image.className='pipeline-output-image';content.append(image);return;}
  if(!file.endsWith('.glb')&&!file.endsWith('.mp4')){const link=document.createElement('a');link.href=url;link.target='_blank';link.rel='noopener';link.textContent=`Open ${file}`;content.append(link);return;}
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
async function showLog(id, background=false){
  if(!/^[A-Za-z0-9_-]+$/.test(id))throw new Error('Enter a valid job ID.');
  if(!background){activeLog=id;logGeneration++;lastLogSnapshot=null;clearTimeout(logTimer);}
  const generation=logGeneration;
  const encoded=encodeURIComponent(id);
  const [log,job,diagnostics]=await Promise.all([
    api(`/api/jobs/${encoded}/log`),api(`/api/jobs/${encoded}`),
    api('/api/upgrade/diagnostics').catch(()=>null)
  ]);
  if(activeLog!==id||generation!==logGeneration)return;
  const schedule=()=>{if(['QUEUED','RUNNING'].includes(log.status))logTimer=setTimeout(async function retry(){
    if(activeLog!==id||generation!==logGeneration)return;
    try{await showLog(id,true);}catch{if(activeLog===id&&generation===logGeneration)logTimer=setTimeout(retry,5000);}
  },5000);};
  const snapshot=JSON.stringify([log,job,diagnostics]);
  if(background&&snapshot===lastLogSnapshot){schedule();return;}
  lastLogSnapshot=snapshot;
  const scrollTop=dialog.scrollTop;
  stopViewer();stopViewer=()=>{};content.replaceChildren();
  $('#result-title').textContent='Pipeline log';
  const lines=[`Job: ${id}`,`Status: ${log.status}`,`Template: ${log.template || 'job'}`];
  lines.push('', 'Recorded operations:');
  if(log.seconds!=null)lines.push(`Total: ${log.seconds}s`);
  for(const step of log.steps||[]){
    lines.push('',`${step.n}. ${step.title} — ${step.status}`,`   ${step.detail||''}`);
    for(const item of step.items||[])lines.push(`   ${item.source}: ${item.label}`);
    for(const error of step.errors||[])lines.push(`   ERROR: ${error}`);
  }
  if(log.errors?.length)lines.push('','Errors:',...log.errors);
  if(log.recommendations?.length)lines.push('','Suggested fixes:',...log.recommendations);
  if(diagnostics){
    lines.push('','Current server dependency check:',`Python ${diagnostics.python}`);
    for(const dep of diagnostics.dependencies||[])lines.push(`${dep.present?'Present':'MISSING'}: ${dep.module} (${dep.package})`);
    lines.push(diagnostics.note||'',`Install from server directory: ${diagnostics.install}`);
  }
  lines.push('','Raw event stream:');
  for(const event of job.events||[])lines.push(`${event.at??''}  ${event.status}  ${event.detail||''}`);
  const text=lines.join('\n');
  const copyText=[pipelineGuideText(log.stage_guide), text].filter(Boolean).join('\n\n');
  const actions=document.createElement('div');actions.className='pipeline-actions';
  const copy=document.createElement('button');copy.type='button';copy.textContent='Copy log';
  copy.addEventListener('click',async()=>{
    try{await navigator.clipboard.writeText(copyText);copy.textContent='Copied';}
    catch{copy.textContent='Select the log text to copy';}
  });
  const reload=document.createElement('button');reload.type='button';reload.textContent='Refresh';
  reload.addEventListener('click',()=>showLog(id).catch(error=>{reload.textContent=error.message;}));
  actions.append(copy,reload);
  const pre=document.createElement('pre');pre.className='pipeline-text';pre.textContent=text;
  content.append(actions);
  if(log.stage_guide?.length)content.append(createPipelineGuide(log.stage_guide,document,file=>showOutput(id,file)));
  const details=document.createElement('details'), summary=document.createElement('summary');summary.textContent='Recorded operations and diagnostics';details.append(summary,pre);
  content.append(details);if(!dialog.open)dialog.showModal();
  if(background)dialog.scrollTop=scrollTop;
  schedule();
}
$('#find-job').addEventListener('submit',async event=>{
  event.preventDefault();const error=$('#find-job-error');error.textContent='';
  try{await showLog($('#find-job-id').value.trim());}catch(e){error.textContent=e.message;}
});
async function refresh(){
  const list=$('#notification-list');
  await Promise.all(tracked.map(async entry=>{try{entry.job=await api(`/api/jobs/${encodeURIComponent(entry.id)}`);entry.status=entry.job.status;}catch{entry.job=null;}}));
  save();list.replaceChildren();$('#notification-count').textContent=tracked.filter(e=>e.status==='DONE').length||'';
  if(!tracked.length){list.textContent='No jobs submitted from this browser yet.';return;}
  for(const entry of tracked){
    const box=document.createElement('div');box.className='notification-item';
    const label=document.createElement('div');label.textContent=`${entry.kind==='avatar'?'Avatar':'Outfit'} · ${entry.status||'unavailable'}`;box.append(label);
    if(entry.job?.error){const error=document.createElement('p');error.textContent=entry.job.error;box.append(error);}
    const logButton=document.createElement('button');logButton.type='button';logButton.textContent='Pipeline log';
    logButton.addEventListener('click',()=>showLog(entry.id).catch(e=>{label.textContent=`Cannot open log: ${e.message}`;}));
    box.append(logButton,document.createElement('br'));
    for(const file of (entry.job?.artifacts||[]).filter(f=>['avatar.glb','output2.glb','output3.mp4'].includes(f))){
      const button=document.createElement('button');button.textContent=file==='output3.mp4'?'Open video':file==='output2.glb'?'Open fitted avatar':'Open avatar';button.addEventListener('click',()=>showOutput(entry.id,file));box.append(button,document.createElement('br'));
    }
    list.append(box);
  }
}
refresh();setInterval(refresh,5000);
