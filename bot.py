# CineFinder — single-file Telegram movie & series finder
# Render: Build: pip install -r requirements.txt | Start: python bot.py
# Required env: BOT_TOKEN, TMDB_API_KEY, GEMINI_API_KEY
# Optional env: GEMINI_MODEL=gemini-3.5-flash, MAX_VIDEO_MB=18

import asyncio
import html
import logging
import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import cv2
import httpx
from PIL import Image, ImageDraw, ImageFont
from google import genai
from google.genai import types
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton, FSInputFile,
)

# ----------------------------- Configuration -----------------------------
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cinefinder")
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip()
MAX_VIDEO_MB = max(5, min(int(os.getenv("MAX_VIDEO_MB", "18")), 18))
DB_PATH = os.getenv("DATABASE_PATH", "cinefinder.sqlite3")
POSTER_DIR = Path("/tmp/cinefinder")
POSTER_DIR.mkdir(parents=True, exist_ok=True)
WELCOME_IMAGE = POSTER_DIR / "welcome.jpg"

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add it in Render Environment Variables.")

# ----------------------------- Languages ----------------------------------
LANGUAGES = [
    ("tg", "🇹🇯 Тоҷикӣ"), ("fa", "🇮🇷 فارسی"), ("ru", "🇷🇺 Русский"),
    ("en", "🇬🇧 English"), ("tr", "🇹🇷 Türkçe"), ("ar", "🇸🇦 العربية"),
    ("ur", "🇵🇰 اردو"), ("ko", "🇰🇷 한국어"), ("zh", "🇨🇳 中文"),
    ("hi", "🇮🇳 हिन्दी"),
]

