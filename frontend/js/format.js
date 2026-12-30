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

export function formatDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleDateString('pl-PL', { day: 'numeric', month: 'long', year: 'numeric' });
}
