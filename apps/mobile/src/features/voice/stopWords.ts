/**
 * Emergency-stop phrase detection in many languages.
 *
 * It runs on the phone, before anything is sent, so it also works when the AI does
 * not. The STOP button needs no language at all.
 *
 * Returns true only when the WHOLE utterance is a stop command, e.g. "stop",
 * "Stop!", "থামো।", "thamo", "বন্ধ করো", "cancel please", "jarvis stop".
 * Sentences that merely contain a stop word ("stop the music in Spotify",
 * "cancel my meeting") are normal tasks and return false.
 */

/**
 * Words that by themselves mean "stop now". Left out on purpose because they are an
 * ordinary answer in another language: "seis" (six in Spanish), "acha" (okay in Hindi).
 */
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
  // Spanish, Portuguese, French, Italian, Romanian, Catalan
  'para', 'parar', 'pare', 'párate', 'detente', 'detén', 'detener', 'alto', 'cancela', 'cancelar',
  'arrête', 'arrêtez', 'arrêter', 'annule', 'annuler', 'annulez', 'ferma', 'fermati', 'fermo',
  'annulla', 'basta', 'oprește', 'opreștete', 'anulează', 'atura', 'aturat',
  // German, Dutch, Scandinavian, Finnish
  'stopp', 'stoppe', 'anhalten', 'abbrechen', 'aufhören', 'stoppen', 'annuleer', 'annuleren',
  'stoppa', 'avbryt', 'afbryd', 'stands', 'pysäytä', 'lopeta', 'peruuta',
  // Polish, Czech, Slovak, Hungarian, Croatian, Baltic
  'zatrzymaj', 'przestań', 'anuluj', 'zastav', 'zastavit', 'zrušit', 'zruš', 'állj', 'megállj',
  'mégse', 'stani', 'zaustavi', 'prekini', 'otkaži', 'sustok', 'stabdyk', 'apstājies', 'peata',
  // Russian, Ukrainian, Bulgarian, Greek
  'стоп', 'остановись', 'остановить', 'останови', 'хватит', 'отмена', 'отмени', 'стій', 'зупинись',
  'зупини', 'скасувати', 'спри', 'стой', 'σταμάτα', 'σταμάτησε', 'στοπ', 'ακύρωση', 'άκυρο',
  // Turkish, Azerbaijani, Uzbek
  'dur', 'durdur', 'iptal', 'dayandır', 'toxta', 'bekor',
  // Arabic, Persian, Urdu, Hebrew
  'توقف', 'قف', 'أوقف', 'اوقف', 'إلغاء', 'الغاء', 'ألغ', 'ایست', 'بایست', 'متوقف', 'لغو', 'رکو',
  'روکو', 'رک', 'منسوخ', 'עצור', 'עצרי', 'תפסיק', 'בטל', 'סטופ',
  // Hindi, Marathi, Nepali, Hinglish, Punjabi, Gujarati, Tamil, Telugu, Kannada, Malayalam
  'रुको', 'रुकिए', 'रुक', 'रोको', 'स्टॉप', 'बंद', 'रद्द', 'थांब', 'थांबा', 'रोक', 'ruko', 
  'roko', 'band', 'bandh', 'ਰੁਕੋ', 'ਰੋਕੋ', 'રોકો', 'ઊભા', 'நிறுத்து', 'நில்',
  'ఆపు', 'ఆగు', 'ನಿಲ್ಲಿಸು', 'നിർത്തൂ', 'നിർത്തുക', 'നിൽക്കൂ', 'නවත්වන්න',
  // Chinese, Japanese, Korean
  '停', '停止', '停下', '停下来', '停下來', '取消', '别动', '停一下', 'ストップ', '止まれ', '止まって',
  '止めて', 'やめて', '中止', 'キャンセル', '멈춰', '멈춰줘', '그만', '정지', '중지', '취소', '스톱',
  // Indonesian, Malay, Filipino, Vietnamese, Thai, Khmer, Burmese, Swahili, Amharic
  'berhenti', 'hentikan', 'batal', 'batalkan', 'setop', 'tigil', 'itigil', 'hinto', 'ihinto',
  'dừng', 'ngừng', 'huỷ', 'hủy', 'หยุด', 'หยุดนะ', 'ยกเลิก', 'ឈប់', 'ရပ်', 'simama',
  'sitisha', 'አቁም', 'ቁም',
]);

/** Words allowed around a core word. Never "na": "thamo na" means "do not stop". */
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
  // "now", "please", "everything", "it" and helper verbs in other languages
  'ahora', 'ya', 'favor', 'por', 'todo', 'agora', 'tudo', 'maintenant', 'tout', 's', 'il', 'te',
  'plaît', 'plait', 'jetzt', 'bitte', 'sofort', 'alles', 'nu', 'alsjeblieft', 'adesso', 'subito',
  'tutto', 'teraz', 'proszę', 'hned', 'prosím', 'сейчас', 'пожалуйста', 'всё', 'все', 'зараз',
  'şimdi', 'hemen', 'lütfen', 'et', 'الآن', 'فورا', 'فوراً', 'من', 'فضلك', 'کن', 'کنید', 'کرو',
  'करो', 'करें', 'कीजिए', 'अभी', 'जाओ', 'सब', 'karo', 'abhi', 'jao', 'kar', 'do', 'sekarang',
  'tolong', 'semua', 'lại', 'ngay', 'sasa', 'toi', 'jarvis', 'джарвис', 'जार्विस', 'جارفيس', '贾维斯',
]);

/** Commands of several words whose parts mean something else alone. */
const PHRASES = new Set(['hör auf', 'hou op', 'per favore basta', 'जारविस रुको', 'vypni to', 'tama na']);

const MAX_TOKENS = 6;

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
  if (PHRASES.has(norm)) return true;
  const tokens = norm.split(' ');
  if (tokens.length > MAX_TOKENS) return false;
  let sawCore = false;
  for (const t of tokens) {
    if (CORE.has(t)) sawCore = true;
    else if (!FILLER.has(t)) return false;
  }
  return sawCore;
}
