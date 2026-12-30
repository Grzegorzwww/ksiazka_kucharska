/* Punkt wejścia: nawigacja, sprawdzenie sesji, uruchomienie routera. */

import { api, setUnauthorizedHandler } from './api.js';
import { h } from './dom.js';
import { icon } from './icons.js';
import { currentPath, navigate, startRouter } from './router.js';
import { session } from './state.js';
import { errorBlock, toast } from './ui.js';

const main = document.getElementById('main');

const NAV_ITEMS = [
  { key: 'home', href: '#/', label: 'Przepisy', icon: 'book' },
  { key: 'fridge', href: '#/fridge', label: 'Lodówka', icon: 'fridge' },
  { key: 'add', href: '#/recipe/new', label: 'Dodaj', icon: 'plus' },
  { key: 'favorites', href: '#/favorites', label: 'Ulubione', icon: 'heart' },
  { key: 'settings', href: '#/settings', label: 'Ustawienia', icon: 'sliders' },
];

// Kolejność ma znaczenie: "/recipe/new" przed "/recipe/:id".
const ROUTES = [
  { path: '/login', public: true, chrome: 'none', title: 'Logowanie', load: () => import('./views/login.js') },
  { path: '/', nav: 'home', title: 'Przepisy', load: () => import('./views/home.js') },
  { path: '/recipe/new', nav: 'add', chrome: 'focus', title: 'Nowy przepis', load: () => import('./views/recipe-form.js') },
  { path: '/recipe/:id/edit', chrome: 'focus', title: 'Edycja przepisu', load: () => import('./views/recipe-form.js') },
  { path: '/recipe/:id', nav: 'home', title: 'Przepis', load: () => import('./views/recipe.js') },
  { path: '/fridge', nav: 'fridge', title: 'Co mam w lodówce?', load: () => import('./views/fridge.js') },
  { path: '/favorites', nav: 'favorites', title: 'Ulubione', load: () => import('./views/favorites.js') },
  { path: '/settings', nav: 'settings', title: 'Ustawienia', load: () => import('./views/settings.js') },
];
const NOT_FOUND = { title: 'Nie znaleziono strony', load: () => import('./views/not-found.js') };

function renderNav() {
  const nav = document.getElementById('tabbar');
  nav.replaceChildren(
    ...NAV_ITEMS.map((item) =>
      h(
        'a',
        { class: `tab${item.key === 'add' ? ' tab--add' : ''}`, href: item.href, dataset: { nav: item.key } },
        h('span', { class: item.key === 'add' ? 'tab__bubble' : 'tab__icon' }, icon(item.icon)),
        h('span', { class: 'tab__label' }, item.label),
      ),
    ),
  );
}

function markActiveTab(route) {
  for (const link of document.querySelectorAll('#tabbar .tab')) {
    if (link.dataset.nav === route.nav) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
}

function loginPath(hash) {
  return `/login?next=${encodeURIComponent(hash.replace(/^#/, ''))}`;
}

function beforeEach(route, { hash }) {
  if (!route.public && !session.user) return loginPath(hash);
  if (route.path === '/login' && session.user) return '/';
  return null;
}

setUnauthorizedHandler(() => {
  if (!session.user) return;
  session.user = null;
  toast('Sesja wygasła. Zaloguj się ponownie.', { type: 'error' });
  navigate(loginPath(currentPath()), { replace: true });
});

async function boot() {
  try {
    const me = await api.me();
    session.user = me.username;
  } catch (error) {
    if (error.status !== 401) {
      main.replaceChildren(errorBlock(error, { onRetry: boot }));
      return;
    }
  }
  await startRouter({ routes: ROUTES, notFound: NOT_FOUND, outlet: main, beforeEach, onNavigate: markActiveTab });
}

renderNav();
// Link "Przejdź do treści" nie może zmieniać hasha (routing), tylko przenosić fokus.
document.querySelector('[data-skip]')?.addEventListener('click', (event) => {
  event.preventDefault();
  main.focus();
});
boot();
