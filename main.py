import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq

TOKEN = os.getenv("TELEGRAM_TOKEN")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
ALLOWED_USER_ID = 116430854

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Bot is alive!")
        def log_message(self, *a):
            pass
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), H).serve_forever(), daemon=True).start()

keep_alive()

SYSTEM_PROMPT = "تو دستیار سریع هستی، یه ربات تلگرامی که با مدل openai/gpt-oss-20b روی Groq کار می‌کنی و کاملا رایگانه. صاحب تو شاهرخ هست. همیشه فارسی و کوتاه و دوستانه جواب بده. هیچ وقت نگو ChatGPT هستی. حرف‌های قبلی کاربر رو یادت بمونه و اگه پرسید اسمم چیه یا قبلا چی گفتم، از حافظه استفاده کن."

def get_keyboard():
    keyboard = [
        [InlineKeyboardButton("➡️ ادامه بده", callback_data="more"),
         InlineKeyboardButton("✂️ کوتاه‌تر بگو", callback_data="shorter")],
        [InlineKeyboardButton("💡 مثال بزن", callback_data="example"),
         InlineKeyboardButton("🌐 ترجمه کن", callback_data="translate")],
        [InlineKeyboardButton("🧹 پاک کردن حافظه", callback_data="clear")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_history(context):
    if "history" not in context.user_data:
        context.user_data["history"] = []
    return context.user_data["history"]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه، فقط صاحبش می‌تونه ازش استفاده کنه.")
        return
    await update.message.reply_text("سلام شهرخ! من دستیار سریع هستم 🤖 حافظم هم فعاله، حرفات یادم می‌مونه. سوالت رو بپرس")

async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه، فقط صاحبش می‌تونه ازش استفاده کنه.")
        return
    try:
        user_text = update.message.text
        history = get_history(context)
        history.append({"role": "user", "content": user_text})
        # فقط 10 تا پیام آخر رو نگه دار که سنگین نشه
        if len(history) > 20:
            history = history[-20:]
            context.user_data["history"] = history

        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
        answer = resp.choices[0].message.content
        history.append({"role": "assistant", "content": answer})
        context.user_data["last_q"] = user_text
        context.user_data["last_a"] = answer
        await update.message.reply_text(answer, reply_markup=get_keyboard())
    except Exception as e:
        await update.message.reply_text(f"خطا شد: {e}")

async def button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.from_user.id != ALLOWED_USER_ID:
        await query.edit_message_text("⛔ این ربات خصوصیه")
        return
    action = query.data
    if action == "clear":
        context.user_data["history"] = []
        await query.edit_message_text("🧹 حافظم پاک شد! از اول شروع می‌کنیم.", reply_markup=get_keyboard())
        return

    last_q = context.user_data.get("last_q", "")
    last_a = context.user_data.get("last_a", "")
    if not last_a:
        await query.edit_message_text("اول یه سوال بپرس!")
        return
    prompts = {
        "more": f"این جواب رو ادامه بده و کامل‌ترش کن:\nسوال: {last_q}\nجواب قبلی: {last_a}",
        "shorter": f"این جواب رو خیلی کوتاه و خلاصه بگو، فقط نکته اصلی:\n{last_a}",
        "example": f"برای این موضوع یه مثال ساده و واقعی بزن:\nسوال: {last_q}\nجواب: {last_a}",
        "translate": f"این متن رو به انگلیسی ترجمه کن:\n{last_a}"
    }
    try:
        history = get_history(context)
        history.append({"role": "user", "content": prompts[action]})
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history[-20:]
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
        new_answer = resp.choices[0].message.content
        history.append({"role": "assistant", "content": new_answer})
        context.user_data["last_a"] = new_answer
        await query.edit_message_text(new_answer, reply_markup=get_keyboard())
    except Exception as e:
        await query.edit_message_text(f"خطا شد: {e}")

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
app.add_handler(CallbackQueryHandler(button_click))
app.run_polling()
