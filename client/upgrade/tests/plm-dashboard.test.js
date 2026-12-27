import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const code = await readFile(new URL('../../plm-dashboard.js', import.meta.url), 'utf8');
const {dashboardHTML} = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);

test('dashboard shows selected stage, audience controls, safe text, and available files', () => {
  const data={job_id:'<job>', overall_status:'RUNNING', stages:[{stage_number:2,name:'2D Pattern Drafting',status:'PENDING',warnings:['not validated'],input:'spec',intended_output:'pattern',user_deliverables:[],tailor_deliverables:[{id:'pattern.svg',label:'pattern',type:'svg',url:'/api/jobs/test/artifacts/pattern.svg',status:'READY',meta:{bytes:12},warning:'draft'}],metrics:{},operations:[]} ]};
  const html=dashboardHTML(data,{stage:2,role:'tailor'});
  assert.match(html,/&lt;job&gt;/);assert.match(html,/plm-role-tailor/);assert.match(html,/data-stage="2"/);
  assert.match(html,/DRAFT — Not Validated for Cutting/);assert.match(html,/<img class="plm-media"/);
  assert.doesNotMatch(html,/<job>/);
});

test('runway video uses native controls and does not invent factory outputs', () => {
  const data={job_id:'x',overall_status:'COMPLETED',stages:[{stage_number:12,name:'Avatar Wrap Walk on Stage',status:'READY',warnings:[],input:'fit',intended_output:'video',user_deliverables:[{id:'output3.mp4',label:'walk',type:'video',url:'/api/jobs/x/artifacts/output3.mp4',status:'READY',meta:{}}],tailor_deliverables:[],metrics:{},operations:[]}]};
  const html=dashboardHTML(data,{stage:12,role:'both'});
  assert.match(html,/<video class="plm-media"[^>]* controls/);assert.match(html,/No factory deliverables available/);
  assert.doesNotMatch(html,/walk_bake_final.mtn|runway_drape_qa.pdf/);
});

test('app dock styling is scoped away from the pipeline sidebar navigation', async () => {
  const css = await readFile(new URL('../../style.css', import.meta.url), 'utf8');
  const html = await readFile(new URL('../../index.html', import.meta.url), 'utf8');
  assert.match(html, /<nav class="app-dock"/);
  assert.match(css, /\.app-dock\s*\{\s*position:\s*fixed/);
  assert.doesNotMatch(css, /(?:^|\n)\s*nav\s*\{\s*position:\s*fixed/);
  assert.doesNotMatch(css, /(?:^|\n)\s*nav\s+button/);
});
