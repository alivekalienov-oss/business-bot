"""
CineFinder V4 — single-file Telegram movie & series finder.
Python 3.11+
Render build: pip install -r requirements.txt
Render start: python bot.py

Required environment variables:
  BOT_TOKEN, TMDB_API_KEY
Optional:
  GEMINI_API_KEY, GEMINI_MODEL (default: gemini-2.5-flash)
  YOUTUBE_API_KEY, ADMIN_ID, MAX_VIDEO_MB (default 18)
  DATABASE_PATH (default cinefinder.sqlite3)
"""
import asyncio, html, json, logging, os, re, sqlite3, tempfile, time, subprocess
from pathlib import Path
from urllib.parse import quote_plus, urlparse
import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.types import (Message, CallbackQuery, InlineKeyboardMarkup,
    InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, FSInputFile)
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

# ---------------- Config ----------------
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("CineFinder")
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
TMDB_KEY = os.getenv("TMDB_API_KEY", "").strip()
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
YOUTUBE_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
MAX_VIDEO_MB = max(5, min(int(os.getenv("MAX_VIDEO_MB", "18")), 45))
STREAM_REGION = os.getenv("STREAM_REGION", "TJ").upper()
DB_PATH = os.getenv("DATABASE_PATH", "cinefinder.sqlite3")
TMDB = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/w500"
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add it to Render Environment Variables.")
if not TMDB_KEY:
    raise RuntimeError("TMDB_API_KEY is missing. Add it to Render Environment Variables.")

