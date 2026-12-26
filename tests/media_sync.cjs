// Run with node --test tests/media_sync.cjs. Event ordering and clocks are deterministic.
const assert = require('node:assert/strict');
const { test } = require('node:test');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = readFileSync(path.join(__dirname, '../app/static/media-sync.js'), 'utf8');
const flush = () => new Promise((resolve) => setImmediate(resolve));

function setup(readyState = 4) {
  const controls = {};
  function element(name) {
    return (controls[name] ??= Object.assign(new EventTarget(), {
      style: { setProperty() {} },
      setAttribute() {},
      querySelector: element,
      emit(type) {
        this.dispatchEvent(new Event(type));
      },
    }));
  }
  const clips = ['left', 'right'].map((id) =>
    Object.assign(element(id), {
      paused: true,
      readyState,
      duration: 25 / 7,
      currentTime: 0,
      play() {
        this.paused = false;
        return Promise.resolve();
      },
      pause() {
        this.paused = true;
      },
    }),
  );
  const root = {
    dataset: { fps: '7' },
    querySelectorAll: () => clips,
    querySelector: (q) => element(q.split('"')[1]),
  };
  let tick;
  const ctx = vm.createContext({
    AbortController,
    ico: (name) => name,
    requestAnimationFrame(cb) {
      tick = cb;
      return 1;
    },
    cancelAnimationFrame() {
      tick = null;
    },
  });
  vm.runInContext(source, ctx);
  const cleanup = ctx.bindVideoSync(root);
  return {
    cleanup,
    clips,
    controls,
    click: (name) => element(name).emit('click'),
    advance(t, other = t) {
      clips[0].currentTime = t;
      clips[1].currentTime = other;
      tick();
    },
    check(paused, t) {
      for (const v of clips) {
        assert.equal(v.paused, paused);
        assert.equal(v.currentTime, t);
      }
    },
  };
}

test('both clips load, play, scrub, pause and restart together', async () => {
  const { clips, controls, click, advance, check } = setup(2);
  assert.equal(controls.play.disabled, true);
  for (const clip of clips) {
    clip.readyState = 4;
    clip.emit('canplay');
  }
  assert.equal(controls.play.disabled, false);
  assert.equal(controls.seek.max, 25 / 7);
  assert.equal(controls.frame.textContent, '第 1 / 25 帧');
  click('play');
  await flush();
  check(false, 0);
  advance(1);
  assert.equal(controls.frame.textContent, '第 8 / 25 帧');
  controls.seek.value = '1.5';
  controls.seek.emit('input');
  check(true, 1.5);
  controls.seek.emit('change');
  await flush();
  check(false, 1.5);
  click('right');
  check(true, 1.5);
  click('step-next');
  check(true, 11.001 / 7);
  click('step-back');
  check(true, 10.001 / 7);
  controls.seek.value = '2';
  controls.seek.emit('input');
  controls.seek.emit('change');
  check(true, 2);
  click('restart');
  await flush();
  check(false, 0);
  advance(25 / 7);
  check(true, 25 / 7);
  assert.equal(controls.frame.textContent, '第 25 / 25 帧');
  click('left');
  check(false, 0);
});

test('lost sync, rebuffering, native pause, and close stop one-sided playback', async () => {
  const { clips, click, advance, check, cleanup } = setup();
  click('play');
  await flush();
  advance(1, 0.5);
  await flush();
  check(false, 1);
  clips[1].readyState = 2;
  clips[1].emit('waiting');
  check(true, 1);
  clips[1].readyState = 4;
  clips[1].emit('canplay');
  await flush();
  check(false, 1);
  clips[1].pause();
  clips[1].emit('pause');
  check(true, 1);
  click('play');
  cleanup();
  click('play');
  clips[1].emit('canplay');
  await flush();
  check(true, 1);
});

test('a rejected play stops the pair, a decode error disables playback', async () => {
  const { clips, click, controls, check } = setup();
  clips[1].play = () => Promise.reject(Error('blocked'));
  click('play');
  await flush();
  check(true, 0);
  assert.equal(controls.error.hidden, false);
  assert.equal(controls.play.disabled, false);
  clips[1].emit('error');
  assert.equal(controls.play.disabled, true);
  assert.equal(controls.seek.disabled, true);
  click('left');
  check(true, 0);
});
