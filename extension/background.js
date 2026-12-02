// AdShower background service worker.
//  - Registers the content scripts ONLY for sites that are switched on AND have been granted.
//  - Downloads EasyList, parses its cosmetic (##) rules, and stores them as an index.
//  - Shows the ad count as a badge on the toolbar icon.
//  - Injects the picker on demand.

const EASYLIST_SOURCES = [
  // the combined list (generic + site-specific rules) ...
  ['https://easylist.to/easylist/easylist.txt'],
  // ... or, if that fails, the two cosmetic parts directly
  [
    'https://raw.githubusercontent.com/easylist/easylist/master/easylist/easylist_general_hide.txt',
    'https://raw.githubusercontent.com/easylist/easylist/master/easylist/easylist_specific_hide.txt'
  ]
];
const FORMAT = 2;                      // bump when the stored index layout changes
const UPDATE_EVERY_MIN = 60 * 72;      // 3 days, unless the list says otherwise (! Expires)
const CHECK_EVERY_MIN = 60 * 12;       // how often we ask "is the list stale?" (cheap: usually no network)
const MIN_INTERVAL_MIN = 60 * 12;      // never poll the list more often than this, whatever it says
const MAX_INTERVAL_MIN = 60 * 24 * 14;
const RETRY_AFTER_MIN = 30;
const MIN_RULES = 500;                 // sanity check for downloads: fewer means "not the real list"
const IDS = { pre: 'adshower-pre', main: 'adshower-main', hook: 'adshower-hook' };

