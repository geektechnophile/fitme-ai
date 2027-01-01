import test from 'node:test';
import assert from 'node:assert/strict';
import { selectedWalk } from '../src/walk-selection.js';

test('only video jobs carry an explicitly selected walk style', () => {
  assert.equal(selectedWalk(true, 'adult_female'), 'adult_female');
  assert.equal(selectedWalk(true, ''), '');
  assert.equal(selectedWalk(false, 'adult_female'), '');
  assert.equal(selectedWalk(true, null), '');
});
