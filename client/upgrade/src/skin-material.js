import * as THREE from 'three';

// Artistic sRGB preview colours, not calibrated measurements or a diagnostic skin type.
export const SKIN_TONES = [
  ['Very Fair / Porcelain', [['Cool','#f3d4c9'],['Neutral','#efd0bc']]],
  ['Fair / Ivory', [['Warm','#e9c3a5'],['Cool','#e8c3b8'],['Neutral','#e8c7b2']]],
  ['Light / Beige', [['Neutral','#dcb095'],['Peach','#e4ad97']]],
  ['Light-Medium / Olive', [['Golden','#c99a72'],['Olive','#bc9872']]],
  ['Medium / Honey & Tan', [['Warm','#b47b58'],['Neutral','#ab7b60']]],
  ['Medium-Deep / Caramel & Amber', [['Golden','#9d6847'],['Red','#945a48']]],
  ['Deep / Bronze & Chestnut', [['Rich Warm','#7d4a32'],['Neutral','#714936']]],
  ['Very Deep / Espresso & Ebony', [['Cool','#44312e'],['Neutral','#372821'],['Warm','#4d3024']]],
];
export const DEFAULT_SKIN = '#ab7b60';

export function makeSkinMaterial() {
  // Three.js has no full subsurface transport for MeshPhysicalMaterial. This is a
  // restrained real-time approximation, with diffuse wrap and procedural pores.
  const material = new THREE.MeshPhysicalMaterial({color: DEFAULT_SKIN, roughness: 0.68,
    metalness: 0, sheen: 0.16, sheenRoughness: 0.85, sheenColor: new THREE.Color('#dfb7a1')});
  material.onBeforeCompile = shader => {
    shader.vertexShader = shader.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vSkinCoord;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvSkinCoord = position;');
    shader.fragmentShader = shader.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vSkinCoord;')
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        float pore = fract(sin(dot(floor(vSkinCoord * 160.0), vec3(12.9898,78.233,37.719))) * 43758.5453);
        normal = normalize(normal + vec3(dFdx(pore), dFdy(pore), 0.0) * 0.012);`)
      .replace('#include <lights_fragment_end>', `#include <lights_fragment_end>
        reflectedLight.indirectDiffuse += diffuseColor.rgb * 0.035;`);
  };
  material.customProgramCacheKey = () => 'fitme-skin-v1';
  return material;
}