# Keep translations concise and natural; fallback to Tajik for any missing key.
TXT = {
"tg": {
"welcome": "Салом! Хуш омадед ба <b>CineFinder</b> 🎬\n\nМан ёвари ҷустуҷӯи филм ва сериал ҳастам. Метавонед номи филм, акс/скриншот, видеои кӯтоҳ ё пайванди дастрасро фиристед.\n\n✨ Филмҳои форсӣ, тоҷикӣ, туркӣ, кореягӣ, ҳиндӣ ва дигар кишварҳоро ҷустуҷӯ мекунем.\n\nАз меню оғоз кунед ё мустақиман мавод фиристед.",
"link":"🔗 Пайванди видео", "video":"📹 Фиристодани видео", "title":"🔎 Ҷустуҷӯ бо ном", "help_btn":"ℹ️ Роҳнамо", "lang_btn":"🌐 Забон", "fav_btn":"⭐ Дӯстдоштаҳо",
"help":"Номи филм/сериал, скриншот, видеои то {size} МБ ё пайванди YouTube, TikTok, Instagram ва Facebook-ро фиристед. Дастрасии видео аз пайванд кафолат дода намешавад: баъзе платформаҳо зеркашӣ/тамошоро маҳдуд мекунанд.",
"ask_link":"Пайванди видеоиро фиристед.", "ask_video":"Видеоро ҳамчун файл ё видео фиристед (то {size} МБ).", "ask_title":"Номи филм ё сериалро нависед.",
"searching":"🔎 Ҷустуҷӯ карда истодаам…", "not_found":"Натиҷа наёфтам. Номро бо имлои дигар нависед ё скриншот фиристед.", "choose":"Ин натиҷаҳо ёфт шуданд. Натиҷаи дурустро интихоб кунед:",
"service_error":"⚠️ Ҳоло ба яке аз хизматрасониҳо пайваст шуда натавонистам. Лутфан каме баъд такрор кунед.", "analyzing":"🧠 Кадрҳоро таҳлил карда истодаам…", "guess":"Эҳтимоли AI: <b>{name}</b>\nҲоло базаи филмҳоро месанҷам…", "unknown":"Лутфан ном, акс, видео ё пайванди дастрас фиристед.",
"link_fallback":"Ин платформа метавонад дастрасиро манъ кунад. Лутфан худи видеоро (то {size} МБ) ё як скриншоти равшан фиристед.", "too_big":"Ҳаҷми видео аз {size} МБ зиёд аст. Видеои кӯтоҳтар фиристед.", "not_sure":"Аз ин кадрҳо номи филмро бо боварии кофӣ муайян карда натавонистам. Скриншоти равшантар фиристед.",
"saved":"⭐ Ба дӯстдоштаҳо илова шуд.", "removed":"Аз дӯстдоштаҳо хориҷ шуд.", "empty":"Ҳоло рӯйхати дӯстдоштаҳо холӣ аст.", "favorites":"⭐ Филмҳои дӯстдоштаи шумо:", "google":"🌐 Ҷустуҷӯ дар Google", "youtube":"▶️ Ҷустуҷӯ дар YouTube", "tmdb":"🎬 Маълумоти филм", "save":"⭐ Нигоҳ доштан", "unsave":"💔 Хориҷ кардан", "country":"Кишвар", "year":"Сол", "rating":"Баҳо", "genres":"Жанр", "overview":"Тавсиф", "no_overview":"Тавсиф дастрас нест.", "language":"Забонро интихоб кунед:", "lang_saved":"Забони шумо иваз шуд.", "cancel":"Амал бекор шуд.", "video_caption":"Видео аз пайванд гирифта шуд."
},
"fa": {
"welcome":"سلام! به <b>CineFinder</b> خوش آمدید 🎬\n\nمن دستیار جستجوی فیلم و سریال هستم. نام فیلم، عکس/اسکرین‌شات، ویدیوی کوتاه یا لینک عمومی را بفرستید.\n\n✨ فیلم‌های ایرانی، تاجیکی، ترکی، کره‌ای، هندی و آثار کشورهای دیگر را جستجو می‌کنیم.",
"link":"🔗 لینک ویدیو","video":"📹 ارسال ویدیو","title":"🔎 جستجو با نام","help_btn":"ℹ️ راهنما","lang_btn":"🌐 زبان","fav_btn":"⭐ علاقه‌مندی‌ها",
"help":"نام فیلم، تصویر، ویدیوی حداکثر {size} مگابایت یا لینک YouTube، TikTok، Instagram و Facebook را بفرستید. دسترسی به ویدیو از لینک تضمین‌شده نیست.","ask_link":"لطفاً لینک ویدیو را بفرستید.","ask_video":"ویدیو را ارسال کنید (حداکثر {size} مگابایت).","ask_title":"نام فیلم یا سریال را بنویسید.","searching":"🔎 در حال جستجو…","not_found":"نتیجه‌ای پیدا نشد. املای دیگری را امتحان کنید یا تصویر بفرستید.","choose":"یکی از نتایج درست را انتخاب کنید:","service_error":"⚠️ سرویس موقتاً در دسترس نیست. کمی بعد دوباره تلاش کنید.","analyzing":"🧠 در حال تحلیل تصویر…","guess":"حدس هوش مصنوعی: <b>{name}</b>\nدر حال بررسی پایگاه فیلم…","unknown":"لطفاً نام، تصویر، ویدیو یا لینک عمومی بفرستید.","link_fallback":"ممکن است این پلتفرم دسترسی را محدود کرده باشد. خود ویدیو یا یک اسکرین‌شات بفرستید.","too_big":"حجم ویدیو نباید بیشتر از {size} مگابایت باشد.","not_sure":"نتوانستم فیلم را با اطمینان تشخیص دهم. تصویر واضح‌تری بفرستید.","saved":"⭐ به علاقه‌مندی‌ها اضافه شد.","removed":"از علاقه‌مندی‌ها حذف شد.","empty":"فهرست علاقه‌مندی‌ها خالی است.","favorites":"⭐ فیلم‌های موردعلاقه شما:","google":"🌐 جستجو در گوگل","youtube":"▶️ جستجو در یوتیوب","tmdb":"🎬 اطلاعات فیلم","save":"⭐ ذخیره","unsave":"💔 حذف","country":"کشور","year":"سال","rating":"امتیاز","genres":"ژانر","overview":"خلاصه","no_overview":"توضیحی موجود نیست.","language":"زبان را انتخاب کنید:","lang_saved":"زبان تغییر کرد.","cancel":"لغو شد.","video_caption":"ویدیو از لینک دریافت شد."
},
"ru": {"welcome":"Здравствуйте! Добро пожаловать в <b>CineFinder</b> 🎬\n\nОтправьте название фильма, скриншот, короткое видео или публичную ссылку. Ищем фильмы и сериалы со всего мира.","link":"🔗 Ссылка на видео","video":"📹 Отправить видео","title":"🔎 Поиск по названию","help_btn":"ℹ️ Помощь","lang_btn":"🌐 Язык","fav_btn":"⭐ Избранное","help":"Отправьте название, изображение, видео до {size} МБ или ссылку YouTube/TikTok/Instagram/Facebook. Доступ к видео по ссылке не гарантирован.","ask_link":"Отправьте ссылку на видео.","ask_video":"Отправьте видео до {size} МБ.","ask_title":"Введите название фильма или сериала.","searching":"🔎 Ищу…","not_found":"Ничего не найдено. Попробуйте другое написание или отправьте скриншот.","choose":"Выберите подходящий результат:","service_error":"⚠️ Сервис временно недоступен. Попробуйте позже.","analyzing":"🧠 Анализирую кадры…","guess":"Предположение ИИ: <b>{name}</b>\nПроверяю базу фильмов…","unknown":"Отправьте название, фото, видео или публичную ссылку.","link_fallback":"Платформа могла ограничить доступ. Отправьте сам файл или скриншот.","too_big":"Видео должно быть меньше {size} МБ.","not_sure":"Не удалось уверенно определить фильм. Пришлите более чёткий кадр.","saved":"⭐ Добавлено в избранное.","removed":"Удалено из избранного.","empty":"Избранное пока пусто.","favorites":"⭐ Ваше избранное:","google":"🌐 Искать в Google","youtube":"▶️ Искать на YouTube","tmdb":"🎬 Информация о фильме","save":"⭐ Сохранить","unsave":"💔 Удалить","country":"Страна","year":"Год","rating":"Рейтинг","genres":"Жанр","overview":"Описание","no_overview":"Описание недоступно.","language":"Выберите язык:","lang_saved":"Язык изменён.","cancel":"Отменено.","video_caption":"Видео получено по ссылке."},
"en": {"welcome":"Hello! Welcome to <b>CineFinder</b> 🎬\n\nSend a movie or series title, screenshot, short video, or a publicly accessible link. Discover films and series from around the world.","link":"🔗 Video link","video":"📹 Send video","title":"🔎 Search by title","help_btn":"ℹ️ Help","lang_btn":"🌐 Language","fav_btn":"⭐ Favorites","help":"Send a title, image, video up to {size} MB, or a YouTube/TikTok/Instagram/Facebook link. Link access is not guaranteed.","ask_link":"Send the video link.","ask_video":"Send a video up to {size} MB.","ask_title":"Type the movie or series title.","searching":"🔎 Searching…","not_found":"No results. Try another spelling or send a screenshot.","choose":"Choose the matching result:","service_error":"⚠️ A service is temporarily unavailable. Please try again later.","analyzing":"🧠 Analyzing frames…","guess":"AI guess: <b>{name}</b>\nChecking the movie database…","unknown":"Send a title, photo, video, or public link.","link_fallback":"The platform may block access. Please upload the video or send a screenshot.","too_big":"Video must be under {size} MB.","not_sure":"I could not identify the title confidently. Please send a clearer frame.","saved":"⭐ Added to favorites.","removed":"Removed from favorites.","empty":"Your favorites list is empty.","favorites":"⭐ Your favorites:","google":"🌐 Search Google","youtube":"▶️ Search YouTube","tmdb":"🎬 Movie details","save":"⭐ Save","unsave":"💔 Remove","country":"Country","year":"Year","rating":"Rating","genres":"Genre","overview":"Overview","no_overview":"No overview available.","language":"Choose your language:","lang_saved":"Your language has been updated.","cancel":"Cancelled.","video_caption":"Video retrieved from link."},
}
# Fill remaining languages with a useful localized welcome/menu and English fallback strings.
EXTRA = {
"tr": ("Merhaba! <b>CineFinder</b>'a hoş geldiniz 🎬\nFilm/dizi adı, ekran görüntüsü, kısa video veya herkese açık bağlantı gönderin.","🔗 Video bağlantısı","📹 Video gönder","🔎 Ada göre ara","ℹ️ Yardım","🌐 Dil","⭐ Favoriler"),
"ar": ("مرحباً بك في <b>CineFinder</b> 🎬\nأرسل اسم فيلم أو صورة أو فيديو قصيراً أو رابطاً عاماً للبحث.","🔗 رابط فيديو","📹 إرسال فيديو","🔎 البحث بالاسم","ℹ️ مساعدة","🌐 اللغة","⭐ المفضلة"),
"ur": ("<b>CineFinder</b> میں خوش آمدید 🎬\nفلم کا نام، تصویر، مختصر ویڈیو یا عوامی لنک بھیجیں۔","🔗 ویڈیو لنک","📹 ویڈیو بھیجیں","🔎 نام سے تلاش","ℹ️ مدد","🌐 زبان","⭐ پسندیدہ"),
"ko": ("<b>CineFinder</b>에 오신 것을 환영합니다 🎬\n영화 제목, 스크린샷, 짧은 영상 또는 공개 링크를 보내세요.","🔗 동영상 링크","📹 동영상 보내기","🔎 제목 검색","ℹ️ 도움말","🌐 언어","⭐ 즐겨찾기"),
"zh": ("欢迎使用 <b>CineFinder</b> 🎬\n发送电影名称、截图、短视频或公开链接进行搜索。","🔗 视频链接","📹 发送视频","🔎 按名称搜索","ℹ️ 帮助","🌐 语言","⭐ 收藏"),
"hi": ("<b>CineFinder</b> में आपका स्वागत है 🎬\nफ़िल्म का नाम, स्क्रीनशॉट, छोटा वीडियो या सार्वजनिक लिंक भेजें।","🔗 वीडियो लिंक","📹 वीडियो भेजें","🔎 नाम से खोजें","ℹ️ सहायता","🌐 भाषा","⭐ पसंदीदा"),
}
for code, vals in EXTRA.items():
    welcome, link, video, title, help_btn, lang_btn, fav_btn = vals
    TXT[code] = dict(TXT["en"])
    TXT[code].update({"welcome":welcome,"link":link,"video":video,"title":title,"help_btn":help_btn,"lang_btn":lang_btn,"fav_btn":fav_btn})

