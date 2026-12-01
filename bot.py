import os
import asyncio
import logging
import subprocess
import sqlite3
import time
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
import requests
import yt_dlp
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from google import genai
from google.genai import types as genai_types

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
TMDB_API_KEY = os.getenv("TMDB_API_KEY")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
ai_client = genai.Client(api_key=GEMINI_API_KEY)

# Сервери хурди HTTP барои он ки Render порт-ро кушода бинад ва хатогӣ надиҳад
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running!")
    def log_message(self, format, *args):
        pass

def start_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.serve_forever()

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

LANGUAGES = {
    "tg": {
        "name": "🇹🇯 Тоҷикӣ", "tmdb": "ru-RU",
        "ready": "✅ Забони тоҷикӣ интихоб шуд!\n\n🎬 Ҳар вақте ки хоҳед, силкаи видеоро аз YouTube, Instagram Reels, TikTok ё худи видеоро ба ман партоед — ман онро барои шумо омода карда медиҳам!",
        "wait": "⏳ Лутфан интизор шавед, видео таҳлил шуда истодааст...",
        "not_found": "❌ Бубахшед, ин видеоро дақиқ шинохта натавонистам (ман танҳо маълумоти 100% ҳақиқиро медиҳам). Лутфан порчаи дигари ҳамин киноро фиристед!",
        "play": "▶️ Тамошои расмӣ / YouTube",
        "search": "🔎 Ҷустуҷӯи пурра",
        "recommend": "💡 Тавсияи мо: Ин асар яке аз беҳтаринҳо дар жанри худ буда, тамошои он ба шумо эҳсосоти фаромӯшнашаванда мебахшад!",
        "limit": "🔒 <b>Шумо 3 ҷустуҷӯи ройгони худро истифода бурдед!</b>\n\n🎁 Барои он ки боти моро <b>1 моҳ пурра ва бемаҳдуд (ройгон)</b> истифода баред, <b>20 дӯсти худро</b> тавассути силкаи зерин ба бот даъват кунед:\n\n🔗 Силкаи шумо:\n<code>{link}</code>\n\n👥 Даъватшудагон: <b>{refs}/20 нафар</b>",
        "vip_unlocked": "🎉 <b>Табрик!</b> Шумо 20 дӯстатонро даъват кардед ва барои <b>1 моҳ дастрасии бемаҳдуд (VIP)</b> гирифтед!"
    },
    "ru": {
        "name": "🇷🇺 Русский", "tmdb": "ru-RU",
        "ready": "✅ Выбран русский язык!\n\n🎬 В любое время отправьте мне ссылку на видео из YouTube, Instagram Reels, TikTok или само видео — я найду и подготовлю информацию о фильме для вас!",
        "wait": "⏳ Пожалуйста, подождите, видео анализируется...",
        "not_found": "❌ Извините, не удалось точно определить фильм (я даю только 100% достоверную информацию). Отправьте другой отрывок!",
        "play": "▶️ Смотреть официально / YouTube",
        "search": "🔎 Найти фильм",
        "recommend": "💡 Наша рекомендация: Это отличная картина в своем жанре, которая подарит вам яркие эмоции при просмотре!",
        "limit": "🔒 <b>Вы использовали свои 3 бесплатных поиска!</b>\n\n🎁 Чтобы пользоваться ботом <b>1 месяц полностью бесплатно и без ограничений</b>, пригласите <b>20 друзей</b> по вашей ссылке:\n\n🔗 Ваша ссылка:\n<code>{link}</code>\n\n👥 Приглашено: <b>{refs}/20 чел.</b>",
        "vip_unlocked": "🎉 <b>Поздравляем!</b> Вы пригласили 20 друзей и получили <b>безлимитный доступ на 1 месяц</b>!"
    },
    "en": {
        "name": "🇺🇸 English", "tmdb": "en-US",
        "ready": "✅ English selected!\n\n🎬 Anytime you want, send me a video link from YouTube, Instagram Reels, TikTok, or the video itself — I will find and prepare the movie details for you!",
        "wait": "⏳ Please wait, analyzing the video...",
        "not_found": "❌ Sorry, I couldn't identify this movie with 100% accuracy. Please send another clip from the same movie!",
        "play": "▶️ Watch Official / YouTube",
        "search": "🔎 Search Full Movie",
        "recommend": "💡 Our Recommendation: A standout title in its genre that is definitely worth watching!",
        "limit": "🔒 <b>You have used your 3 free searches!</b>\n\n🎁 To use our bot <b>completely free for 1 month (unlimited)</b>, invite <b>20 friends</b> using your personal link:\n\n🔗 Your link:\n<code>{link}</code>\n\n👥 Invited: <b>{refs}/20 friends</b>",
        "vip_unlocked": "🎉 <b>Congratulations!</b> You invited 20 friends and unlocked <b>1 month of unlimited access</b>!"
    },
    "uz": {
        "name": "🇺🇿 O'zbekcha", "tmdb": "ru-RU",
        "ready": "✅ O'zbek tili tanlandi!\n\n🎬 Istalgan vaqtda YouTube, Instagram Reels, TikTok havolasini yoki videoning o'zini yuboring — men uni siz uchun tayyorlab beraman!",
        "wait": "⏳ Iltimos kuting, video tahlil qilinmoqda...",
        "not_found": "❌ Kechirasiz, filmni aniq aniqlab bo'lmadi (men faqat 100% haqiqiy ma'lumot beraman). Boshqa parcha yuboring!",
        "play": "▶️ Rasmiy tomosha / YouTube",
        "search": "🔎 Filmni qidirish",
        "recommend": "💡 Bizning tavsiyamiz: O'z janridagi eng yaxshi filmlardan biri, tomosha qilishni albatta tavsiya qilamiz!",
        "limit": "🔒 <b>Siz 3 ta bepul qidiruvdan foydalandingiz!</b>\n\n🎁 Botdan <b>1 oy davomida mutlaqo bepul va cheksiz</b> foydalanish uchun quyidagi havola orqali <b>20 ta do'stingizni</b> taklif qiling:\n\n🔗 Sizning havolangiz:\n<code>{link}</code>\n\n👥 Taklif qilinganlar: <b>{refs}/20 kishi</b>",
        "vip_unlocked": "🎉 <b>Tabriklaymiz!</b> Siz 20 ta do'stingizni taklif qildingiz va <b>1 oylik cheksiz foydalanish</b> huquqini oldingiz!"
    },
    "fa": {
        "name": "🇮🇷 فارسی", "tmdb": "fa-IR",
        "ready": "✅ زبان فارسی انتخاب شد!\n\n🎬 هر وقت که بخواهید لینک ویدیو از یوتیوب، اینستاگرام ریلز، تیک‌تاک یا خود ویدیو را برای من بفرستید تا آن را برای شما آماده کنم!",
        "wait": "⏳ لطفاً صبر کنید، ویدیو در حال تحلیل است...",
        "not_found": "❌ متأسفم، نتوانستم این فیلم را با دقت ۱۰۰٪ شناسایی کنم. لطفاً بخش دیگری از فیلم را بفرستید!",
        "play": "▶️ تماشای رسمی / یوتیوب",
        "search": "🔎 جستجوی فیلم",
        "recommend": "💡 پیشنهاد ما: این اثر یکی از بهترین‌ها در ژانر خود است و تماشای آن را به شما پیشنهاد می‌کنیم!",
        "limit": "🔒 <b>شما از ۳ جستجوی رایگان خود استفاده کردید!</b>\n\n🎁 برای استفاده <b>کاملاً رایگان و نامحدود به مدت ۱ ماه</b>، <b>۲۰ نفر از دوستان خود</b> را با لینک زیر دعوت کنید:\n\n🔗 لینک شما:\n<code>{link}</code>\n\n👥 دعوت‌شده‌ها: <b>{refs}/20 نفر</b>",
        "vip_unlocked": "🎉 <b>تبریک!</b> شما ۲۰ دوست خود را دعوت کردید و به مدت <b>۱ ماه دسترسی نامحدود</b> دریافت نمودید!"
    },
    "tr": {
        "name": "🇹🇷 Türkçe", "tmdb": "tr-TR",
        "ready": "✅ Türkçe seçildi!\n\n🎬 İstediğiniz zaman YouTube, Instagram Reels, TikTok bağlantısını veya videonun kendisini gönderin — sizin için hazırlayayım!",
        "wait": "⏳ Lütfen bekleyin, video analiz ediliyor...",
        "not_found": "❌ Üzgünüm, bu filmi %100 doğrulukla belirleyemedim. Lütfen başka bir kesit gönderin!",
        "play": "▶️ Resmi İzle / YouTube",
        "search": "🔎 Filmi Ara",
        "recommend": "💡 Önerimiz: Türünün en iyi yapımlarından biri, mutlaka izlemenizi tavsiye ederiz!",
        "limit": "🔒 <b>3 ücretsiz arama hakkınızı kullandınız!</b>\n\n🎁 Botumuzu <b>1 ay boyunca tamamen ücretsiz ve sınırsız</b> kullanmak için <b>20 arkadaşınızı</b> davet edin:\n\n🔗 Davet bağlantınız:\n<code>{link}</code>\n\n👥 Davet edilen: <b>{refs}/20 kişi</b>",
        "vip_unlocked": "🎉 <b>Tebrikler!</b> 20 arkadaşınızı davet ettiniz ve <b>1 aylık sınırsız erişim</b> kazandınız!"
    },
    "ar": {
        "name": "🇸🇦 العربية", "tmdb": "ar-SA",
        "ready": "✅ تم اختيار اللغة العربية!\n\n🎬 في أي وقت تريد، أرسل لي رابط فيديو من يوتيوب أو إنستغرام ريلز أو تيك توك أو الفيديو نفسه وسأجهزه لك!",
        "wait": "⏳ يرجى الانتظار، جاري تحليل الفيديو...",
        "not_found": "❌ عذراً، لم أتمكن من التعرف على الفيلم بدقة 100%. يرجى إرسال مقطع آخر!",
        "play": "▶️ مشاهدة رسمية / يوتيوب",
        "search": "🔎 البحث عن الفيلم",
        "recommend": "💡 توصيتنا: هذا العمل من أفضل الأفلام في فئته، ننصحك بمشاهدته!",
        "limit": "🔒 <b>لقد استنفدت محاولات البحث الـ 3 المجانية!</b>\n\n🎁 لاستخدام البوت <b>مجاناً وبلا حدود لمدة شهر كامل</b>، قم بدعوة <b>20 صديقاً</b> عبر الرابط الخاص بك:\n\n🔗 رابطك:\n<code>{link}</code>\n\n👥 المدعوون: <b>{refs}/20 شخص</b>",
        "vip_unlocked": "🎉 <b>تهانينا!</b> لقد دعوت 20 صديقاً وحصلت على <b>اشتراك مجاني غير محدود لمدة شهر</b>!"
    },
    "es": {
        "name": "🇪🇸 Español", "tmdb": "es-ES",
        "ready": "✅ ¡Español seleccionado!\n\n🎬 Cuando quieras, envíame un enlace de YouTube, Instagram Reels, TikTok o el video mismo y lo prepararé para ti!",
        "wait": "⏳ Por favor espera, analizando el video...",
        "not_found": "❌ Lo siento, no pude identificar esta película con 100% de precisión. ¡Envía otro clip!",
        "play": "▶️ Ver Oficial / YouTube",
        "search": "🔎 Buscar Película",
        "recommend": "💡 Nuestra recomendación: Una de las mejores obras de su género, ¡te recomendamos verla!",
        "limit": "🔒 <b>¡Has usado tus 3 búsquedas gratuitas!</b>\n\n🎁 Para usar nuestro bot <b>gratis e ilimitado durante 1 mes</b>, invita a <b>20 amigos</b> con tu enlace:\n\n🔗 Tu enlace:\n<code>{link}</code>\n\n👥 Invitados: <b>{refs}/20 personas</b>",
        "vip_unlocked": "🎉 <b>¡Felicidades!</b> Invitaste a 20 amigos y desbloqueaste <b>1 mes de acceso ilimitado</b>!"
    },
    "hi": {
        "name": "🇮🇳 हिन्दी", "tmdb": "hi-IN",
        "ready": "✅ हिन्दी चुनी गई!\n\n🎬 जब भी आप चाहें, मुझे YouTube, Instagram Reels, TikTok का लिंक या वीडियो भेजें — मैं इसे आपके लिए तैयार कर दूँगा!",
        "wait": "⏳ कृपया प्रतीक्षा करें, वीडियो का विश्लेषण किया जा रहा है...",
        "not_found": "❌ क्षमा करें, मैं इस फिल्म की 100% सटीक पहचान नहीं कर सका। कृपया कोई अन्य क्लिप भेजें!",
        "play": "▶️ आधिकारिक देखें / YouTube",
        "search": "🔎 पूरी फिल्म खोजें",
        "recommend": "💡 हमारी सिफारिश: यह अपनी श्रेणी की सर्वश्रेष्ठ फिल्मों में से एक है, इसे जरूर देखें!",
        "limit": "🔒 <b>आपने अपनी 3 मुफ्त खोजों का उपयोग कर लिया है!</b>\n\n🎁 <b>1 महीने तक पूरी तरह मुफ्त और असीमित</b> उपयोग करने के लिए <b>20 दोस्तों</b> को आमंत्रित करें:\n\n🔗 आपका लिंक:\n<code>{link}</code>\n\n👥 आमंत्रित: <b>{refs}/20 लोग</b>",
        "vip_unlocked": "🎉 <b>बधाई हो!</b> आपने 20 दोस्तों को आमंत्रित किया और <b>1 महीने का असीमित एक्सेस</b> प्राप्त किया!"
    },
    "de": {
        "name": "🇩🇪 Deutsch", "tmdb": "de-DE",
        "ready": "✅ Deutsch ausgewählt!\n\n🎬 Wann immer du möchtest, sende mir einen Videolink von YouTube, Instagram Reels, TikTok oder das Video selbst!",
        "wait": "⏳ Bitte warten, das Video wird analysiert...",
        "not_found": "❌ Entschuldigung, ich konnte diesen Film nicht zu 100% genau erkennen. Bitte sende einen anderen Ausschnitt!",
        "play": "▶️ Offiziell ansehen / YouTube",
        "search": "🔎 Film suchen",
        "recommend": "💡 Unsere Empfehlung: Eines der besten Werke seines Genres – absolut sehenswert!",
        "limit": "🔒 <b>Du hast deine 3 kostenlosen Suchen verbraucht!</b>\n\n🎁 Um unseren Bot <b>1 Monat lang völlig kostenlos und unbegrenzt</b> zu nutzen, lade <b>20 Freunde</b> ein:\n\n🔗 Dein Link:\n<code>{link}</code>\n\n👥 Eingeladen: <b>{refs}/20 Personen</b>",
        "vip_unlocked": "🎉 <b>Herzlichen Glückwunsch!</b> Du hast 20 Freunde eingeladen und <b>1 Monat unbegrenzten Zugang</b> freigeschaltet!"
    }
}

