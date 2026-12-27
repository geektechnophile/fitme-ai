import test from 'node:test';
import assert from 'node:assert/strict';
import { pipelineGuideText, createPipelineGuide } from '../src/pipeline-guide.js';

test('progress copy separates related activity from expected output', () => {
  const stages = [{n: 1, title: 'Avatar', input: 'Measurements', output: 'Rigged avatar', activity: {title:'Avatar',status:'running'}, actual_inputs:['Height: 170'], artifacts:[]}];
  const text = pipelineGuideText(stages);
  assert.match(text, /Related activity: Avatar — running/);
  assert.match(text, /job input: Height: 170/);
  assert.match(text, /Intended output: Rigged avatar/);
  assert.match(text, /Available output: None yet/);
  assert.equal(pipelineGuideText([]), '');
});

test('renders text safely and previews only available files', () => {
  const doc = {
    createElement(tag) { return {tag, children: [], setAttribute(key, val) {this[key] = val;}, append(...xs) {this.children.push(...xs);}, addEventListener(event, fn) {this[event]=fn;}}; },
    createTextNode(text) { return {text}; }
  };
  let selected;
  const root = createPipelineGuide([{n:1,title:'<test>',input:'source',output:'result',artifacts:['avatar.glb']}],doc,file=>selected=file);
  const body = root.children[1].children[0].children[1];
  assert.equal(body.children[0].textContent,'<test>');
  assert.equal(body.children[1].textContent,'No stage-specific activity recorded');
  body.children[5].children[0].click();
  assert.equal(selected,'avatar.glb');
});
