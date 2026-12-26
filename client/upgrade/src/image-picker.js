// A touch-friendly, keyboard-operable carousel backed by a native select.
export function imagePicker({container, select, imageFor, labelFor, emptyText}) {
  let rows=[], selected='', limit=0;
  const observers=new Set();
  const chunk=40;
  const more=document.createElement('button');
  more.type='button';more.className='picker-more';more.textContent='More →';
  more.addEventListener('click',()=>append());
  function append(){
    more.remove();
    for(const row of rows.slice(limit,limit+chunk)){
      const button=document.createElement('button');
      button.type='button';button.className='picker-card';button.dataset.value=row.value;
      button.setAttribute('aria-pressed',String(row.value===selected));
      const picture=document.createElement('span');picture.className='picker-image';
      const img=document.createElement('img');img.alt='';img.loading='lazy';
      picture.classList.add('placeholder');
      const load=()=>Promise.resolve(imageFor(row)).then(image=>{
        if(!image || !button.isConnected)return;
        img.onerror=()=>{img.remove();picture.classList.add('placeholder');};
        img.onload=()=>picture.classList.remove('placeholder');img.src=image;picture.append(img);
      }).catch(()=>{});
      if('IntersectionObserver' in window){
        const observer=new IntersectionObserver(entries=>{
          if(entries.some(entry=>entry.isIntersecting)){observer.disconnect();observers.delete(observer);load();}
        },{root:container,rootMargin:'150px'});
        observers.add(observer);observer.observe(button);
      }else load();
      const title=document.createElement('span');title.className='picker-title';title.textContent=labelFor(row);
      button.title=labelFor(row);button.append(picture,title);
      button.addEventListener('click',()=>{select.value=row.value;select.dispatchEvent(new Event('change',{bubbles:true}));});
      container.append(button);
    }
    limit+=chunk;
    if(limit<rows.length)container.append(more);
  }
  function sync(){
    selected=select.value;
    for(const card of container.querySelectorAll('.picker-card')) card.setAttribute('aria-pressed',String(card.dataset.value===selected));
  }
  select.addEventListener('change',sync);
  return {
    render(items){
      observers.forEach(observer=>observer.disconnect());observers.clear();
      rows=items;selected=select.value;limit=0;container.replaceChildren();
      if(!rows.length){const p=document.createElement('p');p.className='picker-empty';p.textContent=emptyText;container.append(p);return;}
      append();
    },
    sync,
    setDisabled(disabled){container.inert=disabled;container.classList.toggle('is-locked',disabled);},
  };
}
