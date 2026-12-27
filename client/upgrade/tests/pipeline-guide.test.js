import test from 'node:test';
import assert from 'node:assert/strict';
import { pipelineGuideText, pipelineGuideNotice, createPipelineGuide } from '../src/pipeline-guide.js';

test('guide copy identifies inputs, intended outputs, and limits', () => {
  const stages = [{n: 1, title: 'Avatar & Sizing Setup', input: 'Body measurements', output: 'Rigged avatar'}];
  const text = pipelineGuideText(stages);
  assert.match(text, /1\. Avatar & Sizing Setup/);
  assert.match(text, /Input: Body measurements/);
  assert.match(text, /Intended output: Rigged avatar/);
  assert.ok(text.includes(pipelineGuideNotice));
  assert.equal(pipelineGuideText([]), '');
});

test('guide renders stage strings as text, not markup or invented statuses', () => {
  const doc = {
    createElement(tag) { return {tag, children: [], setAttribute(key, val) {this[key] = val;}, append(...xs) {this.children.push(...xs);}}; },
    createTextNode(text) { return {text}; }
  };
  const root = createPipelineGuide([{n: 1, title: '<test>', input: 'source', output: 'result'}], doc);
  assert.equal(root['aria-label'], 'Garment pipeline stages');
  const item = root.children[2].children[0];
  assert.equal(item.children[1].children[0].textContent, '<test>');
  assert.equal(item.children[1].children[1].children[1].text, 'source');
  assert.equal(item.children[1].children[2].children[1].text, 'result');
});
