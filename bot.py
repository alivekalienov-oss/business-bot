import os
import asyncio
import logging
import subprocess
import sqlite3
import time
import json
import requests
import yt_dlp
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, BotCommand
from google import genai
from google.genai import types as genai_types

# === ТАНЗИМОТИ АСОСӢ (Аз Environment Variables гирифта мешаванд) ===
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()

PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
FALLBACK_MODEL = "gemini-3.8-flash-lite"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

if not BOT_TOKEN or not GEMINI_API_KEY or not TMDB_API_KEY:
    logging.warning("⚠️ Яке аз калидҳо (BOT_TOKEN, GEMINI_API_KEY, TMDB_API_KEY) дар Render ворид нашудааст!")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
ai_client = genai.Client(api_key=GEMINI_API_KEY)

# === ПОЙГОҲИ ДОДАҲО (SQLite) ===
conn = sqlite3.connect("kinoyob_pro.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    lang TEXT DEFAULT 'tg',
    searches_used INTEGER DEFAULT 0,
    referrals INTEGER DEFAULT 0,
    invited_by INTEGER,
    vip_until INTEGER DEFAULT 0
)
""")
conn.commit()


def get_user(user_id: int):
    cursor.execute(
        "SELECT user_id, lang, searches_used, referrals, invited_by, vip_until FROM users WHERE user_id = ?",
        (user_id,)
    )
    row = cursor.fetchone()
    if not row:
        cursor.execute("INSERT INTO users (user_id) VALUES (?)", (user_id,))
        conn.commit()
        return (user_id, 'tg', 0, 0, None, 0), True
    return row, False


# === 10 ЗАБОНИ ДАВЛАТӢ ===
LANGUAGES = {
    "tg": {
        "name": "🇹🇯 Тоҷикӣ", "ai_lang": "Tajik",
        "ready": "✅ Забони <b>Тоҷикӣ</b> интихоб шуд!\n\n🎬 Ҳар вақте ки хоҳед:\n• <b>Силкаи видео</b> (TikTok, Instagram Reels, YouTube)\n• <b>Худи видео</b> (аз галерея)\n• <b>Номи кино</b> (тоҷикӣ, русӣ, туркӣ, эронӣ ва ғ.)\nфиристед — ман онро фавран меёбам!",
        "wait": "⚡️ Лутфан интизор шавед, таҳлили дақиқи AI идома дорад...",
        "downloading": "📥 Видео зеркашӣ шуда истодааст, каме сабр кунед...",
        "not_found": "❌ Бубахшед, ин киноро дақиқ наёфтам (ман танҳо маълумоти 100% ҳақиқиро медиҳам). Лутфан номи дақиқтар ё порчаи равшантари видеоро фиристед!",
        "play": "▶️ Тамошо / Трейлер (YouTube)",
        "search": "🔎 Маълумоти пурра (TMDB)",
        "change_lang": "🌐 Иваз кардани забон",
        "about_label": "📖 Дар бораи кино:",
        "rec_label": "💡 Тавсияи мо:",
        "limit": "🔒 <b>Шумо 3 ҷустуҷӯи ройгони худро истифода бурдед!</b>\n\n🎁 Барои <b>1 моҳ истифодаи пурра ва бемаҳдуд (VIP)</b>, <b>20 дӯсти худро</b> тавассути силкаи зерин даъват кунед:\n\n🔗 Силкаи шумо:\n<code>{link}</code>\n\n👥 Даъватшудагон: <b>{refs}/20 нафар</b>",
        "stats": "📊 <b>Профили шумо:</b>\n\n🔍 Ҷустуҷӯҳои ройгони боқимонда: <b>{left}/3</b>\n👥 Дӯстони даъватшуда: <b>{refs}/20</b>\n💎 Вазъи VIP: <b>{vip_status}</b>\n\n🔗 Силкаи даъвати шумо:\n<code>{link}</code>",
        "vip_active": "Фаъол (Бемаҳдуд)",
        "vip_inactive": "Ғайрифаъол",
        "new_ref": "🎉 Як дӯсти нав бо силкаи шумо ворид шуд! Шумораи даъватшудагон: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>ТАБРИК!</b> Шумо 20 дӯсти худро даъват кардед ва барои <b>1 моҳ дастрасии пурраи VIP (бемаҳдуд)</b> гирифтед!"
    },
    "ru": {
        "name": "🇷🇺 Русский", "ai_lang": "Russian",
        "ready": "✅ Выбран <b>Русский</b> язык!\n\n🎬 Отправьте <b>ссылку на видео</b> (TikTok, Instagram Reels, YouTube), <b>само видео</b> или напишите <b>название фильма</b>!",
        "wait": "⚡️ Пожалуйста, подождите, идет точный AI-анализ...",
        "downloading": "📥 Скачиваю видео, подождите немного...",
        "not_found": "❌ Извините, не удалось точно определить фильм (я даю только 100% достоверную информацию). Отправьте другой отрывок или название!",
        "play": "▶️ Смотреть / Трейлер (YouTube)",
        "search": "🔎 Подробнее (TMDB)",
        "change_lang": "🌐 Сменить язык",
        "about_label": "📖 О фильме:",
        "rec_label": "💡 Наша рекомендация:",
        "limit": "🔒 <b>Вы использовали свои 3 бесплатных поиска!</b>\n\n🎁 Чтобы пользоваться ботом <b>1 месяц полностью бесплатно и без ограничений</b>, пригласите <b>20 друзей</b> по вашей ссылке:\n\n🔗 Ваша ссылка:\n<code>{link}</code>\n\n👥 Приглашено: <b>{refs}/20 чел.</b>",
        "stats": "📊 <b>Ваш профиль:</b>\n\n🔍 Осталось бесплатных поисков: <b>{left}/3</b>\n👥 Приглашено друзей: <b>{refs}/20</b>\n💎 VIP статус: <b>{vip_status}</b>\n\n🔗 Ваша ссылка для приглашений:\n<code>{link}</code>",
        "vip_active": "Активен (Безлимит)",
        "vip_inactive": "Не активен",
        "new_ref": "🎉 Новый друг присоединился по вашей ссылке! Приглашено: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>ПОЗДРАВЛЯЕМ!</b> Вы пригласили 20 друзей и получили <b>1 месяц безлимитного VIP-доступа</b>!"
    },
    "en": {
        "name": "🇺🇸 English", "ai_lang": "English",
        "ready": "✅ <b>English</b> selected!\n\n🎬 Send a <b>video link</b> (TikTok, Instagram Reels, YouTube), a <b>video file</b>, or type a <b>movie title</b>!",
        "wait": "⚡️ Please wait, AI is analyzing accurately...",
        "downloading": "📥 Downloading video, please wait...",
        "not_found": "❌ Sorry, couldn't find an exact match (I only provide 100% real info). Please try another clip or title!",
        "play": "▶️ Watch / Trailer (YouTube)",
        "search": "🔎 Full Details (TMDB)",
        "change_lang": "🌐 Change Language",
        "about_label": "📖 About the movie:",
        "rec_label": "💡 Our Recommendation:",
        "limit": "🔒 <b>You used your 3 free searches!</b>\n\n🎁 Invite <b>20 friends</b> to unlock <b>1 month of unlimited free access</b>:\n\n🔗 Your link:\n<code>{link}</code>\n\n👥 Invited: <b>{refs}/20 friends</b>",
        "stats": "📊 <b>Your Profile:</b>\n\n🔍 Free searches left: <b>{left}/3</b>\n👥 Friends invited: <b>{refs}/20</b>\n💎 VIP Status: <b>{vip_status}</b>\n\n🔗 Your referral link:\n<code>{link}</code>",
        "vip_active": "Active (Unlimited)",
        "vip_inactive": "Inactive",
        "new_ref": "🎉 A new friend joined via your link! Invited: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>CONGRATULATIONS!</b> You invited 20 friends and unlocked <b>1 month of unlimited VIP access</b>!"
    },
    "uz": {
        "name": "🇺🇿 O'zbekcha", "ai_lang": "Uzbek",
        "ready": "✅ <b>O'zbek tili</b> tanlandi!\n\n🎬 <b>Video havolasini</b> (TikTok, Instagram Reels, YouTube), <b>videoning o'zini</b> yoki <b>kino nomini</b> yuboring!",
        "wait": "⚡️ Iltimos kuting, aniq AI tahlil qilinmoqda...",
        "downloading": "📥 Video yuklanmoqda, biroz kuting...",
        "not_found": "❌ Kechirasiz, aniq film topilmadi (men faqat 100% haqiqiy ma'lumot beraman). Boshqa nom yoki parcha yuboring!",
        "play": "▶️ Tomosha / Treyler (YouTube)",
        "search": "🔎 Batafsil (TMDB)",
        "change_lang": "🌐 Tilni o'zgartirish",
        "about_label": "📖 Kino haqida:",
        "rec_label": "💡 Tavsiyamiz:",
        "limit": "🔒 <b>Siz 3 ta bepul qidiruvdan foydalandingiz!</b>\n\n🎁 <b>1 oy bepul va cheksiz</b> foydalanish uchun <b>20 ta do'stingizni</b> taklif qiling:\n\n🔗 Havolangiz:\n<code>{link}</code>\n\n👥 Taklif qilinganlar: <b>{refs}/20</b>",
        "stats": "📊 <b>Profilingiz:</b>\n\n🔍 Qolgan bepul qidiruvlar: <b>{left}/3</b>\n👥 Taklif qilingan do'stlar: <b>{refs}/20</b>\n💎 VIP holati: <b>{vip_status}</b>\n\n🔗 Taklif havolangiz:\n<code>{link}</code>",
        "vip_active": "Faol (Cheksiz)",
        "vip_inactive": "Faol emas",
        "new_ref": "🎉 Havolangiz orqali yangi do'st qo'shildi! Taklif qilinganlar: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>TABRIKLAYMIZ!</b> 20 ta do'stingizni taklif qildingiz va <b>1 oylik cheksiz VIP</b> oldingiz!"
    },
    "fa": {
        "name": "🇮🇷 فارسی", "ai_lang": "Persian",
        "ready": "✅ زبان <b>فارسی</b> انتخاب شد!\n\n🎬 <b>لینک ویدیو</b> (تیک‌تاک، اینستاگرام، یوتیوب)، <b>خود ویدیو</b> یا <b>نام فیلم</b> را بفرستید!",
        "wait": "⚡️ لطفاً صبر کنید، در حال تحلیل دقیق...",
        "downloading": "📥 در حال دانلود ویدیو...",
        "not_found": "❌ متأسفم، فیلم دقیقی پیدا نشد. لطفاً نام یا بخش دیگری از ویدیو را بفرستید!",
        "play": "▶️ تماشا / تریلر (یوتیوب)",
        "search": "🔎 اطلاعات بیشتر (TMDB)",
        "change_lang": "🌐 تغییر زبان",
        "about_label": "📖 درباره فیلم:",
        "rec_label": "💡 پیشنهاد ما:",
        "limit": "🔒 <b>شما از ۳ جستجوی رایگان خود استفاده کردید!</b>\n\n🎁 برای <b>۱ ماه استفاده رایگان و نامحدود</b>، <b>۲۰ دوست</b> خود را دعوت کنید:\n\n🔗 لینک شما:\n<code>{link}</code>\n\n👥 دعوت‌شده‌ها: <b>{refs}/20</b>",
        "stats": "📊 <b>پروفایل شما:</b>\n\n🔍 جستجوهای رایگان باقی‌مانده: <b>{left}/3</b>\n👥 دوستان دعوت‌شده: <b>{refs}/20</b>\n💎 وضعیت VIP: <b>{vip_status}</b>\n\n🔗 لینک دعوت شما:\n<code>{link}</code>",
        "vip_active": "فعال (نامحدود)",
        "vip_inactive": "غیرفعال",
        "new_ref": "🎉 یک دوست جدید با لینک شما عضو شد! دعوت‌شده‌ها: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>تبریک!</b> شما ۲۰ دوست دعوت کردید و <b>۱ ماه اشتراک VIP نامحدود</b> گرفتید!"
    },
    "tr": {
        "name": "🇹🇷 Türkçe", "ai_lang": "Turkish",
        "ready": "✅ <b>Türkçe</b> seçildi!\n\n🎬 <b>Video bağlantısı</b> (TikTok, Instagram, YouTube), <b>video dosyası</b> veya <b>film adını</b> gönderin!",
        "wait": "⚡️ Lütfen bekleyin, analiz ediliyor...",
        "downloading": "📥 Video indiriliyor...",
        "not_found": "❌ Üzgünüm, tam eşleşme bulunamadı. Başka bir kesit veya film adı deneyin!",
        "play": "▶️ İzle / Fragman (YouTube)",
        "search": "🔎 Detaylar (TMDB)",
        "change_lang": "🌐 Dili Değiştir",
        "about_label": "📖 Film hakkında:",
        "rec_label": "💡 Önerimiz:",
        "limit": "🔒 <b>3 ücretsiz arama hakkınız doldu!</b>\n\n🎁 <b>1 ay ücretsiz ve sınırsız</b> kullanım için <b>20 arkadaşınızı</b> davet edin:\n\n🔗 Bağlantınız:\n<code>{link}</code>\n\n👥 Davet edilen: <b>{refs}/20</b>",
        "stats": "📊 <b>Profiliniz:</b>\n\n🔍 Kalan ücretsiz arama: <b>{left}/3</b>\n👥 Davet edilen arkadaşlar: <b>{refs}/20</b>\n💎 VIP Durumu: <b>{vip_status}</b>\n\n🔗 Davet bağlantınız:\n<code>{link}</code>",
        "vip_active": "Aktif (Sınırsız)",
        "vip_inactive": "Aktif değil",
        "new_ref": "🎉 Bağlantınızla yeni bir arkadaş katıldı! Davet edilen: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>TEBRİKLER!</b> 20 arkadaş davet ettiniz ve <b>1 aylık sınırsız VIP</b> kazandınız!"
    },
    "ar": {
        "name": "🇸🇦 العربية", "ai_lang": "Arabic",
        "ready": "✅ تم اختيار <b>العربية</b>!\n\n🎬 أرسل <b>رابط فيديو</b> (تيك توك، إنستغرام، يوتيوب) أو <b>الفيديو نفسه</b> أو اكتب <b>اسم الفيلم</b>!",
        "wait": "⚡️ يرجى الانتظار، جاري التحليل الدقيق...",
        "downloading": "📥 جاري تحميل الفيديو...",
        "not_found": "❌ عذراً، لم يتم العثور على الفيلم بدقة. جرب اسماً أو مقطعاً آخر!",
        "play": "▶️ مشاهدة / إعلان (يوتيوب)",
        "search": "🔎 التفاصيل (TMDB)",
        "change_lang": "🌐 تغيير اللغة",
        "about_label": "📖 عن الفيلم:",
        "rec_label": "💡 توصيتنا:",
        "limit": "🔒 <b>انتهت محاولات البحث الـ 3 المجانية!</b>\n\n🎁 للحصول على <b>شهر مجاني بلا حدود</b>، ادعُ <b>20 صديقاً</b>:\n\n🔗 رابطك:\n<code>{link}</code>\n\n👥 المدعوون: <b>{refs}/20</b>",
        "stats": "📊 <b>ملفك الشخصي:</b>\n\n🔍 عمليات البحث المجانية المتبقية: <b>{left}/3</b>\n👥 الأصدقاء المدعوون: <b>{refs}/20</b>\n💎 حالة VIP: <b>{vip_status}</b>\n\n🔗 رابط الدعوة الخاص بك:\n<code>{link}</code>",
        "vip_active": "نشط (بلا حدود)",
        "vip_inactive": "غير نشط",
        "new_ref": "🎉 انضم صديق جديد عبر رابطك! المدعوون: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>تهانينا!</b> دعوت 20 صديقاً وحصلت على <b>اشتراك VIP مجاني لشهر</b>!"
    },
    "es": {
        "name": "🇪🇸 Español", "ai_lang": "Spanish",
        "ready": "✅ ¡<b>Español</b> seleccionado!\n\n🎬 ¡Envía un <b>enlace de video</b> (TikTok, Instagram, YouTube), un <b>video</b> o el <b>nombre de la película</b>!",
        "wait": "⚡️ Por favor espera, analizando con precisión...",
        "downloading": "📥 Descargando video...",
        "not_found": "❌ Lo siento, no encontré coincidencia exacta. ¡Prueba otro clip o título!",
        "play": "▶️ Ver / Tráiler (YouTube)",
        "search": "🔎 Más info (TMDB)",
        "change_lang": "🌐 Cambiar idioma",
        "about_label": "📖 Sobre la película:",
        "rec_label": "💡 Nuestra recomendación:",
        "limit": "🔒 <b>¡Usaste tus 3 búsquedas gratis!</b>\n\n🎁 Invita a <b>20 amigos</b> para obtener <b>1 mes gratis e ilimitado</b>:\n\n🔗 Tu enlace:\n<code>{link}</code>\n\n👥 Invitados: <b>{refs}/20</b>",
        "stats": "📊 <b>Tu Perfil:</b>\n\n🔍 Búsquedas gratis restantes: <b>{left}/3</b>\n👥 Amigos invitados: <b>{refs}/20</b>\n💎 Estado VIP: <b>{vip_status}</b>\n\n🔗 Tu enlace de invitación:\n<code>{link}</code>",
        "vip_active": "Activo (Ilimitado)",
        "vip_inactive": "Inactivo",
        "new_ref": "🎉 ¡Un nuevo amigo se unió con tu enlace! Invitados: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>¡FELICIDADES!</b> Invitaste a 20 amigos y ganaste <b>1 mes VIP ilimitado</b>!"
    },
    "hi": {
        "name": "🇮🇳 हिन्दी", "ai_lang": "Hindi",
        "ready": "✅ <b>हिन्दी</b> चुनी गई!\n\n🎬 <b>वीडियो लिंक</b> (TikTok, Instagram, YouTube), <b>वीडियो</b> या <b>फिल्म का नाम</b> भेजें!",
        "wait": "⚡️ कृपया प्रतीक्षा करें, सटीक विश्लेषण हो रहा है...",
        "downloading": "📥 वीडियो डाउनलोड हो रहा है...",
        "not_found": "❌ क्षमा करें, सटीक फिल्म नहीं मिली। कृपया दूसरा नाम या क्लिप भेजें!",
        "play": "▶️ देखें / ट्रेलर (YouTube)",
        "search": "🔎 पूरी जानकारी (TMDB)",
        "change_lang": "🌐 भाषा बदलें",
        "about_label": "📖 फिल्म के बारे में:",
        "rec_label": "💡 हमारी सिफारिश:",
        "limit": "🔒 <b>आपकी 3 मुफ्त खोजें पूरी हो गईं!</b>\n\n🎁 <b>1 महीने मुफ्त और असीमित</b> उपयोग के लिए <b>20 दोस्तों</b> को आमंत्रित करें:\n\n🔗 आपका लिंक:\n<code>{link}</code>\n\n👥 आमंत्रित: <b>{refs}/20</b>",
        "stats": "📊 <b>आपकी प्रोफ़ाइल:</b>\n\n🔍 शेष मुफ्त खोजें: <b>{left}/3</b>\n👥 आमंत्रित मित्र: <b>{refs}/20</b>\n💎 VIP स्थिति: <b>{vip_status}</b>\n\n🔗 आपका आमंत्रण लिंक:\n<code>{link}</code>",
        "vip_active": "सक्रिय (असीमित)",
        "vip_inactive": "निष्क्रिय",
        "new_ref": "🎉 आपके लिंक से एक नया दोस्त जुड़ा! आमंत्रित: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>बधाई हो!</b> आपने 20 दोस्तों को आमंत्रित किया और <b>1 महीने का VIP</b> जीता!"
    },
    "de": {
        "name": "🇩🇪 Deutsch", "ai_lang": "German",
        "ready": "✅ <b>Deutsch</b> ausgewählt!\n\n🎬 Sende einen <b>Videolink</b> (TikTok, Instagram, YouTube), ein <b>Video</b> oder einen <b>Filmtitel</b>!",
        "wait": "⚡️ Bitte warten, genaue Analyse läuft...",
        "downloading": "📥 Video wird heruntergeladen...",
        "not_found": "❌ Leider kein genauer Treffer. Bitte versuche einen anderen Titel oder Clip!",
        "play": "▶️ Ansehen / Trailer (YouTube)",
        "search": "🔎 Mehr Infos (TMDB)",
        "change_lang": "🌐 Sprache ändern",
        "about_label": "📖 Über den Film:",
        "rec_label": "💡 Unsere Empfehlung:",
        "limit": "🔒 <b>Du hast deine 3 kostenlosen Suchen verbraucht!</b>\n\n🎁 Lade <b>20 Freunde</b> ein für <b>1 Monat kostenlos und unbegrenzt</b>:\n\n🔗 Dein Link:\n<code>{link}</code>\n\n👥 Eingeladen: <b>{refs}/20</b>",
        "stats": "📊 <b>Dein Profil:</b>\n\n🔍 Verbleibende kostenlose Suchen: <b>{left}/3</b>\n👥 Eingeladene Freunde: <b>{refs}/20</b>\n💎 VIP-Status: <b>{vip_status}</b>\n\n🔗 Dein Einladungslink:\n<code>{link}</code>",
        "vip_active": "Aktiv (Unbegrenzt)",
        "vip_inactive": "Inaktiv",
        "new_ref": "🎉 Ein neuer Freund ist über deinen Link beigetreten! Eingeladen: <b>{refs}/20</b>",
        "vip_unlocked": "🏆 <b>GLÜCKWUNSCH!</b> Du hast 20 Freunde eingeladen und <b>1 Monat VIP</b> freigeschaltet!"
    }
}


def get_lang_keyboard():
    buttons, row = [], []
    for code, data in LANGUAGES.items():
        row.append(InlineKeyboardButton(text=data["name"], callback_data=f"lang_{code}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@dp.message(CommandStart())
async def cmd_start(message: types.Message, command: CommandObject):
    user_id = message.from_user.id
    user, is_new = get_user(user_id)

    if command.args and command.args.isdigit():
        inviter_id = int(command.args)
        if inviter_id != user_id and is_new and user[4] is None:
            cursor.execute("UPDATE users SET invited_by = ? WHERE user_id = ?", (inviter_id, user_id))
            cursor.execute("UPDATE users SET referrals = referrals + 1 WHERE user_id = ?", (inviter_id,))
            conn.commit()
            inviter, _ = get_user(inviter_id)
            new_refs = inviter[3]
            inv_lang = LANGUAGES.get(inviter[1], LANGUAGES["tg"])
            try:
                if new_refs >= 20 and inviter[5] < int(time.time()):
                    vip_expiry = int(time.time()) + (30 * 24 * 3600)
                    cursor.execute("UPDATE users SET vip_until = ? WHERE user_id = ?", (vip_expiry, inviter_id))
                    conn.commit()
                    await bot.send_message(inviter_id, inv_lang["vip_unlocked"], parse_mode="HTML")
                else:
                    await bot.send_message(inviter_id, inv_lang["new_ref"].format(refs=new_refs), parse_mode="HTML")
            except Exception as e:
                logging.error(f"Referral notify error: {e}")

    await message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык / Choose your language:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )


@dp.message(Command("language"))
async def cmd_language(message: types.Message):
    await message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык / Choose your language:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )


@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    user_id = message.from_user.id
    user, _ = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    searches_used, referrals, vip_until = user[2], user[3], user[5]
    left = max(0, 3 - searches_used)
    is_vip = vip_until > int(time.time())
    vip_status = lang_data["vip_active"] if is_vip else lang_data["vip_inactive"]

    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start={user_id}"

    await message.answer(
        lang_data["stats"].format(left=left, refs=referrals, vip_status=vip_status, link=ref_link),
        parse_mode="HTML"
    )


@dp.callback_query(F.data == "open_langs")
async def cb_open_langs(callback: types.CallbackQuery):
    await callback.message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык / Choose your language:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("lang_"))
async def set_language(callback: types.CallbackQuery):
    lang_code = callback.data.split("_")[1]
    if lang_code not in LANGUAGES:
        lang_code = "tg"
    user_id = callback.from_user.id
    get_user(user_id)
    cursor.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang_code, user_id))
    conn.commit()
    await callback.message.edit_text(LANGUAGES[lang_code]["ready"], parse_mode="HTML")
    await callback.answer()


# === ЗЕРКАШИИ УСТУВОРИ ВИДЕО АЗ СИЛКА ===
def download_video_from_url(url: str, output_path: str) -> bool:
    try:
        resp = requests.head(url, allow_redirects=True, timeout=10, headers={
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"
        })
        url = resp.url
    except Exception:
        pass

    ydl_opts = {
        'format': 'best[filesize<40M][ext=mp4]/best[ext=mp4]/best',
        'outtmpl': output_path,
        'quiet': True,
        'no_warnings': True,
        'nocheckcertificate': True,
        'socket_timeout': 20,
        'retries': 3,
        'http_headers': {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
            'Referer': 'https://www.tiktok.com/'
        }
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        return os.path.exists(output_path) and os.path.getsize(output_path) > 1000
    except Exception as e:
        logging.error(f"Video download error: {e}")
        return False


# === МУРОҶИАТИ УСТУВОР БА GEMINI (БО ТАКРОР ВА МОДЕЛИ ЭҲТИЁТӢ) ===
def call_gemini_with_retry(contents):
    models_to_try = [PRIMARY_MODEL, PRIMARY_MODEL, FALLBACK_MODEL]
    for attempt, model_name in enumerate(models_to_try):
        try:
            response = ai_client.models.generate_content(
                model=model_name,
                contents=contents,
                config=genai_types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2
                )
            )
            raw_text = response.text.strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`").replace("json", "", 1).strip()
            return json.loads(raw_text)
        except Exception as e:
            logging.warning(f"Gemini attempt {attempt + 1} ({model_name}) failed: {e}")
            time.sleep(2)
    return {"found": False}


# === ШИНОХТИ КИНО АЗ ВИДЕО (5 КАДР) ===
def identify_from_video(video_path: str, target_ai_lang: str) -> dict:
    frames = []
    timestamps = ["00:00:01", "00:00:03", "00:00:06", "00:00:10", "00:00:15"]
    for idx, sec in enumerate(timestamps):
        img_path = f"{video_path}_f{idx}.jpg"
        subprocess.run([
            "ffmpeg", "-y", "-ss", sec, "-i", video_path,
            "-vframes", "1", "-q:v", "4", "-vf", "scale=640:-1", img_path
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(img_path) and os.path.getsize(img_path) > 500:
            frames.append(img_path)

    if not frames:
        return {"found": False}

    try:
        contents = []
        for f_path in frames:
            with open(f_path, "rb") as f:
                contents.append(genai_types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))

        prompt = f"""
