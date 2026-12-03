import os
import re
import json
import time
import asyncio
import logging
import sqlite3
import subprocess
import html
import xml.etree.ElementTree as ET
from datetime import datetime
import requests
import yt_dlp
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, BotCommand
from google import genai
from google.genai import types as genai_types

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
ADMIN_ID = os.getenv("ADMIN_ID", "").strip()
REFERRAL_TARGET = 10  # Reward after 10 genuinely new users start via the referral link.

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN гузошта нашудааст. Дар Render → Environment онро илова кунед.")

GEMINI_KEYS = [
    k for k in [
        os.getenv("GEMINI_API_KEY"),
        os.getenv("GEMINI_API_KEY_1"),
        os.getenv("GEMINI_API_KEY_2")
    ] if k and k.strip()
]

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

DB_PATH = os.getenv("DATABASE_PATH") or os.path.join(os.getenv("RENDER_DISK_PATH", "."), "kinoyob_final.db")
conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
conn.execute("PRAGMA journal_mode=WAL")
conn.execute("PRAGMA busy_timeout=30000")
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    lang TEXT DEFAULT 'tg',
    searches_used INTEGER DEFAULT 0,
    referrals INTEGER DEFAULT 0,
    invited_by INTEGER,
    vip_until INTEGER DEFAULT 0,
    joined_at INTEGER DEFAULT 0
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS cache_links (
    url_key TEXT PRIMARY KEY,
    movie_query TEXT,
    created_at INTEGER
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS cache_news (
    cache_key TEXT PRIMARY KEY,
    news_json TEXT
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
        cursor.execute(
            "INSERT INTO users (user_id, joined_at) VALUES (?, ?)",
            (user_id, int(time.time()))
        )
        conn.commit()
        return (user_id, "tg", 0, 0, None, 0)
    return row

LANGUAGES = {
    "tg": {
        "name": "🇹🇯 Тоҷикӣ", "tmdb": "ru-RU", "ai_lang": "Tajik",
        "ready": "✅ Забони тоҷикӣ интихоб шуд!\n\n🎬 Силкаи видео (TikTok, Instagram, YouTube), худи видео ё <b>номи киноро</b> фиристед. Дар кунҷи чапи поён тугмаи <b>☰ Меню</b> мавҷуд аст.",
        "wait": "⏳ Таҳлил ва ҷустуҷӯ...",
        "not_found": "❌ Бубахшед, ин киноро дақиқ наёфтам. Лутфан номи дигар ё порчаи равшантар фиристед!",
        "choose_movie": "🎬 <b>Якчанд филм ва қисмҳо ёфт шуданд. Якеро интихоб кунед:</b>",
        "choose_dub": "🎧 <b>Забони дубляжро интихоб кунед:</b>",
        "watch_btn": "▶️ Тамошои кино",
        "parts_btn": "🎞 Қисмҳо / Серияҳо",
        "info_btn": "ℹ️ Маълумоти расмӣ",
        "lang_btn": "🌐 Иваз кардани забон",
        "back_btn": "🔙 Бозгашт",
        "trending_title": "🔥 <b>Беҳтарин киноҳои ҳафта (Тренды):</b>",
        "news_title": "📰 <b>Ахбори имрӯзаи ҷаҳон ва Русия ({date}):</b>\n<i>Яке аз хабарҳоро барои хондан интихоб кунед:</i>",
        "read_news": "🔗 Хондани пурраи хабар",
        "recommend": "💡 Тавсияи мо: Ин асар яке аз беҳтаринҳо дар жанри худ буда, тамошои онро ҳатман тавсия медиҳем!",
        "limit": "🔒 <b>Шумо 3 ҷустуҷӯи ройгони худро истифода бурдед!</b>\n\n🎁 Барои <b>1 моҳ истифодаи бемаҳдуд ва ройгон (VIP)</b>, силкаи худро ба <b>20 дӯст фиристед; ҳадди ақал 10 нафари нав бояд ботро оғоз кунанд</b> тавассути WhatsApp ё Telegram фиристед:\n\n👥 Даъватшудагон: <b>{refs}/10 нафар</b>",
        "share_wa": "📲 Фиристодан ба WhatsApp",
        "share_tg": "✈️ Фиристодан ба Telegram",
        "share_text": "🎬 Ин боти зӯр номи ҳар гуна киноро аз рӯи видео ё силка меёбад! Ворид шав: {link}",
        "new_ref": "🎉 Як дӯсти нав бо силкаи шумо ворид шуд! Омори шумо: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>ТАБРИК!</b> Шумо 20 дӯст фиристед; ҳадди ақал 10 нафари нав бояд ботро оғоз кунандро даъват кардед ва <b>1 моҳ VIP-и ройгон</b> гирифтед!"
    },
    "ru": {
        "name": "🇷🇺 Русский", "tmdb": "ru-RU", "ai_lang": "Russian",
        "ready": "✅ Выбран русский язык!\n\n🎬 Отправьте ссылку (TikTok, Instagram, YouTube), видео или <b>название фильма</b>. В левом нижнем углу есть кнопка <b>☰ Меню</b>.",
        "wait": "⏳ Анализ и поиск...",
        "not_found": "❌ Извините, фильм не найден. Попробуйте другое название или отрывок!",
        "choose_movie": "🎬 <b>Найдено несколько фильмов и частей. Выберите нужный:</b>",
        "choose_dub": "🎧 <b>Выберите язык озвучки (дубляжа):</b>",
        "watch_btn": "▶️ Смотреть фильм",
        "parts_btn": "🎞 Части / Сезоны",
        "info_btn": "ℹ️ Подробнее",
        "lang_btn": "🌐 Сменить язык",
        "back_btn": "🔙 Назад",
        "trending_title": "🔥 <b>Топ фильмов недели (Тренды):</b>",
        "news_title": "📰 <b>Главные новости мира и России ({date}):</b>\n<i>Выберите новость для просмотра:</i>",
        "read_news": "🔗 Читать полностью",
        "recommend": "💡 Рекомендация: Отличная картина в своем жанре, однозначно советуем к просмотру!",
        "limit": "🔒 <b>Вы использовали 3 бесплатных поиска!</b>\n\n🎁 Чтобы получить <b>1 месяц безлимитного VIP-доступа</b>, отправьте ссылку 20 друзьям; для VIP минимум 10 новых пользователей должны запустить бота по вашей ссылке:\n\n👥 Приглашено: <b>{refs}/10 чел.</b>",
        "share_wa": "📲 Поделиться в WhatsApp",
        "share_tg": "✈️ Поделиться в Telegram",
        "share_text": "🎬 Крутой бот находит любой фильм по видео или ссылке! Попробуй: {link}",
        "new_ref": "🎉 Новый друг перешел по вашей ссылке! Прогресс: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>ПОЗДРАВЛЯЕМ!</b> Вы пригласили 20 друзей и получили <b>1 месяц VIP бесплатно</b>!"
    },
    "en": {
        "name": "🇺🇸 English", "tmdb": "en-US", "ai_lang": "English",
        "ready": "✅ English selected!\n\n🎬 Send a link (TikTok, Instagram, YouTube), video file, or <b>movie title</b>. Use <b>☰ Menu</b> at the bottom left.",
        "wait": "⏳ Analyzing & searching...",
        "not_found": "❌ Sorry, no exact match found. Try another title or clip!",
        "choose_movie": "🎬 <b>Multiple titles & parts found. Choose one:</b>",
        "choose_dub": "🎧 <b>Select dubbing language:</b>",
        "watch_btn": "▶️ Watch Movie",
        "parts_btn": "🎞 Parts / Seasons",
        "info_btn": "ℹ️ Official Info",
        "lang_btn": "🌐 Change Language",
        "back_btn": "🔙 Back",
        "trending_title": "🔥 <b>Trending Movies This Week:</b>",
        "news_title": "📰 <b>World & Russia News ({date}):</b>\n<i>Select a story to read:</i>",
        "read_news": "🔗 Read Full Story",
        "recommend": "💡 Recommendation: A standout title in its genre, definitely worth watching!",
        "limit": "🔒 <b>You used your 3 free searches!</b>\n\n🎁 Invite <b>20 friends; at least 10 new users must start the bot</b> via WhatsApp or Telegram to get <b>1 month free VIP</b>:\n\n👥 Invited: <b>{refs}/10</b>",
        "share_wa": "📲 Share on WhatsApp",
        "share_tg": "✈️ Share on Telegram",
        "share_text": "🎬 Find any movie from a video clip or link! Try this bot: {link}",
        "new_ref": "🎉 A new friend joined via your link! Progress: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>CONGRATS!</b> You invited 20 friends and unlocked <b>1 month free VIP</b>!"
    },
    "uz": {
        "name": "🇺🇿 O'zbekcha", "tmdb": "ru-RU", "ai_lang": "Uzbek",
        "ready": "✅ O'zbek tili tanlandi!\n\n🎬 Video havolasi (TikTok, Instagram, YouTube), video yoki <b>kino nomini</b> yuboring. Chap pastki burchakda <b>☰ Menyu</b> bor.",
        "wait": "⏳ Tahlil qilinmoqda...",
        "not_found": "❌ Kechirasiz, aniq film topilmadi. Boshqa nom yoki parcha yuboring!",
        "choose_movie": "🎬 <b>Bir nechta film va qismlar topildi. Birini tanlang:</b>",
        "choose_dub": "🎧 <b>Dublyaj tilini tanlang:</b>",
        "watch_btn": "▶️ Kinoni ko'rish",
        "parts_btn": "🎞 Qismlar / Fasllar",
        "info_btn": "ℹ️ Rasmiy ma'lumot",
        "lang_btn": "🌐 Tilni o'zgartirish",
        "back_btn": "🔙 Orqaga",
        "trending_title": "🔥 <b>Haftaning eng zo'r filmlari:</b>",
        "news_title": "📰 <b>Dunyo va Rossiya yangiliklari ({date}):</b>\n<i>O'qish uchun xabarni tanlang:</i>",
        "read_news": "🔗 To'liq o'qish",
        "recommend": "💡 Tavsiyamiz: O'z janridagi eng yaxshi filmlardan biri, albatta tomosha qiling!",
        "limit": "🔒 <b>3 ta bepul qidiruv tugadi!</b>\n\n🎁 <b>1 oy bepul VIP</b> olish uchun <b>20 do'stingizga yuboring. VIP olish uchun kamida 10 yangi foydalanuvchi havolangiz orqali botni ishga tushirishi kerak:\n\n👥 Taklif qilinganlar: <b>{refs}/10</b>",
        "share_wa": "📲 WhatsApp orqali ulashish",
        "share_tg": "✈️ Telegram orqali ulashish",
        "share_text": "🎬 Video orqali kinoni topadigan ajoyib bot! Kirib ko'ring: {link}",
        "new_ref": "🎉 Yangi do'st qo'shildi! Natija: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>TABRIKLAYMIZ!</b> 20 ta do'st taklif qildingiz va <b>1 oy bepul VIP</b> oldingiz!"
    },
    "fa": {
        "name": "🇮🇷 فارسی", "tmdb": "fa-IR", "ai_lang": "Persian",
        "ready": "✅ زبان فارسی انتخاب شد!\n\n🎬 لینک ویدیو، خود ویدیو یا <b>نام فیلم</b> را بفرستید. دکمه <b>☰ منو</b> در پایین سمت چپ است.",
        "wait": "⏳ در حال تحلیل و جستجو...",
        "not_found": "❌ متأسفم، فیلم دقیقی پیدا نشد. نام یا بخش دیگری بفرستید!",
        "choose_movie": "🎬 <b>چند فیلم و قسمت پیدا شد. یکی را انتخاب کنید:</b>",
        "choose_dub": "🎧 <b>زبان دوبله را انتخاب کنید:</b>",
        "watch_btn": "▶️ تماشای فیلم",
        "parts_btn": "🎞 قسمت‌ها / فصل‌ها",
        "info_btn": "ℹ️ اطلاعات رسمی",
        "lang_btn": "🌐 تغییر زبان",
        "back_btn": "🔙 بازگشت",
        "trending_title": "🔥 <b>برترین فیلم‌های هفته:</b>",
        "news_title": "📰 <b>اخبار امروز جهان و روسیه ({date}):</b>\n<i>یک خبر را انتخاب کنید:</i>",
        "read_news": "🔗 خواندن کامل خبر",
        "recommend": "💡 پیشنهاد ما: یکی از بهترین آثار در ژانر خود است و تماشای آن را پیشنهاد می‌کنیم!",
        "limit": "🔒 <b>۳ جستجوی رایگان شما تمام شد!</b>\n\n🎁 برای <b>۱ ماه VIP رایگان</b>، لینک خود را به <b>لینک را برای ۲۰ دوست بفرستید؛ برای دریافت VIP دست‌کم ۱۰ کاربر جدید باید با لینک شما ربات را شروع کنند:\n\n👥 دعوت‌شده‌ها: <b>{refs}/10</b>",
        "share_wa": "📲 اشتراک در واتساپ",
        "share_tg": "✈️ اشتراک در تلگرام",
        "share_text": "🎬 این ربات نام هر فیلمی را از روی ویدیو پیدا می‌کند: {link}",
        "new_ref": "🎉 یک دوست جدید عضو شد! آمار شما: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>تبریک!</b> ۲۰ دوست دعوت کردید و <b>۱ ماه VIP رایگان</b> گرفتید!"
    },
    "tr": {
        "name": "🇹🇷 Türkçe", "tmdb": "tr-TR", "ai_lang": "Turkish",
        "ready": "✅ Türkçe seçildi!\n\n🎬 Video bağlantısı, video veya <b>film adını</b> gönderin. Sol altta <b>☰ Menü</b> var.",
        "wait": "⏳ Analiz ediliyor...",
        "not_found": "❌ Üzgünüm, tam eşleşme bulunamadı. Başka bir isim veya kesit deneyin!",
        "choose_movie": "🎬 <b>Birkaç film ve bölüm bulundu. Birini seçin:</b>",
        "choose_dub": "🎧 <b>Dublaj dilini seçin:</b>",
        "watch_btn": "▶️ Filmi İzle",
        "parts_btn": "🎞 Bölümler / Sezonlar",
        "info_btn": "ℹ️ Resmi Bilgi",
        "lang_btn": "🌐 Dili Değiştir",
        "back_btn": "🔙 Geri",
        "trending_title": "🔥 <b>Haftanın Trend Filmleri:</b>",
        "news_title": "📰 <b>Dünya ve Rusya Haberleri ({date}):</b>\n<i>Okumak için bir haber seçin:</i>",
        "read_news": "🔗 Haberin Tamamı",
        "recommend": "💡 Önerimiz: Türünün en iyi yapımlarından biri, mutlaka izlemenizi öneririz!",
        "limit": "🔒 <b>3 ücretsiz arama hakkınız doldu!</b>\n\n🎁 <b>1 ay ücretsiz VIP</b> için <b>bağlantıyı 20 arkadaşınıza gönderin; VIP için en az 10 yeni kullanıcı bağlantınızla botu başlatmalı:\n\n👥 Davet edilen: <b>{refs}/10</b>",
        "share_wa": "📲 WhatsApp'ta Paylaş",
        "share_tg": "✈️ Telegram'da Paylaş",
        "share_text": "🎬 Videodan film adını bulan harika bot: {link}",
        "new_ref": "🎉 Yeni bir arkadaş katıldı! İlerleme: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>TEBRİKLER!</b> 20 arkadaş davet ettiniz ve <b>1 ay ücretsiz VIP</b> kazandınız!"
    },
    "ar": {
        "name": "🇸🇦 العربية", "tmdb": "ar-SA", "ai_lang": "Arabic",
        "ready": "✅ تم اختيار العربية!\n\n🎬 أرسل رابط فيديو أو الفيديو نفسه أو <b>اسم الفيلم</b>. زر <b>☰ القائمة</b> في الأسفل.",
        "wait": "⏳ جاري التحليل والبحث...",
        "not_found": "❌ عذراً، لم يتم العثور على الفيلم. جرب اسماً أو مقطعاً آخر!",
        "choose_movie": "🎬 <b>تم العثور على عدة أفلام وأجزاء. اختر واحداً:</b>",
        "choose_dub": "🎧 <b>اختر لغة الدبلجة:</b>",
        "watch_btn": "▶️ مشاهدة الفيلم",
        "parts_btn": "🎞 الأجزاء / المواسم",
        "info_btn": "ℹ️ معلومات رسمية",
        "lang_btn": "🌐 تغيير اللغة",
        "back_btn": "🔙 رجوع",
        "trending_title": "🔥 <b>أفضل أفلام الأسبوع:</b>",
        "news_title": "📰 <b>أخبار العالم وروسيا ({date}):</b>\n<i>اختر خبراً للقراءة:</i>",
        "read_news": "🔗 قراءة الخبر كاملاً",
        "recommend": "💡 توصيتنا: من أفضل الأفلام في فئته، ننصحك بمشاهدته!",
        "limit": "🔒 <b>انتهت محاولات البحث الـ 3 المجانية!</b>\n\n🎁 للحصول على <b>شهر VIP مجاني</b>، ادعُ <b>20 صديقاً؛ وللحصول على VIP يجب أن يبدأ 10 مستخدمين جدد على الأقل البوت عبر رابطك</b>:\n\n👥 المدعوون: <b>{refs}/10</b>",
        "share_wa": "📲 مشاركة عبر واتساب",
        "share_tg": "✈️ مشاركة عبر تيليجرام",
        "share_text": "🎬 بوت رائع يكتشف اسم أي فيلم من الفيديو: {link}",
        "new_ref": "🎉 انضم صديق جديد عبر رابطك! التقدم: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>تهانينا!</b> دعوت 20 صديقاً وحصلت على <b>شهر VIP مجاني</b>!"
    },
    "es": {
        "name": "🇪🇸 Español", "tmdb": "es-ES", "ai_lang": "Spanish",
        "ready": "✅ ¡Español seleccionado!\n\n🎬 Envía un enlace, video o <b>nombre de película</b>. Usa <b>☰ Menú</b> abajo a la izquierda.",
        "wait": "⏳ Analizando y buscando...",
        "not_found": "❌ Lo siento, no encontré coincidencia. ¡Prueba otro título o clip!",
        "choose_movie": "🎬 <b>Se encontraron varias películas y partes. Elige una:</b>",
        "choose_dub": "🎧 <b>Elige el idioma de doblaje:</b>",
        "watch_btn": "▶️ Ver Película",
        "parts_btn": "🎞 Partes / Temporadas",
        "info_btn": "ℹ️ Info Oficial",
        "lang_btn": "🌐 Cambiar Idioma",
        "back_btn": "🔙 Atrás",
        "trending_title": "🔥 <b>Tendencias de la Semana:</b>",
        "news_title": "📰 <b>Noticias del Mundo y Rusia ({date}):</b>\n<i>Elige una noticia para leer:</i>",
        "read_news": "🔗 Leer noticia completa",
        "recommend": "💡 Recomendación: ¡Una de las mejores obras de su género, muy recomendada!",
        "limit": "🔒 <b>¡Usaste tus 3 búsquedas gratis!</b>\n\n🎁 Invita a <b>20 amigos; para obtener VIP, al menos 10 usuarios nuevos deben iniciar el bot con tu enlace</b> para obtener <b>1 mes VIP gratis</b>:\n\n👥 Invitados: <b>{refs}/10</b>",
        "share_wa": "📲 Compartir en WhatsApp",
        "share_tg": "✈️ Compartir en Telegram",
        "share_text": "🎬 ¡Este bot encuentra cualquier película desde un video! Pruébalo: {link}",
        "new_ref": "🎉 ¡Un nuevo amigo se unió! Progreso: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>¡FELICIDADES!</b> Invitaste a 20 amigos y ganaste <b>1 mes VIP gratis</b>!"
    },
    "hi": {
        "name": "🇮🇳 हिन्दी", "tmdb": "hi-IN", "ai_lang": "Hindi",
        "ready": "✅ हिन्दी चुनी गई!\n\n🎬 वीडियो लिंक, वीडियो या <b>फिल्म का नाम</b> भेजें। नीचे बाईं ओर <b>☰ मेनू</b> है।",
        "wait": "⏳ विश्लेषण और खोज जारी है...",
        "not_found": "❌ क्षमा करें, फिल्म नहीं मिली। कृपया दूसरा नाम या क्लिप भेजें!",
        "choose_movie": "🎬 <b>कई फिल्में और भाग मिले। एक चुनें:</b>",
        "choose_dub": "🎧 <b>डबिंग भाषा चुनें:</b>",
        "watch_btn": "▶️ फिल्म देखें",
        "parts_btn": "🎞 भाग / सीज़न",
        "info_btn": "ℹ️ आधिकारिक जानकारी",
        "lang_btn": "🌐 भाषा बदलें",
        "back_btn": "🔙 वापस",
        "trending_title": "🔥 <b>सप्ताह की ट्रेंडिंग फिल्में:</b>",
        "news_title": "📰 <b>दुनिया और रूस की खबरें ({date}):</b>\n<i>पढ़ने के लिए एक खबर चुनें:</i>",
        "read_news": "🔗 पूरी खबर पढ़ें",
        "recommend": "💡 हमारी सिफारिश: अपनी श्रेणी की सर्वश्रेष्ठ फिल्मों में से एक, जरूर देखें!",
        "limit": "🔒 <b>आपकी 3 मुफ्त खोजें पूरी हो गईं!</b>\n\n🎁 <b>1 महीने मुफ्त VIP</b> के लिए <b>लिंक 20 दोस्तों को भेजें; VIP पाने के लिए कम से कम 10 नए उपयोगकर्ताओं को आपके लिंक से बॉट शुरू करना होगा:\n\n👥 आमंत्रित: <b>{refs}/10</b>",
        "share_wa": "📲 WhatsApp पर शेयर करें",
        "share_tg": "✈️ Telegram पर शेयर करें",
        "share_text": "🎬 वीडियो से किसी भी फिल्म का नाम जानने वाला शानदार बॉट: {link}",
        "new_ref": "🎉 एक नया दोस्त जुड़ा! प्रगति: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>बधाई हो!</b> आपने 20 दोस्तों को आमंत्रित किया और <b>1 महीने का VIP</b> जीता!"
    },
    "de": {
        "name": "🇩🇪 Deutsch", "tmdb": "de-DE", "ai_lang": "German",
        "ready": "✅ Deutsch ausgewählt!\n\n🎬 Sende einen Videolink, ein Video oder einen <b>Filmtitel</b>. Unten links ist das <b>☰ Menü</b>.",
        "wait": "⏳ Analysiere und suche...",
        "not_found": "❌ Leider kein Treffer. Bitte versuche einen anderen Titel oder Clip!",
        "choose_movie": "🎬 <b>Mehrere Filme & Teile gefunden. Wähle einen:</b>",
        "choose_dub": "🎧 <b>Synchronisationssprache wählen:</b>",
        "watch_btn": "▶️ Film ansehen",
        "parts_btn": "🎞 Teile / Staffeln",
        "info_btn": "ℹ️ Offizielle Infos",
        "lang_btn": "🌐 Sprache ändern",
        "back_btn": "🔙 Zurück",
        "trending_title": "🔥 <b>Top-Filme der Woche:</b>",
        "news_title": "📰 <b>Welt- & Russland-Nachrichten ({date}):</b>\n<i>Wähle eine Nachricht aus:</i>",
        "read_news": "🔗 Vollständigen Artikel lesen",
        "recommend": "💡 Empfehlung: Eines der besten Werke seines Genres – absolut sehenswert!",
        "limit": "🔒 <b>Du hast deine 3 kostenlosen Suchen verbraucht!</b>\n\n🎁 Lade <b>den Link an 20 Freunde; mindestens 10 neue Nutzer müssen den Bot über deinen Link starten</b> für <b>1 Monat kostenloses VIP</b>:\n\n👥 Eingeladen: <b>{refs}/10</b>",
        "share_wa": "📲 Auf WhatsApp teilen",
        "share_tg": "✈️ Auf Telegram teilen",
        "share_text": "🎬 Dieser Bot erkennt jeden Film anhand eines Videos: {link}",
        "new_ref": "🎉 Ein neuer Freund ist beigetreten! Stand: <b>{refs}/10</b>",
        "vip_unlocked": "🏆 <b>GLÜCKWUNSCH!</b> Du hast 20 Freunde eingeladen und <b>1 Monat VIP</b> freigeschaltet!"
    }
}

ABOUT_LABELS = {
    "tg": "📖 Дар бораи кино:", "ru": "📖 О фильме:", "en": "📖 About the movie:",
    "uz": "📖 Kino haqida:", "fa": "📖 دربارهٔ فیلم:", "tr": "📖 Film hakkında:",
    "ar": "📖 عن الفيلم:", "es": "📖 Sobre la película:", "hi": "📖 फिल्म के बारे में:",
    "de": "📖 Über den Film:",
}

DUB_OPTIONS = [
    ("🇹🇯 Тоҷикӣ", "Tajik"),
    ("🇷🇺 Русский", "Russian"),
    ("🇺🇸 English", "English"),
    ("🇺🇿 O'zbek", "Uzbek"),
    ("🇮🇷 فارسی", "Persian"),
    ("🇹🇷 Türkçe", "Turkish")
]

NEWS_CACHE_MEM = {}

def call_gemini_with_fallback(contents):
    if not GEMINI_KEYS:
        return None
    for idx, key in enumerate(GEMINI_KEYS):
        try:
            client = genai.Client(api_key=key)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=contents
            )
            if resp and resp.text:
                return resp.text.strip()
        except Exception as e:
            logging.warning(f"Gemini key #{idx + 1} failed: {e}")
            continue
    return None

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

def get_share_keyboard(user_id: int, bot_username: str, lang_data: dict):
    ref_link = f"https://t.me/{bot_username}?start={user_id}"
    share_msg = lang_data["share_text"].format(link=ref_link)
    wa_url = f"https://api.whatsapp.com/send?text={requests.utils.quote(share_msg)}"
    tg_url = f"https://t.me/share/url?url={requests.utils.quote(ref_link)}&text={requests.utils.quote(share_msg)}"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=lang_data["share_wa"], url=wa_url)],
        [InlineKeyboardButton(text=lang_data["share_tg"], url=tg_url)],
        [InlineKeyboardButton(text=lang_data["lang_btn"], callback_data="open_langs")]
    ])

