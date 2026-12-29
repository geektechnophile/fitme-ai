import { motion } from "framer-motion";

/**
 * An engraved figure study — a fashion croquis, not a photo.
 *
 * Nothing is fetched: every line is drawn here, so the icons work offline and can
 * animate (strokes draw in, the plinth ring turns). Depth comes from the cues an
 * illustrator uses on paper — cast shadow, one warm rim light, a graded fill across
 * the form, cross-hatching on the shadow side.
 *
 * `instant` renders the finished state with no animation (used by the raster harness).
 */

const SPEC = {
  man: { shoulder: 31, chest: 26, waist: 19.5, hip: 23, neck: 7.5, headR: 15, headRX: 12.4 },
  woman: { shoulder: 24.5, chest: 23.5, waist: 15, hip: 26, neck: 6.2, headR: 14.4, headRX: 11.6 },
  boy: { shoulder: 21, chest: 18.5, waist: 15.5, hip: 17.5, neck: 5.6, headR: 15.8, headRX: 13 },
  girl: { shoulder: 19, chest: 17.5, waist: 13, hip: 18.5, neck: 5.2, headR: 15.2, headRX: 12.6 },
};

function geom(kind) {
  const s = SPEC[kind] || SPEC.man;
  const cx = 80;
  const headTop = 28;
  const headY = headTop + s.headR;
  const chin = headY + s.headR * 1.1;
  const neckY = chin + 7;
  const shoulderY = neckY + 4;
  const chestY = shoulderY + 28;
  const waistY = shoulderY + 52;
  const hipY = shoulderY + 74;
  const crotchY = hipY + 9;
  const kneeY = hipY + 60;
  const ankleY = hipY + 112;
  const groundY = ankleY + 6;
  return { s, cx, headY, headRX: s.headRX, neckY, shoulderY, chestY, waistY, hipY, crotchY, kneeY, ankleY, groundY };
}

/** Torso: shoulders → armhole → waist → hip, mirrored about the centre line. */
function torsoPath(g) {
  const { s, cx, neckY, shoulderY, chestY, waistY, hipY } = g;
  const nx = s.neck;
  const sh = s.shoulder;
  const ch = s.chest;
  const wa = s.waist;
  const hi = s.hip;
  return [
    `M ${cx - nx} ${neckY - 3}`,
    `C ${cx - nx - 7} ${neckY + 1} ${cx - sh} ${shoulderY - 13} ${cx - sh} ${shoulderY + 2}`,
    `C ${cx - sh + 1} ${shoulderY + 16} ${cx - ch - 1} ${chestY - 16} ${cx - ch} ${chestY - 2}`,
    `C ${cx - ch + 1} ${waistY - 18} ${cx - wa - 1} ${waistY - 8} ${cx - wa} ${waistY + 2}`,
    `C ${cx - wa - 0.5} ${waistY + 12} ${cx - hi + 1} ${hipY - 16} ${cx - hi} ${hipY}`,
    `C ${cx - hi - 0.5} ${hipY + 8} ${cx - hi + 5} ${hipY + 13} ${cx - hi + 12} ${hipY + 14}`,
    `Q ${cx} ${hipY + 17} ${cx + hi - 12} ${hipY + 14}`,
    `C ${cx + hi - 5} ${hipY + 13} ${cx + hi + 0.5} ${hipY + 8} ${cx + hi} ${hipY}`,
    `C ${cx + hi - 1} ${hipY - 16} ${cx + wa + 0.5} ${waistY + 12} ${cx + wa} ${waistY + 2}`,
    `C ${cx + wa + 1} ${waistY - 8} ${cx + ch - 1} ${waistY - 18} ${cx + ch} ${chestY - 2}`,
    `C ${cx + ch + 1} ${chestY - 16} ${cx + sh - 1} ${shoulderY + 16} ${cx + sh} ${shoulderY + 2}`,
    `C ${cx + sh} ${shoulderY - 13} ${cx + nx + 7} ${neckY + 1} ${cx + nx} ${neckY - 3}`,
    `C ${cx + nx * 0.5} ${neckY + 3} ${cx - nx * 0.5} ${neckY + 3} ${cx - nx} ${neckY - 3}`,
    "Z",
  ].join(" ");
}

