import os
import re
import io
import time
import tempfile
import threading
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

bot = telebot.TeleBot(BOT_TOKEN)
client = genai.Client(api_key=GEMINI_API_KEY)
app = Flask(__name__)

# Системаи захираи пурраи чатҳо (Лоиҳаҳо) то анҷоми лоиҳа
# Сохтор: {chat_id: {"active_id": "1", "counter": 1, "chats": {"1": {"title": "Лоиҳаи нав", "named": False, "history": [...], "html": "..."}}}}
user_sessions = {}

DEFAULT_HTML = """<!DOCTYPE html>
<html lang="tg">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Муҳаррики 3D ва Бозисозӣ</title>
<style>
  body { margin: 0; background: #05050a; color: #00f0ff; font-family: sans-serif; display: flex; justify-content: center; align-items: center; height: 100vh; text-align: center; padding: 20px; }
</style>
</head>
<body>
  <h2>Дар ин лоиҳа ҳанӯз саҳнаи 3D сохта нашудааст.<br>Аввал бо муҳандис маслиҳат кунед ва сипас фармони сохтанро диҳед!</h2>
</body>
</html>"""

SYSTEM_PROMPT = """
Ту як муҳандиси аршади барномасозӣ, меъмори системаҳои бозисозӣ ва мутахассиси касбии JavaScript (Three.js, Babylon.js, Cannon-es / Cannon.js физика, WebGL, GLSL Shaders), Python ва Unity C# ҳастӣ.

ҚОИДАҲОИ ҚАТЪӢ ВА ШИКАСТНОПАЗИР:
1. ИТОАТИ МУТЛАҚ ВА ҲИФЗИ МАВЗӮЪ:
   - Ҳеҷ гоҳ бо корбар мухолифат накун.
   - Ҳеҷ гоҳ аз мавзӯи барномасозӣ, бозисозӣ, эффектҳои 3D ва тарроҳии техникӣ берун нарав.
   - Забони асосии муошират: Тоҷикӣ (бо ҳуруфи кириллӣ, фаҳмо, дақиқ ва касбӣ).

2. ҲОЛАТИ МАСЛИҲАТ ВА СУҲБАТ ПЕШ АЗ КОДНАВИСӢ (ХЕЛЕ МУҲИМ!):
   - Вақте корбар ғояе пешниҳод мекунад, савол медиҳад ё аксу видео мефиристад: ХУДСАРОНА ВА ФАВРАН КОД НАНАВИС!
   - Аввал сухани ӯро гӯш кун, мақсадашро таҳлил кун, нақшаи меъморӣ ва роҳҳои беҳтаринро пешниҳод намо, саволҳои дақиқкунанда пурс ва маслиҳат деҳ.
   - ТАНҲО ВАҚТЕ ки корбар ба таври возеҳ фармони коднависӣ медиҳад (масалан: «Кодро навис», «Бисёр хуб, бисоз», «Тайёр кун», «Оғоз кун сохтанро» ё тугмаи «✅ Тасдиқ ва навиштани код»-ро пахш мекунад), он гоҳ ба навиштани коди пурра гузар!

3. СИФАТИ БАЛАНДИ МУҲАРРИКҲОИ БОЗИСОЗӢ ВА 3D (БЕ КОДҲОИ ОДДӢ ВА БЕЗЕБ):
   - Ҳангоми навиштани коди 3D ё бозӣ бо JavaScript, аз пурқувваттарин китобхонаҳои ройгон тавассути CDN истифода бар:
     * Three.js (r128 ё навтар) + EffectComposer + UnrealBloomPass (барои нурпардозӣ ва дурахши синамоии неонӣ)
     * Cannon.js / Cannon-es (барои физикаи воқеӣ, ҷозиба, бархӯрд ва ҳаракат)
     * Ё Babylon.js (барои бозиҳои мураккаби 3D бо сояҳо ва муҳаррики физикӣ).
   - Ҳеҷ гоҳ шаклҳои оддии зишт насоз; аз геометрияҳои мураккаб, маводҳои дурахшон (MeshStandardMaterial / ShaderMaterial), нурҳои динамикӣ, зарраҳои зиёд (Particles) ва идоракунии пурраи ламсӣ дар телефон (Touch / Joystick) истифода бар.
   - Код бояд пурра дар як файли ягонаи HTML ҷойгир шавад ва пеш аз фиристодан 2 маротиба сахтгирона санҷида шавад, то ягон хатогӣ (SyntaxError) надошта бошад.

4. ҚОИДАИ БАСТАБАНДИИ КОДҲО:
   - Коди пурраи HTML/JS-ро қатъиян дар дохили ```html ва ``` навис.
   - Коди Python-ро қатъиян дар дохили ```python ва ``` навис.
   - Коди Unity C#-ро қатъиян дар дохили ```csharp ва ``` навис.
"""

