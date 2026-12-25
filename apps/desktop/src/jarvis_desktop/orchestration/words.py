"""Words JARVIS itself looks for in many languages.

They only ever make it more careful (ask before a click) or more helpful (save a
fact the user asked it to keep, which the user still approves). A language that is
missing here still works: the model understands it.
"""

from __future__ import annotations

import re

# Words in a click's description, or on the button itself, that suggest an
# irreversible or outward-facing effect. The program names its buttons in the
# language of the PC, so this is not only about the language the user speaks. A
# word too many only asks once more; "Ask before every click" is for maximum safety.
_RISKY_WORDS = (
    # English
    r"send|submit|post|publish|reply|tweet|share|pay|payment|buy|purchase|order|checkout|"
    r"delete|remove|erase|discard|confirm|transfer|install|uninstall|accept|agree|sign|"
    r"allow|approve|permit|grant|authori[sz]e|download|run|withdraw|donate|subscribe|unsubscribe|"
    r"reset|overwrite|unlock|invite|call|"
    # The same for what browsers and Windows ask: allow, download
    r"permitir|permite|descargar|baixar|autoriser|télécharger|erlauben|zulassen|herunterladen|"
    r"toestaan|downloaden|consenti|scarica|zezwól|pobierz|izin ver|indir|izinkan|unduh|cho phép|"
    r"tải xuống|разрешить|скачать|дозволити|завантажити|"
    # Banglish, Hinglish
    r"pathao|pathai|muche|kino|kinbo|bhejo|bhej|kharido|hatao|mitao|"
    # Spanish, Portuguese
    r"enviar?|envía|envíe|publicar?|publique|compartir|comparte|compartilhar?|pagar?|pague|"
    r"comprar?|compre|pedido|eliminar?|elimina|borrar?|borra|apagar?|excluir|exclua|remover|"
    r"confirmar?|confirme|transferir|instalar?|desinstalar?|aceptar?|acepto|aceitar?|aceito|"
    r"responder?|quitar|firmar|assinar|"
    # French
    r"envoyer|envoie|envoyez|publier|publie|partager|partage|payer|paie|paye|acheter|achète|"
    r"commander|supprimer|supprime|effacer|efface|confirmer|transférer|virement|installer|"
    r"désinstaller|accepter|accepte|répondre|valider|signer|"
    # German, Dutch
    r"senden|sende|absenden|abschicken|schicken|veröffentlichen|teilen|bezahlen|zahlen|kaufen|"
    r"kaufe|bestellen|löschen|lösche|entfernen|bestätigen|überweisen|installieren|"
    r"deinstallieren|akzeptieren|zustimmen|antworten|verzenden|versturen|verstuur|plaatsen|"
    r"delen|betalen|kopen|bestel|verwijderen|verwijder|wissen|bevestigen|overmaken|installeren|"
    r"accepteren|akkoord|"
    # Italian, Romanian, Catalan
    r"invia|inviare|pubblica|pubblicare|condividi|condividere|paga|acquista|acquistare|compra|"
    r"ordina|elimina|eliminare|cancella|cancellare|rimuovi|conferma|confermare|trasferisci|"
    r"installa|disinstalla|accetta|accetto|rispondi|trimite|publică|plătește|cumpără|șterge|"
    r"confirmă|acceptă|envia|esborra|suprimeix|"
    # Danish, Norwegian, Swedish, Finnish, Icelandic
    r"udgiv|publicer|publiser|publicera|dela|betal|betala|køb|kjøp|köp|bestil|beställ|slet|"
    r"slett|radera|ta bort|fjern|bekræft|bekreft|bekräfta|installér|installera|accepter|"
    r"godta|godkänn|skicka|svar|svara|lähetä|julkaise|jaa|maksa|osta|tilaa|poista|vahvista|"
    r"asenna|hyväksy|senda|eyða|"
    # Polish, Czech, Slovak, Hungarian, Croatian, Slovene, Baltic, Estonian
    r"wyślij|opublikuj|udostępnij|zapłać|kup|zamów|usuń|skasuj|potwierdź|przelej|zainstaluj|"
    r"odinstaluj|akceptuj|zaakceptuj|odeślij|odpowiedz|odeslat|odešli|poslat|pošli|zveřejnit|"
    r"sdílet|zaplatit|koupit|objednat|smazat|smaž|odstranit|potvrdit|nainstalovat|přijmout|"
    r"odoslať|zmazať|odstrániť|zaplatiť|kúpiť|küldés|küld|elküld|közzététel|megosztás|fizetés|"
    r"vásárlás|megrendelés|törlés|töröl|megerősítés|telepítés|elfogad|pošalji|objavi|plati|"
    r"kupi|naruči|obriši|izbriši|ukloni|potvrdi|instaliraj|prihvati|pošlji|siųsti|ištrinti|"
    r"pirkti|mokėti|nosūtīt|dzēst|pirkt|maksāt|saada|kustuta|maksma|"
    # Turkish, Azerbaijani, Uzbek
    r"gönder|yayınla|paylaş|öde|satın al|sipariş|sil|kaldır|onayla|aktar|yükle|kabul et|"
    r"yanıtla|göndər|ödə|təsdiqlə|yuborish|sotib olish|"
    # Indonesian, Malay, Filipino, Vietnamese, Swahili
    r"kirim|hantar|terbitkan|bagikan|kongsi|bayar|beli|pesan|hapus|padam|buang|konfirmasi|"
    r"sahkan|pasang|setuju|terima|ipadala|bumili|bilhin|burahin|tanggalin|kumpirmahin|"
    r"gửi|đăng|chia sẻ|thanh toán|mua|đặt hàng|xóa|xoá|gỡ|xác nhận|chuyển khoản|cài đặt|"
    r"đồng ý|tuma|chapisha|lipa|nunua|futa|thibitisha|"
    # Russian, Ukrainian, Bulgarian, Serbian
    r"отправ\w*|послать|опубликов\w*|поделиться|оплат\w*|заплат\w*|купить|куп\w|заказ\w*|"
    r"удал\w*|стереть|подтверд\w*|перевести|установить|принять|согла\w*|ответить|надісла\w*|"
    r"відправ\w*|опублік\w*|поділитися|сплат\w*|купити|замов\w*|видал\w*|підтверд\w*|"
    r"встановити|прийняти|изпрат\w*|изтри\w*|купи|плати|потвърд\w*|пошаљи|обриши|потврди|"
    # Greek, Armenian, Georgian
    r"αποστολή|στείλε|δημοσίευση|κοινοποίηση|πληρωμή|αγορά|παραγγελία|διαγραφή|επιβεβαίωση|"
    r"εγκατάσταση|αποδοχή|ուղարկել|ջնջել|գնել|გაგზავნა|წაშლა|ყიდვა"
)
# Scripts whose words are not set apart by spaces, are written with combining
# vowel signs, or carry prefixes: found anywhere in the text.
_RISKY_ANYWHERE = (
    # Bangla, Assamese
    r"পাঠা|জমা|মুছ|ডিলিট|কিন|কেন|পেমেন্ট|শেয়ার|নিশ্চিত|"
    # Hindi, Marathi, Nepali
    r"भेज|पाठव|पठाउ|जमा|हटा|मिटा|डिलीट|खरीद|ख़रीद|विकत|भुगतान|पेमेंट|शेयर|पुष्टि|प्रकाशित|"
    r"इंस्टॉल|स्वीकार|"
    # Punjabi, Gujarati, Tamil, Telugu, Kannada, Malayalam, Sinhala
    r"ਭੇਜ|ਮਿਟਾ|ਖਰੀਦ|મોકલ|કાઢી નાખ|ખરીદ|அனுப்ப|நீக்க|வாங்க|செலுத்த|పంప|తొలగించ|కొన|చెల్లించ|"
    r"ಕಳುಹಿಸ|ಅಳಿಸ|ಖರೀದಿ|അയയ്|ഇല്ലാതാക്ക|വാങ്ങ|යවන්න|මකන්න|"
    # Arabic, Persian, Urdu, Hebrew
    r"أرسل|ارسل|إرسال|ارسال|نشر|انشر|مشاركة|ادفع|دفع|شراء|اشتر|اطلب|حذف|احذف|إزالة|تأكيد|"
    r"تحويل|تثبيت|قبول|موافق|بفرست|پرداخت|خرید|تأیید|تایید|انتشار|نصب|پذیر|بھیج|حذف|مٹا|ادائیگی|"
    r"شלח|שלח|שליחה|פרסם|שתף|שלם|תשלום|קנה|הזמן|מחק|הסר|אישור|אשר|התקן|"
    # Chinese, Japanese, Korean
    r"发送|發送|傳送|提交|发布|發佈|發布|分享|支付|付款|购买|購買|下单|下單|订购|訂購|删除|刪除|"
    r"移除|确认|確認|转账|轉帳|安装|安裝|卸载|同意|接受|回复|回覆|送信|投稿|公開|共有|支払|購入|注文|"
    r"削除|消去|送金|インストール|承認|承諾|返信|보내기|보내|전송|제출|게시|공유|결제|구매|주문|삭제|"
    r"제거|확인|송금|이체|설치|동의|수락|답장|"
    # Thai, Khmer, Lao, Burmese, Amharic
    r"ส่ง|โพสต์|เผยแพร่|แชร์|จ่าย|ชำระ|ซื้อ|สั่งซื้อ|ลบ|ยืนยัน|โอน|ติดตั้ง|ยอมรับ|ផ្ញើ|លុប|ទិញ|"
    r"ສົ່ງ|ລຶບ|ຊື້|ပို့|ဖျက်|ဝယ်|ላክ|ሰርዝ|ግዛ|"
    # Allow, download
    r"允许|允許|下载|下載|許可|ダウンロード|허용|다운로드|السماح|تنزيل|अनुमति|डाउनलोड|অনুমতি|ডাউনলোড|"
    r"อนุญาต|ดาวน์โหลด"
)
RISKY_CLICK_RE = re.compile(rf"\b(?:{_RISKY_WORDS})\b|{_RISKY_ANYWHERE}", re.IGNORECASE)

