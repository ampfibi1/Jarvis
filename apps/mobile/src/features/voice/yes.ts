import { normalizeUtterance } from './stopWords';

/**
 * An OK is only ever tapped: a voice from the TV must not be able to give it. So "yes" is
 * not taken for a new wish either, which would throw away what is waiting for the OK.
 */
const YES = new Set([
  'yes', 'yeah', 'yep', 'ok', 'okay', 'sure', 'go', 'ahead', 'do', 'it', 'allow', 'approve', 'please', 'fine',
  'sí', 'si', 'claro', 'vale', 'dale', 'نعم', 'ايوه', 'أيوه', 'موافق', 'تمام', 'हाँ', 'हां', 'जी', 'ठीक', 'है',
  'haan', 'han', 'ha', 'ji', 'thik', 'theek', 'hai', 'হ্যাঁ', 'হ্যা', 'হা', 'জি', 'ঠিক', 'আছে', 'oui', 'ja', 'sim', 'da', 'да',
]);

export function isYes(text: string): boolean {
  const words = normalizeUtterance(text).split(' ').filter(Boolean);
  return words.length > 0 && words.length <= 4 && words.every((w) => YES.has(w));
}
