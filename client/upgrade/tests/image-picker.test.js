import {test} from 'node:test';
import assert from 'node:assert/strict';
import {imagePicker} from '../src/image-picker.js';

class Element extends EventTarget {
  constructor(tag){super();this.tag=tag;this.children=[];this.value='';this.disabled=false;this.open=false;this.attrs={};this.classList={add(){},remove(){}};}
  setAttribute(k,v){this.attrs[k]=v;}
  getAttribute(k){return this.attrs[k];}
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=[...items];}
  showModal(){this.open=true;}
  close(){this.open=false;this.dispatchEvent(new Event('close'));}
  focus(){}
  click(){if(!this.disabled)this.dispatchEvent(new Event('click'));}
}
globalThis.document={createElement:tag=>new Element(tag)};
function setup(){
  const container=new Element('div');container.setAttribute('aria-label','Choose avatar');
  const select=new Element('select');select.selectedOptions=[{textContent:'Choose'}];
  const picker=imagePicker({container,select,imageFor:()=>null,labelFor:r=>r.label,emptyText:'Empty'});
  return {container,select,picker};
}
test('popup browses one item and only commits on select',()=>{
  const {container,select,picker}=setup();
  picker.render([{value:'a',label:'First'},{value:'b',label:'Second'}]);
  const [trigger,dialog]=container.children;
  trigger.click();assert.equal(dialog.open,true);
  const [close,title,picture,name,count,controls,choose]=dialog.children;
  assert.equal(name.textContent,'First');assert.equal(count.textContent,'1 / 2');
  controls.children[2].click();assert.equal(name.textContent,'Second');
  assert.equal(select.value,'');
  choose.click();assert.equal(select.value,'b');assert.equal(trigger.textContent,'Second');assert.equal(dialog.open,false);
  trigger.click();controls.children[0].click();close.click();assert.equal(select.value,'b');
});
test('range navigates and locked and empty pickers cannot open',()=>{
  const {container,select,picker}=setup();
  picker.render([{value:'a',label:'First'},{value:'b',label:'Second'}]);
  const [trigger,dialog]=container.children;trigger.click();
  const controls=dialog.children[5];controls.children[1].value='1';controls.children[1].dispatchEvent(new Event('input'));
  assert.equal(dialog.children[3].textContent,'Second');dialog.close();
  select.value='a';picker.setDisabled(true);assert.equal(trigger.disabled,true);assert.equal(trigger.textContent,'First');
  picker.setDisabled(false);select.value='';picker.render([]);assert.equal(trigger.disabled,true);assert.equal(trigger.textContent,'Empty');
});