function legPath(g, side) {
  const { s, cx, hipY, crotchY, kneeY, ankleY } = g;
  const dir = side === "left" ? -1 : 1;
  const hi = s.hip;
  const outerTop = cx + dir * (hi - 2);
  const outerKnee = cx + dir * (hi * 0.62);
  const outerCalf = cx + dir * (hi * 0.5);
  const outerAnkle = cx + dir * (hi * 0.44);
  const innerCrotch = cx + dir * 3;
  const innerKnee = cx + dir * (hi * 0.17);
  const innerCalf = cx + dir * (hi * 0.23);
  const innerAnkle = cx + dir * (hi * 0.13);
  const calfY = kneeY + (ankleY - kneeY) * 0.3;
  return [
    `M ${outerTop} ${hipY - 8}`,
    `C ${outerTop + dir * 0.5} ${hipY + 26} ${outerKnee + dir * 1.5} ${kneeY - 24} ${outerKnee} ${kneeY}`,
    `C ${outerKnee + dir * 2} ${kneeY + 16} ${outerCalf} ${calfY - 14} ${outerCalf} ${calfY}`,
    `C ${outerCalf} ${calfY + 22} ${outerAnkle + dir * 1} ${ankleY - 24} ${outerAnkle} ${ankleY}`,
    `L ${outerAnkle + dir * 4} ${ankleY + 1}`,
    `L ${innerAnkle - dir * 1} ${ankleY + 1}`,
    `C ${innerAnkle} ${ankleY - 28} ${innerCalf + dir * 1} ${calfY + 16} ${innerCalf} ${calfY}`,
    `C ${innerCalf} ${calfY - 18} ${innerKnee + dir * 2} ${kneeY + 12} ${innerKnee} ${kneeY}`,
    `C ${innerKnee + dir * 3} ${kneeY - 30} ${innerCrotch + dir * 4} ${crotchY + 12} ${innerCrotch} ${crotchY - 4}`,
    "Z",
  ].join(" ");
}

/** A brief keeps the croquis decent and hides the awkward hip-to-leg join. */
function briefPath(g) {
  const { s, cx, hipY, crotchY } = g;
  const hi = s.hip * 0.94;
  return [
    `M ${cx - hi} ${hipY - 6}`,
    `L ${cx + hi} ${hipY - 6}`,
    `C ${cx + hi * 0.96} ${hipY + 10} ${cx + 7} ${crotchY - 1} ${cx} ${crotchY + 2}`,
    `C ${cx - 7} ${crotchY - 1} ${cx - hi * 0.96} ${hipY + 10} ${cx - hi} ${hipY - 6}`,
    "Z",
  ].join(" ");
}

function armPath(g, side) {
  const { s, cx, shoulderY, hipY } = g;
  const dir = side === "left" ? -1 : 1;
  const x0 = cx + dir * (s.shoulder - 1.5);
  const elbowY = shoulderY + 62;
  const wristY = hipY + 38;
  return [
    `M ${x0 - dir * 2} ${shoulderY + 3}`,
    `C ${x0 + dir * 8} ${shoulderY + 12} ${x0 + dir * 10} ${elbowY - 24} ${x0 + dir * 8} ${elbowY}`,
    `C ${x0 + dir * 7} ${elbowY + 22} ${x0 + dir * 6} ${wristY - 20} ${x0 + dir * 6} ${wristY}`,
    `L ${x0 - dir * 3} ${wristY}`,
    `C ${x0 - dir * 3} ${wristY - 22} ${x0 - dir * 4} ${elbowY + 14} ${x0 - dir * 5} ${elbowY - 2}`,
    `C ${x0 - dir * 6} ${shoulderY + 26} ${x0 - dir * 8} ${shoulderY + 12} ${x0 - dir * 9} ${shoulderY + 5}`,
    "Z",
  ].join(" ");
}

function handPos(g, side) {
  const { s, cx, shoulderY, hipY } = g;
  const dir = side === "left" ? -1 : 1;
  const x0 = cx + dir * (s.shoulder - 1.5);
  return { x: x0 + dir * 1.5, y: hipY + 38 + 4, rx: 4.3, ry: 6.2 };
}

