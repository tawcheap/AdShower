// AdShower content script.
// Only ever injected on sites that are switched ON (or briefly, for the picker).
//
//  1. Find ads: built-in list + your picks + EasyList (indexed) + heuristics, incl. shadow DOM.
//  2. Tag each ad data-adshower="ad" and its ancestors data-adshower="path".
//  3. CSS hides everything untagged. In gallery mode "path" boxes become display:contents
//     so ads flow into one wrapping row WITHOUT being moved (moving iframes reloads them).
//
// All scanning is time-sliced and incremental (only added nodes and changed elements are
// rescanned), so it never freezes the page.

(() => {
  if (window.__adshowerLoaded) return;   // injected twice (picker, re-toggle): reuse the first copy
  window.__adshowerLoaded = true;

  const HOST = location.hostname;
  const ROOT = document.documentElement;
  const ATTR = 'data-adshower';      // "ad" | "path"
  const TXT = 'data-adshower-t';     // path element that holds loose text
  const FIT = 'data-adshower-fit';   // image/video wider than the window: keep proportions while it shrinks
  const MEAS = 'data-adshower-m';    // set for a moment while measuring the natural width
  const SKIP_HARD = new Set(['HTML', 'HEAD', 'BODY', 'SCRIPT', 'STYLE', 'LINK', 'META', 'NOSCRIPT']);
  const SKIP_TAGS = new Set([...SKIP_HARD, 'MAIN', 'NAV', 'HEADER', 'FOOTER']);
  const GENERIC_ID = /^(app|root|__next|__nuxt|content|page|wrapper|container|site|layout|viewport|outer|inner|main)$/i;
  const CHUNK = 50;                  // selectors per querySelectorAll (small = finer time slices)
  const i18n = (key) => chrome.i18n.getMessage(key) || key;

  // ---------- State ----------
  let enabled = false;
  let gallery = false;
  let generation = 0;                // bumped on teardown; cancels in-flight async work
  let bootToken = 0;                 // bumped on every storage re-read; cancels stale enable()
  let prio = null;                   // chunk set: weak built-in guesses (class names); still sanity-checked
  let trusted = null;                // chunk set: ad-network markup (AD_STRONG); skips size/content guesses, but never a page wrapper
  let ruleSrc = { weak: [], strong: [], site: [], mine: [] };   // plain selector lists, kept so we can say WHY something is shown
  let siteRules = null;              // chunk set: EasyList rules written for THIS site; fully trusted
  let userAdSel = '';                // your picks: trusted, they skip the "does it look like an ad" checks
  let userNotSel = '';               // your "this isn't an ad" picks
  let genIndex = null;               // generic EasyList index { ids: Map, classes: Map }
  let otherRules = [];               // generic rules that can't be indexed by id/class, compiled to what they REQUIRE
  let otherNames = new Set();        // attribute names those rules look at
  let exceptSet = new Set();         // EasyList exceptions (#@#) that apply to this host
  let adSet = new WeakSet();
  let pathSet = new WeakSet();
  const shadowStyles = new Map();    // ShadowRoot -> { sheet | style }
  const observers = new Map();       // root -> MutationObserver
  const pendingTrees = new Set();
  const pendingClass = new Set();     // elements whose class/id changed (rescanned a few per flush, never page-wide)
  let classSeen = new WeakMap();      // element -> class/id states we already scanned (toggling back and forth is free)
  const CLASS_PER_FLUSH = 25;
  const pendingSelf = new Set();
  const queue = [];
  let running = false;
  let sliceStart = 0;
  let flushTimer = null;
  let lastCount = -1;
  let settled = false;               // page finished loading: "no ads" message allowed
  let sizeDependent = false;         // some decision depended on CSS sizes: re-check once styles settle
  let lastElementCount = 0;
  let docStyle = null;

  // ---------- CSS ----------
  const DOC_CSS = `
html.adshower-on body { visibility: hidden !important; }
html.adshower-on body *:not([${ATTR}]):not([${ATTR}="ad"] *):not(.adshower-ui):not(.adshower-ui *) { display: none !important; }
html.adshower-on [${ATTR}="path"] { visibility: hidden !important; background: none !important; border-color: transparent !important; box-shadow: none !important; }
html.adshower-on [${ATTR}="path"]::before, html.adshower-on [${ATTR}="path"]::after { content: none !important; display: none !important; }
html.adshower-on [${TXT}] { font-size: 0 !important; line-height: 0 !important; }
html.adshower-on [${TXT}] [${ATTR}="ad"] { font-size: 16px !important; line-height: 1.3 !important; }
html.adshower-on [${ATTR}="ad"], html.adshower-on [${ATTR}="ad"] * { visibility: visible !important; }
html.adshower-on [${ATTR}="ad"] { max-width: 100% !important; }
html.adshower-on [${ATTR}="ad"] :is(iframe, img, video, canvas, svg, object, embed, ins, table) { max-width: 100% !important; box-sizing: border-box !important; }
html.adshower-on [${FIT}][${FIT}][${FIT}] { height: auto !important; }
html.adshower-on [${MEAS}][${MEAS}][${MEAS}] { max-width: none !important; }
html.adshower-on [${ATTR}="path"] { max-width: 100% !important; min-width: 0 !important; box-sizing: border-box !important; }
html.adshower-on { overflow-x: hidden !important; }
.adshower-ui { display: none; }
html.adshower-on .adshower-ui { visibility: visible !important; }
html.adshower-on.adshower-empty #adshower-msg { display: block !important; font: 20px sans-serif; text-align: center; padding: 80px 20px; color: #555; }
html.adshower-on.adshower-gallery body { display: flex !important; flex-wrap: wrap; padding: 8px !important; margin: 0 !important; box-sizing: border-box !important; align-items: flex-start; align-content: flex-start; justify-content: center; background: #f2f2f2 !important; height: auto !important; min-height: 100vh; overflow: auto !important; }
html.adshower-on.adshower-gallery [${ATTR}="path"] { display: contents !important; }
html.adshower-on.adshower-gallery [${ATTR}="ad"] { position: static !important; float: none !important; transform: none !important; margin: 8px !important; flex: 0 0 auto; max-width: calc(100% - 24px) !important; }
html.adshower-on.adshower-gallery #adshower-msg { flex: 1 1 100%; }
`;

  function shadowCss() {
    return `
*:not([${ATTR}]):not([${ATTR}="ad"] *):not(slot):not(style) { display: none !important; }
[${ATTR}="path"] { visibility: hidden !important; background: none !important; border-color: transparent !important; box-shadow: none !important; ${gallery ? 'display: contents !important;' : ''} }
[${ATTR}="path"]::before, [${ATTR}="path"]::after { content: none !important; display: none !important; }
[${TXT}] { font-size: 0 !important; line-height: 0 !important; }
[${TXT}] [${ATTR}="ad"] { font-size: 16px !important; line-height: 1.3 !important; }
[${ATTR}="ad"], [${ATTR}="ad"] * { visibility: visible !important; }
[${ATTR}="ad"] { max-width: 100% !important; }
[${ATTR}="ad"] :is(iframe, img, video, canvas, svg, object, embed, ins, table) { max-width: 100% !important; box-sizing: border-box !important; }
[${FIT}][${FIT}][${FIT}] { height: auto !important; }
[${MEAS}][${MEAS}][${MEAS}] { max-width: none !important; }
[${ATTR}="path"] { max-width: 100% !important; min-width: 0 !important; box-sizing: border-box !important; }
${gallery ? `[${ATTR}="ad"] { position: static !important; float: none !important; transform: none !important; margin: 8px !important; flex: 0 0 auto; max-width: calc(100% - 24px) !important; }` : ''}
`;
  }

  // ---------- Small helpers ----------
  const frag = document.createDocumentFragment();
  function validSelector(s) {
    try { frag.querySelector(s); return true; } catch (e) { return false; }
  }

  function parentOf(n) {
    if (n.parentElement) return n.parentElement;
    const p = n.parentNode;
    return p && p.host ? p.host : null;    // crossing a shadow boundary
  }

  function getShadow(el) {
    try {
      if (chrome.dom && chrome.dom.openOrClosedShadowRoot) return chrome.dom.openOrClosedShadowRoot(el) || null;
    } catch (e) {}
    return el.shadowRoot || null;
  }

  function isUI(n) {
    return n.nodeType === 1 && (n.classList.contains('adshower-ui') || n.id === 'adshower-style');
  }

  function insideAd(el) {
    let p = parentOf(el);
    while (p) {
      if (p.getAttribute && p.getAttribute(ATTR) === 'ad') return true;
      p = parentOf(p);
    }
    return false;
  }

  function isExcluded(el) {
    if (!userNotSel) return false;
    try { return el.matches(userNotSel) || !!el.closest(userNotSel); } catch (e) { return false; }
  }

  function hasDirectText(el) {
    for (const n of el.childNodes) if (n.nodeType === 3 && n.nodeValue.trim()) return true;
    return false;
  }

  // Cheap structural checks (no layout): can this element possibly be an ad unit?
  function isCandidate(el) {
    if (!el || el.nodeType !== 1) return false;
    if (SKIP_TAGS.has(el.tagName) || isUI(el)) return false;
    if (el.id && GENERIC_ID.test(el.id)) return false;
    const role = el.getAttribute('role');
    if (role === 'main' || role === 'navigation' || role === 'banner' || role === 'contentinfo') return false;
    return true;
  }

  const LEAF = 'iframe,ins,img,video,picture,svg,a,object,embed';
  let bodyTextLen = -1;              // cached per commit
  // Content checks: an ad unit does not contain the page's own headline, nav or pile of text.
  function passContent(el) {
    if (!isCandidate(el)) return false;
    if (el.matches(LEAF)) return true;
    const len = (el.textContent || '').length;
    if (len > 600) return false;
    if (el.querySelector('h1,nav,main,[role="main"],[role="navigation"],[role="banner"]')) return false;
    if (el.querySelectorAll('p').length > 3 || el.querySelectorAll('h2,h3').length > 2) return false;
    if (el.querySelectorAll('a').length > 15) return false;
    // "Wrapper" test for small pages: a candidate that holds most of everything the page says
    if (bodyTextLen < 0) bodyTextLen = (document.body ? document.body.textContent.length : 0);
    if (bodyTextLen > 200 && len > 0.6 * bodyTextLen) return false;
    return true;
  }

  // For ad-network markup (AD_STRONG). A class like "taboola-enabled" or an id like "outbrain-page" can
  // sit on a wrapper that holds the whole page, so a trusted match still must not contain the page's
  // structure or most of its text. (Link and text counts are NOT checked: native widgets are link-heavy.)
  function wrapsPage(el) {
    if (el.matches(LEAF)) return false;
    if (el.querySelector('h1,nav,main,article,header,footer,[role="main"],[role="navigation"],[role="banner"]')) return true;
    if (el.querySelectorAll('p').length > 6 || el.querySelectorAll('h2,h3').length > 2) return true;
    const len = (el.textContent || '').length;
    // Prose is not a widget: a native-ad widget's text is almost all inside links (headlines).
    if (len > 300) {
      let linkText = 0;
      el.querySelectorAll('a').forEach((a) => { linkText += (a.textContent || '').length; });
      if (linkText < 0.4 * len) return true;
    }
    if (bodyTextLen < 0) bodyTextLen = (document.body ? document.body.textContent.length : 0);
    return bodyTextLen > 1000 && len > 0.6 * bodyTextLen;        // (on a small page "most of the text" means nothing)
  }

  // ---------- Tagging ----------
  function markAd(el, force) {
    if (force ? (!el || el.nodeType !== 1 || SKIP_HARD.has(el.tagName) || isUI(el)) : !isCandidate(el)) return;
    if (isExcluded(el) || insideAd(el)) return;
    el.setAttribute(ATTR, 'ad');
    adSet.add(el);
    pathSet.delete(el);
    // Anything inside an ad is already covered; drop redundant inner tags.
    el.querySelectorAll('[' + ATTR + '],[' + TXT + ']').forEach((d) => {
      adSet.delete(d);
      pathSet.delete(d);
      d.removeAttribute(ATTR);
      d.removeAttribute(TXT);
    });
    let p = parentOf(el);
    while (p && p !== document.body && p !== ROOT) {
      if (!p.hasAttribute(ATTR)) {
        p.setAttribute(ATTR, 'path');
        pathSet.add(p);
        if (hasDirectText(p)) p.setAttribute(TXT, '');
      }
      p = parentOf(p);
    }
  }

  // ---------- Measuring ----------
  // Untagged elements are display:none, so their size reads as 0x0. To measure a few
  // candidates we tag ONLY them and their ancestors for a moment (so just that path is laid
  // out, not the whole page), read the sizes, and untag again. All of it happens inside one
  // task, so the browser never paints the in-between state.
  function probe(els) {
    const added = [];
    const out = new Map();
    try {
      for (const el of els) {
        if (!el.hasAttribute(ATTR)) { el.setAttribute(ATTR, 'ad'); added.push(el); }
        let p = parentOf(el);
        while (p && p !== document.body && p !== ROOT) {
          if (!p.hasAttribute(ATTR)) { p.setAttribute(ATTR, 'path'); added.push(p); }
          p = parentOf(p);
        }
      }
      for (const el of els) {
        const r = el.getBoundingClientRect();
        out.set(el, { w: r.width, h: r.height });
      }
    } finally {
      for (const e of added) e.removeAttribute(ATTR);
    }
    return out;
  }

  function tooBig(s) {
    const vw = window.innerWidth || 1;
    const vh = window.innerHeight || 1;
    return (s.w * s.h > 0.6 * vw * vh && s.w > 0.8 * vw) || s.h > 2.5 * vh;
  }

  // ---------- Detection ----------
  const IAB = new Set(['300x250', '728x90', '160x600', '300x600', '320x50', '320x100', '970x90', '970x250', '468x60', '336x280', '250x250', '120x600', '300x50', '980x120']);
  const SAFE_EMBED = /youtube|vimeo|spotify|google\.com\/maps|twitter|facebook|disqus|recaptcha|captcha|soundcloud|player|codepen|github/i;
  const LABEL = /^(ad|ads|advertisement|sponsored|sponsored content|promoted|promoted content|paid content|paid partnership|publicité|anzeige|publicidad|विज्ञापन|বিজ্ঞাপন)$/i;
  const MEDIA = 'img,iframe,video,picture,svg,canvas,a[href],button,[style*="background"]';

  function all(root, sel, selfOnly) {
    const out = [];
    if (root.nodeType === 1 && root.matches(sel)) out.push(root);
    if (!selfOnly && root.querySelectorAll) root.querySelectorAll(sel).forEach((e) => out.push(e));
    return out;
  }

  // From a "Sponsored" label, climb to the card that holds the creative: the first
  // <article>/<li>/..., or the first ancestor that holds more than the label (an image, a
  // link, or just a short text creative).
  function cardFor(label) {
    const labelLen = (label.textContent || '').length;
    let node = label;
    for (let i = 0; i < 6; i++) {
      const p = parentOf(node);
      if (!p || SKIP_TAGS.has(p.tagName)) return null;
      if (p.querySelector('h1,nav,main,[role="main"],[role="navigation"]')) return null;
      if (p.matches('article,li,aside,[role="article"],[role="listitem"]')) return p;
      const len = (p.textContent || '').length;
      if (len > labelLen + 20 && (p.querySelector(MEDIA) || len <= 600)) return p;
      node = p;
    }
    return null;
  }

  function collectHeuristics(root, found, sizeTest, selfOnly) {
    // Iframes / <ins> with standard IAB ad sizes (attribute sizes now, CSS sizes measured later)
    for (const el of all(root, 'iframe, ins', selfOnly)) {
      if (SAFE_EMBED.test(el.getAttribute('src') || '')) continue;
      const wa = el.getAttribute('width') || '';
      const ha = el.getAttribute('height') || '';
      const w = parseInt(wa, 10);
      const h = parseInt(ha, 10);
      if (w && h && !/%/.test(wa + ha)) {
        if (IAB.has(w + 'x' + h)) found.add(el);
      } else {
        sizeTest.add(el);
      }
    }
    // Tiny "Advertisement" / "Sponsored" labels: the card around the label is the ad.
    for (const el of all(root, 'span, div, p, small, b, i, strong, em, label, h6', selfOnly)) {
      if (el.childElementCount) continue;
      const text = (el.textContent || '').trim();
      if (!text || text.length > 25 || !LABEL.test(text)) continue;
      if (el.closest('nav, footer, [role="navigation"], [role="contentinfo"]')) continue;
      const card = cardFor(el);
      if (card) found.add(card);
    }
  }

  // ---------- Time-sliced scanning ----------
  // Yield to the browser so input and rendering can run between slices.
  function yieldNow() {
    if (globalThis.scheduler && typeof scheduler.yield === 'function') return scheduler.yield();
    return new Promise((resolve) => {
      const ch = new MessageChannel();
      ch.port1.onmessage = () => resolve();
      ch.port2.postMessage(0);
    });
  }
  async function slice(gen) {
    if (performance.now() - sliceStart > 8) {
      await yieldNow();
      sliceStart = performance.now();
    }
    return enabled && gen === generation;
  }

  // A "chunk set" is a long selector list cut into querySelectorAll-sized pieces. A selector Chrome
  // rejects would make its whole piece throw, so on a throw we clean just that piece (once).
  function makeChunkSet(list) {
    const lists = [];
    for (let i = 0; i < list.length; i += CHUNK) lists.push(list.slice(i, i + CHUNK));
    return { lists, joined: lists.map((l) => l.join(',')), fixed: lists.map(() => false) };
  }
  function csFix(cs, i) {
    cs.lists[i] = cs.lists[i].filter(validSelector);
    cs.joined[i] = cs.lists[i].join(',');
    cs.fixed[i] = true;
  }
  function csQuery(cs, i, root, out) {
    if (!cs.joined[i]) return;
    try {
      root.querySelectorAll(cs.joined[i]).forEach((e) => out.add(e));
    } catch (e) {
      if (!cs.fixed[i]) { csFix(cs, i); csQuery(cs, i, root, out); }
    }
  }
  function csMatch(cs, i, el) {
    if (!cs.joined[i]) return false;
    try {
      return el.matches(cs.joined[i]);
    } catch (e) {
      if (!cs.fixed[i]) { csFix(cs, i); return csMatch(cs, i, el); }
      return false;
    }
  }

  // ---------- Rules that cannot be indexed by id/class ----------
  // Each such rule is reduced to facts the page must contain for the rule to be able to match at all:
  // the tag, the id, the classes, the attribute names, and (for [attr=...], ^=, $=, *=, ~=, |=) a
  // substring of the attribute value. These are NECESSARY conditions (never wrongly skip a rule that
  // could match), so a scan only runs the rules the page can possibly satisfy. Rules we cannot reduce
  // (pseudo-classes with arguments, escapes, ...) always run.
  function lastCompound(sel) {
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
  // [name], [name op value], optional case flag. Quoted values may be followed directly by the flag
  // ("x"i); an unquoted value must not contain quotes (otherwise `"x"i` is swallowed as the value).
  const ATTR_RE = /\[\s*([^\s~|^$*="'\]]+)\s*(?:([~|^$*]?)=\s*(?:"([^"]*)"|'([^']*)'|([^\s\]"']+))(?:\s*[iIsS])?)?\s*\]/g;
  function compileRule(sel) {
    const rule = { s: sel, tag: '', id: '', cls: [], attrs: [] };
    const comp = lastCompound(sel);
    if (!comp || comp.includes('(') || comp.includes('\\') || comp.includes('::')) return rule;
    let bare = comp.replace(ATTR_RE, (m, name, op, v1, v2, v3) => {
      const v = (v1 !== undefined ? v1 : v2 !== undefined ? v2 : v3);
      rule.attrs.push({ n: name.toLowerCase(), v: v ? v.toLowerCase() : '' });
      return '';
    });
    if (bare.includes('[') || bare.includes(']')) return { s: sel, tag: '', id: '', cls: [], attrs: [] };   // odd syntax: always run
    const tag = /^([a-zA-Z][\w-]*)/.exec(bare);
    if (tag) rule.tag = tag[1].toLowerCase();
    const id = /#([\w-]+)/.exec(bare);
    if (id) rule.id = id[1].toLowerCase();
    for (const m of bare.matchAll(/\.([\w-]+)/g)) rule.cls.push(m[1].toLowerCase());
    return rule;
  }

  function newSurvey() { return { tags: new Set(), attrs: new Set(), vals: new Map(), capped: new Set() }; }
  function surveyEl(el, S) {
    S.tags.add(el.localName.toLowerCase());
    const at = el.attributes;
    for (let k = 0; k < at.length; k++) {
      const a = at[k];
      // SVG keeps attribute names as written (viewBox); rules are stored lowercased. Compare lowercased.
      const name = a.name.toLowerCase();
      if (!otherNames.has(name)) continue;
      S.attrs.add(name);
      if (S.capped.has(name)) continue;
      const prev = S.vals.get(name) || '';
      if (prev.length > 3e6) S.capped.add(name);                   // too much to search: only the name is checked
      else S.vals.set(name, prev + '\n' + a.value.toLowerCase());
    }
  }
  function activeOther(S, ids, classes) {
    const out = [];
    for (const r of otherRules) {
      if (r.tag && !S.tags.has(r.tag)) continue;
      if (r.id && !ids.has(r.id)) continue;
      let ok = true;
      for (const c of r.cls) if (!classes.has(c)) { ok = false; break; }
      if (!ok) continue;
      for (const a of r.attrs) {
        if (!S.attrs.has(a.n)) { ok = false; break; }
        if (a.v && !S.capped.has(a.n) && !S.vals.get(a.n).includes(a.v)) { ok = false; break; }
      }
      if (ok) out.push(r.s);
    }
    return out;
  }

  // The EasyList rules that could apply to what is on the page: every rule is indexed by the id/class
  // its element must have, so we only run the rules whose id or class actually occurs.
  function indexedSelectors(ids, classes) {
    const sels = new Set();
    if (!genIndex) return [];
    for (const id of ids) { const l = genIndex.ids.get(id); if (l) for (const s of l) sels.add(s); }
    for (const c of classes) { const l = genIndex.classes.get(c); if (l) for (const s of l) sels.add(s); }
    return [...sels].filter((s) => !exceptSet.has(s));
  }

  async function commit(found, sizeTest, forced, gen, net, site) {
    bodyTextLen = -1;
    const cands = [];
    // Three tiers:
    //   site  - a rule written for this very site: shown (long text ads included), not size-checked.
    //   net   - ad-network markup: shown even if link-heavy or window-sized, unless it wraps the page.
    //   found - guesses (class names, EasyList generic rules, heuristics): the full sanity checks.
    const siteSet = site || new Set();
    const netSet = net || new Set();
    const trustedEls = new Set();
    for (const el of new Set([...found, ...netSet, ...siteSet])) {
      if (adSet.has(el) || !el.isConnected || insideAd(el) || isExcluded(el)) continue;
      if (siteSet.has(el)) { if (!isCandidate(el)) continue; trustedEls.add(el); }
      else if (netSet.has(el)) { if (!isCandidate(el) || wrapsPage(el)) continue; trustedEls.add(el); }
      else if (!passContent(el)) continue;
      cands.push(el);
    }
    const sizeEls = [...sizeTest].filter((el) => el.isConnected && !adSet.has(el) && !insideAd(el) && !isExcluded(el));
    if (sizeEls.length) sizeDependent = true;
    const needSize = cands.filter((e) => !e.matches('iframe,ins')).concat(sizeEls);
    const sizes = needSize.length ? probe(needSize) : new Map();
    if (!(enabled && gen === generation)) return;
    for (const el of forced) if (el.isConnected && !adSet.has(el)) markAd(el, true);   // your picks win
    for (const el of cands) {
      if (!el.matches('iframe,ins')) {
        const s = sizes.get(el);
        if (s && !trustedEls.has(el) && tooBig(s)) continue;     // a layout wrapper, not an ad
      }
      markAd(el);
    }
    for (const el of sizeEls) {
      const s = sizes.get(el);
      if (s && IAB.has(Math.round(s.w) + 'x' + Math.round(s.h))) markAd(el);
    }
  }

  async function scanTree(root, gen) {
    const isEl = root.nodeType === 1;
    let found = new Set();
    let sizeTest = new Set();
    const forced = new Set();

    // 1. Built-in rules, your picks, rules for this very site, and heuristics: reveal these ads first.
    if (userAdSel) {
      try {
        root.querySelectorAll(userAdSel).forEach((e) => forced.add(e));
        if (isEl && root.matches(userAdSel)) forced.add(root);
      } catch (e) { /* invalid pick */ }
    }
    const net = new Set();
    const site = new Set();
    for (const [set, into] of [[trusted, net], [siteRules, site]]) {
      for (let i = 0; i < set.lists.length; i++) {
        csQuery(set, i, root, into);
        if (isEl && csMatch(set, i, root)) into.add(root);
        if (!(await slice(gen))) return;
      }
    }
    for (let i = 0; i < prio.lists.length; i++) {
      csQuery(prio, i, root, found);
      if (isEl && csMatch(prio, i, root)) found.add(root);
      if (!(await slice(gen))) return;
    }
    collectHeuristics(root, found, sizeTest, false);
    await commit(found, sizeTest, forced, gen, net, site);
    if (!(enabled && gen === generation)) return;
    updateCount();

    // 2. Generic EasyList rules, in the background.
    if (genIndex || otherRules.length) {
      const ids = new Set();
      const classes = new Set();
      const S = newSurvey();
      const els = isEl ? [root, ...root.querySelectorAll('*')] : root.querySelectorAll('*');
      for (let i = 0; i < els.length; i++) {
        const el = els[i];
        if (el.id) ids.add(el.id.toLowerCase());
        const c = el.getAttribute('class');
        if (c) for (const tok of c.split(/\s+/)) if (tok) classes.add(tok.toLowerCase());
        if (otherRules.length) surveyEl(el, S);
        if (i % 2000 === 1999 && !(await slice(gen))) return;
      }
      const hit = makeChunkSet(indexedSelectors(ids, classes));
      found = new Set();
      for (let i = 0; i < hit.lists.length; i++) {
        csQuery(hit, i, root, found);
        if (isEl && csMatch(hit, i, root)) found.add(root);
        if (!(await slice(gen))) return;
      }
      if (otherRules.length) {
        const otherSet = makeChunkSet(activeOther(S, ids, classes));
        for (let i = 0; i < otherSet.lists.length; i++) {
          csQuery(otherSet, i, root, found);
          if (isEl && csMatch(otherSet, i, root)) found.add(root);
          if (!(await slice(gen))) return;
        }
      }
      await commit(found, new Set(), new Set(), gen);
    }
    collectShadows(root);
    if (root === document) lastElementCount = document.getElementsByTagName('*').length;
  }

  async function scanSelf(el, gen) {
    if (!el.isConnected || adSet.has(el) || insideAd(el)) return;
    const found = new Set();
    const sizeTest = new Set();
    const forced = new Set();
    if (userAdSel) { try { if (el.matches(userAdSel)) forced.add(el); } catch (e) {} }
    const net = new Set();
    const site = new Set();
    for (const [set, into] of [[trusted, net], [siteRules, site]]) {
      for (let i = 0; i < set.lists.length; i++) {
        if (csMatch(set, i, el)) { into.add(el); break; }
        if (!(await slice(gen))) return;
      }
    }
    for (let i = 0; i < prio.lists.length; i++) {
      if (csMatch(prio, i, el)) { found.add(el); break; }
      if (!(await slice(gen))) return;
    }
    if (genIndex || otherRules.length) {
      const ids = new Set(el.id ? [el.id.toLowerCase()] : []);
      const classes = new Set();
      const c = el.getAttribute('class');
      if (c) for (const tok of c.split(/\s+/)) if (tok) classes.add(tok.toLowerCase());
      const hit = makeChunkSet(indexedSelectors(ids, classes));
      for (let i = 0; i < hit.lists.length && !found.has(el); i++) if (csMatch(hit, i, el)) found.add(el);
      if (otherRules.length) {
        const S = newSurvey();
        surveyEl(el, S);
        const otherSet = makeChunkSet(activeOther(S, ids, classes));
        for (let i = 0; i < otherSet.lists.length && !found.has(el); i++) {
          if (csMatch(otherSet, i, el)) found.add(el);
          if (!(await slice(gen))) return;
        }
      }
    }
    collectHeuristics(el, found, sizeTest, true);
    await commit(found, sizeTest, forced, gen, net, site);
  }

  function enqueue(kind, node) {
    if (!enabled) return;
    if (queue.some((j) => j.kind === kind && j.node === node)) return;
    queue.push({ kind, node });
    if (!running) run();
  }

  async function run() {
    running = true;
    const gen = generation;
    sliceStart = performance.now();
    try {
      while (queue.length && enabled && gen === generation) {
        const job = queue.shift();
        try {
          if (job.kind === 'tree') await scanTree(job.node, gen);
          else await scanSelf(job.node, gen);
        } catch (e) { /* one bad node must not stop the queue */ }
      }
    } finally {
      running = false;
    }
    if (enabled && gen === generation) {
      if (queue.length) run();
      else updateCount();
    }
  }

  // ---------- Shadow DOM ----------
  // Shadow roots are found three ways:
  //  1. shadow-hook.js (page world) fires an event on the host whenever attachShadow() is called.
  //  2. Every subtree we scan is searched for hosts (covers hosts attached before insertion).
  //  3. One sliced sweep of the whole document when we start (covers anything attached earlier).
  function onShadowEvent(e) {
    if (!enabled) return;
    const host = e.target;
    if (!host || host.nodeType !== 1) return;
    // Wait until the page's own code is done with the element before we touch its shadow root.
    queueMicrotask(() => {
      if (!enabled) return;
      const sr = getShadow(host);
      if (sr) addShadow(sr);
    });
  }
  document.addEventListener('adshower-shadow', onShadowEvent, true);

  function collectShadows(root) {
    if (root.nodeType === 1) { const sr = getShadow(root); if (sr) addShadow(sr); }
    if (root === document || !root.querySelectorAll) return;     // whole-document work is done by sweepShadows
    root.querySelectorAll('*').forEach((el) => {
      const sr = getShadow(el);
      if (sr) addShadow(sr);
    });
  }
  async function sweepShadows(gen) {
    const els = document.querySelectorAll('*');
    for (let i = 0; i < els.length; i++) {
      const sr = getShadow(els[i]);
      if (sr) addShadow(sr);
      if (i % 1500 === 1499 && !(await slice(gen))) return;
    }
  }

  // Our CSS lives in a constructed stylesheet adopted by the shadow root. Unlike a <style> element
  // it survives the page replacing the root's content (innerHTML = ...).
  function addShadow(sr) {
    if (shadowStyles.has(sr) || !enabled) return;
    const css = shadowCss();
    let entry = null;
    try {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(css);
      sr.adoptedStyleSheets = [...sr.adoptedStyleSheets, sheet];
      entry = { sheet };
    } catch (e) {
      const style = document.createElement('style');
      style.textContent = css;
      sr.appendChild(style);
      entry = { style };
    }
    shadowStyles.set(sr, entry);
    sr.addEventListener('adshower-shadow', onShadowEvent, true);   // hosts inside this tree never reach document
    watch(sr);
    enqueue('tree', sr);
  }
  function updateShadowCss() {
    const css = shadowCss();
    shadowStyles.forEach((entry) => {
      if (entry.sheet) entry.sheet.replaceSync(css);
      else entry.style.textContent = css;
    });
  }
  function removeShadowStyles(sr, entry) {
    sr.removeEventListener('adshower-shadow', onShadowEvent, true);
    if (entry.sheet) sr.adoptedStyleSheets = sr.adoptedStyleSheets.filter((x) => x !== entry.sheet);
    else entry.style.remove();
  }

  // ---------- Observing ----------
  function onMutations(records) {
    if (!enabled) return;
    for (const r of records) {
      const t = r.target;
      if (r.type === 'childList') {
        if (t.nodeType === 1 && t.closest && t.closest('[' + ATTR + '="ad"]')) continue;   // churn inside an ad
        r.addedNodes.forEach((n) => { if (n.nodeType === 1 && !isUI(n)) pendingTrees.add(n); });
      } else {
        const name = r.attributeName;
        if (name === ATTR) {
          // A framework wiped our tag: put it back.
          if (!t.hasAttribute(ATTR)) {
            if (adSet.has(t)) t.setAttribute(ATTR, 'ad');
            else if (pathSet.has(t)) t.setAttribute(ATTR, 'path');
          }
        } else if (t !== ROOT && t !== document.body && !isUI(t) && !(t.closest && t.closest('[' + ATTR + '="ad"]'))) {
          // A class/id change can turn the element itself into an ad, or (".flag .child" rules) one of
          // its descendants. Small subtrees are rescanned whole; for a big one only the element is
          // checked, so a class toggled on a huge container cannot trigger a page-wide scan.
          if ((name === 'class' || name === 'id') && t.getElementsByTagName && t.getElementsByTagName('*').length <= 300) {
            const key = name + '=' + t.getAttribute(name);
            let seen = classSeen.get(t);
            if (!seen) { seen = new Set(); classSeen.set(t, seen); }
            if (!seen.has(key)) {                // a state we have not looked at yet
              if (seen.size < 8) seen.add(key);
              pendingClass.add(t);
            }
          } else pendingSelf.add(t);
        }
      }
    }
    if ((pendingTrees.size || pendingSelf.size || pendingClass.size) && !flushTimer) flushTimer = setTimeout(flush, 250);
  }

  function watch(root) {
    if (observers.has(root)) return;
    const mo = new MutationObserver(onMutations);
    mo.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: [ATTR, 'class', 'id', 'src', 'width', 'height'] });
    observers.set(root, mo);
  }

  function flush() {
    flushTimer = null;
    if (!enabled) return;
    const trees = [...pendingTrees];
    const selfs = [...pendingSelf];
    pendingTrees.clear();
    pendingSelf.clear();
    if (trees.length > 200 || trees.some((n) => n === document.body || n === ROOT)) {
      enqueue('tree', document);
    } else {
      const set = new Set(trees);
      for (const n of trees) {
        let covered = false;
        for (let p = n.parentNode; p; p = p.parentNode) if (set.has(p)) { covered = true; break; }
        if (!covered && n.isConnected) enqueue('tree', n);
      }
    }
    selfs.slice(0, 300).forEach((n) => { if (n.isConnected) enqueue('self', n); });
    // Class/id changes: a few subtrees per flush, the rest next time. Many toggles can never add up to a
    // page-wide scan (they used to count towards the ">200 trees" rule above).
    let n = 0;
    for (const el of pendingClass) {
      if (n++ >= CLASS_PER_FLUSH) break;
      pendingClass.delete(el);
      if (el.isConnected) enqueue('tree', el);
    }
    if (pendingClass.size && !flushTimer) flushTimer = setTimeout(flush, 250);
  }

  // ---------- Fit wide images ----------
  // Ads keep the size they have without AdShower. Only an image/video that would be WIDER than the
  // window gets its proportions kept while it shrinks (max-width alone would squash it). We find out
  // by lifting the max-width for an instant and measuring.
  let fitTimer = null;
  function scheduleFit() {
    if (fitTimer || !enabled) return;
    fitTimer = setTimeout(() => { fitTimer = null; fitMedia(); }, 120);
  }
  function fitMedia() {
    if (!enabled) return;
    const media = [];
    const collect = (root) => root.querySelectorAll('[' + ATTR + '="ad"]').forEach((ad) => {
      if (media.length > 300) return;
      if (ad.matches('img,video')) media.push(ad);
      ad.querySelectorAll('img,video').forEach((m) => { if (media.length <= 300) media.push(m); });
    });
    collect(document);
    shadowStyles.forEach((_, sr) => collect(sr));
    if (!media.length) return;
    const limit = document.documentElement.clientWidth;
    media.forEach((m) => m.setAttribute(MEAS, ''));
    const wide = media.map((m) => m.getBoundingClientRect().width > limit + 1);
    media.forEach((m, i) => {
      m.removeAttribute(MEAS);
      if (wide[i]) m.setAttribute(FIT, ''); else m.removeAttribute(FIT);
    });
  }
  window.addEventListener('resize', scheduleFit);
  document.addEventListener('load', (e) => { if (e.target && e.target.tagName === 'IMG') scheduleFit(); }, true);

  // ---------- Count / empty message / badge ----------
  function ensureMessage() {
    if (!document.body || document.getElementById('adshower-msg')) return;
    const msg = document.createElement('div');
    msg.id = 'adshower-msg';
    msg.className = 'adshower-ui';
    msg.textContent = i18n('noAds');
    document.body.appendChild(msg);
  }

  // Only ads with a real, visible size count. 0x0 placeholders and display:none slots do not.
  function realSize(el) {
    const r = el.getBoundingClientRect();
    return r.width >= 10 && r.height >= 10;
  }
  function countAds() {
    let n = 0;
    const sel = '[' + ATTR + '="ad"]';
    document.querySelectorAll(sel).forEach((e) => { if (realSize(e)) n++; });
    shadowStyles.forEach((_, sr) => sr.querySelectorAll(sel).forEach((e) => { if (realSize(e)) n++; }));
    return n;
  }

  function sendCount(n) {
    try { chrome.runtime.sendMessage({ type: 'count', n }, () => void chrome.runtime.lastError); } catch (e) {}
  }

  function updateCount() {
    if (!enabled) return;
    ensureMessage();
    scheduleFit();
    const n = countAds();
    ROOT.classList.toggle('adshower-empty', settled && n === 0);
    if (n !== lastCount) { lastCount = n; sendCount(n); }
  }

  // ---------- Filters ----------
  // Storage keys this site needs: the generic EasyList index, plus rules for this host and its parents.
  function filterKeys() {
    const parts = HOST.split('.');
    const keys = ['el:generic'];
    for (let i = 0; i < parts.length; i++) keys.push('el:d:' + parts.slice(i).join('.'));
    // Entity rules (google.*): name labels followed by what looks like a public suffix. There is no
    // public-suffix list here, so only a single label (com, de, localhost) or a "co.uk"-style pair
    // counts; "google.evil.com" is not google.*.
    const SECOND = /^(co|com|org|net|gov|edu|ac|or|ne|go|gob|mil)$/;
    for (let i = 0; i < parts.length; i++) {
      for (let j = i + 1; j < parts.length; j++) {
        const tail = parts.slice(j);
        if (tail.length === 1 || (tail.length === 2 && SECOND.test(tail[0]) && tail[1].length === 2)) {
          keys.push('el:d:' + parts.slice(i, j).join('.') + '.*');
        }
      }
    }
    return keys;
  }
  function readFilters(cb) {
    const q = { custom: {}, settings: {} };
    for (const k of filterKeys()) q[k] = null;
    chrome.storage.local.get(q, cb);
  }

  // Is this page's host one of these domains, or a subdomain of one? ("example.com" covers www.example.com.)
  function hostIn(list) {
    return (list || []).some((dom) => HOST === dom || HOST.endsWith('.' + dom));
  }

  // Your own filters, same host rules as EasyList: an entry for example.com also covers
  // www.example.com; "*" holds "everywhere except ..." rules; {s, n} items carry excluded domains (~x.com).
  function mineFor(custom) {
    const out = { ads: [], notAds: [] };
    const parts = HOST.split('.');
    const keys = ['*'];
    for (let i = 0; i < parts.length; i++) keys.push(parts.slice(i).join('.'));
    for (const k of keys) {
      const e = custom && Object.prototype.hasOwnProperty.call(custom, k) ? custom[k] : null;
      if (!e) continue;
      for (const kind of ['ads', 'notAds']) {
        for (const item of e[kind] || []) {
          if (typeof item === 'string') out[kind].push(item);
          else if (item && typeof item.s === 'string' && !hostIn(item.n)) out[kind].push(item.s);
        }
      }
    }
    return out;
  }

  function buildFilters(d) {
    const settings = d.settings || {};
    const mine = mineFor(d.custom);
    userNotSel = (mine.notAds || []).filter(validSelector).join(',');
    userAdSel = (mine.ads || []).filter(validSelector).join(',');
    const priority = (globalThis.AD_WEAK || []).slice();
    const strong = (globalThis.AD_STRONG || []).slice();
    const siteSel = [];
    exceptSet = new Set();
    genIndex = null;
    otherRules = [];
    otherNames = new Set();
    if (settings.easylist !== false) {
      const skipsHost = hostIn;
      const gen = d['el:generic'];
      if (gen) for (const s of gen.except || []) exceptSet.add(s);
      for (const key of filterKeys()) {
        if (key === 'el:generic') continue;
        const e = d[key];
        if (!e) continue;
        for (const x of e.x || []) exceptSet.add(x);
        for (const h of e.h || []) {
          if (typeof h === 'string') siteSel.push(h);           // a rule for this very site
          else if (!skipsHost(h.n)) siteSel.push(h.s);
        }
      }
      if (gen) {
        // Map, not a plain object: a class called "constructor" must not find Object.prototype.constructor
        genIndex = { ids: new Map(Object.entries(gen.ids || {})), classes: new Map(Object.entries(gen.classes || {})) };
        const other = (gen.other || []).slice();
        for (const g of gen.neg || []) if (!skipsHost(g.n)) other.push(g.s);
        otherRules = other.filter((s) => !exceptSet.has(s)).map(compileRule);
        for (const r of otherRules) for (const a of r.attrs) otherNames.add(a.n);
      }
    }
    prio = makeChunkSet(priority.filter((s) => !exceptSet.has(s)));
    trusted = makeChunkSet(strong.filter((s) => !exceptSet.has(s)));
    siteRules = makeChunkSet(siteSel.filter((s) => !exceptSet.has(s)));
    ruleSrc = {
      weak: priority.filter((s) => !exceptSet.has(s)),
      strong: strong.filter((s) => !exceptSet.has(s)),
      site: siteSel.filter((s) => !exceptSet.has(s)),
      mine: (mine.ads || []).filter(validSelector),
    };
  }

  // ---------- On / off ----------
  async function enable(token) {
    if (!docStyle) {
      docStyle = document.createElement('style');
      docStyle.id = 'adshower-style';
      docStyle.textContent = DOC_CSS;
      ROOT.appendChild(docStyle);
    }
    // Blank the page immediately (pre.css is cancelled by "ready" in the same step).
    ROOT.classList.add('adshower-on', 'adshower-ready');
    const d = await new Promise((resolve) => readFilters(resolve));
    if (token !== bootToken) return;       // toggled off while we were reading storage

    gallery = !!(d.settings || {}).gallery;
    ROOT.classList.toggle('adshower-gallery', gallery);
    buildFilters(d);

    enabled = true;
    settled = false;
    sizeDependent = false;
    watch(document);
    enqueue('tree', document);
    {
      const gen = generation;
      const sweep = () => { sliceStart = performance.now(); sweepShadows(gen); };
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sweep, { once: true });
      else sweep();
    }
    // Once the page has settled: re-scan only if it actually changed a lot, or if a decision
    // depended on CSS sizes (stylesheets may have arrived since). Otherwise the observer already saw everything.
    const settle = () => setTimeout(() => {
      if (!enabled) return;
      settled = true;
      const n = document.getElementsByTagName('*').length;
      const grew = Math.abs(n - lastElementCount) > Math.max(20, lastElementCount * 0.02);
      if (sizeDependent || grew) { sizeDependent = false; enqueue('tree', document); }
      else updateCount();
    }, 1500);
    if (document.readyState === 'complete') settle();
    else window.addEventListener('load', settle, { once: true });
  }

  function teardown() {
    const was = enabled;
    enabled = false;
    generation++;
    clearTimeout(flushTimer);
    flushTimer = null;
    queue.length = 0;
    pendingTrees.clear();
    pendingSelf.clear();
    pendingClass.clear();
    classSeen = new WeakMap();
    observers.forEach((mo) => mo.disconnect());
    observers.clear();
    clearTimeout(fitTimer);
    fitTimer = null;
    const strip = (root) => root.querySelectorAll('[' + ATTR + '],[' + TXT + '],[' + FIT + ']').forEach((el) => {
      el.removeAttribute(ATTR);
      el.removeAttribute(TXT);
      el.removeAttribute(FIT);
    });
    if (was || ROOT.classList.contains('adshower-on')) strip(document);
    shadowStyles.forEach((entry, sr) => { strip(sr); removeShadowStyles(sr, entry); });
    shadowStyles.clear();
    adSet = new WeakSet();
    pathSet = new WeakSet();
    ROOT.classList.remove('adshower-on', 'adshower-empty', 'adshower-gallery');
    if (docStyle) { docStyle.remove(); docStyle = null; }
    const msg = document.getElementById('adshower-msg');
    if (msg) msg.remove();
    lastCount = -1;
    if (was) sendCount(-1);                // tell the background to clear the badge
  }

  // Which entry in the ON list covers this page: its own host, or a parent host set to 'sub'.
  function coveredBy(sites) {
    if (!sites) return null;
    if (sites[HOST]) return HOST;
    const parts = HOST.split('.');
    for (let i = 1; i < parts.length; i++) {
      const k = parts.slice(i).join('.');
      if (sites[k] === 'sub') return k;
    }
    return null;
  }

  function applyFromStorage() {
    const token = ++bootToken;
    chrome.storage.local.get({ sites: {} }, (d) => {
      if (token !== bootToken) return;
      const on = coveredBy(d.sites) !== null;
      teardown();
      if (on) {
        enable(token);
      } else {
        // pre.css may have been injected at document_start: cancel it. (No footprint otherwise.)
        if (document.readyState === 'loading') ROOT.classList.add('adshower-ready');
        sendCount(-1);
      }
    });
  }

  applyFromStorage();

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== 'local') return;
    if (changes.sites) {
      const was = coveredBy(changes.sites.oldValue) !== null;
      const now = coveredBy(changes.sites.newValue) !== null;
      if (was !== now) { applyFromStorage(); return; }     // only THIS site's switch matters
    }
    if (!enabled) return;
    if (changes.custom) {
      const a = JSON.stringify(mineFor(changes.custom.oldValue));
      const b = JSON.stringify(mineFor(changes.custom.newValue));
      if (a !== b) { applyFromStorage(); return; }
    }
    if (changes.settings) {
      const o = changes.settings.oldValue || {};
      const s = changes.settings.newValue || {};
      // Switching EasyList on/off must also UN-tag ads that only it found: rebuild this page from scratch
      // (it happens in one task, so the page is never painted un-hidden).
      if ((o.easylist !== false) !== (s.easylist !== false)) { applyFromStorage(); return; }
      const g = !!s.gallery;
      if (g !== gallery) {
        gallery = g;
        ROOT.classList.toggle('adshower-gallery', gallery);
        updateShadowCss();
      }
    }
    if (changes['el:meta']) reloadFilters();     // written last when a new list was installed
  });

  // New filter list or setting: swap the filters and re-scan, without blanking the page again.
  function reloadFilters() {
    readFilters((d) => {
      if (!enabled) return;
      buildFilters(d);
      enqueue('tree', document);
    });
  }

  // ---------- "Why is this shown?" ----------
  // Works backwards from an element that is on screen: which rule or heuristic made its ad visible?
  // (The scan does not record rules, to keep it fast; looking them up afterwards costs nothing unless asked.)
  function firstMatch(el, list) {
    for (const sel of list) {
      try { if (el.matches(sel)) return sel; } catch (e) { /* invalid in this browser */ }
    }
    return null;
  }
  function explain(el0) {
    if (!el0 || !el0.getAttribute) return { kind: 'none', rule: '', note: '' };
    let ad = null;
    for (let n = el0; n; n = parentOf(n)) {
      if (n.getAttribute && n.getAttribute(ATTR) === 'ad') { ad = n; break; }
    }
    if (!ad) {
      const path = el0.getAttribute(ATTR) === 'path';
      return { kind: path ? 'path' : 'none', rule: '', note: '' };
    }
    const part = ad !== el0;
    let rule = firstMatch(ad, ruleSrc.mine);
    if (rule) return { kind: 'pick', rule, part, note: '' };
    rule = firstMatch(ad, ruleSrc.site);
    if (rule) return { kind: 'site', rule, part, note: '' };
    rule = firstMatch(ad, ruleSrc.strong);
    if (rule) return { kind: 'network', rule, part, note: '' };
    rule = firstMatch(ad, ruleSrc.weak);
    if (rule) return { kind: 'guess', rule, part, note: '' };
    if (genIndex) {
      const cand = [];
      if (ad.id && genIndex.ids.get(ad.id.toLowerCase())) cand.push(...genIndex.ids.get(ad.id.toLowerCase()));
      for (const c of ad.classList || []) { const l = genIndex.classes.get(c.toLowerCase()); if (l) cand.push(...l); }
      rule = firstMatch(ad, cand.filter((x) => !exceptSet.has(x))) || firstMatch(ad, otherRules.map((r) => r.s));
      if (rule) return { kind: 'easylist', rule, part, note: '' };
    }
    if (ad.matches('iframe, ins')) {
      const wa = ad.getAttribute('width');
      const ha = ad.getAttribute('height');
      const r = ad.getBoundingClientRect();
      return { kind: 'size', rule: '', part, note: (wa && ha ? wa + 'x' + ha : Math.round(r.width) + 'x' + Math.round(r.height)) };
    }
    for (const l of ad.querySelectorAll('span, div, p, small, b, i, strong, em, label, h6')) {
      if (!l.childElementCount && LABEL.test((l.textContent || '').trim()) && (l.textContent || '').trim().length <= 25) {
        return { kind: 'label', rule: '', part, note: (l.textContent || '').trim() };
      }
    }
    return { kind: 'heuristic', rule: '', part, note: '' };
  }

  // A report people can paste into an issue. Tag names, ids and classes only: no page text, no links.
  function diagnostics() {
    const ads = [];
    const sel = '[' + ATTR + '="ad"]';
    const collect = (root) => root.querySelectorAll(sel).forEach((e) => { if (ads.length < 40) ads.push(e); });
    collect(document);
    shadowStyles.forEach((_, sr) => collect(sr));
    const list = ads.map((e) => {
      const r = explain(e);
      const r2 = e.getBoundingClientRect();
      return {
        tag: e.localName, id: (e.id || '').slice(0, 40), classes: [...(e.classList || [])].slice(0, 4).map((c) => c.slice(0, 40)),
        size: Math.round(r2.width) + 'x' + Math.round(r2.height), reason: r.kind, rule: r.rule, note: r.note,
      };
    });
    const by = {};
    for (const a of list) by[a.reason] = (by[a.reason] || 0) + 1;
    return {
      version: chrome.runtime.getManifest().version,
      enabled, gallery,
      ads: countAds(), reasons: by, list,
      rules: { mine: ruleSrc.mine.length, site: ruleSrc.site.length, strong: ruleSrc.strong.length, weak: ruleSrc.weak.length, generic: otherRules.length },
      viewport: window.innerWidth + 'x' + window.innerHeight,
      frame: window === window.top ? 'top' : 'subframe',
    };
  }

  function showWhy(target) {
    const r = explain(target);
    const WHY = {
      pick: i18n('why_pick'), site: i18n('why_site'), network: i18n('why_network'), guess: i18n('why_guess'),
      easylist: i18n('why_easylist'), size: i18n('why_size'), label: i18n('why_label'),
      heuristic: i18n('why_heuristic'), path: i18n('why_path'), none: i18n('why_none'),
    };
    const lines = [WHY[r.kind] || WHY.none];
    if (r.rule) lines.push(i18n('whyRule') + ' ' + r.rule);
    if (r.note) lines.push(r.note);
    if (r.part) lines.push(i18n('whyPart'));
    const panel = document.createElement('div');
    panel.className = 'adshower-ui adshower-why';
    panel.style.cssText = 'display:block !important;visibility:visible !important;position:fixed;z-index:2147483647;top:12px;right:12px;max-width:340px;background:#222;color:#fff;font:14px/1.4 sans-serif;padding:12px 14px;border-radius:8px;box-shadow:0 4px 18px rgba(0,0,0,.4);white-space:pre-wrap;word-break:break-word;';
    panel.textContent = lines.join('\n');
    const row = document.createElement('div');
    row.style.cssText = 'display:block;margin-top:10px;';
    const mk = (label, cls, fn) => {
      const b = document.createElement('button');
      b.textContent = label;
      b.className = cls;
      b.style.cssText = 'display:inline-block !important;margin-right:8px;padding:4px 10px;font:13px sans-serif;cursor:pointer;';
      b.addEventListener('click', fn);
      row.appendChild(b);
    };
    mk(i18n('whyCopy'), 'adshower-copy', () => {
      const text = lines.join('\n');
      try { navigator.clipboard.writeText(text); } catch (e) { /* clipboard not allowed here */ }
    });
    mk(i18n('whyClose'), 'adshower-close', () => panel.remove());
    panel.appendChild(row);
    document.querySelectorAll('.adshower-why').forEach((n) => n.remove());
    (document.body || ROOT).appendChild(panel);
  }

  // ---------- Click-to-pick (report a missed ad / "this isn't an ad") ----------
  function cssPath(el) {
    const parts = [];
    let n = el;
    while (n && n.nodeType === 1 && n !== ROOT && parts.length < 6) {
      let part = n.tagName.toLowerCase();
      if (n.id && !/\d{4,}|^[a-f0-9-]{16,}$/i.test(n.id)) {
        parts.unshift(part + '#' + CSS.escape(n.id));
        break;
      }
      const cls = [...n.classList].filter((c) => !/\d{4,}|^adshower/.test(c)).slice(0, 2);
      if (cls.length) part += cls.map((c) => '.' + CSS.escape(c)).join('');
      const par = n.parentElement;
      if (par) {
        const same = [...par.children].filter((x) => x.tagName === n.tagName);
        if (same.length > 1) part += ':nth-of-type(' + (same.indexOf(n) + 1) + ')';
      }
      parts.unshift(part);
      const sel = parts.join(' > ');
      try { if (document.querySelectorAll(sel).length === 1) return sel; } catch (e) {}
      n = n.parentElement;
    }
    return parts.join(' > ');
  }

  function startPicker(mode) {
    const suspended = mode === 'ad' && enabled;
    if (suspended) ROOT.classList.remove('adshower-on');      // reveal the page so you can find the ad

    const SHOW = 'display:block !important;visibility:visible !important;';
    // A full-screen overlay catches every mouse event itself. Cross-origin ad iframes
    // can't be hovered or clicked through it, so clicking never reaches the advertiser.
    const overlay = document.createElement('div');
    overlay.className = 'adshower-ui';
    overlay.style.cssText = SHOW + 'position:fixed;inset:0;z-index:2147483645;cursor:crosshair;background:transparent;pointer-events:auto;';
    const box = document.createElement('div');
    box.className = 'adshower-ui';
    box.style.cssText = SHOW + 'position:fixed;z-index:2147483646;pointer-events:none;outline:3px solid #ff4d4d;background:rgba(255,77,77,.18);';
    const bar = document.createElement('div');
    bar.className = 'adshower-ui';
    bar.style.cssText = SHOW + 'position:fixed;z-index:2147483647;pointer-events:none;top:8px;left:50%;transform:translateX(-50%);background:#222;color:#fff;font:14px sans-serif;padding:8px 14px;border-radius:6px;';
    bar.textContent = (mode === 'ad' ? i18n('pickBarAd') : mode === 'why' ? i18n('pickBarWhy') : i18n('pickBarNotAd')) + '  ' + i18n('pickBarKeys');
    (document.body || ROOT).append(overlay, box, bar);

    let current = null;
    let stack = [];

    function targetAt(x, y) {
      for (const el of document.elementsFromPoint(x, y)) {
        if (isUI(el) || el === ROOT || el === document.body) continue;
        return mode === 'notad' ? (el.closest('[' + ATTR + '="ad"]') || el) : el;   // (why: the exact element under the pointer)
      }
      return null;
    }
    function show(el) {
      current = el;
      const r = el.getBoundingClientRect();
      Object.assign(box.style, { top: r.top + 'px', left: r.left + 'px', width: r.width + 'px', height: r.height + 'px' });
    }
    function onMove(e) {
      const el = targetAt(e.clientX, e.clientY);
      if (el && el !== current) { stack = []; show(el); }
    }
    function onScroll() { if (current) show(current); }
    function onKey(e) {
      if (e.key === 'Escape') { e.preventDefault(); finish(false); }
      else if (e.key === 'ArrowUp' && current && parentOf(current) && parentOf(current) !== document.body) {
        e.preventDefault();
        stack.push(current);
        show(parentOf(current));
      } else if (e.key === 'ArrowDown' && stack.length) {
        e.preventDefault();
        show(stack.pop());
      }
    }
    function swallow(e) { e.preventDefault(); e.stopPropagation(); }
    function onClick(e) {
      swallow(e);
      e.stopImmediatePropagation();
      finish(!!current);
    }
    function finish(save) {
      overlay.removeEventListener('mousemove', onMove, true);
      overlay.removeEventListener('click', onClick, true);
      ['mousedown', 'mouseup', 'pointerdown', 'pointerup', 'contextmenu'].forEach((t) => overlay.removeEventListener(t, swallow, true));
      window.removeEventListener('scroll', onScroll, true);
      document.removeEventListener('keydown', onKey, true);
      const target = current;
      overlay.remove();
      box.remove();
      bar.remove();
      if (suspended && enabled) ROOT.classList.add('adshower-on');
      if (!save || !target) return;
      if (mode === 'why') { showWhy(target); return; }     // only explains; saves nothing
      const sel = cssPath(target);
      chrome.storage.local.get({ custom: {} }, (d) => {
        const c = d.custom || {};
        c[HOST] = c[HOST] || { ads: [], notAds: [] };
        c[HOST][mode === 'ad' ? 'ads' : 'notAds'].push(sel);
        chrome.storage.local.set({ custom: c });
      });
    }
    overlay.addEventListener('mousemove', onMove, true);
    overlay.addEventListener('click', onClick, true);
    ['mousedown', 'mouseup', 'pointerdown', 'pointerup', 'contextmenu'].forEach((t) => overlay.addEventListener(t, swallow, true));
    window.addEventListener('scroll', onScroll, true);
    document.addEventListener('keydown', onKey, true);
  }

  chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    // Only the extension's own background/popup may start the picker, never a web page or another extension.
    if (sender.id !== chrome.runtime.id || sender.tab) return;
    if (msg && msg.type === 'pick') {
      startPicker(msg.mode);
      sendResponse({ ok: true });
    } else if (msg && msg.type === 'explain') {
      let el = null;
      try { el = document.querySelector(String(msg.selector)); } catch (e) { /* bad selector */ }
      sendResponse(explain(el));
    } else if (msg && msg.type === 'diagnostics') {
      if (window === window.top) sendResponse(diagnostics());
    }
  });
})();
