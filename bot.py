import os
import asyncio
import logging
import subprocess
import sqlite3
import time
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

# 10 Забон дар 2 сутун
LANGUAGES = {
    "tg": {
        "name": "🇹🇯 Тоҷикӣ", "tmdb": "ru-RU",
        "ready": "✅ Забони тоҷикӣ интихоб шуд!\n\n🎬 Силкаи видео (TikTok, Instagram Reels, YouTube), худи видео ё <b>номи киноро</b> нависед — ман онро фавран меёбам!",
        "wait": "⚡️ Таҳлили тез...",
        "not_found": "❌ Бубахшед, ин киноро дақиқ наёфтам (ман танҳо маълумоти 100% ҳақиқиро медиҳам). Лутфан номи дигар ё порчаи равшантар фиристед!",
        "play": "▶️ Тамошо / Трейлер (YouTube)",
        "search": "🔎 Маълумоти пурра",
        "change_lang": "🌐 Иваз кардани забон",
        "recommend": "💡 Тавсияи мо: Ин асар яке аз беҳтаринҳо дар жанри худ буда, тамошои онро ҳатман тавсия медиҳем!",
        "limit": "🔒 <b>Шумо 3 ҷустуҷӯи ройгони худро истифода бурдед!</b>\n\n🎁 Барои <b>1 моҳ истифодаи бемаҳдуд ва ройгон</b>, <b>20 дӯсти худро</b> даъват кунед:\n\n🔗 Силкаи шумо:\n<code>{link}</code>\n\n👥 Даъватшудагон: <b>{refs}/20 нафар</b>",
        "vip_unlocked": "🎉 <b>Табрик!</b> Шумо 20 дӯстатонро даъват кардед ва <b>1 моҳ VIP-и ройгон</b> гирифтед!"
    },
    "ru": {
        "name": "🇷🇺 Русский", "tmdb": "ru-RU",
        "ready": "✅ Выбран русский язык!\n\n🎬 Отправьте ссылку (TikTok, Instagram Reels, YouTube), само видео или напишите <b>название фильма</b>!",
        "wait": "⚡️ Быстрый анализ...",
        "not_found": "❌ Извините, не удалось точно найти этот фильм (я даю только 100% достоверную информацию). Попробуйте другое название или отрывок!",
        "play": "▶️ Смотреть / Трейлер (YouTube)",
        "search": "🔎 Подробнее",
        "change_lang": "🌐 Сменить язык",
        "recommend": "💡 Наша рекомендация: Отличная картина в своем жанре, однозначно рекомендуем к просмотру!",
        "limit": "🔒 <b>Вы использовали 3 бесплатных поиска!</b>\n\n🎁 Чтобы получить <b>1 месяц безлимитного доступа бесплатно</b>, пригласите <b>20 друзей</b>:\n\n🔗 Ваша ссылка:\n<code>{link}</code>\n\n👥 Приглашено: <b>{refs}/20 чел.</b>",
        "vip_unlocked": "🎉 <b>Поздравляем!</b> Вы пригласили 20 друзей и получили <b>1 месяц безлимита</b>!"
    },
    "en": {
        "name": "🇺🇸 English", "tmdb": "en-US",
        "ready": "✅ English selected!\n\n🎬 Send a video link (TikTok, Instagram Reels, YouTube), a video file, or type a <b>movie name</b>!",
        "wait": "⚡️ Fast analyzing...",
        "not_found": "❌ Sorry, couldn't find an exact match (I only provide 100% verified info). Please try another clip or movie title!",
        "play": "▶️ Watch / Trailer (YouTube)",
        "search": "🔎 More Info",
        "change_lang": "🌐 Change Language",
        "recommend": "💡 Recommendation: A standout title in its genre that is definitely worth watching!",
        "limit": "🔒 <b>You used your 3 free searches!</b>\n\n🎁 Invite <b>20 friends</b> to unlock <b>1 month of unlimited free access</b>:\n\n🔗 Your link:\n<code>{link}</code>\n\n👥 Invited: <b>{refs}/20 friends</b>",
        "vip_unlocked": "🎉 <b>Congratulations!</b> You invited 20 friends and unlocked <b>1 month unlimited VIP</b>!"
    },
    "uz": {
        "name": "🇺🇿 O'zbekcha", "tmdb": "ru-RU",
        "ready": "✅ O'zbek tili tanlandi!\n\n🎬 Video havolasini (TikTok, Instagram Reels, YouTube), videoni o'zini yoki <b>kino nomini</b> yozing!",
        "wait": "⚡️ Tezkor tahlil...",
        "not_found": "❌ Kechirasiz, aniq film topilmadi. Boshqa nom yoki parcha yuboring!",
        "play": "▶️ Tomosha / Treyler (YouTube)",
        "search": "🔎 Batafsil",
        "change_lang": "🌐 Tilni o'zgartirish",
        "recommend": "💡 Tavsiyamiz: O'z janridagi eng yaxshi filmlardan biri, albatta tomosha qiling!",
        "limit": "🔒 <b>3 ta bepul qidiruv tugadi!</b>\n\n🎁 <b>1 oy bepul va cheksiz</b> foydalanish uchun <b>20 ta do'stingizni</b> taklif qiling:\n\n🔗 Havolangiz:\n<code>{link}</code>\n\n👥 Taklif qilinganlar: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Tabriklaymiz!</b> 20 ta do'st taklif qildingiz va <b>1 oylik cheksiz VIP</b> oldingiz!"
    },
    "fa": {
        "name": "🇮🇷 فارسی", "tmdb": "fa-IR",
        "ready": "✅ زبان فارسی انتخاب شد!\n\n🎬 لینک ویدیو (تیک‌تاک، اینستاگرام، یوتیوب)، خود ویدیو یا <b>نام فیلم</b> را بفرستید!",
        "wait": "⚡️ تحلیل سریع...",
        "not_found": "❌ متأسفم، فیلم دقیقی پیدا نشد. لطفاً نام یا بخش دیگری بفرستید!",
        "play": "▶️ تماشا / تریلر (یوتیوب)",
        "search": "🔎 اطلاعات بیشتر",
        "change_lang": "🌐 تغییر زبان",
        "recommend": "💡 پیشنهاد ما: یکی از بهترین آثار در ژانر خود است و تماشای آن را پیشنهاد می‌کنیم!",
        "limit": "🔒 <b>۳ جستجوی رایگان شما تمام شد!</b>\n\n🎁 برای <b>۱ ماه استفاده رایگان و نامحدود</b>، <b>۲۰ دوست</b> خود را دعوت کنید:\n\n🔗 لینک شما:\n<code>{link}</code>\n\n👥 دعوت‌شده‌ها: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>تبریک!</b> ۲۰ دوست دعوت کردید و <b>۱ ماه اشتراک نامحدود</b> گرفتید!"
    },
    "tr": {
        "name": "🇹🇷 Türkçe", "tmdb": "tr-TR",
        "ready": "✅ Türkçe seçildi!\n\n🎬 Video bağlantısı (TikTok, Instagram Reels, YouTube), video dosyası veya <b>film adını</b> gönderin!",
        "wait": "⚡️ Hızlı analiz...",
        "not_found": "❌ Üzgünüm, tam eşleşme bulunamadı. Başka bir kesit veya film adı deneyin!",
        "play": "▶️ İzle / Fragman (YouTube)",
        "search": "🔎 Detaylar",
        "change_lang": "🌐 Dili Değiştir",
        "recommend": "💡 Önerimiz: Türünün en iyi yapımlarından biri, mutlaka izlemenizi öneririz!",
        "limit": "🔒 <b>3 ücretsiz arama hakkınız doldu!</b>\n\n🎁 <b>1 ay ücretsiz ve sınırsız</b> kullanım için <b>20 arkadaşınızı</b> davet edin:\n\n🔗 Bağlantınız:\n<code>{link}</code>\n\n👥 Davet edilen: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Tebrikler!</b> 20 arkadaş davet ettiniz ve <b>1 aylık sınırsız VIP</b> kazandınız!"
    },
    "ar": {
        "name": "🇸🇦 العربية", "tmdb": "ar-SA",
        "ready": "✅ تم اختيار العربية!\n\n🎬 أرسل رابط فيديو (تيك توك، إنستغرام، يوتيوب) أو الفيديو نفسه أو اكتب <b>اسم الفيلم</b>!",
        "wait": "⚡️ تحليل سريع...",
        "not_found": "❌ عذراً، لم يتم العثور على الفيلم بدقة. جرب اسماً أو مقطعاً آخر!",
        "play": "▶️ مشاهدة / إعلان (يوتيوب)",
        "search": "🔎 التفاصيل",
        "change_lang": "🌐 تغيير اللغة",
        "recommend": "💡 توصيتنا: من أفضل الأفلام في فئته، ننصحك بمشاهدته!",
        "limit": "🔒 <b>انتهت محاولات البحث الـ 3 المجانية!</b>\n\n🎁 للحصول على <b>شهر مجاني بلا حدود</b>، ادعُ <b>20 صديقاً</b>:\n\n🔗 رابطك:\n<code>{link}</code>\n\n👥 المدعوون: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>تهانينا!</b> دعوت 20 صديقاً وحصلت على <b>اشتراك VIP مجاني لشهر</b>!"
    },
    "es": {
        "name": "🇪🇸 Español", "tmdb": "es-ES",
        "ready": "✅ ¡Español seleccionado!\n\n🎬 ¡Envía un enlace (TikTok, Instagram Reels, YouTube), un video o escribe el <b>nombre de la película</b>!",
        "wait": "⚡️ Análisis rápido...",
        "not_found": "❌ Lo siento, no encontré coincidencia exacta. ¡Prueba otro clip o título!",
        "play": "▶️ Ver / Tráiler (YouTube)",
        "search": "🔎 Más info",
        "change_lang": "🌐 Cambiar idioma",
        "recommend": "💡 Recomendación: ¡Una de las mejores obras de su género, muy recomendada!",
        "limit": "🔒 <b>¡Usaste tus 3 búsquedas gratis!</b>\n\n🎁 Invita a <b>20 amigos</b> para obtener <b>1 mes gratis e ilimitado</b>:\n\n🔗 Tu enlace:\n<code>{link}</code>\n\n👥 Invitados: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>¡Felicidades!</b> Invitaste a 20 amigos y ganaste <b>1 mes VIP ilimitado</b>!"
    },
    "hi": {
        "name": "🇮🇳 हिन्दी", "tmdb": "hi-IN",
        "ready": "✅ हिन्दी चुनी गई!\n\n🎬 वीडियो लिंक (TikTok, Instagram Reels, YouTube), वीडियो या <b>फिल्म का नाम</b> लिखें!",
        "wait": "⚡️ तेज़ विश्लेषण...",
        "not_found": "❌ क्षमा करें, सटीक फिल्म नहीं मिली। कृपया दूसरा नाम या क्लिप भेजें!",
        "play": "▶️ देखें / ट्रेलर (YouTube)",
        "search": "🔎 पूरी जानकारी",
        "change_lang": "🌐 भाषा बदलें",
        "recommend": "💡 हमारी सिफारिश: अपनी श्रेणी की सर्वश्रेष्ठ फिल्मों में से एक, जरूर देखें!",
        "limit": "🔒 <b>आपकी 3 मुफ्त खोजें पूरी हो गईं!</b>\n\n🎁 <b>1 महीने मुफ्त और असीमित</b> उपयोग के लिए <b>20 दोस्तों</b> को आमंत्रित करें:\n\n🔗 आपका लिंक:\n<code>{link}</code>\n\n👥 आमंत्रित: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>बधाई हो!</b> आपने 20 दोस्तों को आमंत्रित किया और <b>1 महीने का VIP</b> जीता!"
    },
    "de": {
        "name": "🇩🇪 Deutsch", "tmdb": "de-DE",
        "ready": "✅ Deutsch ausgewählt!\n\n🎬 Sende einen Videolink (TikTok, Instagram Reels, YouTube), ein Video oder einen <b>Filmtitel</b>!",
        "wait": "⚡️ Schnelle Analyse...",
        "not_found": "❌ Leider kein genauer Treffer. Bitte versuche einen anderen Titel oder Clip!",
        "play": "▶️ Ansehen / Trailer (YouTube)",
        "search": "🔎 Mehr Infos",
        "change_lang": "🌐 Sprache ändern",
        "recommend": "💡 Empfehlung: Eines der besten Werke seines Genres – absolut sehenswert!",
        "limit": "🔒 <b>Du hast deine 3 kostenlosen Suchen verbraucht!</b>\n\n🎁 Lade <b>20 Freunde</b> ein für <b>1 Monat kostenlos und unbegrenzt</b>:\n\n🔗 Dein Link:\n<code>{link}</code>\n\n👥 Eingeladen: <b>{refs}/20</b>",
        "vip_unlocked": "🎉 <b>Glückwunsch!</b> Du hast 20 Freunde eingeladen und <b>1 Monat VIP</b> freigeschaltet!"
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
    user = get_user(user_id)

    if command.args and command.args.isdigit():
        inviter_id = int(command.args)
        if inviter_id != user_id and user[4] is None:
            cursor.execute("UPDATE users SET invited_by = ? WHERE user_id = ?", (inviter_id, user_id))
            cursor.execute("UPDATE users SET referrals = referrals + 1 WHERE user_id = ?", (inviter_id,))
            conn.commit()
            inviter = get_user(inviter_id)
            if inviter[3] >= 20 and inviter[5] < int(time.time()):
                vip_expiry = int(time.time()) + (30 * 24 * 3600)
                cursor.execute("UPDATE users SET vip_until = ? WHERE user_id = ?", (vip_expiry, inviter_id))
                conn.commit()
                inv_lang = LANGUAGES.get(inviter[1], LANGUAGES["tg"])
                try:
                    await bot.send_message(inviter_id, inv_lang["vip_unlocked"], parse_mode="HTML")
                except Exception:
                    pass

    await message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык / Choose your language:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )

# Фармони менюи /language барои иваз кардани забон дар ҳар вақт
@dp.message(Command("language"))
async def cmd_language(message: types.Message):
    await message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык / Choose your language:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )

