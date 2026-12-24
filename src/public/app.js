'use strict';
const PATHS = {
  search: 'M15.5 14h-.8l-.3-.3a6.5 6.5 0 1 0-.7.7l.3.3v.8l5 5 1.5-1.5zm-6 0a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9z',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm0 2c-2.7 0-8 1.3-8 4v2h16v-2c0-2.700-5.300-4-8-4z',
  back: 'M20 11H7.8l5.6-5.600L12 4l-8 8 8 8 1.4-1.4L7.8 13H20z',
  home: 'M12 3 3 10.500V21h6v-6h6v6h6V10.500z',
  bolt: 'M13 2 4 14h6l-1 8 9-12h-6z',
  subs: 'M4 3h16v2H4zm2-3h12v1.500H6zM2 7h20v15H2zm8 3.500v8l6-4z',
  play: 'M8 5v14l11-7z', pause: 'M6 5h4v14H6zm8 0h4v14h-4z',
  prev: 'M6 6h2.500v12H6zm3.500 6 8.500 6V6z', next: 'M15.500 6H18v12h-2.500zM6 18l8.500-6L6 6z',
  down: 'M7.4 8.600 12 13.200l4.600-4.600L18 10l-6 6-6-6z',
  close: 'M19 6.400 17.600 5 12 10.600 6.400 5 5 6.400 10.600 12 5 17.600 6.400 19 12 13.400 17.600 19 19 17.600 13.400 12z',
  full: 'M7 14H5v5h5v-2H7zm-2-4h2V7h3V5H5zm12 7h-3v2h5v-5h-2zM14 5v2h3v3h2V5z',
  cc: 'M19 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm-8 7H9.500v-.5h-2v3h2V13H11v1a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1zm7 0h-1.500v-.5h-2v3h2V13H18v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1z',
  pip: 'M19 11h-8v6h8zm2-8H3a2 2 0 0 0-2 2v14c0 1.100.9 2 2 2h18a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2zm0 16H3V5h18z',
  gear: 'M4 7h9v2H4zm13 0h3v2h-3zM14 5h2v6h-2zM4 15h3v2H4zm7 0h9v2h-9zM8 13h2v6H8z',
  like: 'M1 21h4V9H1zm22-11a2 2 0 0 0-2-2h-6.300l1-4.600v-.3c0-.4-.2-.8-.4-1.100L14.200 1 7.600 7.600A2 2 0 0 0 7 9v10a2 2 0 0 0 2 2h9c.8 0 1.500-.5 1.800-1.200l3-7.100z',
  clock: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm4.200 14.200L11 13V7h1.500v5.200l4.500 2.700z',
  share: 'M14 9V5l7 7-7 7v-4.100c-5 0-8.500 1.600-11 5.100 1-5 4-10 11-11z',
};
const ICONS = Object.fromEntries(Object.entries(PATHS).map(([k, d]) => [k, `<svg viewBox="0 0 24 24"><path d="${d}"/></svg>`]));

