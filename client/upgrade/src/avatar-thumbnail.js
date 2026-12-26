import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';

// A single short-lived offscreen renderer is shared by sequential thumbnail jobs.
const cache=new Map();
let queue=Promise.resolve();
function thumbnail(key, load){
  if(cache.has(key))return cache.get(key);
  const work=queue.then(async()=>{
    let renderer, model;
    try {
      model=await load();
      const bounds=new THREE.Box3().setFromObject(model), size=bounds.getSize(new THREE.Vector3()), center=bounds.getCenter(new THREE.Vector3());
      const extent=Math.max(size.x,size.y,size.z);
      if(!Number.isFinite(extent)||extent<=0)throw new Error('Empty model');
      model.position.sub(center);
      const scene=new THREE.Scene();scene.add(model);scene.add(new THREE.HemisphereLight(0xffffff,0x8a94a0,2));
      const light=new THREE.DirectionalLight(0xffffff,2);light.position.set(2,3,4);scene.add(light);
      const camera=new THREE.PerspectiveCamera(35,1,.01,extent*100);camera.position.set(0,0,extent*2.6);camera.lookAt(0,0,0);
      renderer=new THREE.WebGLRenderer({alpha:true,antialias:true,preserveDrawingBuffer:true});
      renderer.setSize(144,144,false);renderer.render(scene,camera);
      return renderer.domElement.toDataURL('image/png');
    } catch {return null;}
    finally {
      model?.traverse(node=>{node.geometry?.dispose();(Array.isArray(node.material)?node.material:[node.material]).filter(Boolean).forEach(m=>{for(const v of Object.values(m))if(v?.isTexture)v.dispose();m.dispose();});});
      renderer?.dispose();renderer?.forceContextLoss();
    }
  });
  queue=work.catch(()=>null);cache.set(key,work);return work;
}

export function avatarThumbnail(id){
  return thumbnail(`avatar:${id}`,async()=>(await new GLTFLoader().loadAsync(`/api/avatars/${encodeURIComponent(id)}/artifacts/avatar.glb`)).scene);
}
export function presetThumbnail(file){
  return thumbnail(`preset:${file}`,()=>new OBJLoader().loadAsync(`${import.meta.env.BASE_URL}assets-obj/${encodeURIComponent(file)}`));
}
