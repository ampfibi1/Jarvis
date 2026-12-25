import type { Language } from '../protocol/types';

/**
 * The few sentences the phone itself says. Everything else JARVIS says is written
 * by the AI in the language you spoke. A language missing here is told in English.
 */
export interface Spoken {
  done: string;
  stopped: string;
  /** Before the reason, when there is one. */
  failed: string;
  needInfo: string;
  /** Before the action that needs an OK. */
  needOk: string;
}

export const SPOKEN: Record<string, Spoken> = {
  en: { done: 'Done.', stopped: 'Stopped.', failed: "I couldn't finish.", needInfo: 'I need more information.', needOk: 'I need your OK on this device:' },
  es: { done: 'Listo.', stopped: 'Detenido.', failed: 'No pude terminar.', needInfo: 'Necesito más información.', needOk: 'Necesito tu permiso en este dispositivo:' },
  pt: { done: 'Pronto.', stopped: 'Parado.', failed: 'Não consegui terminar.', needInfo: 'Preciso de mais informações.', needOk: 'Preciso da sua aprovação neste dispositivo:' },
  fr: { done: "C'est fait.", stopped: 'Arrêté.', failed: "Je n'ai pas pu terminer.", needInfo: "J'ai besoin de plus d'informations.", needOk: "J'ai besoin de votre accord sur cet appareil :" },
  de: { done: 'Erledigt.', stopped: 'Angehalten.', failed: 'Ich konnte es nicht abschließen.', needInfo: 'Ich brauche mehr Informationen.', needOk: 'Ich brauche dein OK auf diesem Gerät:' },
  it: { done: 'Fatto.', stopped: 'Fermato.', failed: 'Non sono riuscito a finire.', needInfo: 'Ho bisogno di più informazioni.', needOk: 'Mi serve il tuo OK su questo dispositivo:' },
  nl: { done: 'Klaar.', stopped: 'Gestopt.', failed: 'Het is niet gelukt.', needInfo: 'Ik heb meer informatie nodig.', needOk: 'Ik heb je akkoord nodig op dit apparaat:' },
  pl: { done: 'Gotowe.', stopped: 'Zatrzymano.', failed: 'Nie udało się dokończyć.', needInfo: 'Potrzebuję więcej informacji.', needOk: 'Potrzebuję twojej zgody na tym urządzeniu:' },
  cs: { done: 'Hotovo.', stopped: 'Zastaveno.', failed: 'Nepodařilo se to dokončit.', needInfo: 'Potřebuji více informací.', needOk: 'Potřebuji váš souhlas na tomto zařízení:' },
  ro: { done: 'Gata.', stopped: 'Oprit.', failed: 'Nu am putut termina.', needInfo: 'Am nevoie de mai multe informații.', needOk: 'Am nevoie de acordul tău pe acest dispozitiv:' },
  hu: { done: 'Kész.', stopped: 'Leállítva.', failed: 'Nem sikerült befejezni.', needInfo: 'Több információra van szükségem.', needOk: 'A jóváhagyásodra van szükségem ezen az eszközön:' },
  sv: { done: 'Klart.', stopped: 'Stoppat.', failed: 'Jag kunde inte slutföra det.', needInfo: 'Jag behöver mer information.', needOk: 'Jag behöver ditt godkännande på den här enheten:' },
  da: { done: 'Færdig.', stopped: 'Stoppet.', failed: 'Jeg kunne ikke gøre det færdigt.', needInfo: 'Jeg har brug for flere oplysninger.', needOk: 'Jeg skal bruge dit OK på denne enhed:' },
  nb: { done: 'Ferdig.', stopped: 'Stoppet.', failed: 'Jeg klarte ikke å fullføre.', needInfo: 'Jeg trenger mer informasjon.', needOk: 'Jeg trenger ditt OK på denne enheten:' },
  fi: { done: 'Valmis.', stopped: 'Pysäytetty.', failed: 'En saanut sitä valmiiksi.', needInfo: 'Tarvitsen lisätietoja.', needOk: 'Tarvitsen hyväksyntäsi tällä laitteella:' },
  el: { done: 'Έτοιμο.', stopped: 'Σταμάτησα.', failed: 'Δεν μπόρεσα να ολοκληρώσω.', needInfo: 'Χρειάζομαι περισσότερες πληροφορίες.', needOk: 'Χρειάζομαι την έγκρισή σου σε αυτή τη συσκευή:' },
  tr: { done: 'Tamam.', stopped: 'Durduruldu.', failed: 'Tamamlayamadım.', needInfo: 'Daha fazla bilgiye ihtiyacım var.', needOk: 'Bu cihazda onayına ihtiyacım var:' },
  ru: { done: 'Готово.', stopped: 'Остановлено.', failed: 'Не получилось закончить.', needInfo: 'Мне нужно больше информации.', needOk: 'Нужно ваше подтверждение на этом устройстве:' },
  uk: { done: 'Готово.', stopped: 'Зупинено.', failed: 'Не вдалося завершити.', needInfo: 'Мені потрібно більше інформації.', needOk: 'Потрібне ваше підтвердження на цьому пристрої:' },
  ar: { done: 'تم.', stopped: 'توقفت.', failed: 'لم أتمكن من الإكمال.', needInfo: 'أحتاج إلى مزيد من المعلومات.', needOk: 'أحتاج إلى موافقتك على هذا الجهاز:' },
  fa: { done: 'انجام شد.', stopped: 'متوقف شد.', failed: 'نتوانستم تمام کنم.', needInfo: 'به اطلاعات بیشتری نیاز دارم.', needOk: 'به تأیید شما روی این دستگاه نیاز دارم:' },
  ur: { done: 'ہو گیا۔', stopped: 'روک دیا۔', failed: 'میں مکمل نہیں کر سکا۔', needInfo: 'مجھے مزید معلومات چاہئیں۔', needOk: 'مجھے اس ڈیوائس پر آپ کی اجازت چاہیے:' },
  he: { done: 'בוצע.', stopped: 'נעצר.', failed: 'לא הצלחתי לסיים.', needInfo: 'אני צריך מידע נוסף.', needOk: 'אני צריך את האישור שלך במכשיר הזה:' },
  hi: { done: 'हो गया।', stopped: 'रोक दिया।', failed: 'मैं पूरा नहीं कर सका।', needInfo: 'मुझे और जानकारी चाहिए।', needOk: 'मुझे इस डिवाइस पर आपकी अनुमति चाहिए:' },
  bn: { done: 'হয়েছে।', stopped: 'থামিয়েছি।', failed: 'আমি শেষ করতে পারিনি।', needInfo: 'আমার আরও তথ্য দরকার।', needOk: 'এই ডিভাইসে আপনার অনুমতি দরকার:' },
  'bn-Latn': { done: 'Hoyeche.', stopped: 'Thamiyechi.', failed: 'Ami shesh korte parini.', needInfo: 'Amar aro tothyo dorkar.', needOk: 'Ei device e apnar onumoti dorkar:' },
  'hi-Latn': { done: 'Ho gaya.', stopped: 'Rok diya.', failed: 'Main poora nahi kar saka.', needInfo: 'Mujhe aur jaankari chahiye.', needOk: 'Is device par aapki anumati chahiye:' },
  ta: { done: 'முடிந்தது.', stopped: 'நிறுத்தப்பட்டது.', failed: 'என்னால் முடிக்க முடியவில்லை.', needInfo: 'எனக்கு மேலும் தகவல் தேவை.', needOk: 'இந்தச் சாதனத்தில் உங்கள் அனுமதி தேவை:' },
  te: { done: 'పూర్తయింది.', stopped: 'ఆపేశాను.', failed: 'నేను పూర్తి చేయలేకపోయాను.', needInfo: 'నాకు మరింత సమాచారం కావాలి.', needOk: 'ఈ పరికరంలో మీ అనుమతి కావాలి:' },
  mr: { done: 'झाले.', stopped: 'थांबवले.', failed: 'मी पूर्ण करू शकलो नाही.', needInfo: 'मला अधिक माहिती हवी आहे.', needOk: 'मला या डिव्हाइसवर तुमची परवानगी हवी आहे:' },
  zh: { done: '完成了。', stopped: '已停止。', failed: '我没能完成。', needInfo: '我需要更多信息。', needOk: '需要你在此设备上确认：' },
  'zh-Hant': { done: '完成了。', stopped: '已停止。', failed: '我沒能完成。', needInfo: '我需要更多資訊。', needOk: '需要你在此裝置上確認：' },
  ja: { done: '完了しました。', stopped: '停止しました。', failed: '完了できませんでした。', needInfo: 'もう少し情報が必要です。', needOk: 'このデバイスで許可してください：' },
  ko: { done: '완료했습니다.', stopped: '중지했습니다.', failed: '완료하지 못했습니다.', needInfo: '정보가 더 필요합니다.', needOk: '이 기기에서 승인이 필요합니다:' },
  id: { done: 'Selesai.', stopped: 'Dihentikan.', failed: 'Saya tidak bisa menyelesaikannya.', needInfo: 'Saya perlu informasi lebih lanjut.', needOk: 'Saya perlu persetujuan Anda di perangkat ini:' },
  ms: { done: 'Selesai.', stopped: 'Dihentikan.', failed: 'Saya tidak dapat menyelesaikannya.', needInfo: 'Saya perlukan maklumat lanjut.', needOk: 'Saya perlukan kelulusan anda pada peranti ini:' },
  fil: { done: 'Tapos na.', stopped: 'Itinigil.', failed: 'Hindi ko natapos.', needInfo: 'Kailangan ko ng dagdag na impormasyon.', needOk: 'Kailangan ko ang pahintulot mo sa device na ito:' },
  vi: { done: 'Xong.', stopped: 'Đã dừng.', failed: 'Tôi không thể hoàn thành.', needInfo: 'Tôi cần thêm thông tin.', needOk: 'Tôi cần bạn đồng ý trên thiết bị này:' },
  th: { done: 'เสร็จแล้ว', stopped: 'หยุดแล้ว', failed: 'ทำไม่สำเร็จ', needInfo: 'ต้องการข้อมูลเพิ่มเติม', needOk: 'ต้องการการอนุญาตของคุณบนอุปกรณ์นี้:' },
  sw: { done: 'Imekamilika.', stopped: 'Imesimamishwa.', failed: 'Sikuweza kumaliza.', needInfo: 'Nahitaji maelezo zaidi.', needOk: 'Nahitaji idhini yako kwenye kifaa hiki:' },
};

