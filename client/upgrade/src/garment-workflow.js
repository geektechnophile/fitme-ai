const $=selector=>document.querySelector(selector);
export function createGarmentWorkflow({onRegionsChange,onFit}) {
  const select=$('#outfit-select'), search=$('#outfit-search'), status=$('#garment-status');
  let catalogue=[], active=false;
  function render() {
    const selected=select.value, term=search.value.trim().toLowerCase();
    select.replaceChildren(new Option('Choose an outfit',''));
    for(const row of catalogue.filter(row=>`${row.name} ${row.outfit_id}`.toLowerCase().includes(term))) {
      select.add(new Option(row.name || row.outfit_id,row.outfit_id));
    }
    select.value=[...select.options].some(o=>o.value===selected)?selected:'';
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
      active=true;$('#garment-zones').hidden=true;$('#walk-video').checked=false;
      $('#garment-count').textContent='0 / 1';status.textContent='Loading catalogue…';
      onRegionsChange({active:false,colors:[],selected:[]});
      try {
        const response=await fetch('/api/gallery');if(!response.ok)throw new Error('Could not load the catalogue.');
        catalogue=await response.json();render();status.textContent='Select one outfit.';
      } catch(error){status.textContent=error.message;}
    },
    deactivate(){active=false;$('#garment-zones').hidden=true;onRegionsChange({active:false,colors:[],selected:[]});},
    layout(){}
  };
}
