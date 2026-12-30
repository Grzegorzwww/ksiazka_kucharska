import { ApiError, api, isAbort } from '../api.js';
import { autoGrow, bindError, field } from '../components/form.js';
import { placeholder } from '../components/recipe-card.js';
import { h } from '../dom.js';
import { ingredientToLine, parseIngredientLine, parseSteps } from '../format.js';
import { icon } from '../icons.js';
import { goBack, navigate } from '../router.js';
import { confirmDialog, errorBlock, loadingBlock, reportError, toast } from '../ui.js';

const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const LETTER_OR_DIGIT = /[\p{L}\p{N}]/u;
const MAX_LINES = 100;

/** Adres http(s) wpisany przez użytkownika albo null. */
function webUrl(text) {
  try {
    const url = new URL(text.trim());
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

/** Numery niepustych linii (1-based) - do wskazania linii z błędem z serwera. */
function lineNumbers(text, keep) {
  const numbers = [];
  text.split(/\r?\n/).forEach((line, index) => {
    if (keep(line)) numbers.push(index + 1);
  });
  return numbers;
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
  let imageUrl = null; // zdjęcie z internetu - pobierze je serwer po zapisaniu
  let removeImage = false;
  const selectedCategories = new Set((recipe?.categories ?? []).map((category) => category.id));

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
  const resizeDescription = autoGrow(descriptionField.control);

  const categoryChips = h(
    'div',
    { class: 'chips', role: 'group', 'aria-labelledby': 'form-categories', 'aria-describedby': 'form-categories-hint' },
    categories.map((category) =>
      h(
        'button',
        {
          type: 'button',
          class: 'chip',
          'aria-pressed': String(selectedCategories.has(category.id)),
          onclick: (event) => {
            if (selectedCategories.has(category.id)) selectedCategories.delete(category.id);
            else selectedCategories.add(category.id);
            event.currentTarget.setAttribute('aria-pressed', String(selectedCategories.has(category.id)));
            dirty = true;
          },
        },
        category.name,
      ),
    ),
  );
  const categoryErrorEl = h('p', { class: 'field__error', id: 'form-categories-error', hidden: true });
  const setCategoryError = bindError(categoryChips, categoryErrorEl, 'form-categories-hint');
  const categoryEl = h(
    'div',
    { class: 'field' },
    h('p', { class: 'field__label', id: 'form-categories' }, 'Kategorie'),
    h('p', { class: 'field__hint', id: 'form-categories-hint' }, 'Możesz zaznaczyć kilka, np. „Deser” i „Na słodko”.'),
    categoryChips,
    categoryErrorEl,
  );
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
  const resizeNotes = autoGrow(notesField.control);

  // ---------- zdjęcie ----------
  const fileInput = h('input', { type: 'file', id: 'recipe-photo', class: 'sr-only', accept: IMAGE_TYPES.join(',') });
  const photoPreview = h('div', { class: 'photo__preview' });
  const photoPick = h('label', { class: 'btn btn--secondary', for: 'recipe-photo' }, icon('camera'), 'Własne zdjęcie');
  const photoLinkButton = h('button', { type: 'button', class: 'btn btn--secondary', 'aria-expanded': 'false' }, icon('link'), 'Z internetu');
  const photoRemove = h('button', { type: 'button', class: 'btn btn--ghost' }, icon('trash'), 'Usuń zdjęcie');
  const photoErrorEl = h('p', { class: 'field__error', id: 'recipe-photo-error', hidden: true });
  const setPhotoError = bindError(fileInput, photoErrorEl);

  const photoUrlInput = h('input', { class: 'input', type: 'url', inputmode: 'url', id: 'recipe-photo-url', maxlength: 2000, autocomplete: 'off', enterkeyhint: 'done', placeholder: 'Wklej link' });
  const photoUrlUse = h('button', { type: 'button', class: 'btn btn--primary' }, 'Użyj');
  const photoUrlErrorEl = h('p', { class: 'field__error', id: 'recipe-photo-url-error', hidden: true });
  const setPhotoUrlError = bindError(photoUrlInput, photoUrlErrorEl, 'recipe-photo-url-hint');
  const photoUrlBox = h(
    'div',
    { class: 'field photo__url', hidden: true },
    h('label', { class: 'field__label', for: 'recipe-photo-url' }, 'Link do zdjęcia'),
    h('p', { class: 'field__hint', id: 'recipe-photo-url-hint' }, 'Na stronie z przepisem przytrzymaj zdjęcie i wybierz „Kopiuj adres obrazu”.'),
    h('div', { class: 'input-with-button' }, photoUrlInput, photoUrlUse),
    photoUrlErrorEl,
  );

  function paintPhoto() {
    const url = previewUrl ?? (removeImage || imageUrl ? null : recipe?.image_url);
    let content;
    if (url) content = h('img', { src: url, alt: 'Podgląd zdjęcia przepisu' });
    else if (imageUrl) {
      content = h(
        'div',
        { class: 'photo__empty' },
        icon('link'),
        h('span', null, 'Zdjęcie z internetu zostanie pobrane po zapisaniu'),
        h('span', { class: 'photo__source' }, new URL(imageUrl).hostname),
      );
    } else content = h('div', { class: 'photo__empty' }, placeholder(), h('span', null, 'Brak zdjęcia'));
    photoPreview.replaceChildren(content);
    photoRemove.hidden = !url && !imageUrl;
  }
  function dropPreview() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  ctx.onCleanup(dropPreview);

  function setImageUrl(url) {
    dropPreview();
    newFile = null;
    fileInput.value = '';
    imageUrl = url;
    removeImage = false;
    dirty = true;
    paintPhoto();
  }

  function showPhotoUrlBox(show) {
    photoUrlBox.hidden = !show;
    photoLinkButton.setAttribute('aria-expanded', String(show));
    if (show) photoUrlInput.focus();
  }
  photoLinkButton.addEventListener('click', () => showPhotoUrlBox(photoUrlBox.hidden));
  function usePhotoUrl() {
    const url = webUrl(photoUrlInput.value);
    if (!url) {
      setPhotoUrlError('Wklej pełny adres zdjęcia, zaczynający się od https://');
      photoUrlInput.focus();
      return;
    }
    setPhotoUrlError(null);
    setPhotoError(null);
    setImageUrl(url);
    photoUrlInput.value = '';
    showPhotoUrlBox(false);
    photoLinkButton.focus();
  }
  photoUrlUse.addEventListener('click', usePhotoUrl);
  photoUrlInput.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    usePhotoUrl();
  });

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
    imageUrl = null;
    removeImage = false;
    dirty = true;
    paintPhoto();
  });
  photoRemove.addEventListener('click', () => {
    dropPreview();
    newFile = null;
    imageUrl = null;
    fileInput.value = '';
    removeImage = Boolean(recipe?.image_url);
    dirty = true;
    setPhotoError(null);
    paintPhoto();
    photoPick.focus();
  });
  paintPhoto();

  // ---------- składniki i kroki: zwykły tekst, jedna pozycja w linii (łatwo wkleić ze strony) ----------
  const ingredientsField = field({
    label: 'Składniki',
    hint: 'Jeden składnik w linii, np. „200 g mąki” albo „szczypta soli”. Możesz wkleić całą listę ze strony.',
    control: h('textarea', {
      class: 'textarea textarea--lines',
      rows: 6,
      maxlength: 20000,
      spellcheck: 'false',
      placeholder: '200 g mąki\n2 jajka\nszczypta soli',
      value: recipe ? recipe.ingredients.map((line) => ingredientToLine(line)).join('\n') : '',
    }),
  });
  const resizeIngredients = autoGrow(ingredientsField.control);

  const stepsField = field({
    label: 'Przygotowanie',
    hint: 'Każdy krok w osobnej linii — numery dodadzą się same.',
    control: h('textarea', {
      class: 'textarea textarea--lines',
      rows: 6,
      maxlength: 100000,
      placeholder: 'Rozgrzej piekarnik do 180°C.\nWymieszaj składniki.',
      value: recipe ? recipe.steps.map((text) => text.replace(/\s*\n\s*/g, ' ')).join('\n') : '',
    }),
  });
  const resizeSteps = autoGrow(stepsField.control);

  // ---------- import ze strony (tylko nowy przepis) ----------
  const importInput = h('input', { class: 'input', type: 'url', inputmode: 'url', id: 'import-url', maxlength: 2000, autocomplete: 'off', enterkeyhint: 'go', placeholder: 'Wklej link', 'aria-describedby': 'import-url-hint' });
  const importButton = h('button', { type: 'button', class: 'btn btn--primary' }, 'Pobierz');
  const importErrorEl = h('p', { class: 'field__error', id: 'import-url-error', hidden: true });
  const setImportError = bindError(importInput, importErrorEl, 'import-url-hint');
  let importing = false;

  async function runImport() {
    if (importing) return;
    const url = webUrl(importInput.value);
    if (!url) {
      setImportError('Wklej pełny link do przepisu, zaczynający się od https://');
      importInput.focus();
      return;
    }
    setImportError(null);
    importing = true;
    importButton.disabled = true;
    importButton.textContent = 'Pobieranie…';
    let data;
    try {
      data = await api.importRecipe(url, ctx.signal);
    } catch (error) {
      if (isAbort(error)) return;
      setImportError(error instanceof ApiError ? error.message : 'Nie udało się pobrać przepisu.');
      importInput.focus();
      return;
    } finally {
      importing = false;
      importButton.disabled = false;
      importButton.textContent = 'Pobierz';
    }

    titleField.control.value = data.title.slice(0, 150);
    descriptionField.control.value = (data.description ?? '').slice(0, 2000);
    timeField.control.value = data.preparation_time ?? '';
    servingsField.control.value = data.servings ?? '';
    ingredientsField.control.value = data.ingredients.join('\n');
    stepsField.control.value = data.steps.join('\n');
    const source = `Źródło: ${data.source_url}`;
    const notes = notesField.control.value.trim();
    if (!notes.includes(data.source_url)) notesField.control.value = notes ? `${notes}\n${source}` : source;
    if (data.image_url && !newFile) setImageUrl(data.image_url);
    for (const resize of [resizeDescription, resizeIngredients, resizeSteps, resizeNotes]) resize();
    clearErrors();
    dirty = true;
    importInput.value = '';
    toast('Gotowe! Sprawdź przepis i kliknij „Zapisz przepis”.', { type: 'success' });
    titleField.control.focus();
  }
  importButton.addEventListener('click', runImport);
  importInput.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    runImport();
  });
  const importBox = editId
    ? null
    : h(
        'section',
        { class: 'form-section import-box' },
        h('label', { class: 'import-box__title', for: 'import-url' }, icon('link'), 'Masz przepis ze strony? Wklej link'),
        h('p', { class: 'field__hint', id: 'import-url-hint' }, 'Spróbuję sam uzupełnić formularz. Jeśli się nie uda, skopiuj składniki i kroki ze strony i wklej je poniżej.'),
        h('div', { class: 'input-with-button' }, importInput, importButton),
        importErrorEl,
      );

  // ---------- zbieranie danych i walidacja ----------
  const alertBox = h('div', { class: 'alert', role: 'alert', hidden: true });

  function clearErrors() {
    alertBox.hidden = true;
    alertBox.textContent = '';
    for (const item of [titleField, descriptionField, timeField, servingsField, ingredientsField, stepsField, notesField]) item.setError(null);
    setCategoryError(null);
    setPhotoError(null);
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

    const ingredientText = ingredientsField.control.value;
    const ingredientLines = lineNumbers(ingredientText, (line) => parseIngredientLine(line) !== null);
    const ingredients = ingredientText.split(/\r?\n/).map(parseIngredientLine).filter(Boolean);
    const ingredientProblem = ingredients
      .map((item, index) => {
        const where = `Linia ${ingredientLines[index]}`;
        if (!LETTER_OR_DIGIT.test(item.name)) return `${where}: nazwa składnika musi zawierać litery lub cyfry.`;
        if (item.name.length > 100) return `${where}: nazwa składnika jest za długa (maks. 100 znaków).`;
        if (item.quantity != null && item.quantity > 100000) return `${where}: ilość może wynosić najwyżej 100 000.`;
        return null;
      })
      .find(Boolean);
    if (ingredientProblem) flag(ingredientsField.setError, ingredientsField.control, ingredientProblem);
    else if (ingredients.length > MAX_LINES) flag(ingredientsField.setError, ingredientsField.control, `Przepis może mieć najwyżej ${MAX_LINES} składników.`);

    const stepText = stepsField.control.value;
    const steps = parseSteps(stepText);
    const stepLines = lineNumbers(stepText, (line) => parseSteps(line).length > 0);
    const longStep = steps.findIndex((step) => step.length > 2000);
    if (longStep >= 0) flag(stepsField.setError, stepsField.control, `Linia ${stepLines[longStep]}: krok jest za długi (maks. 2000 znaków).`);
    else if (steps.length > MAX_LINES) flag(stepsField.setError, stepsField.control, `Przepis może mieć najwyżej ${MAX_LINES} kroków.`);

    const payload = {
      title,
      description: descriptionField.control.value.trim() || null,
      category_ids: categories.filter((category) => selectedCategories.has(category.id)).map((category) => category.id),
      preparation_time: preparationTime,
      servings,
      ingredients,
      steps,
      notes: notesField.control.value.trim() || null,
      is_favorite: recipe?.is_favorite ?? false,
    };
    return { payload, invalid, ingredientLines, stepLines };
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
      preparation_time: timeField,
      servings: servingsField,
      notes: notesField,
    };
    const invalid = [];
    const loose = [];
    const lineError = (item, lines, index, message) => {
      item.setError(lines[index] ? `Linia ${lines[index]}: ${message}` : message);
      invalid.push(item.control);
    };
    for (const [path, message] of Object.entries(error.fieldErrors)) {
      let match;
      if (scalar[path]) {
        scalar[path].setError(message);
        invalid.push(scalar[path].control);
      } else if (path === 'file') {
        setPhotoError(message);
        invalid.push(photoPick);
      } else if (/^category_ids/.test(path)) {
        setCategoryError(message);
        invalid.push(categoryChips.querySelector('button') ?? categoryChips);
      } else if ((match = path.match(/^ingredients(?:\.(\d+))?/))) {
        lineError(ingredientsField, submitted.ingredientLines, match[1], message);
      } else if ((match = path.match(/^steps(?:\.(\d+))?/))) {
        lineError(stepsField, submitted.stepLines, match[1], message);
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
    importBox,
    alertBox,
    h('section', { class: 'form-section' }, h('h2', null, 'Podstawowe informacje'), titleField.el, categoryEl, h('div', { class: 'form-row' }, timeField.el, servingsField.el), descriptionField.el),
    h(
      'section',
      { class: 'form-section photo' },
      h('h2', null, 'Zdjęcie'),
      photoPreview,
      h('div', { class: 'photo__actions' }, fileInput, photoPick, photoLinkButton, photoRemove),
      photoUrlBox,
      h('p', { class: 'field__hint' }, 'Własne zdjęcie albo link do zdjęcia ze strony. Zostanie zmniejszone i oczyszczone z danych o lokalizacji.'),
      photoErrorEl,
    ),
    h('section', { class: 'form-section' }, ingredientsField.el),
    h('section', { class: 'form-section' }, stepsField.el),
    h('section', { class: 'form-section' }, notesField.el),
    h('div', { class: 'form-actions' }, cancelButton, submitButton),
  );

  form.addEventListener('input', (event) => {
    if (event.target === importInput || event.target === photoUrlInput) return; // to jeszcze nie zmiana przepisu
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
      else if (imageUrl) await api.imageFromUrl(saved.id, imageUrl);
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
