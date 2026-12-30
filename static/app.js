'use strict';
const $ = id => document.getElementById(id);
const enc = encodeURIComponent;
let state = null;
let pollTimer = null;

// ---- server ----

async function api(path, { method = 'POST', json, body } = {}) {
  const options = { method, body };
  if (json !== undefined) {
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(json);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Can't reach the frame. Check it's on and you're on the home Wi-Fi.");
  }
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) location.href = '/login';
  if (!response.ok) throw new Error(data.error || `The frame returned an error (${response.status})`);
  return data;
}

async function act(path, options, done) {
  try {
    const data = await api(path, options);
    if (data.photos) render(data);
    if (done) toast(done);
    return data;
  } catch (e) {
    toast(e.message);
    if (state) render(state);   // put controls back to what is really saved
  }
}

async function refresh() {
  clearTimeout(pollTimer);
  try {
    render(await api('/api/status', { method: 'GET' }));
  } catch (e) {
    $('nowText').textContent = e.message;
    $('nowText').classList.add('error');
    schedulePoll(10000);
  }
}

function schedulePoll(ms) {
  clearTimeout(pollTimer);
  if (!document.hidden) pollTimer = setTimeout(refresh, ms);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });

function toast(text) {
  const el = $('toast');
  el.textContent = text;
  // Re-opening puts it above any dialog that opened since
  if (el.matches(':popover-open')) el.hidePopover();
  el.showPopover();
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.hidePopover(), 4000);
}

// ---- main page ----

const cardURL = p => `/party/photos/${p.id}?v=${p.v}`;   // v changes when a card is redrawn at midnight
const thumbURL = p => `/thumbs/${enc(p.name)}?v=${p.v}`;

