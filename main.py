import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from groq import Groq

TOKEN = os.getenv("TELEGRAM_TOKEN")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# فقط تو اجازه داری
ALLOWED_USER_ID = 116430854

# این تیکه فقط برای رندره که فکر نکنه ربات خاموشه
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

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه، فقط صاحبش می‌تونه ازش استفاده کنه.")
        return
    await update.message.reply_text("سلام شهرخ! من دستیار سریع هستم 🤖 با مدل gpt-oss-20b روی Groq کار می‌کنم و کاملا رایگانم. سوالت رو بپرس")

async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه، فقط صاحبش می‌تونه ازش استفاده کنه.")
        return
    try:
        resp = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
                {"role": "system", "content": "تو دستیار سریع هستی، یه ربات تلگرامی که با مدل openai/gpt-oss-20b روی Groq کار می‌کنی و کاملا رایگانه. همیشه فارسی و کوتاه و دوستانه جواب بده. هیچ وقت نگو ChatGPT هستی."},
                {"role": "user", "content": update.message.text}
            ],
        )
        await update.message.reply_text(resp.choices[0].message.content)
    except Exception as e:
        await update.message.reply_text(f"خطا شد: {e}")

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
app.run_polling()
