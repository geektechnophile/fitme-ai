// Reproduce the two skirt-panel reference paths; this is not a complete dress.
import { Sophie } from '@freesewing/sophie'
import { cisFemaleAdult38 } from '@freesewing/models'
import { writeFileSync } from 'node:fs'

const draft = new Sophie({ measurements: cisFemaleAdult38 }).draft()
const parts = draft.parts[0]
const point = p => [p.x, p.y]
const extract = name => {
  const part = parts[`sophie.${name}Panel`]
  const seam = part.paths.seam
  const fold = part.paths[`${name}Fold`]
  const ops = [...seam.ops, ...fold.ops.slice(1)]
  return {
    edges: ops.slice(1).map((op, i) => ({
      start: point(ops[i].to), end: point(op.to),
      ...(op.type === 'curve' ? { controls: [point(op.cp1), point(op.cp2)] } : {}),
    })),
    seamLengthMm: seam.length(), foldLengthMm: fold.length(),
  }
}
const doc = {
  source: '@freesewing/sophie@4.10.2', model: '@freesewing/models cisFemaleAdult38',
  units: 'mm', measurements: cisFemaleAdult38, options: draft.settings[0].options,
  panels: { front: extract('front'), back: extract('back') },
}
writeFileSync(new URL('../../server/tests/fixtures/sophie-skirt-reference.json', import.meta.url), JSON.stringify(doc, null, 2) + '\n')
