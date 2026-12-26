// Turn a lightweight drawing of each real menu into temporary particles. The
// accessible controls remain ordinary HTML and are restored after the effect.
export function createMenuTransition(root, positionMenus = () => {}) {
  const canvas = document.createElement('canvas');
  canvas.className = 'menu-particles';
  canvas.hidden = true;
  canvas.setAttribute('aria-hidden', 'true');
  root.append(canvas);
  const ctx = canvas.getContext('2d');
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let active = false;

  function sampleMenu(menu, rootRect) {
    const rect = menu.getBoundingClientRect();
    const buffer = document.createElement('canvas');
    buffer.width = Math.max(1, Math.ceil(rect.width));
    buffer.height = Math.max(1, Math.ceil(rect.height));
    const draw = buffer.getContext('2d');
    draw.fillStyle = '#fff'; draw.strokeStyle = '#fff'; draw.lineWidth = 1;
    draw.font = getComputedStyle(menu.querySelector('button')).font;
    draw.textBaseline = 'middle';
    for (const node of menu.querySelectorAll('button, input[type=number], .age-control')) {
      const box = node.getBoundingClientRect();
      const x = box.left - rect.left, y = box.top - rect.top;
      if (node.matches('.age-control')) {
        draw.fillText(`Age  ${node.querySelector('output').value}`, x + 4, y + 8);
        draw.beginPath(); draw.moveTo(x + 4, y + box.height - 5); draw.lineTo(x + box.width - 4, y + box.height - 5); draw.stroke();
      } else {
        draw.strokeRect(x + .5, y + .5, Math.max(0, box.width - 1), Math.max(0, box.height - 1));
        const label = node.tagName === 'INPUT' ? (node.value || node.placeholder) : node.textContent.trim();
        draw.save(); draw.beginPath(); draw.rect(x, y, box.width, box.height); draw.clip();
        draw.fillText(label, x + 10, y + box.height / 2); draw.restore();
      }
    }
    const pixels = draw.getImageData(0, 0, buffer.width, buffer.height).data;
    const result = [];
    for (let y = 0; y < buffer.height; y += 2) for (let x = 0; x < buffer.width; x += 2) {
      if (pixels[(y * buffer.width + x) * 4 + 3] > 40)
        result.push({x: rect.left - rootRect.left + x, y: rect.top - rootRect.top + y});
    }
    return result;
  }

  return function transition(source, target) {
    if (active) return;
    if (reducedMotion.matches) {
      source.hidden = true; target.hidden = false; positionMenus();
      target.querySelector('input, button')?.focus(); return;
    }
    active = true;
    const rect = root.getBoundingClientRect();
    const start = sampleMenu(source, rect);
    target.hidden = false;
    positionMenus();
    const end = sampleMenu(target, rect);
    target.classList.add('menu-transitioning');
    target.inert = true;
    source.hidden = true;
    if (!start.length || !end.length || !ctx) {
      target.classList.remove('menu-transitioning'); target.inert = false; active = false;
      target.querySelector('input, button')?.focus(); return;
    }
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(rect.width * dpr); canvas.height = Math.round(rect.height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    canvas.hidden = false;
    const count = Math.min(2500, Math.max(start.length, end.length));
    const center=start.reduce((sum,p)=>({x:sum.x+p.x/start.length,y:sum.y+p.y/start.length}),{x:0,y:0});
    const points = Array.from({length: count}, (_, i) => {
      const a = start[Math.floor(i * start.length / count)];
      const b = end[Math.floor(i * end.length / count)];
      const angle = Math.atan2(a.y-center.y,a.x-center.x)+(Math.random()-.5)*1.8;
      const spread = 32 + Math.random() * 100;
      return {a, b, x:a.x + Math.cos(angle) * spread, y:a.y + Math.sin(angle) * spread, size:1+Math.random()*1.4};
    });
    const beginning = performance.now(), duration = 1100;
    const smooth = t => t * t * (3 - 2 * t);
    function frame(now) {
      const t = Math.min(1, (now - beginning) / duration);
      const blend = smooth(t < .5 ? t * 2 : (t - .5) * 2);
      ctx.clearRect(0, 0, rect.width, rect.height);
      ctx.fillStyle = 'rgba(239,249,255,.92)';
      for (const p of points) {
        const a = t < .5 ? p.a : p, b = t < .5 ? p : p.b;
        ctx.fillRect(a.x + (b.x - a.x) * blend, a.y + (b.y - a.y) * blend, p.size, p.size);
      }
      if (t < 1) requestAnimationFrame(frame);
      else {
        ctx.clearRect(0, 0, rect.width, rect.height); canvas.hidden = true;
        target.classList.remove('menu-transitioning'); target.inert = false; active = false;
        target.querySelector('input, button')?.focus();
      }
    }
    requestAnimationFrame(frame);
  };
}