TMDB_LANG = {"tg":"en-US", "fa":"fa-IR", "ru":"ru-RU", "en":"en-US", "tr":"tr-TR", "ar":"ar-SA", "ur":"ur-PK", "ko":"ko-KR", "zh":"zh-CN", "hi":"hi-IN"}

# ----------------------------- Database -----------------------------------
@contextmanager
def db_conn():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, lang TEXT NOT NULL DEFAULT 'tg')")
        conn.execute("CREATE TABLE IF NOT EXISTS favorites (user_id INTEGER NOT NULL, media_type TEXT NOT NULL, item_id INTEGER NOT NULL, title TEXT NOT NULL, PRIMARY KEY(user_id, media_type, item_id))")
        yield conn
        conn.commit()
    finally:
        conn.close()

def get_lang(uid):
    with db_conn() as c:
        row = c.execute("SELECT lang FROM users WHERE user_id=?", (uid,)).fetchone()
    return row[0] if row else "tg"

def set_lang(uid, code):
    with db_conn() as c:
        c.execute("INSERT INTO users(user_id,lang) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET lang=excluded.lang", (uid, code))

def add_favorite(uid, media_type, item_id, title):
    with db_conn() as c:
        cur = c.execute("INSERT OR IGNORE INTO favorites VALUES(?,?,?,?)", (uid, media_type, item_id, title))
        return cur.rowcount > 0

