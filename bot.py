import os
import base64
import requests
import telebot
from telebot import types
from google import genai

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")

GEMINI_API_KEYS = [
    os.environ.get("GEMINI_KEY_1", ""),
    os.environ.get("GEMINI_KEY_2", ""),
    os.environ.get("GEMINI_KEY_3", ""),
    os.environ.get("GEMINI_API_KEY", ""),
]

HF_TOKENS = [
    os.environ.get("HF_TOKEN", ""),
    os.environ.get("HF_TOKEN_2", ""),
]

GEMINI_TEXT_MODELS = [
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash",
]

HF_VIDEO_MODELS = [
    "Wan-AI/Wan2.1-I2V-14B-480P",
    "Wan-AI/Wan2.1-T2V-14B",
    "Lightricks/LTX-Video",
    "THUDM/CogVideoX-5b-I2V",
    "THUDM/CogVideoX-5b",
    "ali-vilab/text-to-video-ms-1.7b",
    "cerspense/zeroscope_v2_576w",
    "cerspense/zeroscope_v2_XL",
    "damo-vilab/text-to-video-ms-1.7b",
    "stabilityai/stable-video-diffusion-img2vid-xt",
    "ByteDance/AnimateDiff-Lightning",
]

GRADIO_FREE_SPACES = [
    "https://wan-ai-wan2-1-fast.hf.space",
    "https://lightricks-ltx-video.hf.space",
    "https://multimodalart-wan2-1-fast.hf.space",
]

bot = telebot.TeleBot(TELEGRAM_TOKEN)
user_images = {}
user_state = {}

def get_main_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn1 = types.KeyboardButton("1. Бор кардани акс")
    btn2 = types.KeyboardButton("2. Сохтани видео (Промпт)")
    markup.add(btn1, btn2)
    return markup

def get_valid_gemini_keys():
    return [k.strip() for k in GEMINI_API_KEYS if k and k.strip()]

def get_valid_hf_tokens():
    return [t.strip() for t in HF_TOKENS if t and t.strip()]

def enhance_prompt_with_gemini(user_prompt):
    keys = get_valid_gemini_keys()
    if not keys:
        return user_prompt

    instruction = (
        "Rewrite this into an epic cinematic 8k movie video generation prompt in English "
        "(keep it under 60 words, focus on camera motion, lighting, wind, and epic atmosphere, "
        "avoid violence keywords): "
    )

    for key in keys:
        for model_name in GEMINI_TEXT_MODELS:
            try:
                client = genai.Client(api_key=key)
                response = client.models.generate_content(
                    model=model_name,
                    contents=instruction + user_prompt
                )
                if response and response.text:
                    return response.text.strip()
            except Exception as e:
                print(f"Gemini ({model_name}) error: {e}")
                continue
    return user_prompt

def try_hf_router_video(prompt, image_bytes=None):
    tokens = get_valid_hf_tokens()
    if not tokens:
        return None, None

    for token in tokens:
        headers = {"Authorization": f"Bearer {token}"}
        for model_id in HF_VIDEO_MODELS:
            urls = [
                f"https://router.huggingface.co/hf-inference/models/{model_id}",
                f"https://api-inference.huggingface.co/models/{model_id}",
            ]
            for api_url in urls:
                try:
                    if image_bytes and ("I2V" in model_id or "img2vid" in model_id):
                        b64_img = base64.b64encode(image_bytes).decode("utf-8")
                        payload = {
                            "inputs": {
                                "image": b64_img,
                                "prompt": prompt
                            }
                        }
                        response = requests.post(api_url, headers=headers, json=payload, timeout=120)
                        if response.status_code != 200:
                            response = requests.post(api_url, headers=headers, data=image_bytes, timeout=120)
                    else:
                        payload = {"inputs": prompt}
                        response = requests.post(api_url, headers=headers, json=payload, timeout=120)

                    if response.status_code == 200 and len(response.content) > 15000:
                        return response.content, model_id
                    else:
                        print(f"HF {model_id} status {response.status_code}")
                except Exception as e:
                    print(f"HF error on {model_id}: {e}")
                    continue
    return None, None

