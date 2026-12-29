/**
 * Shared motion vocabulary for the arcade skin.
 *
 * The easing is a genuine staircase — six discrete steps — so cards land in visible
 * ticks instead of a smooth glide. That single function is what makes the movement
 * read as a cartridge game rather than a modern web app.
 */

export const snapEase = (t) => Math.min(1, Math.floor(t * 6) / 6);

export const stepMotion = {
  item: {
    hidden: { opacity: 0, y: 16, scale: 0.94 },
    show: (i = 0) => ({
      opacity: 1,
      y: 0,
      scale: 1,
      transition: { duration: 0.42, ease: snapEase, delay: Math.min(i * 0.05, 0.4) },
    }),
  },
  step: {
    initial: { opacity: 0, filter: "brightness(2.2) saturate(0.2)" },
    animate: { opacity: 1, filter: "brightness(1) saturate(1)" },
    exit: { opacity: 0, filter: "brightness(0.2)" },
    transition: { duration: 0.34, ease: snapEase },
  },
};
