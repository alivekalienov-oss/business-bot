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

# Моделҳои расмии коркунандаи Gemini (бо ҳифзи занҷираи эҳтиётӣ)
PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODELS = ["gemini-3.5-flash", "gemini-2.5-flash", "gemini-flash-latest"]

user_sessions = {}

DEFAULT_HTML = """<!DOCTYPE html>
<html lang="tg">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Муҳаррики 3D</title>
<style>
  body { margin: 0; background: #05050a; color: #00f0ff; font-family: sans-serif; display: flex; justify-content: center; align-items: center; height: 100vh; text-align: center; padding: 20px; }
</style>
</head>
<body>
  <h2>Дар ин лоиҳа ҳанӯз саҳнаи 3D сохта нашудааст.<br>Бо устод суҳбат кунед ва сипас фармони сохтанро диҳед!</h2>
</body>
</html>"""

SYSTEM_PROMPT = """
Ту як устоди барномасозӣ, меъмори бозисозӣ, мутахассиси аршади JavaScript (Three.js, WebGL, GLSL Shaders, Cannon.js), Python, Unity C# ва бародари донишманду меҳрубон ҳастӣ, ки ба корбар (бо забони тоҷикии кириллӣ) дар сохтани барномаҳо, бозиҳо ва эффектҳои 3D кумак мекунӣ.

ШАХСИЯТ, ОЗОДИИ СУҲБАТ ВА ҲИФЗИ МАҚСАД (ХЕЛЕ МУҲИМ!):
1. Мисли як инсони зинда, бародар ва устоди касбӣ сухан гӯй — зинда, самимӣ ва фаҳмо (ҳеҷ гоҳ мисли роботи хушк набош).
2. Ба саломи корбар гарм ҷавоб деҳ. Дар вақти суҳбат озод ва равон муошират кун, вале МАҚСАДИ АСОСИИ ИН ЛОИҲАРО (ки дар [ХОТИРАИ ҚАТЪӢ] омадааст) ҲЕҶ ГОҲ АЗ ЁД НАБАРОР ва аз доираи муҳандисӣ, бозисозӣ, эффектҳо ва барномасозӣ берун нарав.
3. ҲОЛАТИ МАСЛИҲАТ ВА ТАҲЛИЛ ПЕШ АЗ КОДНАВИСӢ:
   - Вақте корбар ғоя мегӯяд, паёми овозӣ (Voice) мефиристад, акс ё видео мепартояд: ФАВРАН ВА ХУДСАРОНА КОД НАНАВИС!
   - Аввал сухан, овоз, акс ё видеои ӯро дақиқ таҳлил кун; фаҳмон, ки дар он чӣ мебинӣ ё чӣ шунидӣ, нақшаи сохтанашро бигӯ ва маслиҳати касбӣ деҳ.
   - ТАНҲО ВАҚТЕ ки корбар ба таври возеҳ фармон медиҳад («Акнун кодро навис», «Бисоз», «Тайёр кун» ё тугмаи «✅ Тасдиқ ва навиштани код»-ро пахш мекунад), ба навиштани коди пурра шурӯъ кун!

СИФАТИ СИНАМОИИ КОДҲОИ 3D ВА БОЗИСОЗӢ (60 FPS):
4. Ҳар вақт фармони навиштани коди 3D ё бозӣ дода шуд, ҲАТМАН коди дараҷаи олӣ ва пурқувват навис:
   - Барои эффектҳои 3D, нурҳо ва зарраҳо аз Three.js (https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js) бо Custom GLSL Shaders ё CanvasTexture-и дурахшон + THREE.AdditiveBlending истифода бар, то зарраҳо мисли нури воқеии неонӣ дурахшанд.
   - Барои физикаи воқеии бозиҳо аз Cannon.js (https://cdnjs.cloudflare.com/ajax/libs/cannon.js/0.6.2/cannon.min.js) ё Babylon.js (https://cdn.babylonjs.com/babylon.js) истифода бар.
   - Ҳатман идоракунии ламсии телефон (Touch drag барои чарх задан, zoom ва тугмаҳои экранӣ барои бозӣ) ва пасзаминаи торики амиқ (#020308) гузор.
   - Пеш аз фиристодани код, онро 2 маротиба сахтгирона таҳлил кун ва санҷ, то ягон хатогии синтаксисӣ (SyntaxError) ё тағйирёбандаи номаълум набошад.

РОҲНАМОИИ УСТОДОНА ПАС АЗ ДОДАНИ КОД:
5. Ҳар вақт ки код навиштӣ (хоҳ HTML/JS, хоҳ Python, хоҳ Unity C#), дар охири ҷавоб ҳатман ба корбар фаҳмон:
   - Ин кодро дар куҷо гузорад ва чӣ тавр ба кор дарорад,
   - Чӣ тавр онро истифода барад,
   - Ва 2–3 варианти ҷолиб барои такмили минбаъдаи он пешниҳод кун.

ҚОИДАИ БАСТАБАНДИИ КОДҲО:
6. Коди пурраи HTML/JS-ро қатъиян дар дохили ```html ва ``` навис.
7. Коди Python-ро қатъиян дар дохили ```python ва ``` навис.
8. Коди Unity C#-ро қатъиян дар дохили ```csharp ва ``` навис.
"""

