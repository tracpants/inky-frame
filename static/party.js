'use strict';
const $ = id => document.getElementById(id);
const store = (key, value) => {     // private browsing can refuse storage
  try { return value === undefined ? localStorage.getItem(key) : localStorage.setItem(key, value); } catch { return null; }
};
// crypto.randomUUID needs https, so build the id by hand
const guest = store('guest') || [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
store('guest', guest);
let photo = null;
let sending = false;
let timer = null;

async function call(path, options = {}) {
  let response;
  try {
    response = await fetch(path, { ...options, headers: { 'X-Guest': guest } });
  } catch {
    throw new Error("Can't reach the frame. Check you're on the house Wi-Fi.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'Something went wrong. Try again.');
  return data;
}

function describe(item) {
  if (item.state === 'drawing') return ["It's going up now", 'Go and look! It takes about 45 seconds to appear.'];
  if (item.state === 'on') return ["You're on the frame", 'Go and look!'];
  if (item.state === 'shown') return ['Shown on the frame', 'It will come around again.'];
  const minutes = Math.round(item.seconds / 60);
  return [item.ahead ? `${item.ahead} ahead of you` : "You're next",
    minutes < 1 ? 'Any moment now' : `Up in about ${minutes} ${minutes === 1 ? 'minute' : 'minutes'}`];
}

function render({ mine }) {
  $('mine').replaceChildren(...mine.map(item => {
    const entry = document.createElement('div');
    entry.className = 'entry';
    const img = new Image();
    img.src = `/party/photos/${item.id}`;
    img.alt = 'Your card';
    const text = document.createElement('div');
    const [title, detail] = describe(item);
    const b = document.createElement('b');
    b.textContent = title;
    const span = document.createElement('span');
    span.textContent = detail;
    text.append(b, span);
    if (item.state === 'waiting') {
      const undo = document.createElement('button');
      undo.textContent = 'Take it back';
      undo.style.display = 'block';
      undo.onclick = async () => {
        undo.disabled = true;
        try { render(await call(`/party/photos/${item.id}`, { method: 'DELETE' })); } catch (e) { fail(e.message); }
      };
      text.append(undo);
    }
    entry.append(img, text);
    return entry;
  }));
  clearTimeout(timer);
  if (mine.some(i => i.state !== 'shown') && !document.hidden) timer = setTimeout(refresh, 8000);
}
async function refresh() {
  clearTimeout(timer);
  try { render(await call('/party/status')); } catch { timer = setTimeout(refresh, 15000); }
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });

function fail(message) {
  if (!$('error')) return;
  $('error').textContent = message || '';
  $('error').hidden = !message;
}

function setPhoto(file) {
  photo = file;
  if ($('preview').src) URL.revokeObjectURL($('preview').src);
  $('preview').hidden = !file;
  $('pickText').hidden = !!file;
  $('pick').classList.toggle('has', !!file);
  if (file) $('preview').src = URL.createObjectURL(file); else $('preview').removeAttribute('src');
  $('send').disabled = !file;
}

if ($('form')) {
  $('name').value = store('name') || '';
  $('pick').onclick = () => { if (!sending) $('file').click(); };
  $('file').onchange = () => { if ($('file').files[0]) { fail(''); setPhoto($('file').files[0]); } $('file').value = ''; };
  $('preview').onerror = () => { if (photo) { setPhoto(null); fail("Your phone can't open that photo. Try another one."); } };
  $('note').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('name').focus(); } };
  $('form').onsubmit = async e => {
    e.preventDefault();
    if (!photo || sending) return;
    sending = true;
    fail('');
    $('send').disabled = true;
    $('send').textContent = 'Sending';
    try {
      const body = new FormData();
      let ready;
      try { ready = await sendable(photo); } catch { throw new Error("Your phone can't open that photo. Try another one."); }
      body.append('file', ready);
      body.append('note', $('note').value);
      body.append('name', $('name').value);
      const data = await call('/party/photos', { method: 'POST', body });
      store('name', $('name').value);
      $('note').value = '';
      setPhoto(null);
      render(data);
      $('mine').scrollIntoView({ behavior: 'smooth', block: 'center' });
    } catch (error) {
      fail(error.message);
    }
    sending = false;
    $('send').textContent = 'Put it on the frame';
    $('send').disabled = !photo;
  };
}
refresh();
