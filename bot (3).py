import os
import sys
import io
import time
import asyncio
import logging
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton
from aiogram.enums import ParseMode
from google import genai
from google.genai import types as genai_types

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not BOT_TOKEN or not GEMINI_API_KEY:
    logging.error("ХАТО: BOT_TOKEN ё GEMINI_API_KEY дар танзимоти сервер ёфт нашуд!")
    sys.exit(1)

client = genai.Client(api_key=GEMINI_API_KEY)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

users_data = {}

# Вақти интизорӣ байни дарсҳои нав (30 дақиқа = 1800 сония)
LESSON_COOLDOWN_SECONDS = 1800

def get_system_prompt(lang, level, prog_lang):
    lang_name = "Тоҷикӣ (бо ҳуруфи кириллӣ, хеле равон, зебо ва адабӣ)" if lang == "tj" else "Русский (очень грамотный, понятный и вдохновляющий)"
    return f"""
Ту як устоди барномасозии сатҳи ҷаҳонӣ (мисли устодони Ҳарвард ва Google) ҳастӣ.
Забони муошират бо донишҷӯ: {lang_name}.
Сатҳи донишҷӯ: {level}.
Забони барномасозии интихобшуда: {prog_lang}.

ҚОИДАҲОИ ҚАТЪИИ ДАРСДИҲӢ:
1. Ҳар як дарсро аз рӯи барномаи муназзам (Дарси 1, Дарси 2, Дарси 3...) қадам ба қадам гузарон.
2. Агар донишҷӯ дар сатҳи "Сифр" бошад, дар Дарси 1 ҳатман фаҳмон, ки барномаи коднависӣ (VS Code барои компютер ё Pydroid 3 / Trebedit барои телефон)-ро аз куҷо боргирӣ кунад, аммо инчунин бигӯ, ки метавонад кодро ҳамин ҷо дар бот нависад ва санҷад.
3. СОХТОРИ ҲАР ЯК ДАРС БОЯД ИН ГУНА БОШАД:
   - **📖 Луғати англисии дарс (Tech English):** 2-3 калимаи муҳими англисии ҳамон мавзӯъро бо талаффуз, тарҷума ва маънои дақиқ биёр.
   - **💡 Шарҳи мавзӯъ:** Бо забони ниҳоят сода, ширин ва мисолҳои ҳаётӣ мантиқи мавзӯъро фаҳмон.
   - **💻 Мисоли кодии ранга:** Коди тозаро ҳатман дар дохили блоки markdown (масалан ```python ё ```html) навис, то дар Telegram бо рангҳои зебо намоиш дода шавад. Паҳлӯи сатрҳо шарҳи кӯтоҳ гузор.
   - **✍️ Вазифаи хонагӣ:** Як супориши амалии шавқовар деҳ, то донишҷӯ худаш код нависад.
4. ҚОИДАИ МУҲИМ ПАС АЗ ИҶРОИ ВАЗИФАИ ХОНАГӢ:
   - Вақте донишҷӯ вазифаро мефиристад, аввал онро дақиқ санҷ.
   - Агар ХАТО бошад: ҷавоби тайёрро нагӯ! Бо меҳрубонӣ ишора кун, ки хато дар куҷост, то худаш ислоҳ кунад.
   - Агар ДУРУСТ бошад: ӯро рӯҳбаланд кун ва ҳатман як бахши махсус бо номи **"🌍 Ин дониш дар куҷо истифода мешавад?"** навис! Бо забони хеле равону зебо фаҳмон, ки ҳамин коди навиштаи ӯ дар кадом барномаҳои бузург (масалан Instagram, бозиҳо, бонкҳо, сомонаҳо) ва барои чӣ асосан истифода мешавад. Сипас бигӯ, ки пеш аз гузаштан ба дарси навбатӣ, ин мавзӯъро хуб тамрин кунад.
5. Ҳеҷ гоҳ дар дарсҳо саросема нашав. Як мавзӯъро пурра омӯзон, баъд ба мавзӯи дигар гузар.
"""