/** Front-facing feet: short rounded wedges with a heel. */
function footPath(g, side) {
  const { s, cx, ankleY } = g;
  const dir = side === "left" ? -1 : 1;
  const x = cx + dir * s.waist * 0.47;
  return `M ${x - 6.5} ${ankleY - 5} L ${x + 6.5} ${ankleY - 5} Q ${x + 10} ${ankleY + 6} ${x + 6} ${ankleY + 8} L ${x - 5.5} ${ankleY + 8} Q ${x - 9.5} ${ankleY + 6} ${x - 6.5} ${ankleY - 5} Z`;
}

/**
 * Hair is drawn in two passes so it can sit on both sides of the head:
 * `part="back"` behind the skull (length, tails), `part="front"` over the crown.
 */
function Hair({ kind, g, accent, part }) {
  const { cx, headY, headRX, s } = g;
  const r = headRX;
  const ry = s.headR;
  const crown = headY - ry * 1.02;

  if (kind === "woman" && part === "back") {
    return (
      <path
        d={`M ${cx - r * 1.02} ${crown + 2}
            C ${cx - r * 1.3} ${crown - 6} ${cx + r * 1.3} ${crown - 6} ${cx + r * 1.02} ${crown + 2}
            C ${cx + r * 1.15} ${headY + 26} ${cx + r * 1.7} ${headY + 50} ${cx + r * 1.3} ${headY + 64}
            C ${cx + r * 0.8} ${headY + 48} ${cx + r * 0.72} ${headY + 20} ${cx + r * 0.76} ${headY + 4}
            L ${cx - r * 0.76} ${headY + 4}
            C ${cx - r * 0.72} ${headY + 20} ${cx - r * 0.8} ${headY + 48} ${cx - r * 1.3} ${headY + 64}
            C ${cx - r * 1.7} ${headY + 50} ${cx - r * 1.15} ${headY + 26} ${cx - r * 1.02} ${crown + 2} Z`}
        fill={accent}
        fillOpacity="0.26"
        stroke={accent}
        strokeOpacity="0.8"
        strokeWidth="0.9"
      />
    );
  }
  if (kind === "woman" && part === "front") {
    return (
      <g>
        <path
          d={`M ${cx - r * 1.03} ${headY - ry * 0.16}
              C ${cx - r * 1.1} ${crown - 3} ${cx + r * 1.1} ${crown - 3} ${cx + r * 1.03} ${headY - ry * 0.16}
              C ${cx + r * 0.62} ${headY - ry * 0.62} ${cx + r * 0.2} ${headY - ry * 0.5} ${cx} ${headY - ry * 0.34}
              C ${cx - r * 0.2} ${headY - ry * 0.5} ${cx - r * 0.62} ${headY - ry * 0.62} ${cx - r * 1.03} ${headY - ry * 0.16} Z`}
          fill={accent}
          fillOpacity="0.4"
          stroke={accent}
          strokeOpacity="0.9"
          strokeWidth="0.85"
        />
        <path
          d={`M ${cx - r * 1.02} ${headY - ry * 0.2} C ${cx - r * 1.2} ${headY + 14} ${cx - r * 1.15} ${headY + 34} ${cx - r * 1.05} ${headY + 46}
              L ${cx - r * 0.74} ${headY + 8} Z`}
          fill={accent}
          fillOpacity="0.32"
          stroke={accent}
          strokeOpacity="0.7"
          strokeWidth="0.7"
        />
        <path
          d={`M ${cx + r * 1.02} ${headY - ry * 0.2} C ${cx + r * 1.2} ${headY + 14} ${cx + r * 1.15} ${headY + 34} ${cx + r * 1.05} ${headY + 46}
              L ${cx + r * 0.74} ${headY + 8} Z`}
          fill={accent}
          fillOpacity="0.32"
          stroke={accent}
          strokeOpacity="0.7"
          strokeWidth="0.7"
        />
      </g>
    );
  }
  if (kind === "girl" && part === "back") {
    return (
      <g fill={accent} fillOpacity="0.34" stroke={accent} strokeOpacity="0.85" strokeWidth="0.8">
        <ellipse cx={cx - r * 1.28} cy={headY + 20} rx={r * 0.38} ry={ry * 0.62} />
        <ellipse cx={cx + r * 1.28} cy={headY + 20} rx={r * 0.38} ry={ry * 0.62} />
      </g>
    );
  }
  if (kind === "girl" && part === "front") {
    return (
      <g>
        <path
          d={`M ${cx - r * 1.02} ${headY - ry * 0.1}
              C ${cx - r * 1.08} ${crown - 4} ${cx + r * 1.08} ${crown - 4} ${cx + r * 1.02} ${headY - ry * 0.1}
              C ${cx + r * 0.6} ${headY - ry * 0.78} ${cx - r * 0.6} ${headY - ry * 0.78} ${cx - r * 1.02} ${headY - ry * 0.1} Z`}
          fill={accent}
          fillOpacity="0.4"
          stroke={accent}
          strokeOpacity="0.9"
          strokeWidth="0.85"
        />
        <path d={`M ${cx - r * 1.1} ${headY - ry * 0.5} L ${cx - r * 1.34} ${headY - ry * 0.9}`} stroke={accent} strokeWidth="2.4" strokeLinecap="round" />
        <path d={`M ${cx + r * 1.1} ${headY - ry * 0.5} L ${cx + r * 1.34} ${headY - ry * 0.9}`} stroke={accent} strokeWidth="2.4" strokeLinecap="round" />
      </g>
    );
  }
  if (kind === "boy" && part === "front") {
    return (
      <path
        d={`M ${cx - r} ${headY - ry * 0.12} C ${cx - r * 1.06} ${crown - 4} ${cx + r * 1.0} ${crown - 5} ${cx + r} ${headY - ry * 0.1}
            L ${cx + r * 0.66} ${headY - ry * 0.54} L ${cx + r * 0.34} ${headY - ry * 0.06} L ${cx} ${headY - ry * 0.62}
            L ${cx - r * 0.4} ${headY - ry * 0.1} L ${cx - r * 0.7} ${headY - ry * 0.56} Z`}
        fill={accent}
        fillOpacity="0.36"
        stroke={accent}
        strokeOpacity="0.85"
        strokeWidth="0.85"
      />
    );
  }
  if (part === "front") {
    return (
      <path
        d={`M ${cx - r * 0.99} ${headY - ry * 0.06} C ${cx - r * 1.06} ${crown - 4} ${cx + r * 1.06} ${crown - 4} ${cx + r * 0.99} ${headY - ry * 0.06}
            C ${cx + r * 0.56} ${headY - ry * 0.74} ${cx - r * 0.56} ${headY - ry * 0.74} ${cx - r * 0.99} ${headY - ry * 0.06} Z`}
        fill={accent}
        fillOpacity="0.32"
        stroke={accent}
        strokeOpacity="0.8"
        strokeWidth="0.85"
      />
    );
  }
  return null;
}

