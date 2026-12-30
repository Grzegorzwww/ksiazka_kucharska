/* Minimalny helper do budowania DOM.
 *
 * Wszystkie dane (tytuły, składniki, notatki) trafiają do węzłów tekstowych,
 * nigdy do innerHTML - to wyklucza XSS. Atrybut "style" jest celowo
 * nieobsługiwany: CSP (style-src 'self') zablokowałby go. */

export function h(tag, props = null, ...children) {
  const el = document.createElement(tag);
  let value;
  let checked;
  if (props) {
    for (const [key, val] of Object.entries(props)) {
      if (val == null || val === false) continue;
      if (key === 'class') el.className = val;
      else if (key === 'dataset') Object.assign(el.dataset, val);
      else if (key.startsWith('on') && typeof val === 'function') el.addEventListener(key.slice(2), val);
      else if (key === 'value') value = val;
      else if (key === 'checked') checked = val;
      else el.setAttribute(key, val === true ? '' : String(val));
    }
  }
  append(el, children);
  // value i checked ustawiane po dodaniu dzieci (ważne dla <select>)
  if (value !== undefined) el.value = value;
  if (checked !== undefined) el.checked = Boolean(checked);
  return el;
}

export function append(parent, children) {
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue;
    parent.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return parent;
}

export function clear(el) {
  el.replaceChildren();
  return el;
}

let idCounter = 0;
export function uid(prefix = 'id') {
  idCounter += 1;
  return `${prefix}-${idCounter}`;
}

export function debounce(fn, delay) {
  let timer = null;
  const wrapped = (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
  wrapped.cancel = () => clearTimeout(timer);
  return wrapped;
}
