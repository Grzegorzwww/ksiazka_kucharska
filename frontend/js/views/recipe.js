import { api, isAbort } from '../api.js';
import { favoriteButton, recipeMedia, recipeMeta } from '../components/recipe-card.js';
import { h } from '../dom.js';
import { SERVING_FORMS, countLabel, formatAmount, formatDate } from '../format.js';
import { icon } from '../icons.js';
import { goBack } from '../router.js';
import { confirmDialog, errorBlock, loadingBlock, reportError, toast } from '../ui.js';

const MIN_SERVINGS = 1;
const MAX_SERVINGS = 100;

export async function mount(ctx) {
  const id = Number(ctx.params.id);

  async function load() {
    ctx.root.replaceChildren(loadingBlock('Ładowanie przepisu…'));
    try {
      const recipe = await api.getRecipe(id, ctx.signal);
      if (ctx.signal.aborted) return;
      ctx.root.replaceChildren(render(recipe));
    } catch (error) {
      if (isAbort(error)) return;
      ctx.root.replaceChildren(errorBlock(error, { onRetry: load }));
    }
  }

  function render(recipe) {
    ctx.setTitle(recipe.title);
    const baseServings = recipe.servings;
    let servings = baseServings;

    // ---------- zdjęcie i przyciski ----------
    const hero = h(
      'div',
      { class: 'hero' },
      recipeMedia(recipe, 'hero__media'),
      h(
        'div',
        { class: 'hero__bar' },
        h('button', { type: 'button', class: 'btn btn--icon btn--round-overlay', 'aria-label': 'Wróć', onclick: () => goBack('/') }, icon('back')),
        h(
          'div',
          { class: 'hero__actions' },
          h('a', { class: 'btn btn--icon btn--round-overlay', href: `#/recipe/${id}/edit`, 'aria-label': 'Edytuj przepis' }, icon('edit')),
          favoriteButton(recipe, { className: 'btn btn--icon btn--round-overlay fav-toggle' }),
        ),
      ),
    );

    // ---------- nagłówek ----------
    const meta = recipeMeta(recipe);
    const head = h(
      'header',
      { class: 'recipe__head' },
      recipe.categories.length
        ? h(
            'p',
            { class: 'recipe__categories' },
            recipe.categories.map((category) => h('a', { class: 'card__category', href: `#/?category=${category.id}` }, category.name)),
          )
        : null,
      h('h1', null, recipe.title),
      meta.length ? h('p', { class: 'card__meta recipe__meta' }, meta) : null,
      recipe.description ? h('p', { class: 'recipe__desc' }, recipe.description) : null,
    );

    // ---------- składniki ze skalowaniem porcji ----------
    const rows = recipe.ingredients.map((line) => {
      const qty = h('span', { class: 'ing__qty' });
      return {
        line,
        qty,
        el: h(
          'li',
          null,
          h(
            'label',
            { class: 'ing' },
            h('input', { type: 'checkbox', class: 'ing__check' }),
            h('span', { class: 'ing__box', 'aria-hidden': 'true' }, icon('check')),
            qty,
            h('span', { class: 'ing__name' }, line.name),
          ),
        ),
      };
    });

    const canScale = baseServings != null && rows.length > 0;
    const servingsValue = h('output', { class: 'servings__value', 'aria-live': 'polite' });
    const minus = h('button', { type: 'button', class: 'btn btn--icon btn--secondary', 'aria-label': 'Mniej porcji' }, icon('minus'));
    const plus = h('button', { type: 'button', class: 'btn btn--icon btn--secondary', 'aria-label': 'Więcej porcji' }, icon('plus'));
    const reset = h('button', { type: 'button', class: 'btn btn--ghost btn--small' }, 'Przywróć oryginalne porcje');

    function paint() {
      const factor = canScale ? servings / baseServings : 1;
      for (const row of rows) row.qty.textContent = formatAmount(row.line.quantity, row.line.unit, factor);
      if (!canScale) return;
      servingsValue.textContent = countLabel(servings, SERVING_FORMS);
      minus.disabled = servings <= MIN_SERVINGS;
      plus.disabled = servings >= MAX_SERVINGS;
      reset.hidden = servings === baseServings;
    }
    minus.addEventListener('click', () => {
      servings = Math.max(MIN_SERVINGS, servings - 1);
      paint();
    });
    plus.addEventListener('click', () => {
      servings = Math.min(MAX_SERVINGS, servings + 1);
      paint();
    });
    reset.addEventListener('click', () => {
      servings = baseServings;
      paint();
    });
    paint();

    const ingredientsPanel = h(
      'section',
      { class: 'panel recipe__ingredients', 'aria-labelledby': 'ingredients-title' },
      h('h2', { id: 'ingredients-title' }, 'Składniki'),
      canScale
        ? h(
            'div',
            { class: 'servings-control' },
            h('div', { class: 'servings', role: 'group', 'aria-label': 'Liczba porcji' }, minus, servingsValue, plus),
            reset,
          )
        : null,
      rows.length
        ? h('ul', { class: 'ingredients' }, rows.map((row) => row.el))
        : h('p', { class: 'muted' }, 'Nie dodano jeszcze składników.'),
    );

    // ---------- kroki i notatki ----------
    const method = h(
      'section',
      { class: 'recipe__method', 'aria-labelledby': 'steps-title' },
      h('h2', { id: 'steps-title' }, 'Przygotowanie'),
      recipe.steps.length
        ? h('ol', { class: 'steps' }, recipe.steps.map((text) => h('li', null, h('p', null, text))))
        : h('p', { class: 'muted' }, 'Nie dodano jeszcze kroków przygotowania.'),
      recipe.notes
        ? h('aside', { class: 'note', 'aria-labelledby': 'notes-title' }, h('h3', { id: 'notes-title' }, 'Notatki'), h('p', null, recipe.notes))
        : null,
    );

    // ---------- usuwanie ----------
    const deleteButton = h('button', { type: 'button', class: 'btn btn--danger-outline' }, icon('trash'), 'Usuń przepis');
    deleteButton.addEventListener('click', async () => {
      const confirmed = await confirmDialog({
        title: 'Usunąć przepis?',
        message: `Przepis „${recipe.title}” zostanie trwale usunięty razem ze zdjęciem. Tej operacji nie można cofnąć.`,
        confirmText: 'Usuń przepis',
      });
      if (!confirmed) return;
      deleteButton.disabled = true;
      try {
        await api.deleteRecipe(id);
        toast('Przepis został usunięty.', { type: 'success' });
        goBack('/');
      } catch (error) {
        deleteButton.disabled = false;
        reportError(error, 'Nie udało się usunąć przepisu.');
      }
    });

    return h(
      'article',
      { class: 'recipe' },
      hero,
      head,
      h('div', { class: 'recipe__columns' }, ingredientsPanel, method),
      h(
        'footer',
        { class: 'recipe__footer' },
        h('p', { class: 'muted' }, `Dodano ${formatDate(recipe.created_at)}`),
        deleteButton,
      ),
    );
  }

  await load();
}
