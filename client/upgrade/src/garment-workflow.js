import * as THREE from 'three';
import { materials, neutralPalette } from './garment-data.js';

const zoneNames=['Upper outerwear','Upper innerwear','Lower outerwear','Lower innerwear'];
const $=selector=>document.querySelector(selector);
const element=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;};

// A visual prototype: all selections remain in this page session only.
export function createGarmentWorkflow({camera,canvas,group,onRegionsChange}) {
  const panel=$('#garment-panel'), zones=$('#garment-zones');
  const zoneButtons=[...zones.querySelectorAll('[data-zone]')];
  const search=$('#garment-search'), suggestions=$('#garment-suggestions');
  const editor=$('#garment-editor'), options=$('#garment-options');
  const palette=$('#garment-palette'), fabric=$('#garment-fabric');
  const status=$('#garment-status'), hint=$('#garment-hint');
  const entries=materials.flatMap((material,index)=>material.garments.map(name=>({name,material:index})))
    .sort((a,b)=>a.name.localeCompare(b.name));
  const shuffled=[...neutralPalette].sort(()=>Math.random()-.5);
  const slots=zoneNames.map((name,index)=>({name,color:shuffled[index].hex,selected:false,garment:null,material:0,fabricIndex:0}));
  const fabricChoices=materials.map(material=>material.fabric.split(/,\s*(?![^()]*\))/));
  let active=false,current=-1;

  fabric.replaceChildren(...materials.map((material,index)=>{
    const group=element('optgroup');group.label=material.category;
    fabricChoices[index].forEach((name,fabricIndex)=>{
      const option=element('option',name);option.value=`${index}:${fabricIndex}`;group.append(option);
    });
    return group;
  }));
  function notify(){
    onRegionsChange({active,colors:slots.map(slot=>slot.color),selected:slots.map(slot=>slot.selected)});
    $('#garment-count').textContent=`${slots.filter(slot=>slot.selected).length} / 4`;
    zoneButtons.forEach((button,index)=>button.setAttribute('aria-pressed',String(slots[index].selected)));
  }
  function renderSpecs(slot){
    const material=materials[slot.material];
    const pairs=[['Fabric',fabricChoices[slot.material][slot.fabricIndex]],['Fibre',material.fibre],['Weight',material.gsm],['Drape',material.drape],['Stretch',material.stretch],['Care',material.care],['Typical use',material.use]];
    const list=$('#fabric-specs');list.replaceChildren();
    for(const [key,value] of pairs)list.append(element('dt',key),element('dd',value));
  }
  function renderPalette(slot){
    palette.replaceChildren();
    for(const color of neutralPalette){
      const button=element('button');button.type='button';button.className='palette-swatch';
      button.style.setProperty('--swatch',color.hex);button.title=color.name;
      button.setAttribute('aria-label',color.name);button.setAttribute('aria-pressed',String(slot.color===color.hex));
      button.addEventListener('click',()=>{slot.color=color.hex;renderPalette(slot);notify();});
      palette.append(button);
    }
  }
  function renderOptions(slot){
    options.hidden=!slot.garment;
    if(!slot.garment)return;
    renderPalette(slot);fabric.value=`${slot.material}:${slot.fabricIndex}`;renderSpecs(slot);
  }
  function chooseZone(index){
    if(!active)return;
    current=index;const slot=slots[index];slot.selected=true;
    editor.hidden=false;hint.hidden=true;
    $('#garment-region-name').textContent=slot.name;
    search.value=slot.garment?.name||'';suggestions.replaceChildren();
    renderOptions(slot);status.textContent='';notify();
    search.focus({preventScroll:true});
  }
  zoneButtons.forEach((button,index)=>button.addEventListener('click',()=>chooseZone(index)));
  search.addEventListener('input',()=>{
    if(current<0)return;
    const slot=slots[current], query=search.value.trim().toLocaleLowerCase();
    slot.garment=null;renderOptions(slot);suggestions.replaceChildren();status.textContent='';
    if(query.replace(/[^\p{L}]/gu,'').length<3)return;
    const matches=entries.filter(entry=>entry.name.toLocaleLowerCase().includes(query)).slice(0,8);
    if(!matches.length){suggestions.append(element('p','No matching garments.'));return;}
    for(const entry of matches){
      const button=element('button');button.type='button';button.className='garment-suggestion';
      const text=element('span',entry.name);button.append(text);
      button.addEventListener('click',()=>{
        slot.garment=entry;slot.material=entry.material;slot.fabricIndex=0;search.value=entry.name;
        suggestions.replaceChildren();renderOptions(slot);notify();
      });
      suggestions.append(button);
    }
  });
  fabric.addEventListener('change',()=>{
    if(current<0)return;
    const [materialIndex,fabricIndex]=fabric.value.split(':').map(Number);
    slots[current].material=materialIndex;slots[current].fabricIndex=fabricIndex;renderSpecs(slots[current]);
  });
  $('#garment-remove').addEventListener('click',()=>{
    if(current<0)return;
    slots[current].selected=false;slots[current].garment=null;current=-1;
    editor.hidden=true;hint.hidden=false;search.value='';suggestions.replaceChildren();status.textContent='';notify();
  });
  $('#fit-it').addEventListener('click',()=>{
    const selected=slots.filter(slot=>slot.selected);
    if(!selected.length){status.textContent='Select at least one area on the avatar.';return;}
    if(selected.some(slot=>!slot.garment)){status.textContent='Choose a garment for each selected area.';return;}
    status.textContent=$('#walk-video').checked
      ? 'Selections kept for this session. A 15-second plain-road video is requested; video generation is not connected.'
      : 'Selections kept for this session. Fitting is not connected.';
  });
  const point=new THREE.Vector3();
  function project(x,y,rect){
    point.set(x,y,0).project(camera);
    return {x:(point.x+1)*rect.width*.5,y:(1-point.y)*rect.height*.5};
  }
  return {
    activate(){
      active=true;current=-1;
      const colors=[...neutralPalette].sort(()=>Math.random()-.5);
      slots.forEach((slot,index)=>{slot.color=colors[index].hex;slot.selected=false;slot.garment=null;slot.material=0;slot.fabricIndex=0;});
      zones.hidden=false;editor.hidden=true;hint.hidden=false;search.value='';suggestions.replaceChildren();
      $('#walk-video').checked=false;status.textContent='Avatar ready. Choose 1–4 garments.';notify();
    },
    deactivate(){active=false;zones.hidden=true;notify();},
    layout(bottom,top,radius){
      if(!active || !Number.isFinite(bottom) || !Number.isFinite(top) || !Number.isFinite(radius))return;
      const rect=canvas.getBoundingClientRect();if(!rect.width||!rect.height)return;
      const height=top-bottom, neck=bottom+height*.82, waist=bottom+height*.48, feet=bottom+height*.02;
      const left=project(-radius,0,rect).x, middle=project(0,0,rect).x, right=project(radius,0,rect).x;
      const upper=project(0,group.position.y+neck,rect).y, split=project(0,group.position.y+waist,rect).y, lower=project(0,group.position.y+feet,rect).y;
      const boxes=[[left,upper,middle-left,split-upper],[middle,upper,right-middle,split-upper],
        [left,split,middle-left,lower-split],[middle,split,right-middle,lower-split]];
      zoneButtons.forEach((button,index)=>{
        const [x,y,w,h]=boxes[index];
        Object.assign(button.style,{left:`${x}px`,top:`${y}px`,width:`${Math.max(0,w)}px`,height:`${Math.max(0,h)}px`});
      });
    }
  };
}
