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

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
TMDB_API_KEY = os.getenv("TMDB_API_KEY")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
ai_client = genai.Client(api_key=GEMINI_API_KEY)

conn = sqlite3.connect("kinoyob_users.db", check_same_thread=False)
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

def get_user(user_id):
    cursor.execute("SELECT user_id, lang, searches_used, referrals, invited_by, vip_until FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("INSERT INTO users (user_id) VALUES (?)", (user_id,))
        conn.commit()
        return (user_id, 'tg', 0, 0, None, 0)
    return row

LANGUAGES = {
    "tg": {
        "name": "🇹🇯 Тоҷикӣ", "ai_lang": "Tajik", "tmdb": "ru-RU",
        "ready": "✅ Забони тоҷикӣ интихоб шуд!\n\n🎬 Силкаи видео (TikTok, Instagram, YouTube), худи видео ё <b>номи кино / сериалро</b> нависед — ман рӯйхати филмҳо, қисмҳо ва забонҳои дубляжро мебарорам!",
        "wait": "⚡️ Ҷустуҷӯ ва таҳлил...",
        "choose_movie": "🎬 <b>Филмҳо ва қисмҳои ёфтшуда:</b>\nЯкеро интихоб кунед, то муқова, маълумот ва забонҳои дубляжро бинед:",
        "choose_dub": "🎧 <b>Забони дубляжро (тарҷумаро) интихоб кунед:</b>",
        "dub_selected": "🎧 Забони тамошо: <b>{dub}</b>",
        "parts_btn": "🎞 Қисмҳои дигар / Серияҳо",
        "parts_title": "🎞 <b>Қисмҳо ва мавсимҳои марбут:</b>",
        "not_found": "❌ Бубахшед, ин киноро дақиқ наёфтам. Лутфан номи дигар ё порчаи равшантар фиристед!",
        "play": "▶️ Тамошои кино ({dub})",
        "info_btn": "ℹ️ Маълумоти расмӣ",
        "change_lang": "🌐 Иваз кардани забон",
        "about_lbl": "📖 Дар бораи кино:",
        "limit": "🔒 <b>Шумо 3 ҷустуҷӯи ройгони худро истида бурдед!</b>\n\n🎁 Барои <b>1 моҳ истифодаи бемаҳдуд ва ройгон</b>, <b>20 дӯсти худро</b> даъват кунед:\n\n🔗 Силкаи шумо:\n<code>{link}</code>\n\n👥 Даъватшудагон: <b>{refs}/20 нафар</b>",
        "vip_unlocked": "🎉 <b>Табрик!</b> Шумо 20 дӯстатонро даъват кардед ва <b>1 моҳ VIP-и ройгон</b> гирифтед!",
        "new_ref": "👤 Як дӯсти нав бо силкаи шумо ворид шуд! Шумораи умумӣ: <b>{refs}/20</b>"
    },
    "ru": {
        "name": "🇷🇺 Русский", "ai_lang": "Russian", "tmdb": "ru-RU",
        "ready": "✅ Выбран русский язык!\n\n🎬 Отправьте ссылку (TikTok, Instagram, YouTube), видео или напишите <b>название фильма / сериала</b>!",
        "wait": "⚡️ Поиск и анализ...",
        "choose_movie": "🎬 <b>Найденные фильмы и части:</b>\nВыберите нужный вариант:",
        "choose_dub": "🎧 <b>Выберите язык озвучки (дубляжа):</b>",
        "dub_selected": "🎧 Язык просмотра: <b>{dub}</b>",
        "parts_btn": "🎞 Другие части / Сезоны",
        "parts_title": "🎞 <b>Связанные части и сезоны:</b>",
        "not_found": "❌ Извините, точный фильм не найден. Попробуйте другое название или отрывок!",
        "play": "▶️ Смотреть фильм ({dub})",
        "info_btn": "ℹ️ Подробнее",
        "change_lang": "🌐 Сменить язык",
        "about_lbl": "📖 О фильме:",
        "limit": "🔒 <b>Вы использовали 3 бесплатных поиска!</b>\n\n🎁 Чтобы получить <b>1 месяц безлимитного доступа бесплатно</b>, пригласите <b>20 друзей</b>:\n\n🔗 Ваша ссылка:\n<code>{link}</code>\n\n👥 Приглашено: <b>{refs}/20 чел.</b>",
        "vip_unlocked": "🎉 <b>Поздравляем!</b> Вы пригласили 20 друзей и получили <b>1 месяц VIP</b>!",
        "new_ref": "👤 Новый друг присоединился по вашей ссылке! Всего: <b>{refs}/20</b>"
    },
    "en": {
        "name": "🇺🇸 English", "ai_lang": "English", "tmdb": "en-US",
        "ready": "✅ English selected!\n\n🎬 Send a video link (TikTok, Instagram, YouTube), a video file, or type a <b>movie / series name</b>!",
        "wait": "⚡️ Searching & analyzing...",
        "choose_movie": "🎬 <b>Found movies & parts:</b>\nSelect one to view poster, details, and dubbing languages:",
        "choose_dub": "🎧 <b>Select dubbing / audio language:</b>",
        "dub_selected": "🎧 Watch language: <b>{dub}</b>",
        "parts_btn": "🎞 Other Parts / Seasons",
        "parts_title": "🎞 <b>Related Parts & Seasons:</b>",
        "not_found": "❌ Sorry, no exact match found. Please try another clip or title!",
        "play": "▶️ Watch Movie ({dub})",
        "info_btn": "ℹ️ Official Info",
        "change_lang": "🌐 Change Language",
        "about_lbl": "📖 About:",
        "limit": "🔒 <b>You used your 3 free searches!</b>\n\n🎁 Invite <b>20 friends</b> to unlock <b>1 month of unlimited free access</b>:\n\n🔗 Your link:\n<code>{link}</code>\n\n👥 Invited: <b>{refs}/20 friends</b>",
        "vip_unlocked": "🎉 <b>Congratulations!</b> You invited 20 friends and unlocked <b>1 month VIP</b>!",
        "new_ref": "👤 A new friend joined via your link! Total: <b>{refs}/20</b>"
    },
    "uz": {
        "name": "🇺🇿 O'zbekcha", "ai_lang": "Uzbek", "tmdb": "ru-RU",
        "ready": "✅ O'zbek tili tanlandi!\n\n🎬 Video havolasini (TikTok, Instagram, YouTube), videoni yoki <b>kino / serial nomini</b> yozing!",
        "wait": "⚡️ Qidiruv va tahlil...",
        "choose_movie": "🎬 <b>Topilgan filmlar va qismlar:</b>\nBirini tanlang:",
        "choose_dub": "🎧 <b>Dublyaj (tarjima) tilini tanlang:</b>",
        "dub_selected": "🎧 Tomosha tili: <b>{dub}</b>",
        "parts_btn": "🎞 Boshqa qismlar / Fasllar",
        "parts_title": "🎞 <b>Tegishli qismlar va fasllar:</b>",
        "not_found": "❌ Kechirasiz, aniq film topilmadi. Boshqa nom yoki parcha yuboring!",
        "play": "▶️ Kinoni ko'rish ({dub})",
        "info_btn": "ℹ️ Batafsil",
        "change_lang": "🌐 Tilni o'zgartirish",
        "about_lbl": "📖 Kino haqida:",
        "limit": "🔒 <b>3 ta bepul qidiruv tugadi!</b>\n\n🎁 <b>1 oy bepul va cheksiz</b> foydalanish uchun <b>20 ta do'stingizni</b> taklif qiling:\n\n🔗 Havolangiz:\n<code>{link}</code>\n\n👥 Taklif qilinganlar: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Tabriklaymiz!</b> 20 ta do'st taklif qildingiz va <b>1 oylik VIP</b> oldingiz!",
        "new_ref": "👤 Havolangiz orqali yangi do'st qo'shildi! Jami: <b>{refs}/20</b>"
    },
    "fa": {
        "name": "🇮🇷 فارسی", "ai_lang": "Persian", "tmdb": "fa-IR",
        "ready": "✅ زبان فارسی انتخاب شد!\n\n🎬 لینک ویدیو (تیک‌تاک، اینستاگرام، یوتیوب)، ویدیو یا <b>نام فیلم / سریال</b> را بفرستید!",
        "wait": "⚡️ جستجو و تحلیل...",
        "choose_movie": "🎬 <b>فیلم‌ها و قسمت‌های یافت‌شده:</b>\nیکی را انتخاب کنید:",
        "choose_dub": "🎧 <b>زبان دوبله را انتخاب کنید:</b>",
        "dub_selected": "🎧 زبان تماشا: <b>{dub}</b>",
        "parts_btn": "🎞 قسمت‌های دیگر / فصل‌ها",
        "parts_title": "🎞 <b>قسمت‌ها و فصل‌های مرتبط:</b>",
        "not_found": "❌ متأسفم، فیلم دقیقی پیدا نشد. لطفاً نام یا بخش دیگری بفرستید!",
        "play": "▶️ تماشای فیلم ({dub})",
        "info_btn": "ℹ️ اطلاعات بیشتر",
        "change_lang": "🌐 تغییر زبان",
        "about_lbl": "📖 درباره فیلم:",
        "limit": "🔒 <b>۳ جستجوی رایگان شما تمام شد!</b>\n\n🎁 برای <b>۱ ماه استفاده رایگان و نامحدود</b>، <b>۲۰ دوست</b> خود را دعوت کنید:\n\n🔗 لینک شما:\n<code>{link}</code>\n\n👥 دعوت‌شده‌ها: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>تبریک!</b> ۲۰ دوست دعوت کردید و <b>۱ ماه اشتراک VIP</b> گرفتید!",
        "new_ref": "👤 یک دوست جدید با لینک شما عضو شد! مجموع: <b>{refs}/20</b>"
    },
    "tr": {
        "name": "🇹🇷 Türkçe", "ai_lang": "Turkish", "tmdb": "tr-TR",
        "ready": "✅ Türkçe seçildi!\n\n🎬 Video bağlantısı (TikTok, Instagram, YouTube), video veya <b>film / dizi adını</b> yazın!",
        "wait": "⚡️ Arama ve analiz...",
        "choose_movie": "🎬 <b>Bulunan filmler ve bölümler:</b>\nBirini seçin:",
        "choose_dub": "🎧 <b>Dublaj dilini seçin:</b>",
        "dub_selected": "🎧 İzleme dili: <b>{dub}</b>",
        "parts_btn": "🎞 Diğer Bölümler / Sezonlar",
        "parts_title": "🎞 <b>İlgili Bölümler ve Sezonlar:</b>",
        "not_found": "❌ Üzgünüm, tam eşleşme bulunamadı. Başka bir kesit veya isim deneyin!",
        "play": "▶️ Filmi İzle ({dub})",
        "info_btn": "ℹ️ Detaylar",
        "change_lang": "🌐 Dili Değiştir",
        "about_lbl": "📖 Film Hakkında:",
        "limit": "🔒 <b>3 ücretsiz arama hakkınız doldu!</b>\n\n🎁 <b>1 ay ücretsiz ve sınırsız</b> kullanım için <b>20 arkadaşınızı</b> davet edin:\n\n🔗 Bağlantınız:\n<code>{link}</code>\n\n👥 Davet edilen: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Tebrikler!</b> 20 arkadaş davet ettiniz ve <b>1 aylık VIP</b> kazandınız!",
        "new_ref": "👤 Bağlantınızla yeni bir arkadaş katıldı! Toplam: <b>{refs}/20</b>"
    },
    "ar": {
        "name": "🇸🇦 العربية", "ai_lang": "Arabic", "tmdb": "ar-SA",
        "ready": "✅ تم اختيار العربية!\n\n🎬 أرسل رابط فيديو (تيك توك، إنستغرام، يوتيوب) أو الفيديو أو اكتب <b>اسم الفيلم / المسلسل</b>!",
        "wait": "⚡️ جاري البحث والتحليل...",
        "choose_movie": "🎬 <b>الأفلام والأجزاء التي تم العثور عليها:</b>\nاختر واحداً:",
        "choose_dub": "🎧 <b>اختر لغة الدبلجة:</b>",
        "dub_selected": "🎧 لغة المشاهدة: <b>{dub}</b>",
        "parts_btn": "🎞 أجزاء / مواسم أخرى",
        "parts_title": "🎞 <b>الأجزاء والمواسم ذات الصلة:</b>",
        "not_found": "❌ عذراً، لم يتم العثور على الفيلم بدقة. جرب اسماً أو مقطعاً آخر!",
        "play": "▶️ مشاهدة الفيلم ({dub})",
        "info_btn": "ℹ️ التفاصيل",
        "change_lang": "🌐 تغيير اللغة",
        "about_lbl": "📖 حول الفيلم:",
        "limit": "🔒 <b>انتهت محاولات البحث الـ 3 المجانية!</b>\n\n🎁 للحصول على <b>شهر مجاني بلا حدود</b>، ادعُ <b>20 صديقاً</b>:\n\n🔗 رابطك:\n<code>{link}</code>\n\n👥 المدعوون: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>تهانينا!</b> دعوت 20 صديقاً وحصلت على <b>اشتراك VIP لشهر</b>!",
        "new_ref": "👤 انضم صديق جديد عبر رابطك! المجموع: <b>{refs}/20</b>"
    },
    "es": {
        "name": "🇪🇸 Español", "ai_lang": "Spanish", "tmdb": "es-ES",
        "ready": "✅ ¡Español seleccionado!\n\n🎬 ¡Envía un enlace (TikTok, Instagram, YouTube), un video o escribe el <b>nombre de la película / serie</b>!",
        "wait": "⚡️ Buscando y analizando...",
        "choose_movie": "🎬 <b>Películas y partes encontradas:</b>\nElige una:",
        "choose_dub": "🎧 <b>Elige el idioma de doblaje:</b>",
        "dub_selected": "🎧 Idioma seleccionado: <b>{dub}</b>",
        "parts_btn": "🎞 Otras partes / Temporadas",
        "parts_title": "🎞 <b>Partes y temporadas relacionadas:</b>",
        "not_found": "❌ Lo siento, no encontré coincidencia exacta. ¡Prueba otro clip o título!",
        "play": "▶️ Ver Película ({dub})",
        "info_btn": "ℹ️ Más info",
        "change_lang": "🌐 Cambiar idioma",
        "about_lbl": "📖 Acerca de:",
        "limit": "🔒 <b>¡Usaste tus 3 búsquedas gratis!</b>\n\n🎁 Invita a <b>20 amigos</b> para obtener <b>1 mes gratis e ilimitado</b>:\n\n🔗 Tu enlace:\n<code>{link}</code>\n\n👥 Invitados: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>¡Felicidades!</b> Invitaste a 20 amigos y ganaste <b>1 mes VIP</b>!",
        "new_ref": "👤 ¡Un nuevo amigo se unió con tu enlace! Total: <b>{refs}/20</b>"
    },
    "hi": {
        "name": "🇮🇳 हिन्दी", "ai_lang": "Hindi", "tmdb": "hi-IN",
        "ready": "✅ हिन्दी चुनी गई!\n\n🎬 वीडियो लिंक (TikTok, Instagram, YouTube), वीडियो या <b>फिल्म / सीरीज का नाम</b> लिखें!",
        "wait": "⚡️ खोज और विश्लेषण...",
        "choose_movie": "🎬 <b>मिली हुई फिल्में और भाग:</b>\nएक चुनें:",
        "choose_dub": "🎧 <b>डबिंग भाषा चुनें:</b>",
        "dub_selected": "🎧 देखने की भाषा: <b>{dub}</b>",
        "parts_btn": "🎞 अन्य भाग / सीज़न",
        "parts_title": "🎞 <b>संबंधित भाग और सीज़न:</b>",
        "not_found": "❌ क्षमा करें, सटीक फिल्म नहीं मिली। कृपया दूसरा नाम या क्लिप भेजें!",
        "play": "▶️ फिल्म देखें ({dub})",
        "info_btn": "ℹ️ पूरी जानकारी",
        "change_lang": "🌐 भाषा बदलें",
        "about_lbl": "📖 फिल्म के बारे में:",
        "limit": "🔒 <b>आपकी 3 मुफ्त खोजें पूरी हो गईं!</b>\n\n🎁 <b>1 महीने मुफ्त और असीमित</b> उपयोग के लिए <b>20 दोस्तों</b> को आमंत्रित करें:\n\n🔗 आपका लिंक:\n<code>{link}</code>\n\n👥 आमंत्रित: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>बधाई हो!</b> आपने 20 दोस्तों को आमंत्रित किया और <b>1 महीने का VIP</b> जीता!",
        "new_ref": "👤 आपके लिंक से एक नया दोस्त जुड़ा! कुल: <b>{refs}/20</b>"
    },
    "de": {
        "name": "🇩🇪 Deutsch", "ai_lang": "German", "tmdb": "de-DE",
        "ready": "✅ Deutsch ausgewählt!\n\n🎬 Sende einen Videolink (TikTok, Instagram, YouTube), ein Video oder einen <b>Film- / Serientitel</b>!",
        "wait": "⚡️ Suche & Analyse...",
        "choose_movie": "🎬 <b>Gefundene Filme & Teile:</b>\nWähle einen aus:",
        "choose_dub": "🎧 <b>Synchronisationssprache wählen:</b>",
        "dub_selected": "🎧 Gewählte Sprache: <b>{dub}</b>",
        "parts_btn": "🎞 Weitere Teile / Staffeln",
        "parts_title": "🎞 <b>Zugehörige Teile & Staffeln:</b>",
        "not_found": "❌ Leider kein genauer Treffer. Bitte versuche einen anderen Titel oder Clip!",
        "play": "▶️ Film ansehen ({dub})",
        "info_btn": "ℹ️ Mehr Infos",
        "change_lang": "🌐 Sprache ändern",
        "about_lbl": "📖 Handlung:",
        "limit": "🔒 <b>Du hast deine 3 kostenlosen Suchen verbraucht!</b>\n\n🎁 Lade <b>20 Freunde</b> ein für <b>1 Monat kostenlos und unbegrenzt</b>:\n\n🔗 Dein Link:\n<code>{link}</code>\n\n👥 Eingeladen: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Glückwunsch!</b> Du hast 20 Freunde eingeladen und <b>1 Monat VIP</b> freigeschaltet!",
        "new_ref": "👤 Ein neuer Freund ist über deinen Link beigetreten! Gesamt: <b>{refs}/20</b>"
    }
}

DUB_LANGS = {
    "tg": {"label": "🇹🇯 Тоҷикӣ", "query": "бо забони тоҷикӣ тарҷумаи тоҷикӣ"},
    "ru": {"label": "🇷🇺 Русский", "query": "на русском языке полный фильм"},
    "en": {"label": "🇺🇸 English", "query": "full movie english"},
    "uz": {"label": "🇺🇿 O'zbekcha", "query": "o'zbek tilida tarjima kino"},
    "fa": {"label": "🇮🇷 فارسی", "query": "دوبله فارسی فیلم کامل"},
    "tr": {"label": "🇹🇷 Türkçe", "query": "türkçe dublaj full izle"}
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
    cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    is_new_user = cursor.fetchone() is None
    user = get_user(user_id)

    if is_new_user and command.args and command.args.isdigit():
        inviter_id = int(command.args)
        if inviter_id != user_id:
            cursor.execute("UPDATE users SET invited_by = ? WHERE user_id = ?", (inviter_id, user_id))
            cursor.execute("UPDATE users SET referrals = referrals + 1 WHERE user_id = ?", (inviter_id,))
            conn.commit()
            inviter = get_user(inviter_id)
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
            except Exception:
                pass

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

@dp.callback_query(F.data == "open_langs")
async def open_langs_cb(callback: types.CallbackQuery):
    await callback.message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык / Choose your language:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("lang_"))
async def set_language(callback: types.CallbackQuery):
    lang_code = callback.data.split("_")[1]
    user_id = callback.from_user.id
    get_user(user_id)
    cursor.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang_code, user_id))
    conn.commit()
    await callback.message.edit_text(LANGUAGES[lang_code]["ready"], parse_mode="HTML")

