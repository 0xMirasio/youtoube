'use strict';
const IS_IOS = /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

/* Load a video into a <video> element. Returns the hls.js instance if one is used. */
function attachSource(video, details, height) {
  if (!details.heights.length) {
    if (!details.muxed) throw new Error('Aucun flux lisible pour cette vidéo');
    video.src = details.muxed;
    return null;
  }
  const url = `/hls/${details.id}/master.m3u8` + (height ? `?h=${height}` : '');
  if (!IS_IOS && window.Hls && Hls.isSupported()) {
    const hls = new Hls({ maxBufferLength: 40, capLevelToPlayerSize: !height });
    hls.on(Hls.Events.ERROR, (_, data) => {
      if (!data.fatal) return;
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR) return hls.recoverMediaError();
      hls.destroy();
      if (details.muxed) { const at = video.currentTime; video.src = details.muxed; video.currentTime = at; video.play().catch(() => {}); }
    });
    hls.loadSource(url);
    hls.attachMedia(video);
    return hls;
  }
  video.src = url;  // native HLS (iPhone)
  return null;
}

const clock = s => {
  s = Math.max(0, Math.floor(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
};

const Player = (() => {
  const $ = id => document.getElementById(id);
  const video = $('video'), box = $('player'), watch = $('watch');
  const store = (k, v) => v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v);
  let hls = null, data = null, hideTimer = 0, speed = 1, quality = Number(store('quality')) || 0;
  let dragging = false, lastSaved = 0, cues = [], caption = '';
  const hooks = { ended() {}, prev() {}, next() {}, minimize() {}, progress() {}, error() {} };

  function showUi(keep) {
    box.classList.add('ui');
    clearTimeout(hideTimer);
    if (!keep && !video.paused) hideTimer = setTimeout(() => box.classList.remove('ui'), 2800);
  }
  const hideUi = () => box.classList.remove('ui');

  function source(at, autoplay) {
    if (hls) hls.destroy();
    hls = attachSource(video, data, data.heights.includes(quality) ? quality : 0);
    video.addEventListener('loadedmetadata', () => {
      if (at) video.currentTime = at;
      video.playbackRate = speed;
    }, { once: true });
    if (autoplay) video.play().catch(() => showUi(true));
  }

  function load(details) {
    data = details; lastSaved = 0; cues = []; $('cue').textContent = ''; caption = '';
    $('cc').hidden = !data.subtitles.length;
    $('pip').hidden = !document.pictureInPictureEnabled && !video.webkitSupportsPresentationMode;
    const at = data.position > 5 && data.position < (data.duration || 0) * 0.95 ? data.position : 0;
    source(at, true);
    drawMarks();
    const wanted = store('captions');
    if (wanted && data.subtitles.includes(wanted)) setCaption(wanted);
    if ('mediaSession' in navigator) {
      navigator.mediaSession.metadata = new MediaMetadata({ title: data.title, artist: data.channel || '',
        artwork: [{ src: `https://i.ytimg.com/vi/${data.id}/hqdefault.jpg`, sizes: '480x360', type: 'image/jpeg' }] });
    }
    showUi();
  }

  function stop() {
    save();
    if (hls) hls.destroy();
    hls = null; data = null;
    $('cue').textContent = '';
    video.removeAttribute('src'); video.load();
    exitFull();
  }

  function drawMarks() {
    const total = data && data.duration;
    if (!total) return void ($('marks').innerHTML = '');
    const pct = s => (100 * s / total).toFixed(2);
    $('marks').innerHTML = data.sponsors.map(s => `<em style="left:${pct(s.start)}%;width:${pct(s.end - s.start)}%"></em>`).join('') +
      data.chapters.slice(1).map(c => `<u style="left:${pct(c.start_time)}%"></u>`).join('');
  }

  function paint(t) {
    const total = video.duration || data?.duration || 0;
    const p = total ? 100 * t / total : 0;
    $('played').style.width = $('knob').style.left = p + '%';
    $('time').textContent = `${clock(t)} / ${clock(total)}`;
    const ch = data?.chapters.filter(c => c.start_time <= t).pop();
    $('chapter').textContent = ch ? '• ' + ch.title : '';
  }

  function save() {
    if (data && video.currentTime > 1) hooks.progress(data, video.currentTime);
  }

  video.addEventListener('timeupdate', () => {
    if (!data) return;
    const t = video.currentTime;
    const ad = data.sponsors.find(s => t >= s.start && t < s.end - 0.5);
    if (ad && !dragging) {
      video.currentTime = ad.end;
      $('skipped').textContent = 'Segment sponsorisé passé';
      $('skipped').hidden = false;
      setTimeout(() => ($('skipped').hidden = true), 2000);
    }
    if (!dragging) paint(t);
    const cue = cues.find(c => t >= c.start && t <= c.end);
    const text = cue ? cue.text : '';
    if ($('cue').textContent !== text) {
      $('cue').textContent = '';
      if (text) $('cue').appendChild(document.createElement('span')).textContent = text;
    }
    if (Math.abs(t - lastSaved) > 10) { lastSaved = t; save(); }
  });
  video.addEventListener('progress', () => {
    const b = video.buffered;
    if (b.length && video.duration) $('buffered').style.width = 100 * b.end(b.length - 1) / video.duration + '%';
  });
  const icons = () => {
    const name = video.paused ? 'play' : 'pause';
    $('play').innerHTML = $('miniPlay').innerHTML = ICONS[name];
  };
  video.addEventListener('play', () => { icons(); showUi(); });
  video.addEventListener('pause', () => { icons(); showUi(true); save(); });
  video.addEventListener('ended', () => { save(); hooks.ended(); });
  for (const e of ['waiting', 'loadstart']) video.addEventListener(e, () => ($('spinner').hidden = !data));
  for (const e of ['playing', 'canplay', 'error', 'emptied']) video.addEventListener(e, () => ($('spinner').hidden = true));

  const toggle = () => video.paused ? video.play().catch(() => {}) : video.pause();
  const seek = d => { video.currentTime = Math.min(Math.max(video.currentTime + d, 0), video.duration || 1e9); };

  /* ---- gestures: tap, double tap ±10s, long press 2x, swipe down / up ---- */
  const gesture = $('gesture');
  let start = null, pressTimer = 0, tapTimer = 0, lastTap = 0, streak = 0, streakSide = 0, fast = false;

  function ripple(side) {
    const el = $(side < 0 ? 'rippleL' : 'rippleR');
    el.textContent = side < 0 ? `◀◀ ${streak * 10} s` : `${streak * 10} s ▶▶`;
    el.classList.add('show');
    clearTimeout(el.timer);
    el.timer = setTimeout(() => el.classList.remove('show'), 700);
  }
  function endFast() {
    if (!fast) return false;
    fast = false; video.playbackRate = speed; $('rate2').hidden = true;
    return true;
  }
  gesture.addEventListener('pointerdown', e => {
    start = { x: e.clientX, y: e.clientY };
    pressTimer = setTimeout(() => {
      if (video.paused) return;
      fast = true; video.playbackRate = 2; $('rate2').hidden = false; hideUi();
    }, 500);
  });
  gesture.addEventListener('pointermove', e => {
    if (start && Math.hypot(e.clientX - start.x, e.clientY - start.y) > 12) clearTimeout(pressTimer);
  });
  gesture.addEventListener('pointercancel', () => { clearTimeout(pressTimer); endFast(); start = null; });
  gesture.addEventListener('pointerup', e => {
    clearTimeout(pressTimer);
    if (!start) return;
    let dx = e.clientX - start.x, dy = e.clientY - start.y;
    start = null;
    if (endFast()) return;
    const r = gesture.getBoundingClientRect();
    const rotated = r.height > r.width;  // CSS-rotated fullscreen
    if (rotated) [dx, dy] = [dy, -dx];
    if (Math.abs(dy) > 50 && Math.abs(dy) > Math.abs(dx)) {
      if (dy < 0) return void enterFull();
      return void (watch.classList.contains('full') ? exitFull() : hooks.minimize());
    }
    const pos = rotated ? (e.clientY - r.top) / r.height : (e.clientX - r.left) / r.width;
    const side = pos < 0.4 ? -1 : pos > 0.6 ? 1 : 0;
    const now = performance.now();
    const again = now - lastTap < (streak ? 600 : 300) && side === streakSide;
    lastTap = now;
    if (side && again) {
      clearTimeout(tapTimer);
      streak += 1; seek(side * 10); ripple(side); hideUi();
      return;
    }
    streak = 0; streakSide = side;
    const wasShown = box.classList.contains('ui');
    clearTimeout(tapTimer);
    tapTimer = setTimeout(() => wasShown ? hideUi() : showUi(), side ? 250 : 0);
  });
  gesture.addEventListener('contextmenu', e => e.preventDefault());

  /* ---- seek bar ---- */
  const bar = $('bar');
  let target = 0;
  function barAt(e) {
    const r = bar.getBoundingClientRect();
    const f = r.height > r.width ? (e.clientY - r.top) / r.height : (e.clientX - r.left) / r.width;
    target = Math.min(Math.max(f, 0), 1) * (video.duration || 0);
    paint(target);
  }
  bar.addEventListener('pointerdown', e => { dragging = true; bar.setPointerCapture(e.pointerId); showUi(true); barAt(e); });
  bar.addEventListener('pointermove', e => dragging && barAt(e));
  bar.addEventListener('pointerup', () => { if (!dragging) return; dragging = false; video.currentTime = target; showUi(); });
  bar.addEventListener('pointercancel', () => (dragging = false));

  /* ---- fullscreen ---- */
  async function enterFull() {
    watch.classList.add('full');
    try {
      await watch.requestFullscreen({ navigationUI: 'hide' });
      await screen.orientation.lock(video.videoHeight > video.videoWidth ? 'portrait' : 'landscape');
    } catch {
      if (!document.fullscreenElement && video.videoWidth >= video.videoHeight) watch.classList.add('rotate');
    }
  }
  function exitFull() {
    watch.classList.remove('full', 'rotate');
    try { screen.orientation.unlock(); } catch {}
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement) watch.classList.remove('full', 'rotate'); });

  /* ---- captions (drawn by us so they look the same everywhere) ---- */
  async function setCaption(lang) {
    caption = lang; cues = []; store('captions', lang);
    $('cc').classList.toggle('on', !!lang);
    $('cue').textContent = '';
    if (!lang || !data) return;
    const id = data.id;
    const res = await fetch(`/vtt/${id}/${encodeURIComponent(lang)}.vtt`);
    if (data?.id !== id) return;
    if (!res.ok) return hooks.error((await res.json().catch(() => ({}))).error || 'Sous-titres indisponibles');
    const sec = s => s.split(':').reduce((a, v) => a * 60 + parseFloat(v), 0);
    const parsed = [];
    for (const block of (await res.text()).split(/\r?\n\r?\n/)) {
      const lines = block.split(/\r?\n/);
      const i = lines.findIndex(l => l.includes('-->'));
      if (i < 0) continue;
      const [a, b] = lines[i].split('-->');
      const text = new DOMParser().parseFromString(lines.slice(i + 1).join('\n').replace(/<[^>]*>/g, ''), 'text/html').body.textContent.trim();
      if (text) parsed.push({ start: sec(a.trim()), end: sec(b.trim().split(' ')[0]), text });
    }
    if (caption === lang) cues = parsed;
  }

  /* ---- buttons ---- */
  const press = (id, fn) => $(id).addEventListener('click', () => { fn(); if (box.classList.contains('ui')) showUi(); });
  press('play', toggle);
  press('miniPlay', toggle);
  press('prev', () => hooks.prev());
  press('next', () => hooks.next());
  press('minimize', () => hooks.minimize());
  press('full', () => watch.classList.contains('full') ? exitFull() : enterFull());
  press('pip', () => {
    if (video.requestPictureInPicture) video.requestPictureInPicture().catch(() => {});
    else video.webkitSetPresentationMode?.('picture-in-picture');
  });
  press('cc', () => sheet([['Désactivés', '']].concat(data.subtitles.map(l => [l, l])), caption, setCaption));
  press('settings', () => sheet([
    ['Qualité : ' + (data.heights.includes(quality) ? quality + 'p' : 'auto'), 'q'],
    [`Vitesse : ${speed}×`, 's'],
    [`Lecture automatique : ${store('autoplay') === '0' ? 'non' : 'oui'}`, 'a'],
  ], null, choice => {
    if (choice === 'q') {
      sheet([['Auto', 0]].concat(data.heights.map(h => [h + 'p', h])), data.heights.includes(quality) ? quality : 0, h => {
        quality = h; store('quality', h); source(video.currentTime, !video.paused);
      });
    } else if (choice === 's') {
      sheet([0.5, 0.75, 1, 1.25, 1.5, 1.75, 2].map(r => [r + '×', r]), speed, r => { speed = r; video.playbackRate = r; });
    } else store('autoplay', store('autoplay') === '0' ? '1' : '0');
  }));

  if ('mediaSession' in navigator) {
    const actions = { play: () => video.play(), pause: () => video.pause(), seekbackward: () => seek(-10),
      seekforward: () => seek(10), previoustrack: () => hooks.prev(), nexttrack: () => hooks.next(),
      seekto: e => (video.currentTime = e.seekTime) };
    for (const [name, fn] of Object.entries(actions)) { try { navigator.mediaSession.setActionHandler(name, fn); } catch {} }
  }
  window.addEventListener('pagehide', save);

  return { video, hooks, load, stop, exitFull, autoplay: () => store('autoplay') !== '0' };
})();
