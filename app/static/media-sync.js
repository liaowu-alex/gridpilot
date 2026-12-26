'use strict';

// One timeline per review dialog. The first video is the clock, the shortest
// duration is the end of the shared footage. Neither clip may run on its own.
function bindVideoSync(root) {
  const clips = [...root.querySelectorAll('video')];
  const clock = clips[0];
  const control = (name) => root.querySelector(`[data-sync="${name}"]`);
  const play = control('play');
  const seek = control('seek');
  const time = control('time');
  const back = control('step-back');
  const next = control('step-next');
  const restart = control('restart');
  const error = control('error');
  const frame = control('frame');
  const label = play.querySelector('[data-sync-label]');
  const icon = play.querySelector('[data-sync-icon]');
  const fps = Number(root.dataset.fps);
  const byFrame = Number.isFinite(fps) && fps > 0;
  const drift = byFrame ? Math.min(0.04, 0.4 / fps) : 0.04;
  const events = new AbortController();
  const on = (el, type, cb) => el?.addEventListener(type, cb, { signal: events.signal });
  let duration = 0;
  let position = 0;
  let raf;
  let generation = 0;
  // Playing is the user's intent. Running is false during a scrub or buffer wait.
  let playing = false;
  let running = false;
  let dragging = false;
  let failed = false;
  const stamp = (t) => {
    const cs = Math.round(t * 100);
    return Math.floor(cs / 6000) + ':' + ((cs % 6000) / 100).toFixed(2).padStart(5, '0');
  };
  const count = () => Math.max(1, Math.round(duration * fps));
  const index = () => Math.min(count() - 1, Math.floor(position * fps + 0.0001));

  function render(t) {
    position = Math.min(duration, Math.max(0, t));
    const text = stamp(position) + ' / ' + stamp(duration);
    time.textContent = text;
    if (!dragging) seek.value = position;
    seek.setAttribute('aria-valuetext', text);
    seek.style.setProperty('--sync-progress', (duration ? (100 * position) / duration : 0) + '%');
    if (frame && byFrame && duration) frame.textContent = `第 ${index() + 1} / ${count()} 帧`;
    if (back) back.disabled = !duration || !byFrame || index() === 0;
    if (next) next.disabled = !duration || !byFrame || index() === count() - 1;
  }
  function intent(value) {
    playing = value;
    const caption = playing ? '同步暂停' : '同步播放';
    (label || play).textContent = caption;
    play.setAttribute('aria-label', caption);
    if (icon) icon.innerHTML = ico(playing ? 'pause' : 'play', 16);
  }
  function park(t, resume = false) {
    generation++;
    cancelAnimationFrame(raf);
    running = false;
    intent(resume);
    render(t);
    for (const v of clips) {
      v.pause();
      if (duration && Math.abs(v.currentTime - position) > 0.00001) v.currentTime = position;
    }
  }
  function fail() {
    failed = true;
    duration = 0;
    park(0);
    play.disabled = seek.disabled = restart.disabled = true;
    error.textContent = '视频加载失败，请检查两段视频或重新打开复核页。';
    error.hidden = false;
  }

  function tick() {
    if (!running) return;
    if (clips.some((v) => v.ended || v.currentTime >= duration)) return park(duration);
    // Rejoin at the same timestamp after buffering instead of racing the slow clip.
    if (clips.some((v) => v.readyState < 3 || v.seeking)) {
      park(Math.min(...clips.map((v) => v.currentTime)), true);
      return;
    }
    if (clips.some((v) => Math.abs(v.currentTime - clock.currentTime) > drift)) {
      park(clock.currentTime, true);
      resume();
      return;
    }
    render(clock.currentTime);
    raf = requestAnimationFrame(tick);
  }
  async function resume() {
    if (!playing || running || dragging || failed || !duration) return;
    if (clips.some((v) => v.seeking || v.readyState < 3)) return;
    running = true;
    const token = ++generation;
    try {
      await Promise.all(clips.map((v) => v.play()));
      if (generation === token) tick();
    } catch {
      // A seek, a fast second click or closing the dialog can cancel play().
      if (generation !== token) return;
      park(position);
      error.textContent = '未能同时播放两段视频，请重试。';
      error.hidden = false;
    }
  }
  function ready() {
    if (failed || clips.length < 2 || clips.some((v) => v.error)) return fail();
    if (!duration) {
      if (clips.some((v) => !Number.isFinite(v.duration) || v.duration <= 0 || v.readyState < 3))
        return;
      duration = Math.min(...clips.map((v) => v.duration));
      seek.max = duration;
      play.disabled = seek.disabled = restart.disabled = false;
      render(0);
    }
    resume();
  }
  function start(t) {
    if (!duration) return;
    dragging = false;
    error.hidden = true;
    park(t >= duration ? 0 : t, true);
    resume();
  }
  function toggle() {
    if (playing) park(running ? clock.currentTime : position);
    else start(position);
  }
  function step(delta) {
    if (!duration || !byFrame) return;
    // Seek slightly inside the frame to avoid decoding its predecessor on rounding.
    const target = Math.max(0, Math.min(count() - 1, index() + delta));
    park(target ? (target + 0.001) / fps : 0);
  }

  seek.step = 'any';
  play.disabled = seek.disabled = restart.disabled = true;
  error.hidden = true;
  intent(false);
  render(0);
  time.textContent = '加载视频中…';
  on(play, 'click', toggle);
  on(restart, 'click', () => start(0));
  on(back, 'click', () => step(-1));
  on(next, 'click', () => step(1));
  on(seek, 'input', () => {
    dragging = true;
    park(Number(seek.value), playing);
  });
  const commit = () => {
    dragging = false;
    const t = Number(seek.value);
    park(t, playing && t < duration);
    resume();
  };
  on(seek, 'change', commit);
  on(seek, 'pointercancel', commit);
  on(seek, 'blur', () => {
    if (dragging) commit();
  });
  for (const v of clips) {
    v.muted = true;
    v.controls = v.loop = false;
    on(v, 'click', toggle);
    on(v, 'error', fail);
    on(v, 'canplay', ready);
    on(v, 'seeked', ready);
    // Native media controls (e.g. a browser context menu) must also start both.
    on(v, 'play', () => {
      if (!running && !v.paused) {
        v.pause();
        start(v.currentTime);
      }
    });
    on(v, 'ended', () => {
      if (running && v.ended) park(duration);
    });
    on(v, 'pause', () => {
      if (running && v.paused) park(v.ended ? duration : v.currentTime);
    });
    on(v, 'waiting', () => {
      if (running && v.readyState < 3) park(v.currentTime, true);
    });
  }
  ready();
  return () => {
    events.abort();
    generation++;
    cancelAnimationFrame(raf);
    for (const v of clips) v.pause();
  };
}
