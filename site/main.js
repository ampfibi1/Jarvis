import { water } from './water.js';

const $ = (id) => document.getElementById(id);
const wait = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0.35 : 1;

// --- the parts of the demo ---
const bar = $('bar');
const LOOKS = {
  idle: { colour: 'blue', pace: 0.7, wild: 0.1, dense: 0 },
  working: { colour: 'blue', pace: 1.9, wild: 0.5, dense: 1 },
  waiting: { colour: 'amber', pace: 1.1, wild: 0.25, dense: 1 },
  done: { colour: 'green', pace: 1.4, wild: 0.35, dense: 1 },
  stopped: { colour: 'red', pace: 0.12, wild: 0, dense: 1 },
};
const barWater = water(bar, LOOKS.idle, 26);
const micWater = water($('mic'), { colour: 'blue', pace: 0.8, wild: 0.12, dense: 0.35 }, 22);
water($('stop'), { colour: 'red', pace: 0.7, wild: 0.08, dense: 0.9 }, 14);

const STATES = {
  idle: ['Ready', ''],
  listening: ['Listening', 'blue'],
  working: ['Working', 'blue'],
  waiting: ['Needs your OK', 'amber'],
  done: ['Ready', ''],
  stopped: ['Stopped', 'red'],
};
function show(mode, text = '') {
  bar.classList.toggle('open', Boolean(text));
  bar.classList.toggle('stoppable', mode === 'working' || mode === 'waiting');
  $('bar-stop').tabIndex = mode === 'working' || mode === 'waiting' ? 0 : -1;
  $('bar-text').textContent = text;
  if (LOOKS[mode]) barWater.look(LOOKS[mode]);
  const [word, colour] = STATES[mode];
  $('state').className = colour;
  $('state').replaceChildren(document.createElement('i'), word);
}

const log = $('talk-log');
function say(kind, text, lang) {
  const p = document.createElement('p');
  p.className = kind;
  p.textContent = text;
  if (lang) p.lang = lang;
  log.append(p);
  log.scrollTop = log.scrollHeight;
  return p;
}

const KEYS = ['%', 'CE', 'C', '⌫', '1/x', 'x²', '√x', '÷', '7', '8', '9', '×', '4', '5', '6', '−', '1', '2', '3', '+', '±', '0', '.', '='];
const keys = Object.fromEntries(
  KEYS.map((k) => {
    const s = document.createElement('span');
    s.textContent = k;
    if (k === '=') s.className = 'eq';
    $('keys').append(s);
    return [k, s];
  }),
);
const apps = { calc: $('app-calc'), note: $('app-note'), mail: $('app-mail') };
function openApp(name) {
  for (const [n, el] of Object.entries(apps)) el.hidden = n !== name;
}

// --- one task at a time; a new one or STOP ends the one before ---
class Ended extends Error {}
let run = 0;
function clock(me) {
  const alive = () => {
    if (run !== me) throw new Ended();
  };
  return {
    alive,
    sleep: async (ms) => {
      await new Promise((r) => setTimeout(r, ms * wait));
      alive();
    },
  };
}
async function step(t, text, does, lang) {
  show('working', text);
  const p = say('step now', text, lang);
  await t.sleep(700);
  await does();
  p.classList.remove('now');
  await t.sleep(350);
}
function finish(text, lang) {
  show('done', text);
  barWater.hit(0.5, 1);
  say('answer', text, lang);
}

const tasks = {
  async calc(t) {
    $('sum').textContent = '';
    $('display').textContent = '0';
    await step(t, 'Open Calculator', () => openApp('calc'));
    await step(t, 'Press 2, 3, 4, 0, ×, 1, 5, %, =', async () => {
      let typed = '';
      for (const k of ['2', '3', '4', '0', '×', '1', '5', '%', '=']) {
        keys[k].classList.add('down');
        if (k === '×') {
          $('sum').textContent = '2,340 ×';
          typed = '';
        } else if (k === '%') {
          $('sum').textContent = '2,340 × 0.15';
          $('display').textContent = '0.15';
        } else if (k === '=') {
          $('sum').textContent = '2,340 × 0.15 =';
          $('display').textContent = '351';
        } else {
          typed += k;
          $('display').textContent = Number(typed).toLocaleString('en');
        }
        try {
          await t.sleep(190);
        } finally {
          keys[k].classList.remove('down');
        }
      }
    });
    await step(t, 'Read the result: 351', () => undefined);
    finish('15 percent of 2,340 is 351.');
  },
  async note(t) {
    $('paper').textContent = '';
    await step(t, 'নোটপ্যাড খুলছি', () => openApp('note'), 'bn');
    await step(
      t,
      'লিখছি',
      async () => {
        for (const letter of 'আমি আজ দেরি করে আসব') {
          $('paper').textContent += letter;
          await t.sleep(70);
        }
      },
      'bn',
    );
    finish('নোটপ্যাডে লেখা হয়েছে।', 'bn');
  },
  async mail(t) {
    $('send').className = 'send';
    $('send').textContent = 'Send';
    await step(t, 'Open the draft to Rahim', () => openApp('mail'));
    show('waiting', 'Needs your OK on your phone');
    $('send').classList.add('asked');
    const yes = await ask('Click “Send” in Mail', 'The report goes to Rahim. This cannot be undone.');
    t.alive();
    $('send').classList.remove('asked');
    if (!yes) return finish('OK, I did not send it.');
    await step(t, 'Click “Send”', async () => {
      $('send').classList.add('down');
      await t.sleep(200);
      $('send').className = 'send';
      $('send').textContent = 'Sent';
    });
    finish('The report is on its way to Rahim.');
  },
};
const WORDS = {
  calc: ['Work out 15 percent of 2,340'],
  note: ['নোটপ্যাডে লিখো আমি আজ দেরি করে আসব', 'bn'],
  mail: ['Send the report to Rahim'],
};