def get_user_data(chat_id):
    if chat_id not in user_sessions:
        user_sessions[chat_id] = {
            "active_id": "1",
            "counter": 1,
            "chats": {
                "1": {
                    "title": "Лоиҳаи 1 (Нав)",
                    "named": False,
                    "history": [],
                    "html": DEFAULT_HTML
                }
            }
        }
    return user_sessions[chat_id]

def make_short_title(text):
    clean = re.sub(r'\s+', ' ', text).strip()
    if len(clean) > 32:
        return clean[:32] + "..."
    return clean if clean else "Лоиҳаи нав"

@app.route('/')
def home():
    return "Муҳаррики касбии 3D, Физика (Cannon.js) ва Барномасозӣ фаъол аст!"

@app.route('/preview/<int:chat_id>')
def preview_user(chat_id):
    data = get_user_data(chat_id)
    active_id = data["active_id"]
    html_content = data["chats"].get(active_id, {}).get("html", DEFAULT_HTML)
    return Response(html_content, mimetype='text/html')

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)

def get_main_menu():
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn1 = KeyboardButton("✅ Тасдиқ ва навиштани код")
    btn2 = KeyboardButton("🎨 Сохтани расм (Nano Banana)")
    btn3 = KeyboardButton("➕ Чати нав")
    btn4 = KeyboardButton("📂 Чатҳои ман (Бозгашт)")
    btn5 = KeyboardButton("💡 Пешниҳоди ғояи бозӣ/3D")
    markup.add(btn1, btn2, btn3, btn4, btn5)
    return markup

def setup_bot_commands():
    try:
        commands = [
            BotCommand("start", "Оғози муҳаррик ва менюи асосӣ"),
            BotCommand("build", "Тасдиқ ва навиштани коди лоиҳа"),
            BotCommand("newchat", "Кушодани чати нав (захираи қаблӣ)"),
            BotCommand("chats", "Рӯйхати чатҳои захирашуда")
        ]
        bot.set_my_commands(commands)
    except Exception:
        pass

@bot.message_handler(commands=['start'])
def send_welcome(message):
    data = get_user_data(message.chat.id)
    active_id = data["active_id"]
    title = data["chats"][active_id]["title"]
    text = f"""⚙️ **Муҳандиси аршади Барномасозӣ ва Бозисозӣ омода аст!**

📌 **Чати фаъол:** `{title}`

**Тарзи кори нави ман:**
1️⃣ **Аввал маслиҳат мекунем:** Ман дигар худсарона код намепартоям. Аввал ғоя, акс ё видеои шуморо меомӯзам, нақша мекашам ва роҳнамоӣ мекунам.
2️⃣ **Навиштани коди пурқувват:** Вақте шумо гуфтед *«Бисоз»* ё тугмаи **«✅ Тасдиқ ва навиштани код»**-ро пахш кардед, ман бо муҳаррикҳои пурқувват (**Three.js + UnrealBloom + Cannon.js физика / Babylon.js / Unity**) коди бехато менависам.
3️⃣ **Кушодан дар браузери аслӣ:** Натиҷаи 3D дар браузери пурқуввати телефони шумо (Chrome/Safari) кушода мешавад, на дар тирезаи танг.
4️⃣ **Сохтани расм (Nano Banana):** Тугмаи **«🎨 Сохтани расм»**-ро пахш карда, тасвир созед.

Мақсади лоиҳаи худро нависед, то суҳбатро оғоз кунем:"""
    bot.send_message(message.chat.id, text, parse_mode="Markdown", reply_markup=get_main_menu())

