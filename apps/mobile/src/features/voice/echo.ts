import { normalizeUtterance } from './stopWords';

/**
 * While JARVIS speaks, the microphone hears JARVIS too. Words that JARVIS is just saying
 * are not the user's. A few may be misheard, so most of them have to fit.
 */
export function isEcho(heard: string, spoken: string): boolean {
  const said = normalizeUtterance(spoken);
  const words = normalizeUtterance(heard).split(' ').filter(Boolean);
  if (!said || words.length === 0) return words.length === 0;
  const known = new Set(said.split(' '));
  // Languages without spaces come as one long word.
  const fits = words.filter((w) => known.has(w) || (w.length > 3 && said.includes(w))).length;
  return fits / words.length > 0.6;
}
