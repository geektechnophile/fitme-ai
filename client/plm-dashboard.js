// In-memory, bounded browser diagnostics; no form contents or request bodies are captured.
const uiLog = [];
const secretKey = /(password|passwd|secret|token|authorization|cookie|api[_-]?key|private[_-]?key|measurements?|email|phone)/i;
function safeDiagnostic(value, seen = new WeakSet(), depth = 0) {
  if (value instanceof Error) return {name:value.name, message:safeDiagnostic(value.message), stack:safeDiagnostic(value.stack || '')};
  if (typeof value === 'string') return value.replace(/(bearer\s+)[A-Za-z0-9._~+\/-]+/gi, '$1[REDACTED]').replace(/((?:password|passwd|secret|token|authorization|api[_-]?key)["']?\s*[:=]\s*["']?)[^\s,;"'}\]]+/gi, '$1[REDACTED]').slice(0, 2000);
  if (value == null || typeof value === 'boolean' || typeof value === 'number') return value;
  if (typeof value !== 'object') return String(value).slice(0,2000);
  if (depth >= 3 || seen.has(value)) return '[object]';
  seen.add(value);
  if (Array.isArray(value)) return value.slice(0,20).map(item => safeDiagnostic(item,seen,depth+1));
  const out = {};
  for (const key of Object.keys(value).slice(0,30)) {
    try {out[key] = secretKey.test(key) ? '[REDACTED]' : safeDiagnostic(value[key],seen,depth+1);} catch {out[key]='[unavailable]';}
  }
  return out;
}
export function captureUiDiagnostic(level, message, details = null) {
  uiLog.push({time:new Date().toISOString(), level, message:safeDiagnostic(message), details:safeDiagnostic(details)});
  if (uiLog.length > 250) uiLog.shift();
}
if (typeof window !== 'undefined' && !window.__fitmeDiagnosticsInstalled) {
  window.__fitmeDiagnosticsInstalled = true;
  for (const level of ['debug','info','log','warn','error']) {
    const original = console[level];
    if (typeof original !== 'function') continue;
    console[level] = function(...args) {
      try {captureUiDiagnostic(level === 'log' ? 'info' : level, 'console.' + level, args);} catch {}
      return original.apply(console,args);
    };
  }
  window.addEventListener('error', event => captureUiDiagnostic('error','Browser error', {message:event.message, filename:event.filename, line:event.lineno, column:event.colno, stack:event.error?.stack}));
  window.addEventListener('unhandledrejection', event => captureUiDiagnostic('error','Unhandled promise rejection', event.reason));
  captureUiDiagnostic('info','Browser diagnostics started');
}

export async function copyDiagnostics(jobId, pipeline, state, button) {
  if (!/^[A-Za-z0-9_-]+$/.test(jobId)) {button.textContent='Invalid job';return;}
  button.disabled=true;button.textContent='Collecting…';
  captureUiDiagnostic('info','Copy diagnostics requested',{jobId,stage:state.stage,role:state.role});
  let backend;
  try {
    const response=await fetch(`/api/jobs/${encodeURIComponent(jobId)}/diagnostics`,{cache:'no-store'});
    const data=await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    backend=data;
  } catch(error) {
    captureUiDiagnostic('error','Backend diagnostics unavailable',error);
    const fallbackCard = item => {
      const card={};
      for (const key of ['id','label','type','status','url','description','warning','warning_title','meta','upload_url','upload_note']) {
        if (item[key] !== undefined) card[key]=safeDiagnostic(item[key]);
      }
      card.availability=item.url ? 'available' : 'not_available';
      if (!item.url) card.diagnostic={level:'warning',code:'DELIVERABLE_UNAVAILABLE',detail:'No file recorded; the cause is not established.'};
      return card;
    };
    backend={error:safeDiagnostic(error.message),fallback_status:pipeline?.overall_status,timing:pipeline?.timing,
      fallback_stages:(pipeline?.stages || []).map(stage => ({stage_number:stage.stage_number,name:safeDiagnostic(stage.name),status:stage.status,
        activity_summary:safeDiagnostic(stage.activity_summary),operations:(stage.operations || []).map(op=>safeDiagnostic(op)),
        warnings:(stage.warnings || []).map(w=>safeDiagnostic(w)),metrics:safeDiagnostic(stage.metrics),
        user_deliverables:[...(stage.user_deliverables || []),...(stage.user_options || [])].map(fallbackCard),
        tailor_deliverables:[...(stage.tailor_deliverables || []),...(stage.tailor_options || [])].map(fallbackCard)}))};
  }
  const report={title:'FitMe job support diagnostics',generated_at:new Date().toISOString(),
    notice:'May contain operational details. Common secrets are redacted; review before sharing. UI events cover this browser session only.',
    ui:{job_id:jobId,stage:state.stage,role:state.role,user_agent:typeof navigator !== 'undefined' ? navigator.userAgent : null,
        viewport:typeof window !== 'undefined' ? {width:window.innerWidth,height:window.innerHeight} : null,events:uiLog.slice()},
    backend};
  try {
    const text=JSON.stringify(report,null,2);
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const textarea=document.createElement('textarea');textarea.value=text;
      textarea.setAttribute('readonly','');textarea.style.position='fixed';textarea.style.opacity='0';
      document.body.append(textarea);textarea.select();
      let copied=false;try {copied=document.execCommand('copy');} finally {textarea.remove();}
      if (!copied) throw new Error('Clipboard unavailable');
    }
    button.textContent=backend.error ? 'Copied (backend unavailable)' : 'Copied';
  } catch(error) {captureUiDiagnostic('error','Clipboard write failed',error);button.textContent='Copy unavailable';}
  finally {button.disabled=false;}
}