const $ = id => document.getElementById(id);
const view = $('view');
let me = {}, current = null, related = [], trail = [], renderSeq = 0, lastList = '#home';

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function get(url) {
  const res = await fetch(url);
  const body = await res.json().catch(() => ({ error: 'Serveur injoignable' }));
  if (!res.ok) throw new Error(body.error);
  return body;
}
async function post(url, body = {}) {
  const res = await fetch(url, { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json', 'X-App': 'youtoube' }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || 'Échec');
}
function toast(text) {
  const t = $('toast');
  t.textContent = text; t.hidden = false;
  clearTimeout(t.timer);
  t.timer = setTimeout(() => (t.hidden = true), 3500);
}
function sheet(options, selected, pick) {
  const body = $('sheetBody');
  body.textContent = '';
  for (const [label, value] of options) {
    const b = body.appendChild(document.createElement('button'));
    b.textContent = label;
    b.classList.toggle('on', value === selected);
    b.onclick = () => { $('sheet').hidden = true; pick(value); };
  }
  $('sheet').hidden = false;
}
$('sheet').addEventListener('click', e => { if (e.target.id === 'sheet') e.target.hidden = true; });

/* ---------- formatting ---------- */
const short = n => n == null ? '' : new Intl.NumberFormat('fr', { notation: 'compact', maximumFractionDigits: 1 }).format(n);
function ago(date) {
  if (!date) return '';
  const s = (Date.now() - new Date(date)) / 1000;
  for (const [unit, label] of [[31536000, 'an'], [2592000, 'mois'], [86400, 'j'], [3600, 'h'], [60, 'min']]) {
    const n = Math.floor(s / unit);
    if (n >= 1) return `il y a ${n} ${label === 'an' && n > 1 ? 'ans' : label}`;
  }
  return 'à l’instant';
}
const facts = v => [v.views != null ? short(v.views) + ' vues' : '', ago(v.published)].filter(Boolean).join(' • ');
const thumb = v => `<div class="thumb"><img loading="lazy" src="https://i.ytimg.com/vi/${esc(v.id)}/mqdefault.jpg" alt="">` +
  (v.duration ? `<span class="dur">${clock(v.duration)}</span>` : '') +
  (v.position && v.duration ? `<span class="seen" style="width:${Math.min(100, 100 * v.position / v.duration)}%"></span>` : '') + '</div>';
const avatar = (name, url) => `<span class="avatar">${url ? `<img src="${esc(url)}" alt="" referrerpolicy="no-referrer">` : esc((name || '?')[0])}</span>`;

const bigCard = v => `<a class="card" href="#watch/${esc(v.id)}">${thumb(v)}<div class="info">${avatar(v.channel)}
  <div><div class="title">${esc(v.title)}</div><div class="meta">${esc([v.channel, facts(v)].filter(Boolean).join(' • '))}</div></div></div></a>`;
const rowCard = v => `<a class="row-card" href="#watch/${esc(v.id)}">${thumb(v)}<div class="txt"><div class="title">${esc(v.title)}</div>
  <div class="meta">${esc(v.channel)}</div><div class="meta">${esc(facts(v))}</div></div></a>`;
const stripCard = v => `<a class="card" href="#watch/${esc(v.id)}">${thumb(v)}<div class="title">${esc(v.title)}</div><div class="meta">${esc(v.channel)}</div></a>`;
const list = (videos, fn = bigCard, empty = 'Aucune vidéo') =>
  videos.length ? `<div class="grid">${videos.map(fn).join('')}</div>` : `<div class="empty">${esc(empty)}</div>`;

/* ---------- pages ---------- */
const CHIPS = ['Tout', 'Musique', 'Jeux vidéo', 'Actualités', 'Humour', 'Sport', 'Science', 'Cuisine', 'Podcasts'];
let chip = 'Tout';

const pages = {
  async home() {
    const videos = await get(chip === 'Tout' ? '/api/home' : '/api/search?q=' + encodeURIComponent(chip));
    return `<div class="chips">${CHIPS.map(c => `<button data-chip="${c}" class="${c === chip ? 'on' : ''}">${c}</button>`).join('')}</div>` +
      list(videos.filter(v => !v.short));
  },
  async subs() {
    const { channels, videos } = await get('/api/subscriptions');
    if (!channels.length) return `<div class="empty">Aucun abonnement.<br>Abonnez-vous depuis une vidéo ou connectez votre compte Google.</div>`;
    return `<div class="strip">${channels.map(c => `<a class="channel" href="#channel/${esc(c.id)}">${avatar(c.name, c.avatar)}${esc(c.name)}</a>`).join('')}</div>` +
      list(videos.filter(v => !v.short));
  },
  async library() {
    const lib = await get('/api/library');
    const strip = (title, videos) => videos.length ? `<h2>${title}</h2><div class="strip">${videos.map(stripCard).join('')}</div>` : '';
    const account = !me.oauth ? '' : me.google
      ? `<div class="pad"><a class="pill" href="#playlist/liked">${ICONS.like} Vidéos aimées sur YouTube</a></div>`
      : `<div class="pad"><a class="pill primary" href="/auth/login">Se connecter avec Google</a></div>`;
    const playlists = lib.playlists.map(p => `<a class="row-card" href="#playlist/${esc(p.id)}"><div class="thumb">${p.thumb ? `<img src="${esc(p.thumb)}" alt="">` : ''}
      <span class="dur">${p.count} vidéos</span></div><div class="txt"><div class="title">${esc(p.title)}</div></div></a>`).join('');
    return account + strip('Historique', lib.history) + strip('À regarder plus tard', lib.later) + strip('J’aime', lib.liked) +
      (playlists ? '<h2>Playlists</h2>' + playlists : '') +
      (lib.history.length ? '<div class="empty"><button class="pill" data-act="clearHistory">Effacer l’historique</button></div>'
        : '<div class="empty">Votre historique apparaîtra ici.</div>');
  },
  async search(q) {
    return list(await get('/api/search?q=' + encodeURIComponent(q)), bigCard, 'Aucun résultat');
  },
  async playlist(id) {
    return list(await get('/api/playlist?id=' + encodeURIComponent(id)), rowCard);
  },
  async channel(id) {
    const c = await get('/api/channel?id=' + encodeURIComponent(id));
    return `<div class="channelHead">${avatar(c.name, c.avatar)}<div><h2 style="padding:0">${esc(c.name)}</h2>
      <div class="meta">${c.followers != null ? short(c.followers) + ' abonnés' : ''}</div></div></div>
      <div class="pad">${subButton(c.id, c.name, c.subscribed)}</div><br>` + list(c.videos, rowCard);
  },
  async shorts() {
    const videos = await get('/api/shorts');
    if (!videos.length) return '<div class="empty">Aucun Short pour le moment.</div>';
    shortList = videos;
    return `<div class="shorts">${videos.map((v, i) => `<div class="short" data-i="${i}">
      <img loading="lazy" src="https://i.ytimg.com/vi/${esc(v.id)}/hqdefault.jpg" alt="">
      <div class="over"><b>${esc(v.channel)}</b><div class="title">${esc(v.title)}</div></div>
      <div class="side"><button class="icon" data-act="shortLike">${ICONS.like}</button>J’aime
      <a class="icon" href="#watch/${esc(v.id)}">${ICONS.full}</a>Détails</div></div>`).join('')}</div>`;
  },
};
const subButton = (id, name, on) => `<button class="pill ${on ? '' : 'primary'}" data-act="subscribe" data-id="${esc(id)}" data-name="${esc(name)}" data-on="${on ? 1 : ''}">${on ? 'Abonné' : 'S’abonner'}</button>`;

/* ---------- shorts: one video, moved to whichever slide is visible ---------- */
let shortsObserver = null, shortVideo = null, shortHls = null, shortList = [];
function stopShorts() {
  shortsObserver?.disconnect();
  shortHls?.destroy(); shortHls = null;
  shortVideo?.pause(); shortVideo?.removeAttribute('src'); shortVideo?.remove();
}
function startShorts(videos) {
  stopShorts();
  shortVideo ||= Object.assign(document.createElement('video'), { loop: true, playsInline: true });
  shortVideo.onclick = () => shortVideo.paused ? shortVideo.play() : shortVideo.pause();
  let active = null;
  shortsObserver = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting || entry.target === active) continue;
      active = entry.target;
      const slide = active, v = videos[slide.dataset.i];
      shortHls?.destroy(); shortHls = null;
      shortVideo.pause(); shortVideo.removeAttribute('src'); shortVideo.remove();
      get('/api/video?id=' + v.id).then(d => {
        if (active !== slide || !slide.isConnected) return;
        slide.querySelector('.over').before(shortVideo);
        if (d.muxed) shortVideo.src = d.muxed;
        else shortHls = attachSource(shortVideo, d, 0);
        shortVideo.play().catch(() => toast('Touchez la vidéo pour la lancer'));
      }).catch(e => toast(e.message));
    }
  }, { threshold: 0.6 });
  view.querySelectorAll('.short').forEach(s => shortsObserver.observe(s));
}

