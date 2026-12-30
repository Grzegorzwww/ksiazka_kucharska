import { ApiError, api, isAbort } from '../api.js';
import { bindError } from '../components/form.js';
import { debounce, h, uid } from '../dom.js';
import { RECIPE_FORMS, countLabel } from '../format.js';
import { icon } from '../icons.js';
import { navigate } from '../router.js';
import { session } from '../state.js';
import { confirmDialog, errorBlock, loadingBlock, reportError, toast } from '../ui.js';

const FRIDGE_STORAGE_KEY = 'pk.fridge';

function iconButton(label, iconName, onclick, { action, className = 'btn btn--icon btn--ghost' } = {}) {
  return h('button', { type: 'button', class: className, 'aria-label': label, title: label, onclick, dataset: action ? { action } : null }, icon(iconName));
}

/** Mały formularz "pole + przycisk" z komunikatem błędu. */
function addForm({ label, placeholder, onSubmit, list, maxlength = 100 }) {
  const id = uid('add');
  const input = h('input', { class: 'input', id, type: 'text', placeholder, maxlength, autocomplete: 'off', enterkeyhint: 'done', list });
  const errorEl = h('p', { class: 'field__error', id: `${id}-error`, hidden: true });
  const setError = bindError(input, errorEl);
  const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, icon('plus'), 'Dodaj');
  const form = h(
    'form',
    { class: 'add-form', novalidate: true },
    h('label', { class: 'field__label', for: id }, label),
    h('div', { class: 'input-with-button' }, input, submit),
    errorEl,
  );
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const value = input.value.trim();
    if (!value) {
      setError('Wpisz nazwę.');
      input.focus();
      return;
    }
    setError(null);
    submit.disabled = true;
    try {
      await onSubmit(value);
      input.value = '';
    } catch (error) {
      if (error instanceof ApiError) setError(error.message);
      else reportError(error);
    } finally {
      submit.disabled = false;
      input.focus();
    }
  });
  return { form, input, setError };
}

