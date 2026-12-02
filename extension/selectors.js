// Built-in ad selectors. These always apply, even before the EasyList download.
//
// Two tiers:
//   AD_STRONG  names an ad network's own markup (ids, attributes, embed URLs). Whatever matches is an
//              ad, however much text or however many links it holds (native-ad widgets are link-heavy).
//   AD_WEAK    a GUESS from a common class name ("ad", "sponsored"). These still have to look like an
//              ad unit (not a page wrapper, not a pile of text) before anything is shown.
// Class matches use ~= (whole-word) instead of *= (substring) to avoid false positives.
// (globalThis, not const: this file can be injected more than once per page.)
globalThis.AD_STRONG = [
  'ins.adsbygoogle',
  'iframe[src*="doubleclick.net"]',
  'iframe[src*="googlesyndication.com"]',
  'iframe[src*="adservice"]',
  'iframe[src*="amazon-adsystem.com"]',
  'iframe[src*="adnxs.com"]',
  'iframe[src*="criteo"]',
  'iframe[id^="google_ads"]',
  '[id^="google_ads"]',
  '[id^="div-gpt-ad"]',
  '[data-ad-slot]',
  '[data-ad-unit]',
  '[data-google-query-id]',
  // Native / recommendation widgets
  '[class*="taboola" i]',
  '[id*="taboola" i]',
  '[class*="outbrain" i]',
  '[id*="outbrain" i]',
  '[class*="mgid" i]',
  '[id^="mgid" i]',
  // Video ad containers / pre-rolls
  '.video-ads',
  '.ytp-ad-module',
  '.ytp-ad-player-overlay',
  '#player-ads',
  'ytd-ad-slot-renderer',
  'ytd-display-ad-renderer',
  'ytd-in-feed-ad-layout-renderer',
  'ytd-promoted-sparkles-web-renderer',
  'ytd-companion-slot-renderer',
  'ytd-banner-promo-renderer',
  '.ima-ad-container',
  '.jw-flag-ads .jw-media',
  '.vjs-ad-playing .vjs-tech'
];

globalThis.AD_WEAK = [
  '[aria-label="Advertisement" i]',
  '[aria-label="Sponsored" i]',
  '[class~="ad"]',
  '[class~="ads"]',
  '[class~="advert"]',
  '[class~="advertisement"]',
  '[class~="ad-slot"]',
  '[class~="ad-container"]',
  '[class~="ad-banner"]',
  '[class~="ad-wrapper"]',
  '[class~="adbox"]',
  '[class~="sponsored"]',
  '[class~="sponsored-post"]',
  '[class~="sponsored-content"]',
  '[class~="promoted"]',
  '[id^="ad-"]',
  '[id^="ads-"]'
];
