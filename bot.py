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

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
ai_client = genai.Client(api_key=GEMINI_API_KEY)

# Пойгоҳи додаҳо (SQLite)
conn = sqlite3.connect("kinoyob_pro_v2.db", check_same_thread=False)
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
    cursor.execute("SELECT user_id, lang, searches_used, referrals, invited_by, vip_until FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("INSERT INTO users (user_id) VALUES (?)", (user_id,))
        conn.commit()
        return (user_id, 'tg', 0, 0, None, 0)
    return row

# 10 Забони давлатӣ дар 2 сутун
LANGUAGES = {
    "tg": {
        "name": "🇹🇯 Тоҷикӣ", "full": "Tajik", "tmdb": "ru-RU",
        "ready": "✅ <b>Забони тоҷикӣ интихоб шуд!</b>\n\n🎬 Силкаи видео (TikTok, Instagram, YouTube), худи видео ё <b>номи кино / калимаи дилхоҳро</b> нависед!",
        "wait": "⚡️ Таҳлил ва ҷустуҷӯ...",
        "not_found": "❌ Бубахшед, ин киноро дақиқ наёфтам. Лутфан номи дигар ё порчаи равшантар фиристед!",
        "choose_movie": "🎬 <b>Филмҳои мувофиқ ба дархости шумо:</b>\nЯкеро интихоб кунед 👇",
        "choose_dub": "🎧 <b>Забони тамошоро интихоб кунед:</b>",
        "watch_btn": "▶️ Тамошои кино ({dub})",
        "change_lang": "🌐 Иваз кардани забон",
        "new_ref": "🎉 Як дӯсти нав бо силкаи шумо ворид шуд! Шумора: <b>{refs}/20</b>",
        "limit": "🔒 <b>Шумо 3 ҷустуҷӯи ройгони худро истифода бурдед!</b>\n\n🎁 Барои <b>1 моҳ истифодаи бемаҳдуд ва ройгон</b>, <b>20 дӯсти худро</b> даъват кунед:\n\n🔗 Силкаи шумо:\n<code>{link}</code>\n\n👥 Даъватшудагон: <b>{refs}/20 нафар</b>",
        "vip_unlocked": "🎉 <b>Табрик!</b> Шумо 20 дӯстатонро даъват кардед ва <b>1 моҳ VIP-и ройгон</b> гирифтед!"
    },
    "ru": {
        "name": "🇷🇺 Русский", "full": "Russian", "tmdb": "ru-RU",
        "ready": "✅ <b>Выбран русский язык!</b>\n\n🎬 Отправьте ссылку (TikTok, Instagram, YouTube), видео или напишите <b>название / жанр фильма</b>!",
        "wait": "⚡️ Анализ и поиск...",
        "not_found": "❌ Извините, точный фильм не найден. Попробуйте другое название или отрывок!",
        "choose_movie": "🎬 <b>Подходящие фильмы по вашему запросу:</b>\nВыберите нужный 👇",
        "choose_dub": "🎧 <b>Выберите язык озвучки для просмотра:</b>",
        "watch_btn": "▶️ Смотреть фильм ({dub})",
        "change_lang": "🌐 Сменить язык",
        "new_ref": "🎉 Новый друг перешел по вашей ссылке! Всего: <b>{refs}/20</b>",
        "limit": "🔒 <b>Вы использовали 3 бесплатных поиска!</b>\n\n🎁 Чтобы получить <b>1 месяц безлимита бесплатно</b>, пригласите <b>20 друзей</b>:\n\n🔗 Ваша ссылка:\n<code>{link}</code>\n\n👥 Приглашено: <b>{refs}/20 чел.</b>",
        "vip_unlocked": "🎉 <b>Поздравляем!</b> Вы пригласили 20 друзей и получили <b>1 месяц VIP</b>!"
    },
    "en": {
        "name": "🇺🇸 English", "full": "English", "tmdb": "en-US",
        "ready": "✅ <b>English selected!</b>\n\n🎬 Send a video link (TikTok, Instagram, YouTube), video file, or type a <b>movie title / keyword</b>!",
        "wait": "⚡️ Analyzing & searching...",
        "not_found": "❌ Sorry, no exact match found. Please try another clip or keyword!",
        "choose_movie": "🎬 <b>Best matching movies for your search:</b>\nSelect one below 👇",
        "choose_dub": "🎧 <b>Choose audio language to watch:</b>",
        "watch_btn": "▶️ Watch Movie ({dub})",
        "change_lang": "🌐 Change Language",
        "new_ref": "🎉 A new friend joined via your link! Progress: <b>{refs}/20</b>",
        "limit": "🔒 <b>You used your 3 free searches!</b>\n\n🎁 Invite <b>20 friends</b> to unlock <b>1 month of unlimited access</b>:\n\n🔗 Your link:\n<code>{link}</code>\n\n👥 Invited: <b>{refs}/20 friends</b>",
        "vip_unlocked": "🎉 <b>Congratulations!</b> You invited 20 friends and unlocked <b>1 month VIP</b>!"
    },
    "uz": {
        "name": "🇺🇿 O'zbekcha", "full": "Uzbek", "tmdb": "ru-RU",
        "ready": "✅ <b>O'zbek tili tanlandi!</b>\n\n🎬 Video havolasini (TikTok, Instagram, YouTube), video yoki <b>kino nomi / so'z</b> yozing!",
        "wait": "⚡️ Tahlil va qidiruv...",
        "not_found": "❌ Kechirasiz, aniq film topilmadi. Boshqa nom yoki parcha yuboring!",
        "choose_movie": "🎬 <b>So'rovingizga mos eng yaxshi filmlar:</b>\nBirini tanlang 👇",
        "choose_dub": "🎧 <b>Tomosha qilish tilini tanlang:</b>",
        "watch_btn": "▶️ Kinoni tomosha qilish ({dub})",
        "change_lang": "🌐 Tilni o'zgartirish",
        "new_ref": "🎉 Havolangiz orqali yangi do'st qo'shildi! Jami: <b>{refs}/20</b>",
        "limit": "🔒 <b>3 ta bepul qidiruv tugadi!</b>\n\n🎁 <b>1 oy bepul va cheksiz</b> foydalanish uchun <b>20 ta do'stingizni</b> taklif qiling:\n\n🔗 Havolangiz:\n<code>{link}</code>\n\n👥 Taklif qilinganlar: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Tabriklaymiz!</b> 20 ta do'st taklif qildingiz va <b>1 oylik VIP</b> oldingiz!"
    },
    "fa": {
        "name": "🇮🇷 فارسی", "full": "Persian", "tmdb": "fa-IR",
        "ready": "✅ <b>زبان فارسی انتخاب شد!</b>\n\n🎬 لینک ویدیو (تیک‌تاک، اینستاگرام، یوتیوب)، ویدیو یا <b>نام فیلم</b> را بفرستید!",
        "wait": "⚡️ تحلیل و جستجو...",
        "not_found": "❌ متأسفم، فیلم دقیقی پیدا نشد. لطفاً نام یا بخش دیگری بفرستید!",
        "choose_movie": "🎬 <b>بهترین فیلم‌های مرتبط با جستجوی شما:</b>\nیکی را انتخاب کنید 👇",
        "choose_dub": "🎧 <b>زبان تماشا را انتخاب کنید:</b>",
        "watch_btn": "▶️ تماشای فیلم ({dub})",
        "change_lang": "🌐 تغییر زبان",
        "new_ref": "🎉 یک دوست جدید با لینک شما وارد شد! مجموع: <b>{refs}/20</b>",
        "limit": "🔒 <b>۳ جستجوی رایگان شما تمام شد!</b>\n\n🎁 برای <b>۱ ماه استفاده رایگان و نامحدود</b>، <b>۲۰ دوست</b> خود را دعوت کنید:\n\n🔗 لینک شما:\n<code>{link}</code>\n\n👥 دعوت‌شده‌ها: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>تبریک!</b> ۲۰ دوست دعوت کردید و <b>۱ ماه اشتراک VIP</b> گرفتید!"
    },
    "tr": {
        "name": "🇹🇷 Türkçe", "full": "Turkish", "tmdb": "tr-TR",
        "ready": "✅ <b>Türkçe seçildi!</b>\n\n🎬 Video bağlantısı (TikTok, Instagram, YouTube), video veya <b>film adı</b> gönderin!",
        "wait": "⚡️ Analiz ve arama...",
        "not_found": "❌ Üzgünüm, tam eşleşme bulunamadı. Başka bir kesit veya kelime deneyin!",
        "choose_movie": "🎬 <b>Aramanıza uygun en iyi filmler:</b>\nBirini seçin 👇",
        "choose_dub": "🎧 <b>İzleme dilini seçin:</b>",
        "watch_btn": "▶️ Filmi İzle ({dub})",
        "change_lang": "🌐 Dili Değiştir",
        "new_ref": "🎉 Bağlantınızla yeni bir arkadaş katıldı! Toplam: <b>{refs}/20</b>",
        "limit": "🔒 <b>3 ücretsiz arama hakkınız doldu!</b>\n\n🎁 <b>1 ay ücretsiz ve sınırsız</b> kullanım için <b>20 arkadaşınızı</b> davet edin:\n\n🔗 Bağlantınız:\n<code>{link}</code>\n\n👥 Davet edilen: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Tebrikler!</b> 20 arkadaş davet ettiniz ve <b>1 aylık VIP</b> kazandınız!"
    },
    "ar": {
        "name": "🇸🇦 العربية", "full": "Arabic", "tmdb": "ar-SA",
        "ready": "✅ <b>تم اختيار العربية!</b>\n\n🎬 أرسل رابط فيديو (تيك توك، إنستغرام، يوتيوب) أو فيديو أو اكتب <b>اسم الفيلم</b>!",
        "wait": "⚡️ تحليل وبحث...",
        "not_found": "❌ عذراً، لم يتم العثور على الفيلم بدقة. جرب اسماً أو مقطعاً آخر!",
        "choose_movie": "🎬 <b>أفضل الأفلام المطابقة لبحثك:</b>\nاختر واحداً 👇",
        "choose_dub": "🎧 <b>اختر لغة المشاهدة:</b>",
        "watch_btn": "▶️ مشاهدة الفيلم ({dub})",
        "change_lang": "🌐 تغيير اللغة",
        "new_ref": "🎉 انضم صديق جديد عبر رابطك! المجموع: <b>{refs}/20</b>",
        "limit": "🔒 <b>انتهت محاولات البحث الـ 3 المجانية!</b>\n\n🎁 للحصول على <b>شهر مجاني بلا حدود</b>، ادعُ <b>20 صديقاً</b>:\n\n🔗 رابطك:\n<code>{link}</code>\n\n👥 المدعوون: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>تهانينا!</b> دعوت 20 صديقاً وحصلت على <b>اشتراك VIP لشهر</b>!"
    },
    "es": {
        "name": "🇪🇸 Español", "full": "Spanish", "tmdb": "es-ES",
        "ready": "✅ <b>¡Español seleccionado!</b>\n\n🎬 ¡Envía un enlace (TikTok, Instagram, YouTube), un video o escribe el <b>nombre de la película</b>!",
        "wait": "⚡️ Analizando y buscando...",
        "not_found": "❌ Lo siento, no encontré coincidencia exacta. ¡Prueba otro clip o palabra!",
        "choose_movie": "🎬 <b>Mejores películas para tu búsqueda:</b>\nElige una 👇",
        "choose_dub": "🎧 <b>Elige el idioma para ver:</b>",
        "watch_btn": "▶️ Ver Película ({dub})",
        "change_lang": "🌐 Cambiar idioma",
        "new_ref": "🎉 ¡Un nuevo amigo se unió con tu enlace! Total: <b>{refs}/20</b>",
        "limit": "🔒 <b>¡Usaste tus 3 búsquedas gratis!</b>\n\n🎁 Invita a <b>20 amigos</b> para obtener <b>1 mes gratis e ilimitado</b>:\n\n🔗 Tu enlace:\n<code>{link}</code>\n\n👥 Invitados: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>¡Felicidades!</b> Invitaste a 20 amigos y ganaste <b>1 mes VIP</b>!"
    },
    "hi": {
        "name": "🇮🇳 हिन्दी", "full": "Hindi", "tmdb": "hi-IN",
        "ready": "✅ <b>हिन्दी चुनी गई!</b>\n\n🎬 वीडियो लिंक (TikTok, Instagram, YouTube), वीडियो या <b>फिल्म का नाम</b> लिखें!",
        "wait": "⚡️ विश्लेषण और खोज...",
        "not_found": "❌ क्षमा करें, सटीक फिल्म नहीं मिली। कृपया दूसरा नाम या क्लिप भेजें!",
        "choose_movie": "🎬 <b>आपकी खोज के लिए सर्वश्रेष्ठ फिल्में:</b>\nएक चुनें 👇",
        "choose_dub": "🎧 <b>देखने के लिए भाषा चुनें:</b>",
        "watch_btn": "▶️ फिल्म देखें ({dub})",
        "change_lang": "🌐 भाषा बदलें",
        "new_ref": "🎉 आपके लिंक से एक नया मित्र जुड़ा! कुल: <b>{refs}/20</b>",
        "limit": "🔒 <b>आपकी 3 मुफ्त खोजें पूरी हो गईं!</b>\n\n🎁 <b>1 महीने मुफ्त और असीमित</b> उपयोग के लिए <b>20 दोस्तों</b> को आमंत्रित करें:\n\n🔗 आपका लिंक:\n<code>{link}</code>\n\n👥 आमंत्रित: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>बधाई हो!</b> आपने 20 दोस्तों को आमंत्रित किया और <b>1 महीने का VIP</b> जीता!"
    },
    "de": {
        "name": "🇩🇪 Deutsch", "full": "German", "tmdb": "de-DE",
        "ready": "✅ <b>Deutsch ausgewählt!</b>\n\n🎬 Sende einen Videolink (TikTok, Instagram, YouTube), ein Video oder einen <b>Filmtitel</b>!",
        "wait": "⚡️ Analyse & Suche...",
        "not_found": "❌ Leider kein genauer Treffer. Bitte versuche einen anderen Titel oder Clip!",
        "choose_movie": "🎬 <b>Beste Treffer für deine Suche:</b>\nWähle einen Film 👇",
        "choose_dub": "🎧 <b>Wähle die Sprache zum Anschauen:</b>",
        "watch_btn": "▶️ Film ansehen ({dub})",
        "change_lang": "🌐 Sprache ändern",
        "new_ref": "🎉 Ein neuer Freund ist über deinen Link beigetreten! Gesamt: <b>{refs}/20</b>",
        "limit": "🔒 <b>Du hast deine 3 kostenlosen Suchen verbraucht!</b>\n\n🎁 Lade <b>20 Freunde</b> ein für <b>1 Monat kostenlos und unbegrenzt</b>:\n\n🔗 Dein Link:\n<code>{link}</code>\n\n👥 Eingeladen: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Glückwunsch!</b> Du hast 20 Freunde eingeladen und <b>1 Monat VIP</b> freigeschaltet!"
    }
}

# Забонҳои дубляж барои тугмаҳои интихоб
DUB_OPTIONS = [
    ("🇹🇯 Тоҷикӣ", "таджикский перевод"),
    ("🇷🇺 Русский", "русский дубляж"),
    ("🇺🇸 English", "english original"),
    ("🇺🇿 O'zbekcha", "o'zbek tilida"),
    ("🇹🇷 Türkçe", "türkçe dublaj"),
    ("🇮🇷 فارسی", "دوبله فارسی")
]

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
            cursor.execute("SELECT user_id, lang, referrals, vip_until FROM users WHERE user_id = ?", (inviter_id,))
            inviter_row = cursor.fetchone()
            if inviter_row:
                new_refs = inviter_row + 1
                cursor.execute("UPDATE users SET invited_by = ? WHERE user_id = ?", (inviter_id, user_id))
                cursor.execute("UPDATE users SET referrals = ? WHERE user_id = ?", (new_refs, inviter_id))
                conn.commit()
                inv_lang = LANGUAGES.get(inviter_row, LANGUAGES["tg"])
                try:
                    if new_refs >= 20 and inviter_row < int(time.time()):
                        vip_expiry = int(time.time()) + (30 * 24 * 3600)
                        cursor.execute("UPDATE users SET vip_until = ? WHERE user_id = ?", (vip_expiry, inviter_id))
                        conn.commit()
                        await bot.send_message(inviter_id, inv_lang["vip_unlocked"], parse_mode="HTML")
                    else:
                        await bot.send_message(inviter_id, inv_lang["new_ref"].format(refs=new_refs), parse_mode="HTML")
                except:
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
async def cb_open_langs(callback: types.CallbackQuery):
    await callback.message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык / Choose your language:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("lang_"))
