// The stage guide describes intended work; it is not per-stage job telemetry.
export const pipelineGuideNotice = 'Stage inputs and outputs are a workflow guide, not proof of completion or support for every example format. Actual job activity is shown below.';

export function pipelineGuideText(stages = []) {
  if (!stages.length) return '';
  return ['Garment pipeline guide', pipelineGuideNotice, ...stages.flatMap(stage => [
    `${stage.n}. ${stage.title}`, `   Input: ${stage.input}`, `   Intended output: ${stage.output}`
  ])].join('\n');
}

export function createPipelineGuide(stages, doc = document) {
  const section = doc.createElement('section');
  section.className = 'pipeline-guide';
  section.setAttribute('aria-label', 'Garment pipeline stages');
  const heading = doc.createElement('h3'); heading.textContent = 'Garment pipeline';
  const notice = doc.createElement('p'); notice.className = 'pipeline-guide-notice'; notice.textContent = pipelineGuideNotice;
  const list = doc.createElement('ol'); list.className = 'pipeline-guide-list';
  for (const stage of stages || []) {
    const item = doc.createElement('li'); item.className = 'pipeline-guide-stage';
    const number = doc.createElement('span'); number.className = 'pipeline-guide-number'; number.textContent = stage.n;
    const body = doc.createElement('div');
    const title = doc.createElement('h4'); title.textContent = stage.title;
    const input = doc.createElement('p'); const inputLabel = doc.createElement('strong');
    inputLabel.textContent = 'Input'; input.append(inputLabel, doc.createTextNode(stage.input));
    const output = doc.createElement('p'); const outputLabel = doc.createElement('strong');
    outputLabel.textContent = 'Intended output'; output.append(outputLabel, doc.createTextNode(stage.output));
    body.append(title, input, output); item.append(number, body); list.append(item);
  }
  section.append(heading, notice, list); return section;
}
