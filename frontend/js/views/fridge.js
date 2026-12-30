import { api, isAbort } from '../api.js';
import { recipeMedia } from '../components/recipe-card.js';
import { debounce, h } from '../dom.js';
import { RECIPE_FORMS, countLabel, formatAmount } from '../format.js';
import { icon } from '../icons.js';
import { errorBlock, loadingBlock, stateBlock } from '../ui.js';

const STORAGE_KEY = 'pk.fridge';
const MAX_ITEMS = 30;
const LETTER_OR_DIGIT = /[\p{L}\p{N}]/u;

function loadState() {
  const fallback = { items: [], mode: 'best', staples: true };
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null');
    if (!saved) return fallback;
    return {
      items: Array.isArray(saved.items) ? saved.items.filter((item) => typeof item === 'string').slice(0, MAX_ITEMS) : [],
      mode: saved.mode === 'contains' ? 'contains' : 'best',
      staples: saved.staples !== false,
    };
  } catch {
    return fallback;
  }
}

function saveState(state) {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // tryb prywatny / brak miejsca - lista po prostu nie przetrwa odświeżenia
  }
}

function missingLabel(item) {
  const amount = formatAmount(item.quantity, item.unit);
  return amount ? `${item.name} (${amount})` : item.name;
}

function matchCard(match) {
  const { recipe } = match;
  const bar = h('span', { class: 'meter__bar' });
  bar.style.width = `${match.match_percent}%`; // CSSOM - zgodne z CSP

  return h(
    'article',
    { class: 'match' },
    h(
      'a',
      { class: 'match__link', href: `#/recipe/${recipe.id}` },
      recipeMedia(recipe, 'match__media'),
      h(
        'div',
        { class: 'match__body' },
        h('h3', { class: 'match__title' }, recipe.title),
        h(
          'div',
          { class: 'match__score' },
          h('div', { class: 'meter', role: 'img', 'aria-label': `Dopasowanie: ${match.match_percent}%` }, bar),
          h('span', { class: 'match__percent' }, `${match.match_percent}%`),
        ),
        h('p', { class: 'match__count' }, `Masz ${match.available_count} z ${match.total_count} ${match.total_count === 1 ? 'składnika' : 'składników'}`),
      ),
    ),
    match.missing.length
      ? h(
          'div',
          { class: 'match__missing' },
          h('p', { class: 'match__label' }, 'Brakuje:'),
          h('ul', { class: 'chips' }, match.missing.map((item) => h('li', null, h('span', { class: 'chip chip--static chip--missing' }, missingLabel(item))))),
        )
      : h('p', { class: 'match__complete' }, icon('check'), 'Masz wszystkie składniki!'),
    match.available.length
      ? h(
          'details',
          { class: 'match__have' },
          h('summary', null, `Masz (${match.available.length})`),
          h('ul', { class: 'chips' }, match.available.map((name) => h('li', null, h('span', { class: 'chip chip--static chip--ok' }, name)))),
        )
      : null,
  );
}