// ======================================================================
// EasyList parsing and indexing
//
// A cosmetic filter looks like   [domains]##selector   (hide)   or   [domains]#@#selector   (exception).
// Rules that need special ad-blocker engines (:has-text, :xpath, scriptlets ...) are skipped.
//
// Storage layout (all in chrome.storage.local):
//   el:generic     rules for every site, indexed by the id / class of their rightmost compound selector
//                  { ids: {id: [sel]}, classes: {cls: [sel]}, other: [sel], neg: [{s, n}], except: [sel] }
//   el:d:<domain>  rules for one domain (and its subdomains)   { h: [sel | {s, n}], x: [sel] }
//                  ("el:d:google.*" holds the entity rules written google.*##...)
//   el:meta        { version, updated, source, rules, domains }   (written last)
// A page only reads el:generic plus the el:d:* keys for its own host name, so a big list costs nothing
// on sites that have no rules of their own.
// ======================================================================
const UNSUPPORTED = /:-abp-|:has-text|:xpath|:matches-|:style\(|:remove\(|:upward|:contains\(|:nth-ancestor|:watch-attr|:min-text|:-js\(|:others/i;

// Split on a separator that is not inside (), [] or quotes.
function splitTop(s, sep) {
  const out = [];
  let depth = 0, quote = '', start = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (quote) { if (c === '\\') i++; else if (c === quote) quote = ''; continue; }
    if (c === '\\') { i++; continue; }
    if (c === '"' || c === "'") quote = c;
    else if (c === '(' || c === '[') depth++;
    else if (c === ')' || c === ']') depth = Math.max(0, depth - 1);
    else if (c === sep && depth === 0) { out.push(s.slice(start, i)); start = i + 1; }
  }
  out.push(s.slice(start));
  return out;
}

// The part of a selector after its last combinator: the compound the matched element itself must satisfy.
function rightmostCompound(sel) {
  let depth = 0, quote = '', start = 0;
  for (let i = 0; i < sel.length; i++) {
    const c = sel[i];
    if (quote) { if (c === '\\') i++; else if (c === quote) quote = ''; continue; }
    if (c === '\\') { i++; continue; }
    if (c === '"' || c === "'") quote = c;
    else if (c === '(' || c === '[') depth++;
    else if (c === ')' || c === ']') depth = Math.max(0, depth - 1);
    else if (depth === 0 && (c === ' ' || c === '>' || c === '+' || c === '~')) start = i + 1;
  }
  return sel.slice(start);
}

// ["i", id] or ["c", class] if the element must have that id/class; null if we can't tell.
function indexKey(sel) {
  const comp = rightmostCompound(sel);
  if (!comp || comp.includes('\\')) return null;
  let bare = '', dB = 0, dP = 0;
  for (const c of comp) {          // drop [...] and (...) groups: :not(.x) must not index under "x"
    if (c === '[') { dB++; continue; }
    if (c === ']') { if (dB) dB--; continue; }
    if (c === '(') { dP++; continue; }
    if (c === ')') { if (dP) dP--; continue; }
    if (!dB && !dP) bare += c;
  }
  if (dB || dP) return null;       // unbalanced: don't risk a wrong key
  const id = /#([A-Za-z0-9_-]+)/.exec(bare);
  if (id) return ['i', id[1].toLowerCase()];
  const cls = /\.([A-Za-z0-9_-]+)/.exec(bare);
  if (cls) return ['c', cls[1].toLowerCase()];
  return null;
}

function parseEasylist(text) {
  const generic = { ids: {}, classes: {}, other: [], neg: [], except: [] };
  const domains = {};
  const dom = (d) => (domains[d] || (domains[d] = { h: [], x: [] }));
  let rules = 0;
  const own = (o, k) => (Object.prototype.hasOwnProperty.call(o, k) ? o[k] : (o[k] = []));
  for (let line of text.split('\n')) {
    line = line.trim();
    if (!line || line[0] === '!' || line[0] === '[') continue;
    const m = /^([^#]*)(#@#|##)(.+)$/.exec(line);       // #?# (procedural), #$# (css injection) etc. do not match
    if (!m) continue;
    const [, domPart, op, body] = m;
    if (body.startsWith('+js') || body.length > 250 || UNSUPPORTED.test(body)) continue;

    const pos = [], neg = [];
    if (domPart) {
      let bad = false;
      for (let d of domPart.split(',')) {
        d = d.trim().toLowerCase();
        if (!d) continue;
        const isNeg = d[0] === '~';
        if (isNeg) d = d.slice(1);
        // "example.*" is an entity rule (every top-level domain). Negated entities are rare: skip those rules.
        const isEntity = /^[a-z0-9-]+(\.[a-z0-9-]+)*\.\*$/.test(d);
        if (isEntity && isNeg) { bad = true; break; }
        if (!isEntity && !/^[a-z0-9.-]+$/.test(d)) { bad = true; break; }   // regex, path ...
        (isNeg ? neg : pos).push(d);
      }
      if (bad) continue;
    }
    const sels = splitTop(body, ',').map((s) => s.trim()).filter(Boolean);

    if (op === '#@#') {                                   // exception: "do NOT hide this selector here"
      for (const sel of sels) {
        if (!pos.length) generic.except.push(sel);
        else for (const d of pos) dom(d).x.push(sel);
      }
      continue;
    }
    rules++;
    for (const sel of sels) {
      if (pos.length) {
        for (const d of pos) dom(d).h.push(neg.length ? { s: sel, n: neg } : sel);
      } else if (neg.length) {
        generic.neg.push({ s: sel, n: neg });             // every site except the listed ones
      } else {
        const key = indexKey(sel);
        if (!key) generic.other.push(sel);
        else own(key[0] === 'i' ? generic.ids : generic.classes, key[1]).push(sel);
      }
    }
  }
  return { generic, domains, rules };
}

// "! Expires: 4 days (update frequency)" -> minutes (clamped), or null.
function parseExpires(text) {
  const m = /^!\s*Expires:\s*(\d+)\s*(day|hour)s?/im.exec(text.slice(0, 2000));
  if (!m) return null;
  const min = Number(m[1]) * (m[2].toLowerCase() === 'day' ? 24 * 60 : 60);
  return Math.min(MAX_INTERVAL_MIN, Math.max(MIN_INTERVAL_MIN, min));
}

// Parse a list and store the index. Resolves to {ok, rules, domains}.
async function installEasylist(text, source, minRules, etag) {
  const { generic, domains, rules } = parseEasylist(text);
  if (rules < (minRules || 1)) return { ok: false };
  const items = { 'el:generic': generic };
  for (const [d, v] of Object.entries(domains)) items['el:d:' + d] = v;

  // Remove keys of the previous list (and of the old v1 layout) that are gone now.
  const old = Object.keys(await chrome.storage.local.get(null));
  const stale = old.filter((k) => (k.startsWith('el:d:') && !(k in items)) || k === 'easylist');
  if (stale.length) await chrome.storage.local.remove(stale);

  await chrome.storage.local.set(items);
  await chrome.storage.local.set({
    'el:meta': { version: FORMAT, updated: Date.now(), source: source || '', rules, domains: Object.keys(domains).length,
                 etag: etag || '', expiresMin: parseExpires(text) }
  });
  return { ok: true, rules, domains: Object.keys(domains).length };
}

async function updateEasylist() {
  const { 'el:meta': meta } = await chrome.storage.local.get('el:meta');
  for (const urls of EASYLIST_SOURCES) {
    try {
      let text = '';
      let etag = '';
      for (const url of urls) {
        // Single-file source: ask "has it changed?" so an unchanged list costs a tiny 304, not ~1.5 MB.
        const headers = {};
        if (urls.length === 1 && meta && meta.version === FORMAT && meta.etag && meta.source === url) headers['If-None-Match'] = meta.etag;
        const res = await fetch(url, { cache: 'no-store', headers });
        if (res.status === 304) {
          await chrome.storage.local.set({ 'el:meta': Object.assign({}, meta, { updated: Date.now() }) });
          await chrome.alarms.clear('easylist-retry');
          return { ok: true, notModified: true, rules: meta.rules, domains: meta.domains };
        }
        if (!res.ok) throw new Error('HTTP ' + res.status);
        if (urls.length === 1) etag = res.headers.get('ETag') || '';
        text += (await res.text()) + '\n';
      }
      const r = await installEasylist(text, urls[0], MIN_RULES, etag);
      if (r.ok) {
        await chrome.alarms.clear('easylist-retry');
        return r;
      }
    } catch (e) {
      // try the next source
    }
  }
  // Every source failed (offline?): try again soon instead of waiting days.
  chrome.alarms.create('easylist-retry', { delayInMinutes: RETRY_AFTER_MIN });
  return { ok: false };
}

// A periodic alarm asks "is the list stale?" twice a day; that is a storage read, not a download.
// (Create it only if it doesn't exist or has an old period: re-creating it on every browser start
// would push the next fire time back each time, so it might never fire.)
async function ensureAlarm() {
  const existing = await chrome.alarms.get('easylist');
  if (!existing || existing.periodInMinutes !== CHECK_EVERY_MIN) {
    chrome.alarms.create('easylist', { delayInMinutes: CHECK_EVERY_MIN, periodInMinutes: CHECK_EVERY_MIN });
  }
}

async function updateIfStale() {
  const { 'el:meta': meta } = await chrome.storage.local.get('el:meta');
  const interval = ((meta && meta.expiresMin) || UPDATE_EVERY_MIN) * 60 * 1000;
  if (!meta || meta.version !== FORMAT || Date.now() - meta.updated > interval) updateEasylist();
}

// ======================================================================
// Per-site script registration
// ======================================================================
function validHost(h) {
  return /^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$/i.test(h) || /^\[[0-9a-f:]+\]$/i.test(h);
}

// sites[host] is true (this exact host) or 'sub' (this host AND all its subdomains).
function originsFor(host, sub) {
  const o = ['http://' + host + '/*', 'https://' + host + '/*'];
  if (sub) o.push('http://*.' + host + '/*', 'https://*.' + host + '/*');
  return o;
}
function wildOrigins(host) { return ['http://*.' + host + '/*', 'https://*.' + host + '/*']; }

async function granted(host, sub) {
  // Explicit http:// + https:// (a '*://' pattern is not recognised as covered by those two grants)
  try { return await chrome.permissions.contains({ origins: originsFor(host, sub) }); } catch (e) { return false; }
}

// Several things can ask for a sync at once (a storage change AND a permission change). Runs are
// chained, and requests that arrive while one is running are merged into ONE more run that starts
// afterwards, so the last run always reads the newest state. (Overlapping runs used to let a stale
// one finish last and register an old list of sites.)
let syncChain = Promise.resolve();
let syncQueued = null;
function syncRegistrations() {
  if (syncQueued) return syncQueued;
  const run = syncChain.then(() => { syncQueued = null; return doSync(); }, () => { syncQueued = null; return doSync(); });
  syncQueued = run;
  syncChain = run.catch(() => {});
  // `run` is "queued" only until it starts; a request arriving while it RUNS must schedule another.
  return run;
}

async function doSync() {
  const { sites = {} } = await chrome.storage.local.get('sites');
  const hosts = [];
  for (const h of Object.keys(sites)) {
    if (sites[h] && validHost(h) && await granted(h, sites[h] === 'sub')) hosts.push(h);   // never register what we may not touch
  }
  try { await chrome.scripting.unregisterContentScripts({ ids: Object.values(IDS) }); } catch (e) {}
  if (!hosts.length) return;
  const matches = [];
  for (const h of hosts) {
    matches.push('*://' + h + '/*');
    if (sites[h] === 'sub') matches.push('*://*.' + h + '/*');
  }
  try {
    await chrome.scripting.registerContentScripts([
      { id: IDS.pre, matches, css: ['pre.css'], runAt: 'document_start', persistAcrossSessions: true },
      { id: IDS.main, matches, js: ['selectors.js', 'content.js'], runAt: 'document_start', persistAcrossSessions: true },
      { id: IDS.hook, matches, js: ['shadow-hook.js'], runAt: 'document_start', world: 'MAIN', persistAcrossSessions: true }
    ]);
  } catch (e) {
    console.warn('AdShower: could not register scripts', e);
  }
}

// Registered scripts only affect pages loaded from now on, so also start the
// content script in tabs that are already open on a site that was just switched on.
// `sites` maps host -> true | 'sub'; `wildOnly` skips the host itself (it was already running there).
async function injectOpenTabs(hosts, sites = {}, wildOnly = false) {
  for (const host of hosts) {
    const sub = sites[host] === 'sub';
    if (!validHost(host) || !(await granted(host, sub))) continue;
    const urls = wildOnly ? [] : ['*://' + host + '/*'];
    if (sub) urls.push('*://*.' + host + '/*');
    let tabs = [];
    try { tabs = await chrome.tabs.query({ url: urls }); } catch (e) { continue; }
    for (const tab of tabs) {
      try {
        await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['selectors.js', 'content.js'] });
        await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['shadow-hook.js'], world: 'MAIN' });
      } catch (e) { /* restricted page or discarded tab */ }
    }
  }
}

// ======================================================================
// Events
// ======================================================================
chrome.runtime.onInstalled.addListener(async () => {
  await ensureAlarm();
  updateIfStale();
  syncRegistrations();
});

chrome.runtime.onStartup.addListener(async () => {
  await ensureAlarm();
  updateIfStale();
  syncRegistrations();
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === 'easylist') updateIfStale();
  else if (alarm.name === 'easylist-retry') updateEasylist();
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== 'local' || !changes.sites) return;
  const before = changes.sites.oldValue || {};
  const after = changes.sites.newValue || {};
  const newlyOn = Object.keys(after).filter((h) => after[h] && !before[h]);
  const newlyOff = Object.keys(before).filter((h) => before[h] && !after[h]);
  const widened = Object.keys(after).filter((h) => after[h] === 'sub' && before[h] === true);
  const narrowed = Object.keys(after).filter((h) => after[h] === true && before[h] === 'sub');
  syncRegistrations().then(() => {
    if (newlyOn.length) injectOpenTabs(newlyOn, after);
    if (widened.length) injectOpenTabs(widened, after, true);
  });
  // Give the access back when a site is switched off: the permission list should only ever contain
  // sites that are ON. (Removing it also unregisters the scripts, via permissions.onRemoved.)
  for (const h of newlyOff) revokeSite(h);
  for (const h of narrowed) revokeSite(h, true);
});