function clock(seconds) {
  const when = new Date(seconds * 1000);
  const time = when.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  const days = Math.round((new Date(when).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 864e5);
  if (days <= 0) return `at ${time}`;
  return days === 1 ? `tomorrow at ${time}` : `${when.toLocaleDateString([], { weekday: 'long' })} at ${time}`;
}

function nowLine(s) {
  if (s.drawing) return 'Changing the picture. This takes about 45 seconds.';
  if (s.error) return `The frame couldn't change the picture: ${s.error}`;
  if (s.party.enabled && s.party.photos.length) {
    const n = s.party.photos.filter(p => p.waiting).length;
    return n ? `Party mode: ${n} waiting` : 'Party mode: replaying party photos';
  }
  if (s.party.enabled) return 'Party mode: waiting for the first photo';
  if (!s.photos.length) return 'Add a photo to get started';
  if (!s.settings.cycle_enabled) return 'Staying on this photo';
  if (s.quiet_now) return `Quiet until ${s.settings.quiet_hours.end}`;
  if (s.next_change * 1000 <= Date.now()) return 'Changing soon';
  return `Next photo ${clock(s.next_change)}`;
}

function render(s) {
  state = s;
  const shown = s.drawing || (s.party.current ? `party:${s.party.current}` : s.current);
  const card = s.party.photos.find(p => `party:${p.id}` === shown);
  const photo = s.photos.find(p => p.name === shown);
  const img = $('nowImg');
  img.hidden = !photo && !card;
  $('nowEmpty').hidden = !img.hidden;
  if (card && img.getAttribute('src') !== cardURL(card)) img.src = cardURL(card);
  if (photo) {
    const key = enc(JSON.stringify(s.settings.widgets) + new Date().toDateString());
    const src = `/photos/${enc(photo.name)}/on-frame?v=${photo.v}&w=${key}`;
    if (img.getAttribute('src') !== src) img.src = src;
  }
  $('frame').classList.toggle('busy', !!s.drawing);
  $('nowText').textContent = nowLine(s) + (s.has_display ? '' : ' (no display connected)');
  $('nowText').classList.toggle('error', !!s.error && !s.drawing);
  const party = s.party.enabled && s.party.photos.length > 0;
  $('prev').hidden = party;
  $('prev').disabled = $('next').disabled = !!s.drawing || (party ? s.party.photos.length : s.photos.length) < 2;
  $('libTitle').textContent = s.photos.length === 1 ? '1 photo' : `${s.photos.length} photos`;
  $('reorder').hidden = s.photos.length < 2;
  if (!reordering) renderGrid();
  renderParty(shown);
  renderSettings();
  schedulePoll(s.drawing ? 2500 : 30000);
}
$('nowImg').addEventListener('load', e =>
  $('frame').classList.toggle('landscape', e.target.naturalWidth > e.target.naturalHeight));

function renderGrid() {
  const grid = $('grid');
  const old = new Map([...grid.querySelectorAll('.tile')].map(t => [t.dataset.name, t]));
  const partying = state.party.current || state.party.enabled && state.party.photos.length;
  const tiles = state.photos.map((p, i) => {
    let tile = old.get(p.name);
    if (!tile) {
      tile = document.createElement('button');
      tile.className = 'tile';
      tile.dataset.name = p.name;
      const img = new Image();
      img.loading = 'lazy';
      img.alt = '';
      img.onload = () => tile.classList.toggle('landscape', img.naturalWidth > img.naturalHeight);
      tile.append(img);
    }
    const img = tile.querySelector('img');
    if (img.getAttribute('src') !== thumbURL(p)) img.src = thumbURL(p);
    tile.querySelector('span')?.remove();
    const label = p.name === (state.drawing || !partying && state.current) ? 'On now'
      : !partying && p.name === state.next ? 'Next' : '';
    if (label) {
      const span = document.createElement('span');
      span.textContent = label;
      if (label === 'Next') span.className = 'next';
      tile.append(span);
    }
    tile.setAttribute('aria-label', `Photo ${i + 1}${label ? ', ' + label.toLowerCase() : ''}`);
    return tile;
  });
  if (!tiles.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = 'No photos yet. Tap Add photos to choose some from your phone.';
    tiles.push(empty);
  }
  // Only touch the page if something moved, so focus and scroll survive polling
  if (tiles.length !== grid.children.length || tiles.some((t, i) => t !== grid.children[i])) grid.replaceChildren(...tiles);
}

function renderParty(shown) {
  const { enabled, photos } = state.party;
  $('party').hidden = !enabled && !photos.length;
  $('partyHint').hidden = photos.length > 0;
  $('partyHint').textContent = `Nothing yet. Guests add photos at ${location.host}/party`;
  const next = photos.find(p => p.waiting && `party:${p.id}` !== shown);
  const key = JSON.stringify([photos, shown]);
  if (renderParty.key === key) return;
  renderParty.key = key;
  $('partyGrid').replaceChildren(...photos.map(p => {
    const tile = document.createElement('button');
    tile.className = 'tile';
    tile.dataset.id = p.id;
    tile.setAttribute('aria-label', `Party photo from ${p.name || 'a guest'}${p.note ? ': ' + p.note : ''}`);
    const img = new Image();
    img.loading = 'lazy';
    img.alt = '';
    img.src = `/api/party/${p.id}/thumb?v=${p.v}`;
    tile.append(img);
    const label = `party:${p.id}` === shown ? 'On now' : p === next ? 'Next' : p.waiting ? 'Waiting' : '';
    if (label) {
      const span = document.createElement('span');
      span.textContent = label;
      if (label !== 'On now') span.className = 'next';
      tile.append(span);
    }
    return tile;
  }));
}

$('prev').onclick = () => act('/api/step/previous');
$('next').onclick = () => act('/api/step/next');

// ---- photo sheet ----

let selected = null;
let removing = null;     // what the delete confirmation will delete
$('grid').addEventListener('click', e => {
  const tile = e.target.closest('.tile');
  if (!tile || reordering) return;
  selected = state.photos.find(p => p.name === tile.dataset.name);
  $('photoImg').src = `/photos/${enc(selected.name)}?v=${selected.v}`;
  $('showNow').disabled = !!state.drawing;
  $('playNext').disabled = selected.name === state.current;
  $('photo').showModal();
  checkSelected();
});
$('showNow').onclick = () => { $('photo').close(); act(`/api/photos/${enc(selected.name)}/show`); scrollTo({ top: 0, behavior: 'smooth' }); };
$('playNext').onclick = () => { $('photo').close(); act(`/api/photos/${enc(selected.name)}/play-next`, {}, 'This photo is up next'); };
$('remove').onclick = () => { removing = `/api/photos/${enc(selected.name)}`; $('confirm').showModal(); };
$('cardRemove').onclick = () => { removing = `/api/party/${selectedCard}`; $('confirm').showModal(); };
$('confirmDelete').onclick = () => {
  for (const id of ['confirm', 'photo', 'card']) $(id).close();
  act(removing, { method: 'DELETE' }, 'Photo deleted');
};
let selectedCard = null;
$('partyGrid').onclick = e => {
  const tile = e.target.closest('.tile');
  if (!tile) return;
  selectedCard = tile.dataset.id;
  $('cardImg').src = cardURL(state.party.photos.find(p => p.id === selectedCard));
  $('cardShow').disabled = !!state.drawing || !state.party.enabled;
  $('card').showModal();
};
$('cardShow').onclick = () => { $('card').close(); act(`/api/party/${selectedCard}/show`); scrollTo({ top: 0, behavior: 'smooth' }); };
$('edit').onclick = async () => {
  const { name, v } = selected;
  try {
    const info = await api(`/api/photos/${enc(name)}/edit`, { method: 'GET' });
    $('photo').close();
    openEditor({ name, url: `/api/photos/${enc(name)}/source?v=${v}`, ...info });
  } catch (e) { toast(e.message); }
};

for (const button of document.querySelectorAll('[data-close]')) button.onclick = () => button.closest('dialog').close();
for (const sheet of document.querySelectorAll('.sheet')) {
  sheet.addEventListener('click', e => { if (e.target === sheet && e.offsetY < 0) sheet.close(); });
}

// ---- will it suit the e-ink panel? ----

// Fills a verdict box. `show(on)` switches between the photo and the e-ink preview.
function paintCheck(box, result, { showing, show, fix }) {
  const text = document.createElement('p');
  box.className = `verdict ${!result ? '' : result.notes.length ? 'poor' : 'good'}`;
  text.textContent = !result ? 'Checking' : result.notes.join(' ') || 'Should look good on the frame';
  box.replaceChildren(text);
  if (!result) return;
  if (result.fix && fix) {
    const button = document.createElement('button');
    button.textContent = 'Fix it';
    button.onclick = () => fix(result.fix);
    box.append(button);
  }
  const toggle = document.createElement('button');
  toggle.textContent = 'E-ink view';
  toggle.setAttribute('aria-pressed', showing);
  toggle.onclick = () => {
    const on = toggle.getAttribute('aria-pressed') !== 'true';
    toggle.setAttribute('aria-pressed', on);
    show(on);
  };
  box.append(toggle);
}

async function checkSelected() {
  const photo = selected;
  const box = $('photoCheck');
  paintCheck(box, null, {});
  try {
    const result = await api(`/api/photos/${enc(photo.name)}/check`, { method: 'GET' });
    if (photo !== selected) return;
    const plain = $('photoImg').src;
    paintCheck(box, result, { showing: false, show: on => { $('photoImg').src = on ? result.preview : plain; } });
  } catch { if (photo === selected) box.replaceChildren(); }
}

// ---- reorder ----

let reordering = false;
let drag = null;
$('reorder').onclick = () => {
  reordering = !reordering;
  $('grid').classList.toggle('reordering', reordering);
  $('reorder').textContent = reordering ? 'Done' : 'Reorder';
  $('reorderHint').hidden = !reordering;
  $('add').hidden = reordering;
  if (!reordering) {
    const photo_order = [...$('grid').querySelectorAll('.tile')].map(t => t.dataset.name);
    act('/api/config', { json: { photo_order } }, state.settings.shuffle ? 'Order saved. It applies when Shuffle is off.' : 'Order saved');
  }
};
$('grid').addEventListener('pointerdown', e => {
  const tile = e.target.closest('.tile');
  if (!reordering || !tile || drag || e.button) return;
  e.preventDefault();
  const box = tile.getBoundingClientRect();
  const ghost = tile.querySelector('img').cloneNode();
  ghost.className = 'ghost';
  ghost.style.cssText = `width:${box.width}px;height:${box.height}px;left:${box.left}px;top:${box.top}px;object-fit:cover`;
  document.body.append(ghost);
  tile.classList.add('held');
  drag = { tile, ghost, id: e.pointerId, startX: e.clientX, startY: e.clientY, x: e.clientX, y: e.clientY };
  $('grid').setPointerCapture(e.pointerId);
  requestAnimationFrame(dragFrame);
});
$('grid').addEventListener('pointermove', e => { if (drag?.id === e.pointerId) { drag.x = e.clientX; drag.y = e.clientY; } });
function dragFrame() {
  if (!drag) return;
  const { tile, ghost, x, y } = drag;
  ghost.style.transform = `translate(${x - drag.startX}px, ${y - drag.startY}px) scale(1.05)`;
  if (y < 90) scrollBy(0, -9); else if (y > innerHeight - 90) scrollBy(0, 9);
  const over = document.elementFromPoint(x, y)?.closest('.tile');
  if (over && over !== tile && over !== drag.over) {
    const all = [...$('grid').children];
    if (all.indexOf(tile) < all.indexOf(over)) over.after(tile); else over.before(tile);
  }
  drag.over = over;
  requestAnimationFrame(dragFrame);
}
function drop(e) {
  if (drag?.id !== e.pointerId) return;
  drag.ghost.remove();
  drag.tile.classList.remove('held');
  drag = null;
}
$('grid').addEventListener('pointerup', drop);
$('grid').addEventListener('pointercancel', drop);
$('grid').addEventListener('keydown', e => {   // arrow keys move the focused photo
  const tile = e.target.closest('.tile');
  if (!reordering || !tile) return;
  if (e.key === 'ArrowLeft' && tile.previousElementSibling) tile.previousElementSibling.before(tile);
  else if (e.key === 'ArrowRight' && tile.nextElementSibling) tile.nextElementSibling.after(tile);
  else return;
  e.preventDefault();
  tile.focus();
});

// ---- editor: used for new photos (a queue of files) and existing ones ----

const LOOKS = {
  none: { brightness: 100, contrast: 100, saturation: 100 },
  eink: { brightness: 105, contrast: 130, saturation: 140 },
  vivid: { brightness: 100, contrast: 115, saturation: 180 },
  bw: { brightness: 100, contrast: 180, saturation: 0 },
};
let cropper = null;
let job = null;       // { name, url, edit } or { file, url }
let queue = [];
let added = 0, total = 0;
let look = { ...LOOKS.none };
let shape = 'portrait';
let busy = false;

$('add').onclick = () => $('files').click();
$('files').onchange = () => { startQueue([...$('files').files]); $('files').value = ''; };
document.addEventListener('dragover', e => e.preventDefault());
document.addEventListener('drop', e => {
  e.preventDefault();
  if (!$('editor').open && e.dataTransfer.files.length) startQueue([...e.dataTransfer.files]);
});

function startQueue(files) {
  queue = files;
  total = files.length;
  added = 0;
  look = { ...LOOKS.none };
  shape = mostlyLandscape() ? 'landscape' : 'portrait';
  nextInQueue();
}
function mostlyLandscape() {
  const tiles = $('grid').querySelectorAll('.tile');
  return $('grid').querySelectorAll('.tile.landscape').length > tiles.length / 2;
}
function nextInQueue() {
  const file = queue.shift();
  if (file) openEditor({ file, url: URL.createObjectURL(file) });
  else closeEditor();
}

function openEditor(next) {
  releaseJob();
  job = next;
  if (job.edit) { look = { ...job.edit.look }; shape = job.edit.orientation; }
  else if (job.name) look = { ...LOOKS.none };
  const position = total - queue.length;
  $('edTitle').textContent = job.file && total > 1 ? `Photo ${position} of ${total}` : 'Crop and adjust';
  $('edSave').textContent = job.file ? 'Add' : 'Save';
  $('edAll').hidden = !(job.file && queue.length);
  $('edAll').textContent = `Add all ${queue.length + 1} with automatic crop`;
  $('edNote').hidden = job.file || job.has_original;
  $('edNote').textContent = 'Only the cropped copy of this photo was kept, so you can tighten the crop but not widen it.';
  if (!$('editor').open) $('editor').showModal();
  const img = $('cropImg');
  img.onload = () => {
    if (job.name && !job.edit) shape = img.naturalWidth > img.naturalHeight ? 'landscape' : 'portrait';
    makeCropper(job.edit?.crop);
    paintTools();
  };
  img.onerror = () => {
    toast(job.file ? `${job.file.name} isn't a photo this browser can open` : "Couldn't open that photo");
    if (job.file) nextInQueue(); else closeEditor();
  };
  setBusy(true);
  paintTools();
  img.src = job.url;
}
function makeCropper(crop) {
  cropper?.destroy();
  cropper = new Cropper($('cropImg'), {
    aspectRatio: ratio(), viewMode: 1, dragMode: 'move', autoCropArea: 1, background: false, guides: false,
    center: false, toggleDragModeOnDblclick: false,
    ready() { if (crop) cropper.setData(crop); setBusy(false); queueCheck(); },
    cropend: queueCheck,
    zoom: queueCheck,
  });
}
// The sliders take room from the photo, so fit it to the space that is left
$('editor').querySelector('details').ontoggle = () => { if (cropper && !busy) makeCropper(cropper.getData()); };
const ratio = () => shape === 'portrait' ? 3 / 5 : 5 / 3;

let checkTimer = null;
let checkRun = 0;
let previewing = false;
function queueCheck() {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(checkCrop, 450);
}
async function checkCrop() {
  if (!cropper || !job) return;
  const run = ++checkRun;
  const [width, height] = shape === 'portrait' ? [480, 800] : [800, 480];
  const canvas = cropper.getCroppedCanvas({ width, height, fillColor: '#fff', imageSmoothingQuality: 'high' });
  if (!canvas) return;
  const blob = await new Promise(done => canvas.toBlob(done, 'image/jpeg', .9));
  const body = new FormData();
  body.append('file', blob, 'crop.jpg');
  // How many real pixels the panel's narrow side gets, whichever way round it is
  const data = cropper.getData();
  body.append('edit', JSON.stringify({ orientation: shape, look, crop_width: Math.min(data.width, data.height) }));
  try {
    const result = await api('/api/check', { body });
    if (run !== checkRun || !job) return;
    $('edPreview').src = result.preview;
    showPreview(previewing);
    paintCheck($('edCheck'), result, { showing: previewing, show: showPreview,
      fix: better => { look = { ...better }; paintTools(); } });
  } catch { if (run === checkRun) $('edCheck').replaceChildren(); }   // the check is a bonus: never block saving
}
function showPreview(on) {
  previewing = on;
  $('edPreview').hidden = !on;
}

function releaseJob() {
  clearTimeout(checkTimer);
  checkRun++;
  showPreview(false);
  paintCheck($('edCheck'), null, {});
  cropper?.destroy();
  cropper = null;
  $('cropImg').onload = $('cropImg').onerror = null;
  $('cropImg').removeAttribute('src');
  if (job?.file) URL.revokeObjectURL(job.url);
  job = null;
}
function closeEditor() {
  releaseJob();
  queue = [];
  setBusy(false);
  $('editor').close();
  if (added) toast(added === 1 ? 'Photo added. It shows next.' : `${added} photos added. They show next.`);
  added = 0;
  refresh();
}
function setBusy(on) {
  busy = on;
  for (const id of ['edSave', 'edAll', 'edCancel']) $(id).disabled = on;
}
function paintTools() {
  for (const b of $('shape').children) b.setAttribute('aria-pressed', b.dataset.v === shape);
  for (const b of $('looks').children) {
    b.setAttribute('aria-pressed', Object.entries(LOOKS[b.dataset.v]).every(([k, v]) => look[k] === v));
  }
  for (const key of Object.keys(look)) {
    $(key).value = look[key];
    $(key).previousElementSibling.textContent = `${look[key]}%`;
  }
  if (cropper && !busy) queueCheck();
  $('editor').style.setProperty('--look', `brightness(${look.brightness}%) contrast(${look.contrast}%) saturate(${look.saturation}%)`);
}
$('shape').onclick = e => { if (e.target.dataset.v && !busy) { shape = e.target.dataset.v; cropper?.setAspectRatio(ratio()); paintTools(); } };
$('looks').onclick = e => { if (e.target.dataset.v) { look = { ...LOOKS[e.target.dataset.v] }; paintTools(); } };
for (const key of Object.keys(LOOKS.none)) $(key).oninput = e => { look[key] = +e.target.value; paintTools(); };
$('edCancel').onclick = () => closeEditor();
$('editor').addEventListener('cancel', e => { e.preventDefault(); if (!busy) closeEditor(); });

async function upload(file, crop) {
  let ready;
  try { ready = await sendable(file); } catch { throw new Error(`${file.name} isn't a photo this browser can open`); }
  const body = new FormData();
  body.append('file', ready);
  body.append('edit', JSON.stringify({ orientation: shape, crop, look }));
  await api('/api/photos', { body });
  added++;
}

$('edSave').onclick = async () => {
  if (!cropper || busy) return;
  const { x, y, width, height } = cropper.getData();
  const crop = { x, y, width, height };
  setBusy(true);
  $('edSave').textContent = 'Saving';
  try {
    if (job.file) { await upload(job.file, crop); nextInQueue(); }
    else {
      const { name } = job;
      render(await api(`/api/photos/${enc(name)}/edit`, { json: { orientation: shape, crop, look } }));
      closeEditor();
      toast(name === state.current ? 'Saved. Tap the photo, then Show now, to update the frame.' : 'Saved');
    }
  } catch (e) {
    toast(e.message);
    $('edSave').textContent = job?.file ? 'Add' : 'Save';
    setBusy(false);
  }
};
$('edAll').onclick = async () => {
  if (busy) return;
  setBusy(true);
  const files = [job.file, ...queue];
  const failed = [];
  for (const [i, file] of files.entries()) {
    $('edTitle').textContent = `Adding ${i + 1} of ${files.length}`;
    try { await upload(file, null); } catch (e) { failed.push(e.message); }
  }
  const count = added;
  closeEditor();
  if (failed.length) toast(`${count} added, ${failed.length} failed. ${failed[0]}`);
};

// ---- settings: each change saves straight away ----

const INTERVALS = [[900, '15 minutes'], [1800, '30 minutes'], [3600, 'hour'], [7200, '2 hours'], [10800, '3 hours'],
  [21600, '6 hours'], [43200, '12 hours'], [86400, 'day']];

function renderSettings() {
  const s = state.settings;
  const set = (el, prop, value) => { if (document.activeElement !== el || el.type === 'checkbox') el[prop] = value; };
  set($('cycle'), 'checked', s.cycle_enabled);
  set($('shuffle'), 'checked', s.shuffle);
  const options = [...INTERVALS];
  if (!options.some(([v]) => v === s.cycle_interval)) options.push([s.cycle_interval, `${Math.round(s.cycle_interval / 60)} minutes`]);
  if ($('interval').options.length !== options.length) $('interval').replaceChildren(...options.map(([v, t]) => new Option(t, v)));
  set($('interval'), 'value', s.cycle_interval);
  set($('quiet'), 'checked', s.quiet_hours.enabled);
  set($('quietStart'), 'value', s.quiet_hours.start);
  set($('quietEnd'), 'value', s.quiet_hours.end);
  const date = s.widgets.date;
  set($('date'), 'checked', date.enabled);
  set($('datePos'), 'value', date.position.preset || 'bottom_right');
  set($('dateStyle'), 'value', date.style.style || 'classic');
  $('cycleRows').hidden = !s.cycle_enabled;
  $('quietRows').hidden = !s.quiet_hours.enabled;
  $('dateRows').hidden = !date.enabled;
  const { party } = state;
  set($('partyOn'), 'checked', party.enabled);
  $('partyRows').hidden = !party.enabled;
  const minutes = [...new Set([2, 3, 5, 10, party.minutes])].sort((a, b) => a - b);
  if ($('partyMinutes').options.length !== minutes.length) $('partyMinutes').replaceChildren(...minutes.map(m => new Option(`${m} minutes`, m)));
  set($('partyMinutes'), 'value', party.minutes);
  $('guestLink').textContent = `${location.host}/party`;
  $('pinOpen').textContent = state.pin_set ? 'Change' : 'Set PIN';
  $('pinRemove').hidden = !state.pin_set || party.enabled;
  $('redraw').disabled = !!state.drawing || !state.current;
}
$('openSettings').onclick = () => $('settings').showModal();
const saveConfig = json => act('/api/config', { json });
$('cycle').onchange = e => saveConfig({ cycle_enabled: e.target.checked });
$('shuffle').onchange = e => saveConfig({ shuffle: e.target.checked });
$('interval').onchange = e => saveConfig({ cycle_interval: +e.target.value });
const saveQuiet = () => {
  if (!$('quietStart').value || !$('quietEnd').value) return;
  saveConfig({ quiet_hours: { enabled: $('quiet').checked, start: $('quietStart').value, end: $('quietEnd').value } });
};
for (const id of ['quiet', 'quietStart', 'quietEnd']) $(id).onchange = saveQuiet;
const saveDate = () => act('/api/widgets/date', { json: {
  enabled: $('date').checked, position: { preset: $('datePos').value }, style: { style: $('dateStyle').value } } });
for (const id of ['date', 'datePos', 'dateStyle']) $(id).onchange = saveDate;
$('redraw').onclick = () => { $('settings').close(); act(`/api/photos/${enc(state.current)}/show`); };

const saveParty = enabled => act('/api/config', { json: { party: { enabled, minutes: +$('partyMinutes').value } } });
let partyAfterPin = false;
function openPin(thenParty) {
  partyAfterPin = thenParty;
  $('pinInput').value = '';
  $('pin').showModal();
}
$('partyOn').onchange = e => {
  if (e.target.checked && !state.pin_set) { e.target.checked = false; openPin(true); }
  else saveParty(e.target.checked);
};
$('partyMinutes').onchange = () => saveParty(true);
$('pinOpen').onclick = () => openPin(false);
$('pinForm').onsubmit = async e => {
  e.preventDefault();
  if (!await act('/api/pin', { json: { pin: $('pinInput').value } }, 'PIN saved')) return;
  $('pin').close();
  if (partyAfterPin) saveParty(true);
};
$('pinRemove').onclick = async () => { if (await act('/api/pin', { json: { pin: '' } }, 'PIN removed')) $('pin').close(); };

refresh();