async def setup_bot_commands():
    commands = [
        BotCommand(command="start", description="🏠 Оғоз / Старт"),
        BotCommand(command="trending", description="🔥 Беҳтарин киноҳои ҳафта / Тренды"),
        BotCommand(command="news", description="📰 Ахбори имрӯзаи ҷаҳон ва Русия"),
        BotCommand(command="language", description="🌐 Иваз кардани забон / Язык")
    ]
    await bot.set_my_commands(commands)

@dp.message(CommandStart())
async def cmd_start(message: types.Message, command: CommandObject):
    user_id = message.from_user.id
    cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    is_new_user = cursor.fetchone() is None
    get_user(user_id)

    if is_new_user and command.args and command.args.isdigit():
        inviter_id = int(command.args)
        if inviter_id != user_id:
            cursor.execute("SELECT user_id, lang, referrals, vip_until FROM users WHERE user_id = ?", (inviter_id,))
            inviter = cursor.fetchone()
            if inviter:
                new_refs = inviter[2] + 1
                cursor.execute("UPDATE users SET invited_by = ? WHERE user_id = ?", (inviter_id, user_id))
                cursor.execute("UPDATE users SET referrals = ? WHERE user_id = ?", (new_refs, inviter_id))
                conn.commit()
                inv_lang = LANGUAGES.get(inviter[1], LANGUAGES["tg"])
                if new_refs >= REFERRAL_TARGET and inviter[3] < int(time.time()):
                    vip_expiry = int(time.time()) + (30 * 24 * 3600)
                    cursor.execute("UPDATE users SET vip_until = ? WHERE user_id = ?", (vip_expiry, inviter_id))
                    conn.commit()
                    try:
                        await bot.send_message(inviter_id, inv_lang["vip_unlocked"], parse_mode="HTML")
                    except Exception:
                        pass
                else:
                    try:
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
        "🌍 <b>Забонро интихоб кунед / Выберите язык:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )

