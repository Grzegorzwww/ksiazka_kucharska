import assert from 'node:assert/strict';
import { test } from 'node:test';

import { compileRoutes, matchRoute, parseHash } from '../../frontend/js/router.js';

const routes = compileRoutes([
  { path: '/login', name: 'login' },
  { path: '/', name: 'home' },
  { path: '/recipe/new', name: 'new' },
  { path: '/recipe/:id/edit', name: 'edit' },
  { path: '/recipe/:id', name: 'recipe' },
  { path: '/tag/:slug', name: 'tag' },
]);

const name = (path) => matchRoute(routes, path)?.route.name ?? null;

test('matchRoute: trasy statyczne i parametryczne', () => {
  assert.equal(name('/'), 'home');
  assert.equal(name('/login'), 'login');
  assert.equal(name('/recipe/new'), 'new');
  assert.equal(name('/recipe/12'), 'recipe');
  assert.equal(name('/recipe/12/edit'), 'edit');
  assert.deepEqual(matchRoute(routes, '/recipe/12').params, { id: '12' });
});

test('matchRoute: nieznane ścieżki i błędne identyfikatory', () => {
  assert.equal(name('/nic'), null);
  assert.equal(name('/recipe/abc'), null, ':id przyjmuje tylko cyfry');
  assert.equal(name('/recipe/12/'), null);
  assert.equal(name('/recipe/12/edit/x'), null);
  assert.equal(name('/recipe/'), null);
});

test('matchRoute: dekodowanie parametrów i błędne kodowanie', () => {
  assert.deepEqual(matchRoute(routes, '/tag/zupa%20dnia').params, { slug: 'zupa dnia' });
  assert.equal(matchRoute(routes, '/tag/%E0%A4%A'), null, 'błędne kodowanie procentowe nie rzuca wyjątku');
});

test('parseHash', () => {
  assert.deepEqual({ ...parseHash(''), query: [...parseHash('').query] }, { path: '/', query: [] });
  assert.equal(parseHash('#').path, '/');
  assert.equal(parseHash('#/').path, '/');
  assert.equal(parseHash('#/fridge').path, '/fridge');

  const parsed = parseHash('#/?q=ciasto%20dro%C5%BCd%C5%BCowe&category=3');
  assert.equal(parsed.path, '/');
  assert.equal(parsed.query.get('q'), 'ciasto drożdżowe');
  assert.equal(parsed.query.get('category'), '3');

  const login = parseHash('#/login?next=%2Frecipe%2F5%3Fx%3D1');
  assert.equal(login.path, '/login');
  assert.equal(login.query.get('next'), '/recipe/5?x=1');
});