def get_lang_keyboard():
    buttons = []
    row = []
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
                except:
                    pass

    await message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык / Choose your language:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )

@dp.callback_query(F.data.startswith("lang_"))
async def set_language(callback: types.CallbackQuery):
    lang_code = callback.data.split("_")[1]
    user_id = callback.from_user.id
    get_user(user_id)
    cursor.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang_code, user_id))
    conn.commit()
    await callback.message.edit_text(LANGUAGES[lang_code]["ready"], parse_mode="HTML")

def download_video_from_url(url: str, output_path: str) -> bool:
    ydl_opts = {
        'format': 'best[filesize<30M]/best',
        'outtmpl': output_path,
        'quiet': True,
        'no_warnings': True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        return os.path.exists(output_path)
    except Exception as e:
        logging.error(f"Download error: {e}")
        return False

def analyze_with_gemini(video_path: str) -> str:
    short_video = f"{video_path}_short.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-i", video_path, "-t", "15",
        "-vf", "scale=480:-2", "-c:v", "libx264", "-crf", "28", "-c:a", "aac", short_video
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    target_file = short_video if os.path.exists(short_video) else video_path

    try:
        with open(target_file, "rb") as f:
            video_bytes = f.read()

        prompt = (
            "Analyze both the visual frames and the audio/dialogue of this video clip carefully. "
            "Identify the exact official English title and release year of the movie or TV series (e.g., 'Interstellar 2014' or 'Breaking Bad 2008'). "
            "CRITICAL STRICT RULE: You MUST NEVER guess or make up a title. If you are NOT at least 95% confident about the exact movie or TV series, reply ONLY with: NOT_FOUND. "
            "If you are 95%+ confident, reply ONLY with the exact English title and year, nothing else."
        )

        response = ai_client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[
                genai_types.Part.from_bytes(data=video_bytes, mime_type='video/mp4'),
                prompt
            ]
        )
        return response.text.strip()
    except Exception as e:
        logging.error(f"Gemini error: {e}")
        return "NOT_FOUND"
    finally:
        if os.path.exists(short_video):
            os.remove(short_video)

