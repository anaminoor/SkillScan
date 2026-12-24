/* Home hero (DESIGN.md, Motion, Home): the radar answers the pointer, a spotlight shows the grid
   around it, "Start scan" pulls toward the pointer with target brackets, and the logo sweeps once.

   The moving parts share one requestAnimationFrame loop. It runs only while the hero is on screen
   and the tab is visible, and never under prefers-reduced-motion: then the radar stands still,
   but blip names still show near the pointer and from the keyboard. SS.heroFx(page) sets it all
   up and returns a cleanup for the router. Until it runs (or if it fails) the CSS sweep turns. */
(function () {
  const { el, svg } = window.SS;

  const REDUCE = window.matchMedia("(prefers-reduced-motion: reduce)");
  const C = 200, R = 180; // the radar's centre and radius, in its 400x400 viewBox
  const SPIN = 90; // degrees a second: a turn in 4s, as the CSS sweep
  const LEAN = 7; // how fast the sweep eases round to the pointer (per second)
  const SWEPT = 14; // degrees behind the leading edge in which a blip counts as swept
  const DIM = 0.18, FADE_S = 2.5; // a blip fades to DIM over FADE_S after the sweep passes
  const REACH = 64; // viewBox units: blips this close to the pointer brighten and show their name
  const PING_MS = 1100, PING_R = 330, PING_BAND = 16, NAMED_MS = 1500, MAX_PINGS = 3;
  const PULL = 6, PULL_ZONE = 44, PULL_RATE = 0.14; // px: "Start scan" pulls 6px at most
  const SPOT_RATE = 9; // the spotlight's easing toward the pointer (per second)

  const mod = (a, n) => ((a % n) + n) % n;
  const shortest = (from, to) => mod(to - from + 180, 360) - 180;
  const ease = (rate, dt) => 1 - Math.exp(-rate * dt);

  function heroFx(page) {
    const hero = page.querySelector(".hero");
    const visual = hero.querySelector(".hero-visual");
    const radar = visual.querySelector(".hero-radar");
    const sweep = radar.querySelector(".sweep");
    const pingLayer = radar.querySelector(".pings");
    const status = visual.querySelector(".radar-status");
    const spotLayer = hero.querySelector(".hero-bg"); // its gradients centre on --sx/--sy
    const lock = hero.querySelector(".lock");
    const off = []; // cleanups
    const on = (target, type, fn, opts) => { target.addEventListener(type, fn, opts); off.push(() => target.removeEventListener(type, fn, opts)); };

    const blips = [...radar.querySelectorAll(".blip")].map((g) => {
      const c = g.querySelector("circle");
      return { g, x: +c.getAttribute("cx"), y: +c.getAttribute("cy"), deg: +g.dataset.deg, name: g.dataset.name,
        gap: g.classList.contains("gap"), glow: REDUCE.matches ? 1 : DIM, near: 0, namedUntil: 0, shown: -1, named: false };
    }).sort((a, b) => a.deg - b.deg);

    let angle = 40, target = null; // the sweep's leading edge, clockwise from the top
    let pointer = null; // in the radar's viewBox units, while it is over the radar
    let selected = -1; // the blip picked from the keyboard
    let touchTimer = 0;
    const pings = [];
    let spotAt = null, spotTo = null, spotShown = null; // the spotlight's centre, in hero pixels
    let pull = { x: 0, y: 0 }, pullTo = { x: 0, y: 0 };
    let frame = 0, last = 0, visible = true;

    const moving = () => !REDUCE.matches;

    /* ----- the radar ----- */

    function toRadar(e) {
      const box = radar.getBoundingClientRect();
      return { x: ((e.clientX - box.left) / box.width) * 400, y: ((e.clientY - box.top) / box.height) * 400 };
    }
    function aim(p) {
      pointer = p;
      const dx = p.x - C, dy = p.y - C;
      target = Math.hypot(dx, dy) <= R * 1.12 ? mod((Math.atan2(dx, -dy) * 180) / Math.PI, 360) : null;
      if (!moving()) paintBlips(performance.now());
    }
    function release() {
      pointer = null; target = selected >= 0 ? blips[selected].deg : null;
      if (!moving()) paintBlips(performance.now());
    }

    function ping(p, now) {
      blips.forEach((b) => { if (!moving()) b.namedUntil = now + NAMED_MS; });
      if (!moving()) { paintBlips(now); setTimeout(() => paintBlips(performance.now()), NAMED_MS + 20); return; }
      const ring = svg("circle", { cx: 0, cy: 0, r: 1, class: "ping", "vector-effect": "non-scaling-stroke" });
      pingLayer.append(ring);
      pings.push({ x: p.x, y: p.y, t0: now, ring, hit: new Set() });
      while (pings.length > MAX_PINGS) pings.shift().ring.remove();
      wake();
    }

    function paintBlips(now) {
      for (const b of blips) {
        const near = pointer ? Math.max(0, 1 - Math.hypot(pointer.x - b.x, pointer.y - b.y) / REACH) : 0;
        const picked = blips[selected] === b;
        const named = picked || near > 0.25 || now < b.namedUntil;
        const level = Math.min(1, Math.max(b.glow, picked ? 1 : 0, near > 0 ? 0.45 + near * 0.55 : 0, named ? 1 : 0));
        if (Math.abs(level - b.shown) > 0.01) { b.g.style.opacity = level.toFixed(2); b.shown = level; }
        if (named !== b.named) { b.g.classList.toggle("named", named); b.named = named; }
      }
    }

    function stepRadar(now, dt) {
      if (target !== null) angle = mod(angle + shortest(angle, target) * ease(LEAN, dt), 360);
      else angle = mod(angle + SPIN * dt, 360);
      sweep.style.transform = `rotate(${angle.toFixed(2)}deg)`;
      for (const b of blips) {
        if (mod(angle - b.deg, 360) < SWEPT) b.glow = 1;
        else b.glow = Math.max(DIM, b.glow - (dt * (1 - DIM)) / FADE_S);
      }
      for (let i = pings.length - 1; i >= 0; i--) {
        const p = pings[i], t = (now - p.t0) / PING_MS;
        if (t >= 1) { p.ring.remove(); pings.splice(i, 1); continue; }
        const r = t * PING_R;
        p.ring.setAttribute("transform", `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)}) scale(${Math.max(1, r).toFixed(1)})`);
        p.ring.style.opacity = (1 - t).toFixed(2);
        for (const b of blips) {
          if (!p.hit.has(b) && Math.abs(Math.hypot(b.x - p.x, b.y - p.y) - r) < PING_BAND) {
            p.hit.add(b); b.glow = 1; b.namedUntil = now + NAMED_MS;
          }
        }
      }
      paintBlips(now);
    }

    function select(i) {
      selected = i;
      target = i >= 0 ? blips[i].deg : null;
      if (i >= 0) {
        const b = blips[i];
        status.textContent = `${b.name[0]}${b.name.slice(1).toLowerCase()}: ${b.gap ? "a gap, missing from the sample resume" : "found in the sample resume"}`;
      } else status.textContent = "";
      if (!moving()) paintBlips(performance.now());
    }

    on(visual, "pointermove", (e) => { if (e.pointerType !== "touch") aim(toRadar(e)); });
    on(visual, "pointerleave", (e) => { if (e.pointerType !== "touch") release(); });
    on(visual, "pointerdown", (e) => {
      if (e.pointerType !== "touch") return; // a tap does what hovering does, for a moment
      aim(toRadar(e));
      clearTimeout(touchTimer);
      touchTimer = setTimeout(release, NAMED_MS);
    });
    on(radar, "click", (e) => ping(toRadar(e), performance.now()));
    on(visual, "keydown", (e) => {
      const n = blips.length;
      if (["ArrowRight", "ArrowDown"].includes(e.key)) select(selected < 0 ? 0 : (selected + 1) % n);
      else if (["ArrowLeft", "ArrowUp"].includes(e.key)) select(selected < 0 ? n - 1 : (selected - 1 + n) % n);
      else if (e.key === "Enter" || e.key === " ") ping(selected >= 0 ? blips[selected] : { x: C, y: C }, performance.now());
      else if (e.key === "Escape") select(-1);
      else return;
      e.preventDefault();
    });
    on(visual, "blur", () => select(-1));
    off.push(() => clearTimeout(touchTimer));

    /* ----- the spotlight ----- */

    function rest() {
      const h = hero.getBoundingClientRect(), r = radar.getBoundingClientRect();
      return { x: r.left + r.width / 2 - h.left, y: r.top + r.height / 2 - h.top };
    }
    function layout() {
      const home = rest();
      if (!spotTo || spotTo.resting) spotTo = { ...home, resting: true };
      if (!spotAt || !moving()) spotAt = { ...spotTo };
      paintSpot();
    }
    function paintSpot() {
      // Only when it moved a visible amount: each change repaints the hero's background.
      if (spotShown && Math.abs(spotShown.x - spotAt.x) < 0.5 && Math.abs(spotShown.y - spotAt.y) < 0.5) return;
      spotShown = { x: spotAt.x, y: spotAt.y };
      spotLayer.style.setProperty("--sx", `${spotAt.x.toFixed(1)}px`);
      spotLayer.style.setProperty("--sy", `${spotAt.y.toFixed(1)}px`);
    }
    on(hero, "pointermove", (e) => {
      if (!moving()) return;
      const h = hero.getBoundingClientRect();
      spotTo = { x: e.clientX - h.left, y: e.clientY - h.top, resting: false };
      // "Start scan" pulls toward a pointer near it (mouse and pen only).
      const box = lock.getBoundingClientRect();
      const cx = box.left + box.width / 2 - pull.x, cy = box.top + box.height / 2 - pull.y;
      const inZone = e.pointerType !== "touch" &&
        Math.abs(e.clientX - cx) < box.width / 2 + PULL_ZONE && Math.abs(e.clientY - cy) < box.height / 2 + PULL_ZONE;
      lock.classList.toggle("locked", inZone || lock.contains(document.activeElement));
      if (inZone) {
        let dx = (e.clientX - cx) * PULL_RATE, dy = (e.clientY - cy) * PULL_RATE;
        const len = Math.hypot(dx, dy);
        if (len > PULL) { dx *= PULL / len; dy *= PULL / len; }
        pullTo = { x: dx, y: dy };
      } else pullTo = { x: 0, y: 0 };
      wake();
    });
    on(hero, "pointerleave", () => {
      spotTo = { ...rest(), resting: true };
      pullTo = { x: 0, y: 0 };
      if (!lock.contains(document.activeElement)) lock.classList.remove("locked");
    });
    // Keyboard focus locks the brackets on, without any pull.
    on(lock, "focusin", (e) => { if (e.target.matches(":focus-visible")) lock.classList.add("locked"); });
    on(lock, "focusout", () => lock.classList.remove("locked"));

    function stepSpot(dt) {
      const k = ease(SPOT_RATE, dt);
      spotAt.x += (spotTo.x - spotAt.x) * k;
      spotAt.y += (spotTo.y - spotAt.y) * k;
      paintSpot();
      const j = ease(12, dt);
      pull.x += (pullTo.x - pull.x) * j;
      pull.y += (pullTo.y - pull.y) * j;
      lock.style.translate = Math.abs(pull.x) + Math.abs(pull.y) < 0.05 ? "" : `${pull.x.toFixed(2)}px ${pull.y.toFixed(2)}px`;
    }

    /* ----- the loop: only while the hero is on screen and the tab is visible ----- */

    function tick(now) {
      frame = 0;
      const dt = Math.min(0.05, (now - (last || now)) / 1000);
      last = now;
      stepRadar(now, dt);
      stepSpot(dt);
      wake();
    }
    function wake() {
      if (!frame && visible && moving() && !document.hidden) frame = requestAnimationFrame(tick);
    }
    function sleep() {
      cancelAnimationFrame(frame);
      frame = 0; last = 0;
    }

    const seen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; visible ? wake() : sleep(); });
    seen.observe(hero);
    off.push(() => seen.disconnect());
    on(document, "visibilitychange", () => (document.hidden ? sleep() : wake()));
    const resized = new ResizeObserver(layout);
    resized.observe(hero);
    off.push(() => resized.disconnect());
    on(REDUCE, "change", () => {
      if (REDUCE.matches) {
        sleep();
        pings.splice(0).forEach((p) => p.ring.remove());
        sweep.style.transform = ""; lock.style.translate = ""; blips.forEach((b) => { b.glow = 1; });
        layout(); paintBlips(performance.now());
      } else wake();
    });

    radar.classList.add("live"); // the loop drives the sweep and blips now, not the CSS animation
    layout();
    paintBlips(performance.now());
    wake();

    /* ----- the logo: one fast sweep on hover or focus ----- */

    const brand = document.querySelector(".brand");
    let logoSweep = null;
    if (brand) {
      logoSweep = el("span", { class: "logo-sweep", "aria-hidden": "true" });
      brand.append(logoSweep);
      const play = (e) => {
        if (!moving() || (e.type === "pointerenter" && e.pointerType === "touch")) return;
        if (e.type === "focus" && !brand.matches(":focus-visible")) return;
        brand.classList.remove("sweeping");
        void logoSweep.offsetWidth; // restart the animation
        brand.classList.add("sweeping");
      };
      on(brand, "pointerenter", play);
      on(brand, "pointerdown", play);
      on(brand, "focus", play);
      on(logoSweep, "animationend", () => brand.classList.remove("sweeping"));
    }

    return function cleanup() {
      sleep();
      off.forEach((f) => f());
      if (logoSweep) logoSweep.remove();
      if (brand) brand.classList.remove("sweeping");
    };
  }

  window.SS = Object.assign(window.SS || {}, { heroFx });
})();
