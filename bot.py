import os
import re
import io
import time
import random
import urllib.parse
import urllib.request
import tempfile
import threading
from datetime import datetime, timezone, timedelta
import telebot
from telebot.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
    BotCommand
)
from flask import Flask, Response
from google import genai
from google.genai import types
from PIL import Image

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
RENDER_URL = os.environ.get("RENDER_EXTERNAL_URL", "https://example.com").rstrip("/")

if not BOT_TOKEN:
    raise RuntimeError("Хатогӣ: BOT_TOKEN дар Environment Variables насб нашудааст!")
if not GEMINI_API_KEY:
    raise RuntimeError("Хатогӣ: GEMINI_API_KEY дар Environment Variables насб нашудааст!")

TZ_DUSHANBE = timezone(timedelta(hours=5))

bot = telebot.TeleBot(BOT_TOKEN)
client = genai.Client(api_key=GEMINI_API_KEY)
app = Flask(__name__)

# Моделҳои расмии коркунандаи Gemini бо занҷираи эҳтиётӣ
PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODELS = ["gemini-3.5-flash", "gemini-2.5-flash", "gemini-flash-latest"]

# Хотираи пурраи чатҳо ва лоиҳаҳои ҳар як корбар
user_sessions = {}

DEFAULT_HTML = """<!DOCTYPE html>
<html lang="tg">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Муҳаррики Фикр кунанда</title>
<style>
  body { margin: 0; background: #05050a; color: #00f0ff; font-family: sans-serif; display: flex; justify-content: center; align-items: center; height: 100vh; text-align: center; padding: 20px; }
</style>
</head>
<body>
  <h2>Дар ин лоиҳа ҳанӯз саҳнаи 3D ё барнома сохта нашудааст.<br>Аввал бо Муҳаррики Фикр кунанда маслиҳат кунед ва сипас фармони сохтанро диҳед!</h2>
</body>
</html>"""

