const seconds = value => value == null ? '' : ` · ${value}s`;
const activityText = stage => stage.activity ? `Related activity: ${stage.activity.title} — ${stage.activity.status}${stage.activity.detail ? ` · ${stage.activity.detail}` : ''}` : 'No stage-specific activity recorded';
export function pipelineGuideText(stages = []) {
  if (!stages.length) return '';
  return ['Recorded job activity', ...stages.flatMap(stage => [
    `${stage.n}. ${stage.title}`, `   ${activityText(stage)}`,
    `   Input: ${stage.input}`, `   Available job input: ${(stage.actual_inputs || []).join(', ') || 'Not available'}`,
    `   Intended output: ${stage.output}`, `   Available output: ${(stage.artifacts || []).join(', ') || 'None yet'}`,
    ...(stage.operations || []).flatMap(op => [
      `   Related operation: ${op.title} — ${op.status}${seconds(op.seconds)}`,
      ...(op.detail ? [`      ${op.detail}`] : []),
      ...(op.items || []).map(item => `      ${item.source}: ${item.label}${seconds(item.seconds)}`),
      ...(op.errors || []).map(error => `      ERROR: ${error}`)
    ])
  ])].join('\n');
}

export function createPipelineGuide(stages, doc = document, onPreview = () => {}) {
  const section = doc.createElement('section'); section.className = 'pipeline-guide';
  section.setAttribute('aria-label', 'Recorded job activity');
  const heading = doc.createElement('h3'); heading.textContent = 'Recorded job activity';
  const list = doc.createElement('ol'); list.className = 'pipeline-guide-list';
  for (const stage of stages || []) {
    const item = doc.createElement('li');
    const running = stage.activity?.status === 'running' || (stage.operations || []).some(op => op.status === 'running');
    item.className = `pipeline-guide-stage${running ? ' is-running' : ''}`;
    const number = doc.createElement('span'); number.className = 'pipeline-guide-number'; number.textContent = stage.n;
    const body = doc.createElement('div');
    const title = doc.createElement('h4'); title.textContent = stage.title;
    const activity = doc.createElement('p'); activity.className = 'pipeline-stage-activity'; activity.textContent = activityText(stage);
    const line = (label, text) => {const p=doc.createElement('p'), strong=doc.createElement('strong');strong.textContent=label;p.append(strong,doc.createTextNode(text));return p;};
    body.append(title, activity, line('Input', stage.input), line('Available job input', (stage.actual_inputs || []).join(', ') || 'Not available'), line('Intended output', stage.output));
    const files = doc.createElement('div'); files.className = 'pipeline-stage-files';
    if (!(stage.artifacts || []).length) files.textContent = 'Output preview: not available yet';
    for (const file of stage.artifacts || []) {
      const button = doc.createElement('button'); button.type = 'button'; button.textContent = `Preview ${file}`;
      button.addEventListener('click', () => onPreview(file)); files.append(button);
    }
    body.append(files);
    for (const op of stage.operations || []) {
      const box = doc.createElement('div'); box.className = 'pipeline-operation';
      const name = doc.createElement('div'); name.className='pipeline-operation-head';
      const label = doc.createElement('b'); label.textContent = `Related operation · ${op.title}`;
      const status = doc.createElement('span'); status.className = `pipeline-operation-status${op.status === 'running' ? ' is-running' : ''}`; status.textContent = `${op.status}${seconds(op.seconds)}`;
      name.append(label,status); box.append(name);
      if(op.detail){const detail=doc.createElement('p');detail.textContent=op.detail;box.append(detail);}
      for(const detail of op.items || []){const row=doc.createElement('p');row.textContent=`${detail.source === 'cached' ? 'Used cached' : 'Created'}: ${detail.label}${seconds(detail.seconds)}`;box.append(row);}
      for(const error of op.errors || []){const row=doc.createElement('p');row.className='pipeline-operation-error';row.textContent=`Error: ${error}`;box.append(row);}
      body.append(box);
    }
    item.append(number, body); list.append(item);
  }
  section.append(heading, list); return section;
}
