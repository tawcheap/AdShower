// Runs in the PAGE's own JavaScript world, only on sites where AdShower is on.
//
// Shadow roots can be attached at any time and attaching one produces no DOM mutation, so the
// content script cannot see it happen. This hook announces every attachShadow() call with an
// event on the host element.
//
// IMPORTANT: this must never modify the host (no attributes, no children). Custom element
// constructors are forbidden from adding either, and the browser rejects the element AFTER
// attachShadow() returns, so a try/catch here cannot save it. Dispatching an event is safe.
(() => {
  // Marker on the patched function itself (a Symbol key), not a `window` property: the page's own
  // scripts can then not stumble on it by listing window properties, and it survives being injected twice.
  const MARK = Symbol.for('adshower.hook');
  if (Element.prototype.attachShadow[MARK]) return;
  const original = Element.prototype.attachShadow;
  // (object-literal method so the patched function keeps the name "attachShadow")
  const patched = {
    attachShadow(init) {
      const root = original.call(this, init);
      try { this.dispatchEvent(new Event('adshower-shadow', { bubbles: true })); } catch (e) { /* never break the page */ }
      return root;
    }
  }.attachShadow;
  Object.defineProperty(patched, MARK, { value: true });
  Element.prototype.attachShadow = patched;
})();
