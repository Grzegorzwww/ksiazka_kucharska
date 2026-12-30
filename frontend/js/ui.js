/* Elementy interfejsu wspólne dla widoków: toasty, potwierdzenia, stany ładowania/pusty/błąd. */

import { h, uid } from './dom.js';
import { icon } from './icons.js';
import { ApiError, MESSAGES, isAbort } from './api.js';

// ---------- Toasty ----------

export function toast(message, { type = 'info', timeout, action } = {}) {
  const region = document.getElementById('toasts');
  if (!region) return;
  const delay = timeout ?? (type === 'error' ? 7000 : action ? 8000 : 4000);

  const el = h('div', { class: `toast toast--${type}`, role: type === 'error' ? 'alert' : 'status' }, h('span', null, message));
  const remove = () => el.remove();
  if (action) {
    el.append(
      h(
        'button',
        {
          type: 'button',
          class: 'toast__action',
          onclick: () => {
            remove();
            action.onClick();
          },
        },
        action.label,
      ),
    );
  }
  region.append(el);
  while (region.children.length > 3) region.firstElementChild.remove();
  setTimeout(remove, delay);
}

/** Pokazuje błąd z API (pomija anulowane żądania). */
export function reportError(error, prefix = '') {
  if (isAbort(error)) return;
  const message = error instanceof ApiError ? error.message : MESSAGES.generic;
  toast(prefix ? `${prefix} ${message}` : message, { type: 'error' });
}

// ---------- Okno potwierdzenia ----------

export function confirmDialog({
  title,
  message,
  confirmText = 'Usuń',
  cancelText = 'Anuluj',
  danger = true,
}) {
  return new Promise((resolve) => {
    const titleId = uid('dialog-title');
    const textId = uid('dialog-text');
    let result = false;

    const dialog = h(
      'dialog',
      { class: 'dialog', 'aria-labelledby': titleId, 'aria-describedby': textId },
      h(
        'div',
        { class: 'dialog__body' },
        h('h2', { id: titleId }, title),
        h('p', { id: textId }, message),
        h(
          'div',
          { class: 'dialog__actions' },
          h(
            'button',
            {
              type: 'button',
              class: `btn ${danger ? 'btn--danger' : 'btn--primary'}`,
              onclick: () => {
                result = true;
                dialog.close();
              },
            },
            confirmText,
          ),
          // Fokus startowy na "Anuluj" - przypadkowe Enter nie usunie danych.
          h('button', { type: 'button', class: 'btn btn--secondary', autofocus: true, onclick: () => dialog.close() }, cancelText),
        ),
      ),
    );
    dialog.addEventListener('close', () => {
      dialog.remove();
      resolve(result);
    });
    // Kliknięcie w tło (poza treścią) zamyka okno bez potwierdzenia.
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
    });
    document.body.append(dialog);
    dialog.showModal();
  });
}

// ---------- Stany ----------

export function skeletonCards(count = 6) {
  return h(
    'div',
    { class: 'grid-cards', 'aria-hidden': 'true' },
    Array.from({ length: count }, () => h('div', { class: 'skeleton skeleton--card' })),
  );
}

export function loadingBlock(text = 'Ładowanie…') {
  return h('div', { class: 'loading', role: 'status' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), h('span', null, text));
}

export function stateBlock({ iconName = 'book', title, text, actions = [], variant = '' }) {
  return h(
    'div',
    { class: `state ${variant ? `state--${variant}` : ''}` },
    h('div', { class: 'state__icon' }, icon(iconName)),
    h('h2', null, title),
    text ? h('p', { class: 'state__text' }, text) : null,
    actions.length ? h('div', { class: 'state__actions' }, actions) : null,
  );
}

export function errorBlock(error, { onRetry } = {}) {
  const offline = error instanceof ApiError && error.status === 0;
  const notFound = error instanceof ApiError && error.status === 404;
  const message = error instanceof ApiError ? error.message : MESSAGES.generic;
  return stateBlock({
    iconName: offline ? 'wifi' : 'alert',
    title: offline ? 'Brak połączenia' : notFound ? 'Nie znaleziono' : 'Coś poszło nie tak',
    text: message,
    variant: 'error',
    actions: [
      onRetry && !notFound ? h('button', { type: 'button', class: 'btn btn--primary', onclick: onRetry }, 'Spróbuj ponownie') : null,
      notFound ? h('a', { class: 'btn btn--primary', href: '#/' }, 'Wróć do przepisów') : null,
    ],
  });
}

/** Nie udało się wczytać modułu widoku - zwykle karta ma starą wersję aplikacji. */
export function moduleErrorBlock() {
  const reload = () => location.reload();
  if (navigator.onLine === false) return errorBlock(new ApiError(MESSAGES.network), { onRetry: reload });
  return stateBlock({
    iconName: 'alert',
    title: 'Odśwież aplikację',
    text: 'Prawdopodobnie pojawiła się nowa wersja aplikacji. Odśwież stronę, aby ją wczytać.',
    variant: 'error',
    actions: [h('button', { type: 'button', class: 'btn btn--primary', onclick: reload }, 'Odśwież stronę')],
  });
}

/** Tworzy przycisk-link prowadzący do podanego adresu hash. */
export function linkButton(label, href, variant = 'primary') {
  return h('a', { class: `btn btn--${variant}`, href }, label);
}
