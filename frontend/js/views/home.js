import { api, isAbort } from '../api.js';
import { recipeCard } from '../components/recipe-card.js';
import { debounce, h } from '../dom.js';
import { RECIPE_FORMS, countLabel } from '../format.js';
import { icon } from '../icons.js';
import { replaceHash } from '../router.js';
import { errorBlock, skeletonCards, stateBlock } from '../ui.js';

const SCOPES = [
  ['all', 'Wszędzie'],
  ['title', 'Nazwa'],
  ['ingredient', 'Składniki'],
];

export async function mount(ctx) {
  const scopeParam = ctx.query.get('scope');
  const state = {
    q: ctx.query.get('q') ?? '',
    scope: SCOPES.some(([value]) => value === scopeParam) ? scopeParam : 'all',
    category: Number.parseInt(ctx.query.get('category') ?? '', 10) || null,
  };
  let categories = [];
  let controller = null;
  ctx.onCleanup(() => controller?.abort());

  // ---------- elementy ----------
  const input = h('input', {
    class: 'input searchbar__input',
    type: 'search',
    id: 'recipe-search',
    name: 'q',
    placeholder: 'Szukaj przepisu…',
    autocomplete: 'off',
    enterkeyhint: 'search',
    maxlength: 100,
    value: state.q,
  });
  const clearButton = h(
    'button',
    { type: 'button', class: 'searchbar__clear', 'aria-label': 'Wyczyść wyszukiwanie' },
    icon('x'),
  );
  const searchForm = h(
    'form',
    { class: 'searchbar', role: 'search' },
    h('label', { class: 'sr-only', for: 'recipe-search' }, 'Szukaj przepisów'),
    h('span', { class: 'searchbar__icon' }, icon('search')),
    input,
    clearButton,
  );
  const scopeBar = h('div', { class: 'chips', role: 'group', 'aria-label': 'Gdzie szukać' });
  const categoryBar = h('div', { class: 'chips chips--scroll', role: 'group', 'aria-label': 'Kategorie' });
  const info = h('p', { class: 'result-info', role: 'status' });
  const results = h('div', { class: 'results' }, skeletonCards(6));

  ctx.root.append(
    h(
      'section',
      { class: 'page' },
      h(
        'header',
        { class: 'page-head' },
        h('p', { class: 'eyebrow' }, 'Twoja książka kucharska'),
        h('h1', null, 'Co dziś gotujemy?'),
      ),
      searchForm,
      scopeBar,
      categoryBar,
      info,
      results,
    ),
  );

  // ---------- rysowanie ----------
  const hasFilters = () => Boolean(state.q.trim() || state.category);

  function drawScopes() {
    scopeBar.hidden = !state.q.trim();
    scopeBar.replaceChildren(
      ...SCOPES.map(([value, label]) =>
        h(
          'button',
          {
            type: 'button',
            class: 'chip',
            'aria-pressed': String(state.scope === value),
            onclick: () => {
              state.scope = value;
              drawScopes();
              refresh();
            },
          },
          label,
        ),
      ),
    );
  }

  function drawCategories() {
    categoryBar.hidden = categories.length === 0;
    const chip = (label, id, count) =>
      h(
        'button',
        {
          type: 'button',
          class: 'chip',
          'aria-pressed': String(state.category === id),
          onclick: () => {
            state.category = state.category === id ? null : id;
            drawCategories();
            refresh();
          },
        },
        label,
        count != null ? h('span', { class: 'chip__count' }, count) : null,
      );
    categoryBar.replaceChildren(
      chip('Wszystkie', null, null),
      ...categories.map((category) => chip(category.name, category.id, category.recipe_count)),
    );
  }

  function resetFilters() {
    state.q = '';
    state.category = null;
    state.scope = 'all';
    input.value = '';
    syncUi();
    refresh();
  }

  function drawResults(recipes) {
    const q = state.q.trim();
    if (recipes.length === 0) {
      info.textContent = '';
      results.replaceChildren(
        hasFilters()
          ? stateBlock({
              iconName: 'search',
              title: 'Brak wyników',
              text: q
                ? `Nie znaleziono przepisów dla „${q}”. Sprawdź pisownię, wpisz inne słowo albo zmień kategorię.`
                : 'W tej kategorii nie ma jeszcze przepisów.',
              actions: [h('button', { type: 'button', class: 'btn btn--secondary', onclick: resetFilters }, 'Wyczyść filtry')],
            })
          : stateBlock({
              iconName: 'book',
              title: 'Twoja książka jest jeszcze pusta',
              text: 'Dodaj pierwszy przepis — wystarczy tytuł, a resztę uzupełnisz później.',
              actions: [h('a', { class: 'btn btn--primary', href: '#/recipe/new' }, 'Dodaj pierwszy przepis')],
            }),
      );
      return;
    }
    info.textContent = q
      ? `${countLabel(recipes.length, RECIPE_FORMS)} — od najtrafniejszych`
      : countLabel(recipes.length, RECIPE_FORMS);
    results.replaceChildren(h('div', { class: 'grid-cards' }, recipes.map((recipe) => recipeCard(recipe))));
  }

  function syncUi() {
    clearButton.hidden = !state.q;
    drawScopes();
    drawCategories();
  }

  function syncUrl() {
    const params = new URLSearchParams();
    if (state.q.trim()) params.set('q', state.q.trim());
    if (state.q.trim() && state.scope !== 'all') params.set('scope', state.scope);
    if (state.category) params.set('category', String(state.category));
    const text = params.toString();
    replaceHash(text ? `#/?${text}` : '#/');
  }

  async function load() {
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller;
    const q = state.q.trim();
    results.setAttribute('aria-busy', 'true');
    try {
      const recipes = await api.listRecipes(
        { q: q || null, scope: q && state.scope !== 'all' ? state.scope : null, category_id: state.category, limit: 500 },
        signal,
      );
      if (signal.aborted) return;
      drawResults(recipes);
    } catch (error) {
      if (isAbort(error)) return;
      info.textContent = '';
      results.replaceChildren(errorBlock(error, { onRetry: load }));
    } finally {
      if (!signal.aborted) results.removeAttribute('aria-busy');
    }
  }

  function refresh() {
    syncUrl();
    return load();
  }

  const refreshSoon = debounce(refresh, 300);
  ctx.onCleanup(() => refreshSoon.cancel());

  input.addEventListener('input', () => {
    state.q = input.value;
    clearButton.hidden = !state.q;
    scopeBar.hidden = !state.q.trim();
    refreshSoon();
  });
  searchForm.addEventListener('submit', (event) => {
    event.preventDefault();
    refreshSoon.cancel();
    refresh();
    input.blur(); // chowa klawiaturę, żeby było widać wyniki
  });
  clearButton.addEventListener('click', () => {
    input.value = '';
    state.q = '';
    syncUi();
    refreshSoon.cancel();
    refresh();
    input.focus();
  });

  // ---------- start ----------
  syncUi();
  try {
    // Kategorie i przepisy pobieramy równolegle (load() sam obsługuje swoje błędy).
    [categories] = await Promise.all([api.listCategories(ctx.signal), load()]);
  } catch (error) {
    if (isAbort(error)) return;
    results.replaceChildren(errorBlock(error, { onRetry: () => location.reload() }));
    return;
  }
  drawCategories();
}