async def set_language(callback: types.CallbackQuery):
    lang_code = callback.data.split("_")
    user_id = callback.from_user.id
    get_user(user_id)
    cursor.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang_code, user_id))
    conn.commit()
    await callback.message.edit_text(LANGUAGES[lang_code]["ready"], parse_mode="HTML")

def download_video_from_url(url: str, output_path: str) -> bool:
    try:
        resp = requests.head(url, allow_redirects=True, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        url = resp.url
    except:
        pass

    ydl_opts = {
        'format': 'best[filesize<35M]/best',
        'outtmpl': output_path,
        'quiet': True,
        'no_warnings': True,
        'http_headers': {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36'
        }
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        return os.path.exists(output_path)
    except Exception as e:
        logging.error(f"Download error: {e}")
        return False

def analyze_fast_frames(video_path: str) -> str:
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
        return "NOT_FOUND"

    try:
        contents = []
        for f_path in frames:
            with open(f_path, "rb") as f:
                contents.append(genai_types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))

        prompt = (
            "Look at these frames from a movie or TV series clip (ignore social media text overlays, focus on actors and scene). "
            "Identify the exact official English title and release year (e.g., 'Inception 2010'). "
            "STRICT RULE: Never guess! If you are NOT 90%+ certain, reply ONLY with: NOT_FOUND. "
            "Otherwise reply ONLY with the exact English title and release year."
        )
        contents.append(prompt)
        response = ai_client.models.generate_content(model='gemini-2.5-flash', contents=contents)
        return response.text.strip()
    except Exception as e:
        logging.error(f"Gemini video error: {e}")
        return "NOT_FOUND"
    finally:
        for f_path in frames:
            if os.path.exists(f_path):
                os.remove(f_path)

def suggest_movies_by_text(user_query: str) -> list:
    """Агар корбар номи кино ё калима (масалан: динозавр, филми турки) нависад, то 5 беҳтаринашро меёбад"""
    try:
        prompt = (
            f"The user searched for: '{user_query}'. "
            "Provide up to 5 most famous and relevant movies or TV series matching this query (including Turkish, Iranian, Hollywood, Russian, or Bollywood if relevant). "
            "Return ONLY a JSON list of objects with keys 'title' (official English title) and 'year' (4-digit release year). "
            "Example: [{"title": "Jurassic Park", "year": "1993"}]. "
            "If the query is complete nonsense, return []."
        )
        response = ai_client.models.generate_content(model='gemini-2.5-flash', contents=prompt)
        raw = response.text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(raw)
    except Exception as e:
        logging.error(f"Gemini text search error: {e}")
        return [{"title": user_query, "year": ""}]

def translate_movie_card(orig_title: str, year: str, overview_en: str, target_lang_full: str) -> dict:
    """Ном, тавсифи кӯтоҳ ва тавсияро дақиқ ба забони интихобкардаи корбар мегардонад"""
    try:
        prompt = (
            f"Translate and adapt this movie info into natural {target_lang_full} language. "
            f"Movie: {orig_title} ({year}). Plot: {overview_en}. "
            "Return ONLY a JSON object with keys: "
            "'title' (translated movie title), "
            "'summary' (concise, engaging 2-3 sentence plot summary in target language), "
            "'recommend' (1 short sentence recommending why to watch it in target language)."
        )
        response = ai_client.models.generate_content(model='gemini-2.5-flash', contents=prompt)
        raw = response.text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(raw)
    except:
        return {
            "title": orig_title,
            "summary": overview_en[:280] if overview_en else "...",
            "recommend": "⭐"
        }

def search_tmdb_single(title: str, year: str = None):
    url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&query={requests.utils.quote(title)}&language=en-US"
    res = requests.get(url).json()
    for item in res.get("results", []):
        if item.get("media_type") in ["movie", "tv"] and item.get("poster_path"):
            rel = item.get("release_date") or item.get("first_air_date") or ""
            if year and rel and not rel.startswith(str(year)):
                continue
            return item
    # Агар бо сол наёфт, бе сол месанҷад
    for item in res.get("results", []):
        if item.get("media_type") in ["movie", "tv"] and item.get("poster_path"):
            return item
    return None

def get_tmdb_by_id(media_type: str, tmdb_id: int):
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}?api_key={TMDB_API_KEY}&language=en-US"
    return requests.get(url).json()