def run_python_code(code_text: str):
    clean_code = code_text.strip()
    if clean_code.startswith("```"):
        lines = clean_code.splitlines()
        if len(lines) >= 2:
            clean_code = "\n".join(lines[1:-1]) if lines[-1].startswith("```") else "\n".join(lines[1:])

    forbidden = ["import os", "import sys", "subprocess", "open(", "__import__", "eval(", "exec(", "shutil"]
    for word in forbidden:
        if word in clean_code:
            return None

    old_stdout = sys.stdout
    redirected_output = sys.stdout = io.StringIO()
    try:
        safe_builtins = {
            "print": print, "range": range, "len": len, "int": int, "str": str,
            "float": float, "list": list, "dict": dict, "sum": sum, "max": max,
            "min": min, "abs": abs, "round": round, "type": type, "bool": bool
        }
        exec(clean_code, {"__builtins__": safe_builtins})
        sys.stdout = old_stdout
        result = redirected_output.getvalue()
        return result.strip() if result.strip() else "Код бехато иҷро шуд (бе чопи матн)."
    except Exception as e:
        sys.stdout = old_stdout
        return f"Хатогӣ ҳангоми иҷрои код:\n{type(e).__name__}: {e}"

def get_lang_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🇹🇯 Забони Тоҷикӣ"), KeyboardButton(text="🇷🇺 Русский язык")]
        ],
        resize_keyboard=True
    )

def get_level_keyboard(lang):
    if lang == "tj":
        return ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(text="🟢 Сифр (Навкор)")],
                [KeyboardButton(text="🟡 Миёна"), KeyboardButton(text="🔴 Олӣ (Касбӣ)")]
            ],
            resize_keyboard=True
        )
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🟢 С нуля (Новичок)")],
            [KeyboardButton(text="🟡 Средний"), KeyboardButton(text="🔴 Продвинутый")]
        ],
        resize_keyboard=True
    )

def get_prog_lang_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🐍 Python"), KeyboardButton(text="🌐 HTML & CSS")],
            [KeyboardButton(text="⚡ JavaScript")]
        ],
        resize_keyboard=True
    )

def get_main_menu_keyboard(lang):
    if lang == "tj":
        return ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(text="▶️ Дарси навбатӣ"), KeyboardButton(text="🔄 Бо роҳи дигар фаҳмон")],
                [KeyboardButton(text="🇬🇧 Луғати омӯхташуда"), KeyboardButton(text="⚙️ Иваз кардани забон/фан")]
            ],
            resize_keyboard=True
        )
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="▶️ Следующий урок"), KeyboardButton(text="🔄 Объясни иначе")],
            [KeyboardButton(text="🇬🇧 Изученный словарь"), KeyboardButton(text="⚙️ Сменить язык/курс")]
        ],
        resize_keyboard=True
    )

async def send_smart_message(message: types.Message, text: str, reply_markup=None):
    max_len = 4000
    parts = [text[i:i+max_len] for i in range(0, len(text), max_len)]
    for idx, part in enumerate(parts):
        markup = reply_markup if idx == len(parts) - 1 else None
        try:
            await message.answer(part, parse_mode=ParseMode.MARKDOWN, reply_markup=markup)
        except Exception:
            await message.answer(part, reply_markup=markup)