def download_video_from_url(url: str, output_path: str) -> bool:
    try:
        resp = requests.head(url, allow_redirects=True, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        url = resp.url
    except Exception:
        pass

    ydl_opts = {
        'format': 'best[filesize<35M]/best',
        'outtmpl': output_path,
        'quiet': True,
        'no_warnings': True,
        'http_headers': {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
            'Referer': 'https://www.tiktok.com/'
        }
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        return os.path.exists(output_path)
    except Exception as e:
        logging.error(f"Download error: {e}")
        return False

def analyze_fast_frames(video_path: str) -> list:
    frames = []
    for idx, sec in enumerate(["00:00:02", "00:00:06", "00:00:11"]):
        img_path = f"{video_path}_f{idx}.jpg"
        subprocess.run([
            "ffmpeg", "-y", "-ss", sec, "-i", video_path,
            "-vframes", "1", "-q:v", "4", "-vf", "scale=640:-1", img_path
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(img_path):
            frames.append(img_path)

    if not frames:
        return []

    try:
        contents = []
        for f_path in frames:
            with open(f_path, "rb") as f:
                contents.append(genai_types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))

        prompt = (
            "Look at these frames from a movie or TV series clip (ignore social media text overlays, focus on actors and scene). "
            "Identify the exact official English title and release year. "
            "STRICT RULE: Never guess! If NOT 90%+ certain, return []. "
            "Return ONLY a JSON list with 1 object: [{\"title\": \"Official English Title\", \"year\": \"2014\"}]"
        )
        contents.append(prompt)

        response = ai_client.models.generate_content(
            model='gemini-2.5-flash',
            contents=contents
        )
        raw = response.text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(raw)
    except Exception as e:
        logging.error(f"Gemini video error: {e}")
        return []
    finally:
        for f_path in frames:
            if os.path.exists(f_path):
                os.remove(f_path)

def resolve_text_to_movies(user_query: str) -> list:
    try:
        prompt = (
            f"The user searched for a movie, TV series, part/sequel, or keyword: '{user_query}'. "
            "Understand their request in ANY language (Tajik, Russian, Persian, Turkish, Uzbek, English, etc.). "
            "If they asked for a specific part (e.g., Part 2, қисми 2) or a broad topic (e.g., dinosaurs, Turkish drama, Iranian cinema), "
            "return up to 6 most relevant, real, famous official movies or TV series matching their query. "
            "Return ONLY a JSON list of objects with official English titles and release years: "
            "[{\"title\": \"Jurassic Park\", \"year\": \"1993\"}, {\"title\": \"Jurassic World\", \"year\": \"2015\"}]. "
            "If completely nonsensical, return []."
        )
        response = ai_client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt
        )
        raw = response.text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(raw)
    except Exception as e:
        logging.error(f"Gemini text resolve error: {e}")
        return [{"title": user_query, "year": ""}]

def translate_movie_card(orig_title: str, year: str, overview_en: str, target_lang_name: str) -> dict:
    try:
        prompt = (
            f"Translate and adapt this movie information into natural, fluent {target_lang_name}:\n"
            f"Movie: {orig_title} ({year})\n"
            f"Plot: {overview_en}\n\n"
            f"Return ONLY a JSON object with 3 keys:\n"
            f"1. 'title': Translated movie title in {target_lang_name}\n"
            f"2. 'summary': Short engaging plot summary (2-3 sentences) in {target_lang_name}\n"
            f"3. 'recommend': 1 persuasive sentence recommending why to watch it in {target_lang_name}"
        )
        response = ai_client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt
        )
        raw = response.text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(raw)
    except Exception:
        return {
            "title": orig_title,
            "summary": overview_en or "...",
            "recommend": ""
        }

def search_tmdb_single(title: str, year: str = ""):
    url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&query={requests.utils.quote(title)}&language=en-US"
    res = requests.get(url).json()
    results = res.get("results", [])

    for item in results:
        if item.get("media_type") in ["movie", "tv"] and item.get("poster_path"):
            release = item.get("release_date") or item.get("first_air_date") or ""
            if year and release and not release.startswith(str(year)):
                continue
            return item
    for item in results:
        if item.get("media_type") in ["movie", "tv"] and item.get("poster_path"):
            return item
    return None

def get_tmdb_by_id(media_type: str, tmdb_id: int):
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}?api_key={TMDB_API_KEY}&language=en-US"
    return requests.get(url).json()