def remove_favorite(uid, media_type, item_id):
    with db_conn() as c:
        cur = c.execute("DELETE FROM favorites WHERE user_id=? AND media_type=? AND item_id=?", (uid, media_type, item_id))
        return cur.rowcount > 0

def list_favorites(uid):
    with db_conn() as c:
        return c.execute("SELECT media_type,item_id,title FROM favorites WHERE user_id=? ORDER BY title LIMIT 30", (uid,)).fetchall()

# ----------------------------- Helpers ------------------------------------
def tr(uid, key, **kwargs):
    code = get_lang(uid)
    value = TXT.get(code, TXT["tg"]).get(key, TXT["tg"].get(key, TXT["en"].get(key, key)))
    return value.format(size=MAX_VIDEO_MB, **kwargs)

def make_welcome_art():
    """Create a polished welcome image locally; no extra image file is needed in GitHub."""
    w, h = 1100, 620
    im = Image.new("RGB", (w, h), (7, 12, 30))
    px = im.load()
    for y in range(h):
        for x in range(w):
            glow = max(0.0, 1 - (((x-820)/620)**2 + ((y-220)/480)**2)**0.5)
            px[x,y] = (int(7+22*glow), int(12+18*glow), int(30+62*glow))
    d = ImageDraw.Draw(im, "RGBA")
    for i in range(8):
        x = 620 + i*65
        d.polygon([(x,0),(x+35,0),(x-170,h),(x-260,h)], fill=(80,110,255,15))
    # stylized film reel
    cx, cy = 820, 285
    d.ellipse((cx-170,cy-170,cx+170,cy+170), outline=(120,105,255,235), width=18)
    d.ellipse((cx-125,cy-125,cx+125,cy+125), outline=(65,190,255,210), width=10)
    d.ellipse((cx-43,cy-43,cx+43,cy+43), fill=(12,22,48,255), outline=(220,220,255,255), width=10)
    import math
    for a in range(0,360,72):
        r=math.radians(a); x=cx+103*math.cos(r); y=cy+103*math.sin(r)
        d.ellipse((x-23,y-23,x+23,y+23), fill=(9,17,40,255), outline=(160,190,255,230), width=6)
    try:
        bold=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 76)
        normal=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 27)
    except OSError:
        bold=normal=ImageFont.load_default()
    d.text((65,190), "CineFinder", font=bold, fill=(250,250,255,255), stroke_width=1, stroke_fill=(75,95,190,255))
    d.text((72,295), "DISCOVER MOVIES & SERIES", font=normal, fill=(165,210,255,255))
    d.rounded_rectangle((68,390,570,455), radius=25, fill=(53,75,175,170), outline=(135,160,255,230), width=3)
    d.text((92,407), "10 LANGUAGES  •  MOVIES  •  SERIES", font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",18) if Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf").exists() else normal, fill="white")
    im.save(WELCOME_IMAGE, "JPEG", quality=90)