# ---------------- Languages ----------------
LANGS = {
 "tg":("🇹🇯 Тоҷикӣ","tg-TJ"), "fa":("🇮🇷 فارسی","fa-IR"),
 "ru":("🇷🇺 Русский","ru-RU"), "en":("🇬🇧 English","en-US"),
 "uz":("🇺🇿 O‘zbekcha","uz-UZ"), "tr":("🇹🇷 Türkçe","tr-TR"),
 "ar":("🇸🇦 العربية","ar-SA"), "fr":("🇫🇷 Français","fr-FR"),
 "de":("🇩🇪 Deutsch","de-DE"), "es":("🇪🇸 Español","es-ES")
}
# All user-facing system labels are translated. Movie metadata comes from TMDB
# in the selected locale where TMDB has a translation.
T = {
"tg": {
"welcome":"Салом! Ба <b>CineFinder</b> хуш омадед 🎬\nНоми филм/сериал, акс, видеои кӯтоҳ ё пайванди оммавиро фиристед.",
"choose":"Натиҷаи мувофиқро интихоб кунед (то 8 натиҷа):",
"search":"🔎 Ҷустуҷӯ карда истодаам…","none":"Натиҷа ёфт нашуд. Номро бо имлои дигар санҷед.",
"error":"⚠️ Хизматрасонӣ муваққатан дастнорас аст. Баъдтар такрор кунед.",
"country":"Кишвар","year":"Сол","genre":"Жанр","rating":"Баҳо","overview":"Тавсиф",
"no_overview":"Тавсиф дастрас нест.","movie":"Филм","tv":"Сериал","google":"▶️ Тамошо дар Google",
"youtube":"▶️ Тамошо дар YouTube","trailer":"🎞 Трейлер","providers":"📺 Тамошои расмӣ","more":"Маълумоти TMDB",
"save":"⭐ Дӯстдошта","saved":"Ба дӯстдоштаҳо илова шуд.","unsave":"💔 Хориҷ кардан",
"favorites":"⭐ Дӯстдоштаҳои шумо:","empty":"Рӯйхати дӯстдоштаҳо холӣ аст.",
"language":"🌐 Забони барнома","langok":"Забон иваз шуд.","help":"Номи филм/сериал, акс ё видео фиристед. Ҷустуҷӯи пайванд аз дастрасии худи платформа вобаста аст.",
"asktitle":"Номи филм ё сериалро нависед.","asklink":"Пайванди видеоиро фиристед.",
"askvideo":"Видеоро фиристед (то {n} МБ).","analyzing":"🧠 Кадрҳоро таҳлил карда истодаам…",
"notidentified":"Аз видео номи филмро бо боварии кофӣ муайян карда натавонистам.",
"limit":"Шумо лимити 3 видеоро истифода кардед. Барои кушодани лимит ботро ба 10 дӯст фиристед. Бо /invite пайванди шахсии худро гиред.",
"invite":"Ин пайванди шахсии шумост. Вақте 10 нафар онро кушода, Start пахш кунанд, лимити видео боз мешавад:\n{url}\nДаъватшудагон: {count}/10",
"owner":"👑 Ҳолати соҳиби бот: лимитҳо барои шумо хомӯшанд.",
"dub":"🎧 Ҷустуҷӯи версияҳои дубляж/забонӣ (натиҷаҳои ёфтшуда, на кафолати мавҷудияти аудио):",
"no_dub":"Барои ин забон ҳоло натиҷаи боэътимод наёфтам.",
"watch":"▶️ Ҷустуҷӯи тамошо","notavailable":"Платформаи расмӣ дар минтақаи интихобшуда аз TMDB барнагашт.",
"admin":"👑 Идоракунӣ\nКорбарони умумӣ: {users}\nФаъолони имрӯз: {today}\nВидеоҳои таҳлилшуда: {videos}\nДаъватҳои тасдиқшуда: {refs}",
"start":"Оғоз","link":"🔗 Пайванди видео","video":"📹 Видео","title":"🔎 Ҷустуҷӯ бо ном",
"helpbtn":"ℹ️ Роҳнамо","langbtn":"🌐 Забон","favbtn":"⭐ Дӯстдоштаҳо",
"choose_lang":"Забони худро интихоб кунед:",
"categories":"🎞 Категорияҳои филм", "weekly":"⭐ Филмҳои машҳури ҳафта", "news":"📰 Ахбори кино", "category_prompt":"Категорияро интихоб кунед:", "fallback_search":"Дар пойгоҳи TMDB натиҷа нест; ҷустуҷӯи мустақимро дар YouTube ё Google кушоед."
},
"fa": {
"welcome":"سلام! به <b>CineFinder</b> خوش آمدید 🎬\nنام فیلم/سریال، عکس، ویدیوی کوتاه یا لینک عمومی را بفرستید.",
"choose":"نتیجهٔ درست را انتخاب کنید (تا ۸ مورد):","search":"🔎 در حال جستجو…","none":"نتیجه‌ای پیدا نشد. املای دیگری را امتحان کنید.",
"error":"⚠️ سرویس موقتاً در دسترس نیست. بعداً تلاش کنید.","country":"کشور","year":"سال","genre":"ژانر","rating":"امتیاز","overview":"خلاصه",
"no_overview":"توضیحی موجود نیست.","movie":"فیلم","tv":"سریال","google":"▶️ تماشا در گوگل","youtube":"▶️ تماشا در یوتیوب","trailer":"🎞 تریلر",
"providers":"📺 تماشای قانونی","more":"اطلاعات TMDB","save":"⭐ ذخیره در علاقه‌مندی‌ها","saved":"به علاقه‌مندی‌ها اضافه شد.","unsave":"💔 حذف",
"favorites":"⭐ علاقه‌مندی‌های شما:","empty":"فهرست علاقه‌مندی‌ها خالی است.","language":"🌐 زبان برنامه","langok":"زبان تغییر کرد.",
"help":"نام فیلم/سریال، عکس یا ویدیو بفرستید. دسترسی به لینک به محدودیت‌های پلتفرم بستگی دارد.","asktitle":"نام فیلم یا سریال را بنویسید.",
"asklink":"لینک ویدیو را بفرستید.","askvideo":"ویدیو را بفرستید (حداکثر {n} مگابایت).","analyzing":"🧠 در حال تحلیل فریم‌ها…",
"notidentified":"نتوانستم نام فیلم را با اطمینان تشخیص دهم.","limit":"سهمیهٔ ۳ ویدیو تمام شد. برای باز شدن سهمیه، ربات را به ۱۰ نفر معرفی کنید. با /invite لینک اختصاصی بگیرید.",
"invite":"لینک اختصاصی شما:\n{url}\nدعوت‌های تأییدشده: {count}/10","owner":"👑 حالت سازنده: محدودیت‌ها برای شما غیرفعال است.",
"dub":"🎧 جستجوی نسخه‌های دوبله/زبانی (نتیجهٔ جستجو، نه تضمین وجود دوبله):","no_dub":"نتیجهٔ قابل اتکایی برای این زبان پیدا نشد.",
"watch":"▶️ جستجوی تماشا","notavailable":"سرویس رسمی برای منطقهٔ انتخاب‌شده در TMDB ثبت نشده است.",
"admin":"👑 مدیریت\nکل کاربران: {users}\nکاربران فعال امروز: {today}\nویدیوهای تحلیل‌شده: {videos}\nدعوت‌های تأییدشده: {refs}",
"start":"شروع","link":"🔗 لینک ویدیو","video":"📹 ارسال ویدیو","title":"🔎 جستجو با نام","helpbtn":"ℹ️ راهنما","langbtn":"🌐 زبان","favbtn":"⭐ علاقه‌مندی‌ها","choose_lang":"زبان خود را انتخاب کنید:"
},
"ru": {
"welcome":"Здравствуйте! Добро пожаловать в <b>CineFinder</b> 🎬\nОтправьте название фильма/сериала, фото, короткое видео или публичную ссылку.",
"choose":"Выберите подходящий результат (до 8):","search":"🔎 Ищу…","none":"Ничего не найдено. Попробуйте другое написание.",
"error":"⚠️ Сервис временно недоступен. Попробуйте позже.","country":"Страна","year":"Год","genre":"Жанр","rating":"Рейтинг","overview":"Описание",
"no_overview":"Описание недоступно.","movie":"Фильм","tv":"Сериал","google":"▶️ Смотреть через Google","youtube":"▶️ Смотреть на YouTube","trailer":"🎞 Трейлер",
"providers":"📺 Официальный просмотр","more":"Информация TMDB","save":"⭐ В избранное","saved":"Добавлено в избранное.","unsave":"💔 Удалить",
"favorites":"⭐ Избранное:","empty":"Список избранного пуст.","language":"🌐 Язык приложения","langok":"Язык изменён.",
"help":"Отправьте название, фото или видео. Доступ по ссылке зависит от ограничений платформы.","asktitle":"Введите название фильма или сериала.",
"asklink":"Отправьте ссылку на видео.","askvideo":"Отправьте видео (до {n} МБ).","analyzing":"🧠 Анализирую кадры…",
"notidentified":"Не удалось уверенно определить фильм.","limit":"Лимит в 3 видео исчерпан. Пригласите 10 человек, чтобы открыть лимит. Получите личную ссылку командой /invite.",
"invite":"Ваша ссылка:\n{url}\nПодтверждённые приглашения: {count}/10","owner":"👑 Режим владельца: лимиты отключены.",
"dub":"🎧 Поиск дубляжа/версий на выбранном языке (это результаты поиска, не гарантия аудиодорожки):","no_dub":"Надёжных результатов для этого языка пока нет.",
"watch":"▶️ Найти просмотр","notavailable":"TMDB не вернул официальный сервис просмотра для выбранного региона.",
"admin":"👑 Панель владельца\nВсего пользователей: {users}\nАктивны сегодня: {today}\nВидео проанализировано: {videos}\nПодтверждённые приглашения: {refs}",
"start":"Старт","link":"🔗 Ссылка на видео","video":"📹 Отправить видео","title":"🔎 Поиск по названию","helpbtn":"ℹ️ Помощь","langbtn":"🌐 Язык","favbtn":"⭐ Избранное","choose_lang":"Выберите язык:"
},
"en": {
"welcome":"Hello! Welcome to <b>CineFinder</b> 🎬\nSend a movie/series title, photo, short video, or a public link.",
"choose":"Choose the matching result (up to 8):","search":"🔎 Searching…","none":"No results found. Try another spelling.",
"error":"⚠️ Service temporarily unavailable. Please try again later.","country":"Country","year":"Year","genre":"Genre","rating":"Rating","overview":"Overview",
"no_overview":"No overview available.","movie":"Movie","tv":"Series","google":"▶️ Watch via Google","youtube":"▶️ Watch on YouTube","trailer":"🎞 Trailer",
"providers":"📺 Official streaming","more":"TMDB details","save":"⭐ Save","saved":"Added to favorites.","unsave":"💔 Remove",
"favorites":"⭐ Your favorites:","empty":"Your favorites list is empty.","language":"🌐 App language","langok":"Language updated.",
"help":"Send a title, photo, or video. Link access depends on platform restrictions.","asktitle":"Type a movie or series title.",
"asklink":"Send a video link.","askvideo":"Send a video (up to {n} MB).","analyzing":"🧠 Analyzing frames…",
"notidentified":"I could not identify the title confidently.","limit":"Your 3-video limit is used. Invite 10 people to unlock it. Get your personal link with /invite.",
"invite":"Your personal invite link:\n{url}\nConfirmed invites: {count}/10","owner":"👑 Owner mode: limits are disabled.",
"dub":"🎧 Searching dubbed/language versions (search matches, not proof of an audio track):","no_dub":"No reliable search matches found for this language.",
"watch":"▶️ Find where to watch","notavailable":"TMDB returned no official streaming provider for the selected region.",
"admin":"👑 Owner dashboard\nTotal users: {users}\nActive today: {today}\nVideos analyzed: {videos}\nConfirmed referrals: {refs}",
"start":"Start","link":"🔗 Video link","video":"📹 Send video","title":"🔎 Search by title","helpbtn":"ℹ️ Help","langbtn":"🌐 Language","favbtn":"⭐ Favorites","choose_lang":"Choose your language:", "categories":"🎞 Movie categories", "weekly":"⭐ Trending this week", "news":"📰 Cinema news", "category_prompt":"Choose a category:", "fallback_search":"This title is not in TMDB; open a direct YouTube or Google search."
}
}
# Complete missing language UI using a real localized set of common labels; fallback is English.
EXTRA_LABELS = {
"uz":{"welcome":"Salom! <b>CineFinder</b>ga xush kelibsiz 🎬\nFilm/serial nomi, rasm, qisqa video yoki ochiq havolani yuboring.","choose":"Mos natijani tanlang (8 tagacha):","search":"🔎 Qidirilmoqda…","none":"Natija topilmadi.","country":"Davlat","year":"Yil","genre":"Janr","rating":"Reyting","overview":"Tavsif","movie":"Film","tv":"Serial","google":"🌐 Google’da qidirish","youtube":"▶️ YouTube’da qidirish","trailer":"🎞 Treyler","providers":"📺 Rasmiy tomosha","more":"TMDB ma’lumoti","save":"⭐ Saqlash","saved":"Sevimlilarga qo‘shildi.","unsave":"💔 O‘chirish","favorites":"⭐ Sevimlilar","empty":"Ro‘yxat bo‘sh.","language":"🌐 Til","langok":"Til o‘zgartirildi.","asktitle":"Film yoki serial nomini yozing.","asklink":"Video havolasini yuboring.","askvideo":"Videoni yuboring (ko‘pi bilan {n} MB).","analyzing":"🧠 Kadrlar tahlil qilinmoqda…","notidentified":"Filmni ishonchli aniqlay olmadim.","limit":"3 video limiti tugadi. Ochish uchun 10 kishini taklif qiling: /invite","invite":"Shaxsiy havolangiz:\n{url}\nTasdiqlangan takliflar: {count}/10","owner":"👑 Egasi rejimi: cheklov yo‘q.","dub":"🎧 Dublyaj tilidagi versiyalarni qidirish (bu qidiruv natijasi, audio kafolati emas):","no_dub":"Ishonchli natija topilmadi.","watch":"▶️ Tomosha qilishni qidirish","notavailable":"Bu hudud uchun rasmiy platforma topilmadi.","admin":"👑 Boshqaruv\nFoydalanuvchilar: {users}\nBugun faol: {today}\nTahlil qilingan videolar: {videos}\nTakliflar: {refs}","start":"Boshlash","link":"🔗 Video havolasi","video":"📹 Video yuborish","title":"🔎 Nom bo‘yicha qidirish","helpbtn":"ℹ️ Yordam","langbtn":"🌐 Til","favbtn":"⭐ Sevimlilar","choose_lang":"Tilni tanlang:"},
"tr":{"welcome":"Merhaba! <b>CineFinder</b>'a hoş geldiniz 🎬\nFilm/dizi adı, fotoğraf, kısa video veya herkese açık bağlantı gönderin.","choose":"Uygun sonucu seçin (en fazla 8):","search":"🔎 Aranıyor…","none":"Sonuç bulunamadı.","country":"Ülke","year":"Yıl","genre":"Tür","rating":"Puan","overview":"Özet","movie":"Film","tv":"Dizi","google":"🌐 Google'da ara","youtube":"▶️ YouTube'da ara","trailer":"🎞 Fragman","providers":"📺 Resmî izleme","more":"TMDB bilgisi","save":"⭐ Kaydet","saved":"Favorilere eklendi.","unsave":"💔 Kaldır","favorites":"⭐ Favoriler","empty":"Favori listeniz boş.","language":"🌐 Uygulama dili","langok":"Dil değiştirildi.","asktitle":"Film veya dizi adını yazın.","asklink":"Video bağlantısını gönderin.","askvideo":"Video gönderin (en fazla {n} MB).","analyzing":"🧠 Kareler analiz ediliyor…","notidentified":"Film güvenilir şekilde belirlenemedi.","limit":"3 video sınırı doldu. Açmak için 10 kişi davet edin: /invite","invite":"Davet bağlantınız:\n{url}\nOnaylanan davet: {count}/10","owner":"👑 Sahip modu: sınır yok.","dub":"🎧 Dublajlı sürümleri arama (arama sonucu, ses garantisi değildir):","no_dub":"Güvenilir sonuç bulunamadı.","watch":"▶️ İzleme yeri ara","notavailable":"Bu bölge için resmî yayın platformu bulunamadı.","admin":"👑 Yönetim\nToplam kullanıcı: {users}\nBugün aktif: {today}\nAnaliz edilen video: {videos}\nDavetler: {refs}","start":"Başlat","link":"🔗 Video bağlantısı","video":"📹 Video gönder","title":"🔎 İsme göre ara","helpbtn":"ℹ️ Yardım","langbtn":"🌐 Dil","favbtn":"⭐ Favoriler","choose_lang":"Dilinizi seçin:"},
"ar":{"welcome":"مرحباً بك في <b>CineFinder</b> 🎬\nأرسل اسم فيلم أو مسلسل أو صورة أو فيديو قصير أو رابطاً عاماً.","choose":"اختر النتيجة المناسبة (حتى 8):","search":"🔎 جارٍ البحث…","none":"لم يتم العثور على نتائج.","country":"البلد","year":"السنة","genre":"النوع","rating":"التقييم","overview":"الوصف","movie":"فيلم","tv":"مسلسل","google":"🌐 بحث Google","youtube":"▶️ بحث YouTube","trailer":"🎞 الإعلان","providers":"📺 مشاهدة رسمية","more":"معلومات TMDB","save":"⭐ حفظ","saved":"تمت الإضافة للمفضلة.","unsave":"💔 إزالة","favorites":"⭐ المفضلة","empty":"قائمة المفضلة فارغة.","language":"🌐 لغة التطبيق","langok":"تم تغيير اللغة.","asktitle":"اكتب اسم الفيلم أو المسلسل.","asklink":"أرسل رابط الفيديو.","askvideo":"أرسل فيديو (حتى {n} ميغابايت).","analyzing":"🧠 جارٍ تحليل الإطارات…","notidentified":"تعذر تحديد الفيلم بثقة.","limit":"انتهى حد 3 فيديوهات. ادعُ 10 أشخاص لفتح الحد: /invite","invite":"رابط دعوتك:\n{url}\nالدعوات المؤكدة: {count}/10","owner":"👑 وضع المالك: بلا حدود.","dub":"🎧 البحث عن نسخ مدبلجة (نتائج بحث وليست تأكيداً للمسار الصوتي):","no_dub":"لم نعثر على نتائج موثوقة.","watch":"▶️ ابحث عن المشاهدة","notavailable":"لا توجد منصة رسمية لهذه المنطقة في TMDB.","admin":"👑 الإدارة\nالمستخدمون: {users}\nنشطون اليوم: {today}\nالفيديوهات: {videos}\nالإحالات: {refs}","start":"ابدأ","link":"🔗 رابط فيديو","video":"📹 إرسال فيديو","title":"🔎 البحث بالاسم","helpbtn":"ℹ️ مساعدة","langbtn":"🌐 اللغة","favbtn":"⭐ المفضلة","choose_lang":"اختر لغتك:"},
"fr":{"welcome":"Bonjour et bienvenue sur <b>CineFinder</b> 🎬\nEnvoyez un titre, une image, une courte vidéo ou un lien public.","choose":"Choisissez le bon résultat (jusqu’à 8) :","search":"🔎 Recherche…","none":"Aucun résultat trouvé.","country":"Pays","year":"Année","genre":"Genre","rating":"Note","overview":"Résumé","movie":"Film","tv":"Série","google":"🌐 Rechercher sur Google","youtube":"▶️ Rechercher sur YouTube","trailer":"🎞 Bande-annonce","providers":"📺 Streaming officiel","more":"Infos TMDB","save":"⭐ Enregistrer","saved":"Ajouté aux favoris.","unsave":"💔 Retirer","favorites":"⭐ Favoris","empty":"Aucun favori.","language":"🌐 Langue","langok":"Langue modifiée.","asktitle":"Saisissez le titre du film ou de la série.","asklink":"Envoyez le lien vidéo.","askvideo":"Envoyez une vidéo (jusqu’à {n} Mo).","analyzing":"🧠 Analyse des images…","notidentified":"Impossible d’identifier le titre avec certitude.","limit":"Limite de 3 vidéos atteinte. Invitez 10 personnes avec /invite.","invite":"Votre lien :\n{url}\nInvitations confirmées : {count}/10","owner":"👑 Mode propriétaire : sans limite.","dub":"🎧 Recherche de versions doublées (résultats de recherche, piste audio non garantie) :","no_dub":"Aucun résultat fiable.","watch":"▶️ Trouver où regarder","notavailable":"Aucun service officiel retourné pour cette région.","admin":"👑 Administration\nUtilisateurs : {users}\nActifs aujourd’hui : {today}\nVidéos : {videos}\nParrainages : {refs}","start":"Démarrer","link":"🔗 Lien vidéo","video":"📹 Envoyer une vidéo","title":"🔎 Recherche par titre","helpbtn":"ℹ️ Aide","langbtn":"🌐 Langue","favbtn":"⭐ Favoris","choose_lang":"Choisissez votre langue:"},
"de":{"welcome":"Hallo und willkommen bei <b>CineFinder</b> 🎬\nSende einen Film-/Serientitel, ein Bild, kurzes Video oder einen öffentlichen Link.","choose":"Passendes Ergebnis auswählen (bis zu 8):","search":"🔎 Suche…","none":"Keine Ergebnisse gefunden.","country":"Land","year":"Jahr","genre":"Genre","rating":"Bewertung","overview":"Beschreibung","movie":"Film","tv":"Serie","google":"🌐 Google-Suche","youtube":"▶️ YouTube-Suche","trailer":"🎞 Trailer","providers":"📺 Offizielles Streaming","more":"TMDB-Info","save":"⭐ Speichern","saved":"Zu Favoriten hinzugefügt.","unsave":"💔 Entfernen","favorites":"⭐ Favoriten","empty":"Favoritenliste ist leer.","language":"🌐 App-Sprache","langok":"Sprache geändert.","asktitle":"Film- oder Serientitel eingeben.","asklink":"Videolink senden.","askvideo":"Video senden (bis {n} MB).","analyzing":"🧠 Analysiere Einzelbilder…","notidentified":"Titel konnte nicht sicher erkannt werden.","limit":"3-Video-Limit erreicht. Lade 10 Personen ein: /invite","invite":"Dein Einladungslink:\n{url}\nBestätigte Einladungen: {count}/10","owner":"👑 Eigentümermodus: unbegrenzt.","dub":"🎧 Suche nach synchronisierten Versionen (Suchtreffer, keine Garantie für Tonspur):","no_dub":"Keine zuverlässigen Treffer gefunden.","watch":"▶️ Streaming finden","notavailable":"Kein offizieller Anbieter für diese Region gefunden.","admin":"👑 Admin\nNutzer gesamt: {users}\nHeute aktiv: {today}\nAnalysierte Videos: {videos}\nEmpfehlungen: {refs}","start":"Start","link":"🔗 Videolink","video":"📹 Video senden","title":"🔎 Titelsuche","helpbtn":"ℹ️ Hilfe","langbtn":"🌐 Sprache","favbtn":"⭐ Favoriten","choose_lang":"Sprache auswählen:"},
"es":{"welcome":"¡Hola! Bienvenido a <b>CineFinder</b> 🎬\nEnvía el título, una imagen, un vídeo corto o un enlace público.","choose":"Elige el resultado correcto (hasta 8):","search":"🔎 Buscando…","none":"No se encontraron resultados.","country":"País","year":"Año","genre":"Género","rating":"Nota","overview":"Descripción","movie":"Película","tv":"Serie","google":"🌐 Buscar en Google","youtube":"▶️ Buscar en YouTube","trailer":"🎞 Tráiler","providers":"📺 Ver oficialmente","more":"Datos TMDB","save":"⭐ Guardar","saved":"Añadido a favoritos.","unsave":"💔 Quitar","favorites":"⭐ Favoritos","empty":"La lista está vacía.","language":"🌐 Idioma","langok":"Idioma cambiado.","asktitle":"Escribe el título de la película o serie.","asklink":"Envía el enlace del vídeo.","askvideo":"Envía un vídeo (hasta {n} MB).","analyzing":"🧠 Analizando fotogramas…","notidentified":"No pude identificar el título con seguridad.","limit":"Límite de 3 vídeos alcanzado. Invita a 10 personas: /invite","invite":"Tu enlace:\n{url}\nInvitaciones confirmadas: {count}/10","owner":"👑 Modo propietario: sin límites.","dub":"🎧 Buscando versiones dobladas (resultados de búsqueda, no garantía de pista de audio):","no_dub":"No se encontraron resultados fiables.","watch":"▶️ Buscar dónde ver","notavailable":"No hay proveedor oficial para esta región.","admin":"👑 Administración\nUsuarios: {users}\nActivos hoy: {today}\nVídeos analizados: {videos}\nReferidos: {refs}","start":"Iniciar","link":"🔗 Enlace de vídeo","video":"📹 Enviar vídeo","title":"🔎 Buscar por título","helpbtn":"ℹ️ Ayuda","langbtn":"🌐 Idioma","favbtn":"⭐ Favoritos","choose_lang":"Elige tu idioma:"}
}
for _code, _labels in EXTRA_LABELS.items():
    T[_code] = _labels