async function revokeSite(host, wildOnly) {
  if (!validHost(host)) return;
  // Chrome may drop every pattern INSIDE a removed '*.host' pattern, which would silently switch off a
  // separate ON site such as www.host. So when another ON site sits under this host, the wildcard grant
  // stays (harmless extra access, visible at chrome://extensions) and only the host's own access is removed.
  const { sites = {} } = await chrome.storage.local.get('sites');
  const nested = Object.keys(sites).some((k) => sites[k] && k.endsWith('.' + host));
  let origins = wildOnly ? wildOrigins(host) : originsFor(host, true);
  if (nested) origins = wildOnly ? [] : originsFor(host, false);
  if (!origins.length) return;
  try { await chrome.permissions.remove({ origins }); }
  catch (e) { /* not removable (e.g. granted another way): harmless, the site is off anyway */ }
}

// The user granted (or revoked) site access, possibly after the popup that asked for it was gone.
// Switching on saves the intent first, so a late grant has to finish the job: register the scripts
// and start AdShower in the tabs that are already open.
async function onPermissionsAdded() {
  await syncRegistrations();
  const { sites = {} } = await chrome.storage.local.get('sites');
  await injectOpenTabs(Object.keys(sites).filter((h) => sites[h]), sites);
}
// Access was taken away (for example at chrome://extensions). Forget those sites, so the popup and the
// ON list agree with what the browser allows. Our own revokeSite() also lands here; that site is
// already off, so nothing changes.
async function onPermissionsRemoved(removed) {
  const apex = new Set();   // hosts that lost their own access
  const wild = new Set();   // hosts that lost their '*.host' access
  for (const o of (removed && removed.origins) || []) {
    const m = /^(?:https?|\*):\/\/(\*\.)?([^/]+)\//.exec(o);
    if (m && validHost(m[2])) (m[1] ? wild : apex).add(m[2]);
  }
  if (apex.size || wild.size) {
    const { sites = {} } = await chrome.storage.local.get('sites');
    let changed = false;
    for (const h of apex) if (h in sites) { delete sites[h]; changed = true; }
    // Only the subdomain access is gone: the site itself still works, so keep it on, without subdomains.
    for (const h of wild) if (sites[h] === 'sub') { sites[h] = true; changed = true; }
    if (changed) await chrome.storage.local.set({ sites });
  }
  await syncRegistrations();
}
chrome.permissions.onRemoved.addListener((removed) => onPermissionsRemoved(removed));
chrome.permissions.onAdded.addListener(() => onPermissionsAdded());

