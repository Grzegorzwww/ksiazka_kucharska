/* Karta przepisu, zdjęcie z zapasowym obrazkiem i przycisk "ulubione". */

import { api } from '../api.js';
import { h } from '../dom.js';
import { SERVING_FORMS, countLabel, formatDuration } from '../format.js';
import { icon } from '../icons.js';
import { reportError } from '../ui.js';

export function placeholder() {
  return h('div', { class: 'placeholder' }, icon('utensils'));
}

/** Zdjęcie przepisu; gdy brak pliku lub nie da się go wczytać - ozdobny placeholder. */
export function recipeMedia(recipe, className = 'card__media') {
  const box = h('div', { class: className });
  if (recipe.image_url) {
    const img = h('img', { src: recipe.image_url, alt: '', loading: 'lazy', decoding: 'async' });
    img.addEventListener('error', () => box.replaceChildren(placeholder()), { once: true });
    box.append(img);
  } else {
    box.append(placeholder());
  }
  return box;
}

export function favoriteButton(recipe, { className = 'fav-btn', onChange } = {}) {
  let busy = false;
  const button = h(
    'button',
    { type: 'button', class: className, 'aria-label': `Ulubione: ${recipe.title}` },
    icon('heart'),
  );
  const paint = () => button.setAttribute('aria-pressed', String(Boolean(recipe.is_favorite)));
  paint();

  button.addEventListener('click', async () => {
    if (busy) return;
    busy = true;
    const next = !recipe.is_favorite;
    recipe.is_favorite = next; // aktualizacja od razu, cofana przy błędzie
    paint();
    try {
      await api.setFavorite(recipe.id, next);
      onChange?.(recipe, next);
    } catch (error) {
      recipe.is_favorite = !next;
      paint();
      reportError(error, 'Nie udało się zmienić ulubionych.');
    } finally {
      busy = false;
    }
  });
  return button;
}

export function recipeMeta(recipe) {
  const items = [];
  if (recipe.preparation_time != null) {
    items.push(h('span', { class: 'meta-item' }, icon('clock'), formatDuration(recipe.preparation_time)));
  }
  if (recipe.servings != null) {
    items.push(h('span', { class: 'meta-item' }, icon('users'), countLabel(recipe.servings, SERVING_FORMS)));
  }
  return items;
}

export function recipeCard(recipe, { onFavoriteChange, level = 2 } = {}) {
  const meta = recipeMeta(recipe);
  return h(
    'article',
    { class: 'card' },
    h(
      'a',
      { class: 'card__link', href: `#/recipe/${recipe.id}` },
      recipeMedia(recipe),
      h(
        'div',
        { class: 'card__body' },
        recipe.categories.length ? h('span', { class: 'card__category' }, recipe.categories.map((category) => category.name).join(' · ')) : null,
        h(`h${level}`, { class: 'card__title' }, recipe.title),
        meta.length ? h('p', { class: 'card__meta' }, meta) : null,
      ),
    ),
    favoriteButton(recipe, { onChange: onFavoriteChange }),
  );
}

/** Kafelek galerii: samo zdjęcie z tytułem na dole. */
export function photoTile(recipe) {
  return h(
    'a',
    { class: 'tile', href: `#/recipe/${recipe.id}` },
    recipeMedia(recipe, 'tile__media'),
    h('span', { class: 'tile__title' }, recipe.title),
  );
}
