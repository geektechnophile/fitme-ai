import * as THREE from 'three';

// Seven solid, chamfered disks with equal center-out radius spacing.
export function createStage(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-4.3, 4.3, 1.75, -1.75, .1, 60);
  camera.position.set(0, 8, 14); camera.lookAt(0, 0, 0);
  scene.add(new THREE.HemisphereLight(0xd4dee8, 0x3a424b, 1.45));
  const light = new THREE.DirectionalLight(0xe6f2ff, 2.1); light.position.set(-4, 10, 5); scene.add(light);
  const fill = new THREE.DirectionalLight(0xa8c8e8, .55); fill.position.set(5, 2, -5); scene.add(fill);

  // Fine, flat stipple on the faces; it is not part of the particle system.
  const grain=document.createElement('canvas'); grain.width=128; grain.height=128;
  const ctx=grain.getContext('2d'), image=ctx.createImageData(128,128);
  for(let i=0;i<image.data.length;i+=4){const v=215+Math.random()*20;image.data[i]=image.data[i+1]=image.data[i+2]=v;image.data[i+3]=255;}
  ctx.putImageData(image,0,0);
  const grainMap=new THREE.CanvasTexture(grain); grainMap.wrapS=grainMap.wrapT=THREE.RepeatWrapping; grainMap.repeat.set(8,8); grainMap.colorSpace=THREE.SRGBColorSpace;
  const face=new THREE.MeshStandardMaterial({color:0x8c96a2,roughness:.78,metalness:.16,map:grainMap});
  // Screen-aligned equivalent of the requested CSS gradient. Transparent
  // stops allow the actual page background to show through the outer ring.
  const outerFace=new THREE.ShaderMaterial({
    transparent:true, depthWrite:false,
    uniforms:{canvasLeft:{value:0},pixelRatio:{value:renderer.getPixelRatio()},viewportWidth:{value:window.innerWidth}},
    vertexShader:`void main(){gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}`,
    fragmentShader:`
      uniform float canvasLeft; uniform float pixelRatio; uniform float viewportWidth;
      void main(){
        float x=clamp((canvasLeft+gl_FragCoord.x/pixelRatio)/viewportWidth,0.0,1.0);
        float leftAlpha=.12*(1.0-clamp(x/.3,0.0,1.0));
        float rightAlpha=.08*clamp((x-.75)/.25,0.0,1.0);
        float alpha=leftAlpha+rightAlpha;
        vec3 dark=vec3(66.0,74.0,89.0)/255.0;
        vec3 color=alpha>0.0?(dark*leftAlpha+vec3(1.0)*rightAlpha)/alpha:vec3(0.0);
        gl_FragColor=vec4(color,alpha);
      }`
  });
  const seam=new THREE.MeshStandardMaterial({color:0x3a424b,roughness:.85,metalness:.1});
  const bevel=new THREE.MeshStandardMaterial({color:0xb8c4d0,roughness:.7,metalness:.18});
  const neonWall=new THREE.MeshStandardMaterial({color:0xf4faff,emissive:0xd7eeff,emissiveIntensity:1.3,roughness:.45,metalness:.05});
  const neonHalo=new THREE.MeshBasicMaterial({color:0xa8c8e8,transparent:true,opacity:.12,depthWrite:false,blending:THREE.AdditiveBlending,side:THREE.DoubleSide});
  function plate(radius, top, height, innerRadius=0, isOuter=false, gradientWall=false) {
    const chamfer=.025;
    const points=innerRadius>0 ? [
      new THREE.Vector2(innerRadius,top-height),new THREE.Vector2(radius-chamfer,top-height),
      new THREE.Vector2(radius,top-height+chamfer),new THREE.Vector2(radius,top-chamfer),
      new THREE.Vector2(radius-chamfer,top),new THREE.Vector2(innerRadius+chamfer,top),
      new THREE.Vector2(innerRadius,top-chamfer),new THREE.Vector2(innerRadius,top-height)
    ] : [new THREE.Vector2(0,top-height),new THREE.Vector2(radius-chamfer,top-height),new THREE.Vector2(radius,top-height+chamfer),new THREE.Vector2(radius,top-chamfer),new THREE.Vector2(radius-chamfer,top),new THREE.Vector2(0,top)];
    const result=new THREE.Group();scene.add(result);
    const mesh=new THREE.Mesh(new THREE.LatheGeometry(points,128),isOuter?outerFace:face);result.add(mesh);
    // An open cylinder covers only the outside wall, leaving the upper face matte.
    const wallHeight=Math.max(.001,height-2*chamfer);
    const wall=new THREE.Mesh(new THREE.CylinderGeometry(radius+.001,radius+.001,wallHeight,128,1,true),(isOuter||gradientWall)?outerFace:neonWall);
    wall.position.y=top-height*.5;result.add(wall);
    const wallHalo=new THREE.Mesh(new THREE.CylinderGeometry(radius+.008,radius+.008,wallHeight+.018,128,1,true),neonHalo);
    wallHalo.position.y=wall.position.y;if(!isOuter&&!gradientWall) result.add(wallHalo);
    const rim=new THREE.Mesh(new THREE.TorusGeometry(radius-.012,.009,8,128),bevel);rim.rotation.x=Math.PI/2;rim.position.y=top-.007;if(!isOuter) result.add(rim);
    if(innerRadius>0){
      const inside=new THREE.Mesh(new THREE.TorusGeometry(innerRadius+.01,.012,8,128),seam);
      inside.rotation.x=Math.PI/2;inside.position.y=top-.012;if(!isOuter) result.add(inside);
    } else {
      const dark=new THREE.Mesh(new THREE.CylinderGeometry(radius+.025,radius+.025,.025,128),seam);
      dark.position.y=top-height+.007;result.add(dark);
    }
    return result;
  }
  const R=4;
  // Preserve the current first and second radii, then repeat that same
  // radial difference for every remaining ring.
  const centerRadius=.14, formerRatio=Math.pow(1/centerRadius,1/6);
  const spacing=centerRadius*(formerRatio-1);
  const radii=Array.from({length:7},(_,i)=>centerRadius+i*spacing).reverse();
  radii[0]=1; // Extend the stationary outer lip toward the surrounding floor.
  // Outer-to-inner indices 0–5 are rings 7–2; index 6 is the center plate.
  const plates=radii.map((r,i)=>{
    const height=.09*1.8*3*(i>=5?1.5:.5);
    // Keep both rings on the same X/Z axis and align the center plate close
    // to the second ring's resting surface, avoiding a perspective offset.
    const top=i===6 ? -.12+5*.045+.02 : -.12+i*.045;
    return plate(R*r,top,height*(i===6?.4536:1)*2/3,i<6?R*radii[i+1]+.025:0,i===0,i===1);
  });
  let motionTime=0;
  return {
    resize(){const rect=canvas.getBoundingClientRect();if(rect.width>0&&rect.height>0)renderer.setSize(rect.width,rect.height,false);outerFace.uniforms.canvasLeft.value=rect.left;outerFace.uniforms.viewportWidth.value=window.innerWidth;outerFace.uniforms.pixelRatio.value=renderer.getPixelRatio();},
    render(dt){
      // The center and outermost rings stay fixed; rings 2–6 retain their staggered motion.
      motionTime+=dt;
      for(let i=1;i<6;i++) plates[i].position.y=Math.sin(motionTime*1.2+i*.7)*.105;
      renderer.render(scene,camera);
    },
    centerRadiusPixels(){
      // Orthographic projection preserves the horizontal radius at any depth.
      return canvas.getBoundingClientRect().width * (R * centerRadius) / (camera.right-camera.left);
    },
    centerScreenY(){
      // Screen position of the top of the smallest (center) plate.
      const rect=canvas.getBoundingClientRect();
      const point=new THREE.Vector3(0,-.12+5*.045+.02,0).project(camera);
      return rect.top+(1-point.y)*rect.height*.5;
    }
  };
}