async def tmdb_get(path, params=None):
    if not TMDB_API_KEY:
        raise RuntimeError("TMDB_API_KEY is missing")
    p = dict(params or {})
    p["api_key"] = TMDB_API_KEY
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0), follow_redirects=True) as client:
        response = await client.get("https://api.themoviedb.org/3/" + path.lstrip("/"), params=p)
        response.raise_for_status()
        return response.json()

async def tmdb_search(query, uid):
    lang = TMDB_LANG.get(get_lang(uid), "en-US")
    data = await tmdb_get("search/multi", {"query":query, "include_adult":"false", "language":lang, "page":1})
    items = [x for x in data.get("results",[]) if x.get("media_type") in ("movie","tv")]
    # If localized search has no results, retry in English for broader coverage.
    if not items and lang != "en-US":
        data = await tmdb_get("search/multi", {"query":query, "include_adult":"false", "language":"en-US", "page":1})
        items = [x for x in data.get("results",[]) if x.get("media_type") in ("movie","tv")]
    return items[:8]

async def gemini_text(prompt, image_paths=None):
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is missing")
    client = genai.Client(api_key=GEMINI_API_KEY)
    parts = [types.Part.from_text(text=prompt)]
    for path in (image_paths or [])[:8]:
        with open(path, "rb") as f:
            parts.append(types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))
    response = await asyncio.to_thread(
        client.models.generate_content,
        model=GEMINI_MODEL,
        contents=parts,
        config=types.GenerateContentConfig(temperature=0.1, max_output_tokens=120),
    )
    return (response.text or "").strip().strip('"').strip()

async def identify_frames(paths):
    prompt = (
        "Identify the movie, TV series, anime, or other scripted screen production in these frames. "
        "Use scene, costumes, setting, subtitles, and visual clues; do not identify people by face. "
        "Return ONLY the most likely official title, optionally year in parentheses. If uncertain, return UNKNOWN. "
        "Do not make up a title. Consider Persian, Tajik, Turkish, Korean, Indian and worldwide productions."
    )
    return await gemini_text(prompt, paths)

async def correct_title(title):
    prompt = (
        "The user is searching for a movie or TV series and may have misspelled or transliterated its title. "
        "Normalize spelling and transliteration, and infer the most likely official title. "
        "Return ONLY one corrected title, no explanation. If already correct, repeat it.\nUser text: " + title[:180]
    )
    return await gemini_text(prompt)

async def get_details(media_type, item_id, uid):
    lang = TMDB_LANG.get(get_lang(uid), "en-US")
    return await tmdb_get(f"{media_type}/{item_id}", {"language":lang, "append_to_response":"credits,external_ids"})

def extract_frames(video_path, max_frames=7):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError("Video could not be opened")
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total < 1:
        cap.release(); raise ValueError("Video has no readable frames")
    positions = sorted(set(int(i*(total-1)/max(max_frames-1,1)) for i in range(min(max_frames,total))))
    paths=[]
    try:
        for pos in positions:
            cap.set(cv2.CAP_PROP_POS_FRAMES,pos)
            ok, frame=cap.read()
            if not ok: continue
            h,w=frame.shape[:2]; scale=min(1.0, 1000/max(h,w))
            if scale<1: frame=cv2.resize(frame,(int(w*scale),int(h*scale)))
            name=tempfile.mktemp(suffix=".jpg")
            if cv2.imwrite(name,frame,[int(cv2.IMWRITE_JPEG_QUALITY),82]): paths.append(name)
    finally:
        cap.release()
    if not paths: raise ValueError("No frames extracted")
    return paths

def cleanup(paths):
    for p in paths:
        try:
            if p and os.path.isfile(p): os.remove(p)
        except OSError: pass

def home_keyboard(uid):
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text=tr(uid,"link")),KeyboardButton(text=tr(uid,"video"))],
        [KeyboardButton(text=tr(uid,"title")),KeyboardButton(text=tr(uid,"help_btn"))],
        [KeyboardButton(text=tr(uid,"lang_btn")),KeyboardButton(text=tr(uid,"fav_btn"))],
    ], resize_keyboard=True, is_persistent=True)

def language_keyboard():
    rows=[]; row=[]
    for code,label in LANGUAGES:
        row.append(InlineKeyboardButton(text=label, callback_data=f"lang:{code}"))
        if len(row)==2: rows.append(row); row=[]
    if row: rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)

