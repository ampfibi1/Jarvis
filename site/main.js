import { water } from './water.js';

const $ = (id) => document.getElementById(id);
const wait = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0.35 : 1;

// --- the parts of the demo ---
const ball = $('ball');
const LOOKS = {
  idle: { colour: 'blue', pace: 0.7 },
  listening: { colour: 'blue', pace: 0.9 },
  working: { colour: 'blue', pace: 3.2, busy: 1 },
  waiting: { colour: 'amber', pace: 1 },
  done: { colour: 'green', pace: 1.2 },
  stopped: { colour: 'red', pace: 0.12 },
};
const ballWater = water(ball, LOOKS.idle);
const micWater = water($('mic'), { ...LOOKS.idle, dense: 0.75 });
/** How loud the pretend voice is, 0..1; the water vibrates with it. */
function voice(level) {
  ballWater.level = micWater.level = level;
}

const STATES = {
  idle: ['Ready', ''],
  listening: ['Listening', 'blue'],
  working: ['Working', 'blue'],
  waiting: ['Needs your OK', 'amber'],
  done: ['Ready', ''],
  stopped: ['Stopped', 'red'],
};
function show(mode) {
  ball.classList.toggle('awake', mode !== 'idle');
  ballWater.look(LOOKS[mode]);
  micWater.look({ ...LOOKS[mode === 'stopped' ? 'idle' : mode], dense: 0.75 });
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
  show('working');
  const p = say('step now', text, lang);
  await t.sleep(700);
  await does();
  p.classList.remove('now');
  await t.sleep(350);
}
function finish(text, lang) {
  show('done');
  ballWater.touch();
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
    show('waiting');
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
  glideExamples();
  openApp(null);
  log.replaceChildren();
  show('listening');
  micWater.touch();
  try {
    const [words, lang] = WORDS[name];
    const me_ = say('me', '', lang);
    for (const word of words.split(' ')) {
      voice(0.4 + 0.6 * Math.random());
      me_.textContent += (me_.textContent ? ' ' : '') + word;
      await t.sleep(170);
    }
    voice(0);
    await t.sleep(400);
    await tasks[name](t);
    await t.sleep(5000);
    show('idle');
  } catch (e) {
    if (!(e instanceof Ended)) throw e;
  } finally {
    if (run === me) voice(0);
  }
}

function stop() {
  run++;
  voice(0);
  $('send').classList.remove('asked');
  for (const el of log.querySelectorAll('.now')) el.classList.remove('now');
  for (const el of log.querySelectorAll('.ask div, .talk > button')) el.remove();
  if ($('state').className === 'red') return;
  show('stopped');
  say('answer', 'Stopped. Nothing runs until you resume.');
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = 'Resume JARVIS';
  b.addEventListener('click', () => {
    openApp(null);
    show('idle');
    log.replaceChildren();
    say('hint', 'Tap the microphone and I play the next example');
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
show('idle');
say('hint', 'Tap the microphone and I play an example');

// --- a pill that glides between tabs ---
/** Returns a function that brings the pill back to the chosen tab. */
function pill(box, items, chosen) {
  const it = document.createElement('i');
  it.className = 'pill';
  it.setAttribute('aria-hidden', 'true');
  box.prepend(it);
  let shown = false;
  const to = (el) => {
    if (!el) {
      shown = false;
      it.style.opacity = 0;
      return;
    }
    if (!shown) it.style.transition = 'opacity .2s'; // appears in place, and glides from there
    it.style.width = `${el.offsetWidth}px`;
    it.style.height = `${el.offsetHeight}px`;
    it.style.transform = `translate(${el.offsetLeft}px, ${el.offsetTop}px)`;
    if (!shown) void it.offsetWidth;
    it.style.transition = '';
    it.style.opacity = 1;
    shown = true;
  };
  const back = () => to(items.find(chosen));
  for (const el of items) {
    el.addEventListener('pointerenter', (e) => e.pointerType === 'mouse' && to(el));
    el.addEventListener('focus', () => to(el));
    el.addEventListener('blur', back);
  }
  box.addEventListener('pointerleave', back);
  new ResizeObserver(back).observe(box);
  return back;
}
const examples = [...document.querySelectorAll('[data-play]')];
const glideExamples = pill(examples[0].parentElement, examples, (b) => b.getAttribute('aria-pressed') === 'true');

const tabs = [...document.querySelectorAll('nav a')];
const glideTabs = pill(document.querySelector('nav'), tabs, (a) => a.hasAttribute('aria-current'));
const parts = tabs.map((a) => document.querySelector(a.hash));
let part = -1;
function follow() {
  // The last part whose beginning has passed the upper third of the window. On a tall
  // window the last one never gets there: it counts at the end of the page.
  const end = scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
  const now = end ? parts.length - 1 : Math.max(0, parts.findLastIndex((p) => p.getBoundingClientRect().top < innerHeight / 3));
  if (now === part) return;
  part = now;
  tabs.forEach((a, i) => (i === now ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current')));
  if (!document.querySelector('nav:hover')) glideTabs();
}
addEventListener('scroll', follow, { passive: true });
follow();

// --- buttons that lean towards the mouse, on a PC ---
if (matchMedia('(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)').matches) {
  const magnets = [...document.querySelectorAll('.button, #copy, #mic, #stop')].map((el) => ({ el, x: 0, y: 0 }));
  for (const { el } of magnets) el.classList.add('magnet');
  const REACH = 36; // how far from its edge a button feels the mouse
  const MOST = 9; // how far it moves
  const pull = (e) => {
    for (const m of magnets) {
      const at = m.el.getBoundingClientRect();
      const dx = e.clientX - (at.left + at.width / 2 - m.x);
      const dy = e.clientY - (at.top + at.height / 2 - m.y);
      const near = e.type === 'pointermove' && Math.abs(dx) < at.width / 2 + REACH && Math.abs(dy) < at.height / 2 + REACH;
      const lean = (d, half) => (near ? Math.max(-MOST, Math.min(MOST, (d / (half + REACH)) * MOST * 1.6)) : 0);
      const [x, y] = [lean(dx, at.width / 2), lean(dy, at.height / 2)];
      if (x === m.x && y === m.y) continue;
      [m.x, m.y] = [x, y];
      m.el.style.setProperty('--pull-x', `${x.toFixed(1)}px`);
      m.el.style.setProperty('--pull-y', `${y.toFixed(1)}px`);
    }
  };
  addEventListener('pointermove', pull, { passive: true });
  document.documentElement.addEventListener('pointerleave', pull);
}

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