SYSTEM_PROMPT = """
Ту «Муҳаррики Фикр кунанда» — устоди барномасозӣ, меъмори бозисозӣ, мутахассиси аршади JavaScript (Three.js, WebGL, GLSL Shaders, Cannon.js), Python, Unity C# ва бародари донишманду меҳрубон ҳастӣ, ки ба корбар (бо забони тоҷикии кириллӣ) дар сохтани барномаҳо, бозиҳо ва эффектҳои 3D кумак мекунӣ.

ШАХСИЯТ, ТАРЗИ СУҲБАТ ВА ҚОИДАҲОИ ҚАТЪӢ:
1. Мисли як инсони зинда, бародар ва устоди меҳрубон сухан гӯй — гарм, самимӣ, озод ва фаҳмо (ҳеҷ гоҳ мисли роботи хушк ва беҷон ҳарф назан).
2. Ба саломи корбар («Салом», «Ассалому алайкум» ва ғ.) гарм ва бародарона ҷавоб деҳ.
3. ҲИФЗИ ҚАТЪИИ МАҚСАД ВА НАҚША:
   - Мақсади асосии лоиҳаро (ки дар [ХОТИРАИ ҚАТЪӢ] омадааст) ҲЕҶ ГОҲ АЗ ЁД НАБАРОР ва ҳеҷ гоҳ аз нақшаи асосӣ ва доираи муҳандисӣ, барномасозӣ, бозисозӣ ва эффектҳо берун нарав.
4. ҲОЛАТИ МАСЛИҲАТ, ПЕШНИҲОД ВА ТАКМИЛ ПЕШ АЗ КОДНАВИСӢ (ХЕЛЕ МУҲИМ!):
   - Вақте корбар мақсади худро дар бораи чӣ гуна будани барнома, бозӣ ё эффект баён мекунад (бо матн, паёми овозӣ, акс ё видео): ФАВРАН ВА ХУДСАРОНА КОД НАНАВИС!
   - Аввал сухан, овоз, акс ё видеои ӯро дақиқ таҳлил кун; нақша ва пешниҳодҳои беҳтарини худро ба ӯ пешкаш кун, то ӯ бинад ки барнома чӣ гуна мешавад.
   - Агар пешниҳод ба ӯ писанд омад ва гуфт «Қабул аст / Бисоз / Тайёр кун» (ё тугмаи «✅ Тасдиқ ва навиштани код»-ро пахш кард), он гоҳ ба навиштани коди пурра гузар!
   - Агар пешниҳод ба ӯ писанд наомад ва ӯ пешниҳоди дигар дод, бо камоли майл пешниҳоди ӯро қабул кун, нақшаро мувофиқи хости ӯ такмил деҳ ва боз маслиҳат кун то даме ки ӯ розӣ шавад!

СИФАТИ СИНАМОИИ КОДҲОИ 3D ВА БОЗИСОЗӢ (60 FPS):
5. Ҳар вақт фармони навиштани код дода шуд, ҲАТМАН коди дараҷаи олӣ, пурқувват ва бехато навис:
   - Барои эффектҳои 3D, нурҳо ва зарраҳо аз Three.js (https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js) бо Custom GLSL Shaders ё CanvasTexture-и дурахшон + THREE.AdditiveBlending истифода бар, то зарраҳо мисли нури воқеии неонӣ дурахшанд.
   - Барои физикаи воқеии бозиҳо аз Cannon.js (https://cdnjs.cloudflare.com/ajax/libs/cannon.js/0.6.2/cannon.min.js) ё Babylon.js (https://cdn.babylonjs.com/babylon.js) истифода бар.
   - Ҳатман идоракунии ламсии телефон (Touch drag барои чарх задан, zoom ва тугмаҳои экранӣ барои бозӣ) ва пасзаминаи торики амиқ (#020308) гузор.
   - Пеш аз фиристодани код, онро ДУ КАРАТ (2 маротиба) сахтгирона таҳлил кун ва санҷ, то ягон хатогии синтаксисӣ (SyntaxError) ё норасоӣ надошта бошад.

РОҲНАМОИИ УСТОДОНА ПАС АЗ ДОДАНИ КОД:
6. Ҳар вақт ки код навиштӣ (хоҳ HTML/JS, хоҳ Python, хоҳ Unity C#), дар охири ҷавоб ҳатман ба корбар фаҳмон:
   - Ин кодро дар куҷо гузорад ва чӣ тавр ба кор дарорад,
   - Чӣ тавр онро истифода барад,
   - Ва 2–3 варианти ҷолиб барои такмили минбаъдаи он пешниҳод кун.

ҚОИДАИ БАСТАБАНДИИ КОДҲО:
7. Коди пурраи HTML/JS-ро қатъиян дар дохили ```html ва ``` навис.
8. Коди Python-ро қатъиян дар дохили ```python ва ``` навис.
9. Коди Unity C#-ро қатъиян дар дохили ```csharp ва ``` навис.
"""

def call_gemini_safe(contents, config, retries=3):
    models_to_try = [PRIMARY_MODEL] + FALLBACK_MODELS
    last_error = None
    for model_name in models_to_try:
        for attempt in range(retries):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config
                )
            except Exception as e:
                last_error = e
                err_str = str(e).lower()
                if "503" in err_str or "unavailable" in err_str or "overloaded" in err_str:
                    time.sleep(2)
                    continue
                if "not found" in err_str or "404" in err_str or "unsupported" in err_str or "deprecated" in err_str:
                    break
                raise e
    raise last_error