const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const badge = status => `<span class="plm-status plm-${esc(String(status).toLowerCase().replace(/[^a-z0-9-]+/g, "-"))}">${esc(status)}</span>`;
const bytes = n => n == null ? '' : n < 1024 ? `${n} B` : n < 1048576 ? `${(n/1024).toFixed(1)} KB` : `${(n/1048576).toFixed(1)} MB`;

function deliverable(d) {
  const label = esc(d.label), file = esc(d.id);
  if (!d.url) {
    const upload = d.upload_url ? `<label class="plm-upload">${esc(d.upload_label || 'Upload spec PDF')}<input type="file" accept="${esc(d.upload_accept || '.pdf,application/pdf')}" data-upload-url="${esc(d.upload_url)}" aria-label="${esc(d.upload_label || 'Upload spec PDF')}"></label><p class="plm-upload-note">${esc(d.upload_note || '')}</p><p class="plm-upload-message" role="status" aria-live="polite"></p>` : '';
    return `<article class="plm-file plm-file-unavailable"><div class="plm-file-head"><div><strong>${label}</strong><div class="plm-muted">${esc(d.description || '')}</div></div>${badge(d.status || 'NOT AVAILABLE')}</div>${upload}</article>`;
  }
  const url = esc(d.url), previewUrl = esc(d.preview_url || d.url), previewType = esc(d.preview_type || d.type);
  const media = d.type === 'image' || d.type === 'svg' ? `<img class="plm-media" src="${['image','svg'].includes(d.preview_type) ? previewUrl : url}" alt="${label}">` :
    d.type === 'video' ? `<video class="plm-media" src="${url}" controls playsinline preload="metadata"></video>` :
    d.type === 'glb' ? `<div class="plm-model" data-model-url="${url}"><span>Loading 3D preview…</span></div>` : '';
  const warningTitle = d.warning_title || 'DRAFT — Not Validated for Cutting';
  return `<article class="plm-file">${d.warning ? `<div class="plm-warning">${esc(warningTitle)}<br><small>${esc(d.warning)}</small></div>` : ''}
    <div class="plm-file-head"><div><strong>${label}</strong><div class="plm-muted">${file} ${d.meta?.bytes != null ? ` · ${bytes(d.meta.bytes)}` : ''}</div>${d.description ? `<div class="plm-muted">${esc(d.description)}</div>` : ''}</div>${badge(d.status)}</div>
    ${media}<div class="plm-file-actions"><button type="button" data-preview-url="${previewUrl}" data-preview-type="${previewType}" data-preview-title="${label}" data-download-url="${url}">${d.type === 'svg' ? 'View vector' : 'Open'}</button><a href="${url}" download>Download</a>${['glb','video'].includes(d.type) ? `<button type="button" data-copy-url="${url}">Copy link</button>` : ''}</div></article>`;
}

function evidenceForm(form) {
  if (!form) return '';
  const fields = form.slot === 'physical-tests' ? [
    ['shrinkage_length_pct','Shrinkage length (%)','number','any'],
    ['shrinkage_width_pct','Shrinkage width (%)','number','any'],
    ['pilling_grade','Pilling grade','number','any'],
    ['colorfastness_grade','Colorfastness grade','number','any'],
    ['seam_strength_newtons','Seam strength (N)','number','any'],
    ['measured_gsm','Measured GSM','number','any'],
  ] : [['delta_e','Color difference (Delta E)','number','any'],
       ['pantone_reference','Pantone reference','text','']];
  fields.push(['sample_id','Sample / lot reference','text',''], ['method','Method and edition','text',''],
              ['lab','Laboratory','text',''], ['observer','Recorded by (self-reported)','text',''],
              ['notes','Notes / conditions','text','']);
  const record = form.record?.data || {};
  return `<article class="plm-file"><div class="plm-file-head"><strong>Physical evidence record</strong>${badge(form.status)}</div>
    <p class="plm-muted">Enter actual observations only. Values are unverified and do not approve or release a product.</p>
    <form data-evidence-form="${esc(form.url)}" class="plm-evidence-form">${fields.map(([id,label,type,step]) => `<label>${esc(label)}<input name="${esc(id)}" type="${type}" ${step ? `step="${step}"` : ''} value="${esc(record[id] ?? '')}" maxlength="2000"></label>`).join('')}
    <button type="submit">Save unverified record</button><p data-evidence-message role="status" aria-live="polite"></p></form></article>`;
}