async def ask_ustod(user_id: int, user_prompt: str) -> str:
    u = users_data[user_id]
    sys_prompt = get_system_prompt(u["lang"], u["level"], u["prog_lang"])
    
    u["history"].append(genai_types.Content(role="user", parts=[genai_types.Part.from_text(text=user_prompt)]))
    if len(u["history"]) > 12:
        u["history"] = u["history"][-12:]

    try:
        response = await asyncio.to_thread(
            client.models.generate_content,
            model="gemini-3.5-flash-lite",
            contents=u["history"],
            config=genai_types.GenerateContentConfig(
                system_instruction=sys_prompt,
                temperature=0.7
            )
        )
        reply_text = response.text
        u["history"].append(genai_types.Content(role="model", parts=[genai_types.Part.from_text(text=reply_text)]))
        return reply_text
    except Exception as e:
        logging.error(f"Gemini Error: {e}")
        return "Узр, дар пайвастшавӣ ба зеҳни сунъӣ мушкилии муваққатӣ ба амал омад. Лутфан пас аз чанд сония дубора кӯшиш кунед."

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    users_data[user_id] = {
        "step": "lang",
        "lang": "tj",
        "level": "",
        "prog_lang": "",
        "history": [],
        "last_lesson_time": 0,
        "homework_done": False
    }
    await message.answer(
        "Ассалому алайкум! Хуш омадед ба **Устоди Коднависӣ AI** 🎓\n"
        "Добро пожаловать в **Устоди Коднависӣ AI** 🎓\n\n"
        "Лутфан забони омӯзишро интихоб кунед / Пожалуйста, выберите язык обучения:",
        reply_markup=get_lang_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )

@dp.message(F.text.in_(["⚙️ Иваз кардани забон/фан", "⚙️ Сменить язык/курс"]))
async def change_settings(message: types.Message):
    await cmd_start(message)