Analyze these frames from a movie, TV series, Turkish drama, Iranian film, anime, or cartoon clip.
Ignore any TikTok/Instagram captions, emojis, or watermarks; focus closely on the actors' faces, costumes, environment, and scene.
CRITICAL STRICT RULE: You MUST NEVER guess or make up a movie! If you are NOT 85%+ certain about the exact real movie/series, set "found" to false.
If you ARE certain, return a JSON object with these exact keys:
- "found": true
- "english_title": exact official title in English or original language (for TMDB search)
- "year": 4-digit release year as string (e.g. "2014", or "" if unsure)
- "local_title": official/translated title written naturally in {target_ai_lang}
- "overview": engaging 2-3 sentence summary of what the movie is about, written completely in {target_ai_lang}
- "recommendation": 1 compelling sentence recommending why to watch it, written completely in {target_ai_lang}
Return ONLY valid JSON.
"""
        contents.append(prompt)
        return call_gemini_with_retry(contents)
    finally:
        for f_path in frames:
            if os.path.exists(f_path):
                try:
                    os.remove(f_path)
                except Exception:
                    pass


# === ШИНОХТИ КИНО АЗ МАТН ===
def identify_from_text(user_query: str, target_ai_lang: str) -> dict:
    prompt = f"""
The user is searching for a movie, TV series, Turkish series, Iranian film, anime, or cartoon with this text query: "{user_query}".
Understand what real movie or TV series they mean (even if they wrote a description, actor name, keyword like "динозавр" -> "Jurassic Park", or a Turkish/Iranian/Russian/Tajik title).
CRITICAL STRICT RULE: Only return a real, existing movie or TV series! If the text is just random greeting (like "Ало", "Салом", "Привет") or makes no sense as a movie, set "found" to false.
Return a JSON object with these exact keys:
- "found": true
- "english_title": exact official title in English or original language (for TMDB search)
- "year": 4-digit release year as string (or "" if unsure)
- "local_title": official/translated title written naturally in {target_ai_lang}
- "overview": engaging 2-3 sentence summary of what the movie is about, written completely in {target_ai_lang}
- "recommendation": 1 compelling sentence recommending why to watch it, written completely in {target_ai_lang}
Return ONLY valid JSON.
"""
    return call_gemini_with_retry(prompt)


# === ҶУСТУҶӮИ ПОСТЕР ВА МАЪЛУМОТИ РАСМӢ ДАР TMDB ===
def get_tmdb_poster_and_meta(title: str, year: str = ""):
    url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&query={requests.utils.quote(title)}"
    try:
        res = requests.get(url, timeout=10).json()
        results = res.get("results", [])
        best_match = None
        for item in results:
            if item.get("media_type") in ["movie", "tv"] and item.get("poster_path"):
                release = item.get("release_date") or item.get("first_air_date") or ""
                if year and release and release.startswith(year):
                    return item
                if not best_match:
                    best_match = item
        return best_match
    except Exception as e:
        logging.error(f"TMDB error: {e}")
        return None


# === КОРКАРДИ ПАЁМҲО ===
@dp.message(F.video | F.text)
async def handle_request(message: types.Message):
    if message.text and message.text.startswith("/"):
        return

    user_id = message.from_user.id
    user, _ = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    searches_used, referrals, vip_until = user[2], user[3], user[5]
    if searches_used >= 3 and vip_until <= int(time.time()):
        bot_info = await bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
        await message.answer(lang_data["limit"].format(link=ref_link, refs=referrals), parse_mode="HTML")
        return

    is_url = bool(message.text and ("http://" in message.text or "https://" in message.text))
    status_msg = await message.answer(lang_data["downloading"] if is_url else lang_data["wait"])
    video_file = f"temp_{user_id}_{message.message_id}.mp4"

    try:
        ai_result = {"found": False}

        # 1. Қабули худи видео
        if message.video:
            file = await bot.get_file(message.video.file_id)
            await bot.download_file(file.file_path, video_file)
            await status_msg.edit_text(lang_data["wait"])
            ai_result = await asyncio.to_thread(identify_from_video, video_file, lang_data["ai_lang"])

        # 2. Қабули силкаи видео (TikTok, Instagram Reels, YouTube)
        elif is_url:
            urls = [w for w in message.text.split() if w.startswith("http")]
            if urls:
                success = await asyncio.to_thread(download_video_from_url, urls[0], video_file)
                if success:
                    await status_msg.edit_text(lang_data["wait"])
                    ai_result = await asyncio.to_thread(identify_from_video, video_file, lang_data["ai_lang"])

        # 3. Қабули номи кино бо матн
        elif message.text:
            ai_result = await asyncio.to_thread(identify_from_text, message.text.strip(), lang_data["ai_lang"])

        if not ai_result.get("found") or not ai_result.get("english_title"):
            await status_msg.edit_text(lang_data["not_found"])
            return

        # Ҷустуҷӯи расмии муқова (постер) дар TMDB
        tmdb_item = await asyncio.to_thread(
            get_tmdb_poster_and_meta,
            ai_result.get("english_title"),
            ai_result.get("year", "")
        )

        if not tmdb_item or not tmdb_item.get("poster_path"):
            await status_msg.edit_text(lang_data["not_found"])
            return

        # Кам кардани 1 лимит танҳо пас аз ёфтани кинои 100% ҳақиқӣ
        cursor.execute("UPDATE users SET searches_used = searches_used + 1 WHERE user_id = ?", (user_id,))
        conn.commit()

        local_title = ai_result.get("local_title") or ai_result.get("english_title")
        orig_title = tmdb_item.get("original_title") or tmdb_item.get("original_name") or ai_result.get("english_title")
        release_year = (tmdb_item.get("release_date") or tmdb_item.get("first_air_date") or ai_result.get("year") or "")[:4]
        rating = round(tmdb_item.get("vote_average", 0), 1)
        overview = ai_result.get("overview") or ""
        recommendation = ai_result.get("recommendation") or ""

        poster_url = f"https://image.tmdb.org/t/p/w500{tmdb_item.get('poster_path')}"
        bot_username = (await bot.get_me()).username

        caption = (
            f"🎬 <b>{local_title}</b> ({orig_title}, {release_year})\n"
            f"⭐️ <b>Рейтинг:</b> {rating}/10\n\n"
            f"<b>{lang_data['about_label']}</b>\n{overview}\n\n"
            f"<b>{lang_data['rec_label']}</b> {recommendation}\n\n"
            f"🤖 <i>via @{bot_username}</i>"
        )

        youtube_url = f"https://www.youtube.com/results?search_query={requests.utils.quote(orig_title + ' ' + release_year + ' trailer')}"
        tmdb_url = f"https://www.themoviedb.org/{tmdb_item.get('media_type', 'movie')}/{tmdb_item.get('id')}"

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=lang_data["play"], url=youtube_url)],
            [InlineKeyboardButton(text=lang_data["search"], url=tmdb_url)],
            [InlineKeyboardButton(text=lang_data["change_lang"], callback_data="open_langs")]
        ])

        await status_msg.delete()
        await message.answer_photo(photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=kb)

    except Exception as e:
        logging.error(f"Handler error: {e}")
        try:
            await status_msg.edit_text(lang_data["not_found"])
        except Exception:
            pass
    finally:
        if os.path.exists(video_file):
            try:
                os.remove(video_file)
            except Exception:
                pass


# === СЕРВЕРИ HTTP БАРОИ ЗИНДА НИГОҲ ДОШТАНИ БОТ ДАР RENDER ===
async def health_check(request):
    return web.Response(text="KinoYob Pro Bot is alive and running 24/7!")


async def on_startup():
    await bot.set_my_commands([
        BotCommand(command="start", description="🚀 Оғози бот / Start"),
        BotCommand(command="stats", description="📊 Профил ва лимит / Stats"),
        BotCommand(command="language", description="🌐 Иваз кардани забон / Language")
    ])


async def main():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    await on_startup()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
