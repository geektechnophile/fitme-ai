import {test} from 'node:test';
import assert from 'node:assert/strict';
import {matchesAvatar} from '../src/catalogue-filter.js';
test('gender and inclusive age limits are respected',()=>{
  const avatar={sex:'female',age:12};
  assert.equal(matchesAvatar({sex:'female',min_age:12,max_age:14},avatar),true);
  assert.equal(matchesAvatar({sex:'male',min_age:0,max_age:20},avatar),false);
  assert.equal(matchesAvatar({sex:'unisex',min_age:13,max_age:20},avatar),false);
  assert.equal(matchesAvatar({sex:'unisex',min_age:0,max_age:12},avatar),true);
  assert.equal(matchesAvatar({sex:'female'},null),false);
});
