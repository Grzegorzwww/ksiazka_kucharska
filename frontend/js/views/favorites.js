import { api, isAbort } from '../api.js';
import { recipeCard } from '../components/recipe-card.js';
import { h } from '../dom.js';
import { RECIPE_FORMS, countLabel } from '../format.js';
import { errorBlock, loadingBlock, reportError, stateBlock, toast } from '../ui.js';

export async function mount(ctx) {
  const info = h('p', { class: 'result-info', role: 'status' });
  const list = h('div', { class: 'favorites__list' });
  ctx.root.append(
    h(
      'section',
      { class: 'page' },
      h('header', { class: 'page-head' }, h('p', { class: 'eyebrow' }, 'Twoje najlepsze'), h('h1', null, 'Ulubione przepisy')),
      info,
      list,
    ),
  );

  function drawEmpty() {
    info.textContent = '';
    list.replaceChildren(
      stateBlock({
        iconName: 'heart',
        title: 'Nie masz jeszcze ulubionych',
        text: 'Stuknij serduszko przy przepisie, a pojawi się tutaj.',
        actions: [h('a', { class: 'btn btn--primary', href: '#/' }, 'Przeglądaj przepisy')],
      }),
    );
  }

  function draw(recipes) {
    if (recipes.length === 0) {
      drawEmpty();
      return;
    }
    info.textContent = countLabel(recipes.length, RECIPE_FORMS);
    const grid = h('div', { class: 'grid-cards' });
    for (const recipe of recipes) {
      const card = recipeCard(recipe, {
        onFavoriteChange: (changed, isFavorite) => {
          if (isFavorite) return;
          card.remove();
          const left = grid.children.length;
          if (left === 0) drawEmpty();
          else info.textContent = countLabel(left, RECIPE_FORMS);
          toast(`Usunięto z ulubionych: ${changed.title}`, {
            action: {
              label: 'Cofnij',
              onClick: async () => {
                try {
                  await api.setFavorite(changed.id, true);
                  await load();
                } catch (error) {
                  reportError(error, 'Nie udało się przywrócić.');
                }
              },
            },
          });
        },
      });
      grid.append(card);
    }
    list.replaceChildren(grid);
  }

  async function load() {
    if (!list.children.length) list.replaceChildren(loadingBlock('Ładowanie ulubionych…'));
    try {
      const recipes = await api.listRecipes({ favorite: true, limit: 500 }, ctx.signal);
      if (!ctx.signal.aborted) draw(recipes);
    } catch (error) {
      if (isAbort(error)) return;
      info.textContent = '';
      list.replaceChildren(errorBlock(error, { onRetry: load }));
    }
  }

  await load();
}