def get_youtube_watch_url(orig_title: str, year: str, dub_query: str) -> str:
    search_q = f"{orig_title} {year} {dub_query}".strip()
    if YOUTUBE_API_KEY:
        try:
            yt_url = (
                f"https://www.googleapis.com/youtube/v3/search?part=snippet&type=video"
                f"&maxResults=1&q={requests.utils.quote(search_q)}&key={YOUTUBE_API_KEY}"
            )
            data = requests.get(yt_url, timeout=5).json()
            items = data.get("items", [])
            if items:
                vid_id = items[0]["id"]["videoId"]
                return f"https://www.youtube.com/watch?v={vid_id}"
        except Exception as e:
            logging.error(f"YouTube API error: {e}")
    return f"https://www.youtube.com/results?search_query={requests.utils.quote(search_q)}"

async def send_movie_card(chat_id: int, info: dict, lang_code: str, selected_dub: str = None):
    lang_data = LANGUAGES[lang_code]
    orig_title = info.get("original_title") or info.get("original_name") or info.get("title") or info.get("name")
    year = (info.get("release_date") or info.get("first_air_date") or "")[:4]
    rating = round(info.get("vote_average", 0), 1)
    overview_en = info.get("overview") or ""
    media_type = info.get("media_type") or ("tv" if "first_air_date" in info else "movie")
    tmdb_id = info.get("id")

    localized = await asyncio.to_thread(translate_movie_card, orig_title, year, overview_en[:320], lang_data["ai_lang"])
    title_local = localized.get("title", orig_title)
    summary_local = localized.get("summary", overview_en[:320])
    recommend_local = localized.get("recommend", "")

    poster_url = f"https://image.tmdb.org/t/p/w500{info.get('poster_path')}"
    bot_username = (await bot.get_me()).username

    caption = (
        f"🎬 <b>{title_local}</b> ({orig_title}, {year})\n"
        f"⭐️ <b>IMDb / TMDB:</b> {rating}/10\n\n"
        f"<b>{lang_data['about_lbl']}</b>\n{summary_local}\n\n"
        f"💡 <i>{recommend_local}</i>\n\n"
    )

    kb_rows = []
    if selected_dub and selected_dub in DUB_LANGS:
        dub_info = DUB_LANGS[selected_dub]
        caption += f"{lang_data['dub_selected'].format(dub=dub_info['label'])}\n\n"
        watch_url = await asyncio.to_thread(get_youtube_watch_url, orig_title, year, dub_info["query"])
        kb_rows.append([InlineKeyboardButton(text=lang_data["play"].format(dub=dub_info["label"]), url=watch_url)])
    else:
        caption += f"{lang_data['choose_dub']}\n\n"

    caption += f"🤖 <i>via @{bot_username}</i>"

    dub_row_1 = [
        InlineKeyboardButton(text="🇹🇯 Тоҷикӣ", callback_data=f"dub_{media_type}_{tmdb_id}_tg"),
        InlineKeyboardButton(text="🇷🇺 Русский", callback_data=f"dub_{media_type}_{tmdb_id}_ru"),
        InlineKeyboardButton(text="🇺🇸 English", callback_data=f"dub_{media_type}_{tmdb_id}_en")
    ]
    dub_row_2 = [
        InlineKeyboardButton(text="🇺🇿 O'zbek", callback_data=f"dub_{media_type}_{tmdb_id}_uz"),
        InlineKeyboardButton(text="🇮🇷 فارسی", callback_data=f"dub_{media_type}_{tmdb_id}_fa"),
        InlineKeyboardButton(text="🇹🇷 Türkçe", callback_data=f"dub_{media_type}_{tmdb_id}_tr")
    ]
    kb_rows.append(dub_row_1)
    kb_rows.append(dub_row_2)

    tmdb_url = f"https://www.themoviedb.org/{media_type}/{tmdb_id}"
    kb_rows.append([
        InlineKeyboardButton(text=lang_data["parts_btn"], callback_data=f"parts_{media_type}_{tmdb_id}"),
        InlineKeyboardButton(text=lang_data["info_btn"], url=tmdb_url)
    ])
    kb_rows.append([InlineKeyboardButton(text=lang_data["change_lang"], callback_data="open_langs")])

    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows)
    await bot.send_photo(chat_id=chat_id, photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=kb)