@dp.callback_query(F.data == "open_lang_menu")
async def open_lang_menu_cb(callback: types.CallbackQuery):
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
            "Look at these frames from a movie or TV show clip (ignore any TikTok/Reels text overlays, focus on actors and scene). "
            "Identify the exact official English title and release year (e.g., 'Inception 2010'). "
            "STRICT RULE: Never guess! If you are NOT 90%+ certain, reply ONLY with: NOT_FOUND. "
            "Otherwise reply ONLY with the English title and year."
        )
        contents.append(prompt)

        response = ai_client.models.generate_content(
            model='gemini-2.5-flash',
            contents=contents
        )
        return response.text.strip()
    except Exception as e:
        logging.error(f"Gemini error: {e}")
        return "NOT_FOUND"
    finally:
        for f_path in frames:
            if os.path.exists(f_path):
                os.remove(f_path)

def get_tmdb_info(query: str, lang_tmdb: str, strict_year: bool = True):
    parts = query.rsplit(" ", 1)
    title = parts[0] if (strict_year and len(parts) > 1 and parts[1].isdigit()) else query
    year = parts[1] if (strict_year and len(parts) > 1 and parts[1].isdigit()) else None

    url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&query={requests.utils.quote(title)}&language={lang_tmdb}"
    res = requests.get(url, timeout=10).json()
    results = res.get("results", [])

    for item in results:
        if item.get("media_type") in ["movie", "tv"] and item.get("poster_path"):
            release = item.get("release_date") or item.get("first_air_date") or ""
            if year and release and not release.startswith(year):
                continue
            return item
    return None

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
        info = None

        if message.video:
            file = await bot.get_file(message.video.file_id)
            await bot.download_file(file.file_path, video_file)
            movie_query = await asyncio.to_thread(analyze_fast_frames, video_file)
            if movie_query and "NOT_FOUND" not in movie_query:
                info = await asyncio.to_thread(get_tmdb_info, movie_query, lang_data["tmdb"], True)

        elif message.text and ("http://" in message.text or "https://" in message.text):
            url = [w for w in message.text.split() if w.startswith("http")][0]
            success = await asyncio.to_thread(download_video_from_url, url, video_file)
            if success:
                movie_query = await asyncio.to_thread(analyze_fast_frames, video_file)
                if movie_query and "NOT_FOUND" not in movie_query:
                    info = await asyncio.to_thread(get_tmdb_info, movie_query, lang_data["tmdb"], True)

        elif message.text and not message.text.startswith("/"):
            info = await asyncio.to_thread(get_tmdb_info, message.text.strip(), lang_data["tmdb"], False)

        if not info or not info.get("poster_path"):
            await status_msg.edit_text(lang_data["not_found"])
            return

        cursor.execute("UPDATE users SET searches_used = searches_used + 1 WHERE user_id = ?", (user_id,))
        conn.commit()

        title = info.get("title") or info.get("name")
        orig_title = info.get("original_title") or info.get("original_name")
        release_date = (info.get("release_date") or info.get("first_air_date") or "")[:4]
        rating = round(info.get("vote_average", 0), 1)
        overview = info.get("overview") or "Маълумоти мухтасар дар бораи сюжет дастрас аст."
        if len(overview) > 350:
            overview = overview[:347] + "..."

        poster_url = f"https://image.tmdb.org/t/p/w500{info.get('poster_path')}"
        bot_username = (await bot.get_me()).username

        caption = (
            f"🎬 <b>{title}</b> ({orig_title}, {release_date})\n"
            f"⭐️ <b>Рейтинг:</b> {rating}/10\n\n"
            f"📖 <b>Дар бораи кино:</b>\n{overview}\n\n"
            f"{lang_data['recommend']}\n\n"
            f"🤖 <i>via @{bot_username}</i>"
        )

        youtube_url = f"https://www.youtube.com/results?search_query={requests.utils.quote(orig_title + ' ' + release_date + ' trailer')}"
        tmdb_url = f"https://www.themoviedb.org/{info.get('media_type', 'movie')}/{info.get('id')}"

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=lang_data["play"], url=youtube_url)],
            [InlineKeyboardButton(text=lang_data["search"], url=tmdb_url)],
            [InlineKeyboardButton(text=lang_data["change_lang"], callback_data="open_lang_menu")]
        ])

        await status_msg.delete()
        await message.answer_photo(photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=kb)

    except Exception as e:
        logging.error(f"Error: {e}")
        await status_msg.edit_text(lang_data["not_found"])
    finally:
        if os.path.exists(video_file):
            os.remove(video_file)

async def health_check(request):
    return web.Response(text="Bot is running!")

async def main():
    # Насби тугмаҳои менюи расмии Telegram (паҳлӯи майдони навиштан)
    await bot.set_my_commands([
        BotCommand(command="start", description="🚀 Оғози бот / Старт"),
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