@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if ADMIN_ID and str(message.from_user.id) == str(ADMIN_ID):
        cursor.execute("SELECT COUNT(*), SUM(searches_used), SUM(referrals) FROM users")
        total_u, total_s, total_r = cursor.fetchone()
        await message.answer(
            f"📊 <b>Омори бот:</b>\n\n"
            f"👥 Ҳамаи корбарон: <b>{total_u or 0}</b>\n"
            f"🔍 Ҷустуҷӯҳои анҷомшуда: <b>{total_s or 0}</b>\n"
            f"🔗 Даъватҳо (Реферал): <b>{total_r or 0}</b>",
            parse_mode="HTML"
        )

@dp.callback_query(F.data == "open_langs")
async def cb_open_langs(callback: types.CallbackQuery):
    await callback.message.answer(
        "🌍 <b>Забонро интихоб кунед / Выберите язык:</b>",
        parse_mode="HTML",
        reply_markup=get_lang_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("lang_"))
async def set_language(callback: types.CallbackQuery):
    lang_code = callback.data.split("_", 1)[1]
    if lang_code not in LANGUAGES:
        await callback.answer("Забон дастрас нест.", show_alert=True)
        return
    user_id = callback.from_user.id
    get_user(user_id)
    cursor.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang_code, user_id))
    conn.commit()
    await callback.message.edit_text(LANGUAGES[lang_code]["ready"], parse_mode="HTML")

