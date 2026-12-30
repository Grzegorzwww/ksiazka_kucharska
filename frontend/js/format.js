/* Formatowanie po polsku: liczby mnogie, czas, ilości składników, odmiana jednostek.
 * Czysta logika bez DOM - testowana w tests/frontend/. */

/** pluralPl(5, ['przepis', 'przepisy', 'przepisów']) -> 'przepisów' */
export function pluralPl(n, [one, few, many]) {
  const abs = Math.abs(n);
  if (abs === 1) return one;
  const last = abs % 10;
  const lastTwo = abs % 100;
  if (last >= 2 && last <= 4 && !(lastTwo >= 12 && lastTwo <= 14)) return few;
  return many;
}

export function countLabel(n, forms) {
  return `${n} ${pluralPl(n, forms)}`;
}

export const RECIPE_FORMS = ['przepis', 'przepisy', 'przepisów'];
export const SERVING_FORMS = ['porcja', 'porcje', 'porcji'];
export const INGREDIENT_FORMS = ['składnik', 'składniki', 'składników'];

export function formatDuration(minutes) {
  if (minutes == null) return '';
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours} godz. ${rest} min` : `${hours} godz.`;
}

// ---------- Ilości ----------

const FRACTION_GLYPHS = [
  [0.25, '¼'],
  [1 / 3, '⅓'],
  [0.5, '½'],
  [2 / 3, '⅔'],
  [0.75, '¾'],
];
const UNICODE_FRACTIONS = { '¼': 0.25, '½': 0.5, '¾': 0.75, '⅓': 1 / 3, '⅔': 2 / 3, '⅛': 0.125 };
const THIN_SPACE = '\u2009';

/** Ilość do wyświetlenia: 0.5 -> "½", 1.5 -> "1 ½", 2.25 -> "2 ¼", 0.7 -> "0,7", 250 -> "250". */
export function formatQuantity(value) {
  if (value == null || Number.isNaN(value)) return '';
  if (value < 20) {
    const whole = Math.floor(value + 1e-9);
    const frac = value - whole;
    if (frac < 0.03 && (whole > 0 || value === 0)) return String(whole);
    if (frac > 0.97) return String(whole + 1);
    for (const [fraction, glyph] of FRACTION_GLYPHS) {
      if (Math.abs(frac - fraction) < 0.03) return whole ? `${whole}${THIN_SPACE}${glyph}` : glyph;
    }
  }
  const digits = value < 20 ? 2 : value < 100 ? 1 : 0;
  return String(Number(value.toFixed(digits))).replace('.', ',');
}

/** Wpis użytkownika -> liczba. "1,5", "1/2", "1 1/2", "½", "1½". Pusty -> null, błędny -> NaN. */
export function parseQuantity(text) {
  const raw = String(text ?? '').trim();
  if (raw === '') return null;
  const normalized = raw.replace(',', '.');

  const unicode = normalized.match(/^(\d+(?:\.\d+)?)?\s*([¼½¾⅓⅔⅛])$/);
  if (unicode) {
    return round4((unicode[1] ? parseFloat(unicode[1]) : 0) + UNICODE_FRACTIONS[unicode[2]]);
  }
  const fraction = normalized.match(/^(?:(\d+)\s+)?(\d+)\s*\/\s*(\d+)$/);
  if (fraction) {
    const denominator = Number(fraction[3]);
    if (denominator === 0) return NaN;
    return round4(Number(fraction[1] ?? 0) + Number(fraction[2]) / denominator);
  }
  if (/^\d+(\.\d+)?$/.test(normalized)) return round4(parseFloat(normalized));
  return NaN;
}

function round4(value) {
  return Math.round(value * 10000) / 10000;
}

// ---------- Jednostki: [mianownik lp., dopełniacz lp., mianownik lm., dopełniacz lm.] ----------

const UNIT_FORMS = [
  ['łyżka', 'łyżki', 'łyżki', 'łyżek'],
  ['łyżeczka', 'łyżeczki', 'łyżeczki', 'łyżeczek'],
  ['szklanka', 'szklanki', 'szklanki', 'szklanek'],
  ['ząbek', 'ząbka', 'ząbki', 'ząbków'],
  ['szczypta', 'szczypty', 'szczypty', 'szczypt'],
  ['plaster', 'plastra', 'plastry', 'plastrów'],
  ['kromka', 'kromki', 'kromki', 'kromek'],
  ['garść', 'garści', 'garście', 'garści'],
  ['kostka', 'kostki', 'kostki', 'kostek'],
  ['puszka', 'puszki', 'puszki', 'puszek'],
  ['opakowanie', 'opakowania', 'opakowania', 'opakowań'],
  ['pęczek', 'pęczka', 'pęczki', 'pęczków'],
  ['liść', 'liścia', 'liście', 'liści'],
  ['listek', 'listka', 'listki', 'listków'],
  ['gałązka', 'gałązki', 'gałązki', 'gałązek'],
  ['sztuka', 'sztuki', 'sztuki', 'sztuk'],
  ['kawałek', 'kawałka', 'kawałki', 'kawałków'],
  ['główka', 'główki', 'główki', 'główek'],
  ['słoik', 'słoika', 'słoiki', 'słoików'],
  ['torebka', 'torebki', 'torebki', 'torebek'],
  ['butelka', 'butelki', 'butelki', 'butelek'],
  ['porcja', 'porcji', 'porcje', 'porcji'],
  ['łodyga', 'łodygi', 'łodygi', 'łodyg'],
  ['kropla', 'kropli', 'krople', 'kropli'],
];

const UNIT_LOOKUP = new Map();
for (const forms of UNIT_FORMS) {
  for (const form of forms) UNIT_LOOKUP.set(form, forms);
}

/** Dopasowuje formę jednostki do ilości: (2, "łyżka") -> "łyżki", (5, "łyżki") -> "łyżek", (0.5, "ząbek") -> "ząbka". */
export function inflectUnit(unit, quantity) {
  if (!unit) return '';
  const forms = UNIT_LOOKUP.get(unit.trim().toLowerCase());
  if (!forms || quantity == null) return unit;
  if (Math.abs(quantity - Math.round(quantity)) > 0.03) return forms[1];
  const n = Math.round(quantity);
  if (n === 1) return forms[0];
  const last = n % 10;
  const lastTwo = n % 100;
  if (last >= 2 && last <= 4 && !(lastTwo >= 12 && lastTwo <= 14)) return forms[2];
  return forms[3];
}

/** Ilość + jednostka dla składnika, np. "1 ½ łyżki", "250 g", "szczypta", "" (do smaku). */
export function formatAmount(quantity, unit, factor = 1) {
  const scaled = quantity == null ? null : quantity * factor;
  const parts = [];
  if (scaled != null) parts.push(formatQuantity(scaled));
  if (unit) parts.push(inflectUnit(unit, scaled));
  return parts.join(' ');
}

// ---------- Składniki i kroki jako zwykły tekst (jedna pozycja w linii) ----------

/** Skróty jednostek miary - rozpoznawane tylko po liczbie ("200 g mąki"). */
const SHORT_UNITS = new Map([
  ['g', 'g'], ['gr', 'g'], ['gr.', 'g'], ['kg', 'kg'], ['dag', 'dag'], ['dkg', 'dag'], ['mg', 'mg'],
  ['ml', 'ml'], ['l', 'l'], ['dl', 'dl'], ['cl', 'cl'],
  ['szt', 'szt.'], ['szt.', 'szt.'], ['op', 'op.'], ['op.', 'op.'], ['opak.', 'op.'],
  ['łyż.', 'łyżka'], ['łyżecz.', 'łyżeczka'], ['szkl.', 'szklanka'],
]);
const LINE_BULLET = /^\s*(?:[-–—•*·▪◦●○►✓✔]+\s*)+/u;
const STEP_PREFIX = /^\s*(?:(?:krok|etap)\s*\d+\s*[.:)\-–]?|\d{1,2}\s*[.)]|\d{1,2}\s*[-–:]\s)\s*/iu;
const QUANTITY_AT_START =
  /^(\d+(?:[.,]\d+)?\s+i\s+\d+\s*\/\s*\d+|\d+\s+\d+\s*\/\s*\d+|\d+\s*\/\s*\d+|\d+(?:[.,]\d+)?\s*[¼½¾⅓⅔⅛]|[¼½¾⅓⅔⅛]|\d+(?:[.,]\d+)?)(?![\d/,.]*\d)/u;
const RANGE_AT_START = /^(\d+(?:[.,]\d+)?)\s*(?:-|–|—|do)\s*(\d+(?:[.,]\d+)?)(?![\d/])/u;

/**
 * Jedna linia listy składników -> { name, quantity, unit }.
 * "200 g mąki" -> {name: "mąki", quantity: 200, unit: "g"}; "szczypta soli" -> unit "szczypta";
 * "1 1/2 szklanki mleka", "½ łyżeczki", "2 i 1/2 kg". Zakres ("2-3 ząbki czosnku") trafia w całości
 * do jednostki ("2-3 ząbki"), żeby nic nie zginęło, a nazwa została czysta ("czosnku").
 * Pusta linia lub nagłówek zakończony ":" -> null.
 */
export function parseIngredientLine(line) {
  const text = String(line ?? '').replace(LINE_BULLET, '').replace(/\s+/g, ' ').trim();
  if (!text || text.endsWith(':')) return null;

  let rest = text;
  let quantity = null;
  let range = null;
  const rangeMatch = rest.match(RANGE_AT_START);
  if (rangeMatch) {
    range = `${rangeMatch[1]}-${rangeMatch[2]}`;
    rest = rest.slice(rangeMatch[0].length).trim();
  } else {
    const match = rest.match(QUANTITY_AT_START);
    if (match) {
      const raw = match[1].replace(/\s+i\s+/, ' ');
      const value = parseQuantity(raw);
      if (!Number.isNaN(value) && value != null) {
        quantity = value;
        rest = rest.slice(match[0].length).trim();
      }
    }
  }
  const counted = quantity != null || range != null;

  let unit = null;
  const word = rest.match(/^(\p{Ll}+\.?)(?=\s|$)/u);
  if (word) {
    const token = word[1];
    const bare = token.replace(/\.$/, '');
    const remainder = rest.slice(token.length).trim();
    // Jednostka tylko wtedy, gdy po niej jest jeszcze nazwa ("2 łyżki" to nie składnik "łyżki").
    if (remainder) {
      if (counted && SHORT_UNITS.has(token)) unit = SHORT_UNITS.get(token);
      else if (counted && SHORT_UNITS.has(bare)) unit = SHORT_UNITS.get(bare);
      else if (UNIT_LOOKUP.has(bare)) unit = bare;
      if (unit) rest = remainder;
    }
  }
  if (range) {
    const rangeUnit = unit ? `${range} ${unit}` : range;
    if (rest && rangeUnit.length <= 20) return { name: rest, quantity: null, unit: rangeUnit };
    return { name: text, quantity: null, unit: null };
  }
  // Sama liczba bez nazwy ("3") zostaje nazwą - nic nie ginie, a walidacja nazwy zadziała normalnie.
  return { name: rest || text, quantity: rest ? quantity : null, unit: rest ? unit : null };
}

/** Wartość ilości do edycji: ułamki zwykłe jako znaki (½), reszta z przecinkiem. */
export function quantityToText(quantity) {
  if (quantity == null) return '';
  const whole = Math.floor(quantity + 1e-9);
  const frac = quantity - whole;
  for (const [fraction, glyph] of FRACTION_GLYPHS) {
    if (Math.abs(frac - fraction) < 0.001) return whole ? `${whole} ${glyph}` : glyph;
  }
  return String(round4(quantity)).replace('.', ',');
}

/** Składnik z serwera -> linia do edycji ("200 g mąki"). Odwrotność parseIngredientLine. */
export function ingredientToLine({ name, quantity, unit }) {
  return [quantityToText(quantity), unit ? inflectUnit(unit, quantity) : '', name].filter(Boolean).join(' ');
}

/** Tekst z krokami -> lista kroków (jedna linia = jeden krok, bez "1." / "Krok 1:"). */
export function parseSteps(text) {
  return String(text ?? '')
    .split(/\r?\n/)
    .map((line) => line.replace(LINE_BULLET, '').replace(STEP_PREFIX, '').replace(/\s+/g, ' ').trim())
    .filter((line) => line && !/^(?:krok|etap)\s*\d*\s*[.:]?$/iu.test(line));
}

export function formatDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleDateString('pl-PL', { day: 'numeric', month: 'long', year: 'numeric' });
}
