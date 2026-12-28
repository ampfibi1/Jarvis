import { normalizeUtterance } from './stopWords';

/** What the PC does at once, without its AI (GET /v1/simple). Null: an older PC. */
export interface Simple {
  /** What can be opened, as people call it. */
  names: string[];
  /** "open", in many languages, before a name… */
  before: string[];
  /** …and after it. */
  after: string[];
  phrases: string[];
}

const SEARCH = /^(?:search|look|find)(?: for| up)? .+ (?:on|in) (.+)$/;

interface Known {
  names: Set<string>;
  before: string[];
  after: string[];
  phrases: Set<string>;
}
const prepared = new WeakMap<Simple, Known>();

function known(simple: Simple): Known {
  let k = prepared.get(simple);
  if (!k) {
    k = {
      names: new Set(simple.names.map(normalizeUtterance)),
      before: simple.before.map((w) => `${normalizeUtterance(w)} `),
      after: simple.after.map((w) => ` ${normalizeUtterance(w)}`),
      phrases: new Set(simple.phrases.map(normalizeUtterance)),
    };
    prepared.set(simple, k);
  }
  return k;
}

/** Whether these words are a whole command, so that nobody has to wait for more of them. */
export function isSimple(text: string, simple: Simple | null): boolean {
  const said = normalizeUtterance(text);
  if (!simple || !said) return false;
  const { names, before, after, phrases } = known(simple);
  if (phrases.has(said)) return true;
  const opens = (name: string) => names.has(name) || names.has(name.replace(/^(?:the|my) /, ''));
  const searched = SEARCH.exec(said);
  if (searched?.[1] && opens(searched[1])) return true;
  return (
    before.some((w) => said.startsWith(w) && opens(said.slice(w.length))) ||
    after.some((w) => said.endsWith(w) && opens(said.slice(0, -w.length)))
  );
}
