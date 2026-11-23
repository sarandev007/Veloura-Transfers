// Animate testimonials only while they are visible; native touch scrolling stays available.
(() => {
  const track = document.getElementById('ctTestiTrack');
  if (!track || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  let visible = false;
  let paused = false;
  let frame = 0;
  let previous = 0;
  let loopWidth = 0;
  const rtl = getComputedStyle(track).direction === 'rtl';
  const originals = Array.from(track.children);
  function tick(time) {
    frame = 0;
    if (!visible || paused || document.hidden) { previous = 0; return; }
    const elapsed = previous ? Math.min(time - previous, 50) : 0;
    previous = time;
    const offset = Math.abs(track.scrollLeft) + elapsed * 0.03;
    track.scrollLeft = (rtl ? -1 : 1) * (offset >= loopWidth ? 0 : offset);
    frame = requestAnimationFrame(tick);
  }
  function resume() {
    if (!frame && visible && !paused && !document.hidden) frame = requestAnimationFrame(tick);
  }
  new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    if (visible && !loopWidth) {
      originals.forEach(child => {
        const clone = child.cloneNode(true);
        clone.setAttribute('aria-hidden', 'true');
        clone.inert = true;
        track.appendChild(clone);
      });
      loopWidth = track.scrollWidth / 2;
    }
    resume();
  }).observe(track);
  track.addEventListener('mouseenter', () => { paused = true; });
  track.addEventListener('mouseleave', () => { paused = false; resume(); });
  track.addEventListener('touchstart', () => { paused = true; }, { passive: true });
  track.addEventListener('touchend', () => { paused = false; resume(); }, { passive: true });
  track.addEventListener('focusin', () => { paused = true; });
  track.addEventListener('focusout', () => { paused = false; resume(); });
  document.addEventListener('visibilitychange', resume);
  window.addEventListener('resize', () => { if (loopWidth) loopWidth = track.scrollWidth / 2; });
})();