async def send_movie_card(chat_id: int, info: dict, lang_code: str, selected_dub: str = None):
    lang_data = LANGUAGES[lang_code]
    orig_title = info.get("original_title") or info.get("original_name") or info.get("title") or info.get("name")
    year = (info.get("release_date") or info.get("first_air_date") or "")[:4]
    rating = round(info.get("vote_average", 0), 1)
    overview_en = info.get("overview") or ""
    media_type = info.get("media_type", "movie")
    tmdb_id = info.get("id")

    # Тарҷумаи дақиқ ба забони интихобкардаи корбар (масалан Тоҷикӣ)
    localized = await asyncio.to_thread(translate_movie_card, orig_title, year, overview_en, lang_data["full"])

    title_local = localized.get("title", orig_title)
    summary_local = localized.get("summary", overview_en[:280])
    recommend_local = localized.get("recommend", "")

    poster_url = f"https://image.tmdb.org/t/p/w500{info.get('poster_path')}"
    bot_username = (await bot.get_me()).username

    caption = (
        f"🎬 <b>{title_local}</b> ({orig_title}, {year})
"
        f"⭐️ <b>IMDb / TMDB:</b> {rating}/10

"
        f"📖 {summary_local}

"
        f"💡 <i>{recommend_local}</i>

"
        f"{lang_data['choose_dub']}
"
        f"🤖 <i>via @{bot_username}</i>"
    )

    buttons = []
    # Агар корбар аллакай забони дубляжро интихоб карда бошад, тугмаи тамошои мустақимро мебарорад
    if selected_dub:
        dub_query = next((q for label, q in DUB_OPTIONS if label == selected_dub), selected_dub)
        watch_url = f"https://www.youtube.com/results?search_query={requests.utils.quote(f'{orig_title} {year} смотреть онлайн {dub_query}')}"
        buttons.append([InlineKeyboardButton(text=lang_data["watch_btn"].format(dub=selected_dub), url=watch_url)])

    # Тугмаҳои интихоби забони тарҷума (дар 2 сутуни зебо)
    dub_row = []
    for idx, (dub_label, _) in enumerate(DUB_OPTIONS):
        dub_row.append(InlineKeyboardButton(text=dub_label, callback_data=f"dub_{media_type}_{tmdb_id}_{idx}"))
        if len(dub_row) == 2:
            buttons.append(dub_row)
            dub_row = []
    if dub_row:
        buttons.append(dub_row)

    buttons.append([InlineKeyboardButton(text=lang_data["change_lang"], callback_data="open_langs")])
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)

    await bot.send_photo(chat_id=chat_id, photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=kb)