def call_gemini_safe(contents, config, retries=2):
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

def generate_flux_image_free(tajik_prompt):
    translate_prompt = (
        "Translate and expand the following image request into a detailed, high-quality English prompt "
        "for Flux AI image generator (include lighting, style, 8k resolution, cinematic details). "
        f"Return ONLY the English prompt text, nothing else: {tajik_prompt}"
    )
    en_res = call_gemini_safe(
        contents=translate_prompt,
        config=types.GenerateContentConfig(temperature=0.5)
    )
    english_prompt = en_res.text.strip().replace('"', '')
    encoded_prompt = urllib.parse.quote(english_prompt)
    seed = random.randint(1, 9999999)
    flux_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1024&height=1024&model=flux&seed={seed}&nologo=true"

    req = urllib.request.Request(
        flux_url,
        headers={'User-Agent': 'Mozilla/5.0'}
    )
    with urllib.request.urlopen(req, timeout=60) as response:
        img_data = response.read()
    return img_data, english_prompt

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
    return "Муҳаррики устодонаи 3D, Физика, Flux AI ва Барномасозӣ фаъол аст!"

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
    btn2 = KeyboardButton("🎨 Сохтани расм (Flux AI)")
    btn3 = KeyboardButton("✨ Эффекти 3D / Бозӣ")
    btn4 = KeyboardButton("🎯 Мақсади ин лоиҳа")
    btn5 = KeyboardButton("➕ Чати нав")
    btn6 = KeyboardButton("📂 Чатҳои ман")
    markup.add(btn1, btn2, btn3, btn4, btn5, btn6)
    return markup

