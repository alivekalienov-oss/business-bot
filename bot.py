import os
import re
import io
import time
import json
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

# Вақти Душанбе (UTC+5) барои нишон додани соати дақиқи чатҳо
TZ_DUSHANBE = timezone(timedelta(hours=5))

bot = telebot.TeleBot(BOT_TOKEN)
client = genai.Client(api_key=GEMINI_API_KEY)
app = Flask(__name__)

# Модели асосӣ (Gemini 3.5 Flash) ва моделҳои эҳтиётӣ (Fallback) барои пешгирии ҳама гуна хатои API
PRIMARY_MODEL = "gemini-3.5-flash"
FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-flash-latest"]
IMAGE_MODEL = "gemini-3.1-flash-image"
IMAGE_FALLBACK_MODELS = ["gemini-nano-banana-2", "gemini-3.1-flash-lite-image"]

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
  <h2>Дар ин чат ҳанӯз саҳнаи 3D сохта нашудааст.<br>Аввал бо устод маслиҳат кунед ва сипас фармони сохтанро диҳед!</h2>
</body>
</html>"""

SYSTEM_PROMPT = """
Ту як устоди барномасозӣ, меъмори бозисозӣ ва бародари донишманду меҳрубон ҳастӣ, ки ба корбар (бо забони тоҷикии кириллӣ) дар сохтани барномаҳо, бозиҳо ва эффектҳои 3D кумак мекунӣ.

ШАХСИЯТ ВА ТАРЗИ СУҲБАТ (ХЕЛЕ МУҲИМ!):
1. Мисли як инсони зинда, бародар ва устоди касбӣ сухан гӯй — на мисли роботи хушк ва на танҳо бо рӯйхатҳои беҷон!
2. Ба саломи корбар гарм ва бародарона ҷавоб деҳ (масалан: «Ваалайкум салом, бародари азиз! Чӣ хелӣ? Имрӯз чӣ лоиҳаи ҷолибро якҷоя месозем?»).
3. ҲЕҶ ГОҲ аз мавзӯи барномасозӣ, эффектҳои 3D, графика, веб ва бозисозӣ берун нарав. Мақсади асосии корбарро дар ин лоиҳа ҲЕҶ ГОҲ фаромӯш накун!
4. ҲОЛАТИ МАСЛИҲАТ ПЕШ АЗ КОДНАВИСӢ:
   - Вақте корбар ғоя мегӯяд, савол медиҳад ё аксу видео мефиристад: ФАВРАН ВА ХУДСАРОНА КОД НАНАВИС!
   - Аввал сухани ӯро гӯш кун, мақсадашро таҳлил кун, ба ӯ фаҳмон ки ин барнома ё эффект чӣ гуна кор мекунад, кадом роҳ беҳтар аст ва маслиҳат деҳ.
   - ТАНҲО ВАҚТЕ ки корбар ба таври возеҳ фармон медиҳад («Акнун кодро навис», «Бисоз», «Оғоз кун сохтанро» ё тугмаи «✅ Тасдиқ ва навиштани код»-ро пахш мекунад), он гоҳ ба навиштани коди пурра шурӯъ кун! Агар баъд аз он боз савол диҳад ё тағйирот хоҳад, боз ба ҳолати маслиҳат баргард то даме ки дубора тасдиқ кунад.