@dp.callback_query(F.data.startswith("pick_"))
async def cb_pick_movie(callback: types.CallbackQuery):
    # Вақте корбар аз рӯйхати киноҳои ҷилвашуда якеро интихоб мекунад
    _, media_type, tmdb_id = callback.data.split("_")
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user if user in LANGUAGES else "tg"

    await callback.answer("⏳")
    info = await asyncio.to_thread(get_tmdb_by_id, media_type, int(tmdb_id))
    info["media_type"] = media_type
    if info and info.get("poster_path"):
        await send_movie_card(callback.message.chat.id, info, lang_code)

@dp.callback_query(F.data.startswith("dub_"))
async def cb_select_dub(callback: types.CallbackQuery):
    # Вақте корбар забони тарҷумаи киноро интихоб мекунад
    _, media_type, tmdb_id, dub_idx = callback.data.split("_")
    dub_label, dub_query = DUB_OPTIONS[int(dub_idx)]
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user if user in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    info = await asyncio.to_thread(get_tmdb_by_id, media_type, int(tmdb_id))
    orig_title = info.get("original_title") or info.get("original_name") or ""
    year = (info.get("release_date") or info.get("first_air_date") or "")[:4]

    watch_url = f"https://www.youtube.com/results?search_query={requests.utils.quote(f'{orig_title} {year} {dub_query}')}"

    # Навсозии тугмаҳо бо силкаи омодаи тамошо бо ҳамон забон
    buttons = [[InlineKeyboardButton(text=lang_data["watch_btn"].format(dub=dub_label), url=watch_url)]]
    dub_row = []
    for idx, (label, _) in enumerate(DUB_OPTIONS):
        mark = f"✅ {label}" if idx == int(dub_idx) else label
        dub_row.append(InlineKeyboardButton(text=mark, callback_data=f"dub_{media_type}_{tmdb_id}_{idx}"))
        if len(dub_row) == 2:
            buttons.append(dub_row)
            dub_row = []
    buttons.append([InlineKeyboardButton(text=lang_data["change_lang"], callback_data="open_langs")])

    await callback.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer(f"✅ {dub_label}")

