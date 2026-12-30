import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  countLabel,
  formatAmount,
  formatDuration,
  formatQuantity,
  inflectUnit,
  ingredientToLine,
  parseIngredientLine,
  parseQuantity,
  parseSteps,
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

test('parseIngredientLine: ilość, jednostka i nazwa z jednej linii', () => {
  const p = parseIngredientLine;
  assert.deepEqual(p('200 g mąki'), { name: 'mąki', quantity: 200, unit: 'g' });
  assert.deepEqual(p('200g mąki pszennej'), { name: 'mąki pszennej', quantity: 200, unit: 'g' });
  assert.deepEqual(p('- 3 jajka'), { name: 'jajka', quantity: 3, unit: null });
  assert.deepEqual(p('• 250 ml śmietany 18%'), { name: 'śmietany 18%', quantity: 250, unit: 'ml' });
  assert.deepEqual(p('szczypta soli'), { name: 'soli', quantity: null, unit: 'szczypta' });
  assert.deepEqual(p('1 1/2 szklanki mleka'), { name: 'mleka', quantity: 1.5, unit: 'szklanki' });
  assert.deepEqual(p('½ łyżeczki sody'), { name: 'sody', quantity: 0.5, unit: 'łyżeczki' });
  assert.deepEqual(p('2 i 1/2 kg jabłek'), { name: 'jabłek', quantity: 2.5, unit: 'kg' });
  assert.deepEqual(p('0,5 l mleka'), { name: 'mleka', quantity: 0.5, unit: 'l' });
  assert.deepEqual(p('10 dkg masła'), { name: 'masła', quantity: 10, unit: 'dag' });
  assert.deepEqual(p('4 szt jajek'), { name: 'jajek', quantity: 4, unit: 'szt.' });
});

test('parseIngredientLine: przypadki brzegowe nic nie gubią', () => {
  const p = parseIngredientLine;
  assert.equal(p(''), null);
  assert.equal(p('   '), null);
  assert.equal(p('Ciasto:'), null, 'nagłówek sekcji pomijamy');
  assert.deepEqual(p('2-3 ząbki czosnku'), { name: 'czosnku', quantity: null, unit: '2-3 ząbki' }, 'zakres trafia do jednostki');
  assert.deepEqual(p('2 do 3 jajek'), { name: 'jajek', quantity: null, unit: '2-3' });
  assert.deepEqual(p('1,5–2 kg ziemniaków'), { name: 'ziemniaków', quantity: null, unit: '1,5-2 kg' });
  assert.deepEqual(p('2-3 łyżki'), { name: 'łyżki', quantity: null, unit: '2-3' }, 'jak "2 łyżki" - nic nie ginie');
  assert.deepEqual(p('2-3'), { name: '2-3', quantity: null, unit: null });
  assert.deepEqual(p('Sól i pieprz do smaku'), { name: 'Sól i pieprz do smaku', quantity: null, unit: null });
  assert.deepEqual(p('2 łyżki'), { name: 'łyżki', quantity: 2, unit: null }, 'jednostka bez nazwy staje się nazwą');
  assert.deepEqual(p('3'), { name: '3', quantity: null, unit: null });
  assert.deepEqual(p('1 Kostka rosołowa'), { name: 'Kostka rosołowa', quantity: 1, unit: null }, 'wielka litera = nazwa');
  assert.deepEqual(p('g mąki'), { name: 'g mąki', quantity: null, unit: null }, 'skrót jednostki tylko po liczbie');
});

test('ingredientToLine: zapis do edycji czyta się z powrotem tak samo', () => {
  const lines = [
    { name: 'Mąka', quantity: 1.5, unit: 'szklanka' },
    { name: 'Sól', quantity: null, unit: null },
    { name: 'Cukier', quantity: 1 / 3, unit: 'łyżka' },
    { name: 'Kostka rosołowa', quantity: 1, unit: null },
    { name: 'Masło', quantity: 0.7, unit: 'kg' },
    { name: 'Bazylia', quantity: null, unit: 'garść' },
    { name: 'Czosnku', quantity: null, unit: '2-3 ząbki' },
  ];
  assert.equal(ingredientToLine(lines[0]), '1 ½ szklanki Mąka');
  assert.equal(ingredientToLine(lines[1]), 'Sól');
  assert.equal(ingredientToLine(lines[4]), '0,7 kg Masło');
  for (const line of lines) {
    const back = parseIngredientLine(ingredientToLine(line));
    assert.equal(back.name, line.name);
    assert.ok(Math.abs((back.quantity ?? -1) - (line.quantity ?? -1)) < 0.001, ingredientToLine(line));
    assert.equal(back.unit === null, line.unit === null);
  }
});

test('parseSteps: krok w linii, bez numeracji i pustych linii', () => {
  assert.deepEqual(parseSteps('1. Rozgrzej piekarnik.\nKrok 2: Wymieszaj.\n\n3) Piecz 20 min.\n- Podawaj\nKrok 4\n2 jajka wbij do miski'), [
    'Rozgrzej piekarnik.',
    'Wymieszaj.',
    'Piecz 20 min.',
    'Podawaj',
    '2 jajka wbij do miski',
  ]);
  assert.deepEqual(parseSteps('  \n\r\n'), []);
});