def _youtube_video_id(url: str):
    """Return a YouTube video ID for common watch, short and embed URLs."""
    try:
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(url)
        host = (parsed.netloc or "").lower()
        if host.endswith("youtu.be"):
            return parsed.path.strip("/").split("/")[0] or None
        if "youtube.com" in host:
            if parsed.path == "/watch":
                return parse_qs(parsed.query).get("v", [None])[0]
            parts = [x for x in parsed.path.split("/") if x]
            if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live"):
                return parts[1]
    except Exception:
        pass
    return None


def is_safe_public_url(url: str) -> bool:
    """Reject non-web schemes and local/private network destinations."""
    from urllib.parse import urlparse
    import ipaddress
    import socket
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        host = parsed.hostname.lower().rstrip(".")
        if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
            return False
        try:
            addresses = {ipaddress.ip_address(host)}
        except ValueError:
            addresses = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, None)}
        return bool(addresses) and all(addr.is_global for addr in addresses)
    except Exception:
        return False


def extract_link_metadata(url: str) -> str:
    """Collect public metadata without requiring a video download."""
    texts = []
    # yt-dlp can extract metadata from many public YouTube/TikTok/Instagram URLs.
    try:
        ydl_opts = {
            "quiet": True, "no_warnings": True, "skip_download": True,
            "noplaylist": True, "socket_timeout": 12, "extractor_retries": 1,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if info:
            for key in ("title", "description", "uploader", "channel", "artist"):
                value = info.get(key)
                if value:
                    texts.append(str(value)[:1200])
            if info.get("webpage_url"):
                url = info["webpage_url"]
    except Exception as exc:
        logging.info("yt-dlp metadata extraction unavailable: %s", exc)

    # YouTube Data API provides structured metadata for public videos.
    video_id = _youtube_video_id(url)
    if video_id and YOUTUBE_API_KEY:
        try:
            response = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet", "id": video_id, "key": YOUTUBE_API_KEY},
                timeout=8,
            )
            response.raise_for_status()
            entries = response.json().get("items", [])
            if entries:
                snippet = entries[0].get("snippet", {})
                for key in ("title", "description", "channelTitle"):
                    if snippet.get(key):
                        texts.append(str(snippet[key])[:1200])
        except Exception as exc:
            logging.warning("YouTube metadata API error: %s", exc)

    # Open Graph fallback for sites exposing public page metadata.
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36"}
        response = requests.get(url, headers=headers, timeout=8, allow_redirects=True)
        page = response.text[:500000]
        patterns = [
            r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)',
            r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)',
            r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)',
            r'<title[^>]*>(.*?)</title>',
        ]
        for pattern in patterns:
            match = re.search(pattern, page, re.IGNORECASE | re.DOTALL)
            if match:
                texts.append(html.unescape(re.sub(r"\s+", " ", match.group(1))).strip()[:1200])
    except Exception as exc:
        logging.info("Open Graph metadata unavailable: %s", exc)

    return " | ".join(dict.fromkeys(x for x in texts if x))[:5000]