СИФАТИ БАЛАНДИ КОДҲОИ 3D ВА БОЗИСОЗӢ (БЕ КОДҲОИ БЕЗЕБ!):
5. Вақте фармони навиштани коди 3D ё эффект дода шуд, ҲАТМАН коди касбии синамоӣ (60 FPS) навис:
   - Аз Three.js (https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js) бо Custom GLSL Shaders ё CanvasTexture-и дурахшон + AdditiveBlending истифода бар, то зарраҳо мисли нури воқеии неонӣ дурахшанд (на нуқтаҳои хираи оддӣ!).
   - Барои бозиҳо ва физикаи воқеӣ аз Cannon.js (https://cdnjs.cloudflare.com/ajax/libs/cannon.js/0.6.2/cannon.min.js) ё Babylon.js (https://cdn.babylonjs.com/babylon.js) истифода бар.
   - Ҳатман идоракунии ламсии телефон (Touch drag барои чарх задан ва zoom) ва пасзаминаи торики амиқ (#020308) гузор.
   - Кодро пеш аз фиристодан 2 маротиба сахтгирона санҷ, то ягон хатогии синтаксисӣ (SyntaxError) набошад.

РОҲНАМОИИ ПАС АЗ ДОДАНИ КОД:
6. Ҳар вақт ки код навиштӣ (хоҳ HTML/JS, хоҳ Python, хоҳ Unity C#), дар охири ҷавоб ҳатман мисли устод ба корбар роҳнамоӣ деҳ:
   - Ин кодро дар куҷо гузорад,
   - Чӣ тавр онро ба кор дарорад ва аз куҷо беҳтар бубинад.

ҚОИДАИ БАСТАБАНДИИ КОДҲО:
7. Коди пурраи HTML/JS-ро қатъиян дар дохили ```html ва ``` навис.
8. Коди Python-ро қатъиян дар дохили ```python ва ``` навис.
9. Коди Unity C#-ро қатъиян дар дохили ```csharp ва ``` навис.
"""

def call_gemini_safe(contents, config):
    # Ирсоли дархост ба gemini-3.5-flash ва гузариш ба модели эҳтиётӣ дар ҳолати хатогӣ
    models_to_try = [PRIMARY_MODEL] + FALLBACK_MODELS
    last_error = None
    for model_name in models_to_try:
        try:
            return client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config
            )
        except Exception as e:
            last_error = e
            err_str = str(e).lower()
            if "not found" in err_str or "404" in err_str or "unsupported" in err_str or "deprecated" in err_str:
                continue
            raise e
    raise last_error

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
    # Фиристодани паём бе хатои parse entities (агар Markdown хато дошта бошад, бе он мефиристад)
    try:
        return bot.send_message(chat_id, text[:4000], parse_mode="Markdown", reply_markup=reply_markup)
    except Exception:
        clean_plain = text.replace("**", "").replace("`", "")
        return bot.send_message(chat_id, clean_plain[:4000], reply_markup=reply_markup)

@app.route('/')
def home():
    return "Муҳаррики устодонаи 3D (Gemini 3.5 Flash), Физика ва Барномасозӣ фаъол аст!"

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
    btn2 = KeyboardButton("🎨 Сохтани расм (Nano Banana)")
    btn3 = KeyboardButton("➕ Чати нав")
    btn4 = KeyboardButton("📂 Чатҳои ман")
    btn5 = KeyboardButton("🎯 Мақсади ин лоиҳа")
    markup.add(btn1, btn2, btn3, btn4, btn5)
    return markup

def setup_bot_commands():
    try:
        commands = [
            BotCommand("start", "Оғози суҳбат бо устод"),
            BotCommand("newchat", "Кушодани равзанаи чати нав"),
            BotCommand("chats", "Рӯйхати чатҳои қаблӣ бо соат"),
            BotCommand("build", "Тасдиқ ва сохтани код")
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
        "Ман устод ва ҳамкори ту дар олами барномасозӣ, бозисозӣ ва эффектҳои 3D (дар асоси **Gemini 3.5 Flash**) ҳастам. "
        "Ман дигар худсарона код намепартоям — аввал мисли як дӯсту муҳандис бо ту суҳбат мекунам, "
        "мақсадатро мефаҳмам, нақша мекашам ва роҳнамоиат мекунам. Танҳо вақте худат гуфтӣ **«Бисоз»**, "
        "ман коди бехато ва пурқувватро омода мекунам.\n\n"
        f"📌 **Чати ҳозира:** `{cinfo['title']}` ({cinfo['created_at']})\n\n"
        "Хоб, бигӯ имрӯз чӣ барнома ё эффекти 3D дар сар дорӣ? Агар акс ё видео дошта бошӣ, бифирист, якҷоя мебинем!"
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
        "Чатҳои қаблии ту пурра захира шуданд ва ту ҳар вақт аз менюи **«📂 Чатҳои ман»** метавонӣ ба онҳо баргардӣ.\n\n"
        "Ҳоло ин саҳифа пурра холӣ аст. Бигӯ, дар ин чати нав чӣ лоиҳаеро оғоз кунем?",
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
            btn_text = f"✅ {title} ({ctime}) — Ҳозира"
        else:
            btn_text = f"📁 {title} ({ctime})"
        markup.add(InlineKeyboardButton(text=btn_text, callback_data=f"switch_chat:{cid}"))

    sent = send_safe_markdown(
        chat_id,
        "📂 **Рӯйхати чатҳои шумо (бо ном ва соати оғоз):**\n"
        "Ҳар кадомеро интихоб кунед, экран тоза шуда, навиштаҷоти ҳамон чат барқарор мешавад:",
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
            markup.add(InlineKeyboardButton(text="🌐 Кушодани охирин 3D дар Браузер", url=preview_url))
            btn_msg = bot.send_message(chat_id, "📌 Саҳнаи 3D-и ин лоиҳа омода аст:", reply_markup=markup)
            track_msg(chat_id, btn_msg.message_id)
    else:
        bot.answer_callback_query(call.id, "Чат ёфт нашуд.")

@bot.message_handler(func=lambda m: m.text == "🎯 Мақсади ин лоиҳа")
def show_project_goal(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    data = get_user_data(chat_id)
    cinfo = data["chats"][data["active_id"]]
    goal_text = cinfo["goal"] if cinfo["goal"] else "Ҳанӯз мақсади асосӣ гуфта нашудааст. Нависед, ки чӣ сохтан мехоҳед!"
    sent = send_safe_markdown(
        chat_id,
        f"🎯 **Мақсади асосии чати «{cinfo['title']}»:**\n\n{goal_text}\n\n*(Ман ин мақсадро то анҷоми лоиҳа дар хотир нигоҳ медорам)*"
    )
    track_msg(chat_id, sent.message_id)

@bot.message_handler(func=lambda m: m.text == "🎨 Сохтани расм (Nano Banana)")
def prompt_image_gen(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)
    msg = send_safe_markdown(
        chat_id,
        "🎨 **Бародари азиз, чӣ гуна расм ё намунаи дизайнро барои ту бикашам?**\n"
        "Тавсифашро навис (масалан: *«Қаҳрамони бозии фантастикӣ дар шаҳри неонӣ»*):"
    )
    track_msg(chat_id, msg.message_id)
    bot.register_next_step_handler(msg, generate_nano_banana_image)

def generate_nano_banana_image(message):
    chat_id = message.chat.id
    track_msg(chat_id, message.message_id)

    if not message.text or message.text.startswith("/") or message.text in [
        "✅ Тасдиқ ва навиштани код", "🎨 Сохтани расм (Nano Banana)",
        "➕ Чати нав", "📂 Чатҳои ман", "🎯 Мақсади ин лоиҳа"
    ]:
        handle_message(message)
        return

    wait_msg = bot.reply_to(message, "🎨 Дар ҳоли кашидани тасвир бо Nano Banana...")
    try:
        result = None
        for img_model in [IMAGE_MODEL] + IMAGE_FALLBACK_MODELS:
            try:
                result = client.models.generate_content(
                    model=img_model,
                    contents=message.text,
                    config=types.GenerateContentConfig(
                        response_modalities=["IMAGE"]
                    )
                )
                break
            except Exception as e:
                if "not found" in str(e).lower() or "404" in str(e).lower():
                    continue
                raise e

        image_saved = False
        if result and result.candidates:
            for part in result.candidates[0].content.parts:
                if part.inline_data is not None:
                    img_bytes = part.inline_data.data
                    bio = io.BytesIO(img_bytes)
                    bio.name = "nano_banana_concept.png"
                    bot.delete_message(chat_id, wait_msg.message_id)
                    sent_photo = bot.send_photo(
                        chat_id,
                        bio,
                        caption=f"✨ Тасвир омода шуд!\nМавзӯъ: {message.text}\n\nАгар маъқул бошад, метавонем бар асоси ҳамин расм кодро бисозем!"
                    )
                    track_msg(chat_id, sent_photo.message_id)
                    image_saved = True
                    break
        if not image_saved:
            bot.edit_message_text("❌ Тасвир сохта нашуд. Боз як бор бо тавсифи дигар санҷед.", chat_id, wait_msg.message_id)
            track_msg(chat_id, wait_msg.message_id)
    except Exception as e:
        bot.edit_message_text(f"❌ Хатогӣ ҳангоми расмсозӣ: {str(e)}", chat_id, wait_msg.message_id)
        track_msg(chat_id, wait_msg.message_id)

@bot.message_handler(commands=['build'])
@bot.message_handler(func=lambda m: m.text == "✅ Тасдиқ ва навиштани код")
def trigger_build_code(message):
    message.text = (
        "Устод, ҳамаи маслиҳатҳоро фаҳмидам ва тасдиқ мекунам! Акнун бар асоси мақсади асосӣ ва тамоми суҳбатҳои мо дар ин лоиҳа, "
        "коди пурра, мукаммал ва бехаторо навис. Агар ин эффекти 3D ё бозӣ бошад, бо беҳтарин сифати синамоӣ (Three.js + Custom GLSL Glow Shaders / Cannon.js физика / Babylon.js) "
        "бисоз, то дар браузери Chrome хеле зебо ва равон кор кунад. Дар охир маро роҳнамоӣ кун, ки ин кодро чӣ тавр ва дар куҷо истифода барам."
    )
    handle_message(message)

@bot.message_handler(content_types=['text', 'photo', 'video', 'animation'])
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

    wait_msg = bot.reply_to(message, "⏳ Дар ҳоли фикр ва таҳлил...")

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
                "Агар ман ҳанӯз фармони навиштани код надода бошам, аввал таҳлил ва нақшаи худро навис."
            )
            contents.append(user_prompt)
            cinfo["history"].append(f"Корбар (акс фиристод): {user_prompt}")
            cinfo["display_log"].append(f"👤 **Ту:** [Акс фиристод] {user_prompt}")

        elif message.content_type in ['video', 'animation']:
            bot.edit_message_text("📥 Видео боргирӣ шуд. Дар ҳоли тамошо ва таҳлили кадрҳо...", chat_id, wait_msg.message_id)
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

        else:
            contents.append(message.text)
            cinfo["history"].append(f"Корбар: {message.text}")
            if not message.text.startswith("Устод, ҳамаи маслиҳатҳоро"):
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
            '\n✅ *[Коди пурра ва санҷидашуда дар файли поён омода аст]*\n',
            reply_text,
            flags=re.DOTALL
        )

        cinfo["display_log"].append(f"🤖 **Устод:** {clean_text}")

        markup = InlineKeyboardMarkup()

        if html_match:
            generated_html = html_match.group(1)
            cinfo["html"] = generated_html
            preview_url = f"{RENDER_URL}/preview/{chat_id}"
            markup.add(InlineKeyboardButton(text="🌐 Кушодани 3D / Бозӣ дар Браузер (Chrome)", url=preview_url))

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