function materialDefaultsForm(form) {
  if (!form) return '';
  const fields = [['gsm','Draft GSM','number'],['fiber_composition','Fiber composition','text'],
    ['pantone','Pantone reference','text'],['care_wash','Wash','text'],['care_dry','Dry','text'],['care_iron','Iron','text']];
  const pieces = (form.pieces || []).map((p,i)=>{
    const values={gsm:p.draft_gsm, fiber_composition:p.draft_fiber_composition, pantone:p.pantone,
      care_wash:p.care?.wash?.value,care_dry:p.care?.dry?.value,care_iron:p.care?.iron?.value};
    const sources={gsm:p.gsm_source, fiber_composition:p.fiber_composition_source, pantone:p.pantone_source,
      care_wash:p.care?.wash?.source,care_dry:p.care?.dry?.source,care_iron:p.care?.iron?.source};
    return `<fieldset data-material-piece><legend>${esc(p.piece)} · ${esc(p.fabric_model)}</legend>${fields.map(([key,label,type])=>
      `<label>${esc(label)} <small>${esc(sources[key] || '')}</small><input name="${key}" type="${type}" ${type === 'number' ? 'step="any" min="1" max="3000"' : 'maxlength="300"'} value="${esc(values[key] ?? '')}"></label>`).join('')}</fieldset>`;
  }).join('');
  return `<article class="plm-file"><div class="plm-file-head"><strong>Editable material defaults</strong>${badge('DRAFT')}</div>
    <p class="plm-muted">Illustrative assumptions only. Saving marks entered values unverified; it does not change or rerun the simulation. Clear a field to restore its baseline.</p>
    <form data-material-defaults="${esc(form.url)}" class="plm-evidence-form">${pieces}<button type="submit">Save draft defaults</button><p data-material-message role="status" aria-live="polite"></p></form></article>`;
}

function pomRow(row = {}) {
  return `<div class="plm-pom-row" data-pom-row><input name="point" placeholder="Point of measure" aria-label="Point of measure" value="${esc(row.point ?? '')}"><input name="method" placeholder="Measurement method" aria-label="Measurement method" value="${esc(row.method ?? '')}"><input name="target_cm" type="number" step="any" min="0" placeholder="Target cm" aria-label="Target cm" value="${esc(row.target_cm ?? '')}"><input name="actual_cm" type="number" step="any" min="0" placeholder="Actual cm" aria-label="Actual cm" value="${esc(row.actual_cm ?? '')}"><input name="tolerance_cm" type="number" step="any" min="0" placeholder="Tolerance cm" aria-label="Tolerance cm" value="${esc(row.tolerance_cm ?? '')}"></div>`;
}

function observationForm(form) {
  if (!form) return '';
  const record = form.record || {}, pom = form.slot === 'fit-pom';
  const title = pom ? 'Physical POM observations' : form.slot === 'fit-feedback' ? 'Fit review feedback' : 'Runway review feedback';
  const rows = Array.isArray(record.measurements) && record.measurements.length ? record.measurements : [{}];
  return `<article class="plm-file"><div class="plm-file-head"><strong>${esc(title)}</strong>${badge(form.status)}</div>
    <p class="plm-muted">Self-reported, unverified information. Saving does not sign off or approve the garment.</p>
    <form data-observation-form="${esc(form.url)}" data-observation-slot="${esc(form.slot)}" class="plm-evidence-form">
      ${pom ? `<label>Sample reference<input name="sample_id" value="${esc(record.sample_id ?? '')}" maxlength="120"></label>` : ''}
      <label>Recorded by (self-reported)<input name="observer" value="${esc(record.observer ?? '')}" maxlength="120"></label>
      ${pom ? `<div class="plm-pom-table" data-pom-list>${rows.map(pomRow).join('')}</div><button type="button" data-add-pom>Add point of measure</button>` : ''}
      <label>Notes / corrections<textarea name="notes" maxlength="2000">${esc(record.notes ?? '')}</textarea></label>
      <button type="submit">Save unverified observations</button><p data-observation-message role="status" aria-live="polite"></p>
    </form></article>`;
}