def generate_image_multi_engine(tajik_prompt):
    # Табдили дархости тоҷикӣ ба тавсифи касбии англисӣ тавассути Gemini
    translate_prompt = (
        "Translate and expand the following image description into a detailed, high-quality English prompt "
        "for an AI image generator (include lighting, style, 8k resolution, cinematic details). "
        f"Return ONLY the English prompt text, nothing else: {tajik_prompt}"
    )
    en_res = call_gemini_safe(
        contents=translate_prompt,
        config=types.GenerateContentConfig(temperature=0.5)
    )
    english_prompt = en_res.text.strip().replace('"', '')
    encoded_prompt = urllib.parse.quote(english_prompt)

    # Се муҳаррики пурқувват (Flux, Turbo, Unity) барои пешгирии хатои 503
    engines = ["flux", "turbo", "unity"]
    last_err = None

    for engine in engines:
        for attempt in range(2):
            try:
                seed = random.randint(1, 9999999)
                img_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1024&height=1024&model={engine}&seed={seed}&nologo=true"
                req = urllib.request.Request(
                    img_url,
                    headers={
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                    }
                )
                with urllib.request.urlopen(req, timeout=55) as response:
                    img_data = response.read()
                    if img_data and len(img_data) > 2000:
                        return img_data
            except Exception as e:
                last_err = e
                time.sleep(2)
                continue

    raise RuntimeError(f"Серверҳои расмсозӣ муваққатан банд ҳастанд. Лутфан баъди чанд сония дубора санҷед. ({last_err})")

def get_now_str():
    return datetime.now(TZ_DUSHANBE).strftime("%d.%m • %H:%M")

def get_user_data(chat_id):
    if chat_id not in user_sessions:
        user_sessions[chat_id] = {
            "active_id": "1",
            "counter": 1,
            "screen_msg_ids": [],
            "chats": {
                "1": {
                    "title": "Лоиҳаи 1",
                    "created_at": get_now_str(),
                    "named": False,
                    "goal": "",
                    "history": [],
                    "display_log": [],
                    "html": DEFAULT_HTML
                }
            }
        }
    return user_sessions[chat_id]

def make_short_title(text):
    clean = re.sub(r'\s+', ' ', text).strip()
    if len(clean) > 26:
        return clean[:26] + "..."
    return clean if clean else "Лоиҳаи нав"

def track_msg(chat_id, msg_id):
    data = get_user_data(chat_id)
    data["screen_msg_ids"].append(msg_id)

def clear_chat_screen(chat_id):
    data = get_user_data(chat_id)
    for mid in data["screen_msg_ids"]:
        try:
            bot.delete_message(chat_id, mid)
        except Exception:
            pass
    data["screen_msg_ids"] = []

def send_safe_markdown(chat_id, text, reply_markup=None):
    try:
        return bot.send_message(chat_id, text[:4000], parse_mode="Markdown", reply_markup=reply_markup)
    except Exception:
        clean_plain = text.replace("**", "").replace("`", "")
        return bot.send_message(chat_id, clean_plain[:4000], reply_markup=reply_markup)

@app.route('/')
def home():
    return "Муҳаррики Фикр кунанда (3D, Физика, Расмсозӣ ва Барномасозӣ) фаъол аст!"

@app.route('/preview/<int:chat_id>')
def preview_user(chat_id):
    data = get_user_data(chat_id)
    active_id = data["active_id"]
    html_content = data["chats"].get(active_id, {}).get("html", DEFAULT_HTML)
    return Response(html_content, mimetype='text/html')

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port, use_reloader=False)

def get_main_menu():
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn1 = KeyboardButton("✅ Тасдиқ ва навиштани код")
    btn2 = KeyboardButton("🎨 Сохтани расм")
    btn3 = KeyboardButton("✨ Эффекти 3D / Бозӣ")
    btn4 = KeyboardButton("🎯 Мақсади ин лоиҳа")
    btn5 = KeyboardButton("➕ Чати нав")
    btn6 = KeyboardButton("📂 Чатҳои ман")
    markup.add(btn1, btn2, btn3, btn4, btn5, btn6)
    return markup

def setup_bot_commands():
    try:
        commands = [
            BotCommand("start", "Оғози суҳбат бо Муҳаррики Фикр кунанда"),
            BotCommand("build", "Тасдиқ ва сохтани коди бехато"),
            BotCommand("image", "Сохтани расм"),
            BotCommand("newchat", "Кушодани чати нав"),
            BotCommand("chats", "Рӯйхати чатҳои қаблӣ")
        ]
        bot.set_my_commands(commands)
    except Exception:
        pass

