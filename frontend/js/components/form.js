/* Pomocnicy formularzy: pole z etykietą, podpowiedzią i błędem powiązanym przez ARIA. */

import { h, uid } from '../dom.js';

/** Podpina komunikat błędu do kontrolki (aria-invalid + aria-describedby). */
export function bindError(control, errorEl, hintId = null) {
  const set = (message) => {
    if (message) {
      errorEl.textContent = message;
      errorEl.hidden = false;
      control.setAttribute('aria-invalid', 'true');
      control.setAttribute('aria-describedby', [hintId, errorEl.id].filter(Boolean).join(' '));
    } else {
      errorEl.textContent = '';
      errorEl.hidden = true;
      control.removeAttribute('aria-invalid');
      if (hintId) control.setAttribute('aria-describedby', hintId);
      else control.removeAttribute('aria-describedby');
    }
  };
  control.addEventListener('input', () => {
    if (!errorEl.hidden) set(null);
  });
  return set;
}

/** field({ label, hint, required, control }) -> { el, control, setError } */
export function field({ label, hint, required = false, control }) {
  const id = uid('field');
  control.id = id;
  const hintId = hint ? `${id}-hint` : null;
  const errorEl = h('p', { class: 'field__error', id: `${id}-error`, hidden: true });
  if (required) control.setAttribute('required', '');
  if (hintId) control.setAttribute('aria-describedby', hintId);

  const el = h(
    'div',
    { class: 'field' },
    h(
      'label',
      { class: 'field__label', for: id },
      label,
      required ? h('span', { class: 'req', 'aria-hidden': 'true' }, '*') : null,
      required ? h('span', { class: 'sr-only' }, ' (wymagane)') : null,
    ),
    hint ? h('p', { class: 'field__hint', id: hintId }, hint) : null,
    control,
    errorEl,
  );
  return { el, control, setError: bindError(control, errorEl, hintId) };
}

/** Pole <textarea> rośnie wraz z treścią (zmiana przez CSSOM - zgodna z CSP). */
export function autoGrow(textarea) {
  const resize = () => {
    textarea.style.height = 'auto';
    // Element ukryty lub jeszcze niepodłączony ma scrollHeight 0 - zostawiamy wysokość z CSS.
    if (textarea.scrollHeight > 0) textarea.style.height = `${textarea.scrollHeight + 2}px`;
  };
  textarea.addEventListener('input', resize);
  requestAnimationFrame(resize);
  return resize;
}