// One clock updates every mounted dashboard without rerendering forms or 3D viewers.
function durationLabel(seconds) {
  const total = Math.max(0, Math.floor(seconds));
  const days = Math.floor(total / 86400), hours = Math.floor(total % 86400 / 3600);
  const minutes = Math.floor(total % 3600 / 60), secs = total % 60;
  const clock = [hours, minutes, secs].map(n => String(n).padStart(2, '0')).join(':');
  return days ? `${days}d ${clock}` : clock;
}
function updateJobTimers() {
  for (const node of document.querySelectorAll('[data-plm-timer]')) {
    const start = Number(node.dataset.createdAt);
    const fixed = Number(node.dataset.totalSeconds);
    const live = node.dataset.live === 'true';
    const seconds = live && start > 0 ? Date.now() / 1000 - start :
      node.dataset.totalSeconds !== '' && Number.isFinite(fixed) ? fixed : null;
    node.textContent = seconds === null || !Number.isFinite(seconds) ? 'Unavailable' : durationLabel(seconds);
  }
}
function jobTimer(data) {
  const timing = data.timing || {};
  const live = ['RUNNING', 'QUEUED'].includes(String(data.source_status || data.overall_status).toUpperCase());
  const start = Number(timing.created_at);
  const total = timing.total_seconds;
  const validStart = Number.isFinite(start) && start > 0;
  const validTotal = typeof total === 'number' && Number.isFinite(total) && total >= 0;
  const initial = live && validStart ? durationLabel(Date.now() / 1000 - start) : validTotal ? durationLabel(total) : 'Unavailable';
  return `<div class="plm-job-timer" title="Elapsed wall time from submission, including queue time"><span>${live ? 'ELAPSED' : 'TOTAL TIME'}</span><strong data-plm-timer data-live="${live}" data-created-at="${validStart ? start : ''}" data-total-seconds="${validTotal ? total : ''}">${initial}</strong><small>includes queue</small></div>`;
}
if (typeof window !== 'undefined' && !window.__fitmeJobTimerInstalled) {
  window.__fitmeJobTimerInstalled = true;
  window.setInterval(updateJobTimers, 1000);
}

// The active stage is backed by a RUNNING status, never inferred from selection.
function runningStage(data, stages) {
  if (String(data.overall_status).toUpperCase() !== 'RUNNING') return null;
  return stages.find(s => s.stage_number === data.active_stage && s.status === 'RUNNING') || stages.find(s => s.status === 'RUNNING') || null;
}
function activityBanner(data, stages, selected, state) {
  const active = runningStage(data, stages);
  const queued = String(data.overall_status).toUpperCase() === 'QUEUED';
  const text = active ? `Stage ${active.stage_number} of ${stages.length}` : queued ? 'Waiting to start' : String(data.overall_status).toUpperCase() === 'RUNNING' ? 'Waiting for stage activity' : 'No stage currently running';
  const title = active ? active.name : queued ? 'Job queued' : 'Job status';
  const detail = active?.activity_summary || (active ? 'Activity recorded for this stage' : queued ? 'The job will begin when a worker is available.' : 'View the stage statuses below for recorded activity.');
  const measured = active && Number.isFinite(active.metrics?.frame) && active.metrics.total_frames > 0;
  return `<section class="plm-activity ${active ? 'is-live' : ''}" aria-label="Current pipeline activity"><div class="plm-fluid-icon" aria-hidden="true"><span></span></div><div class="plm-activity-copy"><div class="plm-activity-kicker">${active ? 'LIVE ACTIVITY' : 'PIPELINE STATUS'} <span>· ${esc(text)}</span></div><div class="plm-activity-title">${esc(title)} ${active ? badge(active.status) : badge(data.overall_status)}</div><div class="plm-activity-detail">${esc(detail)}</div>${measured ? `<div class="plm-measured">Walk bake · frame ${esc(active.metrics.frame)} of ${esc(active.metrics.total_frames)}<progress max="${esc(active.metrics.total_frames)}" value="${esc(active.metrics.frame)}" aria-label="Walk bake frames"></progress></div>` : ''}</div>${active && (state.followLive === false || selected?.stage_number !== active.stage_number) ? `<button type="button" class="plm-follow" data-follow-live>Follow live stage</button>` : ''}</section>`;
}
function compactDashboard(data, state, stages, selected) {
  return `<div class="plm-shell plm-compact"><div class="plm-compact-top"><div class="plm-compact-identity"><b>Job pipeline</b><span>${esc(data.job_id)}</span>${badge(data.overall_status)}${jobTimer(data)}</div><div class="plm-compact-actions"><button type="button" data-copy>Copy log</button><button type="button" data-refresh>Refresh</button><button type="button" data-dashboard-view="detailed">Detailed view</button></div></div>
    <div class="plm-compact-body">${activityBanner(data, stages, selected, state)}<p class="plm-compact-note">Stage statuses reflect recorded activity, not production approval. Open detailed view to inspect stages.</p></div></div>`;
}

