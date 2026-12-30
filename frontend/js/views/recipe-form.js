import { ApiError, api, isAbort } from '../api.js';
import { autoGrow, bindError, field } from '../components/form.js';
import { placeholder } from '../components/recipe-card.js';
import { debounce, h, uid } from '../dom.js';
import { parseQuantity } from '../format.js';
import { icon } from '../icons.js';
import { goBack, navigate } from '../router.js';
import { confirmDialog, errorBlock, loadingBlock, reportError, toast } from '../ui.js';

const UNITS = ['g', 'kg', 'ml', 'l', 'szt.', 'łyżka', 'łyżeczka', 'szklanka', 'szczypta', 'ząbek', 'plaster', 'kromka', 'garść', 'kostka', 'puszka', 'opakowanie', 'pęczek', 'liść', 'gałązka'];
const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const LETTER_OR_DIGIT = /[\p{L}\p{N}]/u;

function quantityToInput(quantity) {
  return quantity == null ? '' : String(Math.round(quantity * 10000) / 10000).replace('.', ',');
}

/** Pole błędu dla pojedynczej kontrolki w wierszu (bez etykiety - wiersze mają aria-label). */
function inlineError(control) {
  const errorEl = h('p', { class: 'field__error', id: uid('row-error'), hidden: true });
  return { errorEl, set: bindError(control, errorEl) };
}

