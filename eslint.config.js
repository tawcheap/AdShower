// ESLint (flat config). Deliberately dependency-free: no plugins, no shared configs, so CI needs only `eslint`.
// Only rules that find real bugs; style is not enforced.
const browserGlobals = Object.fromEntries([
  'window', 'document', 'location', 'navigator', 'console', 'setTimeout', 'clearTimeout', 'setInterval',
  'clearInterval', 'requestAnimationFrame', 'cancelAnimationFrame', 'queueMicrotask', 'MutationObserver',
  'ResizeObserver', 'IntersectionObserver', 'MessageChannel', 'CSSStyleSheet', 'Element', 'Node', 'HTMLElement',
  'Event', 'CustomEvent', 'URL', 'URLSearchParams', 'Blob', 'FileReader', 'fetch', 'Response', 'Request',
  'Headers', 'performance', 'getComputedStyle', 'globalThis', 'self', 'Symbol', 'Map', 'Set', 'WeakMap',
  'WeakSet', 'Promise', 'CSS', 'scheduler', 'structuredClone', 'TextEncoder', 'TextDecoder', 'atob', 'btoa',
  'alert', 'confirm', 'prompt', 'DOMParser', 'Image', 'KeyboardEvent', 'MouseEvent', 'DocumentFragment',
].map((n) => [n, 'readonly']));

module.exports = [
  { ignores: ['dist/**', 'tests/**', 'docs/**', 'node_modules/**'] },
  {
    files: ['extension/**/*.js'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'script',
      globals: { ...browserGlobals, chrome: 'readonly', AD_STRONG: 'writable', AD_WEAK: 'writable' },
    },
    linterOptions: { reportUnusedDisableDirectives: true },
    rules: {
      'no-undef': 'error',
      'no-unused-vars': ['error', { args: 'none', caughtErrors: 'none' }],
      'no-redeclare': 'error',
      'no-dupe-keys': 'error',
      'no-dupe-args': 'error',
      'no-duplicate-case': 'error',
      'no-unreachable': 'error',
      'no-const-assign': 'error',
      'no-func-assign': 'error',
      'no-self-assign': 'error',
      'no-self-compare': 'error',
      'no-cond-assign': 'error',
      'no-constant-condition': ['error', { checkLoops: false }],
      'no-empty': ['error', { allowEmptyCatch: true }],
      'no-fallthrough': 'error',
      'no-loss-of-precision': 'error',
      'no-unsafe-finally': 'error',
      'no-unsafe-optional-chaining': 'error',
      'no-useless-escape': 'error',
      'no-shadow-restricted-names': 'error',
      'no-use-before-define': ['error', { functions: false, classes: true, variables: false }],
      'use-isnan': 'error',
      'valid-typeof': 'error',
      'require-atomic-updates': 'off',
      'no-async-promise-executor': 'error',
      'no-misleading-character-class': 'error',
      'no-prototype-builtins': 'error',
    },
  },
];
