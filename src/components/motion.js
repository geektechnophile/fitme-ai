/**
 * Shared motion vocabulary for the typewriter skin.
 *
 * Two motifs, both mechanical:
 *
 *  - `snapEase` is a genuine staircase (six discrete steps) so anything that slides
 *    lands in visible ticks instead of a smooth glide.
 *  - `stepMotion.step` types the next screen on from the left with a clip mask, the
 *    way a carriage drags a line of type across the platen.
 */

export const snapEase = (t) => Math.min(1, Math.floor(t * 6) / 6);

export const stepMotion = {
  item: {
    hidden: { opacity: 0, x: -10 },
    show: (i = 0) => ({
      opacity: 1,
      x: 0,
      transition: { duration: 0.34, ease: snapEase, delay: Math.min(i * 0.045, 0.4) },
    }),
  },
  step: {
    initial: { opacity: 0, clipPath: "inset(0 100% 0 0)" },
    animate: { opacity: 1, clipPath: "inset(0 0% 0 0)" },
    exit: { opacity: 0, clipPath: "inset(0 0 0 100%)" },
    transition: { duration: 0.36, ease: snapEase },
  },
};