def result_keyboard(uid, item, saved=False):
    title = item.get("title") or item.get("name") or "movie"
    q=quote_plus(title)
    media_type=item.get("media_type") or item.get("_media_type") or "movie"
    item_id=int(item.get("id",0))
    save_text=tr(uid,"unsave") if saved else tr(uid,"save")
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=tr(uid,"google"),url=f"https://www.google.com/search?q={q}+{quote_plus('movie watch')}")],
        [InlineKeyboardButton(text=tr(uid,"youtube"),url=f"https://www.youtube.com/results?search_query={q}+trailer")],
        [InlineKeyboardButton(text=tr(uid,"tmdb"),url=f"https://www.themoviedb.org/{media_type}/{item_id}" if item_id else f"https://www.themoviedb.org/search?query={q}")],
        [InlineKeyboardButton(text=save_text,callback_data=f"fav:{media_type}:{item_id}")],
    ])

def format_details(data, media_type, uid):
    title=data.get("title") or data.get("name") or "Unknown"
    date=data.get("release_date") or data.get("first_air_date") or "—"
    countries=[x.get("name") for x in data.get("production_countries",[]) if x.get("name")]
    if not countries:
        countries=[str(x) for x in data.get("origin_country",[]) if x]
    genres=[x.get("name") for x in data.get("genres",[]) if x.get("name")]
    overview=data.get("overview") or tr(uid,"no_overview")
    label="📺 Series" if media_type=="tv" else "🎬 Movie"
    # Escape user/database text because bot uses HTML parse mode.
    return (f"{label} <b>{html.escape(str(title))}</b>\n"
            f"📅 <b>{tr(uid,'year')}:</b> {html.escape(str(date[:4] if date else '—'))}\n"
            f"🌍 <b>{tr(uid,'country')}:</b> {html.escape(', '.join(countries) or '—')}\n"
            f"🎭 <b>{tr(uid,'genres')}:</b> {html.escape(', '.join(genres) or '—')}\n"
            f"⭐ <b>{tr(uid,'rating')}:</b> {data.get('vote_average',0)}/10\n\n"
            f"📝 <b>{tr(uid,'overview')}:</b>\n{html.escape(str(overview)[:650])}")

# ----------------------------- Bot setup ----------------------------------
bot=Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp=Dispatcher()

async def show_welcome(message):
    uid=message.from_user.id
    caption=tr(uid,"welcome")
    if WELCOME_IMAGE.exists():
        await message.answer_photo(FSInputFile(WELCOME_IMAGE),caption=caption,reply_markup=home_keyboard(uid))
    else:
        await message.answer(caption,reply_markup=home_keyboard(uid))

@dp.message(CommandStart())
async def start_handler(message: Message):
    # First show the branded cover and language picker; the localized welcome
    # and main menu appear only after the user chooses a language.
    prompt="🎬 <b>CineFinder</b>\n\n🌐 Забони худро интихоб кунед / Choose your language / Выберите язык:"
    if WELCOME_IMAGE.exists():
        await message.answer_photo(FSInputFile(WELCOME_IMAGE),caption=prompt,reply_markup=language_keyboard())
    else:
        await message.answer(prompt,reply_markup=language_keyboard())

@dp.message(Command("help"))
async def help_handler(message: Message):
    await message.answer(tr(message.from_user.id,"help"),reply_markup=home_keyboard(message.from_user.id))

@dp.message(Command("language"))
async def language_handler(message: Message):
    await message.answer(tr(message.from_user.id,"language"),reply_markup=language_keyboard())

@dp.callback_query(F.data.startswith("lang:"))
async def language_callback(call: CallbackQuery):
    code=call.data.split(":",1)[1]
    if code not in dict((x[0],x[1]) for x in LANGUAGES):
        await call.answer("Unknown language",show_alert=True); return
    set_lang(call.from_user.id,code)
    uid=call.from_user.id
    await call.message.answer(tr(uid,"lang_saved"))
    caption=tr(uid,"welcome")
    if WELCOME_IMAGE.exists():
        await call.message.answer_photo(FSInputFile(WELCOME_IMAGE),caption=caption,reply_markup=home_keyboard(uid))
    else:
        await call.message.answer(caption,reply_markup=home_keyboard(uid))
    await call.answer()

