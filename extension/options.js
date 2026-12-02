const $ = (id) => document.getElementById(id);
const msg = (key, ...subs) => chrome.i18n.getMessage(key, subs) || key;
document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = msg(el.dataset.i18n); });

// ---------- Sites that are switched on ----------
function renderSites(sites) {
  const ul = $('sites');
  ul.textContent = '';
  const hosts = Object.keys(sites || {}).filter((h) => sites[h]).sort();
  $('noSites').hidden = hosts.length > 0;
  for (const host of hosts) {
    const li = document.createElement('li');
    li.dataset.host = host;
    const name = document.createElement('span');
    name.className = 'host';
    name.textContent = sites[host] === 'sub' ? host + ' + *.' + host : host;
    const off = document.createElement('button');
    off.textContent = msg('optSwitchOff');
    // Removing the site from the list is all it takes: the background gives the access back.
    off.addEventListener('click', () => {
      chrome.storage.local.get({ sites: {} }, (d) => {
        delete d.sites[host];
        chrome.storage.local.set({ sites: d.sites });
      });
    });
    li.append(name, off);
    ul.appendChild(li);
  }
}

// ---------- My filters ----------
//   host##selector    this element IS an ad (shown)
//   host#@#selector   this element is NOT an ad (hidden)
//   ! text            comment
const HOST_RE = /^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$/;

// An entry is a selector string, or {s, n} with n = domains it must NOT apply to (the ~x.com part).
function toText(custom) {
  const lines = [];
  const line = (host, item, op) => {
    const sel = typeof item === 'string' ? item : item.s;
    const ex = typeof item === 'string' ? [] : (item.n || []).map((d) => '~' + d);
    const hosts = host === '*' ? ex : [host].concat(ex);
    lines.push(hosts.join(',') + op + sel);
  };
  for (const host of Object.keys(custom || {}).sort()) {
    for (const item of custom[host].ads || []) line(host, item, '##');
    for (const item of custom[host].notAds || []) line(host, item, '#@#');
  }
  return lines.join('\n') + (lines.length ? '\n' : '');
}

function validHost(h) {
  return HOST_RE.test(h) && !h.includes('..');
}

function parse(text) {
  const custom = {};
  const errors = [];
  text.split(/\r?\n/).forEach((raw, i) => {
    const line = raw.trim();
    if (!line || line.startsWith('!')) return;
    const m = /^([^#\s]*)(##|#@#)(.+)$/.exec(line);
    let pos = [];
    let neg = [];
    let ok = !!m;
    if (m && m[1]) {
      for (const part of m[1].toLowerCase().split(',')) {
        const isNeg = part.startsWith('~');
        let d = isNeg ? part.slice(1) : part;
        if (d === '*' && !isNeg) continue;           // "*##sel" = everywhere, same as "##sel"
        try { if (/[^\x00-\x7f]/.test(d)) d = new URL('http://' + d).hostname; } catch (e) {}   // 日本.jp -> xn--...
        if (!validHost(d)) { ok = false; break; }
        (isNeg ? neg : pos).push(d);
      }
    }
    // no positive host ("~x.com##sel" or "##sel") means everywhere, stored under "*"
    if (!ok) { errors.push(msg('optErrSyntax', String(i + 1))); return; }
    try { document.createDocumentFragment().querySelector(m[3]); }
    catch (e) { errors.push(msg('optErrSelector', String(i + 1))); return; }
    const item = neg.length ? { s: m[3], n: neg } : m[3];
    for (const host of pos.length ? pos : ['*']) {
      const entry = custom[host] || (custom[host] = { ads: [], notAds: [] });
      const list = m[2] === '##' ? entry.ads : entry.notAds;
      const key = JSON.stringify(item);
      if (!list.some((x) => JSON.stringify(x) === key)) list.push(item);
    }
  });
  return { custom, errors };
}

function setStatus(text, isError) {
  $('status').textContent = text;
  $('status').className = isError ? 'err' : '';
}

$('save').addEventListener('click', () => {
  const { custom, errors } = parse($('filters').value);
  if (errors.length) { setStatus(errors.join('\n') + '\n' + msg('optNothingSaved'), true); return; }
  chrome.storage.local.set({ custom }, () => {
    $('filters').value = toText(custom);
    setStatus(msg('optSaved'), false);
  });
});

$('export').addEventListener('click', () => {
  const blob = new Blob([$('filters').value], { type: 'text/plain' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'adshower-filters.txt';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});

// Import only fills the editor (nothing changes until you press Save, so you can look first).
$('import').addEventListener('change', () => {
  const file = $('import').files[0];
  if (!file) return;
  file.text().then((t) => {
    const have = new Set($('filters').value.split(/\r?\n/).map((l) => l.trim()));
    const add = t.split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !have.has(l));
    const cur = $('filters').value;
    $('filters').value = cur + (cur && !cur.endsWith('\n') ? '\n' : '') + add.join('\n') + (add.length ? '\n' : '');
    setStatus(msg('optImported', String(add.length)), false);
    $('import').value = '';
  });
});

chrome.storage.local.get({ sites: {}, custom: {} }, (d) => {
  renderSites(d.sites);
  $('filters').value = toText(d.custom);
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'local' && changes.sites) renderSites(changes.sites.newValue);
});