// Our own pages (popup) have an extension URL. A web page's content script has the web page's URL,
// and the popup may only be a toolbar bubble (no tab) or, in tests, an ordinary tab.
function fromExtensionPage(sender) {
  return sender.id === chrome.runtime.id && !!sender.url && sender.url.startsWith(chrome.runtime.getURL(''));
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (sender.id !== chrome.runtime.id) return;           // only our own extension
  if (msg.type === 'count') {
    if (!sender.tab) return;                              // badge updates come from content scripts
    const tabId = sender.tab.id;
    if (msg.n < 0) {
      chrome.action.setBadgeText({ tabId, text: '' });
    } else {
      chrome.action.setBadgeBackgroundColor({ tabId, color: '#d93025' });
      chrome.action.setBadgeText({ tabId, text: String(msg.n) });
    }
  } else if (msg.type === 'updateEasylist') {
    if (!fromExtensionPage(sender)) return;               // popup only, never a web page's content script
    updateEasylist().then(sendResponse);
    return true;                                          // keep the channel open for the async reply
  } else if (msg.type === 'startPicker') {
    if (!fromExtensionPage(sender)) return;               // popup only
    (async () => {
      try {
        await chrome.scripting.executeScript({ target: { tabId: msg.tabId }, files: ['selectors.js', 'content.js'] });
        await chrome.tabs.sendMessage(msg.tabId, { type: 'pick', mode: msg.mode });
        sendResponse({ ok: true });
      } catch (e) {
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }
});
