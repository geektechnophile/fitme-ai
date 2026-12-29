import { useCallback, useEffect, useState } from "react";

/**
 * Measure-then-size: the board asks the browser how much room it actually has, then
 * hands every tile an explicit pixel size. That is what makes the size bar work in
 * both directions — a tile grows *and* shrinks with the rule, instead of the grid
 * quietly re-stretching to fill the space and hiding the change.
 *
 * At 100 % the tiles exactly fill the board; past that the board itself scrolls.
 */
export function useFitTiles({ count, wideCols, narrowCols = 2, zoom = 1, gap = 8, min = 46, max = Infinity }) {
  const [node, setNode] = useState(null);
  const ref = useCallback((el) => setNode(el), []);
  const [box, setBox] = useState({ w: 0, h: 0, cols: wideCols });

  const measure = useCallback(() => {
    if (!node) return;
    const rect = node.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const cols = rect.width < 700 ? Math.min(narrowCols, wideCols) : wideCols;
    setBox((prev) =>
      Math.abs(prev.w - rect.width) < 1 && Math.abs(prev.h - rect.height) < 1 && prev.cols === cols
        ? prev
        : { w: rect.width, h: rect.height, cols }
    );
  }, [node, wideCols, narrowCols]);

  // re-measures whenever a board mounts (the rack only appears after the mock fetch)
  useEffect(() => {
    if (!node) return undefined;
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => window.removeEventListener("resize", measure);
    }
    const ro = new ResizeObserver(measure);
    ro.observe(node);
    return () => ro.disconnect();
  }, [node, measure]);

  const rows = Math.max(1, Math.ceil(count / box.cols));
  // `max` is what keeps a chooser a *thumbnail* chooser: the tiles stop growing and the
  // board centres them, instead of four images inflating to fill a wide screen
  const fitW = box.w ? Math.max(min, (box.w - gap * (box.cols - 1)) / box.cols) : 0;
  const fitH = box.h ? Math.max(min, (box.h - gap * (rows - 1)) / rows) : 0;
  const tileW = Math.min(max, fitW);
  const tileH = Math.min(max, fitH);

  const style =
    tileW && tileH
      ? {
          "--cols": box.cols,
          "--gap": `${gap}px`,
          "--tile-w": `${(tileW * zoom).toFixed(1)}px`,
          "--tile-h": `${(tileH * zoom).toFixed(1)}px`,
        }
      : { "--cols": wideCols, "--gap": `${gap}px` };

  return { ref, style };
}