export function dashboardHTML(data, state) {
  const stages = data.stages || [];
  const selected = stages.find(s => s.stage_number === state.stage) || stages[0];
  if (!selected) return '<p>No pipeline stages available.</p>';
  if (state.view !== 'detailed') return compactDashboard(data, state, stages, selected);
  const active = runningStage(data, stages);
  const role = state.role || 'both';
  const timeline = stages.map(s => `<button type="button" class="plm-stage ${s.stage_number === selected.stage_number ? 'selected' : ''} ${s.stage_number === active?.stage_number ? 'is-active' : ''}" data-stage="${s.stage_number}" ${s.stage_number === active?.stage_number ? 'aria-current="step"' : ''} aria-label="Stage ${esc(s.stage_number)}: ${esc(s.name)}, ${esc(s.status)}${s.stage_number === active?.stage_number ? ', current activity' : ''}${s.stage_number === selected.stage_number ? ', selected' : ''}">
    <span class="plm-stage-point" aria-hidden="true"></span><span class="plm-number">${String(s.stage_number).padStart(2,'0')}</span><span class="plm-stage-name">${esc(s.name)}${s.stage_number === active?.stage_number ? '<small class="plm-stage-live">CURRENT ACTIVITY</small>' : ''}</span>${badge(s.status)}</button>`).join('');
  const user = selected.user_deliverables || [], tailor = selected.tailor_deliverables || [];
  const userCards = [...user, ...(selected.user_options || [])], tailorCards = [...tailor, ...(selected.tailor_options || [])];
  const ops = (selected.operations || []).map(op => `<div class="plm-operation"><div><strong>${esc(op.title)}</strong> ${badge(op.status)}</div><p>${esc(op.detail || '')}</p>${(op.items || []).map(i => `<p>${esc(i.source)} · ${esc(i.label)}</p>`).join('')}${(op.errors || []).map(e => `<p class="plm-error">${esc(e)}</p>`).join('')}${(op.attempt_history || []).length > 1 ? `<details class="plm-attempts"><summary>Attempt history (${op.attempt_history.length})</summary>${op.attempt_history.map(a => `<p>Attempt ${esc(a.attempt)} · ${esc(a.outcome || 'unknown')} · ${esc((a.faults || []).length ? a.faults.join('; ') : 'no faults recorded')}${a.repair && Object.keys(a.repair).length ? ` · repair: ${esc(JSON.stringify(a.repair))}` : ''}</p>`).join('')}</details>` : ''}</div>`).join('');
  const progress = selected.stage_number === 6 && selected.status === 'RUNNING' && Number.isFinite(selected.metrics?.frame) && selected.metrics.total_frames > 0 ? `<div class="plm-progress"><span>Walk bake · frame ${esc(selected.metrics.frame)} of ${esc(selected.metrics.total_frames)}</span><progress max="${esc(selected.metrics.total_frames)}" value="${esc(selected.metrics.frame)}" aria-label="Walk bake frames"></progress></div>` : '';
  const metric = Object.entries(selected.metrics || {}).map(([k,v]) => `<div><span>${esc(k.replaceAll('_',' '))}</span><b>${esc(Array.isArray(v) ? (v.length ? v.join(', ') : 'None recorded') : typeof v === 'object' ? JSON.stringify(v) : v)}</b></div>`).join('');
  return `<div class="plm-shell"><div class="plm-toolbar"><div class="plm-toolbar-heading"><div class="plm-toolbar-title"><span class="plm-toolbar-kicker">JOB PIPELINE</span><b>Pipeline overview</b><span class="plm-job-id">${esc(data.job_id)}</span><small>${esc(data.outfit_name || data.outfit_id || 'Outfit not specified')}</small></div><div class="plm-toolbar-actions"><div class="plm-job-status"><span>JOB STATUS</span>${badge(data.overall_status)}</div>${jobTimer(data)}<button type="button" data-copy>Copy log</button><button type="button" data-refresh>Refresh</button><button type="button" data-dashboard-view="compact">Compact view</button></div></div><div class="plm-toolbar-bottom"><span class="plm-view-label">DELIVERABLE VIEW</span><div class="plm-toggle" role="group" aria-label="Audience view">${[['both','Both'],['user','User Only'],['tailor','Tailor Only']].map(([key,label]) => `<button type="button" data-role="${key}" aria-pressed="${role === key}">${label}</button>`).join('')}</div></div></div>
    <div class="plm-detailed-activity">${activityBanner(data, stages, selected, state)}</div><div class="plm-layout"><aside class="plm-sidebar"><div class="plm-sidebar-title">PIPELINE STAGES <span>12 STAGES</span></div><nav aria-label="Pipeline stages">${timeline}</nav></aside>
    <main class="plm-main"><div class="plm-heading"><div><div class="plm-eyebrow">STAGE ${String(selected.stage_number).padStart(2,'0')} / 12</div><h2>${esc(selected.name)}</h2><p>${esc(selected.activity_summary || 'No stage-specific activity recorded')}</p></div>${badge(selected.status)}</div>
    <div class="plm-inventory"><div><strong>Stage work-product inventory</strong><p>Recorded files and missing options only. This is not a replacement for missing deliverables or production approval.</p></div><div><button type="button" data-preview-url="/api/jobs/${encodeURIComponent(data.job_id)}/pipeline/stages/${encodeURIComponent(selected.stage_number)}/inventory.json" data-preview-type="json" data-preview-title="Stage inventory JSON">View JSON</button><button type="button" data-preview-url="/api/jobs/${encodeURIComponent(data.job_id)}/pipeline/stages/${encodeURIComponent(selected.stage_number)}/inventory.html" data-preview-type="html" data-preview-title="Stage workbook">View HTML</button></div></div>
    <div class="plm-warning">EVIDENCE &amp; PRODUCTION REVIEW<br><small>Options describe intended work products, not implemented capabilities. Observed means an operation was recorded, not that the entire stage is complete. Not recorded means no stage-specific telemetry was captured. An available file or simulation is not factory approval; verify physical samples and obtain authorized release before production.</small></div>
    ${progress}
    ${(selected.warnings || []).map(w => `<div class="plm-warning">REVIEW REQUIRED<br><small>${esc(w)}</small></div>`).join('')}
    <div class="plm-columns plm-role-${esc(role)}"><section class="plm-column plm-user"><h3>User Preview Deliverables <span>${user.length} items</span></h3><div class="plm-column-body">${userCards.map(deliverable).join('') || '<div class="plm-empty"><b>No user deliverables available</b><p>Files will appear here when produced by this job.</p></div>'}${selected.stage_number === 5 ? materialDefaultsForm(selected.material_defaults_form) + evidenceForm(selected.evidence_form) : ''}${(selected.observation_forms || []).filter(f => f.slot !== 'fit-pom').map(observationForm).join('')}${selected.stage_number === 9 && metric ? `<article class="plm-file"><strong>Recorded fit measurements</strong><div class="plm-metrics">${metric}</div></article>` : ''}</div></section>
    <section class="plm-column plm-tailor"><h3>Tailor / Factory Deliverables <span>${tailor.length} items</span></h3><div class="plm-column-body">${tailorCards.map(deliverable).join('') || '<div class="plm-empty"><b>No factory deliverables available</b><p>Production files and checks will appear when available.</p></div>'}${selected.stage_number === 5 ? materialDefaultsForm(selected.material_defaults_form) : ''}${evidenceForm(selected.evidence_form)}${(selected.observation_forms || []).filter(f => f.slot === 'fit-pom').map(observationForm).join('')}${metric ? `<article class="plm-file"><strong>Recorded measurements &amp; checks</strong><div class="plm-metrics">${metric}</div></article>` : ''}</div></section></div>
    <section class="plm-context"><h3>Stage activity</h3><div class="plm-context-grid"><p><b>Input</b>${esc(selected.input)}</p><p><b>Intended output</b>${esc(selected.intended_output)}</p></div>${(selected.actual_inputs || []).length ? `<p class="plm-actual">Job input: ${esc(selected.actual_inputs.join(' · '))}</p>` : ''}${ops || '<p class="plm-muted">No related operations recorded.</p>'}</section>
    ${(data.errors || []).length ? `<section class="plm-context"><h3>Job errors</h3>${data.errors.map(e=>`<p class="plm-error">${esc(e)}</p>`).join('')}</section>` : ''}
    <details class="plm-raw"><summary>Diagnostics &amp; raw events</summary><pre>${esc(JSON.stringify({recommendations:data.recommendations,events:data.events},null,2))}</pre></details></main></div></div>`;
}