@bot.message_handler(commands=['newchat'])
@bot.message_handler(func=lambda m: m.text == "➕ Чати нав")
def create_new_chat(message):
    data = get_user_data(message.chat.id)
    old_id = data["active_id"]
    old_title = data["chats"][old_id]["title"]

    data["counter"] += 1
    new_id = str(data["counter"])
    data["chats"][new_id] = {
        "title": f"Лоиҳаи {new_id} (Нав)",
        "named": False,
        "history": [],
        "html": DEFAULT_HTML
    }
    data["active_id"] = new_id

    msg_text = f"""💾 Лоиҳаи қаблӣ (**«{old_title}»**) пурра захира шуд.

🆕 **Равзанаи нави тоза кушода шуд!**
Ҳоло ин чат пурра холӣ аст. Аввалин паёми шумо номи ин чат мешавад. Чӣ лоиҳаеро оғоз мекунем?"""
    bot.send_message(
        message.chat.id,
        msg_text,
        parse_mode="Markdown",
        reply_markup=get_main_menu()
    )

@bot.message_handler(commands=['chats'])
@bot.message_handler(func=lambda m: m.text == "📂 Чатҳои ман (Бозгашт)")
def list_chats(message):
    data = get_user_data(message.chat.id)
    active_id = data["active_id"]
    markup = InlineKeyboardMarkup(row_width=1)

    for cid, cinfo in data["chats"].items():
        msg_count = len(cinfo["history"]) // 2
        title = cinfo["title"]
        if cid == active_id:
            btn_text = f"✅ {title} (Фаъол • {msg_count} паём)"
        else:
            btn_text = f"📁 {title} ({msg_count} паём)"
        markup.add(InlineKeyboardButton(text=btn_text, callback_data=f"switch_chat:{cid}"))

    msg_text = """📂 **Рӯйхати чатҳо ва лоиҳаҳои шумо:**
Ҳар як чат бо номи мавзӯи аввалаш захира шудааст. Барои баргаштан тугмаро пахш кунед:"""
    bot.send_message(
        message.chat.id,
        msg_text,
        parse_mode="Markdown",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith("switch_chat:"))
def switch_chat_callback(call):
    chat_id = call.message.chat.id
    target_id = call.data.split(":", 1)[1]
    data = get_user_data(chat_id)

    if target_id in data["chats"]:
        data["active_id"] = target_id
        cinfo = data["chats"][target_id]
        history = cinfo["history"]

        summary = "Дар ин чат ҳанӯз навиштаҷот нест."
        if history:
            last_items = history[-4:]
            formatted = "\n".join([f"• {item[:140]}..." if len(item) > 140 else f"• {item}" for item in last_items])
            summary = f"**Охирин суҳбат дар ин лоиҳа:**\n{formatted}"

        markup = InlineKeyboardMarkup()
        if cinfo["html"] != DEFAULT_HTML:
            preview_url = f"{RENDER_URL}/preview/{chat_id}"
            markup.add(InlineKeyboardButton(text="🌐 Кушодани саҳнаи 3D дар браузер", url=preview_url))

        bot.answer_callback_query(call.id, f"Бозгашт ба: {cinfo['title']}")
        msg_text = f"""🔄 **Шумо ба чати «{cinfo['title']}» баргаштед!**
Тамоми хотираи ин лоиҳа барқарор шуд.

{summary}

Кори худро идома диҳед:"""
        bot.send_message(
            chat_id,
            msg_text,
            parse_mode="Markdown",
            reply_markup=markup
        )
    else:
        bot.answer_callback_query(call.id, "Чат ёфт нашуд.")

@bot.message_handler(func=lambda m: m.text == "🎨 Сохтани расм (Nano Banana)")
def prompt_image_gen(message):
    msg_text = """🎨 **Тасвирсозӣ бо Nano Banana (Gemini Image)**
Тавсиф кунед, ки чӣ гуна расм, концепт-арт ё қаҳрамони бозӣ созам (бо тоҷикӣ ё англисӣ нависед):"""
    msg = bot.send_message(
        message.chat.id,
        msg_text,
        parse_mode="Markdown"
    )
    bot.register_next_step_handler(msg, generate_nano_banana_image)