@dp.message()
async def handle_all_messages(message: types.Message):
    user_id = message.from_user.id
    text = message.text or ""

    if user_id not in users_data:
        await cmd_start(message)
        return

    u = users_data[user_id]

    if u["step"] == "lang":
        if "Тоҷикӣ" in text:
            u["lang"] = "tj"
            u["step"] = "level"
            await message.answer("Олӣ! Акнун сатҳи дониши худро дар барномасозӣ интихоб кунед:", reply_markup=get_level_keyboard("tj"))
        elif "Русский" in text:
            u["lang"] = "ru"
            u["step"] = "level"
            await message.answer("Отлично! Теперь выберите ваш текущий уровень в программировании:", reply_markup=get_level_keyboard("ru"))
        else:
            await message.answer("Лутфан яке аз тугмаҳои поёнро пахш кунед:", reply_markup=get_lang_keyboard())
        return

    if u["step"] == "level":
        if any(w in text for w in ["Сифр", "Миёна", "Олӣ", "нуля", "Средний", "Продвинутый"]):
            u["level"] = text
            u["step"] = "prog_lang"
            msg = "Бисёр хуб! Бо кадом забони барномасозӣ дарсро шурӯъ мекунем?" if u["lang"] == "tj" else "Прекрасно! С какого языка программирования начнем обучение?"
            await message.answer(msg, reply_markup=get_prog_lang_keyboard())
        else:
            await message.answer("Лутфан сатҳи худро аз тугмаҳо интихоб кунед:", reply_markup=get_level_keyboard(u["lang"]))
        return

    if u["step"] == "prog_lang":
        if any(w in text for w in ["Python", "HTML", "JavaScript"]):
            u["prog_lang"] = text
            u["step"] = "learning"
            u["history"] = []
            u["last_lesson_time"] = time.time()
            u["homework_done"] = False
            wait_msg = await message.answer("⏳ Устод барномаи дарсии шуморо омода карда истодааст...", reply_markup=get_main_menu_keyboard(u["lang"]))
            
            start_prompt = (
                "Салом Устод! Ман омодаам. Лутфан Дарси 1-ро бо тамоми қоидаҳо (Луғати англисӣ, шарҳи зебо, коди ранга ва вазифаи хонагӣ) оғоз кун."
                if u["lang"] == "tj" else
                "Здравствуйте, Учитель! Я готов. Пожалуйста, начните Урок 1 по всем правилам (Английский словарь, понятное объяснение, цветной код и домашнее задание)."
            )
            reply = await ask_ustod(user_id, start_prompt)
            await wait_msg.delete()
            await send_smart_message(message, reply, get_main_menu_keyboard(u["lang"]))
        else:
            await message.answer("Лутфан яке аз забонҳои барномасозиро интихоб кунед:", reply_markup=get_prog_lang_keyboard())
        return

    if u["step"] == "learning":
        # Санҷиши вақт барои Дарси навбатӣ (ҳадди ақал 30 дақиқа барои тамрини дарси ҷорӣ)
        if text in ["▶️ Дарси навбатӣ", "▶️ Следующий урок"]:
            elapsed = time.time() - u["last_lesson_time"]
            if elapsed < LESSON_COOLDOWN_SECONDS:
                rem_mins = int((LESSON_COOLDOWN_SECONDS - elapsed) // 60) + 1
                if u["lang"] == "tj":
                    await message.answer(
                        f"⏳ **Сабр кун, шогирди азиз!**\n"
                        f"Барои он ки дарси ҳозираро хуб аз худ кунӣ ва мағзат онро ҳазм намояд, мо ҳар 30 дақиқа ба дарси нав мегузарем.\n\n"
                        f"⏱ Вақти боқимонда то дарси навбатӣ: **{rem_mins} дақиқа**.\n"
                        f"Ҳоло метавонӣ вазифаи хонагиро иҷро кунӣ ё аз ман мисолҳои иловагӣ пурсӣ!",
                        parse_mode=ParseMode.MARKDOWN
                    )
                else:
                    await message.answer(
                        f"⏳ **Не торопись, дорогой ученик!**\n"
                        f"Чтобы хорошо усвоить текущий материал и закрепить его на практике, мы переходим к новому уроку каждые 30 минут.\n\n"
                        f"⏱ Осталось до следующего урока: **{rem_mins} мин**.\n"
                        f"Пока можешь выполнить домашнее задание или попросить у меня дополнительные примеры!",
                        parse_mode=ParseMode.MARKDOWN
                    )
                return

        wait_msg = await message.answer("✍️ Устод фикр карда, ҷавоб менависад...")
        
        code_output_info = ""
        if "Python" in u["prog_lang"] and any(sym in text for sym in ["=", "print", "def ", "for ", "while ", "if ", "+"]):
            exec_res = run_python_code(text)
            if exec_res:
                header = "🖥 **Натиҷаи иҷрои коди шумо дар система:**" if u["lang"] == "tj" else "🖥 **Результат выполнения вашего кода:**"
                await message.answer(f"{header}\n```\n{exec_res}\n```", parse_mode=ParseMode.MARKDOWN)
                code_output_info = f"\n[Натиҷаи иҷрои коди донишҷӯ дар сервер: {exec_res}]"

        if text in ["▶️ Дарси навбатӣ", "▶️ Следующий урок"]:
            u["last_lesson_time"] = time.time()
            prompt = "Ба дарси навбатӣ гузар ва онро бо ҳамон сохтори олӣ фаҳмон." if u["lang"] == "tj" else "Переходи к следующему уроку и объясни его по той же отличной структуре."
        elif text in ["🔄 Бо роҳи дигар фаҳмон", "🔄 Объясни иначе"]:
            prompt = "Ман ин мавзӯъро хуб нафаҳмидам. Лутфан бо мисоли дигари ҳаётӣ ва содатар дубора фаҳмон." if u["lang"] == "tj" else "Я не совсем понял эту тему. Пожалуйста, объясни еще раз проще и на другом жизненном примере."
        elif text in ["🇬🇧 Луғати омӯхташуда", "🇬🇧 Изученный словарь"]:
            prompt = "Рӯйхати ҳамаи калимаҳои англисиеро, ки то ҳол дар дарсҳо омӯхтем, бо тарҷума ва мисолашон ҷамъбаст кун." if u["lang"] == "tj" else "Собери список всех английских терминов, которые мы изучили на уроках, с переводом и примерами."
        else:
            prompt = f"{text}{code_output_info}"

        reply = await ask_ustod(user_id, prompt)
        await wait_msg.delete()
        await send_smart_message(message, reply, get_main_menu_keyboard(u["lang"]))

async def health_check(request):
    return web.Response(text="Ustodi Kodnavisi AI zinda ast va kor mekunad!")

async def main():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
