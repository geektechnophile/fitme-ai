import { useCallback } from "react";

/**
 * The size bar: a printer's rule under the board. Drag it and every render on the
 * page grows or shrinks together (one CSS variable, `--zoom`), so the same page can
 * show all of a ten-piece rack at once or a couple of big plates.
 *
 * No words: the value is exposed through `aria-valuetext` for screen readers only.
 */
const MIN = 0.65;
const MAX = 1.9;
const STEPS = 25;

export default function SizeBar({ value, onChange }) {
  const commit = useCallback(
    (event) => {
      const next = Number(event.target.value);
      if (Number.isFinite(next)) onChange(Math.round(next * 100) / 100);
    },
    [onChange]
  );

  return (
    <div className="size-bar">
      <div className="size-track">
        <svg className="ruler" viewBox="0 0 100 26" preserveAspectRatio="none" aria-hidden="true">
          <line className="ruler-line" x1="0" y1="25.5" x2="100" y2="25.5" />
          {Array.from({ length: STEPS + 1 }, (_, i) => {
            const x = (i / STEPS) * 100;
            const tall = i % 5 === 0;
            return (
              <line
                key={i}
                className={`ruler-mark${tall ? " is-mid" : ""}`}
                x1={x}
                y1={tall ? 9 : 16}
                x2={x}
                y2={25}
                vectorEffect="non-scaling-stroke"
              />
            );
          })}
        </svg>

        <input
          type="range"
          min={MIN}
          max={MAX}
          step={0.05}
          value={value}
          onChange={commit}
          aria-label="Image size"
          aria-valuetext={`${Math.round(value * 100)} percent`}
        />
      </div>
    </div>
  );
}
