import os, threading, base64, requests, asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq

TOKEN = os.getenv("TELEGRAM_TOKEN")
GEMINI_KEY = os.getenv("GEMINI_API_KEY")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
ALLOWED_USER_ID = 116430854

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"Bot is alive!")
        def log_message(self, *a): pass
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), H).serve_forever(), daemon=True).start()
keep_alive()

SYSTEM_PROMPT = "تو دستیار سریع هستی، ربات تلگرامی شاهرخ، با مدل openai/gpt-oss-20b روی Groq. همیشه فارسی، کوتاه و دوستانه جواب بده. صاحب تو شاهرخ هست. هیچ وقت نگو ChatGPT هستی."

def get_keyboard():
    kb = [
        [InlineKeyboardButton("➡️ ادامه بده", callback_data="more"), InlineKeyboardButton("✂️ کوتاه‌تر", callback_data="shorter")],
        [InlineKeyboardButton("💡 مثال بزن", callback_data="example"), InlineKeyboardButton("🌐 ترجمه", callback_data="translate")],
        [InlineKeyboardButton("🎨 عکس بساز", callback_data="make_img"), InlineKeyboardButton("🧹 پاک کردن حافظه", callback_data="clear")]
    ]
    return InlineKeyboardMarkup(kb)

def get_history(context):
    if "history" not in context.user_data: context.user_data["history"] = []
    return context.user_data["history"]

async def gemini_image(prompt, image_bytes=None):
    # ۲ مدل رو پشت سر هم تست میکنه، اگه اولی سهمیه نداشت دومی رو میزنه
    models = ["gemini-2.0-flash-preview-image-generation", "gemini-2.5-flash-image"]
    parts = [{"text": prompt}]
    if image_bytes:
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(image_bytes).decode()}})
    payload = {"contents": [{"parts": parts}], "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
    last_error = ""
    for model in models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_KEY}"
            r = requests.post(url, json=payload, timeout=120)
            data = r.json()
            if "candidates" in data:
                for part in data["candidates"][0]["content"]["parts"]:
                    if "inlineData" in part:
                        return base64.b64decode(part["inlineData"]["data"])
            # اگه ارور سهمیه بود، برو مدل بعدی
            err = data.get("error", {}).get("message", str(data))[:200]
            last_error = err
            if "429" in str(data.get("error", {}).get("code", "")) or "quota" in err.lower():
                continue
            return f"ERROR: {err}"
        except Exception as e:
            last_error = str(e)
            continue
    if "quota" in last_error.lower() or "429" in last_error:
        return "⛔ سهمیه رایگان عکس امروز تموم شد شاهرخ! فردا دوباره تست کن، یا یه کلید جدید بساز."
    return f"نشد: {last_error}"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه"); return
    await update.message.reply_text("سلام شاهرخ! 🤖🧠🎨\nحافظه فعاله\nبرای عکس: /img گربه فضانورد\nبرای ادیت: عکس بفرست + بنویس چی کار کنم\nبرای مرمت: عکس قدیمی بفرست + بنویس مرمت کن")

async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    text = update.message.text
    if text.startswith("/img"):
        prompt = text.replace("/img", "").strip()
        if not prompt: await update.message.reply_text("بنویس چی بسازم؟ مثلا: /img گربه فضانورد"); return
        await update.message.reply_text("🎨 دارم میسازم...")
        img = await gemini_image(f"Generate image: {prompt}, high quality, detailed")
        if isinstance(img, bytes): await update.message.reply_photo(photo=img, caption="تموم شد شاهرخ! 🎨", reply_markup=get_keyboard())
        else: await update.message.reply_text(f"{img}")
        return
    try:
        history = get_history(context)
        history.append({"role": "user", "content": text})
        if len(history) > 20: history = history[-20:]
        context.user_data["history"] = history
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
        ans = resp.choices[0].message.content
        history.append({"role": "assistant", "content": ans})
        context.user_data["last_q"] = text; context.user_data["last_a"] = ans
        await update.message.reply_text(ans, reply_markup=get_keyboard())
    except Exception as e: await update.message.reply_text(f"خطا: {e}")

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    caption = update.message.caption or "این عکس رو مرمت و بهتر کن، صورت رو خراب نکن، کیفیت بالا"
    await update.message.reply_text("🎨 دارم ادیت می‌کنم... یه کم صبر کن")
    try:
        photo = await update.message.photo[-1].get_file()
        img_bytes = await photo.download_as_bytearray()
        result = await gemini_image(f"Edit this image: {caption}. Keep the person's face exactly same, high quality, photorealistic", bytes(img_bytes))
        if isinstance(result, bytes): await update.message.reply_photo(photo=result, caption="تموم شد! 🎨", reply_markup=get_keyboard())
        else: await update.message.reply_text(f"{result}")
    except Exception as e: await update.message.reply_text(f"خطا: {e}")

async def button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != ALLOWED_USER_ID: return
    if q.data == "clear":
        context.user_data["history"] = []
        await q.edit_message_text("🧹 حافظه پاک شد!"); return
    if q.data == "make_img":
        await q.edit_message_text("بگو چی بسازم؟ مثلا بنویس:\n/img گربه فضانورد"); return
    last_q = context.user_data.get("last_q", ""); last_a = context.user_data.get("last_a", "")
    prompts = {"more": f"ادامه بده و کامل‌تر کن:\n{last_a}", "shorter": f"خیلی کوتاه خلاصه کن:\n{last_a}", "example": f"یه مثال بزن برای:\n{last_q}", "translate": f"به انگلیسی ترجمه کن:\n{last_a}"}
    try:
        history = get_history(context); history.append({"role": "user", "content": prompts[q.data]})
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + history[-20:]
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=msgs)
        new_a = resp.choices[0].message.content; history.append({"role": "assistant", "content": new_a}); context.user_data["last_a"] = new_a
        await q.edit_message_text(new_a, reply_markup=get_keyboard())
    except Exception as e: await q.edit_message_text(f"خطا: {e}")

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("img", chat))
app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
app.add_handler(CallbackQueryHandler(button_click))

if __name__ == "__main__":
    try:
        asyncio.set_event_loop(asyncio.new_event_loop())
    except: pass
    app.run_polling()
