import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const code = await readFile(new URL('../../plm-dashboard.js', import.meta.url), 'utf8');
const {dashboardHTML} = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);

test('dashboard shows selected stage, audience controls, safe text, and available files', () => {
  const data={job_id:'<job>', overall_status:'RUNNING', stages:[{stage_number:2,name:'2D Pattern Drafting',status:'PENDING',warnings:['not validated'],input:'spec',intended_output:'pattern',user_deliverables:[],tailor_deliverables:[{id:'pattern.svg',label:'pattern',type:'svg',url:'/api/jobs/test/artifacts/pattern.svg',status:'READY',meta:{bytes:12},warning:'draft'}],metrics:{},operations:[]} ]};
  const html=dashboardHTML(data,{stage:2,role:'tailor',view:'detailed'});
  assert.match(html,/&lt;job&gt;/);assert.match(html,/plm-role-tailor/);assert.match(html,/data-stage="2"/);
  assert.match(html,/DRAFT — Not Validated for Cutting/);assert.match(html,/<img class="plm-media"/);
  assert.doesNotMatch(html,/<job>/);
});

test('runway video uses native controls and does not invent factory outputs', () => {
  const data={job_id:'x',overall_status:'COMPLETED',stages:[{stage_number:12,name:'Avatar Wrap Walk on Stage',status:'READY',warnings:[],input:'fit',intended_output:'video',user_deliverables:[{id:'output3.mp4',label:'walk',type:'video',url:'/api/jobs/x/artifacts/output3.mp4',status:'READY',meta:{}}],tailor_deliverables:[],metrics:{},operations:[]}]};
  const html=dashboardHTML(data,{stage:12,role:'both',view:'detailed'});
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

test('stage 2 and 3 cards distinguish real previews from unavailable work products', () => {
  const mk = (number, user_options, tailor_options) => ({stage_number:number,name:'Stage',status:'PENDING',warnings:[],input:'in',intended_output:'out',user_deliverables:[],tailor_deliverables:[],user_options,tailor_options,metrics:{},operations:[]});
  const data = {job_id:'abc',overall_status:'RUNNING',stages:[
    mk(2,[{id:'flat_sketch.png',label:'Flat garment sketch',description:'2D illustration',status:'NOT AVAILABLE'}],[{id:'grading_rule_base.dxf',label:'Grading rule base',description:'Base DXF',status:'NOT AVAILABLE'}]),
    mk(3,[{id:'arrangement_map.glb',label:'Arrangement map preview',status:'NOT AVAILABLE'}],[{id:'construction_stitch_spec.pdf',label:'Construction / stitch specification',status:'NOT AVAILABLE',upload_url:'/api/jobs/abc/pipeline/attachments/construction-spec',upload_note:'Not used by fitting'}])
  ]};
  const draft = dashboardHTML(data,{stage:2,role:'both',view:'detailed'});
  assert.match(draft,/Flat garment sketch/);assert.match(draft,/Grading rule base/);assert.match(draft,/NOT AVAILABLE/);
  assert.doesNotMatch(draft,/href="undefined"/);
  const arrange = dashboardHTML(data,{stage:3,role:'both',view:'detailed'});
  assert.match(arrange,/Arrangement map preview/);assert.match(arrange,/Construction \/ stitch specification/);
  assert.match(arrange,/Upload spec PDF/);assert.match(arrange,/Not used by fitting/);
});

test('construction spec upload sends selected file and refreshes', async () => {
  const {mountDashboard} = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
  let handler, refreshed=false, requested;
  const message={textContent:''};
  const input={files:[{size:30}],dataset:{uploadUrl:'/api/jobs/abc/pipeline/attachments/construction-spec'},disabled:false,value:'file',closest(){return {querySelector(){return message;}};},addEventListener(type,fn){handler=fn;}};
  const container={innerHTML:'',querySelectorAll(selector){return selector==='[data-upload-url]' ? [input] : [];}};
  const oldFetch=globalThis.fetch;globalThis.fetch=async (...args)=>{requested=args;return {ok:true,json:async()=>({note:'Stored only'})};};
  try {
    mountDashboard(container,{job_id:'abc',overall_status:'RUNNING',stages:[]},{},{refresh:()=>{refreshed=true;}});
    await handler();
    assert.equal(requested[0],input.dataset.uploadUrl);assert.equal(requested[1].method,'POST');
    assert.equal(message.textContent,'Stored only');assert.equal(refreshed,true);assert.equal(input.disabled,false);
  } finally {globalThis.fetch=oldFetch;}
});

test('shows a measured bake progress bar only when live frame counts are recorded', () => {
  const stage = {stage_number:6,name:'Simulation & Draping',status:'RUNNING',warnings:[],input:'fit',intended_output:'mesh',user_deliverables:[],tailor_deliverables:[],metrics:{frame:24,total_frames:120},operations:[]};
  const data={job_id:'abc',overall_status:'RUNNING',stages:[stage]};
  assert.match(dashboardHTML(data,{stage:6,role:'both'}),/<progress max="120" value="24"/);
  stage.metrics={};
  assert.doesNotMatch(dashboardHTML(data,{stage:6,role:'both'}),/<progress/);
});

test('dashboard explains that options and files do not imply production approval', () => {
  const stage={stage_number:1,name:'Avatar',status:'PENDING',user_deliverables:[],tailor_deliverables:[],user_options:[{id:'summary.pdf',label:'Sizing summary',status:'NOT AVAILABLE'}],tailor_options:[],metrics:{},operations:[]};
  const html=dashboardHTML({job_id:'x',overall_status:'QUEUED',stages:[stage]},{stage:1,role:'both',view:'detailed'});
  assert.match(html,/not implemented capabilities/);
  assert.match(html,/not factory approval/);
  assert.match(html,/Sizing summary/);
});

test('review gates show actual evidence status and upload only on tailor view', () => {
  const gate={id:'review_fit-sample.pdf',label:'Fit sample evidence',status:'AWAITING EVIDENCE',upload_url:'/api/jobs/abc/pipeline/review/fit-sample',upload_label:'Upload evidence PDF'};
  const stage={stage_number:9,name:'Fit',status:'PENDING',user_deliverables:[],tailor_deliverables:[],user_options:[],tailor_options:[gate],metrics:{},operations:[]};
  const html=dashboardHTML({job_id:'abc',overall_status:'RUNNING',stages:[stage]},{stage:9,role:'both',view:'detailed'});
  assert.match(html,/AWAITING EVIDENCE/);assert.match(html,/Upload evidence PDF/);
  assert.match(html,/pipeline\/review\/fit-sample/);
});

test('review gate uploads PDF and refreshes the dashboard', async () => {
  const {mountDashboard} = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
  let handler, refreshed = false, requested;
  const message={textContent:''};
  const input={files:[{size:20}],dataset:{uploadUrl:'/api/jobs/abc/pipeline/review/fit-sample'},disabled:false,value:'file',closest(){return {querySelector(){return message;}};},addEventListener(type,fn){handler=fn;}};
  const container={innerHTML:'',querySelectorAll(selector){return selector==='[data-upload-url]' ? [input] : [];}};
  const oldFetch=globalThis.fetch;globalThis.fetch=async (...args)=>{requested=args;return {ok:true,json:async()=>({note:'Not verified'})};};
  try {
    mountDashboard(container,{job_id:'abc',overall_status:'RUNNING',stages:[]},{},{refresh:()=>{refreshed=true;}});
    await handler();
    assert.equal(requested[0], input.dataset.uploadUrl);assert.equal(requested[1].method, 'POST');
    assert.equal(message.textContent, 'Not verified');assert.equal(refreshed, true);
  } finally {globalThis.fetch=oldFetch;}
});

test('job controls are inside the toolbar without a separate header', () => {
  const stage={stage_number:1,name:'Avatar',status:'PENDING',user_deliverables:[],tailor_deliverables:[],metrics:{},operations:[]};
  const html=dashboardHTML({job_id:'abc',overall_status:'RUNNING',stages:[stage]},{stage:1,role:'both',view:'detailed'});
  assert.doesNotMatch(html,/<header class="plm-header"/);
  assert.match(html,/<div class="plm-toolbar">[\s\S]*<div class="plm-toolbar-actions">[\s\S]*data-copy/);
});

test('copy diagnostics includes backend and bounded UI event data', async () => {
  const {copyDiagnostics, captureUiDiagnostic} = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
  const oldFetch=globalThis.fetch, oldNavigator=globalThis.navigator;
  let text, requested;
  globalThis.fetch=async url=>{requested=url;return {ok:true,json:async()=>({job:{job_id:'job1'}})};};
  Object.defineProperty(globalThis,'navigator',{value:{userAgent:'test',clipboard:{writeText:async value=>{text=value;}}},configurable:true});
  try {
    captureUiDiagnostic('warn','preview warning');
    const button={disabled:false,textContent:''};
    await copyDiagnostics('job1',{}, {stage:2,role:'both',view:'detailed'}, button);
    const report=JSON.parse(text);
    assert.equal(requested,'/api/jobs/job1/diagnostics');
    assert.equal(report.backend.job.job_id,'job1');
    assert.ok(report.ui.events.some(event=>event.message==='preview warning'));
    assert.equal(button.textContent,'Copied');
  } finally {
    globalThis.fetch=oldFetch;
    Object.defineProperty(globalThis,'navigator',{value:oldNavigator,configurable:true});
  }
});


test('toolbar omits the avatar identifier and cached badge while retaining job controls', () => {
  const stage={stage_number:1,name:'Avatar',status:'CACHED',user_deliverables:[],tailor_deliverables:[],metrics:{},operations:[]};
  const html=dashboardHTML({job_id:'job1',avatar_id:'000aa0562e15',overall_status:'RUNNING',stages:[stage]},{stage:1,role:'both',view:'detailed'});
  const toolbar=html.slice(html.indexOf('<div class="plm-toolbar">'),html.indexOf('<div class="plm-layout">'));
  assert.doesNotMatch(toolbar,/000aa0562e15|CACHED/);
  assert.match(toolbar,/data-copy/);assert.match(toolbar,/data-refresh/);assert.match(toolbar,/DELIVERABLE VIEW/);
});


test('pipeline defaults to a compact stage status view without invented percentages', () => {
  const stages=[{stage_number:1,name:'Avatar',status:'CACHED'},{stage_number:2,name:'Pattern',status:'RUNNING'}];
  const html=dashboardHTML({job_id:'job1',overall_status:'RUNNING',stages},{stage:2,role:'both'});
  assert.match(html,/plm-compact/);assert.match(html,/Detailed view/);assert.match(html,/Stage 2 of 2/);assert.doesNotMatch(html,/plm-rail/);
  assert.doesNotMatch(html,/% complete|plm-layout/);
});

test('live stage stays distinct from selected stage and can be followed', () => {
  const stages=[{stage_number:1,name:'Avatar',status:'CACHED'},{stage_number:2,name:'Pattern',status:'RUNNING',activity_summary:'Drafting'}];
  const data={job_id:'job1',overall_status:'RUNNING',active_stage:2,stages};
  const html=dashboardHTML(data,{stage:1,role:'both',view:'detailed',followLive:false});
  assert.match(html,/LIVE ACTIVITY/);assert.match(html,/Stage 2 of 2/);
  assert.match(html,/data-follow-live/);assert.match(html,/CURRENT ACTIVITY/);
  assert.match(html,/Stage 2: Pattern, RUNNING, current activity/);assert.match(html,/plm-stage selected/);assert.match(html,/plm-stage-point/);assert.doesNotMatch(html,/plm-rail/);
});

test('queued jobs do not present selected stage as running', () => {
  const html=dashboardHTML({job_id:'job1',overall_status:'QUEUED',stages:[{stage_number:1,name:'Avatar',status:'PENDING'}]},{stage:1});
  assert.match(html,/Waiting to start/);assert.doesNotMatch(html,/LIVE ACTIVITY|aria-current="step"/);
});

test('stage inventory links and repaired attempt history are clear', () => {
  const stage={stage_number:12,name:'Runway',status:'READY',user_deliverables:[],tailor_deliverables:[],metrics:{},warnings:[],operations:[{title:'Render',status:'done',errors:[],attempt_history:[{attempt:1,faults:['cropped'],repair:{distance_scale:1.15}},{attempt:2,faults:[]}]}]};
  const html=dashboardHTML({job_id:'job1',overall_status:'COMPLETED',stages:[stage]},{stage:12,role:'both',view:'detailed'});
  assert.match(html,/pipeline\/stages\/12\/inventory\.json/);assert.match(html,/not a replacement for missing deliverables/);
  assert.match(html,/Attempt history/);assert.match(html,/cropped/);
});