export default function FigureSketch({ kind = "man", accent = "#c9a227", ink = "#241b12", active = false, instant = false }) {
  const g = geom(kind);
  const { s, cx, headY, headRX, neckY, shoulderY, waistY, hipY, groundY } = g;
  const uid = `fig-${kind}`;
  const ry = s.headR;
  const leftHand = handPos(g, "left");
  const rightHand = handPos(g, "right");

  const draw = (delay = 0) =>
    instant ? {} : { initial: { pathLength: 0, opacity: 0 }, animate: { pathLength: 1, opacity: 1 }, transition: { duration: 1.2, delay, ease: [0.2, 0.7, 0.2, 1] } };
  const fade = (delay = 0) => (instant ? {} : { initial: { opacity: 0 }, animate: { opacity: 1 }, transition: { duration: 0.7, delay } });

  return (
    <svg viewBox="0 0 160 292" className="sketch" role="img" aria-label={`${kind} figure study`}>
      <defs>
        <linearGradient id={`${uid}-skin`} x1="0" y1="0" x2="1" y2="0.25">
          <stop offset="0%" stopColor="#fcf3e0" />
          <stop offset="34%" stopColor="#f2e3c4" />
          <stop offset="76%" stopColor="#ddc7a4" />
          <stop offset="100%" stopColor="#bda583" />
        </linearGradient>
        <linearGradient id={`${uid}-cloth`} x1="0" y1="0" x2="0.9" y2="1">
          <stop offset="0%" stopColor={accent} stopOpacity="0.48" />
          <stop offset="58%" stopColor={accent} stopOpacity="0.26" />
          <stop offset="100%" stopColor={ink} stopOpacity="0.52" />
        </linearGradient>
        <radialGradient id={`${uid}-ground`} cx="0.5" cy="0.5" r="0.5">
          <stop offset="0%" stopColor={ink} stopOpacity="0.38" />
          <stop offset="62%" stopColor={ink} stopOpacity="0.13" />
          <stop offset="100%" stopColor={ink} stopOpacity="0" />
        </radialGradient>
        <pattern id={`${uid}-hatch`} width="4.5" height="4.5" patternUnits="userSpaceOnUse" patternTransform="rotate(40)">
          <line x1="0" y1="0" x2="0" y2="4.5" stroke={ink} strokeWidth="0.5" strokeOpacity="0.24" />
        </pattern>
        <clipPath id={`${uid}-clip`}>
          <path d={torsoPath(g)} />
        </clipPath>
        <filter id={`${uid}-soft`} x="-40%" y="-40%" width="180%" height="180%">
          <feGaussianBlur stdDeviation="2.4" />
        </filter>
      </defs>

      {/* plinth */}
      <ellipse cx={cx} cy={groundY + 4} rx={52} ry={11} fill={`url(#${uid}-ground)`} />
      <ellipse cx={cx} cy={groundY + 4} rx={40} ry={7.5} fill="none" stroke={accent} strokeOpacity="0.38" strokeWidth="0.7" strokeDasharray="2 4" />

      {/* hair that falls behind the head */}
      <Hair kind={kind} g={g} accent={accent} part="back" />

      {/* legs, feet, arms — torso is laid over the hip line afterwards */}
      <motion.path d={legPath(g, "left")} fill={`url(#${uid}-cloth)`} stroke={ink} strokeWidth="1.25" strokeLinejoin="round" {...draw(0.16)} />
      <motion.path d={legPath(g, "right")} fill={`url(#${uid}-cloth)`} stroke={ink} strokeWidth="1.25" strokeLinejoin="round" {...draw(0.2)} />
      <path d={footPath(g, "left")} fill={`url(#${uid}-skin)`} stroke={ink} strokeWidth="1.05" />
      <path d={footPath(g, "right")} fill={`url(#${uid}-skin)`} stroke={ink} strokeWidth="1.05" />

      <motion.path d={armPath(g, "left")} fill={`url(#${uid}-skin)`} stroke={ink} strokeWidth="1.15" strokeLinejoin="round" {...draw(0.1)} />
      <motion.path d={armPath(g, "right")} fill={`url(#${uid}-skin)`} stroke={ink} strokeWidth="1.15" strokeLinejoin="round" {...draw(0.12)} />
      <ellipse cx={leftHand.x} cy={leftHand.y} rx={leftHand.rx} ry={leftHand.ry} fill={`url(#${uid}-skin)`} stroke={ink} strokeWidth="1.05" />
      <ellipse cx={rightHand.x} cy={rightHand.y} rx={rightHand.rx} ry={rightHand.ry} fill={`url(#${uid}-skin)`} stroke={ink} strokeWidth="1.05" />

      {/* torso */}
      <motion.path d={torsoPath(g)} fill={`url(#${uid}-skin)`} stroke={ink} strokeWidth="1.5" strokeLinejoin="round" {...draw(0)} />
      <g clipPath={`url(#${uid}-clip)`}>
        <rect x={cx + 2} y={neckY - 10} width="72" height={hipY - neckY + 42} fill={`url(#${uid}-hatch)`} />
        <rect x={cx + s.chest * 0.45} y={neckY - 10} width="72" height={hipY - neckY + 42} fill={ink} opacity="0.12" />
        <rect x={cx - s.chest * 0.9} y={neckY - 6} width="7" height={hipY - neckY + 30} fill="#fffdf6" opacity="0.5" />
        <rect x={cx - 72} y={neckY - 10} width="60" height={hipY - neckY + 42} fill="#fffaf0" opacity="0.3" />
        <path
          d={`M ${cx + s.chest * 0.16} ${neckY + 8} q ${s.chest * 0.46} ${(hipY - neckY) * 0.32} ${s.chest * 0.08} ${(hipY - neckY) * 0.8}`}
          stroke={ink}
          strokeOpacity="0.14"
          strokeWidth="1.6"
          fill="none"
          filter={`url(#${uid}-soft)`}
        />
      </g>

      <path d={briefPath(g)} fill={`url(#${uid}-cloth)`} stroke={ink} strokeWidth="1.3" strokeLinejoin="round" />
      <path d={briefPath(g)} fill="none" stroke={accent} strokeOpacity="0.6" strokeWidth="0.8" transform="translate(0,1.4)" />

      {/* neck + head */}
      <path
        d={`M ${cx - s.neck * 0.74} ${neckY - 12} L ${cx - s.neck * 0.62} ${headY + ry * 0.6} L ${cx + s.neck * 0.62} ${headY + ry * 0.6} L ${cx + s.neck * 0.74} ${neckY - 12} Z`}
        fill={`url(#${uid}-skin)`}
        stroke={ink}
        strokeWidth="1.05"
      />
      <motion.g {...fade(0.16)}>
        <ellipse cx={cx} cy={headY} rx={headRX} ry={ry} fill={`url(#${uid}-skin)`} stroke={ink} strokeWidth="1.4" />
        {/* jaw, brow, nose, mouth: the minimum that stops a head reading as a bubble */}
        <path
          d={`M ${cx - headRX * 0.92} ${headY + ry * 0.16} C ${cx - headRX * 0.64} ${headY + ry * 1.04} ${cx + headRX * 0.64} ${headY + ry * 1.04} ${cx + headRX * 0.92} ${headY + ry * 0.18}`}
          fill="none"
          stroke={ink}
          strokeOpacity="0.4"
          strokeWidth="0.8"
        />
        <path d={`M ${cx - headRX * 0.4} ${headY - ry * 0.1} q ${headRX * 0.4} ${ry * 0.09} ${headRX * 0.8} 0`} fill="none" stroke={ink} strokeOpacity="0.3" strokeWidth="0.7" />
        <path d={`M ${cx + headRX * 0.08} ${headY + ry * 0.02} q ${headRX * 0.22} ${ry * 0.28} ${-headRX * 0.08} ${ry * 0.36}`} fill="none" stroke={ink} strokeOpacity="0.24" strokeWidth="0.7" />
        <path d={`M ${cx - headRX * 0.2} ${headY + ry * 0.62} q ${headRX * 0.2} ${ry * 0.1} ${headRX * 0.4} 0`} fill="none" stroke={ink} strokeOpacity="0.28" strokeWidth="0.7" />
        <ellipse cx={cx + headRX * 0.58} cy={headY + ry * 0.12} rx={headRX * 0.34} ry={ry * 0.74} fill={ink} opacity="0.09" />
      </motion.g>
      <Hair kind={kind} g={g} accent={accent} part="front" />

      {/* rim light down the lit edge */}
      <path d={torsoPath(g)} fill="none" stroke={accent} strokeOpacity="0.45" strokeWidth="1.05" transform="translate(-1.4,-0.8)" />
      <path d={legPath(g, "left")} fill="none" stroke={accent} strokeOpacity="0.3" strokeWidth="0.85" transform="translate(-0.7,0)" />

      {/* tailor's marks */}
      <g stroke={accent} strokeOpacity="0.5" strokeWidth="0.65" strokeDasharray="3 3">
        <line x1={cx - s.shoulder - 11} y1={shoulderY + 3} x2={cx + s.shoulder + 11} y2={shoulderY + 3} />
        <line x1={cx - s.waist - 11} y1={waistY + 2} x2={cx + s.waist + 11} y2={waistY + 2} />
        <line x1={cx - s.hip - 11} y1={hipY} x2={cx + s.hip + 11} y2={hipY} />
      </g>
      <g fill={accent} fillOpacity="0.8" fontSize="5" fontFamily="EB Garamond, serif" letterSpacing="0.3">
        <text x={cx + s.shoulder + 13} y={shoulderY + 5}>
          shoulder
        </text>
        <text x={cx + s.waist + 13} y={waistY + 4}>
          waist
        </text>
        <text x={cx + s.hip + 13} y={hipY + 2}>
          hip
        </text>
      </g>

      {active && !instant && (
        <motion.circle
          cx={cx}
          cy={groundY + 4}
          r={52}
          fill="none"
          stroke={accent}
          strokeWidth="0.9"
          strokeDasharray="6 8"
          initial={{ opacity: 0, scale: 0.85 }}
          animate={{ opacity: 0.85, scale: 1, rotate: 360 }}
          transition={{ opacity: { duration: 0.4 }, scale: { duration: 0.6 }, rotate: { duration: 26, repeat: Infinity, ease: "linear" } }}
          style={{ transformOrigin: `${cx}px ${groundY + 4}px` }}
        />
      )}
    </svg>
  );
}
