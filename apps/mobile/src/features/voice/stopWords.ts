/**
 * Emergency-stop phrase detection (English, Bangla, Banglish).
 *
 * Returns true only when the WHOLE utterance is a stop command, e.g. "stop",
 * "Stop!", "থামো।", "thamo", "বন্ধ করো", "cancel please", "jarvis stop".
 * Sentences that merely contain a stop word ("stop the music in Spotify",
 * "cancel my meeting") are normal tasks and return false.
 */

/** Words that by themselves mean "stop now". */
const CORE = new Set([
  // English
  'stop',
  'cancel',
  'abort',
  'halt',
  // Bangla
  'থামো',
  'থামাও',
  'থাম',
  'বন্ধ',
  'থামুন',
  // Banglish (romanised Bangla)
  'thamo',
  'thamao',
  'tham',
  'thamun',
  'bondho',
  'bondo',
  'bonddho',
  'bandho',
]);

/** Words allowed around a core word without changing the meaning. */
const FILLER = new Set([
  'please',
  'now',
  'it',
  'jarvis',
  'right',
  'everything',
  'all',
  'koro',
  'kor',
  'korun',
  'ekhon',
  'ekhuni',
  'sob',
  'shob',
  'জারভিস',
  'করো',
  'কর',
  'করুন',
  'এখন',
  'এখনই',
  'সব',
]);

const MAX_TOKENS = 4;

export function normalizeUtterance(text: string): string {
  return text
    .normalize('NFC')
    .toLowerCase()
    // Punctuation and symbols (incl. Bangla danda "।"), keep letters, marks and digits.
    .replace(/[\p{P}\p{S}]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function isStopCommand(text: string): boolean {
  const norm = normalizeUtterance(text);
  if (!norm) return false;
  const tokens = norm.split(' ');
  if (tokens.length > MAX_TOKENS) return false;
  let sawCore = false;
  for (const t of tokens) {
    if (CORE.has(t)) sawCore = true;
    else if (!FILLER.has(t)) return false;
  }
  return sawCore;
}