@dp.callback_query(F.data.startswith("pick_"))
async def pick_movie_cb(callback: types.CallbackQuery):
    _, media_type, tmdb_id = callback.data.split("_")
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"

    await callback.answer("⏳")
    info = await asyncio.to_thread(get_tmdb_by_id, media_type, int(tmdb_id))
    if info and info.get("poster_path"):
        info["media_type"] = media_type
        await send_movie_card(callback.message.chat.id, info, lang_code)

@dp.callback_query(F.data.startswith("dub_"))
async def select_dub_cb(callback: types.CallbackQuery):
    _, media_type, tmdb_id, dub_code = callback.data.split("_")
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"

    await callback.answer("🎧")
    info = await asyncio.to_thread(get_tmdb_by_id, media_type, int(tmdb_id))
    if info and info.get("poster_path"):
        info["media_type"] = media_type
        await send_movie_card(callback.message.chat.id, info, lang_code, selected_dub=dub_code)

@dp.callback_query(F.data.startswith("parts_"))
async def show_parts_cb(callback: types.CallbackQuery):
    _, media_type, tmdb_id = callback.data.split("_")
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    await callback.answer("🎞")
    info = await asyncio.to_thread(get_tmdb_by_id, media_type, int(tmdb_id))
    orig_title = info.get("original_title") or info.get("original_name") or ""
    base_name = orig_title.split(":")[0].split("-")[0].strip()

    url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&query={requests.utils.quote(base_name)}&language={lang_data['tmdb']}"
    res = await asyncio.to_thread(lambda: requests.get(url).json())
    results = [r for r in res.get("results", []) if r.get("media_type") in ["movie", "tv"] and r.get("poster_path")][:8]

    if not results:
        await callback.message.answer(lang_data["not_found"])
        return

    buttons = []
    for item in results:
        m_type = item.get("media_type")
        m_id = item.get("id")
        t = item.get("title") or item.get("name") or item.get("original_title")
        y = (item.get("release_date") or item.get("first_air_date") or "")[:4]
        buttons.append([InlineKeyboardButton(text=f"🎬 {t} ({y})", callback_data=f"pick_{m_type}_{m_id}")])

    buttons.append([InlineKeyboardButton(text=lang_data["change_lang"], callback_data="open_langs")])
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    await callback.message.answer(lang_data["parts_title"], parse_mode="HTML", reply_markup=kb)