def get_tmdb_info(query: str, lang_tmdb: str):
    parts = query.rsplit(" ", 1)
    title = parts[0]
    year = parts[1] if len(parts) > 1 and parts[1].isdigit() else None

    url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&query={requests.utils.quote(title)}&language={lang_tmdb}"
    res = requests.get(url).json()
    results = res.get("results", [])

    for item in results:
        if item.get("media_type") in ["movie", "tv"] and item.get("poster_path"):
            release = item.get("release_date") or item.get("first_air_date") or ""
            if year and release and not release.startswith(year):
                continue
            return item
    return None

@dp.message(F.video | F.text)
async def handle_video_or_link(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    searches_used = user[2]
    referrals = user[3]
    vip_until = user[5]
    is_vip = vip_until > int(time.time())

    if searches_used >= 3 and not is_vip:
        bot_info = await bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
        await message.answer(
            lang_data["limit"].format(link=ref_link, refs=referrals),
            parse_mode="HTML"
        )
        return

    video_file = f"temp_{user_id}_{message.message_id}.mp4"
    status_msg = await message.answer(lang_data["wait"])

    try:
        if message.video:
            file = await bot.get_file(message.video.file_id)
            await bot.download_file(file.file_path, video_file)
        elif message.text and ("http://" in message.text or "https://" in message.text):
            url = [word for word in message.text.split() if word.startswith("http")][0]
            success = await asyncio.to_thread(download_video_from_url, url, video_file)
            if not success:
                await status_msg.edit_text(lang_data["not_found"])
                return
        else:
            await status_msg.edit_text(lang_data["ready"], parse_mode="HTML")
            return

        movie_query = await asyncio.to_thread(analyze_with_gemini, video_file)
        if not movie_query or "NOT_FOUND" in movie_query:
            await status_msg.edit_text(lang_data["not_found"])
            return

        info = await asyncio.to_thread(get_tmdb_info, movie_query, lang_data["tmdb"])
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

        youtube_play_url = f"https://www.youtube.com/results?search_query={requests.utils.quote(orig_title + ' ' + release_date + ' full movie trailer')}"
        tmdb_official_url = f"https://www.themoviedb.org/{info.get('media_type', 'movie')}/{info.get('id')}"

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=lang_data["play"], url=youtube_play_url)],
            [InlineKeyboardButton(text=lang_data["search"], url=tmdb_official_url)]
        ])

        await status_msg.delete()
        await message.answer_photo(photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=kb)

    except Exception as e:
        logging.error(f"Error: {e}")
        await status_msg.edit_text(lang_data["not_found"])
    finally:
        if os.path.exists(video_file):
            os.remove(video_file)

async def main():
    threading.Thread(target=start_health_server, daemon=True).start()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