function ask(what, why) {
  return new Promise((answer) => {
    const box = document.createElement('div');
    box.className = 'ask';
    const head = document.createElement('b');
    head.textContent = what;
    const small = document.createElement('small');
    small.textContent = why;
    const row = document.createElement('div');
    for (const [word, value] of [['Reject', false], ['Approve', true]]) {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = word;
      if (value) b.className = 'yes';
      b.addEventListener('click', () => {
        row.remove();
        small.textContent = value ? 'You approved it' : 'You rejected it';
        answer(value);
      });
      row.append(b);
    }
    box.append(head, small, row);
    log.append(box);
    log.scrollTop = log.scrollHeight;
  });
}

let next = 0;
async function play(name) {
  const me = ++run;
  const t = clock(me);
  next = Object.keys(tasks).indexOf(name) + 1;
  for (const b of document.querySelectorAll('[data-play]')) b.setAttribute('aria-pressed', String(b.dataset.play === name));
  openApp(null);
  log.replaceChildren();
  show('listening');
  barWater.look(LOOKS.idle);
  micWater.hit(0.5, 0.8);
  try {
    const [words, lang] = WORDS[name];
    const me_ = say('me', '', lang);
    for (const word of words.split(' ')) {
      micWater.level = 0.4 + 0.6 * Math.random();
      me_.textContent += (me_.textContent ? ' ' : '') + word;
      await t.sleep(170);
    }
    micWater.level = 0;
    await t.sleep(400);
    await tasks[name](t);
    await t.sleep(5000);
    show('idle');
  } catch (e) {
    if (!(e instanceof Ended)) throw e;
  } finally {
    if (run === me) micWater.level = 0;
  }
}

function stop() {
  run++;
  micWater.level = 0;
  $('send').classList.remove('asked');
  for (const el of log.querySelectorAll('.ask div, .talk > button')) el.remove();
  if ($('state').className === 'red') return;
  show('stopped', 'Stopped');
  say('answer', 'Stopped. Nothing runs until you resume.');
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = 'Resume JARVIS';
  b.addEventListener('click', () => {
    openApp(null);
    show('idle');
    log.replaceChildren();
    say('hint', 'Tap the water and I play the next example');
  });
  log.append(b);
  log.scrollTop = log.scrollHeight;
}

for (const b of document.querySelectorAll('[data-play]')) {
  b.addEventListener('click', () => {
    void play(b.dataset.play);
    if (innerWidth <= 720) $('demo').scrollIntoView({ block: 'start' });
  });
}
$('mic').addEventListener('click', () => void play(Object.keys(tasks)[next % 3]));
$('stop').addEventListener('click', stop);
$('bar-stop').addEventListener('click', stop);
show('idle');
say('hint', 'Tap the water and I play an example');

// Play the first one by itself, once, when it can be seen.
const seen = new IntersectionObserver(
  (all) => {
    if (!all.some((e) => e.isIntersecting)) return;
    seen.disconnect();
    setTimeout(() => {
      if (run === 0) void play('calc');
    }, 1400);
  },
  { threshold: 0.4 },
);
seen.observe($('demo'));

// --- the sealed stream ---
water($('pipe'), { colour: 'blue', pace: 1.5, wild: 0.2, dense: 0.8 }, 26);
const cipher = $('cipher');
const scramble = () => {
  const bytes = crypto.getRandomValues(new Uint8Array(14));
  cipher.textContent = [...bytes].map((b) => b.toString(16).padStart(2, '0')).join(' ');
};
scramble();
if (wait === 1) setInterval(() => document.hidden || scramble(), 900);

// --- copy ---
$('copy').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText($('line').textContent);
    $('copy').textContent = 'Copied';
  } catch {
    getSelection()?.selectAllChildren($('line')); // the browser does not allow it: select it at least
  }
  setTimeout(() => ($('copy').textContent = 'Copy'), 2000);
});
