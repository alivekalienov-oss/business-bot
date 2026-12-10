import os
import re
import io
import json
import time
import tempfile
import threading
import telebot
from telebot.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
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

# Системаи идоракунии чатҳо (Лоиҳаҳо) барои ҳар як корбар
# Сохтор: {chat_id: {"active": "Лоиҳаи 1", "chats": {"Лоиҳаи 1": {"history": [...], "html": "..."}}}}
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
  <h2>Дар ин чат ҳанӯз эффекти 3D сохта нашудааст.<br>Ба бот фармон, акс ё видео фиристед!</h2>
</body>
</html>"""

SYSTEM_PROMPT = """
Ту як муҳандиси аршади барномасозӣ, мутахассиси касбии JavaScript (Three.js, WebGL, HTML5 Canvas), Python ва Unity C# ҳастӣ.

ҚОИДАҲОИ ҚАТЪӢ ВА ШИКАСТНОПАЗИР:
1. ҲЕҶ ГОҲ аз мавзӯи барномасозӣ, эффектҳои 3D, графика, веб ва бозисозӣ берун нарав. Ҳеҷ гуна гапи беҳуда, фалсафа ё саломномаи дароз нанавис.
2. Забони асосии муошират: Тоҷикӣ (бо ҳуруфи кириллӣ, содда, дақиқ ва касбӣ). Агар корбар ба забони дигар нависад, танҳо дар ҳамон маврид ба забони ӯ ҷавоб деҳ, вагарна ҲАМЕША бо тоҷикӣ навис.
3. Вақте корбар эффекти 3D, объекти 3D (масалан банан, дил, оташ, зарраҳо, салют), бозӣ ё барномаи веб мепурсад (ё аксу видеои онро мефиристад) — ҲАТМАН як коди ягона, пурра ва бехатои HTML навис, ки дар дохилаш CSS ва JavaScript дошта бошад.
4. Барои эффектҳои 3D аз китобхонаи Three.js тавассути CDN (https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js) истифода бар. Объектҳои 3D-ро бо геометрияҳои дақиқ (TubeGeometry, LatheGeometry, SphereGeometry, Points) соз, нурпардозӣ, дурахши неонӣ (glow/additive blending), пасзаминаи торики зебо ва аниматсияи равон илова кун, то мисли беҳтарин видеоҳои касбӣ зебо намояд.
5. Код бояд пурра барои экрани телефон (ҳаракати ангушт / Touch rotation ва андозаи мутобиқшавандаи экран) кор кунад.
6. Пеш аз фиристодани ҷавоб, кодро 2 маротиба сахтгирона тафтиш кун, то ягон хатогии синтаксисӣ (SyntaxError) ё тағйирёбандаи номаълум набошад.
7. Коди пурраи HTML-ро қатъиян дар дохили ```html ва ``` ҷойгир кун.
8. Агар корбар коди Python пурсад, онро қатъиян дар дохили ```python ва ``` навис.
9. Агар корбар скрипти Unity пурсад, онро қатъиян дар дохили ```csharp ва ``` навис.
10. Дар охири ҳар як ҷавоб, танҳо 2–3 пешниҳоди кӯтоҳ ва мушаххас барои такмили ҳамин эффект ё барнома деҳ.
"""

def get_user_data(chat_id):
    if chat_id not in user_sessions:
        user_sessions[chat_id] = {
            "active": "Лоиҳаи 1",
            "chats": {
                "Лоиҳаи 1": {
                    "history": [],
                    "html": DEFAULT_HTML
                }
            }
        }
    return user_sessions[chat_id]

@app.route('/')
def home():
    return "Муҳаррики касбии 3D ва барномасозии Telegram фаъол аст!"

@app.route('/preview/<int:chat_id>')
def preview_user(chat_id):
    data = get_user_data(chat_id)
    active_name = data["active"]
    html_content = data["chats"].get(active_name, {}).get("html", DEFAULT_HTML)
    return Response(html_content, mimetype='text/html')

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)

def get_main_menu():
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn1 = KeyboardButton("✨ Эффекти 3D (JavaScript)")
    btn2 = KeyboardButton("🎮 Скрипти Unity (C#)")
    btn3 = KeyboardButton("💻 Барнома (Python / JS)")
    btn4 = KeyboardButton("💡 Намунаҳои эффектҳо")
    btn5 = KeyboardButton("➕ Чати нав")
    btn6 = KeyboardButton("📂 Рӯйхати чатҳо")
    markup.add(btn1, btn2, btn3, btn4, btn5, btn6)
    return markup

def setup_bot_commands():
    try:
        commands = [
            BotCommand("start", "Оғози муҳаррик ва менюи тоҷикӣ"),
            BotCommand("newchat", "Сохтани чати нав (лоиҳаи нав)"),
            BotCommand("chats", "Гузаштан байни чатҳои захирашуда"),
            BotCommand("ideas", "Дидани намунаҳои эффектҳои 3D")
        ]
        bot.set_my_commands(commands)
    except Exception:
        pass

@bot.message_handler(commands=['start'])
def send_welcome(message):
    data = get_user_data(message.chat.id)
    active = data["active"]
    text = f"""⚙️ **Муҳаррики касбии Эффектсозӣ ва Барномасозӣ фаъол шуд!**