export async function mount(ctx) {
  const editId = ctx.params.id ? Number(ctx.params.id) : null;

  ctx.root.append(loadingBlock(editId ? 'Ładowanie przepisu…' : 'Ładowanie…'));
  let categories;
  let recipe = null;
  try {
    [categories, recipe] = await Promise.all([
      api.listCategories(ctx.signal),
      editId ? api.getRecipe(editId, ctx.signal) : Promise.resolve(null),
    ]);
  } catch (error) {
    if (isAbort(error)) return;
    ctx.root.replaceChildren(errorBlock(error, { onRetry: () => location.reload() }));
    return;
  }
  ctx.setTitle(editId ? 'Edycja przepisu' : 'Nowy przepis');

  // ---------- stan ----------
  let dirty = false;
  let saving = false;
  let newFile = null;
  let previewUrl = null;
  let removeImage = false;
  const ingredientRows = [];
  const stepRows = [];

  // ---------- pola podstawowe ----------
  const titleField = field({
    label: 'Tytuł przepisu',
    required: true,
    control: h('input', { class: 'input', type: 'text', maxlength: 150, autocomplete: 'off', enterkeyhint: 'next', value: recipe?.title }),
  });
  const descriptionField = field({
    label: 'Krótki opis',
    hint: 'Opcjonalnie — kilka zdań o daniu.',
    control: h('textarea', { class: 'textarea', rows: 3, maxlength: 2000, value: recipe?.description }),
  });
  autoGrow(descriptionField.control);
  const categoryField = field({
    label: 'Kategoria',
    control: h(
      'select',
      { class: 'select', value: recipe?.category ? String(recipe.category.id) : '' },
      h('option', { value: '' }, 'Bez kategorii'),
      categories.map((category) => h('option', { value: String(category.id) }, category.name)),
    ),
  });
  const timeField = field({
    label: 'Czas (minuty)',
    control: h('input', { class: 'input', type: 'number', inputmode: 'numeric', min: 0, max: 10080, step: 1, placeholder: 'np. 45', value: recipe?.preparation_time }),
  });
  const servingsField = field({
    label: 'Liczba porcji',
    control: h('input', { class: 'input', type: 'number', inputmode: 'numeric', min: 1, max: 100, step: 1, placeholder: 'np. 4', value: recipe?.servings }),
  });
  const notesField = field({
    label: 'Notatki',
    hint: 'Wskazówki, zamienniki, przechowywanie…',
    control: h('textarea', { class: 'textarea', rows: 3, maxlength: 5000, value: recipe?.notes }),
  });
  autoGrow(notesField.control);

  const favorite = h('input', { type: 'checkbox', checked: recipe?.is_favorite });
  const favoriteSwitch = h(
    'label',
    { class: 'switch' },
    favorite,
    h('span', { class: 'switch__track', 'aria-hidden': 'true' }),
    h('span', { class: 'switch__text' }, h('span', { class: 'switch__title' }, 'Ulubiony przepis')),
  );

  // ---------- zdjęcie ----------
  const fileInput = h('input', { type: 'file', id: 'recipe-photo', class: 'sr-only', accept: IMAGE_TYPES.join(',') });
  const photoPreview = h('div', { class: 'photo__preview' });
  const photoLabelText = h('span', null, 'Dodaj zdjęcie');
  const photoPick = h('label', { class: 'btn btn--secondary', for: 'recipe-photo' }, icon('camera'), photoLabelText);
  const photoRemove = h('button', { type: 'button', class: 'btn btn--ghost' }, icon('trash'), 'Usuń zdjęcie');
  const photoErrorEl = h('p', { class: 'field__error', id: 'recipe-photo-error', hidden: true });
  const setPhotoError = bindError(fileInput, photoErrorEl);

  function paintPhoto() {
    const url = previewUrl ?? (removeImage ? null : recipe?.image_url);
    photoPreview.replaceChildren(
      url ? h('img', { src: url, alt: 'Podgląd zdjęcia przepisu' }) : h('div', { class: 'photo__empty' }, placeholder(), h('span', null, 'Brak zdjęcia')),
    );
    photoLabelText.textContent = url ? 'Zmień zdjęcie' : 'Dodaj zdjęcie';
    photoRemove.hidden = !url;
  }
  function dropPreview() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  ctx.onCleanup(dropPreview);

  fileInput.addEventListener('change', () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    if (file.type && !IMAGE_TYPES.includes(file.type)) {
      setPhotoError('Wybierz zdjęcie w formacie JPEG, PNG lub WebP.');
      fileInput.value = '';
      return;
    }
    setPhotoError(null);
    dropPreview();
    newFile = file;
    previewUrl = URL.createObjectURL(file);
    removeImage = false;
    dirty = true;
    paintPhoto();
  });
  photoRemove.addEventListener('click', () => {
    dropPreview();
    newFile = null;
    fileInput.value = '';
    removeImage = Boolean(recipe?.image_url);
    dirty = true;
    setPhotoError(null);
    paintPhoto();
    photoPick.focus();
  });
  paintPhoto();

  // ---------- składniki ----------
  const ingredientList = h('ul', { class: 'rows' });
  const suggestions = h('datalist', { id: 'ingredient-suggestions' });
  const unitSuggestions = h('datalist', { id: 'unit-suggestions' }, UNITS.map((unit) => h('option', { value: unit })));

  let suggestToken = 0;
  const loadSuggestions = debounce(async (query) => {
    const mine = ++suggestToken;
    try {
      const found = await api.suggestIngredients(query || null, 8, ctx.signal);
      if (mine === suggestToken) suggestions.replaceChildren(...found.map((item) => h('option', { value: item.name })));
    } catch {
      // podpowiedzi są dodatkiem - ich brak nie przeszkadza w pracy
    }
  }, 250);
  ctx.onCleanup(() => loadSuggestions.cancel());
  loadSuggestions('');

  function renumber() {
    ingredientRows.forEach((row, index) => {
      const n = index + 1;
      row.name.setAttribute('aria-label', `Składnik ${n}: nazwa`);
      row.qty.setAttribute('aria-label', `Składnik ${n}: ilość`);
      row.unit.setAttribute('aria-label', `Składnik ${n}: jednostka`);
      row.remove.setAttribute('aria-label', `Usuń składnik ${n}`);
    });
    stepRows.forEach((row, index) => {
      const n = index + 1;
      row.text.setAttribute('aria-label', `Krok ${n}`);
      row.up.setAttribute('aria-label', `Przenieś krok ${n} wyżej`);
      row.down.setAttribute('aria-label', `Przenieś krok ${n} niżej`);
      row.remove.setAttribute('aria-label', `Usuń krok ${n}`);
      row.up.disabled = index === 0;
      row.down.disabled = index === stepRows.length - 1;
    });
  }

  function addIngredientRow(data = {}, { focus = false } = {}) {
    const name = h('input', { class: 'input', type: 'text', list: 'ingredient-suggestions', maxlength: 100, placeholder: 'Składnik, np. mąka pszenna', autocomplete: 'off', enterkeyhint: 'next', value: data.name });
    const qty = h('input', { class: 'input', type: 'text', inputmode: 'decimal', maxlength: 10, placeholder: 'Ilość', autocomplete: 'off', enterkeyhint: 'next', value: quantityToInput(data.quantity) });
    const unit = h('input', { class: 'input', type: 'text', list: 'unit-suggestions', maxlength: 20, placeholder: 'Jednostka', autocomplete: 'off', enterkeyhint: 'next', value: data.unit });
    const remove = h('button', { type: 'button', class: 'btn btn--icon btn--ghost' }, icon('trash'));
    const nameError = inlineError(name);
    const qtyError = inlineError(qty);
    const unitError = inlineError(unit);
    const el = h(
      'li',
      { class: 'row row--ingredient' },
      h('div', { class: 'row__name' }, name),
      h('div', { class: 'row__qty' }, qty),
      h('div', { class: 'row__unit' }, unit),
      h('div', { class: 'row__tools' }, remove),
      h('div', { class: 'row__errors' }, nameError.errorEl, qtyError.errorEl, unitError.errorEl),
    );
    const row = { el, name, qty, unit, remove, setError: { name: nameError.set, quantity: qtyError.set, unit: unitError.set } };
    ingredientRows.push(row);
    ingredientList.append(el);

    name.addEventListener('input', () => loadSuggestions(name.value.trim()));
    name.addEventListener('focus', () => loadSuggestions(name.value.trim()));
    const next = (from, to) =>
      from.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter') return;
        event.preventDefault();
        to();
      });
    next(name, () => qty.focus());
    next(qty, () => unit.focus());
    next(unit, () => {
      const index = ingredientRows.indexOf(row);
      if (index === ingredientRows.length - 1) addIngredientRow({}, { focus: true });
      else ingredientRows[index + 1].name.focus();
    });
    remove.addEventListener('click', () => {
      ingredientRows.splice(ingredientRows.indexOf(row), 1);
      el.remove();
      dirty = true;
      renumber();
      addIngredientButton.focus();
    });
    renumber();
    if (focus) name.focus();
    return row;
  }

  const addIngredientButton = h('button', { type: 'button', class: 'btn btn--secondary' }, icon('plus'), 'Dodaj składnik');
  addIngredientButton.addEventListener('click', () => {
    dirty = true;
    addIngredientRow({}, { focus: true });
  });

  // ---------- kroki ----------
  const stepList = h('ol', { class: 'rows rows--steps' });

  function addStepRow(text = '', { focus = false } = {}) {
    const area = h('textarea', { class: 'textarea', rows: 2, maxlength: 2000, placeholder: 'Opisz ten krok…', value: text });
    autoGrow(area);
    const up = h('button', { type: 'button', class: 'btn btn--icon btn--ghost' }, icon('up'));
    const down = h('button', { type: 'button', class: 'btn btn--icon btn--ghost' }, icon('down'));
    const remove = h('button', { type: 'button', class: 'btn btn--icon btn--ghost' }, icon('trash'));
    const error = inlineError(area);
    const el = h(
      'li',
      { class: 'row row--step' },
      h('div', { class: 'row__text' }, area, error.errorEl),
      h('div', { class: 'row__tools' }, up, down, remove),
    );
    const row = { el, text: area, up, down, remove, setError: error.set };
    stepRows.push(row);
    stepList.append(el);

    const move = (delta, button) => {
      const index = stepRows.indexOf(row);
      const target = index + delta;
      if (target < 0 || target >= stepRows.length) return;
      stepRows.splice(index, 1);
      stepRows.splice(target, 0, row);
      stepList.replaceChildren(...stepRows.map((item) => item.el));
      dirty = true;
      renumber();
      (button.disabled ? (delta < 0 ? down : up) : button).focus();
    };
    up.addEventListener('click', () => move(-1, up));
    down.addEventListener('click', () => move(1, down));
    remove.addEventListener('click', () => {
      stepRows.splice(stepRows.indexOf(row), 1);
      el.remove();
      dirty = true;
      renumber();
      addStepButton.focus();
    });
    renumber();
    if (focus) area.focus();
    return row;
  }

  const addStepButton = h('button', { type: 'button', class: 'btn btn--secondary' }, icon('plus'), 'Dodaj krok');
  addStepButton.addEventListener('click', () => {
    dirty = true;
    addStepRow('', { focus: true });
  });

  if (recipe) {
    recipe.ingredients.forEach((line) => addIngredientRow(line));
    recipe.steps.forEach((text) => addStepRow(text));
  } else {
    for (let i = 0; i < 3; i += 1) addIngredientRow();
    addStepRow();
  }

  // ---------- zbieranie danych i walidacja ----------
  const alertBox = h('div', { class: 'alert', role: 'alert', hidden: true });

  function clearErrors() {
    alertBox.hidden = true;
    alertBox.textContent = '';
    for (const item of [titleField, descriptionField, categoryField, timeField, servingsField, notesField]) item.setError(null);
    setPhotoError(null);
    for (const row of ingredientRows) Object.values(row.setError).forEach((set) => set(null));
    for (const row of stepRows) row.setError(null);
  }

  function collect() {
    const invalid = []; // { control }
    const flag = (set, control, message) => {
      set(message);
      invalid.push(control);
    };

    const title = titleField.control.value.trim();
    if (!title) flag(titleField.setError, titleField.control, 'Podaj tytuł przepisu.');

    const parseWhole = (item, min, max, message) => {
      const text = item.control.value.trim();
      if (text === '') return null;
      const number = Number(text);
      if (!Number.isInteger(number) || number < min || number > max) {
        flag(item.setError, item.control, message);
        return null;
      }
      return number;
    };
    const preparationTime = parseWhole(timeField, 0, 10080, 'Podaj czas w minutach (liczba od 0 do 10 080).');
    const servings = parseWhole(servingsField, 1, 100, 'Podaj liczbę porcji od 1 do 100.');

    const ingredients = [];
    const submittedIngredients = [];
    for (const row of ingredientRows) {
      const name = row.name.value.trim();
      const quantityText = row.qty.value.trim();
      const unit = row.unit.value.trim();
      if (!name && !quantityText && !unit) continue;
      if (!name) flag(row.setError.name, row.name, 'Podaj nazwę składnika.');
      else if (!LETTER_OR_DIGIT.test(name)) flag(row.setError.name, row.name, 'Nazwa musi zawierać litery lub cyfry.');
      const quantity = parseQuantity(quantityText);
      if (Number.isNaN(quantity)) flag(row.setError.quantity, row.qty, 'Wpisz liczbę, np. 1,5 lub 1/2.');
      else if (quantity != null && (quantity < 0 || quantity > 100000)) flag(row.setError.quantity, row.qty, 'Ilość musi być od 0 do 100 000.');
      ingredients.push({ name, quantity: Number.isNaN(quantity) ? null : quantity, unit: unit || null });
      submittedIngredients.push(row);
    }

    const steps = [];
    const submittedSteps = [];
    for (const row of stepRows) {
      const text = row.text.value.trim();
      if (!text) continue;
      steps.push(text);
      submittedSteps.push(row);
    }

    const payload = {
      title,
      description: descriptionField.control.value.trim() || null,
      category_id: categoryField.control.value ? Number(categoryField.control.value) : null,
      preparation_time: preparationTime,
      servings,
      ingredients,
      steps,
      notes: notesField.control.value.trim() || null,
      is_favorite: favorite.checked,
    };
    return { payload, invalid, submittedIngredients, submittedSteps };
  }

  function focusFirst(controls) {
    const sorted = [...controls].sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    sorted[0]?.focus();
    sorted[0]?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  function showSummary(message = 'Popraw zaznaczone pola.') {
    alertBox.textContent = message;
    alertBox.hidden = false;
  }

  /** Błędy z serwera przypisujemy do pól; reszta trafia do komunikatu na górze. */
  function applyServerErrors(error, submitted) {
    const scalar = {
      title: titleField,
      description: descriptionField,
      category_id: categoryField,
      preparation_time: timeField,
      servings: servingsField,
      notes: notesField,
    };
    const invalid = [];
    const loose = [];
    for (const [path, message] of Object.entries(error.fieldErrors)) {
      let match;
      if (scalar[path]) {
        scalar[path].setError(message);
        invalid.push(scalar[path].control);
      } else if (path === 'file') {
        setPhotoError(message);
        invalid.push(fileInput);
      } else if ((match = path.match(/^ingredients\.(\d+)\.(name|quantity|unit)$/)) && submitted.submittedIngredients[match[1]]) {
        const row = submitted.submittedIngredients[match[1]];
        row.setError[match[2]](message);
        invalid.push({ name: row.name, quantity: row.qty, unit: row.unit }[match[2]]);
      } else if ((match = path.match(/^steps\.(\d+)$/)) && submitted.submittedSteps[match[1]]) {
        const row = submitted.submittedSteps[match[1]];
        row.setError(message);
        invalid.push(row.text);
      } else {
        loose.push(message);
      }
    }
    showSummary(loose.length ? [error.message, ...loose].join(' ') : error.message);
    if (invalid.length) focusFirst(invalid);
    else alertBox.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  // ---------- zapis ----------
  const submitButton = h('button', { type: 'submit', class: 'btn btn--primary' }, editId ? 'Zapisz zmiany' : 'Zapisz przepis');
  const cancelButton = h('button', { type: 'button', class: 'btn btn--secondary' }, 'Anuluj');
  cancelButton.addEventListener('click', () => goBack(editId ? `/recipe/${editId}` : '/'));

  function setSaving(value) {
    saving = value;
    submitButton.disabled = value;
    cancelButton.disabled = value;
    submitButton.textContent = value ? 'Zapisywanie…' : editId ? 'Zapisz zmiany' : 'Zapisz przepis';
  }

  const form = h(
    'form',
    { class: 'recipe-form', novalidate: true },
    alertBox,
    h('section', { class: 'form-section' }, h('h2', null, 'Podstawowe informacje'), titleField.el, descriptionField.el, categoryField.el, h('div', { class: 'form-row' }, timeField.el, servingsField.el)),
    h(
      'section',
      { class: 'form-section photo' },
      h('h2', null, 'Zdjęcie'),
      photoPreview,
      h('div', { class: 'photo__actions' }, fileInput, photoPick, photoRemove),
      h('p', { class: 'field__hint' }, 'JPEG, PNG lub WebP. Zdjęcie zostanie zmniejszone i oczyszczone z danych o lokalizacji.'),
      photoErrorEl,
    ),
    h('section', { class: 'form-section', 'aria-labelledby': 'form-ingredients' }, h('h2', { id: 'form-ingredients' }, 'Składniki'), h('p', { class: 'field__hint' }, 'Ilość możesz wpisać jako 1,5 albo 1/2. Pola ilości i jednostki są opcjonalne.'), ingredientList, addIngredientButton, suggestions, unitSuggestions),
    h('section', { class: 'form-section', 'aria-labelledby': 'form-steps' }, h('h2', { id: 'form-steps' }, 'Przygotowanie'), stepList, addStepButton),
    h('section', { class: 'form-section' }, h('h2', null, 'Dodatkowe'), notesField.el, favoriteSwitch),
    h('div', { class: 'form-actions' }, cancelButton, submitButton),
  );

  form.addEventListener('input', () => {
    dirty = true;
  });
  form.addEventListener('change', () => {
    dirty = true;
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (saving) return;
    clearErrors();
    const collected = collect();
    if (collected.invalid.length) {
      showSummary();
      focusFirst(collected.invalid);
      return;
    }

    setSaving(true);
    let saved;
    try {
      saved = editId ? await api.updateRecipe(editId, collected.payload) : await api.createRecipe(collected.payload);
    } catch (error) {
      setSaving(false);
      if (error instanceof ApiError && Object.keys(error.fieldErrors).length) applyServerErrors(error, collected);
      else reportError(error, 'Nie udało się zapisać przepisu.');
      return;
    }

    // Zdjęcie jest osobnym żądaniem - jego błąd nie może zgubić zapisanego przepisu.
    let imageError = null;
    try {
      if (newFile) await api.uploadImage(saved.id, newFile);
      else if (removeImage && recipe?.image_url) await api.deleteImage(saved.id);
    } catch (error) {
      imageError = error;
    }

    if (imageError) {
      const reason = imageError instanceof ApiError ? imageError.message : 'Spróbuj ponownie.';
      toast(`Przepis zapisano, ale ze zdjęciem był problem: ${reason}`, { type: 'error' });
      if (editId) {
        setSaving(false); // zostajemy w formularzu, żeby ponowić zapis
        return;
      }
      dirty = false;
      navigate(`/recipe/${saved.id}/edit`, { replace: true });
      return;
    }

    dirty = false;
    toast(editId ? 'Zmiany zostały zapisane.' : 'Przepis dodano do książki.', { type: 'success' });
    navigate(`/recipe/${saved.id}`, { replace: true });
  });

  // ---------- ochrona przed utratą zmian ----------
  ctx.setGuard(async () => {
    if (!dirty || saving) return true;
    return confirmDialog({
      title: 'Porzucić zmiany?',
      message: 'Wprowadzone zmiany nie zostały zapisane i przepadną.',
      confirmText: 'Porzuć zmiany',
      cancelText: 'Wróć do edycji',
    });
  });
  const warnOnUnload = (event) => {
    if (!dirty) return;
    event.preventDefault();
    event.returnValue = '';
  };
  window.addEventListener('beforeunload', warnOnUnload);
  ctx.onCleanup(() => window.removeEventListener('beforeunload', warnOnUnload));

  ctx.root.replaceChildren(
    h(
      'section',
      { class: 'page page--form' },
      h(
        'header',
        { class: 'form-head' },
        h('button', { type: 'button', class: 'btn btn--icon btn--secondary', 'aria-label': 'Wróć', onclick: () => cancelButton.click() }, icon('back')),
        h('h1', null, editId ? 'Edytuj przepis' : 'Nowy przepis'),
      ),
      form,
    ),
  );
  if (!editId) titleField.control.focus();
}