const ALIAS: Record<string, string> = { banglish: 'bn-Latn', no: 'nb', nn: 'nb', tl: 'fil', yue: 'zh-Hant', 'zh-TW': 'zh-Hant', 'zh-HK': 'zh-Hant' };

export function spokenFor(lang: Language | null): Spoken {
  const tag = ALIAS[lang ?? ''] ?? lang ?? 'en';
  // 'ta-Latn' has no row: English in Latin letters is easier than Tamil script.
  const base = /-Latn$/.test(tag) ? tag : (tag.split('-')[0] ?? '');
  return SPOKEN[tag] ?? SPOKEN[ALIAS[base] ?? base] ?? SPOKEN.en!;
}

/** Voices are listed per country on iPhones and in browsers, so give one. */
const VOICE: Record<string, string> = {
  en: 'en-US', es: 'es-ES', pt: 'pt-BR', fr: 'fr-FR', de: 'de-DE', it: 'it-IT', nl: 'nl-NL', pl: 'pl-PL',
  cs: 'cs-CZ', sk: 'sk-SK', ro: 'ro-RO', hu: 'hu-HU', bg: 'bg-BG', hr: 'hr-HR', sv: 'sv-SE', da: 'da-DK',
  nb: 'nb-NO', fi: 'fi-FI', el: 'el-GR', tr: 'tr-TR', ru: 'ru-RU', uk: 'uk-UA', ar: 'ar-SA', fa: 'fa-IR',
  ur: 'ur-PK', he: 'he-IL', hi: 'hi-IN', bn: 'bn-BD', ta: 'ta-IN', te: 'te-IN', mr: 'mr-IN', gu: 'gu-IN',
  kn: 'kn-IN', ml: 'ml-IN', pa: 'pa-IN', ne: 'ne-NP', si: 'si-LK', zh: 'zh-CN', 'zh-Hans': 'zh-CN',
  'zh-Hant': 'zh-TW', yue: 'zh-HK', ja: 'ja-JP', ko: 'ko-KR', id: 'id-ID', ms: 'ms-MY', fil: 'fil-PH',
  vi: 'vi-VN', th: 'th-TH', km: 'km-KH', my: 'my-MM', sw: 'sw-KE', ca: 'ca-ES',
};