/* ---------- watch page ---------- */
function watchInfo(v) {
  return `<div class="pad"><h1>${esc(v.title)}</h1><div class="meta">${esc(facts(v))}</div></div>
    <div class="owner"><a href="#channel/${esc(v.channelId)}">${avatar(v.channel)}</a>
      <a class="txt" href="#channel/${esc(v.channelId)}"><b>${esc(v.channel)}</b> <span class="meta">${short(v.followers)}</span></a>
      ${subButton(v.channelId, v.channel, v.subscribed)}</div>
    <div class="chips"><button data-act="like" class="${v.liked ? 'on' : ''}">👍 ${short(v.likes)}</button>
      <button data-act="later" class="${v.later ? 'on' : ''}">À regarder plus tard</button>
      <button data-act="share">Partager</button><button data-act="comments">Commentaires</button></div>
    <div class="desc" data-act="desc">${esc(v.description)}</div><div id="comments"></div><div id="related"><div class="loading"></div></div>`;
}

async function openVideo(id) {
  stopShorts();
  const watch = $('watch');
  watch.hidden = false;
  watch.classList.remove('mini');
  document.body.classList.remove('hasMini');
  if (current?.id === id) return;
  Player.stop();
  current = { id };
  related = [];
  $('details').innerHTML = '<div class="loading"></div>';
  $('details').scrollTop = 0;
  $('miniText').textContent = '';
  try {
    const v = await get('/api/video?id=' + id);
    if (current?.id !== id) return;
    current = v;
    $('details').innerHTML = watchInfo(v);
    $('miniText').innerHTML = `<div class="title">${esc(v.title)}</div><div class="meta">${esc(v.channel)}</div>`;
    Player.load(v);
    post('/api/progress', { video: v, position: v.position }).catch(() => {});
    const items = await get('/api/related?id=' + id).catch(() => []);
    if (current?.id !== id) return;
    related = items;
    $('related').innerHTML = list(items, bigCard);
  } catch (e) {
    if (current?.id !== id) return;
    current = null;
    $('cue').textContent = e.message;  // visible on the player, not only below it
    $('details').innerHTML = `<div class="empty">${esc(e.message)}<br><button class="pill" data-act="retry" data-id="${esc(id)}">Réessayer</button></div>`;
  }
}

