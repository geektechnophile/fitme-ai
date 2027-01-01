// One item at a time in an accessible, touch-friendly popup, backed by a select.
export function imagePicker({container, select, imageFor, labelFor, emptyText}) {
  let rows=[], index=0, locked=false, generation=0;
  const trigger=document.createElement('button');
  trigger.type='button';trigger.className='picker-trigger';trigger.setAttribute('aria-haspopup','dialog');
  const dialog=document.createElement('dialog');dialog.className='picker-dialog';
  const title=document.createElement('h2');title.textContent=container.getAttribute('aria-label') || 'Choose an item';
  const close=document.createElement('button');close.type='button';close.className='picker-close';close.textContent='×';close.setAttribute('aria-label','Close');
  const picture=document.createElement('div');picture.className='picker-popup-image placeholder';
  const name=document.createElement('p');name.className='picker-popup-name';name.setAttribute('aria-live','polite');
  const count=document.createElement('output');count.className='picker-count';
  const controls=document.createElement('div');controls.className='picker-controls';
  const prev=document.createElement('button');prev.type='button';prev.textContent='‹';prev.setAttribute('aria-label','Previous item');
  const range=document.createElement('input');range.type='range';range.min='0';range.step='1';range.setAttribute('aria-label','Browse items');
  const next=document.createElement('button');next.type='button';next.textContent='›';next.setAttribute('aria-label','Next item');
  const choose=document.createElement('button');choose.type='button';choose.className='picker-choose';choose.textContent='Select';
  controls.append(prev,range,next);dialog.append(close,title,picture,name,count,controls,choose);container.replaceChildren(trigger,dialog);
  function updateTrigger(){
    const selected=rows.find(row=>row.value===select.value);
    const selectedText=selected ? labelFor(selected) : select.selectedOptions?.[0]?.textContent;
    trigger.textContent=selected && select.value ? selectedText : (select.value && selectedText ? selectedText : (rows.length ? 'Browse and select  ›' : emptyText));
    trigger.disabled=locked || !rows.length;trigger.title=locked ? 'Current avatar locked' : 'Open selection';
  }
  function show(){
    const row=rows[index]; if(!row)return;
    const version=++generation;
    name.textContent=labelFor(row);count.textContent=`${index+1} / ${rows.length}`;
    range.max=String(rows.length-1);range.value=String(index);range.setAttribute('aria-valuetext', `${index+1} of ${rows.length}: ${labelFor(row)}`);
    prev.disabled=index===0;next.disabled=index===rows.length-1;
    picture.replaceChildren();picture.classList.add('placeholder');
    Promise.resolve().then(()=>imageFor(row)).then(url=>{
      if(!url||version!==generation||!dialog.open)return;
      const img=document.createElement('img');img.alt='';
      img.onload=()=>{if(version===generation)picture.classList.remove('placeholder');};
      img.onerror=()=>img.remove();img.src=url;picture.append(img);
    }).catch(()=>{});
  }
  function move(i){index=Math.max(0,Math.min(rows.length-1,i));show();}
  trigger.addEventListener('click',()=>{if(!rows.length||locked)return;index=Math.max(0,rows.findIndex(row=>row.value===select.value));dialog.showModal();show();});
  close.addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{generation++;trigger.focus();});
  prev.addEventListener('click',()=>move(index-1));next.addEventListener('click',()=>move(index+1));
  range.addEventListener('input',()=>move(Number(range.value)));
  dialog.addEventListener('keydown',event=>{if(event.target === range)return;if(event.key==='ArrowLeft'){event.preventDefault();move(index-1);}else if(event.key==='ArrowRight'){event.preventDefault();move(index+1);}});
  choose.addEventListener('click',()=>{
    const row=rows[index];if(!row)return;
    select.value=row.value;select.dispatchEvent(new Event('change',{bubbles:true}));dialog.close();
  });
  let startX=null;
  picture.addEventListener('touchstart',event=>{startX=event.touches[0]?.clientX ?? null;},{passive:true});
  picture.addEventListener('touchend',event=>{const x=event.changedTouches[0]?.clientX;if(startX!==null&&x!==undefined&&Math.abs(x-startX)>45)move(index+(x<startX?1:-1));startX=null;},{passive:true});
  select.addEventListener('change',updateTrigger);
  return {
    render(items){rows=items;index=0;if(dialog.open){if(rows.length)show();else dialog.close();}updateTrigger();},
    sync:updateTrigger,
    setDisabled(disabled){locked=disabled;updateTrigger();},
  };
}
