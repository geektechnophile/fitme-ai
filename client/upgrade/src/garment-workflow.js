import { imagePicker } from './image-picker.js';
import { matchesAvatar } from './catalogue-filter.js';
import { selectedWalk } from './walk-selection.js';
const $=selector=>document.querySelector(selector);
export function createGarmentWorkflow({onRegionsChange,onFit}) {
  const select=$('#outfit-select'), search=$('#outfit-search'), status=$('#garment-status');
  const picker=imagePicker({container:$('#outfit-picker'),select,
    imageFor:row=>row.thumbnail ? `/api/gallery/${encodeURIComponent(row.value)}/artifacts/${encodeURIComponent(row.thumbnail)}` : null,
    labelFor:row=>row.label,emptyText:'No outfits found.'});
  const video=$('#walk-video'), walkStyle=$('#walk-style'), walkField=$('#walk-style-field');
  let catalogue=[], avatar=null;
  video.addEventListener('change',()=>{walkField.hidden=!video.checked;});
  async function loadWalkStyles(){
    walkStyle.replaceChildren(new Option('Automatic for avatar',''));
    try {
      const response=await fetch('/api/upgrade/walk-styles');
      if(!response.ok)throw new Error('Could not load walk styles.');
      const rows=await response.json();
      for(const row of rows)walkStyle.add(new Option(row.name,row.id));
    } catch(error){status.textContent='Walk styles unavailable; automatic walk will be used.';}
  }
  function render() {
    const selected=select.value, term=search.value.trim().toLowerCase();
    const eligible=catalogue.filter(row=>matchesAvatar(row,avatar));
    const filtered=eligible.filter(row=>`${row.name} ${row.outfit_id}`.toLowerCase().includes(term));
    // The native select remains available for assistive technology and keyboard users.
    select.replaceChildren(new Option('Choose an outfit',''));
    for(const row of eligible)select.add(new Option(row.name || row.outfit_id,row.outfit_id));
    select.value=eligible.some(row=>row.outfit_id===selected)?selected:'';
    $('#garment-count').textContent=select.value?'1 / 1':'0 / 1';
    picker.render(filtered.map(row=>({value:row.outfit_id,label:row.name || row.outfit_id,thumbnail:row.thumbnail})));
  }
  search.addEventListener('input',render);
  select.addEventListener('change',()=>{$('#garment-count').textContent=select.value?'1 / 1':'0 / 1';});
  $('#fit-it').addEventListener('click',async()=>{
    if(!select.value){status.textContent='Choose one catalogue outfit.';return;}
    const button=$('#fit-it');button.disabled=true;status.textContent='Submitting…';
    try {await onFit(select.value,video.checked,selectedWalk(video.checked,walkStyle.value));status.textContent='Job submitted.';}
    catch(error){status.textContent=error.message;}
    finally{button.disabled=false;}
  });
  return {
    setAvatar(value){avatar=value;render();},
    async activate(){
      $('#garment-zones').hidden=true;video.checked=false;walkField.hidden=true;
      await loadWalkStyles();
      $('#garment-count').textContent='0 / 1';status.textContent='Loading catalogue…';
      onRegionsChange({active:false,colors:[],selected:[]});
      try {
        const response=await fetch('/api/gallery');if(!response.ok)throw new Error('Could not load the catalogue.');
        catalogue=await response.json();select.value='';render();status.textContent=avatar?'Select one matching outfit.':'Select an avatar to see matching outfits.';
      } catch(error){status.textContent=error.message;}
    },
    deactivate(){$('#garment-zones').hidden=true;onRegionsChange({active:false,colors:[],selected:[]});},
    layout(){}
  };
}