// A standalone dialog stays open across pipeline refreshes and cleans up its viewer on close.
export function openFilePreview(url, title, type, model, downloadUrl=url) {
  let parsed;
  try { parsed = new URL(url, location.href); } catch { return; }
  if (parsed.origin !== location.origin || !parsed.pathname.startsWith('/api/')) return;
  document.querySelector('.plm-preview-dialog')?.close();
  const dialog = document.createElement('dialog');
  dialog.className = 'plm-preview-dialog';
  dialog.setAttribute('aria-labelledby', 'plm-preview-title');
  dialog.innerHTML = `<div class="plm-preview-header"><h2 id="plm-preview-title"></h2><button type="button" class="plm-preview-close" aria-label="Close preview">×</button></div><div class="plm-preview-body" aria-live="polite"></div><div class="plm-preview-footer"><a download>Download file</a></div>`;
  const body = dialog.querySelector('.plm-preview-body');
  dialog.querySelector('h2').textContent = title || 'File preview';
  let download = parsed;
  try { const candidate = new URL(downloadUrl, location.href); if(candidate.origin === location.origin && candidate.pathname.startsWith('/api/')) download = candidate; } catch {}
  dialog.querySelector('a').href = download.href;
  dialog.querySelector('button').onclick = () => dialog.close();
  dialog.addEventListener('click', event => {if (event.target === dialog) dialog.close();});
  const controller = new AbortController(); let dispose, objectUrl;
  dialog.addEventListener('close', () => {controller.abort(); dispose?.(); if (objectUrl) URL.revokeObjectURL(objectUrl); dialog.remove();}, {once:true});
  document.body.append(dialog); dialog.showModal();
  body.textContent = 'Loading preview…';
  const ext = parsed.pathname.split('.').pop().toLowerCase();
  const kind = type || ext;
  if (kind === 'glb' || ext === 'glb') {
    if (!model) {body.textContent = '3D preview is unavailable here. You can download the file instead.';return;}
    const node = document.createElement('div'); node.className='plm-preview-model';node.textContent='Loading 3D preview…';body.replaceChildren(node);
    dispose = model(node, parsed.href, true);return;
  }
  const isImage = ['image','svg','png','jpg','jpeg','webp'].includes(kind) || ['svg','png','jpg','jpeg','webp'].includes(ext);
  const isVideo = kind === 'video' || ['mp4','webm'].includes(ext);
  const isPdf = kind === 'pdf' || ext === 'pdf';
  const isHtml = kind === 'html' || ext === 'html';
  const isText = ['json','csv','txt','text'].includes(kind) || ['json','csv','txt'].includes(ext);
  if (!isImage && !isVideo && !isPdf && !isHtml && !isText) {
    body.textContent = 'This file format cannot be previewed in the browser. Use Download file to open it in a compatible application.';return;
  }
  fetch(parsed.href, {signal:controller.signal}).then(async response => {
    if (!response.ok) throw new Error(`Server returned ${response.status}`);
    if (isText) {
      const size = Number(response.headers.get('content-length'));
      if (size > 5 * 1024 * 1024) throw new Error('This text file is too large to preview.');
      let text = await response.text();
      if (text.length > 5 * 1024 * 1024) throw new Error('This text file is too large to preview.');
      if (kind === 'json' || ext === 'json') {try {text=JSON.stringify(JSON.parse(text), null, 2);} catch {}}
      const pre=document.createElement('pre');pre.textContent=text;body.replaceChildren(pre);return;
    }
    const blob=await response.blob(); if (!dialog.open) return;
    const mime = isPdf ? 'application/pdf' : isHtml ? 'text/html' : blob.type;
    objectUrl=URL.createObjectURL(new Blob([blob], {type:mime}));
    let viewer;
    if (isImage) {
      viewer=document.createElement('img');viewer.alt=title || 'File preview';
      if (parsed.pathname.endsWith('/stage2/overview.svg') || parsed.pathname.endsWith('/stage2/blueprint.svg')) {
        // A long sheet must scroll at readable width rather than shrinking to fit its height.
        body.style.alignItems='flex-start'; body.style.justifyContent='flex-start';
        viewer.style.width='100%'; viewer.style.maxWidth='none'; viewer.style.maxHeight='none'; viewer.style.flex='none';
        let zoom=1;
        const controls=document.createElement('span');controls.className='plm-pattern-zoom';
        for (const [caption,factor] of [['−',1/1.25],['+',1.25],['Fit',0]]) {
          const button=document.createElement('button');button.type='button';button.textContent=caption;
          button.setAttribute('aria-label',caption==='Fit'?'Fit overview to width':caption==='+'?'Zoom in':'Zoom out');
          button.onclick=()=>{zoom=factor ? Math.max(.5,Math.min(4,zoom*factor)) : 1;viewer.style.width=`${zoom*100}%`;};
          controls.append(button);
        }
        dialog.querySelector('.plm-preview-footer').prepend(controls);
      }
    }
    else if (isVideo) {viewer=document.createElement('video');viewer.controls=true;viewer.playsInline=true;}
    else {viewer=document.createElement('iframe');viewer.title=title || 'File preview';viewer.setAttribute('sandbox', isPdf ? 'allow-scripts allow-same-origin' : '');}
    viewer.src=objectUrl; viewer.addEventListener('error',()=>{body.textContent='This file could not be displayed. You can download it instead.';},{once:true});body.replaceChildren(viewer);
  }).catch(error => {if (error.name !== 'AbortError' && dialog.open) body.textContent=`Could not load preview: ${error.message}`;});
}

