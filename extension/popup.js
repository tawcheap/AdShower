const $ = (id) => document.getElementById(id);
const msg = (key, ...subs) => chrome.i18n.getMessage(key, subs) || key;

document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = msg(el.dataset.i18n); });

function showListInfo() {
  chrome.storage.local.get({ 'el:meta': null }, (d) => {
    const meta = d['el:meta'];
    $('listInfo').textContent = meta
      ? msg('listInfo', meta.rules.toLocaleString(), new Date(meta.updated).toLocaleDateString())
      : msg('listNone');
  });
}

// Which tab are we for? The toolbar popup always acts on the active tab.
function getTab(cb) {
  // @test-hook:tab   (the automated tests' build adds code here; nothing is shipped)
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => cb(tabs[0]));
}

getTab((tab) => {
  let host = null;
  // Without access to the tab (no toolbar click yet) the browser leaves tab.url out. That is NOT
  // the same as "this page can't run extensions", so say something different.
  if (!tab || tab.url === undefined) {
    $('panel').style.display = 'none';
    $('note').textContent = msg('cannotReadTab');
    return;
  }
  try {
    const url = new URL(tab.url);
    if (url.protocol === 'http:' || url.protocol === 'https:') host = url.hostname;
  } catch (e) {}

  // chrome:// pages, the Web Store, etc. can't run extensions.
  if (!host) {
    $('panel').style.display = 'none';
    $('note').textContent = msg('cannotRun');
    return;
  }

  $('host').textContent = host;
  const origins = ['http://' + host + '/*', 'https://' + host + '/*'];
  const wild = ['http://*.' + host + '/*', 'https://*.' + host + '/*'];
  const canHaveSubs = !/^[0-9.]+$/.test(host) && host.indexOf(':') < 0 && host.indexOf('[') < 0;

  // The picker only makes sense on a site that is switched on (that is where picks apply).
  function setPickerEnabled(on) {
    ['pickAd', 'pickNot', 'pickWhy', 'copyDiag'].forEach((id) => { $(id).disabled = !on; });
    $('needOn').hidden = on;
  }

  // sites[host] is true (this host only) or 'sub' (this host and its subdomains). A parent host set to
  // 'sub' also covers this page.
  function parentCovering(sites) {
    const parts = host.split('.');
    for (let i = 1; i < parts.length; i++) {
      const k = parts.slice(i).join('.');
      if (sites[k] === 'sub') return k;
    }
    return null;
  }

  $('subText').textContent = msg('subToggle', host);

  chrome.storage.local.get({ sites: {}, settings: {} }, (d) => {
    const parent = d.sites[host] ? null : parentCovering(d.sites);
    if (parent) {
      // Already on through a parent: one place to change it, so no second switch here.
      $('toggle').checked = true;
      $('toggle').disabled = true;
      setPickerEnabled(true);
      $('coverNote').textContent = msg('subCovered', parent);
      $('coverNote').hidden = false;
    } else {
      $('subRow').hidden = !canHaveSubs;
      const sub = d.sites[host] === 'sub';
      $('sub').checked = sub;
      chrome.permissions.contains({ origins: sub ? origins.concat(wild) : origins }, (has) => {
        const on = !!d.sites[host] && has;
        $('toggle').checked = on;
        setPickerEnabled(on);
      });
    }
    $('gallery').checked = !!d.settings.gallery;
    $('easylist').checked = d.settings.easylist !== false;
  });
  showListInfo();

  const wantedMode = () => ($('sub').checked && canHaveSubs ? 'sub' : true);
  const save = (value, done) => chrome.storage.local.get({ sites: {} }, (d) => {
    const sites = d.sites;
    if (value) sites[host] = value;
    else delete sites[host];
    chrome.storage.local.set({ sites }, () => { setPickerEnabled(!!value && !done); if (done) done(); });   // with `done`: not granted yet
  });

  $('toggle').addEventListener('change', () => {
    const wantOn = $('toggle').checked;
    $('note').textContent = '';
    if (!wantOn) { save(false); return; }
    const mode = wantedMode();
    const need = mode === 'sub' ? origins.concat(wild) : origins;
    // AdShower asks for access to ONE site at a time, when you switch that site on.
    // (request() has to run straight from this click.)
    chrome.permissions.contains({ origins: need }, (has) => {
      if (has) { save(mode); return; }
      // The permission prompt can close this popup before our callback ever runs. So the choice is
      // saved FIRST; the background finishes the job when the permission arrives, and nothing is
      // registered for a site that was not granted. If the prompt is declined while we are still
      // here, undo it.
      save(mode, () => {
        chrome.permissions.request({ origins: need }, (ok) => {
          if (ok) { setPickerEnabled(true); return; }
          $('toggle').checked = false;
          $('note').textContent = msg('permDenied');
          save(false);
        });
      });
    });
  });

  // Ticking/unticking "include subdomains" on a site that is already on.
  $('sub').addEventListener('change', () => {
    if (!$('toggle').checked) return;          // site is off: the box just sets what the switch will do
    $('note').textContent = '';
    if (!$('sub').checked) { save(true); return; }   // the background gives the subdomain access back
    chrome.permissions.contains({ origins: wild }, (has) => {
      if (has) { save('sub'); return; }
      save('sub', () => {
        chrome.permissions.request({ origins: wild }, (ok) => {
          if (ok) { setPickerEnabled(true); return; }
          $('sub').checked = false;
          $('note').textContent = msg('permDenied');
          save(true);
        });
      });
    });
  });

  function saveSettings() {
    // Merge into the existing object so settings added in future versions are not lost.
    chrome.storage.local.get({ settings: {} }, (d) => {
      chrome.storage.local.set({
        settings: Object.assign({}, d.settings, { gallery: $('gallery').checked, easylist: $('easylist').checked })
      });
    });
  }
  $('gallery').addEventListener('change', saveSettings);
  $('easylist').addEventListener('change', saveSettings);

  function pick(mode) {
    // The background injects the picker if needed, and tells us whether it worked.
    chrome.runtime.sendMessage({ type: 'startPicker', tabId: tab.id, mode }, (res) => {
      void chrome.runtime.lastError;
      if (res && res.ok) {
        if (!window.__adshowerTest) window.close();   // so you can click on the page
      } else {
        $('note').textContent = msg('pickerFailed');
      }
    });
  }
  $('pickAd').addEventListener('click', () => pick('ad'));
  $('pickNot').addEventListener('click', () => pick('notad'));
  $('pickWhy').addEventListener('click', () => pick('why'));

  // A report to paste into a bug report: tag names, ids, classes, sizes and the reason for each ad.
  // No page text and no links.
  $('copyDiag').addEventListener('click', () => {
    chrome.tabs.sendMessage(tab.id, { type: 'diagnostics' }, (d) => {
      void chrome.runtime.lastError;
      if (!d) { $('note').textContent = msg('diagFailed'); return; }
      chrome.storage.local.get({ 'el:meta': null, settings: {} }, (st) => {
        const m = st['el:meta'];
        d.settings = st.settings;
        d.easylist = m ? { rules: m.rules, domains: m.domains, updated: new Date(m.updated).toISOString() } : null;
        d.browser = navigator.userAgent;
        navigator.clipboard.writeText(JSON.stringify(d, null, 2)).then(
          () => { $('note').textContent = msg('diagCopied'); },
          () => { $('note').textContent = msg('diagFailed'); }
        );
      });
    });
  });

  $('reset').addEventListener('click', () => {
    chrome.storage.local.get({ custom: {} }, (d) => {
      const c = d.custom;
      delete c[host];
      chrome.storage.local.set({ custom: c }, () => { $('reset').textContent = msg('picksCleared'); });
    });
  });

  $('openOptions').addEventListener('click', () => { chrome.runtime.openOptionsPage(); if (!window.__adshowerTest) window.close(); });

  $('update').addEventListener('click', () => {
    $('update').textContent = msg('updating');
    chrome.runtime.sendMessage({ type: 'updateEasylist' }, (res) => {
      void chrome.runtime.lastError;
      $('update').textContent = res && res.ok ? msg('updated') : msg('updateFailed');
      showListInfo();
    });
  });
});