export async function mount(ctx) {
  // ======================= KATEGORIE =======================
  let categories = [];
  const categoryList = h('ul', { class: 'manage-list' });
  const categoryBox = h('div', { class: 'manage-box' });

  function focusCategoryAction(id, ...actions) {
    for (const action of actions) {
      const button = categoryList.querySelector(`[data-id="${id}"] [data-action="${action}"]`);
      if (button && !button.disabled) {
        button.focus();
        return;
      }
    }
  }

  function categoryRow(category, index) {
    const li = h('li', { class: 'manage-item', dataset: { id: category.id } });

    const showView = () => {
      li.replaceChildren(
        h(
          'div',
          { class: 'manage-item__main' },
          h('span', { class: 'manage-item__name' }, category.name),
          h('span', { class: 'manage-item__count' }, countLabel(category.recipe_count, RECIPE_FORMS)),
        ),
        h(
          'div',
          { class: 'manage-item__tools' },
          (() => {
            const b = iconButton(`Przenieś kategorię „${category.name}” wyżej`, 'up', () => move(index, -1, category.id), { action: 'up' });
            b.disabled = index === 0;
            return b;
          })(),
          (() => {
            const b = iconButton(`Przenieś kategorię „${category.name}” niżej`, 'down', () => move(index, 1, category.id), { action: 'down' });
            b.disabled = index === categories.length - 1;
            return b;
          })(),
          iconButton(`Zmień nazwę kategorii „${category.name}”`, 'edit', showEdit, { action: 'edit' }),
          iconButton(`Usuń kategorię „${category.name}”`, 'trash', remove, { action: 'delete' }),
        ),
      );
    };

    const showEdit = () => {
      const inputId = uid('cat-name');
      const input = h('input', { class: 'input', id: inputId, type: 'text', maxlength: 60, value: category.name, autocomplete: 'off', 'aria-label': `Nowa nazwa kategorii „${category.name}”` });
      const errorEl = h('p', { class: 'field__error', id: `${inputId}-error`, hidden: true });
      const setError = bindError(input, errorEl);
      const save = h('button', { type: 'submit', class: 'btn btn--primary btn--small' }, 'Zapisz');
      const cancel = h('button', { type: 'button', class: 'btn btn--secondary btn--small', onclick: () => { showView(); focusCategoryAction(category.id, 'edit'); } }, 'Anuluj');
      const form = h('form', { class: 'manage-item__edit', novalidate: true }, input, h('div', { class: 'manage-item__edit-actions' }, save, cancel), errorEl);
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const name = input.value.trim();
        if (!name) {
          setError('Podaj nazwę kategorii.');
          input.focus();
          return;
        }
        save.disabled = true;
        try {
          const updated = await api.updateCategory(category.id, { name, sort_order: category.sort_order });
          Object.assign(category, updated);
          showView();
          focusCategoryAction(category.id, 'edit');
          toast('Nazwę kategorii zapisano.', { type: 'success' });
        } catch (error) {
          if (error instanceof ApiError) setError(error.message);
          else reportError(error);
          save.disabled = false;
          input.focus();
        }
      });
      form.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
          event.stopPropagation();
          cancel.click();
        }
      });
      li.replaceChildren(form);
      input.focus();
      input.select();
    };

    const remove = async () => {
      const count = category.recipe_count;
      const ok = await confirmDialog({
        title: `Usunąć kategorię „${category.name}”?`,
        message: count
          ? `Przepisy (${count}) pozostaną w książce, ale stracą przypisanie do tej kategorii.`
          : 'Tej operacji nie można cofnąć.',
        confirmText: 'Usuń kategorię',
      });
      if (!ok) return;
      try {
        await api.deleteCategory(category.id);
        categories = categories.filter((item) => item.id !== category.id);
        drawCategories();
        toast(`Usunięto kategorię „${category.name}”.`, { type: 'success' });
        categoryAdd.input.focus();
      } catch (error) {
        reportError(error, 'Nie udało się usunąć kategorii.');
      }
    };

    showView();
    return li;
  }

  let reordering = false;
  async function move(index, delta, id) {
    const target = index + delta;
    if (reordering || target < 0 || target >= categories.length) return;
    reordering = true;
    categoryList.setAttribute('aria-busy', 'true');
    const next = [...categories];
    [next[index], next[target]] = [next[target], next[index]];
    try {
      // Normalizujemy kolejność do 10, 20, 30… - działa też, gdy wartości były równe.
      for (let i = 0; i < next.length; i += 1) {
        const wanted = (i + 1) * 10;
        if (next[i].sort_order !== wanted) {
          await api.updateCategory(next[i].id, { name: next[i].name, sort_order: wanted });
          next[i].sort_order = wanted;
        }
      }
      categories = next;
      drawCategories();
      focusCategoryAction(id, delta < 0 ? 'up' : 'down', delta < 0 ? 'down' : 'up');
    } catch (error) {
      reportError(error, 'Nie udało się zmienić kolejności.');
      await loadCategories();
    } finally {
      reordering = false;
      categoryList.removeAttribute('aria-busy');
    }
  }

  function drawCategories() {
    categoryList.replaceChildren(...categories.map((category, index) => categoryRow(category, index)));
    categoryEmpty.hidden = categories.length > 0;
  }

  const categoryEmpty = h('p', { class: 'muted' }, 'Nie masz jeszcze kategorii. Dodaj pierwszą poniżej.');
  const categoryAdd = addForm({
    label: 'Nowa kategoria',
    placeholder: 'np. Zupy',
    maxlength: 60,
    onSubmit: async (name) => {
      const created = await api.createCategory(name);
      categories.push(created);
      drawCategories();
      toast(`Dodano kategorię „${created.name}”.`, { type: 'success' });
    },
  });
  categoryBox.append(categoryList, categoryEmpty, categoryAdd.form);

  async function loadCategories() {
    try {
      categories = await api.listCategories(ctx.signal);
      if (ctx.signal.aborted) return;
      categoryBox.replaceChildren(categoryList, categoryEmpty, categoryAdd.form);
      drawCategories();
    } catch (error) {
      if (isAbort(error)) return;
      categoryBox.replaceChildren(errorBlock(error, { onRetry: loadCategories }));
    }
  }

  // ======================= PODSTAWOWE SKŁADNIKI =======================
  let staples = [];
  const stapleList = h('ul', { class: 'chips' });
  const stapleEmpty = h('p', { class: 'muted' }, 'Lista jest pusta — każdy składnik będzie liczony jako brakujący, jeśli go nie wybierzesz.');
  const stapleBox = h('div', { class: 'manage-box' });
  const stapleSuggestions = h('datalist', { id: 'staple-suggestions' });

  let suggestToken = 0;
  const loadSuggestions = debounce(async (query) => {
    const mine = ++suggestToken;
    try {
      const found = await api.suggestIngredients(query || null, 8, ctx.signal);
      if (mine === suggestToken) stapleSuggestions.replaceChildren(...found.map((item) => h('option', { value: item.name })));
    } catch {
      // podpowiedzi są dodatkiem
    }
  }, 250);
  ctx.onCleanup(() => loadSuggestions.cancel());

  function drawStaples() {
    stapleEmpty.hidden = staples.length > 0;
    stapleList.replaceChildren(
      ...staples.map((item) =>
        h(
          'li',
          null,
          h(
            'span',
            { class: 'token' },
            item.name,
            h(
              'button',
              {
                type: 'button',
                class: 'token__remove',
                'aria-label': `Usuń z podstawowych składników: ${item.name}`,
                onclick: async () => {
                  const ok = await confirmDialog({
                    title: `Usunąć „${item.name}” z podstawowych składników?`,
                    message: 'Ten składnik znów będzie liczony jako brakujący w wyszukiwarce „Co mam w lodówce?”. Same przepisy nie zostaną zmienione.',
                    confirmText: 'Usuń z listy',
                  });
                  if (!ok) return;
                  try {
                    await api.removeStaple(item.ingredient_id);
                    staples = staples.filter((other) => other.ingredient_id !== item.ingredient_id);
                    drawStaples();
                    stapleAdd.input.focus();
                  } catch (error) {
                    reportError(error, 'Nie udało się usunąć składnika.');
                  }
                },
              },
              icon('x'),
            ),
          ),
        ),
      ),
    );
  }

  const stapleAdd = addForm({
    label: 'Dodaj podstawowy składnik',
    placeholder: 'np. sól, woda',
    list: 'staple-suggestions',
    onSubmit: async (name) => {
      try {
        const created = await api.addStaple(name);
        staples = [...staples, created].sort((a, b) => a.name.localeCompare(b.name, 'pl'));
        drawStaples();
        toast(`Dodano: ${created.name}`, { type: 'success' });
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) throw new ApiError(`„${name}” jest już na liście.`, { status: 409 });
        throw error;
      }
    },
  });
  stapleAdd.input.addEventListener('input', () => loadSuggestions(stapleAdd.input.value.trim()));
  stapleAdd.input.addEventListener('focus', () => loadSuggestions(stapleAdd.input.value.trim()));
  stapleBox.append(stapleList, stapleEmpty, stapleAdd.form, stapleSuggestions);

  async function loadStaples() {
    try {
      staples = await api.listStaples(ctx.signal);
      if (ctx.signal.aborted) return;
      stapleBox.replaceChildren(stapleList, stapleEmpty, stapleAdd.form, stapleSuggestions);
      drawStaples();
    } catch (error) {
      if (isAbort(error)) return;
      stapleBox.replaceChildren(errorBlock(error, { onRetry: loadStaples }));
    }
  }

  // ======================= KONTO =======================
  const statsLine = h('p', { class: 'muted' });
  const logoutButton = h('button', { type: 'button', class: 'btn btn--secondary' }, icon('logout'), 'Wyloguj się');
  logoutButton.addEventListener('click', async () => {
    logoutButton.disabled = true;
    try {
      await api.logout();
    } catch {
      // nawet gdy żądanie się nie powiedzie, kończymy sesję po stronie przeglądarki
    }
    session.user = null;
    try {
      sessionStorage.removeItem(FRIDGE_STORAGE_KEY);
    } catch {
      // brak dostępu do sessionStorage - nic do czyszczenia
    }
    navigate('/login', { replace: true });
  });

  async function loadStats() {
    try {
      const stats = await api.stats(ctx.signal);
      statsLine.textContent = `W książce: ${countLabel(stats.recipe_count, RECIPE_FORMS)}, w tym ulubionych: ${stats.favorite_count}.`;
    } catch {
      statsLine.textContent = '';
    }
  }

  // ======================= UKŁAD =======================
  const section = (id, title, description, ...children) =>
    h('section', { class: 'panel manage', 'aria-labelledby': id }, h('h2', { id }, title), description ? h('p', { class: 'muted' }, description) : null, ...children);

  categoryBox.replaceChildren(loadingBlock('Ładowanie kategorii…'));
  stapleBox.replaceChildren(loadingBlock('Ładowanie listy…'));

  ctx.root.append(
    h(
      'div',
      { class: 'page settings' },
      h('header', { class: 'page-head' }, h('p', { class: 'eyebrow' }, 'Porządki w książce'), h('h1', null, 'Ustawienia')),
      section('set-categories', 'Kategorie', 'Kategorie pomagają szybko znaleźć przepis. Kolejność tutaj jest kolejnością na stronie głównej.', categoryBox),
      section('set-staples', 'Podstawowe składniki', 'Te składniki zwykle masz w domu (np. sól, woda). W wyszukiwarce „Co mam w lodówce?” nie liczą się jako braki.', stapleBox),
      section('set-account', 'Konto', null, h('p', null, 'Zalogowano jako ', h('strong', null, session.user ?? '')), statsLine, h('div', { class: 'manage__actions' }, logoutButton)),
    ),
  );

  await Promise.all([loadCategories(), loadStaples(), loadStats()]);
}