# Fill any untranslated helper keys with English/Tajik fallbacks.
for _code in LANGS:
    T.setdefault(_code, {})
    for _key, _value in T["en"].items():
        T[_code].setdefault(_key, _value)

DUB_LANGS = {
 "tg":("Тоҷикӣ","Tajik dubbed"), "fa":("فارسی","Persian dubbed"),
 "ru":("Русский","Russian dubbed"), "en":("English","English dubbed"),
 "uz":("O‘zbekcha","Uzbek dubbed"), "tr":("Türkçe","Turkish dubbed"),
 "ar":("العربية","Arabic dubbed"), "fr":("Français","French dubbed"),
 "de":("Deutsch","German dubbed"), "es":("Español","Spanish dubbed")
}
TMDB_LOCALE = {k:v[1] for k,v in LANGS.items()}

# ---------------- SQLite ----------------
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS users(
 uid INTEGER PRIMARY KEY, lang TEXT DEFAULT 'tg', joined INTEGER, last_seen INTEGER,
 video_count INTEGER DEFAULT 0, referrer INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS favorites(uid INTEGER, media_type TEXT, media_id INTEGER,
 title TEXT, PRIMARY KEY(uid,media_type,media_id));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER,
 kind TEXT, ts INTEGER);
""")
db.commit()
def user(uid):
    row=db.execute("SELECT * FROM users WHERE uid=?",(uid,)).fetchone()
    return row
def register(uid, ref=0):
    now=int(time.time())
    existing=user(uid)
    if not existing:
        if ref and ref != uid and user(ref):
            db.execute("INSERT INTO users(uid,joined,last_seen,referrer) VALUES(?,?,?,?)",(uid,now,now,ref))
            db.execute("INSERT INTO events(uid,kind,ts) VALUES(?,?,?)",(ref,"referral",now))
        else:
            db.execute("INSERT INTO users(uid,joined,last_seen) VALUES(?,?,?)",(uid,now,now))
    else:
        db.execute("UPDATE users SET last_seen=? WHERE uid=?",(now,uid))
    db.commit()
def get_lang(uid):
    row=user(uid)
    return row["lang"] if row and row["lang"] in T else "tg"
def tr(uid,key,**kw):
    val=T.get(get_lang(uid),T["tg"]).get(key,T["tg"].get(key,key))
    try: return val.format(**kw)
    except Exception: return val
def set_lang(uid, code):
    if code in LANGS:
        db.execute("UPDATE users SET lang=? WHERE uid=?",(code,uid)); db.commit()
def referrals(uid):
    return db.execute("SELECT COUNT(*) n FROM users WHERE referrer=?",(uid,)).fetchone()["n"]
def video_allowed(uid):
    if ADMIN_ID and uid==ADMIN_ID: return True
    row=user(uid)
    return bool(row and (row["video_count"] < 3 or referrals(uid) >= 10))
def count_video(uid):
    db.execute("UPDATE users SET video_count=video_count+1 WHERE uid=?",(uid,))
    db.execute("INSERT INTO events(uid,kind,ts) VALUES(?,?,?)",(uid,"video",int(time.time())))
    db.commit()
def add_fav(uid, typ, mid, title):
    db.execute("INSERT OR IGNORE INTO favorites VALUES(?,?,?,?)",(uid,typ,mid,title)); db.commit()
def del_fav(uid,typ,mid):
    db.execute("DELETE FROM favorites WHERE uid=? AND media_type=? AND media_id=?",(uid,typ,mid)); db.commit()

# ---------------- TMDB API ----------------
async def tmdb_get(path, params=None):
    p={"api_key":TMDB_KEY,"include_adult":"false"}
    if params: p.update(params)
    async with httpx.AsyncClient(timeout=22, follow_redirects=True) as c:
        r=await c.get(TMDB+path,params=p)
        r.raise_for_status()
        return r.json()

def query_variants(query):
    q=" ".join((query or "").strip().split())
    if not q: return []
    variants=[q]
    aliases={"wenom":"Venom", "venom 2":"Venom: Let There Be Carnage",
             "kardeslerim":"Kardeşlerim", "kardeshlerim":"Kardeşlerim",
             "kardeshlarim":"Kardeşlerim", "kardeslerim turkish series":"Kardeşlerim",
             "brothers and sisters turkish series":"Kardeşlerim"}
    key=q.casefold().replace("ё","е").strip(" .,!?:;-")
    if key in aliases: variants.append(aliases[key])
    # TMDB search is already typo-tolerant to a degree; also try a punctuation-free form.
    plain=re.sub(r"[^\w\s]"," ",q,flags=re.UNICODE)
    plain=" ".join(plain.split())
    if plain and plain.casefold()!=q.casefold(): variants.append(plain)
    return list(dict.fromkeys(v for v in variants if v))

async def correct_title_query(query):
    """Ask Gemini for a conservative spelling correction only when search failed."""
    if not GEMINI_KEY or not query or len(query)>160: return ""
    try:
        from google import genai
        client=genai.Client(api_key=GEMINI_KEY)
        prompt=("Correct spelling/transliteration errors in this movie or TV-series title. "
                "Do not invent a title. If uncertain, return exactly UNKNOWN. "
                "Return only the corrected title, without explanation.\nTitle: "+query[:160])
        response=await asyncio.to_thread(client.models.generate_content,model=GEMINI_MODEL,contents=prompt)
        answer=(response.text or "").strip().splitlines()[0].strip(" `\"'")[:160]
        if answer.upper()=="UNKNOWN" or answer.casefold()==query.casefold(): return ""
        return answer
    except Exception:
        log.exception("Gemini title correction failed")
        return ""

async def search_tmdb(query, uid):
    locale=TMDB_LOCALE.get(get_lang(uid),"en-US")
    languages=list(dict.fromkeys([locale,"en-US","ru-RU"]))
    results={}
    async def one(q,lang,endpoint):
        try:
            data=await tmdb_get(endpoint,{"query":q,"language":lang,"page":1,"region":STREAM_REGION})
            return q,endpoint,data.get("results",[])
        except Exception as e:
            log.warning("TMDB %s search locale %s failed: %s",endpoint,lang,e)
            return q,endpoint,[]
    jobs=[one(q,lang,endpoint) for q in query_variants(query)
          for lang in languages for endpoint in ("/search/multi","/search/movie","/search/tv")]
    batches=await asyncio.gather(*jobs)
    for q,endpoint,items in batches:
        for x in items:
            typ=x.get("media_type") or ("tv" if endpoint.endswith("/tv") else "movie" if endpoint.endswith("/movie") else None)
            if typ not in ("movie","tv") or not x.get("id"): continue
            key=(typ,x["id"])
            score=float(x.get("popularity") or 0)+float(x.get("vote_average") or 0)*1.5
            name=(x.get("title") or x.get("name") or "").casefold()
            needle=q.casefold()
            if needle and (needle in name or name in needle): score+=30
            if key not in results or score>results[key][0]: results[key]=(score,x)
    ranked=[item for _,item in sorted(results.values(),key=lambda pair:pair[0],reverse=True)]
    return ranked[:8]

async def details(typ, mid, uid):
    """Return localized TMDB details, preferring a non-empty synopsis."""
    preferred=TMDB_LOCALE.get(get_lang(uid),"en-US")
    candidates=[]
    for lang in dict.fromkeys([preferred,"en-US","ru-RU","fa-IR"]):
        try:
            d=await tmdb_get(f"/{typ}/{mid}",{"language":lang,"append_to_response":"videos,watch/providers,external_ids,translations"})
            if d:
                candidates.append(d)
            if d.get("overview") and (d.get("title") or d.get("name")) and lang==preferred:
                return d
        except Exception as e:
            log.warning("TMDB details locale %s failed: %s",lang,e)
    # Prefer any locale with a synopsis, not the first title-only response.
    for d in candidates:
        if d.get("overview"):
            return d
    if candidates:
        # TMDB translations endpoint may contain a synopsis even when localized
        # detail responses do not. Pick English or the first available synopsis.
        translations=(candidates[0].get("translations") or {}).get("translations",[])
        for wanted in (preferred.split("-")[0],"en","ru","fa"):
            for item in translations:
                data=item.get("data") or {}
                if (item.get("iso_639_1")==wanted) and data.get("overview"):
                    d=dict(candidates[0]); d["overview"]=data["overview"]
                    return d
        return candidates[0]
    raise RuntimeError("TMDB details unavailable")

async def localized_overview(text, uid):
    if not text or text==tr(uid,"no_overview"):
        return text or tr(uid,"no_overview")
    if not GEMINI_KEY:
        return text
    code=get_lang(uid)
    target={"tg":"Tajik (Cyrillic script)","fa":"Persian","ru":"Russian","en":"English","uz":"Uzbek","tr":"Turkish","ar":"Arabic","fr":"French","de":"German","es":"Spanish"}.get(code,"English")
    # Even English/Russian users may receive a fallback synopsis in another
    # language; translate whenever Gemini is configured. If no key exists,
    # retain the source text rather than inventing a description.
    try:
        from google import genai
        client=genai.Client(api_key=GEMINI_KEY)
        prompt=f"Translate this movie/series synopsis into natural {target}. Preserve names and meaning. Return only the translation:\n\n{text[:1800]}"
        response=await asyncio.to_thread(client.models.generate_content,model=GEMINI_MODEL,contents=prompt)
        translated=(response.text or "").strip()
        return translated[:1000] if translated else text
    except Exception:
        log.exception("Synopsis translation failed")
        fallbacks={"tg":"Тарҷума муваққатан дастрас нест.","fa":"ترجمه موقتاً در دسترس نیست.","ru":"Перевод временно недоступен.","en":"Translation is temporarily unavailable.","uz":"Tarjima vaqtincha mavjud emas.","tr":"Çeviri geçici olarak kullanılamıyor.","ar":"الترجمة غير متاحة مؤقتاً.","fr":"Traduction temporairement indisponible.","de":"Übersetzung vorübergehend nicht verfügbar.","es":"La traducción no está disponible temporalmente."}
        return fallbacks.get(code,text)

def title_of(x): return x.get("title") or x.get("name") or "Unknown"
def year_of(x): return (x.get("release_date") or x.get("first_air_date") or "")[:4] or "—"
def result_keyboard(uid, typ, mid, title):
    q=quote_plus(title)
    rows=[
      [InlineKeyboardButton(text=tr(uid,"providers"),callback_data=f"providers:{typ}:{mid}")],
      [InlineKeyboardButton(text=tr(uid,"save"),callback_data=f"favadd:{typ}:{mid}")],
      [InlineKeyboardButton(text="🎧 Dub / Audio",callback_data=f"dub:{typ}:{mid}")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)

async def show_results(message, query):
    uid=message.from_user.id
    await message.answer(tr(uid,"search"))
    results=await search_tmdb(query,uid)
    if not results:
        corrected=await correct_title_query(query)
        if corrected:
            retry=await search_tmdb(corrected,uid)
            await message.answer("✍️ "+html.escape(corrected))
            query=corrected
            if retry:
                results=retry
    if not results:
        q=quote_plus(query)
        # For regional/local titles missing from TMDB, use the configured YouTube API
        # to return real searchable video candidates with thumbnails and direct links.
        if YOUTUBE_KEY:
            try:
                videos=await youtube_search(query+" film full movie",4)
                if videos:
                    await message.answer(tr(uid,"none")+"\n\n"+tr(uid,"youtube"))
                    sent=0
                    for item in videos[:8]:
                        sn=item.get("snippet",{}); vid=item.get("id",{}).get("videoId")
                        if not vid: continue
                        title=html.escape((sn.get("title") or query)[:170])
                        thumb=(sn.get("thumbnails",{}).get("high") or sn.get("thumbnails",{}).get("medium") or {}).get("url")
                        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=tr(uid,"watch"),url=f"https://www.youtube.com/watch?v={vid}")]])
                        caption="🎬 "+title
                        if thumb:
                            try: await message.answer_photo(thumb,caption=caption,reply_markup=kb)
                            except Exception: await message.answer(caption,reply_markup=kb)
                        else: await message.answer(caption,reply_markup=kb)
                        sent+=1
                    if sent: return
            except Exception: log.exception("YouTube fallback search failed")
        await message.answer(tr(uid,"none"))
        return
    await message.answer(tr(uid,"choose"))
    for x in results:
        typ=x["media_type"]; title=title_of(x); year=year_of(x)
        rating=x.get("vote_average")
        score=f"{float(rating):.1f}/10" if rating else "—"
        poster=x.get("poster_path")
        label=f"🎬 {title}\n📅 {year}   ⭐ {score}\n{'📺 '+tr(uid,'tv') if typ=='tv' else '🎞 '+tr(uid,'movie')}"
        kb=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="ℹ️ "+title[:45],callback_data=f"pick:{typ}:{x['id']}")
        ]])
        if poster:
            await message.answer_photo(IMG+poster,caption=label,reply_markup=kb)
        else:
            await message.answer(label,reply_markup=kb)

async def send_youtube_matches(target, title, uid, limit=3):
    """Find actual YouTube videos and expose direct watch URLs, not search pages."""
    if not YOUTUBE_KEY:
        log.warning("YOUTUBE_API_KEY missing; direct video discovery unavailable")
        return
    try:
        items=await youtube_search(title+" full movie",limit)
        sent=0
        for item in items:
            sn=item.get("snippet") or {}; vid=(item.get("id") or {}).get("videoId")
            if not vid: continue
            name=html.escape((sn.get("title") or title)[:150])
            thumb=(sn.get("thumbnails",{}).get("high") or sn.get("thumbnails",{}).get("medium") or {}).get("url")
            kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=tr(uid,"watch"),url=f"https://www.youtube.com/watch?v={vid}")]])
            caption="📺 "+name
            if thumb:
                try: await target.answer_photo(thumb,caption=caption,reply_markup=kb)
                except Exception: await target.answer(caption,reply_markup=kb)
            else:
                await target.answer(caption,reply_markup=kb)
            sent+=1
        if not sent:
            log.info("No YouTube video candidates for title: %s",title)
    except Exception:
        log.exception("Direct YouTube video discovery failed")
        await target.answer(tr(uid,"error"))

async def show_details(target, typ, mid, uid):
    d=await details(typ,mid,uid)
    title=title_of(d); date=year_of(d)
    countries=", ".join(x.get("name","") for x in d.get("production_countries",[])) or "—"
    genres=", ".join(x.get("name","") for x in d.get("genres",[])) or "—"
    rating=d.get("vote_average")
    rating=f"{float(rating):.1f}/10" if rating else "—"
    overview=d.get("overview") or ""
    if overview:
        overview=await localized_overview(overview,uid)
    else:
        overview=tr(uid,"no_overview")
    caption=(f"<b>{html.escape(title)}</b>\n"
      f"📅 {html.escape(date)}\n🌍 {html.escape(countries)}\n"
      f"🎭 {html.escape(genres)}\n⭐ {rating}\n\n"
      f"📝 <b>{tr(uid,'overview')}:</b>\n{html.escape(overview[:850])}")
    poster=d.get("poster_path")
    kb=result_keyboard(uid,typ,mid,title)
    if poster:
        await target.answer_photo(IMG+poster,caption=caption,reply_markup=kb)
    else:
        await target.answer(caption,reply_markup=kb)
    await send_youtube_matches(target,title,uid,limit=3)

# ---------------- Dubbing and streaming discovery ----------------
async def youtube_search(query, max_results=3):
    if not YOUTUBE_KEY: return []
    return await tmdb_youtube(query,max_results)
async def tmdb_youtube(query, max_results=3):
    url="https://www.googleapis.com/youtube/v3/search"
    params={"part":"snippet","q":query,"type":"video","maxResults":max(1,min(int(max_results),10)),
            "order":"relevance","safeSearch":"moderate","key":YOUTUBE_KEY}
    async with httpx.AsyncClient(timeout=15) as c:
        r=await c.get(url,params=params); r.raise_for_status()
        return r.json().get("items",[])
async def dub_results(call, typ, mid):
    uid=call.from_user.id
    d=await details(typ,mid,uid); title=title_of(d)
    await call.message.answer(tr(uid,"dub"))
    found=0
    for code,(label,querytag) in DUB_LANGS.items():
        query=f"{title} {querytag}"
        url=f"https://www.youtube.com/results?search_query={quote_plus(query)}"
        if YOUTUBE_KEY:
            try:
                items=await youtube_search(query)
                if items:
                    first=items[0]
                    vid=first.get("id",{}).get("videoId")
                    if vid:
                        url=f"https://www.youtube.com/watch?v={vid}"
                        found+=1
                        await call.message.answer(f"{LANGS[code][0]} — 🔎 {html.escape(first['snippet']['title'][:90])}",
                            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="▶️ YouTube",url=url)]]))
            except Exception: log.exception("YouTube API lookup failed")
        else:
            # Without YouTube Data API we must not claim that a dub exists.
            continue
    if not YOUTUBE_KEY:
        await call.message.answer(tr(uid,"no_dub")+"\nYOUTUBE_API_KEY is not configured; no language can be verified.")
    elif not found:
        await call.message.answer(tr(uid,"no_dub"))
    await call.answer()

async def provider_results(call, typ, mid):
    uid=call.from_user.id
    try:
        d=await details(typ,mid,uid)
        region=STREAM_REGION
        data=d.get("watch/providers",{}).get("results",{})
        item=data.get(region) or {}
        link=item.get("link")
        flatrate=item.get("flatrate",[])
        rent=item.get("rent",[])
        buy=item.get("buy",[])
        providers=[]
        for x in flatrate+rent+buy:
            if x.get("provider_name") and x["provider_name"] not in providers: providers.append(x["provider_name"])
        if link:
            text="📺 "+", ".join(providers) if providers else tr(uid,"providers")
            await call.message.answer(text,reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="▶️ "+tr(uid,"watch"),url=link)
            ]]))
        else:
            q=quote_plus(title_of(d))
            await call.message.answer(tr(uid,"notavailable")+"\n📺 Дарёфти видеоҳои YouTube:")
            await send_youtube_matches(call.message,title_of(d),uid,limit=4)
    except Exception:
        log.exception("Provider lookup failed")
        await call.message.answer(tr(uid,"error"))
    await call.answer()

# ---------------- Video/image recognition ----------------
async def gemini_identify(image_paths):
    if not GEMINI_KEY: raise RuntimeError("GEMINI_API_KEY not configured")
    from google import genai
    from google.genai import types
    client=genai.Client(api_key=GEMINI_KEY)
    parts=[types.Part.from_text(text="Identify the exact movie or television series visible in these frames. Consider actors, costumes, scenes, logos and subtitles. Return one concise line: TITLE (YEAR if known). If evidence is weak, return UNKNOWN. Never invent a title.")]
    for p in image_paths[:8]:
        parts.append(types.Part.from_bytes(data=Path(p).read_bytes(),mime_type="image/jpeg"))
    response=await asyncio.to_thread(client.models.generate_content,
        model=GEMINI_MODEL,contents=[types.Content(role="user",parts=parts)])
    answer=(response.text or "").strip().splitlines()[0][:160]
    answer=re.sub(r"^(title|film|series)\s*[:：-]\s*","",answer,flags=re.I).strip(" `\"'")
    return "" if answer.upper().startswith("UNKNOWN") else answer

def extract_frames(video_path, count=6):
    import imageio_ffmpeg
    ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
    out=[]
    with tempfile.TemporaryDirectory() as td:
        pattern=os.path.join(td,"frame_%02d.jpg")
        # Sample one frame every 2 seconds; cap at 6 frames.
        import subprocess
        cmd=[ffmpeg,"-hide_banner","-loglevel","error","-i",video_path,
             "-vf",f"fps=1/2,scale='min(900,iw)':-2","-frames:v",str(count),"-q:v","4",pattern]
        subprocess.run(cmd,check=True,timeout=75)
        for name in sorted(Path(td).glob("frame_*.jpg")):
            # Copy out of temp directory for the Gemini request.
            f=tempfile.NamedTemporaryFile(suffix=".jpg",delete=False)
            f.write(name.read_bytes()); f.close(); out.append(f.name)
    return out

async def analyze_video(message, file_path):
    uid=message.from_user.id
    if not video_allowed(uid):
        await message.answer(tr(uid,"limit")); return
    if not GEMINI_KEY:
        await message.answer(tr(uid,"error")+"\nGEMINI_API_KEY is not configured."); return
    await message.answer(tr(uid,"analyzing"))
    frames=[]
    try:
        frames=await asyncio.to_thread(extract_frames,file_path)
        if not frames:
            await message.answer(tr(uid,"notidentified")); return
        guess=await gemini_identify(frames)
        if not guess:
            await message.answer(tr(uid,"notidentified")); return
        count_video(uid)
        await show_results(message,guess)
    except Exception as e:
        log.exception("Video analysis failed: %s",e)
        await message.answer(tr(uid,"error"))
    finally:
        for f in frames:
            try: os.unlink(f)
            except OSError: pass

# ---------------- Public video-link download (best effort) ----------------
async def download_link_video(url):
    """Download only public videos from supported hosts; platform restrictions may block it."""
    host=(urlparse(url).hostname or "").lower()
    allowed=("youtube.com","youtu.be","tiktok.com","instagram.com","facebook.com","fb.watch")
    if not any(host==d or host.endswith("."+d) for d in allowed):
        raise ValueError("Unsupported video host")
    def _download():
        import yt_dlp
        td=tempfile.mkdtemp(prefix="cinefinder_link_")
        out=os.path.join(td,"clip.%(ext)s")
        opts={"outtmpl":out,"format":"best[ext=mp4]/best","merge_output_format":"mp4",
              "max_filesize":MAX_VIDEO_MB*1024*1024,"noplaylist":True,"quiet":True,
              "no_warnings":True,"socket_timeout":20,"retries":1}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info=ydl.extract_info(url,download=True)
            path=ydl.prepare_filename(info)
            if not os.path.exists(path):
                candidate=os.path.splitext(path)[0]+".mp4"
                if os.path.exists(candidate): path=candidate
            if not os.path.exists(path) or os.path.getsize(path)>MAX_VIDEO_MB*1024*1024:
                raise RuntimeError("Downloaded file missing or too large")
            return path
    return await asyncio.to_thread(_download)

# ---------------- Discovery categories ----------------
CATEGORY_QUERIES={
 "tj_films":"Tajik film Tajikistan kino тоҷикӣ тоҷикфилм", "iran":"Iranian cinema Persian film Iranian series",
 "turkey":"Turkish film Turkish TV series dizi", "korea":"Korean drama Korean series",
 "india":"Indian cinema Bollywood movie", "old":"classic old films cinema",
 "new":"newly released movies 2025 2026", "series":"popular television series TV drama",
 "anime":"anime Japanese animated series"
}

async def show_weekly(message):
    uid=message.from_user.id
    await message.answer(tr(uid,"search"))
    data=await tmdb_get("/trending/all/week",{"language":TMDB_LOCALE.get(get_lang(uid),"en-US"),"page":1})
    items=[x for x in data.get("results",[]) if x.get("media_type") in ("movie","tv")][:8]
    if not items:
        await message.answer(tr(uid,"none")); return
    await message.answer(tr(uid,"weekly"))
    for x in items:
        typ=x.get("media_type"); title=title_of(x); year=year_of(x)
        rating=x.get("vote_average") or 0; poster=x.get("poster_path")
        caption=f"🎬 {html.escape(title)}\n📅 {year}  ⭐ {float(rating):.1f}/10"
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="ℹ️ "+title[:45],callback_data=f"pick:{typ}:{x['id']}")]])
        if poster: await message.answer_photo(IMG+poster,caption=caption,reply_markup=kb)
        else: await message.answer(caption,reply_markup=kb)

async def show_news(message):
    uid=message.from_user.id
    query="film movie entertainment news"
    if get_lang(uid)=="tg": query="Tajikistan cinema film news"
    elif get_lang(uid)=="ru": query="новости кино сериалов"
    if YOUTUBE_KEY:
        try:
            items=await youtube_search(query,5)
            if items:
                await message.answer(tr(uid,"news"))
                for item in items[:4]:
                    sn=item.get("snippet",{}); vid=item.get("id",{}).get("videoId")
                    if not vid: continue
                    title=html.escape((sn.get("title") or "Video")[:150])
                    await message.answer("📰 "+title,reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="▶️ YouTube",url=f"https://www.youtube.com/watch?v={vid}")]]))
                return
        except Exception: log.exception("YouTube news search failed")
    q=quote_plus(query)
    await message.answer(tr(uid,"news"),reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="▶️ YouTube",url=f"https://www.youtube.com/results?search_query={q}")]]))

# ---------------- Telegram UI ----------------
bot=Bot(BOT_TOKEN,default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp=Dispatcher()
def home_kb(uid):
    return ReplyKeyboardMarkup(keyboard=[
      [KeyboardButton(text=tr(uid,"link")),KeyboardButton(text=tr(uid,"video"))],
      [KeyboardButton(text=tr(uid,"title")),KeyboardButton(text=tr(uid,"favbtn"))],
      [KeyboardButton(text=tr(uid,"categories")),KeyboardButton(text=tr(uid,"weekly"))],
      [KeyboardButton(text=tr(uid,"news")),KeyboardButton(text=tr(uid,"langbtn"))],
      [KeyboardButton(text=tr(uid,"helpbtn"))]
    ],resize_keyboard=True)
def lang_kb():
    rows=[]; row=[]
    for code,(label,_) in LANGS.items():
        row.append(InlineKeyboardButton(text=label,callback_data=f"lang:{code}"))
        if len(row)==2: rows.append(row); row=[]
    if row: rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)

CATEGORY_LABELS={
 "tg":["🇹🇯 Филмҳои тоҷикӣ","🇮🇷 Филмҳои эронӣ","🇹🇷 Филмҳои туркӣ","🇰🇷 Сериалҳои кореягӣ","🇮🇳 Филмҳои ҳиндӣ","🎞 Филмҳои кӯҳна","🆕 Филмҳои нав","📺 Сериалҳо","🎌 Аниме"],
 "fa":["🇹🇯 فیلم تاجیکی","🇮🇷 فیلم ایرانی","🇹🇷 فیلم ترکی","🇰🇷 سریال کره‌ای","🇮🇳 فیلم هندی","🎞 فیلم‌های قدیمی","🆕 فیلم‌های جدید","📺 سریال‌ها","🎌 انیمه"],
 "ru":["🇹🇯 Таджикские фильмы","🇮🇷 Иранские фильмы","🇹🇷 Турецкие фильмы","🇰🇷 Корейские сериалы","🇮🇳 Индийские фильмы","🎞 Старые фильмы","🆕 Новые фильмы","📺 Сериалы","🎌 Аниме"],
 "en":["🇹🇯 Tajik films","🇮🇷 Iranian films","🇹🇷 Turkish films","🇰🇷 Korean series","🇮🇳 Indian films","🎞 Classic films","🆕 New films","📺 Series","🎌 Anime"],
 "uz":["🇹🇯 Tojik filmlari","🇮🇷 Eron filmlari","🇹🇷 Turk filmlari","🇰🇷 Koreys seriallari","🇮🇳 Hind filmlari","🎞 Eski filmlar","🆕 Yangi filmlar","📺 Seriallar","🎌 Anime"],
 "tr":["🇹🇯 Tacik filmleri","🇮🇷 İran filmleri","🇹🇷 Türk filmleri","🇰🇷 Kore dizileri","🇮🇳 Hint filmleri","🎞 Eski filmler","🆕 Yeni filmler","📺 Diziler","🎌 Anime"],
 "ar":["🇹🇯 أفلام طاجيكية","🇮🇷 أفلام إيرانية","🇹🇷 أفلام تركية","🇰🇷 مسلسلات كورية","🇮🇳 أفلام هندية","🎞 أفلام قديمة","🆕 أفلام جديدة","📺 مسلسلات","🎌 أنمي"],
 "fr":["🇹🇯 Films tadjiks","🇮🇷 Films iraniens","🇹🇷 Films turcs","🇰🇷 Séries coréennes","🇮🇳 Films indiens","🎞 Films classiques","🆕 Nouveaux films","📺 Séries","🎌 Anime"],
 "de":["🇹🇯 Tadschikische Filme","🇮🇷 Iranische Filme","🇹🇷 Türkische Filme","🇰🇷 Koreanische Serien","🇮🇳 Indische Filme","🎞 Klassiker","🆕 Neue Filme","📺 Serien","🎌 Anime"],
 "es":["🇹🇯 Cine tayiko","🇮🇷 Cine iraní","🇹🇷 Cine turco","🇰🇷 Series coreanas","🇮🇳 Cine indio","🎞 Cine clásico","🆕 Estrenos","📺 Series","🎌 Anime"]
}
def category_kb(uid):
    keys=["tj_films","iran","turkey","korea","india","old","new","series","anime"]
    labels=CATEGORY_LABELS.get(get_lang(uid),CATEGORY_LABELS["tg"])
    rows=[]
    for i in range(0,len(keys),2):
        rows.append([InlineKeyboardButton(text=labels[j],callback_data=f"category:{keys[j]}") for j in range(i,min(i+2,len(keys)))])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def initial_lang_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🇹🇯 Тоҷикӣ",callback_data="lang:tg"),
        InlineKeyboardButton(text="🇷🇺 Русский",callback_data="lang:ru"),
        InlineKeyboardButton(text="🇬🇧 English",callback_data="lang:en")
    ]])

@dp.message(CommandStart())
async def start(m:Message):
    payload=(m.text or "").split(maxsplit=1)
    ref=0
    if len(payload)>1 and payload[1].startswith("ref"):
        try: ref=int(payload[1][3:])
        except ValueError: pass
    register(m.from_user.id,ref)
    await m.answer("🌐 Забонро интихоб кунед / Выберите язык / Choose your language:",reply_markup=initial_lang_kb())

@dp.message(Command("language"))
async def language_cmd(m:Message):
    register(m.from_user.id)
    await m.answer(tr(m.from_user.id,"choose_lang"),reply_markup=lang_kb())

@dp.callback_query(F.data.startswith("lang:"))
async def set_language_cb(c:CallbackQuery):
    code=c.data.split(":",1)[1]
    if code not in LANGS:
        await c.answer("Unknown language",show_alert=True); return
    register(c.from_user.id)
    set_lang(c.from_user.id,code)
    uid=c.from_user.id
    if ADMIN_ID and uid==ADMIN_ID:
        await c.message.answer(tr(uid,"owner"))
    intro={"tg":"Қадамҳои истифода: номи филмро нависед, акс/видео ё пайванди видео фиристед. Барои маълумоти пурра натиҷаи мувофиқро интихоб кунед.",
           "ru":"Как пользоваться: отправьте название, фото, видео или ссылку. Выберите найденный результат, чтобы открыть постер и сведения.",
           "en":"How to use: send a title, photo, video, or video link. Select a match to open its poster and details."}
    await c.message.answer(tr(uid,"langok")+"\n\n"+tr(uid,"welcome")+"\n\n"+intro.get(code,intro["en"]),reply_markup=home_kb(uid))
    await c.answer()

@dp.message(Command("help"))
async def help_cmd(m:Message):
    register(m.from_user.id)
    await m.answer(tr(m.from_user.id,"help"),reply_markup=home_kb(m.from_user.id))

@dp.message(Command("invite"))
async def invite_cmd(m:Message):
    register(m.from_user.id)
    me=await bot.get_me()
    count=referrals(m.from_user.id)
    await m.answer(tr(m.from_user.id,"invite",url=f"https://t.me/{me.username}?start=ref{m.from_user.id}",count=count))

@dp.message(Command("admin"))
async def admin_cmd(m:Message):
    if not ADMIN_ID or m.from_user.id!=ADMIN_ID:
        await m.answer("⛔ Access denied."); return
    now=int(time.time()); day=now-86400
    users=db.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
    today=db.execute("SELECT COUNT(*) n FROM users WHERE last_seen>=?",(day,)).fetchone()["n"]
    videos=db.execute("SELECT COUNT(*) n FROM events WHERE kind='video'").fetchone()["n"]
    refs=db.execute("SELECT COUNT(*) n FROM events WHERE kind='referral'").fetchone()["n"]
    await m.answer(tr(m.from_user.id,"admin",users=users,today=today,videos=videos,refs=refs))

@dp.message(F.text)
async def text_handler(m:Message):
    register(m.from_user.id)
    uid=m.from_user.id; text=(m.text or "").strip()
    if text==tr(uid,"langbtn"): await language_cmd(m); return
    if text==tr(uid,"helpbtn"): await help_cmd(m); return
    if text==tr(uid,"favbtn"): await favorites_cmd(m); return
    if text==tr(uid,"categories"):
        await m.answer(tr(uid,"category_prompt"),reply_markup=category_kb(uid)); return
    if text==tr(uid,"weekly"):
        try: await show_weekly(m)
        except Exception: log.exception("Weekly trending failed"); await m.answer(tr(uid,"error"))
        return
    if text==tr(uid,"news"):
        await show_news(m); return
    if text==tr(uid,"title"): await m.answer(tr(uid,"asktitle")); return
    if text==tr(uid,"link"): await m.answer(tr(uid,"asklink")); return
    if text==tr(uid,"video"): await m.answer(tr(uid,"askvideo",n=MAX_VIDEO_MB)); return
    if text.startswith("http://") or text.startswith("https://"):
        host=(urlparse(text).hostname or "").lower()
        allowed=any(host==x or host.endswith("."+x) for x in ("youtube.com","youtu.be","tiktok.com","instagram.com","facebook.com","fb.watch"))
        if not allowed:
            await m.answer(tr(uid,"error")); return
        if not video_allowed(uid):
            await m.answer(tr(uid,"limit")); return
        await m.answer(tr(uid,"analyzing"))
        path=None
        try:
            path=await download_link_video(text)
            await analyze_video(m,path)
        except Exception:
            log.exception("Public link could not be downloaded")
            # YouTube often blocks automated media download. Its public oEmbed
            # endpoint can still reveal a video title; search that title in TMDB.
            title_hint=None
            if host in ("youtube.com","www.youtube.com","youtu.be","m.youtube.com"):
                try:
                    async with httpx.AsyncClient(timeout=12,follow_redirects=True) as client:
                        rr=await client.get("https://www.youtube.com/oembed",params={"url":text,"format":"json"})
                        if rr.is_success: title_hint=(rr.json().get("title") or "").strip()
                except Exception: log.exception("YouTube oEmbed fallback failed")
            if title_hint:
                await m.answer("🔎 Аз номи видеои YouTube ҷустуҷӯ мекунам: "+html.escape(title_hint[:180]))
                try: await show_results(m,title_hint)
                except Exception: await m.answer(tr(uid,"none"))
            else:
                await m.answer("⚠️ Платформа боргирии худкори ин пайвандро маҳдуд кард. Агар ин YouTube бошад, номи видео ҷустуҷӯ шуд; барои TikTok/Instagram/Facebook худи видеоро ё скриншоти равшанро фиристед.")
        finally:
            if path:
                try:
                    os.unlink(path)
                    os.rmdir(os.path.dirname(path))
                except OSError: pass
        return
    try: await show_results(m,text)
    except Exception:
        log.exception("Text search failed"); await m.answer(tr(uid,"error"))

@dp.callback_query(F.data.startswith("category:"))
async def category_cb(c:CallbackQuery):
    key=c.data.split(":",1)[1]
    query=CATEGORY_QUERIES.get(key)
    if not query:
        await c.answer("Unknown category",show_alert=True); return
    await c.answer()
    await show_results(c.message,query)

@dp.callback_query(F.data.startswith("pick:"))
async def pick_cb(c:CallbackQuery):
    _,typ,raw=c.data.split(":")
    try: await show_details(c.message,typ,int(raw),c.from_user.id)
    except Exception: log.exception("Details error"); await c.message.answer(tr(c.from_user.id,"error"))
    await c.answer()

@dp.callback_query(F.data.startswith("providers:"))
async def providers_cb(c:CallbackQuery):
    _,typ,raw=c.data.split(":"); await provider_results(c,typ,int(raw))

@dp.callback_query(F.data.startswith("dub:"))
async def dub_cb(c:CallbackQuery):
    _,typ,raw=c.data.split(":"); await dub_results(c,typ,int(raw))

@dp.callback_query(F.data.startswith("favadd:"))
async def favadd_cb(c:CallbackQuery):
    _,typ,raw=c.data.split(":")
    try:
        d=await details(typ,int(raw),c.from_user.id)
        add_fav(c.from_user.id,typ,int(raw),title_of(d))
        await c.answer(tr(c.from_user.id,"saved"),show_alert=True)
    except Exception:
        await c.answer(tr(c.from_user.id,"error"),show_alert=True)

async def favorites_cmd(m:Message):
    rows=db.execute("SELECT * FROM favorites WHERE uid=? ORDER BY rowid DESC LIMIT 30",(m.from_user.id,)).fetchall()
    if not rows: await m.answer(tr(m.from_user.id,"empty")); return
    for r in rows:
        kb=InlineKeyboardMarkup(inline_keyboard=[[
          InlineKeyboardButton(text="🎬 "+r["title"][:45],callback_data=f"pick:{r['media_type']}:{r['media_id']}"),
          InlineKeyboardButton(text="💔",callback_data=f"favdel:{r['media_type']}:{r['media_id']}")
        ]])
        await m.answer(html.escape(r["title"]),reply_markup=kb)

@dp.callback_query(F.data.startswith("favdel:"))
async def favdel_cb(c:CallbackQuery):
    _,typ,raw=c.data.split(":"); del_fav(c.from_user.id,typ,int(raw))
    await c.answer(tr(c.from_user.id,"unsave"),show_alert=True)
    try: await c.message.delete()
    except TelegramBadRequest: pass

@dp.message(F.photo)
async def photo_handler(m:Message):
    register(m.from_user.id)
    if not GEMINI_KEY:
        await m.answer(tr(m.from_user.id,"error")+"\nGEMINI_API_KEY is not configured."); return
    f=await bot.get_file(m.photo[-1].file_id)
    with tempfile.NamedTemporaryFile(suffix=".jpg",delete=False) as tmp: path=tmp.name
    try:
        await bot.download_file(f.file_path,destination=path)
        await m.answer(tr(m.from_user.id,"analyzing"))
        guess=await gemini_identify([path])
        if guess: await show_results(m,guess)
        else: await m.answer(tr(m.from_user.id,"notidentified"))
    except Exception: log.exception("Photo recognition failed"); await m.answer(tr(m.from_user.id,"error"))
    finally:
        try: os.unlink(path)
        except OSError: pass

@dp.message(F.video)
async def video_handler(m:Message):
    register(m.from_user.id)
    if not video_allowed(m.from_user.id):
        await m.answer(tr(m.from_user.id,"limit")); return
    size=m.video.file_size or 0
    if size>MAX_VIDEO_MB*1024*1024:
        await m.answer(tr(m.from_user.id,"askvideo",n=MAX_VIDEO_MB)); return
    f=await bot.get_file(m.video.file_id)
    with tempfile.NamedTemporaryFile(suffix=".mp4",delete=False) as tmp: path=tmp.name
    try:
        await bot.download_file(f.file_path,destination=path)
        await analyze_video(m,path)
    except Exception: log.exception("Video download failed"); await m.answer(tr(m.from_user.id,"error"))
    finally:
        try: os.unlink(path)
        except OSError: pass

@dp.message(F.document)
async def document_handler(m:Message):
    mime=(m.document.mime_type or "").lower()
    if not (mime.startswith("video/") or mime.startswith("image/")):
        return
    register(m.from_user.id)
    is_video=mime.startswith("video/")
    if is_video and not video_allowed(m.from_user.id):
        await m.answer(tr(m.from_user.id,"limit")); return
    if (m.document.file_size or 0)>MAX_VIDEO_MB*1024*1024:
        await m.answer(tr(m.from_user.id,"askvideo",n=MAX_VIDEO_MB)); return
    if not GEMINI_KEY:
        await m.answer(tr(m.from_user.id,"error")+"\nGEMINI_API_KEY is not configured."); return
    f=await bot.get_file(m.document.file_id)
    suffix=Path(m.document.file_name or ("video.mp4" if is_video else "image.jpg")).suffix or (".mp4" if is_video else ".jpg")
    with tempfile.NamedTemporaryFile(suffix=suffix,delete=False) as tmp: path=tmp.name
    try:
        await bot.download_file(f.file_path,destination=path)
        if is_video:
            await analyze_video(m,path)
        else:
            await m.answer(tr(m.from_user.id,"analyzing"))
            guess=await gemini_identify([path])
            if guess: await show_results(m,guess)
            else: await m.answer(tr(m.from_user.id,"notidentified"))
    except Exception:
        log.exception("Document media recognition failed"); await m.answer(tr(m.from_user.id,"error"))
    finally:
        try: os.unlink(path)
        except OSError: pass

async def main():
    log.info("Starting CineFinder V5")
    await bot.delete_webhook(drop_pending_updates=True)
    try: await dp.start_polling(bot)
    finally: await bot.session.close()

if __name__=="__main__":
    asyncio.run(main())