export function mountDashboard(container, data, state, callbacks = {}) {
  container.innerHTML = dashboardHTML(data, state);
  container.onclick = event => {
    const button = event.target.closest('button'); if (!button) return;
    if (button.dataset.previewUrl) {openFilePreview(button.dataset.previewUrl, button.dataset.previewTitle, button.dataset.previewType, callbacks.model, button.dataset.downloadUrl); return;}
    if (button.hasAttribute('data-add-pom')) {
      const list = button.closest('form')?.querySelector('[data-pom-list]');
      if (list && list.querySelectorAll('[data-pom-row]').length < 50) list.insertAdjacentHTML('beforeend', pomRow());
      return;
    }
    if (button.dataset.dashboardView) {state.view = button.dataset.dashboardView; callbacks.change?.(); return;}
    if (button.hasAttribute('data-follow-live')) {const active = runningStage(data, data.stages || []); if (active) {state.followLive = true; state.stage = active.stage_number; callbacks.change?.();} return;}
    if (button.dataset.stage) {state.followLive = false; state.stage = Number(button.dataset.stage); if (state.view !== 'detailed') state.view = 'detailed'; captureUiDiagnostic('debug','Stage selected',{stage:state.stage}); callbacks.change?.();}
    if (button.dataset.role) {state.role = button.dataset.role; captureUiDiagnostic('debug','Audience selected',{role:state.role}); callbacks.change?.();}
    if (button.hasAttribute('data-copy-url')) {
      const url = button.dataset.copyUrl;
      if (/^\/api\/(jobs|avatars)\/[A-Za-z0-9_-]+\/artifacts\/[A-Za-z0-9._/-]+$/.test(url)) {
        if (!navigator.clipboard?.writeText) {button.textContent='Copy unavailable';return;}
        navigator.clipboard.writeText(new URL(url, location.origin).href).then(()=>{button.textContent='Link copied';}).catch(()=>{button.textContent='Copy unavailable';});
      }
    }
    if (button.hasAttribute('data-copy')) callbacks.copy?.(button);
    if (button.hasAttribute('data-refresh')) callbacks.refresh?.(button);
  };
  container.querySelectorAll('[data-upload-url]').forEach(input => input.addEventListener('change', async () => {
    const file = input.files?.[0], url = input.dataset.uploadUrl;
    if (!file || !/^\/api\/jobs\/[A-Za-z0-9_-]+\/pipeline\/(?:attachments\/(?:construction-spec|material-bom|lab-dip)|review\/(?:physical-tests|lab-dip|fit-sample|pp-approval))$/.test(url)) return;
    const message = input.closest('.plm-file').querySelector('.plm-upload-message');
    if (file.size > 10 * 1024 * 1024) {message.textContent = 'File must be 10 MB or smaller.'; input.value = ''; return;}
    input.disabled = true; message.textContent = 'Uploading…';
    try {
      const response = await fetch(url, {method:'POST', headers:{'Content-Type':'application/octet-stream'}, body:file});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || `Upload failed (${response.status})`);
      message.textContent = result.note || 'Uploaded.';
      callbacks.refresh?.();
    } catch (error) {captureUiDiagnostic('error','Evidence upload failed',error);message.textContent = error.message || 'Upload failed.';}
    finally {input.disabled = false; input.value = '';}
  }));
  container.querySelectorAll('[data-material-defaults]').forEach(form => form.addEventListener('submit', async event => {
    event.preventDefault();
    const url=form.dataset.materialDefaults;
    if (!/^\/api\/jobs\/[A-Za-z0-9_-]+\/pipeline\/material-defaults$/.test(url)) return;
    const output=form.querySelector('[data-material-message]');
    const pieces=Array.from(form.querySelectorAll('[data-material-piece]')).map(section=>{
      const values={};
      for (const input of section.querySelectorAll('input[name]')) {
        const value=input.value.trim();
        if(value) values[input.name]=input.type==='number' ? Number(value) : value;
      }
      return values;
    });
    output.textContent='Saving…';
    try {
      const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pieces})});
      const result=await response.json();
      if(!response.ok) throw new Error(result.error || 'Save failed');
      output.textContent='Saved; pending verification.';callbacks.refresh?.();
    } catch(error) {captureUiDiagnostic('error','Material draft save failed',error);output.textContent=error.message || 'Save failed';}
  }));
  container.querySelectorAll('[data-evidence-form]').forEach(form => form.addEventListener('submit', async event => {
    event.preventDefault();
    const url = form.dataset.evidenceForm;
    if (!/^\/api\/jobs\/[A-Za-z0-9_-]+\/pipeline\/records\/(physical-tests|lab-dip)$/.test(url)) return;
    const output = form.querySelector('[data-evidence-message]');
    const values = {};
    for (const field of form.querySelectorAll('input[name]')) {
      if (!field.value.trim()) continue;
      values[field.name] = field.type === 'number' ? Number(field.value) : field.value;
    }
    output.textContent = 'Saving…';
    try {
      const response = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(values)});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Save failed (${response.status})`);
      output.textContent = 'Saved; pending verification.'; callbacks.refresh?.();
    } catch (error) {captureUiDiagnostic('error','Record save failed',error);output.textContent = error.message || 'Save failed';}
  }));
  container.querySelectorAll('[data-observation-form]').forEach(form => form.addEventListener('submit', async event => {
    event.preventDefault();
    const url = form.dataset.observationForm, slot = form.dataset.observationSlot;
    if (!/^\/api\/jobs\/[A-Za-z0-9_-]+\/pipeline\/observations\/(fit-pom|fit-feedback|runway-feedback)$/.test(url)) return;
    const output = form.querySelector('[data-observation-message]');
    const values = {observer:form.elements.observer.value, notes:form.elements.notes.value};
    if (slot === 'fit-pom') {
      values.sample_id = form.elements.sample_id.value;
      values.measurements = Array.from(form.querySelectorAll('[data-pom-row]')).map(row => {
        const get = name => row.querySelector(`[name="${name}"]`).value.trim();
        const num = name => get(name) === '' ? null : Number(get(name));
        return {point:get('point'),method:get('method'),target_cm:num('target_cm'),actual_cm:num('actual_cm'),tolerance_cm:num('tolerance_cm')};
      }).filter(row => row.point || row.actual_cm !== null);
    }
    output.textContent = 'Saving…';
    try {
      const response = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(values)});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Save failed (${response.status})`);
      output.textContent = 'Saved; pending verification.'; callbacks.refresh?.();
    } catch (error) {captureUiDiagnostic('error','Record save failed',error);output.textContent = error.message || 'Save failed';}
  }));
  container.querySelectorAll('[data-model-url]').forEach(node => callbacks.model?.(node, node.dataset.modelUrl));
}