export async function mount(ctx) {
  const state = loadState();
  let controller = null;
  let popular = [];
  let unknown = new Set(); // indeksy wpisów, których nie ma w żadnym przepisie
  ctx.onCleanup(() => controller?.abort());

  // ---------- dodawanie składników ----------
  const input = h('input', {
    class: 'input',
    id: 'fridge-input',
    type: 'text',
    list: 'fridge-suggestions',
    placeholder: 'np. jajka, mleko',
    autocomplete: 'off',
    enterkeyhint: 'done',
    maxlength: 200,
    'aria-describedby': 'fridge-hint fridge-error',
  });
  const suggestions = h('datalist', { id: 'fridge-suggestions' });
  const errorEl = h('p', { class: 'field__error', id: 'fridge-error', hidden: true });
  const addForm = h(
    'form',
    { class: 'input-with-button' },
    input,
    h('button', { type: 'submit', class: 'btn btn--primary' }, icon('plus'), 'Dodaj'),
  );

  let suggestToken = 0;
  const loadSuggestions = debounce(async (query) => {
    const mine = ++suggestToken;
    try {
      const found = await api.suggestIngredients(query || null, 8, ctx.signal);
      if (mine === suggestToken) suggestions.replaceChildren(...found.map((item) => h('option', { value: item.name })));
    } catch {
      // podpowiedzi są dodatkiem
    }
  }, 250);
  ctx.onCleanup(() => loadSuggestions.cancel());
  input.addEventListener('input', () => {
    errorEl.hidden = true;
    loadSuggestions(input.value.split(/[,;]/).pop().trim());
  });

  function showInputError(message) {
    errorEl.textContent = message;
    errorEl.hidden = false;
  }

  function addItems(text) {
    const parts = text.split(/[,;\n]+/).map((part) => part.trim()).filter(Boolean);
    const problems = [];
    for (const part of parts) {
      if (!LETTER_OR_DIGIT.test(part)) {
        problems.push(`„${part}” nie wygląda na nazwę składnika.`);
      } else if (part.length > 100) {
        problems.push('Nazwa składnika jest za długa (maks. 100 znaków).');
      } else if (state.items.some((item) => item.toLowerCase() === part.toLowerCase())) {
        // duplikat - pomijamy po cichu
      } else if (state.items.length >= MAX_ITEMS) {
        problems.push(`Możesz wybrać najwyżej ${MAX_ITEMS} składników.`);
        break;
      } else {
        state.items.push(part);
      }
    }
    if (problems.length) showInputError(problems[0]);
    else errorEl.hidden = true;
    changed();
  }

  addForm.addEventListener('submit', (event) => {
    event.preventDefault();
    if (!input.value.trim()) {
      showInputError('Wpisz nazwę składnika.');
      input.focus();
      return;
    }
    const text = input.value;
    input.value = '';
    addItems(text);
    input.focus();
  });

  // ---------- wybrane składniki ----------
  const tokens = h('ul', { class: 'chips', 'aria-label': 'Wybrane składniki' });
  const tokensHeading = h('h2', { class: 'section-title' });
  const clearAll = h('button', { type: 'button', class: 'btn btn--ghost btn--small' }, 'Wyczyść listę');
  clearAll.addEventListener('click', () => {
    state.items = [];
    changed();
    input.focus();
  });
  const selected = h('div', { class: 'fridge__selected' }, h('div', { class: 'fridge__selected-head' }, tokensHeading, clearAll), tokens);

  function drawTokens() {
    selected.hidden = state.items.length === 0;
    tokensHeading.textContent = `Masz w lodówce (${state.items.length})`;
    tokens.replaceChildren(
      ...state.items.map((item, index) =>
        h(
          'li',
          null,
          h(
            'span',
            { class: `token${unknown.has(index) ? ' token--unknown' : ''}`, title: unknown.has(index) ? 'Żaden przepis nie zawiera tego składnika' : null },
            item,
            h(
              'button',
              {
                type: 'button',
                class: 'token__remove',
                'aria-label': `Usuń składnik: ${item}`,
                onclick: () => {
                  state.items.splice(index, 1);
                  changed();
                  input.focus();
                },
              },
              icon('x'),
            ),
          ),
        ),
      ),
    );
  }

  // ---------- szybkie dodawanie ----------
  const quick = h('div', { class: 'fridge__quick' });
  function drawQuick() {
    const taken = new Set(state.items.map((item) => item.toLowerCase()));
    const options = popular.filter((name) => !taken.has(name.toLowerCase())).slice(0, 12);
    quick.hidden = options.length === 0;
    quick.replaceChildren(
      h('p', { class: 'field__hint' }, 'Szybkie dodawanie — składniki z Twoich przepisów:'),
      h('div', { class: 'chips chips--scroll' }, options.map((name) => h('button', { type: 'button', class: 'chip', onclick: () => addItems(name) }, icon('plus'), name))),
    );
  }

  // ---------- opcje ----------
  const modeOption = (value, title, hint) => {
    const id = `fridge-mode-${value}`;
    return h(
      'div',
      { class: 'segmented__option' },
      h('input', {
        type: 'radio',
        name: 'fridge-mode',
        id,
        value,
        checked: state.mode === value,
        onchange: () => {
          state.mode = value;
          changed({ rebuild: false });
        },
      }),
      h('label', { for: id }, h('span', { class: 'segmented__title' }, title), h('span', { class: 'segmented__hint' }, hint)),
    );
  };
  const modeSet = h(
    'fieldset',
    { class: 'segmented' },
    h('legend', null, 'Czego szukasz?'),
    h(
      'div',
      { class: 'segmented__group' },
      modeOption('best', 'Najlepsze dopasowanie', 'Także przepisy, do których czegoś brakuje'),
      modeOption('contains', 'Zawierają wszystko', 'Tylko przepisy z każdym z tych składników'),
    ),
  );

  const stapleHint = h('span', { class: 'switch__hint' }, 'Nie liczą się jako braki.');
  const stapleSwitch = h(
    'label',
    { class: 'switch' },
    h('input', {
      type: 'checkbox',
      checked: state.staples,
      onchange: (event) => {
        state.staples = event.target.checked;
        changed({ rebuild: false });
      },
    }),
    h('span', { class: 'switch__track', 'aria-hidden': 'true' }),
    h('span', { class: 'switch__text' }, h('span', { class: 'switch__title' }, 'Podstawowe składniki zawsze mam'), stapleHint),
  );

  // ---------- wyniki ----------
  const summary = h('p', { class: 'result-info', role: 'status' });
  const results = h('div', { class: 'fridge__results' });

  function renderIntro() {
    summary.textContent = '';
    results.replaceChildren(
      stateBlock({
        iconName: 'fridge',
        title: 'Zajrzyj do lodówki',
        text: 'Dodaj składniki, które masz w domu, a pokażę przepisy, które możesz z nich ugotować.',
      }),
    );
  }

  function renderResults(data) {
    unknown = new Set(data.query.map((item, index) => (item.recognized ? -1 : index)).filter((index) => index >= 0));
    drawTokens();

    const nodes = [];
    if (unknown.size) {
      const names = [...unknown].map((index) => state.items[index]).filter(Boolean);
      nodes.push(h('p', { class: 'notice' }, `Żaden przepis nie zawiera: ${names.join(', ')}. Pominięto ${names.length === 1 ? 'ten składnik' : 'te składniki'} w wyszukiwaniu.`));
    }
    if (data.results.length === 0) {
      const allUnknown = unknown.size === data.query.length;
      summary.textContent = 'Nie znaleziono przepisów.';
      nodes.push(
        stateBlock({
          iconName: 'search',
          title: 'Nic nie pasuje',
          text: allUnknown
            ? 'Żaden z wpisanych składników nie występuje w Twoich przepisach.'
            : state.mode === 'contains'
              ? 'Żaden przepis nie zawiera wszystkich wybranych składników. Spróbuj trybu „Najlepsze dopasowanie” albo usuń któryś składnik.'
              : 'Żaden przepis nie zawiera tych składników.',
          actions:
            state.mode === 'contains' && !allUnknown
              ? [
                  h(
                    'button',
                    {
                      type: 'button',
                      class: 'btn btn--primary',
                      onclick: () => {
                        state.mode = 'best';
                        modeSet.querySelector('#fridge-mode-best').checked = true;
                        changed({ rebuild: false });
                      },
                    },
                    'Pokaż najlepsze dopasowanie',
                  ),
                ]
              : [],
        }),
      );
    } else {
      summary.textContent = `${countLabel(data.results.length, RECIPE_FORMS)} — od najlepiej dopasowanych`;
      nodes.push(h('div', { class: 'match-list' }, data.results.map((match) => matchCard(match))));
    }
    results.replaceChildren(...nodes);
    stapleHint.textContent = data.staples.length
      ? `${data.staples.join(', ')} — nie liczą się jako braki.`
      : 'Wyłączone: sól, woda itp. liczą się jak zwykłe składniki.';
  }

  async function search() {
    controller?.abort();
    if (state.items.length === 0) {
      renderIntro();
      return;
    }
    controller = new AbortController();
    const { signal } = controller;
    if (!results.querySelector('.match-list')) results.replaceChildren(loadingBlock('Szukam przepisów…'));
    results.setAttribute('aria-busy', 'true');
    try {
      const data = await api.fridge({ ingredients: state.items, mode: state.mode, use_staples: state.staples }, signal);
      if (!signal.aborted) renderResults(data);
    } catch (error) {
      if (isAbort(error)) return;
      summary.textContent = '';
      results.replaceChildren(errorBlock(error, { onRetry: search }));
    } finally {
      if (!signal.aborted) results.removeAttribute('aria-busy');
    }
  }

  const searchSoon = debounce(search, 350);
  ctx.onCleanup(() => searchSoon.cancel());

  function changed({ rebuild = true } = {}) {
    saveState(state);
    if (rebuild) {
      unknown = new Set(); // indeksy przestają się zgadzać po zmianie listy
      drawTokens();
      drawQuick();
    }
    if (state.items.length === 0) {
      searchSoon.cancel();
      search();
    } else {
      searchSoon();
    }
  }

  // ---------- układ ----------
  ctx.root.append(
    h(
      'section',
      { class: 'page fridge' },
      h(
        'header',
        { class: 'page-head' },
        h('p', { class: 'eyebrow' }, 'Co ugotować?'),
        h('h1', null, 'Co mam w lodówce?'),
        h('p', { class: 'lead' }, 'Dodaj składniki, które masz w domu — podpowiem przepisy.'),
      ),
      h(
        'div',
        { class: 'field' },
        h('label', { class: 'field__label', for: 'fridge-input' }, 'Dodaj składnik'),
        h('p', { class: 'field__hint', id: 'fridge-hint' }, 'Możesz wpisać kilka naraz, oddzielając je przecinkami.'),
        addForm,
        errorEl,
        suggestions,
      ),
      quick,
      selected,
      h('div', { class: 'fridge__options' }, modeSet, stapleSwitch, h('a', { class: 'btn btn--ghost btn--small', href: '#/settings' }, 'Zmień listę podstawowych składników')),
      summary,
      results,
    ),
  );

  drawTokens();
  drawQuick();
  loadSuggestions('');
  renderIntro();

  // Popularne składniki - dodatek, nie blokują widoku.
  api
    .suggestIngredients(null, 20, ctx.signal)
    .then((found) => {
      popular = found.map((item) => item.name);
      drawQuick();
    })
    .catch(() => {});
  api
    .listStaples(ctx.signal)
    .then((staples) => {
      if (state.staples && staples.length) stapleHint.textContent = `${staples.map((item) => item.name).join(', ')} — nie liczą się jako braki.`;
    })
    .catch(() => {});

  if (state.items.length) await search();
}