def download_video_from_url(url: str, output_path: str) -> bool:
    """Download a small public clip if permitted; metadata-only is the fallback."""
    output_root, _ = os.path.splitext(output_path)
    try:
        ydl_opts = {
            "format": "best[filesize<35M]/best[height<=720]/best",
            "outtmpl": output_root + ".%(ext)s",
            "merge_output_format": "mp4", "max_filesize": 35 * 1024 * 1024,
            "quiet": True, "no_warnings": True, "noplaylist": True,
            "socket_timeout": 20, "retries": 1, "fragment_retries": 1,
            "http_headers": {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36"},
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        for ext in ("mp4", "mkv", "webm", "mov"):
            candidate = output_root + "." + ext
            if os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
                if candidate != output_path:
                    os.replace(candidate, output_path)
                return True
        return False
    except Exception as exc:
        logging.warning("yt-dlp download unavailable; continuing with metadata: %s", exc)
        return False


def _video_duration_seconds(video_path: str) -> float:
    """Read duration with ffprobe; return 0 when ffprobe is unavailable."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", video_path],
            capture_output=True, text=True, timeout=12, check=False
        )
        return max(0.0, float((result.stdout or "").strip()))
    except (FileNotFoundError, ValueError, subprocess.TimeoutExpired, OSError):
        return 0.0


def _extract_video_frames(video_path: str, max_frames: int = 8):
    """Extract representative frames spread across the clip, not just its first seconds."""
    duration = _video_duration_seconds(video_path)
    if duration > 1:
        # Sample from 5% to 95%; avoid title cards/black opening and ending frames.
        fractions = [0.05, 0.16, 0.28, 0.40, 0.52, 0.64, 0.78, 0.92]
        timestamps = sorted({max(0.0, min(duration - 0.15, duration * f)) for f in fractions[:max_frames]})
    else:
        timestamps = [0.5, 2.0, 5.0, 8.0]

    frame_paths = []
    for idx, seconds in enumerate(timestamps):
        img_path = f"{video_path}_sample_{idx}.jpg"
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-ss", str(seconds), "-i", video_path,
                 "-frames:v", "1", "-q:v", "5", "-vf", "scale='min(900,iw)':-2", img_path],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=18, check=False
            )
            if os.path.isfile(img_path) and os.path.getsize(img_path) > 1000:
                frame_paths.append(img_path)
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
            logging.warning("Frame extraction stopped: %s", exc)
            break
    return frame_paths


def _gemini_movie_identification(frame_paths, meta_text: str, attempt: int) -> str:
    """Ask Gemini to identify a title from visual evidence; never force a fabricated answer."""
    if attempt == 0:
        chosen = frame_paths
        strategy = "Inspect all supplied frames and identify the film from actors, scenes, costumes, setting and visual clues."
    elif attempt == 1:
        chosen = frame_paths[::2] or frame_paths
        strategy = "Re-check a different spread of frames. Look for background details, faces, distinctive props and scene continuity. Do not repeat an unsupported guess."
    else:
        chosen = frame_paths[1::2] or frame_paths
        strategy = "Make an independent second-pass identification. Consider international cinema and TV series, not only Hollywood. Use metadata only as supporting evidence, never as proof."

    contents = []
    for fp in chosen[:8]:
        try:
            with open(fp, "rb") as f:
                contents.append(genai_types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))
        except OSError:
            continue
    prompt = (
        "You are a careful film and television identification assistant. " + strategy + "\n"
        f"Public link metadata (may be misleading): {meta_text[:4500]}\n\n"
        "Identify the most likely movie or TV series shown in the images. Search your learned knowledge across countries/languages. "
        "Do not identify the social-media creator or soundtrack as the film. Do not infer a title only from generic scenery. "
        "If visual evidence is insufficient or multiple titles remain plausible, output exactly NOT_FOUND. "
        "If reasonably confident, output ONLY: official English title | release year. No explanation, no markdown."
    )
    contents.append(prompt)
    result = call_gemini_with_fallback(contents)
    if not result:
        return "NOT_FOUND"
    result = re.sub(r"[\r\n`*]", " ", result).strip()
    if "NOT_FOUND" in result.upper():
        return "NOT_FOUND"
    # Prevent the model's explanations from being treated as a TMDB search query.
    result = result.split("\n")[0].strip()[:160]
    return result if len(result) >= 2 else "NOT_FOUND"


def identify_from_video_or_text(video_path: str = None, meta_text: str = "") -> str:
    """Multi-pass Gemini Vision recognition using frames sampled across the whole clip."""
    frame_paths = []
    try:
        if video_path and os.path.isfile(video_path):
            frame_paths = _extract_video_frames(video_path, max_frames=8)

        # Try the visual evidence more than once with different frame groups.
        if frame_paths:
            for attempt in range(3):
                answer = _gemini_movie_identification(frame_paths, meta_text, attempt)
                if answer != "NOT_FOUND":
                    return answer

        # If a site blocks video download, make a metadata-only attempt as a last resort.
        if meta_text:
            prompt = (
                "Try to infer whether this public video metadata clearly names a movie or TV series. "
                "Metadata can be misleading. Return ONLY 'Title | Year' when it explicitly and reliably identifies the film; "
                "otherwise return exactly NOT_FOUND. Do not invent a title.\n" + meta_text[:4500]
            )
            answer = call_gemini_with_fallback([prompt])
            if answer and "NOT_FOUND" not in answer.upper():
                return re.sub(r"[\r\n`*]", " ", answer).strip()[:160]
        return "NOT_FOUND"
    finally:
        for fp in frame_paths:
            try:
                os.remove(fp)
            except OSError:
                pass


def translate_movie_card(orig_title: str, year: str, overview_en: str, target_lang: str) -> dict:
    prompt = (
        f"Translate and adapt this movie info into {target_lang} language. Return ONLY valid JSON with keys 'title', 'summary', 'recommend'.\n"
        f"Movie: {orig_title} ({year})\n"
        f"Overview: {overview_en}\n"
        f"Rules: 'summary' should be 2-3 engaging sentences in {target_lang} explaining what the movie is about. "
        f"'recommend' should be 1 enthusiastic sentence in {target_lang} recommending why to watch it."
    )
    raw = call_gemini_with_fallback([prompt])
    if raw:
        try:
            cleaned = re.sub(r"^```json|```$", "", raw, flags=re.MULTILINE).strip()
            return json.loads(cleaned)
        except Exception:
            pass
    return {"title": orig_title, "summary": overview_en, "recommend": ""}

def search_tmdb_list(query: str, lang_tmdb: str):
    url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&query={requests.utils.quote(query)}&language={lang_tmdb}"
    try:
        res = requests.get(url, timeout=10).json()
        items = [
            x for x in res.get("results", [])
            if x.get("media_type") in ["movie", "tv"] and x.get("poster_path")
        ]
        return items[:10]
    except Exception:
        return []

def expand_query_with_ai(user_query: str) -> str:
    prompt = (
        f"User searched for movie/series: '{user_query}'. "
        "If this is a general keyword, foreign title, or description (like 'динозавр', 'филми турки', 'кино про космос'), "
        "reply ONLY with the best single English search keyword or famous English movie title (e.g., 'Dinosaur' or 'Jurassic Park'). "
        "Otherwise reply with the clean title only."
    )
    res = call_gemini_with_fallback([prompt])
    return res if res and "NOT_FOUND" not in res else user_query

def get_youtube_watch_url(orig_title: str, year: str, dub_lang: str) -> str:
    query = f"{orig_title} {year} {dub_lang} full movie trailer"
    if YOUTUBE_API_KEY:
        try:
            yt_api = (
                f"https://www.googleapis.com/youtube/v3/search?part=snippet&type=video&maxResults=1"
                f"&q={requests.utils.quote(query)}&key={YOUTUBE_API_KEY}"
            )
            data = requests.get(yt_api, timeout=8).json()
            items = data.get("items", [])
            if items:
                vid_id = items[0]["id"]["videoId"]
                return f"https://www.youtube.com/watch?v={vid_id}"
        except Exception as e:
            logging.warning(f"YouTube API error: {e}")
    return f"https://www.youtube.com/results?search_query={requests.utils.quote(query)}"

def fetch_daily_news(lang_code: str, ai_lang: str):
    today_str = datetime.now().strftime("%Y-%m-%d")
    cache_key = f"{today_str}_{lang_code}"
    if cache_key in NEWS_CACHE_MEM:
        return NEWS_CACHE_MEM[cache_key]

    cursor.execute("SELECT news_json FROM cache_news WHERE cache_key = ?", (cache_key,))
    row = cursor.fetchone()
    if row:
        data = json.loads(row[0])
        NEWS_CACHE_MEM[cache_key] = data
        return data

    # Гирифтани ахбори Русия ва ҷаҳон аз Google News RSS
    rss_urls = [
        "https://news.google.com/rss?hl=ru&gl=RU&ceid=RU:ru",
        "https://news.google.com/rss/headlines/section/topic/WORLD?hl=ru&gl=RU&ceid=RU:ru"
    ]
    raw_items = []
    for r_url in rss_urls:
        try:
            r = requests.get(r_url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:6]:
                title_el = item.find("title")
                link_el = item.find("link")
                if title_el is not None and link_el is not None:
                    raw_items.append({
                        "orig_title": title_el.text,
                        "link": link_el.text
                    })
        except Exception as e:
            logging.warning(f"RSS fetch error: {e}")

    raw_items = raw_items[:10]
    if not raw_items:
        return []

    titles_block = "\n".join([f"{i+1}. {it['orig_title']}" for i, it in enumerate(raw_items)])
    prompt = (
        f"Translate and summarize these 10 world & Russia news headlines into {ai_lang}. "
        f"Return ONLY a valid JSON list of objects with keys 'title' and 'summary' (2 short sentences each).\n{titles_block}"
    )
    translated = []
    raw_ai = call_gemini_with_fallback([prompt])
    if raw_ai:
        try:
            cleaned = re.sub(r"^```json|```$", "", raw_ai, flags=re.MULTILINE).strip()
            translated = json.loads(cleaned)
        except Exception:
            translated = []

    final_news = []
    for idx, it in enumerate(raw_items):
        t_obj = translated[idx] if idx < len(translated) else {}
        img_url = None
        try:
            page = requests.get(it["link"], timeout=6, allow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
            m_img = re.search(r'<meta property="og:image" content="([^"]+)"', page.text)
            if m_img and m_img.group(1).startswith("http"):
                img_url = m_img.group(1)
        except Exception:
            pass

        final_news.append({
            "title": t_obj.get("title", it["orig_title"]),
            "summary": t_obj.get("summary", it["orig_title"]),
            "link": it["link"],
            "image": img_url
        })

    cursor.execute("INSERT OR REPLACE INTO cache_news (cache_key, news_json) VALUES (?, ?)", (cache_key, json.dumps(final_news)))
    conn.commit()
    NEWS_CACHE_MEM[cache_key] = final_news
    return final_news

@dp.message(Command("trending"))
async def cmd_trending(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    wait_msg = await message.answer(lang_data["wait"])
    url = f"https://api.themoviedb.org/3/trending/all/week?api_key={TMDB_API_KEY}&language={lang_data['tmdb']}"
    try:
        res = requests.get(url, timeout=10).json()
        items = [x for x in res.get("results", []) if x.get("media_type") in ["movie", "tv"] and x.get("poster_path")][:10]
        if not items:
            await wait_msg.edit_text(lang_data["not_found"])
            return

        kb_rows = []
        for it in items:
            t = it.get("title") or it.get("name")
            y = (it.get("release_date") or it.get("first_air_date") or "")[:4]
            m_type = it.get("media_type", "movie")
            m_id = it.get("id")
            kb_rows.append([InlineKeyboardButton(text=f"🔥 {t} ({y})", callback_data=f"pick_{m_type}_{m_id}")])
        kb_rows.append([InlineKeyboardButton(text=lang_data["lang_btn"], callback_data="open_langs")])

        await wait_msg.edit_text(
            lang_data["trending_title"],
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows)
        )
    except Exception:
        await wait_msg.edit_text(lang_data["not_found"])

@dp.message(Command("news"))
async def cmd_news(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    wait_msg = await message.answer(lang_data["wait"])
    news_list = await asyncio.to_thread(fetch_daily_news, lang_code, lang_data["ai_lang"])
    if not news_list:
        await wait_msg.edit_text(lang_data["not_found"])
        return

    today_str = datetime.now().strftime("%d.%m.%Y")
    kb_rows = []
    for idx, item in enumerate(news_list):
        short_t = item["title"][:55] + ("..." if len(item["title"]) > 55 else "")
        kb_rows.append([InlineKeyboardButton(text=f"📰 {short_t}", callback_data=f"readnews_{idx}")])
    kb_rows.append([InlineKeyboardButton(text=lang_data["lang_btn"], callback_data="open_langs")])

    await wait_msg.edit_text(
        lang_data["news_title"].format(date=today_str),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows)
    )

@dp.callback_query(F.data.startswith("readnews_"))
async def cb_read_news(callback: types.CallbackQuery):
    idx = int(callback.data.split("_")[1])
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    news_list = await asyncio.to_thread(fetch_daily_news, lang_code, lang_data["ai_lang"])
    if idx >= len(news_list):
        await callback.answer()
        return

    item = news_list[idx]
    bot_username = (await bot.get_me()).username
    caption = (
        f"📰 <b>{html.escape(item['title'])}</b>\n\n"
        f"{html.escape(item['summary'])}\n\n"
        f"🤖 <i>via @{bot_username}</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=lang_data["read_news"], url=item["link"])],
        [InlineKeyboardButton(text=lang_data["lang_btn"], callback_data="open_langs")]
    ])

    await callback.answer()
    if item.get("image"):
        try:
            await callback.message.answer_photo(photo=item["image"], caption=caption, parse_mode="HTML", reply_markup=kb)
            return
        except Exception:
            pass
    await callback.message.answer(caption, parse_mode="HTML", reply_markup=kb)

async def send_movie_card(chat_id: int, info: dict, lang_code: str, selected_dub: str = None):
    lang_data = LANGUAGES[lang_code]
    orig_title = info.get("original_title") or info.get("original_name") or info.get("title") or info.get("name")
    year = (info.get("release_date") or info.get("first_air_date") or "")[:4]
    rating = round(info.get("vote_average", 0), 1)
    overview_en = info.get("overview") or "A captivating story worth watching."
    media_type = info.get("media_type", "movie")
    tmdb_id = info.get("id")

    localized = await asyncio.to_thread(translate_movie_card, orig_title, year, overview_en[:300], lang_data["ai_lang"])
    title_local = localized.get("title") or info.get("title") or orig_title
    summary_local = localized.get("summary") or overview_en[:280]
    recommend_local = localized.get("recommend") or lang_data["recommend"]

    poster_url = f"https://image.tmdb.org/t/p/w500{info.get('poster_path')}"
    bot_username = (await bot.get_me()).username

    caption = (
        f"🎬 <b>{html.escape(title_local)}</b> ({html.escape(orig_title)}, {year})\n"
        f"⭐️ <b>IMDb / TMDB:</b> {rating}/10\n\n"
        f"<b>{ABOUT_LABELS.get(lang_code, ABOUT_LABELS['tg'])}</b>\n{html.escape(summary_local)}\n\n"
        f"{html.escape(recommend_local)}\n\n"
        f"{lang_data['choose_dub']}\n"
        f"🤖 <i>via @{bot_username}</i>"
    )

    kb_rows = []
    if selected_dub:
        watch_url = await asyncio.to_thread(get_youtube_watch_url, orig_title, year, selected_dub)
        kb_rows.append([InlineKeyboardButton(text=f"{lang_data['watch_btn']} ({selected_dub})", url=watch_url)])

    dub_row = []
    for label, dub_code in DUB_OPTIONS:
        dub_row.append(InlineKeyboardButton(text=label, callback_data=f"dub_{media_type}_{tmdb_id}_{dub_code}"))
        if len(dub_row) == 3:
            kb_rows.append(dub_row)
            dub_row = []
    if dub_row:
        kb_rows.append(dub_row)

    tmdb_url = f"https://www.themoviedb.org/{media_type}/{tmdb_id}"
    kb_rows.append([
        InlineKeyboardButton(text=lang_data["parts_btn"], callback_data=f"parts_{media_type}_{tmdb_id}"),
        InlineKeyboardButton(text=lang_data["info_btn"], url=tmdb_url)
    ])
    kb_rows.append([InlineKeyboardButton(text=lang_data["lang_btn"], callback_data="open_langs")])

    await bot.send_photo(
        chat_id=chat_id,
        photo=poster_url,
        caption=caption,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows)
    )

@dp.callback_query(F.data.startswith("pick_"))
async def cb_pick_movie(callback: types.CallbackQuery):
    _, media_type, tmdb_id = callback.data.split("_")
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"

    await callback.answer()
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}?api_key={TMDB_API_KEY}&language=en-US"
    info = requests.get(url, timeout=10).json()
    info["media_type"] = media_type
    if info.get("poster_path"):
        await send_movie_card(callback.message.chat.id, info, lang_code)

@dp.callback_query(F.data.startswith("dub_"))
async def cb_select_dub(callback: types.CallbackQuery):
    _, media_type, tmdb_id, dub_code = callback.data.split("_")
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"

    await callback.answer()
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}?api_key={TMDB_API_KEY}&language=en-US"
    info = requests.get(url, timeout=10).json()
    info["media_type"] = media_type
    if info.get("poster_path"):
        await send_movie_card(callback.message.chat.id, info, lang_code, selected_dub=dub_code)

@dp.callback_query(F.data.startswith("parts_"))
async def cb_show_parts(callback: types.CallbackQuery):
    _, media_type, tmdb_id = callback.data.split("_")
    user_id = callback.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    await callback.answer()
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}?api_key={TMDB_API_KEY}&language={lang_data['tmdb']}"
    data = requests.get(url, timeout=10).json()

    kb_rows = []
    if media_type == "tv" and data.get("seasons"):
        for s in data["seasons"]:
            s_num = s.get("season_number")
            s_name = s.get("name")
            yt_q = f"{data.get('original_name')} Season {s_num}"
            yt_u = f"https://www.youtube.com/results?search_query={requests.utils.quote(yt_q)}"
            kb_rows.append([InlineKeyboardButton(text=f"📺 {s_name}", url=yt_u)])
    elif media_type == "movie" and data.get("belongs_to_collection"):
        col_id = data["belongs_to_collection"]["id"]
        col_data = requests.get(
            f"https://api.themoviedb.org/3/collection/{col_id}?api_key={TMDB_API_KEY}&language={lang_data['tmdb']}",
            timeout=10
        ).json()
        for part in col_data.get("parts", []):
            p_title = part.get("title")
            p_year = (part.get("release_date") or "")[:4]
            p_id = part.get("id")
            kb_rows.append([InlineKeyboardButton(text=f"🎬 {p_title} ({p_year})", callback_data=f"pick_movie_{p_id}")])

    if not kb_rows:
        orig_t = data.get("original_title") or data.get("original_name") or ""
        related = search_tmdb_list(orig_t, lang_data["tmdb"])
        for rel in related[:5]:
            rt = rel.get("title") or rel.get("name")
            ry = (rel.get("release_date") or rel.get("first_air_date") or "")[:4]
            rm = rel.get("media_type", "movie")
            rid = rel.get("id")
            kb_rows.append([InlineKeyboardButton(text=f"🎬 {rt} ({ry})", callback_data=f"pick_{rm}_{rid}")])

    kb_rows.append([InlineKeyboardButton(text=lang_data["lang_btn"], callback_data="open_langs")])
    await callback.message.answer(
        lang_data["choose_movie"],
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows)
    )

@dp.message(F.video | F.text)
async def handle_main_input(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    lang_code = user[1] if user[1] in LANGUAGES else "tg"
    lang_data = LANGUAGES[lang_code]

    searches_used, referrals, vip_until = user[2], user[3], user[5]
    if searches_used >= 3 and vip_until <= int(time.time()):
        bot_username = (await bot.get_me()).username
        await message.answer(
            lang_data["limit"].format(refs=referrals),
            parse_mode="HTML",
            reply_markup=get_share_keyboard(user_id, bot_username, lang_data)
        )
        return

    status_msg = await message.answer(lang_data["wait"])
    video_file = f"temp_{user_id}_{message.message_id}.mp4"

    try:
        items = []

        # 1. Агар худи видео фиристода шавад
        if message.video:
            file = await bot.get_file(message.video.file_id)
            await bot.download_file(file.file_path, video_file)
            detected_query = await asyncio.to_thread(identify_from_video_or_text, video_file, "")
            if detected_query and "NOT_FOUND" not in detected_query:
                items = await asyncio.to_thread(search_tmdb_list, detected_query, lang_data["tmdb"])

        # 2. Агар силка фиристода шавад (TikTok, Instagram, YouTube, Telegram)
        elif message.text and ("http://" in message.text or "https://" in message.text):
            url = [w for w in message.text.split() if w.startswith("http")][0]
            if not is_safe_public_url(url):
                await status_msg.edit_text(lang_data["not_found"])
                return
            cursor.execute("SELECT movie_query FROM cache_links WHERE url_key = ?", (url,))
            cached = cursor.fetchone()
            if cached:
                detected_query = cached[0]
            else:
                meta_text = await asyncio.to_thread(extract_link_metadata, url)
                downloaded = await asyncio.to_thread(download_video_from_url, url, video_file)
                detected_query = await asyncio.to_thread(
                    identify_from_video_or_text,
                    video_file if downloaded else None,
                    meta_text
                )
                if detected_query and "NOT_FOUND" not in detected_query:
                    cursor.execute(
                        "INSERT OR REPLACE INTO cache_links (url_key, movie_query, created_at) VALUES (?, ?, ?)",
                        (url, detected_query, int(time.time()))
                    )
                    conn.commit()

            if detected_query and "NOT_FOUND" not in detected_query:
                items = await asyncio.to_thread(search_tmdb_list, detected_query, lang_data["tmdb"])

        # 3. Агар номи кино ё сериал навишта шавад
        elif message.text and not message.text.startswith("/"):
            user_text = message.text.strip()
            items = await asyncio.to_thread(search_tmdb_list, user_text, lang_data["tmdb"])
            if not items:
                expanded = await asyncio.to_thread(expand_query_with_ai, user_text)
                items = await asyncio.to_thread(search_tmdb_list, expanded, lang_data["tmdb"])

        if not items:
            await status_msg.edit_text(lang_data["not_found"])
            return

        cursor.execute("UPDATE users SET searches_used = searches_used + 1 WHERE user_id = ?", (user_id,))
        conn.commit()

        await status_msg.delete()

        # Агар як кино бошад мустақиман мебарорад; агар якчанд қисм/кино бошад, рӯйхати фароянда мебарорад
        if len(items) == 1:
            await send_movie_card(message.chat.id, items[0], lang_code)
        else:
            kb_rows = []
            for it in items:
                t = it.get("title") or it.get("name")
                y = (it.get("release_date") or it.get("first_air_date") or "")[:4]
                m_type = it.get("media_type", "movie")
                m_id = it.get("id")
                kb_rows.append([InlineKeyboardButton(text=f"🎬 {t} ({y})", callback_data=f"pick_{m_type}_{m_id}")])
            kb_rows.append([InlineKeyboardButton(text=lang_data["lang_btn"], callback_data="open_langs")])

            await message.answer(
                lang_data["choose_movie"],
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows)
            )

    except Exception as e:
        logging.error(f"Main handler error: {e}")
        await status_msg.edit_text(lang_data["not_found"])
    finally:
        if os.path.exists(video_file):
            os.remove(video_file)

async def health_check(request):
    return web.Response(text="Kinoyob Bot is Live 24/7!")

async def main():
    app = web.Application()
    app.router.add_get("/", health_check)
    app.router.add_get("/health", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logging.info("Health server is listening on port %s", port)

    try:
        await setup_bot_commands()
        await bot.delete_webhook(drop_pending_updates=True)
        logging.info("Telegram bot polling has started")
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types()
        )
    finally:
        await runner.cleanup()
        await bot.session.close()
        conn.close()

if __name__ == "__main__":
    asyncio.run(main())