/** Scripts, the language each usually means, and others written with it. */
const SCRIPTS: Array<[RegExp, string, string[]]> = [
  [/\p{Script=Bengali}/gu, 'bn', ['as']],
  [/\p{Script=Devanagari}/gu, 'hi', ['mr', 'ne', 'sa']],
  [/\p{Script=Arabic}/gu, 'ar', ['ur', 'fa', 'ps', 'sd', 'ug', 'ckb']],
  [/\p{Script=Hebrew}/gu, 'he', ['yi']],
  [/\p{Script=Cyrillic}/gu, 'ru', ['uk', 'bg', 'sr', 'mk', 'be', 'kk', 'ky', 'mn', 'tg', 'tt']],
  [/\p{Script=Greek}/gu, 'el', []],
  [/[\p{Script=Hiragana}\p{Script=Katakana}ー]/gu, 'ja', []], // ー is of no script by itself
  [/\p{Script=Hangul}/gu, 'ko', []],
  [/\p{Script=Han}/gu, 'zh', ['ja', 'yue']],
  [/\p{Script=Thai}/gu, 'th', []],
  [/\p{Script=Tamil}/gu, 'ta', []],
  [/\p{Script=Telugu}/gu, 'te', []],
  [/\p{Script=Gujarati}/gu, 'gu', []],
  [/\p{Script=Gurmukhi}/gu, 'pa', []],
  [/\p{Script=Kannada}/gu, 'kn', []],
  [/\p{Script=Malayalam}/gu, 'ml', []],
  [/\p{Script=Sinhala}/gu, 'si', []],
  [/\p{Script=Khmer}/gu, 'km', []],
  [/\p{Script=Myanmar}/gu, 'my', []],
  [/\p{Script=Lao}/gu, 'lo', []],
  [/\p{Script=Georgian}/gu, 'ka', []],
  [/\p{Script=Armenian}/gu, 'hy', []],
  [/\p{Script=Ethiopic}/gu, 'am', ['ti']],
];
const NON_LATIN = new Set(SCRIPTS.flatMap(([, main, others]) => [main, ...others]));
const ENGLISH = /\b(the|is|was|not|could|can't|couldn't|your|you|this|that|with|and|of)\b/gi;

/**
 * The voice that should read this text. What is written decides, not only what
 * was spoken: an English message read by a Bangla voice cannot be understood.
 */
export function speechVoice(text: string, lang: Language | null): string {
  const tag = lang && lang !== 'mixed' && lang !== 'banglish' ? lang : 'en';
  const base = tag.split('-')[0] ?? 'en';
  const written = (text.match(/\p{L}/gu) ?? []).join(''); // no vowel signs, as on the PC
  const letters = [...written].length;
  for (const [re, main, others] of SCRIPTS) {
    // Enough of it to matter; app names inside a sentence are often in Latin.
    if ((written.match(re)?.length ?? 0) * 4 < Math.max(letters, 1)) continue;
    const code = base === main || others.includes(base) ? tag : main;
    return VOICE[code] ?? VOICE[code.split('-')[0] ?? ''] ?? code;
  }
  if (letters > 0 && (NON_LATIN.has(base) || (text.match(ENGLISH)?.length ?? 0) >= 2)) return 'en-US';
  // "pt-PT" and "es-MX" already name a country.
  if (/^[a-z]{2,3}-[A-Z]{2}$/.test(tag)) return tag;
  return VOICE[tag] ?? VOICE[base] ?? tag;
}