async def send_search_results(message, query):
    uid=message.from_user.id
    await message.answer(tr(uid,"searching"))
    try:
        results=await tmdb_search(query,uid)
        if not results:
            # One careful typo/transliteration correction attempt, then retry TMDB.
            if GEMINI_API_KEY:
                corrected=await correct_title(query)
                if corrected and corrected.upper()!="UNKNOWN" and corrected.casefold()!=query.casefold():
                    results=await tmdb_search(corrected,uid)
        if not results:
            await message.answer(tr(uid,"not_found")); return
        rows=[]
        for item in results[:8]:
            title=item.get("title") or item.get("name") or "Unknown"
            date=item.get("release_date") or item.get("first_air_date") or ""
            kind="🎬" if item.get("media_type")=="movie" else "📺"
            label=f"{kind} {title} {('('+date[:4]+')') if date else ''}"
            rows.append([InlineKeyboardButton(text=label[:60],callback_data=f"pick:{item['media_type']}:{item['id']}")])
        await message.answer(tr(uid,"choose"),reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    except Exception:
        log.exception("TMDB search error")
        await message.answer(tr(uid,"service_error"))

@dp.callback_query(F.data.startswith("pick:"))
async def pick_callback(call: CallbackQuery):
    try:
        _,media_type,raw_id=call.data.split(":")
        data=await get_details(media_type,int(raw_id),call.from_user.id)
        data["media_type"]=media_type
        caption=format_details(data,media_type,call.from_user.id)
        poster=data.get("poster_path")
        saved=any(x[0]==media_type and x[1]==int(raw_id) for x in list_favorites(call.from_user.id))
        keyboard=result_keyboard(call.from_user.id,data,saved)
        if poster:
            url=f"https://image.tmdb.org/t/p/w500{poster}"
            try:
                await call.message.answer_photo(url,caption=caption[:1000],reply_markup=keyboard)
            except Exception:
                await call.message.answer(caption,reply_markup=keyboard)
        else:
            await call.message.answer(caption,reply_markup=keyboard)
    except Exception:
        log.exception("TMDB detail error")
        await call.message.answer(tr(call.from_user.id,"service_error"))
    await call.answer()

@dp.callback_query(F.data.startswith("fav:"))
async def favorite_callback(call: CallbackQuery):
    try:
        _,media_type,raw_id=call.data.split(":")
        item_id=int(raw_id)
        rows=list_favorites(call.from_user.id)
        existing=any(x[0]==media_type and x[1]==item_id for x in rows)
        if existing:
            remove_favorite(call.from_user.id,media_type,item_id)
            await call.answer(tr(call.from_user.id,"removed"),show_alert=False)
        else:
            title=""
            for x in rows:
                if x[0]==media_type and x[1]==item_id: title=x[2]
            if not title:
                data=await get_details(media_type,item_id,call.from_user.id)
                title=data.get("title") or data.get("name") or "Unknown"
            add_favorite(call.from_user.id,media_type,item_id,title)
            await call.answer(tr(call.from_user.id,"saved"),show_alert=False)
    except Exception:
        log.exception("Favorite operation failed")
        await call.answer(tr(call.from_user.id,"service_error"),show_alert=True)

@dp.message(F.text)
async def text_handler(message: Message):
    uid=message.from_user.id
    text=(message.text or "").strip()
    if not text: return
    if text==tr(uid,"lang_btn"):
        await language_handler(message); return
    if text==tr(uid,"help_btn"):
        await help_handler(message); return
    if text==tr(uid,"link"):
        await message.answer(tr(uid,"ask_link")); return
    if text==tr(uid,"video"):
        await message.answer(tr(uid,"ask_video")); return
    if text==tr(uid,"title"):
        await message.answer(tr(uid,"ask_title")); return
    if text==tr(uid,"fav_btn"):
        await favorites_handler(message); return
    if re.match(r"^https?://",text,re.I):
        await process_link(message,text); return
    if len(text)>180:
        await message.answer(tr(uid,"unknown")); return
    await send_search_results(message,text)

async def favorites_handler(message):
    uid=message.from_user.id
    items=list_favorites(uid)
    if not items:
        await message.answer(tr(uid,"empty")); return
    rows=[]
    for media_type,item_id,title in items[:20]:
        rows.append([InlineKeyboardButton(text=f"⭐ {title}"[:60],callback_data=f"pick:{media_type}:{item_id}")])
    await message.answer(tr(uid,"favorites"),reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

async def analyze_video_file(message,path):
    uid=message.from_user.id
    frames=[]
    try:
        await message.answer(tr(uid,"analyzing"))
        frames=await asyncio.to_thread(extract_frames,path)
        guess=await identify_frames(frames)
        if not guess or guess.upper().startswith("UNKNOWN"):
            await message.answer(tr(uid,"not_sure")); return
        await message.answer(tr(uid,"guess",name=html.escape(guess)))
        await send_search_results(message,guess)
    finally:
        cleanup(frames)

@dp.message(F.photo)
async def photo_handler(message: Message):
    uid=message.from_user.id
    path=None
    try:
        await message.answer(tr(uid,"analyzing"))
        file=await bot.get_file(message.photo[-1].file_id)
        with tempfile.NamedTemporaryFile(suffix=".jpg",delete=False) as tmp: path=tmp.name
        await bot.download_file(file.file_path,destination=path)
        guess=await gemini_text("Identify the film or TV series shown. Use scene, costumes, subtitles and setting. Do not identify people by face. Return only the likely official title, or UNKNOWN if unsure. Do not invent a title.", [path])
        if not guess or guess.upper().startswith("UNKNOWN"):
            await message.answer(tr(uid,"not_sure")); return
        await message.answer(tr(uid,"guess",name=html.escape(guess)))
        await send_search_results(message,guess)
    except Exception:
        log.exception("Photo analysis failed")
        await message.answer(tr(uid,"service_error"))
    finally:
        cleanup([path] if path else [])

@dp.message(F.video)
async def video_handler(message: Message):
    uid=message.from_user.id
    size=message.video.file_size or 0
    if size>MAX_VIDEO_MB*1024*1024:
        await message.answer(tr(uid,"too_big")); return
    path=None
    try:
        file=await bot.get_file(message.video.file_id)
        with tempfile.NamedTemporaryFile(suffix=".mp4",delete=False) as tmp: path=tmp.name
        await bot.download_file(file.file_path,destination=path)
        await analyze_video_file(message,path)
    except Exception:
        log.exception("Video analysis failed")
        await message.answer(tr(uid,"service_error"))
    finally:
        cleanup([path] if path else [])

@dp.message(F.document)
async def document_handler(message: Message):
    doc=message.document
    if not (doc.mime_type or "").startswith("video/"):
        await message.answer(tr(message.from_user.id,"unknown")); return
    size=doc.file_size or 0
    if size>MAX_VIDEO_MB*1024*1024:
        await message.answer(tr(message.from_user.id,"too_big")); return
    path=None
    try:
        file=await bot.get_file(doc.file_id)
        suffix=Path(doc.file_name or "video.mp4").suffix or ".mp4"
        with tempfile.NamedTemporaryFile(suffix=suffix,delete=False) as tmp: path=tmp.name
        await bot.download_file(file.file_path,destination=path)
        await analyze_video_file(message,path)
    except Exception:
        log.exception("Document video analysis failed")
        await message.answer(tr(message.from_user.id,"service_error"))
    finally:
        cleanup([path] if path else [])

async def download_public_video(url):
    """Best-effort only: private, login-gated, DRM or blocked URLs will fail."""
    try:
        import yt_dlp
    except ImportError:
        return None
    tmpdir=tempfile.mkdtemp(prefix="cinefinder_")
    opts={"outtmpl":str(Path(tmpdir)/"clip.%(ext)s"),"format":"best[height<=480]/best[height<=720]/worst",
          "max_filesize":MAX_VIDEO_MB*1024*1024,"noplaylist":True,"quiet":True,"no_warnings":True,
          "socket_timeout":15,"retries":1,"fragment_retries":1}
    def run_download():
        with yt_dlp.YoutubeDL(opts) as ydl: ydl.download([url])
    try:
        await asyncio.wait_for(asyncio.to_thread(run_download),timeout=65)
        found=list(Path(tmpdir).glob("clip.*"))
        return str(found[0]) if found else None
    except Exception:
        log.info("Public link could not be downloaded",exc_info=True)
        return None

async def process_link(message,url):
    host=(urlparse(url).hostname or "").lower()
    allowed=("youtube.com","youtu.be","tiktok.com","instagram.com","facebook.com","fb.watch")
    if not any(host==d or host.endswith("."+d) for d in allowed):
        await message.answer(tr(message.from_user.id,"unknown")); return
    await message.answer(tr(message.from_user.id,"searching"))
    path=await download_public_video(url)
    if not path:
        await message.answer(tr(message.from_user.id,"link_fallback")); return
    try:
        await analyze_video_file(message,path)
    except Exception:
        log.exception("Linked video analysis failed")
        await message.answer(tr(message.from_user.id,"service_error"))
    finally:
        cleanup([path])
        try: Path(path).parent.rmdir()
        except OSError: pass

@dp.message()
async def other_handler(message: Message):
    await message.answer(tr(message.from_user.id,"unknown"))

async def main():
    make_welcome_art()
    # Check required service keys at startup without printing secret values.
    log.info("CineFinder starting; Gemini model=%s; video limit=%s MB",GEMINI_MODEL,MAX_VIDEO_MB)
    if not TMDB_API_KEY: log.warning("TMDB_API_KEY is missing: title search will not work")
    if not GEMINI_API_KEY: log.warning("GEMINI_API_KEY is missing: photo/video recognition will not work")
    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dp.start_polling(bot,allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()

if __name__=="__main__":
    asyncio.run(main())