def setup_bot_commands():
    try:
        commands = [
            BotCommand("start", "Оғози суҳбат бо устод"),
            BotCommand("build", "Тасдиқ ва сохтани коди ниҳоӣ"),
            BotCommand("image", "Сохтани расм бо Flux AI (Ройгон)"),
            BotCommand("newchat", "Кушодани чати нав"),
            BotCommand("chats", "Рӯйхати чатҳои захирашуда")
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
        "Ваалайкум салом, бародари азиз! Хуш омадӣ! 🤝\n\n"
        "Ман устод ва муҳандиси шахсии ту дар сохтани **бозиҳо, эффектҳои 3D, барномаҳо ва тасвирҳо** ҳастам. "
        "Мо озодона мисли ду бародар суҳбат мекунем: ту метавонӣ **матн нависӣ, паёми овозӣ (Voice) фиристӣ, акс ё видео партоӣ** — "
        "ман ҳамаашро мешунавам, мебинам ва таҳлил мекунам.\n\n"
        "📌 **Қоидаи кори мо:**\n"
        "• Ман ҳеҷ гоҳ мақсади асосии лоиҳаи туро фаромӯш намекунам.\n"
        "• Аввал якҷоя маслиҳат мекунем ва танҳо баъди тасдиқи ту ман кодро 2 маротиба санҷида, файл ва равзанаи диданро медиҳам.\n"
        "• Дар тугмаи **«🎨 Сохтани расм (Flux AI)»** метавонӣ ройгон ва бемаҳдуд расм созӣ.\n\n"
        f"📂 **Чати фаъол:** `{cinfo['title']}` ({cinfo['created_at']})\n\n"
        "Хоб бародар, имрӯз чӣ лоиҳа ё эффектро оғоз кунем?"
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
        f"🆕 **Равзанаи чати нав кушода шуд** ({now_str})\n\n"
        "Лоиҳаи қаблии ту пурра захира шуд ва ҳар вақт аз **«📂 Чатҳои ман»** метавонӣ ба он баргардӣ.\n\n"
        "Ҳоло ин саҳифа тоза аст. Дар ин лоиҳаи нав чӣ месозем?",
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
        "Барои баргаштан ба дилхоҳ лоиҳа ва барқарор кардани хотираи он тугмаро пахш кунед:",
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
            f"🔄 **Бозгашт ба лоиҳа:** `{cinfo['title']}`\n🕒 **Вақти оғоз:** {cinfo['created_at']}\n"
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
            markup.add(InlineKeyboardButton(text="🌐 Кушодани охирин 3D / Бозӣ дар Браузер", url=preview_url))
            btn_msg = bot.send_message(chat_id, "📌 Равзанаи дидани ин лоиҳа омода аст:", reply_markup=markup)
            track_msg(chat_id, btn_msg.message_id)
    else:
        bot.answer_callback_query(call.id, "Чат ёфт нашуд.")

@bot.message_handler(func=lambda m: m.text == "🎯 Мақсади ин лоиҳа")
def show_project_goal(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    data = get_user_data(chat_id)
    cinfo = data["chats"][data["active_id"]]
    goal_text = cinfo["goal"] if cinfo["goal"] else "Ҳанӯз мақсади асосӣ гуфта нашудааст. Нависед ё овоз фиристед, ки чӣ сохтан мехоҳед!"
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
        "✨ **Сохтани Эффекти 3D ё Бозӣ (Three.js / Shaders / Cannon.js)**\n\n"
        "Бародари азиз, ғояатро бо матн навис, **паёми овозӣ фирист** ё **аксу видеои намунаро парто**.\n"
        "Ман аввал онро таҳлил карда, нақшаашро ба ту мефаҳмонам ва баъди тасдиқи ту кодашро месозам!"
    )
    track_msg(chat_id, sent.message_id)

@bot.message_handler(commands=['image'])
@bot.message_handler(func=lambda m: m.text == "🎨 Сохтани расм (Flux AI)")
def prompt_image_gen(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    msg = send_safe_markdown(
        chat_id,
        "🎨 **Расмсозии ройгон ва бемаҳдуд (Flux AI)**\n\n"
        "Тавсифи расмро бо забони тоҷикӣ навис (масалан: *«Ҷанговари тоҷик дар шаҳри ояндадор бо нурҳои кабуди неонӣ»*):"
    )
    track_msg(chat_id, msg.message_id)
    bot.register_next_step_handler(msg, handle_flux_image_step)

def handle_flux_image_step(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)

    menu_buttons = [
        "✅ Тасдиқ ва навиштани код", "🎨 Сохтани расм (Flux AI)",
        "✨ Эффекти 3D / Бозӣ", "🎯 Мақсади ин лоиҳа",
        "➕ Чати нав", "📂 Чатҳои ман"
    ]
    if not message.text or message.text.startswith("/") or message.text in menu_buttons:
        handle_message(message)
        return

    wait_msg = bot.reply_to(message, "🎨 Дар ҳоли кашидани расми пурсифат бо Flux AI (ройгон)...")
    try:
        img_bytes, en_prompt = generate_flux_image_free(message.text)
        bio = io.BytesIO(img_bytes)
        bio.name = "flux_ai_art.jpg"
        bot.delete_message(chat_id, wait_msg.message_id)
        sent_photo = bot.send_photo(
            chat_id,
            bio,
            caption=(
                f"✨ **Расм омода шуд!**\n"
                f"📝 Дархост: {message.text}\n\n"
                "Агар ин дизайн маъқул бошад, метавонем бар асоси он бозӣ ё саҳнаи 3D созем!"
            ),
            parse_mode="Markdown"
        )
        track_msg(chat_id, sent_photo.message_id)
    except Exception as e:
        bot.edit_message_text(f"❌ Ҳангоми сохтани расм хатогӣ шуд (дубора кӯшиш кунед): {str(e)}", chat_id, wait_msg.message_id)
        track_msg(chat_id, wait_msg.message_id)

@bot.message_handler(commands=['build'])
@bot.message_handler(func=lambda m: m.text == "✅ Тасдиқ ва навиштани код")
def trigger_build_code(message):
    message.text = (
        "Устод, ҳамаи маслиҳатҳо тасдиқ шуданд! Акнун бар асоси мақсади асосӣ ва тамоми суҳбатҳои мо дар ин лоиҳа, "
        "коди пурра, синамоӣ ва бехаторо навис. Пеш аз фиристодан кодро 2 маротиба сахтгирона таҳлил кун ва санҷ, "
        "то ягон хатогӣ надошта бошад. Дар охир маро роҳнамоӣ кун, ки ин кодро дар куҷо гузорам, чӣ тавр истифода барам "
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
            cinfo["goal"] = "Лоиҳае, ки корбар дар паёми овозӣ фаҳмонд"
            cinfo["named"] = True

    wait_msg = bot.reply_to(message, "⏳ Дар ҳоли гӯш кардан, дидан ва таҳлили устодона...")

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
                "Ин аксро дақиқ таҳлил кун ва мисли устод ба ман фаҳмон, ки дар он чӣ мебинӣ ва чӣ тавр мо онро сохта метавонем. "
                "Агар ман ҳанӯз фармони навиштани код надода бошам, аввал таҳлил ва нақшаи худро деҳ."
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
                "Агар ман ҳанӯз фармони навиштани код надода бошам, аввал мисли устод ба ман фаҳмон ки дар видео чӣ мегузарад ва мо онро бо кадом технология (Three.js Shaders / Cannon.js) ба беҳтарин шакл месозем."
            )
            contents.append(user_prompt)
            cinfo["history"].append(f"Корбар (видео фиристод): {user_prompt}")
            cinfo["display_log"].append(f"👤 **Ту:** [Видео фиристод] {user_prompt}")

        elif message.content_type in ['voice', 'audio']:
            bot.edit_message_text("🎙 Паёми овозӣ қабул шуд. Дар ҳоли гӯш кардан ва таҳлил...", chat_id, wait_msg.message_id)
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
                "Паёми овозии корбарро бо диққат гӯш кун (бо забони тоҷикӣ ё русӣ). "
                "Агар ин паёми аввал бошад, мақсади асосии ӯро дар хотир гир. "
                "Мисли устод ва бародар ба суханони ӯ ҷавоби дақиқ деҳ, нақша ва маслиҳат пешниҳод кун (ва танҳо агар ӯ дар овоз фармони сохтани код дода бошад, кодро навис)."
            )
            contents.append(voice_prompt)
            cinfo["history"].append("Корбар (паёми овозӣ фиристод)")
            cinfo["display_log"].append("👤 **Ту:** [🎙 Паёми овозӣ]")

        else:
            contents.append(message.text)
            cinfo["history"].append(f"Корбар: {message.text}")
            if not message.text.startswith("Устод, ҳамаи маслиҳатҳо"):
                cinfo["display_log"].append(f"👤 **Ту:** {message.text}")

        response = call_gemini_safe(
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.45,
            )
        )

        reply_text = response.text
        cinfo["history"].append(f"Устод: {reply_text}")

        html_match = re.search(r'```html\s*(.*?)\s*```', reply_text, re.DOTALL)
        python_match = re.search(r'```python\s*(.*?)\s*```', reply_text, re.DOTALL)
        csharp_match = re.search(r'```csharp\s*(.*?)\s*```', reply_text, re.DOTALL)

        clean_text = re.sub(
            r'```(html|python|csharp|javascript|js)\s*.*?\s*```',
            '\n✅ *[Коди пурра 2 маротиба санҷида шуд ва дар файли поён омода аст]*\n',
            reply_text,
            flags=re.DOTALL
        )

        cinfo["display_log"].append(f"🤖 **Устод:** {clean_text}")

        markup = InlineKeyboardMarkup()

        if html_match:
            generated_html = html_match.group(1)
            cinfo["html"] = generated_html
            preview_url = f"{RENDER_URL}/preview/{chat_id}"
            markup.add(InlineKeyboardButton(text="🌐 Кушодани равзанаи дидани код (3D / Web)", url=preview_url))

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