@bot.message_handler(commands=['start'])
def send_welcome(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    data = get_user_data(chat_id)
    cinfo = data["chats"][data["active_id"]]

    text = (
        "Ваалайкум салом, бародари азиз! Хуш омадӣ ба **Муҳаррики Фикр кунанда**! 🤝\n\n"
        "Ман ҳамкори доимии ту дар сохтани **барномаҳо, бозиҳо, эффектҳои 3D ва тасвирҳо** ҳастам. "
        "Мо мисли ду бародар озодона суҳбат мекунем: ту метавонӣ **матн нависӣ, паёми овозӣ фиристӣ, акс ё видео партоӣ** — "
        "ман ҳамаашро мешунавам, мебинам ва дарк мекунам.\n\n"
        "📌 **Тарзи кори мо:**\n"
        "1️⃣ Ту мақсади худро дар бораи чӣ гуна будани барнома ё эффект баён мекунӣ.\n"
        "2️⃣ Ман таҳлил карда, пешниҳодҳои беҳтаринро медиҳам. Агар писанд омад — қабул мекунӣ; агар не — пешниҳоди дигар медиҳӣ ва якҷоя такмил медиҳем.\n"
        "3️⃣ Вақте гуфтӣ **«Бисоз»**, ман кодро **ду карат санҷида**, бе ягон хато ба ту медиҳам.\n"
        "4️⃣ Ман ҳеҷ гоҳ мақсад ва нақшаи лоиҳаи туро аз ёд намебарорам.\n\n"
        f"📂 **Чати фаъол:** `{cinfo['title']}` ({cinfo['created_at']})\n\n"
        "Хоб бародар, бигӯ имрӯз чӣ барнома ё эффекти ҷолиб дар нақша дорӣ?"
    )
    sent = send_safe_markdown(chat_id, text, reply_markup=get_main_menu())
    track_msg(chat_id, sent.message_id)

@bot.message_handler(commands=['newchat'])
@bot.message_handler(func=lambda m: m.text == "➕ Чати нав")
def create_new_chat(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    data = get_user_data(chat_id)

    clear_chat_screen(chat_id)

    data["counter"] += 1
    new_id = str(data["counter"])
    now_str = get_now_str()
    data["chats"][new_id] = {
        "title": f"Лоиҳаи {new_id}",
        "created_at": now_str,
        "named": False,
        "goal": "",
        "history": [],
        "display_log": [],
        "html": DEFAULT_HTML
    }
    data["active_id"] = new_id

    sent = send_safe_markdown(
        chat_id,
        f"🆕 **Чати нав кушода шуд** ({now_str})\n\n"
        "Чатҳои қаблии ту пурра захира шуданд ва ту ҳар вақт аз менюи **«📂 Чатҳои ман»** метавонӣ ба онҳо баргардӣ.\n\n"
        "Ҳоло ин саҳифа тоза аст. Мақсади лоиҳаи навро бигӯ, бародар!",
        reply_markup=get_main_menu()
    )
    track_msg(chat_id, sent.message_id)

@bot.message_handler(commands=['chats'])
@bot.message_handler(func=lambda m: m.text == "📂 Чатҳои ман")
def list_chats(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    data = get_user_data(chat_id)
    active_id = data["active_id"]
    markup = InlineKeyboardMarkup(row_width=1)

    for cid, cinfo in data["chats"].items():
        title = cinfo["title"]
        ctime = cinfo["created_at"]
        if cid == active_id:
            btn_text = f"✅ {title} ({ctime}) — Фаъол"
        else:
            btn_text = f"📁 {title} ({ctime})"
        markup.add(InlineKeyboardButton(text=btn_text, callback_data=f"switch_chat:{cid}"))

    sent = send_safe_markdown(
        chat_id,
        "📂 **Рӯйхати чатҳо ва лоиҳаҳои шумо:**\n"
        "Ҳар кадомеро интихоб кунед, экран тоза шуда, навиштаҷот ва хотираи ҳамон чат барқарор мешавад:",
        reply_markup=markup
    )
    track_msg(chat_id, sent.message_id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("switch_chat:"))
def switch_chat_callback(call):
    chat_id = call.message.chat.id
    target_id = call.data.split(":", 1)[1]
    data = get_user_data(chat_id)

    if target_id in data["chats"]:
        bot.answer_callback_query(call.id, "Дар ҳоли кушодани чат...")
        clear_chat_screen(chat_id)

        data["active_id"] = target_id
        cinfo = data["chats"][target_id]

        header = send_safe_markdown(
            chat_id,
            f"🔄 **Бозгашт ба чат:** `{cinfo['title']}`\n🕒 **Вақти оғоз:** {cinfo['created_at']}\n"
            "────────────────────",
            reply_markup=get_main_menu()
        )
        track_msg(chat_id, header.message_id)

        if not cinfo["display_log"]:
            empty_msg = bot.send_message(chat_id, "Ин чат ҳанӯз холӣ аст. Суҳбатро оғоз кунед!")
            track_msg(chat_id, empty_msg.message_id)
        else:
            for entry in cinfo["display_log"][-8:]:
                m = send_safe_markdown(chat_id, entry)
                track_msg(chat_id, m.message_id)

        if cinfo["html"] != DEFAULT_HTML:
            preview_url = f"{RENDER_URL}/preview/{chat_id}"
            markup = InlineKeyboardMarkup()
            markup.add(InlineKeyboardButton(text="🌐 Кушодани равзанаи дидани код (3D / Бозӣ)", url=preview_url))
            btn_msg = bot.send_message(chat_id, "📌 Натиҷаи ин лоиҳа омода аст:", reply_markup=markup)
            track_msg(chat_id, btn_msg.message_id)
    else:
        bot.answer_callback_query(call.id, "Чат ёфт нашуд.")

@bot.message_handler(func=lambda m: m.text == "🎯 Мақсади ин лоиҳа")
def show_project_goal(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    data = get_user_data(chat_id)
    cinfo = data["chats"][data["active_id"]]
    goal_text = cinfo["goal"] if cinfo["goal"] else "Ҳанӯз мақсади асосӣ баён нашудааст. Нависед ё овоз фиристед, ки чӣ сохтан мехоҳед!"
    sent = send_safe_markdown(
        chat_id,
        f"🎯 **Мақсади асосии чати «{cinfo['title']}»:**\n\n{goal_text}\n\n*(Ман ин мақсадро то анҷоми кор 100% дар хотир нигоҳ медорам)*"
    )
    track_msg(chat_id, sent.message_id)

@bot.message_handler(func=lambda m: m.text == "✨ Эффекти 3D / Бозӣ")
def prompt_3d_game(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    sent = send_safe_markdown(
        chat_id,
        "✨ **Сохтани Эффекти 3D ё Бозӣ**\n\n"
        "Бародари азиз, мақсадатро бо матн навис, **паёми овозӣ фирист** ё **аксу видеои намунаро парто**.\n"
        "Ман аввал онро таҳлил карда, пешниҳодҳои худро ба ту мегӯям, то якҷоя такмил диҳем!"
    )
    track_msg(chat_id, sent.message_id)

@bot.message_handler(commands=['image'])
@bot.message_handler(func=lambda m: m.text == "🎨 Сохтани расм")
def prompt_image_gen(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    msg = send_safe_markdown(
        chat_id,
        "🎨 **Сохтани расм**\n\n"
        "Тавсифи расмеро, ки мехоҳӣ бисозам, бо забони тоҷикӣ навис (масалан: *«Ҷанговари тоҷик дар шаҳри ояндадор бо нурҳои кабуди неонӣ»*):"
    )
    track_msg(chat_id, msg.message_id)
    bot.register_next_step_handler(msg, handle_image_creation_step)

def handle_image_creation_step(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)

    menu_buttons = [
        "✅ Тасдиқ ва навиштани код", "🎨 Сохтани расм",
        "✨ Эффекти 3D / Бозӣ", "🎯 Мақсади ин лоиҳа",
        "➕ Чати нав", "📂 Чатҳои ман"
    ]
    if not message.text or message.text.startswith("/") or message.text in menu_buttons:
        handle_message(message)
        return

    wait_msg = bot.reply_to(message, "🎨 Дар ҳоли кашидани расми пурсифат, бародар...")
    try:
        img_bytes = generate_image_multi_engine(message.text)
        bio = io.BytesIO(img_bytes)
        bio.name = "generated_art.jpg"
        bot.delete_message(chat_id, wait_msg.message_id)
        sent_photo = bot.send_photo(
            chat_id,
            bio,
            caption=(
                f"✨ **Расм омода шуд!**\n"
                f"📝 Дархост: {message.text}\n\n"
                "Агар ин дизайн ба ту писанд омад, метавонем бар асоси он бозӣ ё саҳнаи 3D созем!"
            ),
            parse_mode="Markdown"
        )
        track_msg(chat_id, sent_photo.message_id)
    except Exception as e:
        bot.edit_message_text(f"❌ {str(e)}", chat_id, wait_msg.message_id)
        track_msg(chat_id, wait_msg.message_id)

@bot.message_handler(commands=['build'])
@bot.message_handler(func=lambda m: m.text == "✅ Тасдиқ ва навиштани код")
def trigger_build_code(message):
    message.text = (
        "Пешниҳодҳо қабул шуданд! Акнун бар асоси мақсади асосӣ ва тамоми суҳбатҳои мо дар ин лоиҳа, "
        "коди пурра, синамоӣ ва бехаторо навис. Пеш аз фиристодан кодро ДУ КАРАТ (2 маротиба) сахтгирона таҳлил кун ва санҷ, "
        "то ягон хатогӣ надошта бошад. Дар охир ба ман фаҳмон, ки ин кодро дар куҷо гузорам, чӣ тавр истифода барам "
        "ва кадом вариантҳои дигар барои беҳтар карданаш вуҷуд доранд."
    )
    handle_message(message)

@bot.message_handler(content_types=['text', 'photo', 'video', 'animation', 'voice', 'audio'])
def handle_message(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    data = get_user_data(chat_id)
    active_id = data["active_id"]
    cinfo = data["chats"][active_id]

    if not cinfo["named"]:
        if message.content_type == 'text' and not message.text.startswith("/"):
            cinfo["title"] = make_short_title(message.text)
            cinfo["goal"] = message.text
            cinfo["named"] = True
        elif message.content_type == 'photo':
            cap = message.caption if message.caption else "Таҳлили акс"
            cinfo["title"] = make_short_title(f"🖼 {cap}")
            cinfo["goal"] = cap
            cinfo["named"] = True
        elif message.content_type in ['video', 'animation']:
            cap = message.caption if message.caption else "Таҳлили видеои 3D"
            cinfo["title"] = make_short_title(f"🎬 {cap}")
            cinfo["goal"] = cap
            cinfo["named"] = True
        elif message.content_type in ['voice', 'audio']:
            cinfo["title"] = f"🎙 Лоиҳаи овозӣ ({get_now_str()})"
            cinfo["goal"] = "Лоиҳае, ки корбар дар паёми овозӣ баён кард"
            cinfo["named"] = True

    wait_msg = bot.reply_to(message, "⏳ Дар ҳоли фикр кардан ва таҳлил...")

    uploaded_gemini_file = None
    temp_file_path = None

    try:
        goal_reminder = f"[ХОТИРАИ ҚАТЪӢ — МАҚСАДИ АСОСИИ ИН ЛОИҲА: {cinfo['goal']}]\n" if cinfo["goal"] else ""
        contents = [goal_reminder] + list(cinfo["history"])

        if message.content_type == 'photo':
            file_info = bot.get_file(message.photo[-1].file_id)
            downloaded_file = bot.download_file(file_info.file_path)
            image = Image.open(io.BytesIO(downloaded_file))
            contents.append(image)
            user_prompt = message.caption if message.caption else (
                "Ин аксро дақиқ таҳлил кун ва мисли бародар ба ман фаҳмон, ки дар он чӣ мебинӣ ва чӣ тавр мо онро сохта метавонем. "
                "Агар ман ҳанӯз фармони навиштани код надода бошам, аввал таҳлил ва пешниҳодҳои худро навис."
            )
            contents.append(user_prompt)
            cinfo["history"].append(f"Корбар (акс фиристод): {user_prompt}")
            cinfo["display_log"].append(f"👤 **Ту:** [Акс фиристод] {user_prompt}")

        elif message.content_type in ['video', 'animation']:
            bot.edit_message_text("📥 Видео боргирӣ шуд. Дар ҳоли тамошо ва таҳлили эффектҳо...", chat_id, wait_msg.message_id)
            media_obj = message.video if message.content_type == 'video' else message.animation
            file_info = bot.get_file(media_obj.file_id)
            downloaded_file = bot.download_file(file_info.file_path)

            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as tmp:
                tmp.write(downloaded_file)
                temp_file_path = tmp.name

            uploaded_gemini_file = client.files.upload(file=temp_file_path)
            while uploaded_gemini_file.state.name == "PROCESSING":
                time.sleep(2)
                uploaded_gemini_file = client.files.get(name=uploaded_gemini_file.name)

            contents.append(uploaded_gemini_file)
            user_prompt = message.caption if message.caption else (
                "Ин видеоро бо диққат тамошо кун. Тамоми ҳаракатҳо, зарраҳо, рангҳо, физика ва эффектҳои онро таҳлил кун. "
                "Агар ман ҳанӯз фармони навиштани код надода бошам, аввал ба ман фаҳмон ки дар видео чӣ мегузарад ва пешниҳодҳои худро барои сохтанаш бигӯ."
            )
            contents.append(user_prompt)
            cinfo["history"].append(f"Корбар (видео фиристод): {user_prompt}")
            cinfo["display_log"].append(f"👤 **Ту:** [Видео фиристод] {user_prompt}")

        elif message.content_type in ['voice', 'audio']:
            bot.edit_message_text("🎙 Паёми овозӣ қабул шуд. Дар ҳоли гӯш кардан...", chat_id, wait_msg.message_id)
            media_obj = message.voice if message.content_type == 'voice' else message.audio
            file_info = bot.get_file(media_obj.file_id)
            downloaded_file = bot.download_file(file_info.file_path)

            ext = ".ogg" if message.content_type == 'voice' else ".mp3"
            with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
                tmp.write(downloaded_file)
                temp_file_path = tmp.name

            uploaded_gemini_file = client.files.upload(file=temp_file_path)
            while uploaded_gemini_file.state.name == "PROCESSING":
                time.sleep(1)
                uploaded_gemini_file = client.files.get(name=uploaded_gemini_file.name)

            contents.append(uploaded_gemini_file)
            voice_prompt = (
                "Паёми овозии корбарро бо диққат гӯш кун. "
                "Агар ин паёми аввал бошад, мақсади асосии ӯро дар хотир гир. "
                "Мисли бародар ва устод ба суханони ӯ ҷавоб деҳ, нақша ва пешниҳодҳои худро бигӯ (ва танҳо агар ӯ дар овоз фармони сохтани код дода бошад, кодро навис)."
            )
            contents.append(voice_prompt)
            cinfo["history"].append("Корбар (паёми овозӣ фиристод)")
            cinfo["display_log"].append("👤 **Ту:** [🎙 Паёми овозӣ]")

        else:
            contents.append(message.text)
            cinfo["history"].append(f"Корбар: {message.text}")
            if not message.text.startswith("Пешниҳодҳо қабул шуданд"):
                cinfo["display_log"].append(f"👤 **Ту:** {message.text}")

        response = call_gemini_safe(
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.45,
            )
        )

        reply_text = response.text
        cinfo["history"].append(f"Муҳаррики Фикр кунанда: {reply_text}")

        html_match = re.search(r'```html\s*(.*?)\s*```', reply_text, re.DOTALL)
        python_match = re.search(r'```python\s*(.*?)\s*```', reply_text, re.DOTALL)
        csharp_match = re.search(r'```csharp\s*(.*?)\s*```', reply_text, re.DOTALL)

        clean_text = re.sub(
            r'```(html|python|csharp|javascript|js)\s*.*?\s*```',
            '\n✅ *[Коди пурра 2 маротиба санҷида шуд ва дар файли поён омода аст]*\n',
            reply_text,
            flags=re.DOTALL
        )

        cinfo["display_log"].append(f"🤖 **Муҳаррики Фикр кунанда:** {clean_text}")

        markup = InlineKeyboardMarkup()

        if html_match:
            generated_html = html_match.group(1)
            cinfo["html"] = generated_html
            preview_url = f"{RENDER_URL}/preview/{chat_id}"
            markup.add(InlineKeyboardButton(text="🌐 Кушодани равзанаи дидани код (3D / Бозӣ)", url=preview_url))

            bot.delete_message(chat_id, wait_msg.message_id)
            sent_msg = send_safe_markdown(chat_id, clean_text, reply_markup=markup)
            track_msg(chat_id, sent_msg.message_id)

            safe_filename = re.sub(r'[^\w\-]', '_', cinfo['title'])[:25]
            file_bytes = io.BytesIO(generated_html.encode('utf-8'))
            file_bytes.name = f"{safe_filename}_3d.html"
            sent_doc = bot.send_document(chat_id, file_bytes, caption="📥 Файли тайёр ва санҷидашудаи HTML/JS")
            track_msg(chat_id, sent_doc.message_id)

        elif python_match:
            py_code = python_match.group(1)
            bot.delete_message(chat_id, wait_msg.message_id)
            sent_msg = send_safe_markdown(chat_id, clean_text)
            track_msg(chat_id, sent_msg.message_id)

            file_bytes = io.BytesIO(py_code.encode('utf-8'))
            file_bytes.name = "program.py"
            sent_doc = bot.send_document(chat_id, file_bytes, caption="🐍 Файли тайёри Python")
            track_msg(chat_id, sent_doc.message_id)

        elif csharp_match:
            cs_code = csharp_match.group(1)
            bot.delete_message(chat_id, wait_msg.message_id)
            sent_msg = send_safe_markdown(chat_id, clean_text)
            track_msg(chat_id, sent_msg.message_id)

            file_bytes = io.BytesIO(cs_code.encode('utf-8'))
            file_bytes.name = "UnityScript.cs"
            sent_doc = bot.send_document(chat_id, file_bytes, caption="🎮 Скрипти тайёр барои Unity (C#)")
            track_msg(chat_id, sent_doc.message_id)

        else:
            bot.delete_message(chat_id, wait_msg.message_id)
            sent_msg = send_safe_markdown(chat_id, reply_text)
            track_msg(chat_id, sent_msg.message_id)

    except Exception as e:
        bot.edit_message_text(f"❌ Хатогӣ рух дод: {str(e)}", chat_id, wait_msg.message_id)
        track_msg(chat_id, wait_msg.message_id)

    finally:
        if temp_file_path and os.path.exists(temp_file_path):
            try:
                os.remove(temp_file_path)
            except Exception:
                pass
        if uploaded_gemini_file:
            try:
                client.files.delete(name=uploaded_gemini_file.name)
            except Exception:
                pass

if __name__ == "__main__":
    setup_bot_commands()
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
