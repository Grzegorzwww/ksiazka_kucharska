import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  countLabel,
  formatAmount,
  formatDuration,
  formatQuantity,
  inflectUnit,
  parseQuantity,
  pluralPl,
  RECIPE_FORMS,
} from '../../frontend/js/format.js';

const THIN = '\u2009';

test('pluralPl: polskie liczby mnogie', () => {
  const word = (n) => pluralPl(n, RECIPE_FORMS);
  assert.equal(word(1), 'przepis');
  for (const n of [2, 3, 4, 22, 23, 24, 102]) assert.equal(word(n), 'przepisy', String(n));
  for (const n of [0, 5, 10, 11, 12, 13, 14, 15, 21, 25, 100, 111, 112, 114]) assert.equal(word(n), 'przepisów', String(n));
  assert.equal(countLabel(3, RECIPE_FORMS), '3 przepisy');
});

test('formatDuration', () => {
  assert.equal(formatDuration(null), '');
  assert.equal(formatDuration(0), '0 min');
  assert.equal(formatDuration(45), '45 min');
  assert.equal(formatDuration(60), '1 godz.');
  assert.equal(formatDuration(90), '1 godz. 30 min');
  assert.equal(formatDuration(180), '3 godz.');
});

test('formatQuantity: ułamki i liczby dziesiętne', () => {
  assert.equal(formatQuantity(null), '');
  assert.equal(formatQuantity(Number.NaN), '');
  assert.equal(formatQuantity(0), '0');
  assert.equal(formatQuantity(1), '1');
  assert.equal(formatQuantity(0.5), '½');
  assert.equal(formatQuantity(0.25), '¼');
  assert.equal(formatQuantity(1 / 3), '⅓');
  assert.equal(formatQuantity(1.5), `1${THIN}½`);
  assert.equal(formatQuantity(2.25), `2${THIN}¼`);
  assert.equal(formatQuantity(0.99), '1');
  assert.equal(formatQuantity(0.7), '0,7');
  assert.equal(formatQuantity(250), '250');
  assert.equal(formatQuantity(33.333), '33,3');
  assert.equal(formatQuantity(100.4), '100');
});

test('parseQuantity: poprawne zapisy', () => {
  assert.equal(parseQuantity(null), null);
  assert.equal(parseQuantity(''), null);
  assert.equal(parseQuantity('  '), null);
  assert.equal(parseQuantity('250'), 250);
  assert.equal(parseQuantity('1,5'), 1.5);
  assert.equal(parseQuantity('2.25'), 2.25);
  assert.equal(parseQuantity('1/2'), 0.5);
  assert.equal(parseQuantity('1 1/2'), 1.5);
  assert.equal(parseQuantity('½'), 0.5);
  assert.equal(parseQuantity('1½'), 1.5);
  assert.equal(parseQuantity('1 ½'), 1.5);
  assert.equal(parseQuantity('1/3'), 0.3333);
});

test('parseQuantity: błędne zapisy dają NaN', () => {
  for (const bad of ['abc', '1/0', '-1', '1,2,3', '1..2', '1/', '/2', '1e3', '12g']) {
    assert.ok(Number.isNaN(parseQuantity(bad)), bad);
  }
});

test('inflectUnit: dopasowanie formy do ilości', () => {
  assert.equal(inflectUnit('łyżka', 1), 'łyżka');
  assert.equal(inflectUnit('łyżka', 2), 'łyżki');
  assert.equal(inflectUnit('łyżka', 5), 'łyżek');
  assert.equal(inflectUnit('łyżka', 12), 'łyżek');
  assert.equal(inflectUnit('łyżka', 22), 'łyżki');
  assert.equal(inflectUnit('łyżka', 0.5), 'łyżki');
  assert.equal(inflectUnit('ząbek', 0.5), 'ząbka');
  assert.equal(inflectUnit('ząbek', 3), 'ząbki');
  assert.equal(inflectUnit('ząbek', 5), 'ząbków');
  assert.equal(inflectUnit('łyżki', 5), 'łyżek', 'rozpoznaje dowolną formę');
  assert.equal(inflectUnit('Łyżka', 2), 'łyżki', 'ignoruje wielkość liter');
});

test('inflectUnit: jednostki nieznane i braki zostają bez zmian', () => {
  assert.equal(inflectUnit('g', 250), 'g');
  assert.equal(inflectUnit('ml', 1), 'ml');
  assert.equal(inflectUnit('', 1), '');
  assert.equal(inflectUnit(null, 1), '');
  assert.equal(inflectUnit('łyżka', null), 'łyżka');
});

test('formatAmount: ilość, jednostka i skalowanie porcji', () => {
  assert.equal(formatAmount(250, 'g'), '250 g');
  assert.equal(formatAmount(1.5, 'łyżka'), `1${THIN}½ łyżki`);
  assert.equal(formatAmount(null, 'szczypta'), 'szczypta');
  assert.equal(formatAmount(2, null), '2');
  assert.equal(formatAmount(null, null), '');
  assert.equal(formatAmount(2, 'łyżka', 2.5), '5 łyżek');
  assert.equal(formatAmount(1, 'szklanka', 0.5), '½ szklanki');
  assert.equal(formatAmount(200, 'g', 1.5), '300 g');
  assert.equal(formatAmount(null, 'szczypta', 3), 'szczypta', 'bez ilości nie skalujemy');
});
