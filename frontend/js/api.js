/* Klient API.
 *
 * - dla żądań zmieniających dane dodaje nagłówek X-CSRF-Token,
 * - zamienia odpowiedzi błędów na ApiError z polskim komunikatem,
 * - przy wygaśnięciu sesji (401) wywołuje zarejestrowany handler. */

const SAFE_METHODS = new Set(['GET', 'HEAD']);

export const MESSAGES = {
  network: 'Brak połączenia z serwerem. Sprawdź internet i spróbuj ponownie.',
  server: 'Wystąpił błąd serwera. Spróbuj ponownie za chwilę.',
  unauthorized: 'Sesja wygasła. Zaloguj się ponownie.',
  forbidden: 'Brak dostępu do tej operacji.',
  notFound: 'Nie znaleziono.',
  tooLarge: 'Przesłane dane są za duże.',
  tooMany: 'Zbyt wiele prób. Spróbuj ponownie za chwilę.',
  generic: 'Nie udało się wykonać operacji. Spróbuj ponownie.',
};

export class ApiError extends Error {
  constructor(message, { status = 0, fieldErrors = {}, retryAfter = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.fieldErrors = fieldErrors; // { "ingredients.0.name": "komunikat" }
    this.retryAfter = retryAfter; // sekundy (429)
  }
}

export function isAbort(error) {
  return error?.name === 'AbortError';
}

let csrfToken = null;
let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

export function setCsrfToken(token) {
  csrfToken = token;
}

function buildUrl(path, query) {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value == null || value === '') continue;
    params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `${path}?${text}` : path;
}

function fallbackMessage(status) {
  if (status === 401) return MESSAGES.unauthorized;
  if (status === 403) return MESSAGES.forbidden;
  if (status === 404) return MESSAGES.notFound;
  if (status === 413) return MESSAGES.tooLarge;
  if (status === 429) return MESSAGES.tooMany;
  if (status >= 500) return MESSAGES.server;
  return MESSAGES.generic;
}

async function toApiError(response) {
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null; // np. strona błędu z proxy - nie pokazujemy jej treści
  }
  const fieldErrors = {};
  if (Array.isArray(body?.errors)) {
    for (const item of body.errors) {
      if (item?.field && !(item.field in fieldErrors)) fieldErrors[item.field] = String(item.message);
    }
  }
  const detail = typeof body?.detail === 'string' && body.detail ? body.detail : fallbackMessage(response.status);
  const retry = Number.parseInt(response.headers.get('Retry-After') ?? '', 10);
  return new ApiError(detail, {
    status: response.status,
    fieldErrors,
    retryAfter: Number.isFinite(retry) ? retry : null,
  });
}

async function send(method, path, { json, formData, query, signal, quiet401 = false } = {}, retried = false) {
  const headers = { Accept: 'application/json' };
  const init = { method, headers, signal, credentials: 'same-origin' };
  if (!SAFE_METHODS.has(method) && csrfToken) headers['X-CSRF-Token'] = csrfToken;
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(json);
  } else if (formData) {
    init.body = formData; // Content-Type z boundary ustawia przeglądarka
  }

  let response;
  try {
    response = await fetch(buildUrl(path, query), init);
  } catch (error) {
    if (isAbort(error)) throw error;
    throw new ApiError(MESSAGES.network);
  }

  if (response.ok) {
    if (response.status === 204) return null;
    try {
      return await response.json();
    } catch {
      throw new ApiError(MESSAGES.server, { status: response.status });
    }
  }

  const error = await toApiError(response);

  // Token CSRF mógł się zmienić (np. logowanie w innej karcie) - odśwież i spróbuj raz jeszcze.
  if (response.status === 403 && !retried && !SAFE_METHODS.has(method) && /CSRF/i.test(error.message)) {
    const me = await send('GET', '/api/auth/me', { signal, quiet401: true });
    csrfToken = me.csrf_token;
    return send(method, path, { json, formData, query, signal, quiet401 }, true);
  }
  if (response.status === 401 && !quiet401) unauthorizedHandler?.(error);
  throw error;
}

export const api = {
  async me() {
    const me = await send('GET', '/api/auth/me', { quiet401: true });
    csrfToken = me.csrf_token;
    return me;
  },
  async login(username, password) {
    const me = await send('POST', '/api/auth/login', { json: { username, password }, quiet401: true });
    csrfToken = me.csrf_token;
    return me;
  },
  async logout() {
    try {
      await send('POST', '/api/auth/logout', { quiet401: true });
    } finally {
      csrfToken = null;
    }
  },

  listRecipes: (query, signal) => send('GET', '/api/recipes', { query, signal }),
  getRecipe: (id, signal) => send('GET', `/api/recipes/${id}`, { signal }),
  createRecipe: (data) => send('POST', '/api/recipes', { json: data }),
  updateRecipe: (id, data) => send('PUT', `/api/recipes/${id}`, { json: data }),
  deleteRecipe: (id) => send('DELETE', `/api/recipes/${id}`),
  setFavorite: (id, isFavorite) => send('PUT', `/api/recipes/${id}/favorite`, { json: { is_favorite: isFavorite } }),
  uploadImage(id, file) {
    const formData = new FormData();
    formData.append('file', file);
    return send('POST', `/api/recipes/${id}/image`, { formData });
  },
  deleteImage: (id) => send('DELETE', `/api/recipes/${id}/image`),
  imageFromUrl: (id, url) => send('POST', `/api/recipes/${id}/image-url`, { json: { url } }),
  importRecipe: (url, signal) => send('POST', '/api/import-recipe', { json: { url }, signal }),
  stats: (signal) => send('GET', '/api/stats', { signal }),

  listCategories: (signal) => send('GET', '/api/categories', { signal }),
  createCategory: (name) => send('POST', '/api/categories', { json: { name } }),
  updateCategory: (id, data) => send('PUT', `/api/categories/${id}`, { json: data }),
  deleteCategory: (id) => send('DELETE', `/api/categories/${id}`),

  suggestIngredients: (q, limit = 10, signal) => send('GET', '/api/ingredients', { query: { q, limit }, signal }),
  listStaples: (signal) => send('GET', '/api/pantry-staples', { signal }),
  addStaple: (name) => send('POST', '/api/pantry-staples', { json: { name } }),
  removeStaple: (id) => send('DELETE', `/api/pantry-staples/${id}`),
  fridge: (payload, signal) => send('POST', '/api/fridge', { json: payload, signal }),
};
