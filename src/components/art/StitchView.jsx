/**
 * One view of the sewn garment — the front or the back — drawn from the draft itself.
 *
 * Every outline in here is a path that came out of `stitch.js`, which assembled it from the
 * panels FreeSewing or Seamly actually cut. Nothing is illustrated: the shoulder, the armhole,
 * the waist seam and the hem are where the draft put them, so a coat back looks like a coat back
 * and a trouser leg like a trouser leg, and neither is a drawing of the idea of one.
 *
 * A view may be `null` — an engine can draft a front and no back — in which case nothing is
 * drawn and the pane keeps its idle mark.
 */
export default function StitchView({ view, box, accent }) {
  if (!view) return null;
  return (
    <svg
      viewBox={box || view.viewBox}
      preserveAspectRatio="xMidYMid meet"
      role="presentation"
      focusable="false"
      data-panels={view.panelCount}
      style={accent ? { "--flat-accent": accent } : undefined}
    >
      {view.paths.map((piece, i) => (
        <path key={`p${i}`} d={piece.d} className="flat-piece" />
      ))}
      {view.seams.map((d, i) => (
        <path key={`s${i}`} d={d} className="flat-seam" />
      ))}
      {(view.folds || []).map((d, i) => (
        <path key={`f${i}`} d={d} className="flat-fold" />
      ))}
      {view.ticks.length ? <path d={view.ticks.join("")} className="flat-tick" /> : null}
    </svg>
  );
}