@dp.message(F.video | F.text)
async def handle_request(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    lang_code = user if user in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    searches_used, referrals, vip_until = user, user, user
    if searches_used >= 3 and vip_until <= int(time.time()):
        bot_info = await bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
        await message.answer(lang_data["limit"].format(link=ref_link, refs=referrals), parse_mode="HTML")
        return

    status_msg = await message.answer(lang_data["wait"])
    video_file = f"temp_{user_id}_{message.message_id}.mp4"

    try:
        # ҲОЛАТИ 1 ва 2: Видео ё Силка (TikTok, Instagram, YouTube)
        if message.video or (message.text and ("http://" in message.text or "https://" in message.text)):
            if message.video:
                file = await bot.get_file(message.video.file_id)
                await bot.download_file(file.file_path, video_file)
            else:
                url = [w for w in message.text.split() if w.startswith("http")]
                success = await asyncio.to_thread(download_video_from_url, url, video_file)
                if not success:
                    await status_msg.edit_text(lang_data["not_found"])
                    return

            movie_query = await asyncio.to_thread(analyze_fast_frames, video_file)
            if not movie_query or "NOT_FOUND" in movie_query:
                await status_msg.edit_text(lang_data["not_found"])
                return

            parts = movie_query.rsplit(" ", 1)
            title_en = parts if (len(parts) > 1 and parts.isdigit()) else movie_query
            year_en = parts if (len(parts) > 1 and parts.isdigit()) else None

            info = await asyncio.to_thread(search_tmdb_single, title_en, year_en)
            if not info:
                await status_msg.edit_text(lang_data["not_found"])
                return

            cursor.execute("UPDATE users SET searches_used = searches_used + 1 WHERE user_id = ?", (user_id,))
            conn.commit()
            await status_msg.delete()
            await send_movie_card(message.chat.id, info, lang_code)

        # ҲОЛАТИ 3: Навиштани номи кино ё калима (масалан: динозавр, филми турки)
        elif message.text and not message.text.startswith("/"):
            suggestions = await asyncio.to_thread(suggest_movies_by_text, message.text.strip())
            found_items = []
            for s in suggestions:
                item = await asyncio.to_thread(search_tmdb_single, s.get("title", ""), s.get("year"))
                if item and item.get("id") not in [x.get("id") for x in found_items]:
                    found_items.append(item)

            if not found_items:
                await status_msg.edit_text(lang_data["not_found"])
                return

            cursor.execute("UPDATE users SET searches_used = searches_used + 1 WHERE user_id = ?", (user_id,))
            conn.commit()
            await status_msg.delete()

            # Агар танҳо 1 кино бошад, бевосита нишон медиҳад
            if len(found_items) == 1:
                await send_movie_card(message.chat.id, found_items, lang_code)
            else:
                # Агар чанд кинои беҳтарин бошад, рӯйхати зебо ва пайдарпай (1-сутуна) медиҳад
                buttons = []
                for idx, item in enumerate(found_items[:5], 1):
                    t = item.get("title") or item.get("name")
                    y = (item.get("release_date") or item.get("first_air_date") or "")[:4]
                    r = round(item.get("vote_average", 0), 1)
                    m_type = item.get("media_type", "movie")
                    buttons.append([
                        InlineKeyboardButton(
                            text=f"{idx}. 🎬 {t} ({y}) — ⭐️ {r}",
                            callback_data=f"pick_{m_type}_{item.get('id')}"
                        )
                    ])
                buttons.append([InlineKeyboardButton(text=lang_data["change_lang"], callback_data="open_langs")])
                await message.answer(
                    lang_data["choose_movie"],
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
                )
        else:
            await status_msg.edit_text(lang_data["ready"], parse_mode="HTML")

    except Exception as e:
        logging.error(f"Error: {e}")
        await status_msg.edit_text(lang_data["not_found"])
    finally:
        if os.path.exists(video_file):
            os.remove(video_file)

async def health_check(request):
    return web.Response(text="Kinoyob Pro Bot is alive!")

async def main():
    await bot.set_my_commands([
        BotCommand(command="start", description="🚀 Оғоз / Start"),
        BotCommand(command="language", description="🌐 Иваз кардани забон / Language")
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