function closeVideo() {
  Player.stop();
  current = null;
  $('watch').hidden = true;
  $('watch').classList.remove('mini');
  document.body.classList.remove('hasMini');
}
function miniPlayer() {
  if ($('watch').hidden) return;
  Player.exitFull();
  if (!current?.title) return closeVideo();
  $('watch').classList.add('mini');
  document.body.classList.add('hasMini');
}

function playNext() {
  const played = new Set(trail);
  const next = related.find(v => !played.has(v.id) && !v.short);
  if (next) location.hash = '#watch/' + next.id;
}
Player.hooks.next = playNext;
Player.hooks.error = toast;
Player.hooks.prev = () => { if (trail.length > 1) { trail.pop(); location.hash = '#watch/' + trail.pop(); } };
Player.hooks.ended = () => { if (Player.autoplay()) playNext(); };
Player.hooks.minimize = () => { location.hash = lastList; };
Player.hooks.progress = (v, position) => { v.position = position; post('/api/progress', { video: v, position }).catch(() => {}); };
$('mini').addEventListener('click', e => {
  if (e.target.closest('#miniClose')) closeVideo();
  else if (!e.target.closest('button')) location.hash = '#watch/' + current.id;
});
$('video').addEventListener('click', () => { if ($('watch').classList.contains('mini')) location.hash = '#watch/' + current.id; });

/* ---------- routing ---------- */
async function route(force) {
  const [name, ...rest] = location.hash.slice(1).split('/');
  const arg = decodeURIComponent(rest.join('/'));
  $('sheet').hidden = true;
  if (name === 'watch' && arg) {
    if (trail[trail.length - 1] !== arg) trail.push(arg);
    if (!view.innerHTML) render('home', '');
    return openVideo(arg);
  }
  const page = pages[name] ? name : 'home';
  const hash = location.hash || '#home';
  miniPlayer();
  // coming back from the player: keep the list and its scroll position
  if (!force && hash === lastList && view.dataset.hash === hash && page !== 'shorts') return;
  lastList = hash;
  render(page, arg);
}

async function render(page, arg) {
  const seq = ++renderSeq;
  stopShorts();
  view.dataset.hash = '';
  document.body.classList.toggle('onShorts', page === 'shorts');
  view.classList.toggle('shortsView', page === 'shorts');
  if (page === 'shorts' && current) closeVideo();
  for (const a of $('tabs').children) a.classList.toggle('active', a.dataset.tab === page);
  if (page !== 'search') $('searchForm').hidden = true;
  view.innerHTML = '<div class="loading"></div>';
  scrollTo(0, 0);
  try {
    const html = await pages[page](arg);
    if (seq !== renderSeq) return;
    view.innerHTML = html;
    if (page === 'shorts' && html.includes('class="shorts"')) startShorts(shortList);
    view.dataset.hash = lastList;
  } catch (e) {
    if (seq === renderSeq) view.innerHTML = `<div class="empty">${esc(e.message)}<br><button class="pill" data-act="reload">Réessayer</button></div>`;
  }
}

