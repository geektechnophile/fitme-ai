export function pipelineGuideText(stages = []) {
  if (!stages.length) return '';
  return ['Recorded job activity', ...stages.flatMap(stage => [
    `${stage.n}. ${stage.title}`,
    `   ${stage.activity ? `Related activity: ${stage.activity.title} — ${stage.activity.status} — ${stage.activity.detail || ''}` : 'No stage-specific activity recorded'}`,
    `   Input: ${stage.input}`, `   Available job input: ${(stage.actual_inputs || []).join(', ') || 'Not available'}`,
    `   Intended output: ${stage.output}`, `   Available output: ${(stage.artifacts || []).join(', ') || 'None yet'}`
  ])].join('\n');
}

export function createPipelineGuide(stages, doc = document, onPreview = () => {}) {
  const section = doc.createElement('section'); section.className = 'pipeline-guide';
  section.setAttribute('aria-label', 'Recorded job activity');
  const heading = doc.createElement('h3'); heading.textContent = 'Recorded job activity';
  const list = doc.createElement('ol'); list.className = 'pipeline-guide-list';
  for (const stage of stages || []) {
    const item = doc.createElement('li'); item.className = 'pipeline-guide-stage';
    const number = doc.createElement('span'); number.className = 'pipeline-guide-number'; number.textContent = stage.n;
    const body = doc.createElement('div');
    const title = doc.createElement('h4'); title.textContent = stage.title;
    const activity = doc.createElement('p'); activity.className = 'pipeline-stage-activity';
    activity.textContent = stage.activity ? `Related activity: ${stage.activity.title} — ${stage.activity.status}${stage.activity.detail ? ` · ${stage.activity.detail}` : ''}` : 'No stage-specific activity recorded';
    const line = (label, text) => {const p=doc.createElement('p'), strong=doc.createElement('strong');strong.textContent=label;p.append(strong,doc.createTextNode(text));return p;};
    body.append(title, activity, line('Input', stage.input), line('Available job input', (stage.actual_inputs || []).join(', ') || 'Not available'), line('Intended output', stage.output));
    const files = doc.createElement('div'); files.className = 'pipeline-stage-files';
    if (!(stage.artifacts || []).length) files.textContent = 'Output preview: not available yet';
    for (const file of stage.artifacts || []) {
      const button = doc.createElement('button'); button.type = 'button'; button.textContent = `Preview ${file}`;
      button.addEventListener('click', () => onPreview(file)); files.append(button);
    }
    body.append(files); item.append(number, body); list.append(item);
  }
  section.append(heading, list); return section;
}
