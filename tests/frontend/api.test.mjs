import assert from 'node:assert/strict';
import { afterEach, beforeEach, test } from 'node:test';

import { ApiError, MESSAGES, api, isAbort, setCsrfToken, setUnauthorizedHandler } from '../../frontend/js/api.js';

const realFetch = globalThis.fetch;
let calls;

function mockFetch(...responders) {
  calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    const next = responders.shift();
    if (!next) throw new Error(`nieoczekiwane żądanie: ${init.method} ${url}`);
    if (next instanceof Error) throw next;
    return next;
  };
}

const json = (body, status = 200, headers = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });

beforeEach(() => {
  setCsrfToken('tok-1');
  setUnauthorizedHandler(null);
});
afterEach(() => {
  globalThis.fetch = realFetch;
});

test('GET nie wysyła tokenu CSRF, a zapytanie pomija puste wartości', async () => {
  mockFetch(json([]));
  await api.listRecipes({ q: '', category_id: 3, favorite: null, limit: 500 });
  assert.equal(calls[0].url, '/api/recipes?category_id=3&limit=500');
  assert.equal(calls[0].init.method, 'GET');
  assert.equal(calls[0].init.headers['X-CSRF-Token'], undefined);
  assert.equal(calls[0].init.credentials, 'same-origin');
});

test('żądania zmieniające dane wysyłają X-CSRF-Token i JSON', async () => {
  mockFetch(json({ id: 1 }, 201));
  await api.createRecipe({ title: 'Rosół' });
  const { init } = calls[0];
  assert.equal(init.method, 'POST');
  assert.equal(init.headers['X-CSRF-Token'], 'tok-1');
  assert.equal(init.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(init.body), { title: 'Rosół' });
});

test('wysyłanie zdjęcia używa FormData bez ręcznego Content-Type', async () => {
  mockFetch(json({ id: 1 }));
  await api.uploadImage(1, new Blob(['x'], { type: 'image/png' }));
  const { init } = calls[0];
  assert.ok(init.body instanceof FormData);
  assert.equal(init.headers['Content-Type'], undefined);
  assert.equal(init.headers['X-CSRF-Token'], 'tok-1');
});

test('204 zwraca null', async () => {
  mockFetch(new Response(null, { status: 204 }));
  assert.equal(await api.deleteRecipe(5), null);
});

test('422: komunikat i błędy pól, pierwszy błąd pola wygrywa', async () => {
  mockFetch(
    json(
      {
        detail: 'Popraw dane w formularzu.',
        errors: [
          { field: 'title', message: 'Podaj tytuł.' },
          { field: 'title', message: 'Drugi błąd.' },
          { field: 'ingredients.0.name', message: 'Za długa nazwa.' },
        ],
      },
      422,
    ),
  );
  await assert.rejects(api.createRecipe({}), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 422);
    assert.equal(error.message, 'Popraw dane w formularzu.');
    assert.deepEqual(error.fieldErrors, { title: 'Podaj tytuł.', 'ingredients.0.name': 'Za długa nazwa.' });
    return true;
  });
});

test('429: Retry-After i komunikat', async () => {
  mockFetch(new Response('nie json', { status: 429, headers: { 'Retry-After': '42' } }));
  await assert.rejects(api.login('a', 'b'), (error) => {
    assert.equal(error.status, 429);
    assert.equal(error.retryAfter, 42);
    assert.equal(error.message, MESSAGES.tooMany);
    return true;
  });
});

test('błędy bez treści JSON dostają polskie komunikaty zastępcze', async () => {
  for (const [status, message] of [
    [403, MESSAGES.forbidden],
    [404, MESSAGES.notFound],
    [413, MESSAGES.tooLarge],
    [500, MESSAGES.server],
    [502, MESSAGES.server],
    [418, MESSAGES.generic],
  ]) {
    mockFetch(new Response('<html>błąd proxy</html>', { status }));
    await assert.rejects(api.getRecipe(1), (error) => error.message === message && error.status === status, String(status));
  }
});

test('błąd sieci -> ApiError ze statusem 0', async () => {
  mockFetch(new TypeError('Failed to fetch'));
  await assert.rejects(api.getRecipe(1), (error) => error instanceof ApiError && error.status === 0 && error.message === MESSAGES.network);
});

test('anulowanie żądania przepuszcza AbortError', async () => {
  const abort = new DOMException('Aborted', 'AbortError');
  mockFetch(abort);
  await assert.rejects(api.getRecipe(1), (error) => isAbort(error) && !(error instanceof ApiError));
});

test('odpowiedź 200 bez poprawnego JSON to błąd serwera', async () => {
  mockFetch(new Response('<html>', { status: 200 }));
  await assert.rejects(api.getRecipe(1), (error) => error.message === MESSAGES.server);
});

test('401 wywołuje handler wygaśnięcia sesji, ale nie dla api.me()', async () => {
  let handled = 0;
  setUnauthorizedHandler(() => {
    handled += 1;
  });
  mockFetch(json({ detail: 'Wymagane logowanie.' }, 401));
  await assert.rejects(api.getRecipe(1), (error) => error.status === 401 && error.message === 'Wymagane logowanie.');
  assert.equal(handled, 1);

  mockFetch(json({ detail: 'Wymagane logowanie.' }, 401));
  await assert.rejects(api.me(), (error) => error.status === 401);
  assert.equal(handled, 1, 'me() nie traktuje 401 jako wygaśnięcia sesji');
});

test('403 CSRF: odświeża token i ponawia żądanie dokładnie raz', async () => {
  mockFetch(
    json({ detail: 'Nieprawidłowy token CSRF.' }, 403),
    json({ username: 'paulina', csrf_token: 'tok-2' }),
    json({ id: 7 }, 201),
  );
  const result = await api.createRecipe({ title: 'x' });
  assert.deepEqual(result, { id: 7 });
  assert.equal(calls.length, 3);
  assert.equal(calls[0].init.headers['X-CSRF-Token'], 'tok-1');
  assert.equal(calls[1].url, '/api/auth/me');
  assert.equal(calls[2].init.headers['X-CSRF-Token'], 'tok-2');
});

test('403 CSRF: drugi błąd nie wywołuje pętli ponowień', async () => {
  mockFetch(
    json({ detail: 'Nieprawidłowy token CSRF.' }, 403),
    json({ username: 'paulina', csrf_token: 'tok-2' }),
    json({ detail: 'Nieprawidłowy token CSRF.' }, 403),
  );
  await assert.rejects(api.createRecipe({}), (error) => error.status === 403);
  assert.equal(calls.length, 3);
});

test('403 bez CSRF w komunikacie nie jest ponawiane', async () => {
  mockFetch(json({ detail: 'Brak uprawnień.' }, 403));
  await assert.rejects(api.createRecipe({}), (error) => error.status === 403);
  assert.equal(calls.length, 1);
});

test('login zapamiętuje token CSRF do kolejnych żądań', async () => {
  mockFetch(json({ username: 'paulina', csrf_token: 'nowy' }), json({ id: 1 }));
  const me = await api.login('paulina', 'sekret');
  assert.equal(me.username, 'paulina');
  await api.setFavorite(1, true);
  assert.equal(calls[1].init.headers['X-CSRF-Token'], 'nowy');
  assert.deepEqual(JSON.parse(calls[1].init.body), { is_favorite: true });
});

test('logout czyści token także przy błędzie', async () => {
  mockFetch(json({ detail: 'x' }, 500), json({ id: 1 }, 201));
  await assert.rejects(api.logout());
  await api.createRecipe({});
  assert.equal(calls[1].init.headers['X-CSRF-Token'], undefined);
});
