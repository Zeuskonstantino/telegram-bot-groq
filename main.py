import os
import threading
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from rapidocr_onnxruntime import RapidOCR

TOKEN = os.getenv("TELEGRAM_TOKEN")

print("Loading OCR model...", flush=True)
ocr = RapidOCR()
print("OCR model loaded.", flush=True)


def keep_alive():
    port = int(os.environ.get("PORT", 10000))

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Bot is alive!")

        def log_message(self, *args):
            pass

    threading.Thread(
        target=lambda: HTTPServer(("0.0.0.0", port), H).serve_forever(),
        daemon=True,
    ).start()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("ربات تست فعاله. یه عکس یا فایل تصویری بفرست.")


async def handle_image(update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str, path: str):
    try:
        tg_file = await context.bot.get_file(file_id)
        await tg_file.download_to_drive(path)
        print(f"Downloaded image to {path}", flush=True)

        result, elapse = ocr(path)
        print(f"OCR result: {result}", flush=True)

        if not result:
            await update.message.reply_text("روی این عکس متنی پیدا نکردم.")
            return

        text = "\n".join(item[1] for item in result)
        await update.message.reply_text(f"متن پیدا شده:\n{text[:3500]}")
    except Exception as e:
        traceback.print_exc()
        await update.message.reply_text(f"خطا در OCR: {e}")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    print("PHOTO received", flush=True)
    await update.message.reply_text("عکس دریافت شد، دارم بررسی می‌کنم...")
    photo = update.message.photo[-1]
    await handle_image(update, context, photo.file_id, "test_photo.jpg")


async def document_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    print(f"DOCUMENT received: {doc.mime_type}", flush=True)
    if not doc.mime_type or not doc.mime_type.startswith("image/"):
        await update.message.reply_text("این فایل عکس نیست.")
        return
    await update.message.reply_text("فایل عکس دریافت شد، دارم بررسی می‌کنم...")
    await handle_image(update, context, doc.file_id, "test_doc.jpg")


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("عکس یا فایل تصویری بفرست تا متنش رو بخونم.")


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("TELEGRAM_TOKEN is not set")
    keep_alive()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    app.add_handler(MessageHandler(filters.Document.IMAGE, document_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    print("Bot starting polling...", flush=True)
    app.run_polling()