# A request to save a fact, not "do you remember ...?".
REMEMBER_RE = re.compile(
    r"^\W*(?:"
    r"(?:please\s+)?(?:remember|memori[sz]e|keep in mind|don'?t forget)\b(?:\s+that\b)?"
    r"|(?:mone rakho|mone rekho)\b(?:\s+je\b)?|yaad rakh(?:o|na)\b(?:\s+ki\b)?"
    r"|(?:recuerda|recuerde|no olvides|lembre-se|lembra-te|não esqueças|não esqueça)\b"
    r"(?:\s+de)?(?:\s+que\b)?"
    r"|(?:souviens-toi|retiens|n['’]oublie pas)\b(?:\s+que\b)?"
    r"|(?:merke? dir|vergiss nicht|onthoud|vergeet niet)\b(?:\s*,?\s*(?:dass|dat)\b)?"
    r"|(?:ricorda|ricordati|non dimenticare)\b(?:\s+che\b)?"
    r"|(?:zapamiętaj|zapamatuj si|ține minte|muista|kom ihåg|husk)\b"
    r"(?:\s*,?\s*(?:że|že|că|että|att|at)\b)?"
    r"|(?:запомни|запомните|не забудь|запам['’]ятай)\b(?:\s*,?\s*(?:что|що)\b)?"
    r"|(?:ingat|ingatlah|tandaan mo|kumbuka)\b(?:\s+(?:bahwa|bahawa|na|kwamba)\b)?"
    r"|(?:hãy nhớ|ghi nhớ)\b(?:\s+rằng\b)?|(?:unutma|aklında tut)\b(?:\s+ki\b)?"
    r"|تذكر\S*(?:\s+أن\b)?|یاد رکھ\S*(?:\s+کہ\b)?|به یاد داشته باش(?:\s+که\b)?|זכור(?:\s+ש)?"
    r"|请?记住|請?記住|请?记得|請?記得)"
    # Languages that put the verb last.
    r"|মনে রাখ\S*|মনে রেখ\S*|याद रख\S*|लक्षात ठेव\S*|நினைவில் கொள்\S*|గుర్తుంచుకో\S*"
    r"|(?:と|を)?(?:覚えておいて|覚えて)(?:ください)?|(?:라고|을|를)?\s*기억해\s?(?:줘|주세요|둬)?"
    r"|จำไว้ว่า|จำไว้",
    re.IGNORECASE,
)

# "save what you just did as my morning start", with the name in group 1. Used only when
# the model says it saved a routine but did nothing; the user still has to approve it.
SAVE_AS_RE = re.compile(
    r"(?:please\s+)?(?:save|store|keep|remember)\s+(?:this|that|it|these steps|those steps|"
    r"the last (?:task|request)|what you (?:just )?did)\s+(?:as|under)(?:\s+(?:a |the )?"
    r"(?:routine|workflow)(?:\s+(?:called|named))?)?\s+(.+)",
    re.IGNORECASE,
)