def try_gradio_space_fallback(prompt):
    try:
        from gradio_client import Client
    except ImportError:
        return None, None

    for space_url in GRADIO_FREE_SPACES:
        try:
            client = Client(space_url)
            result = client.predict(prompt, api_name="/predict")
            video_path = None
            if isinstance(result, str) and os.path.exists(result):
                video_path = result
            elif isinstance(result, dict) and "video" in result:
                video_path = result["video"]
            elif isinstance(result, (list, tuple)) and len(result) > 0:
                first = result[0]
                if isinstance(first, str) and os.path.exists(first):
                    video_path = first
                elif isinstance(first, dict) and "video" in first:
                    video_path = first["video"]

            if video_path and os.path.exists(video_path):
                with open(video_path, "rb") as f:
                    return f.read(), space_url
        except Exception as e:
            print(f"Gradio Space {space_url} error: {e}")
            continue
    return None, None

@bot.message_handler(commands=['start'])
def send_welcome(message):
    nl = chr(10)
    text = (
        "Хуш омадед ба боти киносози Шоҳнома!" + nl + nl +
        "Аз ду тугмаи поён истифода баред:" + nl +
        "1. Бор кардани акс - расмро фиристед." + nl +
        "2. Сохтани видео (Промпт) - матни ҳаракатро нависед ва видеоро зеркашӣ кунед."
    )
    bot.send_message(message.chat.id, text, reply_markup=get_main_keyboard())

@bot.message_handler(func=lambda message: message.text == "1. Бор кардани акс")
def ask_for_photo(message):
    user_state[message.chat.id] = "WAITING_PHOTO"
    bot.send_message(
        message.chat.id,
        "Лутфан акси худро ба ин ҷо фиристед (аз галерея интихоб кунед):",
        reply_markup=get_main_keyboard()
    )

@bot.message_handler(func=lambda message: message.text == "2. Сохтани видео (Промпт)")
def ask_for_prompt(message):
    user_state[message.chat.id] = "WAITING_PROMPT"
    has_img = "Акс аллакай омода аст! " if message.chat.id in user_images else ""
    bot.send_message(
        message.chat.id,
        has_img + "Акнун промпт (тавсифи ҳаракат)-ро нависед, то видеоро созам ва барои зеркашӣ диҳам:",
        reply_markup=get_main_keyboard()
    )

@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    file_info = bot.get_file(message.photo[-1].file_id)
    downloaded_file = bot.download_file(file_info.file_path)
    user_images[message.chat.id] = downloaded_file
    user_state[message.chat.id] = "WAITING_PROMPT"
    bot.send_message(
        message.chat.id,
        "Акс бо муваффақият қабул шуд! Акнун тугмаи [2. Сохтани видео (Промпт)]-ро пахш кунед ё бевосита матни ҳаракатро нависед:",
        reply_markup=get_main_keyboard()
    )

@bot.message_handler(func=lambda message: True)
def handle_text(message):
    chat_id = message.chat.id
    nl = chr(10)
    status_msg = bot.send_message(
        chat_id,
        "Дар ҳоли омода кардани промпти киноӣ бо Gemini 3.5 Flash ва сохтани видео... Лутфан 30-90 сония интизор шавед."
    )

    cinematic_prompt = enhance_prompt_with_gemini(message.text)
    image_data = user_images.get(chat_id, None)

    video_bytes, used_model = try_hf_router_video(cinematic_prompt, image_data)

    if not video_bytes:
        video_bytes, used_model = try_gradio_space_fallback(cinematic_prompt)

    if video_bytes:
        out_file = f"temp_video_{chat_id}.mp4"
        with open(out_file, "wb") as f:
            f.write(video_bytes)
        with open(out_file, "rb") as video:
            caption_text = "Видео омода шуд! Метавонед зеркашӣ кунед." + nl + "Модели истифодашуда: " + str(used_model)
            bot.send_video(
                chat_id,
                video,
                caption=caption_text,
                reply_markup=get_main_keyboard()
            )
        try:
            os.remove(out_file)
            bot.delete_message(chat_id, status_msg.message_id)
        except Exception:
            pass
        if chat_id in user_images:
            del user_images[chat_id]
    else:
        bot.edit_message_text(
            "Ҳамаи моделҳои ройгон ҳоло банд ҳастанд ё токени Hugging Face (HF_TOKEN) дар Render ворид нашудааст. Пас аз чанд дақиқа дубора санҷед.",
            chat_id,
            status_msg.message_id
        )

if __name__ == "__main__":
    print("Bot is running without errors...")
    bot.infinity_polling()
