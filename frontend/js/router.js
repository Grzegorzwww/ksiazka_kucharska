/* Prosty router oparty na hashu (#/sciezka?zapytanie).
 *
 * Widok to moduł eksportujący `async function mount(ctx)`, gdzie ctx zawiera:
 *   root        - kontener, do którego widok renderuje treść
 *   params      - parametry ścieżki (np. { id: "5" })
 *   query       - URLSearchParams
 *   signal      - AbortSignal anulowany przy opuszczeniu widoku (przekaż do api.*)
 *   setTitle    - ustawia tytuł karty
 *   onCleanup   - rejestruje funkcję sprzątającą wywoływaną przy opuszczeniu
 *   setGuard    - rejestruje async () => boolean; false blokuje opuszczenie (niezapisane zmiany)
 *
 * Funkcje czyste (compileRoutes, matchRoute, parseHash) są testowane w tests/frontend/. */

import { isAbort } from './api.js';
import { errorBlock, moduleErrorBlock } from './ui.js';

export function compileRoutes(defs) {
  return defs.map((def) => {
    const keys = [];
    const pattern = def.path.replace(/:([a-zA-Z]+)/g, (_, key) => {
      keys.push(key);
      return key === 'id' ? '(\\d+)' : '([^/]+)';
    });
    return { ...def, keys, regex: new RegExp(`^${pattern}$`) };
  });
}

export function matchRoute(routes, path) {
  for (const route of routes) {
    const match = route.regex.exec(path);
    if (!match) continue;
    try {
      const params = Object.fromEntries(route.keys.map((key, i) => [key, decodeURIComponent(match[i + 1])]));
      return { route, params };
    } catch {
      return null; // błędne kodowanie procentowe
    }
  }
  return null;
}

export function parseHash(hash) {
  const raw = hash.startsWith('#') ? hash.slice(1) : hash;
  const queryStart = raw.indexOf('?');
  const path = queryStart === -1 ? raw : raw.slice(0, queryStart);
  const search = queryStart === -1 ? '' : raw.slice(queryStart + 1);
  return { path: path || '/', query: new URLSearchParams(search) };
}

// ---------- Stan routera ----------

let config = null;
let compiled = [];
let current = null; // { hash, route, controller, cleanups, guard }
let currentHash = null;
let token = 0;
let linkNavigation = false;
let replaceNavigation = false;
let navCount = 0;
const scrollPositions = new Map();

export function startRouter(options) {
  config = options;
  compiled = compileRoutes(options.routes);
  // Klik w link wewnętrzny = nowa nawigacja (przewijamy na górę); cofnięcie = przywracamy pozycję.
  document.addEventListener(
    'click',
    (event) => {
      if (event.target.closest?.('a[href^="#/"]')) linkNavigation = true;
    },
    true,
  );
  window.addEventListener('hashchange', handle);
  return handle();
}

export function navigate(path, { replace = false } = {}) {
  const hash = `#${path}`;
  if (replace) {
    replaceNavigation = true;
    location.replace(hash);
  } else {
    location.hash = hash;
  }
}

/** Zmiana adresu bez ponownego montowania widoku (np. filtry na stronie głównej). */
export function replaceHash(hash) {
  history.replaceState(null, '', hash);
  currentHash = hash;
  if (current) current.hash = hash;
}

export function goBack(fallback = '/') {
  if (navCount > 0) history.back();
  else navigate(fallback, { replace: true });
}

export function currentPath() {
  return currentHash ?? location.hash ?? '#/';
}

function teardown() {
  if (!current) return;
  current.controller.abort();
  for (const fn of current.cleanups.splice(0)) {
    try {
      fn();
    } catch {
      // sprzątanie nie może blokować nawigacji
    }
  }
  current = null;
}

async function handle() {
  const hash = location.hash || '#/';
  if (hash === currentHash) return;
  const myToken = ++token;

  if (current?.guard) {
    const allowed = await current.guard();
    if (myToken !== token) return;
    if (!allowed) {
      history.replaceState(null, '', currentHash);
      return;
    }
  }

  if (currentHash != null) scrollPositions.set(currentHash, window.scrollY);
  const fresh = linkNavigation;
  linkNavigation = false;
  const replaced = replaceNavigation;
  replaceNavigation = false;
  teardown();

  const { path, query } = parseHash(hash);
  const matched = matchRoute(compiled, path) ?? { route: config.notFound, params: {} };
  const redirect = config.beforeEach?.(matched.route, { path, query, hash });
  if (redirect) {
    navigate(redirect, { replace: true });
    return;
  }

  if (currentHash != null && fresh && !replaced) navCount += 1;
  currentHash = hash;

  const { route, params } = matched;
  const controller = new AbortController();
  const view = { hash, route, controller, cleanups: [], guard: null };
  current = view;

  // Własny kontener: spóźniony zapis starego widoku trafia do odłączonego elementu.
  const container = document.createElement('div');
  container.className = 'view';
  config.outlet.replaceChildren(container);
  document.body.dataset.chrome = route.chrome ?? 'full';
  config.onNavigate?.(route);

  const setTitle = (title) => {
    document.title = title ? `${title} · Książka Kucharska` : 'Książka Kucharska';
  };
  setTitle(route.title);

  const ctx = {
    root: container,
    params,
    query,
    signal: controller.signal,
    route,
    setTitle,
    onCleanup: (fn) => view.cleanups.push(fn),
    setGuard: (fn) => {
      view.guard = fn;
    },
  };

  // Błąd samego import() widoku (brak pliku, niezgodne wersje modułów, sieć) - osobny komunikat.
  let module;
  try {
    module = await route.load();
  } catch (error) {
    if (isAbort(error) || myToken !== token) return;
    console.error(error);
    container.replaceChildren(moduleErrorBlock());
    return;
  }
  if (myToken !== token) return;

  try {
    await module.mount(ctx);
  } catch (error) {
    if (isAbort(error) || myToken !== token) return;
    console.error(error);
    container.replaceChildren(errorBlock(error, { onRetry: () => location.reload() }));
    return;
  }
  if (myToken !== token) return;

  window.scrollTo(0, fresh ? 0 : (scrollPositions.get(hash) ?? 0));
  // Fokus na treść (czytniki ekranu zapowiadają nowy widok), chyba że widok sam ustawił fokus na polu.
  if (!config.outlet.contains(document.activeElement)) config.outlet.focus({ preventScroll: true });
}