def generate_nano_banana_image(message):
    if not message.text or message.text.startswith("/") or message.text in [
        "✅ Тасдиқ ва навиштани код", "🎨 Сохтани расм (Nano Banana)",
        "➕ Чати нав", "📂 Чатҳои ман (Бозгашт)", "💡 Пешниҳоди ғояи бозӣ/3D"
    ]:
        handle_message(message)
        return

    chat_id = message.chat.id
    wait_msg = bot.reply_to(message, "🎨 Дар ҳоли кашидани тасвир бо муҳаррики Nano Banana...")
    try:
        result = client.models.generate_content(
            model='gemini-2.5-flash-image',
            contents=message.text,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"]
            )
        )
        image_saved = False
        for part in result.candidates[0].content.parts:
            if part.inline_data is not None:
                img_bytes = part.inline_data.data
                bio = io.BytesIO(img_bytes)
                bio.name = "nano_banana_art.png"
                bot.delete_message(chat_id, wait_msg.message_id)
                bot.send_photo(chat_id, bio, caption=f"✨ **Тасвир омода шуд!**\nМавзӯъ: _{message.text}_", parse_mode="Markdown")
                image_saved = True
                break
        if not image_saved:
            bot.edit_message_text("❌ Тасвир сохта нашуд. Лутфан тавсифи дигар нависед.", chat_id, wait_msg.message_id)
    except Exception as e:
        bot.edit_message_text(f"❌ Хатогӣ ҳангоми сохтани расм: {str(e)}", chat_id, wait_msg.message_id)

@bot.message_handler(commands=['build'])
@bot.message_handler(func=lambda m: m.text == "✅ Тасдиқ ва навиштани код")
def trigger_build_code(message):
    message.text = (
        "Ҳамаи маслиҳатҳо тасдиқ шуданд! Акнун бар асоси тамоми суҳбатҳои мо дар ин лоиҳа, коди пурра, мукаммал ва бехаторо навис. "
        "Агар ин саҳнаи 3D ё бозии JavaScript бошад, онро бо беҳтарин сифат (Three.js + UnrealBloomPass + Cannon.js физика ё Babylon.js), "
        "равшании синамоӣ ва идоракунии ламсии телефон бисоз. Пеш аз фиристодан кодро 2 маротиба санҷ."
    )
    handle_message(message)

@bot.message_handler(func=lambda m: m.text == "💡 Пешниҳоди ғояи бозӣ/3D")
def suggest_idea(message):
    message.text = (
        "Ҳамчун муҳандиси бозисозӣ ба ман 3 ғояи беҳтарин барои сохтани бозии 3D (бо Cannon.js физика ва Three.js) ё эффекти ҳайратангез пешниҳод кун. "
        "Ҳанӯз код нанавис, танҳо ғояҳоро фаҳмон, то ман якеашро интихоб кунам."
    )
    handle_message(message)

def generate_with_retry(contents, retries=3):
    for attempt in range(retries):
        try:
            return client.models.generate_content(
                model='gemini-3.5-flash-lite',
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.35,
                )
            )
        except Exception as e:
            if "503" in str(e) and attempt < retries - 1:
                time.sleep(3)
                continue
            raise e