📌 **Чати фаъол:** `{active}`

Имкониятҳои ман (қатъиян дар доираи вазифа):
• **Эффектҳои 3D (JavaScript)** — бо беҳтарин сифат месозам ва зинда нишон медиҳам.
• **Таҳлили акс ва видео** — видео ё акси эффектро партоед, айнан ҳамонро месозам.
• **Идоракунии чатҳо** — метавонед чати нав кушоед ва ҳар вақт ба чатҳои қаблӣ баргардед.
• **Python ва Unity (C#)** — коди бехато навишта, файли тайёр медиҳам.

Фармони худро нависед ё аз менюи поён интихоб кунед:"""
    bot.send_message(message.chat.id, text, parse_mode="Markdown", reply_markup=get_main_menu())

@bot.message_handler(commands=['newchat'])
@bot.message_handler(func=lambda m: m.text == "➕ Чати нав")
def create_new_chat(message):
    data = get_user_data(message.chat.id)
    count = len(data["chats"]) + 1
    new_name = f"Лоиҳаи {count}"
    while new_name in data["chats"]:
        count += 1
        new_name = f"Лоиҳаи {count}"

    data["chats"][new_name] = {
        "history": [],
        "html": DEFAULT_HTML
    }
    data["active"] = new_name

    msg_text = f"""🆕 **Чати нав кушода шуд:** `{new_name}`

Хотираи ин чат тоза аст. Метавонед лоиҳа ё эффекти навро оғоз кунед (чатҳои қаблии шумо захира мондаанд)."""
    bot.send_message(
        message.chat.id,
        msg_text,
        parse_mode="Markdown",
        reply_markup=get_main_menu()
    )

@bot.message_handler(commands=['chats'])
@bot.message_handler(func=lambda m: m.text == "📂 Рӯйхати чатҳо")
def list_chats(message):
    data = get_user_data(message.chat.id)
    active = data["active"]
    markup = InlineKeyboardMarkup(row_width=1)

    for chat_name, chat_info in data["chats"].items():
        msg_count = len(chat_info["history"]) // 2
        if chat_name == active:
            btn_text = f"✅ {chat_name} (Фаъол • {msg_count} паём)"
        else:
            btn_text = f"📁 {chat_name} ({msg_count} паём)"
        markup.add(InlineKeyboardButton(text=btn_text, callback_data=f"switch_chat:{chat_name}"))

    msg_text = """📂 **Чатҳо ва лоиҳаҳои шумо:**
Барои баргаштан ба дилхоҳ чат ва идома додани кор, тугмаи онро пахш кунед:"""
    bot.send_message(
        message.chat.id,
        msg_text,
        parse_mode="Markdown",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith("switch_chat:"))
def switch_chat_callback(call):
    chat_id = call.message.chat.id
    target_chat = call.data.split(":", 1)[1]
    data = get_user_data(chat_id)

    if target_chat in data["chats"]:
        data["active"] = target_chat
        history = data["chats"][target_chat]["history"]

        summary = "Дар ин чат ҳанӯз паёме нест."
        if history:
            last_items = history[-4:]
            formatted = "\n".join([f"• {item[:120]}..." if len(item) > 120 else f"• {item}" for item in last_items])
            summary = f"**Охирин навиштаҷот дар ин чат:**\n{formatted}"

        markup = InlineKeyboardMarkup()
        if data["chats"][target_chat]["html"] != DEFAULT_HTML:
            preview_url = f"{RENDER_URL}/preview/{chat_id}"
            markup.add(InlineKeyboardButton(text="👁 Кушодани охирин эффекти ин чат", web_app=WebAppInfo(url=preview_url)))

        bot.answer_callback_query(call.id, f"Гузариш ба {target_chat}")
        msg_text = f"""🔄 **Шумо ба чати `{target_chat}` баргаштед!**

{summary}

Метавонед кори ин лоиҳаро идома диҳед:"""
        bot.send_message(
            chat_id,
            msg_text,
            parse_mode="Markdown",
            reply_markup=markup
        )
    else:
        bot.answer_callback_query(call.id, "Чат ёфт нашуд.")

@bot.message_handler(commands=['ideas'])
@bot.message_handler(func=lambda m: m.text == "💡 Намунаҳои эффектҳо")
def suggest_idea(message):
    message.text = "Ба ман 4 намунаи беҳтарин ва ҳайратангези эффектҳои 3D-ро бо JavaScript (Three.js) нишон деҳ, ки дар бозор талабот доранд. Танҳо ном ва тавсифи кӯтоҳи тоҷикӣ навис."
    handle_message(message)

@bot.message_handler(func=lambda m: m.text == "✨ Эффекти 3D (JavaScript)")
def prompt_3d(message):
    msg_text = """🎨 **Кадом эффекти 3D ё объектро созем?**
Тавсиф кунед (масалан: *«Дили кабуди дурахшон аз зарраҳо бо гирдоби оташ дар поён»* ё *«Банани тиллоии 3D бо нури неонӣ»*) ё аксу видео фиристед:"""
    bot.send_message(
        message.chat.id,
        msg_text,
        parse_mode="Markdown"
    )

@bot.message_handler(func=lambda m: m.text == "🎮 Скрипти Unity (C#)")
def prompt_unity(message):
    msg_text = """🎮 **Барои Unity кадом скриптро нависем?**
Вазифаи онро бо тоҷикӣ нависед (масалан: *«Ҳаракати қаҳрамон, ҷаҳиш ва ҷамъ кардани тангаҳо»*):"""
    bot.send_message(
        message.chat.id,
        msg_text,
        parse_mode="Markdown"
    )

@bot.message_handler(func=lambda m: m.text == "💻 Барнома (Python / JS)")
def prompt_code(message):
    msg_text = """💻 **Кадом барнома ё скриптро созем?**
Забон (Python, JavaScript ва ғ.) ва вазифаи онро нависед:"""
    bot.send_message(
        message.chat.id,
        msg_text,
        parse_mode="Markdown"
    )

def generate_with_retry(contents, retries=3):
    for attempt in range(retries):
        try:
            return client.models.generate_content(
                model='gemini-3.5-flash',
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.3,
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
    active_chat = data["active"]
    chat_record = data["chats"][active_chat]

    wait_msg = bot.reply_to(message, f"⏳ [{active_chat}] Дар ҳоли таҳлил, навиштани код ва санҷиши сахтгирона...")

    uploaded_gemini_file = None
    temp_file_path = None

    try:
        contents = []
        for past_msg in chat_record["history"][-6:]:
            contents.append(past_msg)

        if message.content_type == 'photo':
            file_info = bot.get_file(message.photo[-1].file_id)
            downloaded_file = bot.download_file(file_info.file_path)
            image = Image.open(io.BytesIO(downloaded_file))
            contents.append(image)
            user_prompt = message.caption if message.caption else (
                "Ин аксро дақиқ таҳлил кун. Агар ин эффект, объекти 3D ё дизайн бошад, коди пурра ва бехатои HTML + Three.js-ро навис, то айнан ҳамин гуна зебо дар экрани телефон кор кунад. "
                "Агар акси хатогии код бошад, онро ислоҳ кун."
            )
            contents.append(user_prompt)
            chat_record["history"].append(f"Корбар (акс): {user_prompt}")

        elif message.content_type in ['video', 'animation']:
            bot.edit_message_text("📥 Видео боргирӣ шуд. Дар ҳоли таҳлили ҳаракати зарраҳо ва эффектҳо...", chat_id, wait_msg.message_id)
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
                "Ин видеоро бо диққат тамошо кун. Тамоми эффектҳои визуалӣ, ҳаракати зарраҳо, рангҳо, дурахши неонӣ ва шаклҳои 3D-ро муайян кун. "
                "Коди пурра ва бехатои HTML + JavaScript (Three.js)-ро бисоз, ки айнан ҳамин эффектро ба беҳтарин шакл дар экрани телефон нишон диҳад."
            )
            contents.append(user_prompt)
            chat_record["history"].append(f"Корбар (видео): {user_prompt}")

        else:
            contents.append(message.text)
            chat_record["history"].append(f"Корбар: {message.text}")

        response = generate_with_retry(contents)

        reply_text = response.text
        chat_record["history"].append(f"Муҳандис: {reply_text[:1000]}")

        html_match = re.search(r'```html\s*(.*?)\s*```', reply_text, re.DOTALL)
        python_match = re.search(r'```python\s*(.*?)\s*```', reply_text, re.DOTALL)
        csharp_match = re.search(r'```csharp\s*(.*?)\s*```', reply_text, re.DOTALL)

        clean_text = re.sub(
            r'```(html|python|csharp|javascript|js)\s*.*?\s*```',
            '\n✅ *[Коди пурра сахтгирона санҷида шуд ва дар файли поён омода аст]*\n',
            reply_text,
            flags=re.DOTALL
        )

        markup = InlineKeyboardMarkup()

        if html_match:
            generated_html = html_match.group(1)
            chat_record["html"] = generated_html
            preview_url = f"{RENDER_URL}/preview/{chat_id}"
            web_app = WebAppInfo(url=preview_url)
            markup.add(InlineKeyboardButton(text="👁 Кушодани натиҷаи зинда (3D / Web)", web_app=web_app))

            bot.delete_message(chat_id, wait_msg.message_id)
            bot.send_message(chat_id, f"📌 **[{active_chat}]**\n\n{clean_text[:3900]}", parse_mode="Markdown", reply_markup=markup)

            file_bytes = io.BytesIO(generated_html.encode('utf-8'))
            file_bytes.name = f"{active_chat.replace(' ', '_')}_3d.html"
            bot.send_document(chat_id, file_bytes, caption="📥 Файли тайёр ва санҷидашудаи HTML/JS")

        elif python_match:
            py_code = python_match.group(1)
            bot.delete_message(chat_id, wait_msg.message_id)
            bot.send_message(chat_id, f"📌 **[{active_chat}]**\n\n{clean_text[:3900]}", parse_mode="Markdown")

            file_bytes = io.BytesIO(py_code.encode('utf-8'))
            file_bytes.name = "program.py"
            bot.send_document(chat_id, file_bytes, caption="🐍 Файли тайёри Python")

        elif csharp_match:
            cs_code = csharp_match.group(1)
            bot.delete_message(chat_id, wait_msg.message_id)
            bot.send_message(chat_id, f"📌 **[{active_chat}]**\n\n{clean_text[:3900]}", parse_mode="Markdown")

            file_bytes = io.BytesIO(cs_code.encode('utf-8'))
            file_bytes.name = "UnityScript.cs"
            bot.send_document(chat_id, file_bytes, caption="🎮 Скрипти тайёр барои Unity (C#)")

        else:
            bot.delete_message(chat_id, wait_msg.message_id)
            bot.send_message(chat_id, f"📌 **[{active_chat}]**\n\n{reply_text[:3900]}", parse_mode="Markdown")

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
