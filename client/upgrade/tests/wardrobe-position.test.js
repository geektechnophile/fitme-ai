import {test} from 'node:test';
import assert from 'node:assert/strict';
import {wardrobePosition} from '../src/wardrobe-position.js';

const mainRect={left:0,top:0,width:1000,height:700};
const canvasRect={left:0,top:0,right:740};
test('panel tracks lid height and stays in the rail right of the avatar',()=>{
  const a=wardrobePosition({lidX:500,lidY:125,canvasRect,mainRect,panelWidth:236});
  assert.deepEqual(a,{left:748,top:125,maxHeight:567});
  const b=wardrobePosition({lidX:500,lidY:260,canvasRect,mainRect,panelWidth:236});
  assert.equal(b.top,260);
  assert.equal(b.left,748);
});
test('short screens keep a scrollable on-screen panel',()=>{
  const result=wardrobePosition({lidX:10,lidY:500,canvasRect,mainRect:{...mainRect,height:200},panelWidth:236});
  assert.equal(result.top,152);
  assert.equal(result.maxHeight,40);
});
test('uses viewport offsets when main and canvas are not at origin',()=>{
  const result=wardrobePosition({lidX:20,lidY:50,canvasRect:{left:30,top:70,right:770},mainRect:{left:30,top:20,width:1000,height:700},panelWidth:236});
  assert.equal(result.left,748);
  assert.equal(result.top,100);
});