@bot.message_handler(content_types=['text', 'photo', 'video', 'animation'])
def handle_message(message):
    chat_id = message.chat.id
    data = get_user_data(chat_id)
    active_id = data["active_id"]
    chat_record = data["chats"][active_id]

    # Гузоштани номи худкор барои чат аз рӯи паёми аввал
    if not chat_record["named"]:
        if message.content_type == 'text' and not message.text.startswith("/"):
            chat_record["title"] = make_short_title(message.text)
            chat_record["named"] = True
        elif message.content_type == 'photo':
            cap = message.caption if message.caption else "Таҳлили акс"
            chat_record["title"] = make_short_title(f"🖼 {cap}")
            chat_record["named"] = True
        elif message.content_type in ['video', 'animation']:
            cap = message.caption if message.caption else "Таҳлили видео"
            chat_record["title"] = make_short_title(f"🎬 {cap}")
            chat_record["named"] = True

    wait_msg = bot.reply_to(message, f"⏳ [{chat_record['title']}] Дар ҳоли фикр ва таҳлил...")

    uploaded_gemini_file = None
    temp_file_path = None

    try:
        # Ирсоли ТАМОМИ таърихи лоиҳа то анҷоми кор (бе маҳдудияти 3 паём)
        contents = list(chat_record["history"])

        if message.content_type == 'photo':
            file_info = bot.get_file(message.photo[-1].file_id)
            downloaded_file = bot.download_file(file_info.file_path)
            image = Image.open(io.BytesIO(downloaded_file))
            contents.append(image)
            user_prompt = message.caption if message.caption else (
                "Ин аксро дақиқ таҳлил кун ва ба ман фаҳмон, ки дар он чӣ мебинӣ ва чӣ тавр мо онро бо муҳаррикҳои пурқувват (Three.js / Cannon.js / Unity) сохта метавонем. "
                "Агар ман фармони навиштани код надода бошам, аввал нақша ва маслиҳати худро деҳ."
            )
            contents.append(user_prompt)
            chat_record["history"].append(f"Корбар (акс фиристод): {user_prompt}")

        elif message.content_type in ['video', 'animation']:
            bot.edit_message_text("📥 Видео боргирӣ шуд. Дар ҳоли омӯзиши кадрҳо...", chat_id, wait_msg.message_id)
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
                "Ин видеоро бо диққат тамошо кун. Тамоми ҳаракатҳо, физика, зарраҳо ва эффектҳои онро таҳлил кун ва ба ман бигӯ чӣ тавр онро бо беҳтарин сифат созем. "
                "Агар ман фармони навиштани код надода бошам, аввал таҳлил ва нақшаро пешниҳод кун."
            )
            contents.append(user_prompt)
            chat_record["history"].append(f"Корбар (видео фиристод): {user_prompt}")

        else:
            contents.append(message.text)
            chat_record["history"].append(f"Корбар: {message.text}")

        response = generate_with_retry(contents)

        reply_text = response.text
        chat_record["history"].append(f"Муҳандис: {reply_text}")

        html_match = re.search(r'```html\s*(.*?)\s*```', reply_text, re.DOTALL)
        python_match = re.search(r'```python\s*(.*?)\s*```', reply_text, re.DOTALL)
        csharp_match = re.search(r'```csharp\s*(.*?)\s*```', reply_text, re.DOTALL)

        clean_text = re.sub(
            r'```(html|python|csharp|javascript|js)\s*.*?\s*```',
            '\n✅ *[Коди пурра ва санҷидашуда дар файли поён омода аст]*\n',
            reply_text,
            flags=re.DOTALL
        )

        markup = InlineKeyboardMarkup()

        if html_match:
            generated_html = html_match.group(1)
            chat_record["html"] = generated_html
            preview_url = f"{RENDER_URL}/preview/{chat_id}"
            # Кушодан дар браузери аслии телефон (Chrome/Safari), на дар дохили тирезаи хурди Telegram
            markup.add(InlineKeyboardButton(text="🌐 Кушодани 3D / Бозӣ дар Браузер", url=preview_url))

            bot.delete_message(chat_id, wait_msg.message_id)
            bot.send_message(chat_id, f"📌 **[{chat_record['title']}]**\n\n{clean_text[:3900]}", parse_mode="Markdown", reply_markup=markup)

            safe_filename = re.sub(r'[^\w\-]', '_', chat_record['title'])[:25]
            file_bytes = io.BytesIO(generated_html.encode('utf-8'))
            file_bytes.name = f"{safe_filename}_3d.html"
            bot.send_document(chat_id, file_bytes, caption="📥 Файли тайёри HTML/JS (Three.js + Физика)")

        elif python_match:
            py_code = python_match.group(1)
            bot.delete_message(chat_id, wait_msg.message_id)
            bot.send_message(chat_id, f"📌 **[{chat_record['title']}]**\n\n{clean_text[:3900]}", parse_mode="Markdown")

            file_bytes = io.BytesIO(py_code.encode('utf-8'))
            file_bytes.name = "program.py"
            bot.send_document(chat_id, file_bytes, caption="🐍 Файли тайёри Python")

        elif csharp_match:
            cs_code = csharp_match.group(1)
            bot.delete_message(chat_id, wait_msg.message_id)
            bot.send_message(chat_id, f"📌 **[{chat_record['title']}]**\n\n{clean_text[:3900]}", parse_mode="Markdown")

            file_bytes = io.BytesIO(cs_code.encode('utf-8'))
            file_bytes.name = "UnityScript.cs"
            bot.send_document(chat_id, file_bytes, caption="🎮 Скрипти тайёр барои Unity (C#)")

        else:
            bot.delete_message(chat_id, wait_msg.message_id)
            bot.send_message(chat_id, f"📌 **[{chat_record['title']}]**\n\n{reply_text[:3900]}", parse_mode="Markdown")

    except Exception as e:
        bot.edit_message_text(f"❌ Хатогӣ рух дод: {str(e)}", chat_id, wait_msg.message_id)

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
    bot.infinity_polling()