/* ---------- actions ---------- */
const actions = {
  reload: () => route(true),
  retry: el => openVideo(el.dataset.id),
  desc: el => el.classList.toggle('open'),
  async like(el) { await post('/api/like', { video: current, on: !current.liked }); current.liked = !current.liked; el.classList.toggle('on', current.liked); },
  async later(el) { await post('/api/later', { video: current, on: !current.later }); current.later = !current.later; el.classList.toggle('on', current.later); toast(current.later ? 'Ajoutée' : 'Retirée'); },
  async shortLike(el) { await post('/api/like', { video: shortList[el.closest('.short').dataset.i], on: !el.classList.contains('on') }); el.classList.toggle('on'); },
  async subscribe(el) {
    const on = !el.dataset.on;
    await post('/api/subscribe', { id: el.dataset.id, name: el.dataset.name, on });
    el.outerHTML = subButton(el.dataset.id, el.dataset.name, on);
  },
  async share() {
    const url = 'https://youtu.be/' + current.id;
    if (navigator.share) await navigator.share({ title: current.title, url }).catch(() => {});
    else { await navigator.clipboard.writeText(url); toast('Lien copié'); }
  },
  async comments() {
    const box = $('comments');
    if (box.innerHTML) return void (box.innerHTML = '');
    box.innerHTML = '<div class="loading"></div>';
    const items = await get('/api/comments?id=' + current.id).catch(e => { box.innerHTML = ''; throw e; });
    box.innerHTML = items.map(c => `<div class="comment">${avatar(c.author, c.avatar)}<div><div class="meta">${esc(c.author)}</div>${esc(c.text)}
      <div class="meta">👍 ${short(c.likes || 0)}</div></div></div>`).join('') || '<div class="empty">Aucun commentaire</div>';
  },
  async clearHistory() { if (confirm('Effacer tout l’historique ?')) { await post('/api/history/clear'); route(true); } },
};
document.addEventListener('click', e => {
  const c = e.target.closest('[data-chip]');
  if (c) { chip = c.dataset.chip; return void render('home', ''); }
  const el = e.target.closest('[data-act]');
  if (el) Promise.resolve(actions[el.dataset.act](el)).catch(err => toast(err.message));
});

$('searchBtn').onclick = () => { $('searchForm').hidden = false; $('q').value = ''; $('q').focus(); };
$('searchBack').onclick = () => { $('searchForm').hidden = true; if (location.hash.startsWith('#search')) history.back(); };
$('searchForm').onsubmit = e => {
  e.preventDefault();
  const q = $('q').value.trim();
  if (q) { $('q').blur(); location.hash = '#search/' + encodeURIComponent(q); }
};
function showAccount() {
  const url = me.account?.avatar;
  $('account').innerHTML = !me.google ? ICONS.user : avatar(me.account?.name || me.account?.email, url);
}
$('account').onclick = async () => {
  if (!me.oauth) return toast('Connexion Google non configurée sur le serveur');
  if (!me.google) return void (location.href = '/auth/login');
  if (!me.account?.avatar) { me = await get('/api/me').catch(() => me); showAccount(); }
  const { name, email, avatar: url, channelId } = me.account || {};
  $('sheetBody').innerHTML = `<div class="accountHead">${avatar(name || email, url)}<div>
    ${name ? `<b>${esc(name)}</b>` : ''}<div class="meta">${esc(email)}</div></div></div>
    ${channelId ? `<button data-go="#channel/${esc(channelId)}">Voir ma chaîne</button>` : ''}
    <button data-go="#library">Vous</button><button data-go="logout">Se déconnecter de cet appareil</button>`;
  $('sheet').hidden = false;
};
$('sheet').addEventListener('click', async e => {
  const go = e.target.closest('[data-go]')?.dataset.go;
  if (!go) return;
  $('sheet').hidden = true;
  if (go !== 'logout') return void (location.hash = go);
  await post('/api/logout').catch(err => toast(err.message));
  location.reload();
});
for (const el of document.querySelectorAll('[data-icon]')) el.innerHTML = ICONS[el.dataset.icon];

(async () => {
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  me = await get('/api/me').catch(() => ({}));
  $('version').textContent = me.version ? 'v' + me.version : '';
  showAccount();
  if (!me.authorized) {
    // automatic connection: go straight to Google on first launch (once, to avoid loops)
    view.innerHTML = `<div class="empty">${me.oauth ? 'Connectez-vous pour continuer.<br><a class="pill primary" href="/auth/login">Se connecter avec Google</a>' : 'Accès refusé : configurez la connexion Google sur le serveur.'}</div>`;
    if (me.oauth && !sessionStorage.getItem('tried')) { sessionStorage.setItem('tried', '1'); location.href = '/auth/login'; }
    return;
  }
  window.addEventListener('hashchange', () => route());
  route();
})();
