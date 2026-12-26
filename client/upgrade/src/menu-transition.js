const easing = 'cubic-bezier(0.22, 1, 0.36, 1)';
const prefersReducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

// Reveal each range and each icon independently while retaining native controls.
export async function revealMenuItems(menu, avatarTransition = null) {
  const items = [...menu.children].flatMap(item => item.classList.contains('avatar-actions') ? [...item.children] : [item]);
  if (!items.length) return;
  const previous = items.map(item => ({
    opacity: item.style.opacity, filter: item.style.filter,
    backdropFilter: item.style.backdropFilter, backgroundColor: item.style.backgroundColor
  }));
  const reduced = prefersReducedMotion();
  // Hide every control before displaying the menu, including both icons.
  items.forEach(item => { item.style.opacity = '0'; });
  const began = performance.now();
  try {
    await new Promise(resolve => {
      function tick(now) {
        // Use the same elapsed time as the avatar simulation, even when frames
        // are throttled. The last control completes at transition.duration.
        const progress = avatarTransition
          ? avatarTransition.elapsed / avatarTransition.duration
          : (now - began) / 1420;
        const overall = Math.max(0, Math.min(1, progress));
        items.forEach((item, index) => {
          const local = Math.max(0, Math.min(1, overall * items.length - index));
          const eased = local * local * (3 - 2 * local);
          if (reduced) {
            item.style.opacity = local >= 1 ? '1' : '0';
          } else {
            item.style.opacity = String(eased);
            item.style.filter = `blur(${(1-eased)*8}px)`;
            item.style.backdropFilter = `blur(${(1-eased)*10}px)`;
            item.style.backgroundColor = `rgba(230,245,255,${.12 * (1-eased) * eased * 4})`;
          }
        });
        if (overall >= 1) resolve(); else requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });
  } finally {
    items.forEach((item, index) => Object.assign(item.style, previous[index]));
  }
}

export function createMenuTransition(root, positionMenus = () => {}) {
  let active = false;
  return async function transition(source, target, ready = Promise.resolve(), started = Promise.resolve(null)) {
    if (active) return;
    active = true;
    target.hidden = false;
    positionMenus();
    source.inert = true; target.inert = true;

    if (prefersReducedMotion() || !source.animate || !target.animate) {
      source.hidden = true;
      target.style.visibility = 'hidden';
      try {
        const avatarTransition = await started;
        const items = revealMenuItems(target, avatarTransition);
        target.style.visibility = '';
        await Promise.all([ready, items]);
      } finally {
        target.style.visibility = '';
        source.inert = false; target.inert = false; active = false;
        target.querySelector('input, button')?.focus();
      }
      return;
    }

    const exit = source.animate([{opacity: 1}, {opacity: 0}],
      {duration: 400, easing, fill: 'both'});
    const waiting = target.animate([{opacity: 0}, {opacity: 0}], {duration: 1, fill: 'both'});
    let enter;
    try {
      // Start the reveal when particle morphing starts, and drive the items
      // using that same transition's progress until the avatar is complete.
      const avatarTransition = await started;
      positionMenus();
      const items = revealMenuItems(target, avatarTransition);
      enter = target.animate([{opacity: 0}, {opacity: 1}],
        {duration: 160, easing, fill: 'both'});
      waiting.cancel();
      await exit.finished;
      source.hidden = true;
      await Promise.all([enter.finished, items, ready]);
    } finally {
      source.hidden = true;
      exit.cancel(); waiting.cancel(); enter?.cancel();
      source.inert = false; target.inert = false; active = false;
      target.querySelector('input, button')?.focus();
    }
  };
}
