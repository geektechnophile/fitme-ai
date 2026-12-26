import { imagePicker } from './image-picker.js';
const $=selector=>document.querySelector(selector);
export function createGarmentWorkflow({onRegionsChange,onFit}) {
  const select=$('#outfit-select'), search=$('#outfit-search'), status=$('#garment-status');
  const picker=imagePicker({container:$('#outfit-picker'),select,
    imageFor:row=>row.thumbnail ? `/api/gallery/${encodeURIComponent(row.value)}/artifacts/${encodeURIComponent(row.thumbnail)}` : null,
    labelFor:row=>row.label,emptyText:'No outfits found.'});
  let catalogue=[];
  function render() {
    const selected=select.value, term=search.value.trim().toLowerCase();
    const filtered=catalogue.filter(row=>`${row.name} ${row.outfit_id}`.toLowerCase().includes(term));
    // The native select remains available for assistive technology and keyboard users.
    select.replaceChildren(new Option('Choose an outfit',''));
    for(const row of catalogue)select.add(new Option(row.name || row.outfit_id,row.outfit_id));
    select.value=selected;
    picker.render(filtered.map(row=>({value:row.outfit_id,label:row.name || row.outfit_id,thumbnail:row.thumbnail})));
  }
  search.addEventListener('input',render);
  select.addEventListener('change',()=>{$('#garment-count').textContent=select.value?'1 / 1':'0 / 1';});
  $('#fit-it').addEventListener('click',async()=>{
    if(!select.value){status.textContent='Choose one catalogue outfit.';return;}
    const button=$('#fit-it');button.disabled=true;status.textContent='Submitting…';
    try {await onFit(select.value,$('#walk-video').checked);status.textContent='Job submitted.';}
    catch(error){status.textContent=error.message;}
    finally{button.disabled=false;}
  });
  return {
    async activate(){
      $('#garment-zones').hidden=true;$('#walk-video').checked=false;
      $('#garment-count').textContent='0 / 1';status.textContent='Loading catalogue…';
      onRegionsChange({active:false,colors:[],selected:[]});
      try {
        const response=await fetch('/api/gallery');if(!response.ok)throw new Error('Could not load the catalogue.');
        catalogue=await response.json();select.value='';render();status.textContent='Select one outfit.';
      } catch(error){status.textContent=error.message;}
    },
    deactivate(){$('#garment-zones').hidden=true;onRegionsChange({active:false,colors:[],selected:[]});},
    layout(){}
  };
}