@dp.message(F.video | F.text)
async def handle_request(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    searches_used, referrals, vip_until = user[2], user[3], user[5]
    if searches_used >= 3 and vip_until <= int(time.time()):
        bot_info = await bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
        await message.answer(lang_data["limit"].format(link=ref_link, refs=referrals), parse_mode="HTML")
        return

    status_msg = await message.answer(lang_data["wait"])
    video_file = f"temp_{user_id}_{message.message_id}.mp4"

    try:
        candidates = []

        if message.video:
            file = await bot.get_file(message.video.file_id)
            await bot.download_file(file.file_path, video_file)
            candidates = await asyncio.to_thread(analyze_fast_frames, video_file)

        elif message.text and ("http://" in message.text or "https://" in message.text):
            url = [w for w in message.text.split() if w.startswith("http")][0]
            success = await asyncio.to_thread(download_video_from_url, url, video_file)
            if success:
                candidates = await asyncio.to_thread(analyze_fast_frames, video_file)

        elif message.text and not message.text.startswith("/"):
            candidates = await asyncio.to_thread(resolve_text_to_movies, message.text.strip())

        if not candidates:
            await status_msg.edit_text(lang_data["not_found"])
            return

        found_items = []
        seen_ids = set()
        for c in candidates:
            item = await asyncio.to_thread(search_tmdb_single, c.get("title", ""), c.get("year", ""))
            if item and item.get("id") not in seen_ids:
                seen_ids.add(item.get("id"))
                found_items.append(item)

        if not found_items:
            await status_msg.edit_text(lang_data["not_found"])
            return

        cursor.execute("UPDATE users SET searches_used = searches_used + 1 WHERE user_id = ?", (user_id,))
        conn.commit()

        await status_msg.delete()

        if len(found_items) == 1:
            await send_movie_card(message.chat.id, found_items[0], lang_code)
        else:
            buttons = []
            for item in found_items:
                m_type = item.get("media_type", "movie")
                m_id = item.get("id")
                t = item.get("title") or item.get("name") or item.get("original_title")
                y = (item.get("release_date") or item.get("first_air_date") or "")[:4]
                buttons.append([InlineKeyboardButton(text=f"🎬 {t} ({y})", callback_data=f"pick_{m_type}_{m_id}")])
            buttons.append([InlineKeyboardButton(text=lang_data["change_lang"], callback_data="open_langs")])
            kb = InlineKeyboardMarkup(inline_keyboard=buttons)
            await message.answer(lang_data["choose_movie"], parse_mode="HTML", reply_markup=kb)

    except Exception as e:
        logging.error(f"Error: {e}")
        await status_msg.edit_text(lang_data["not_found"])
    finally:
        if os.path.exists(video_file):
            os.remove(video_file)

async def health_check(request):
    return web.Response(text="Kinoyob Bot is running!")

async def main():
    await bot.set_my_commands([
        BotCommand(command="start", description="🚀 Оғоз / Старт / Start"),
        BotCommand(command="language", description="🌐 Иваз кардани забон / Сменить язык")
    ])

    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
