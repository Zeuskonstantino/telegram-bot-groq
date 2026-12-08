import os, threading, asyncio, re, requests, base64, time, traceback
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq

TOKEN = os.getenv("TELEGRAM_TOKEN")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
ALLOWED_USER_ID = 116430854

# --- OCR (RapidOCR) ---
_ocr_engine = None

def get_ocr_engine():
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr_engine = RapidOCR()
        print("OCR engine loaded", flush=True)
    return _ocr_engine

# --- Spotify ---
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID")
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET")
_spotify_token = None
_spotify_token_expires = 0

def get_spotify_token():
    global _spotify_token, _spotify_token_expires
    if _spotify_token and time.time() < _spotify_token_expires - 60:
        return _spotify_token
    if not SPOTIFY_CLIENT_ID or not SPOTIFY_CLIENT_SECRET:
        return None
    try:
        auth = base64.b64encode(f"{SPOTIFY_CLIENT_ID}:{SPOTIFY_CLIENT_SECRET}".encode()).decode()
        r = requests.post("https://accounts.spotify.com/api/token",
            headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
            data={"grant_type": "client_credentials"}, timeout=10)
        r.raise_for_status()
        data = r.json()
        _spotify_token = data["access_token"]
        _spotify_token_expires = time.time() + data.get("expires_in", 3600)
        return _spotify_token
    except Exception as e:
        print(f"Spotify token error: {e}", flush=True)
        return None

def search_spotify(query):
    try:
        token = get_spotify_token()
        if not token:
            return None
        r = requests.get("https://api.spotify.com/v1/search",
            headers={"Authorization": f"Bearer {token}"},
            params={"q": query, "type": "track", "limit": 3, "market": "US"}, timeout=10)
        if r.status_code != 200:
            print(f"Spotify search error: {r.text}", flush=True)
            return None
        items = r.json().get("tracks", {}).get("items", [])
        if not items:
            return None
        out = "🎵 **پیدا کردم! (Spotify)**\n\n"
        for item in items:
            track = item.get("name", "?")
            artists = ", ".join([a["name"] for a in item.get("artists", [])])
            album = item.get("album", {}).get("name", "?")
            link = item.get("external_urls", {}).get("spotify", "")
            preview = item.get("preview_url", "")
            image = ""
            imgs = item.get("album", {}).get("images", [])
            if imgs:
                image = imgs[0].get("url", "")
            out += f"🎤 **آهنگ:** {track}\n👤 **خواننده:** {artists}\n💿 **آلبوم:** {album}\n🔗 **لینک اسپاتیفای:** {link}\n"
            if preview:
                out += f"🎧 **پیشنمایش:** {preview}\n"
            if image:
                out += f"🖼️ **کاور:** {image}\n"
            out += "\n---\n\n"
        return out
    except Exception as e:
        print(f"Spotify search exception: {e}", flush=True)
        return None

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"Bot is alive!")
        def log_message(self, *a): pass
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), H).serve_forever(), daemon=True).start()

SYSTEM_PROMPT = "تو دستیار سریع هستی، ربات تلگرامی شاهرخ، با مدل openai/gpt-oss-20b روی Groq. همیشه فارسی، کوتاه و دوستانه جواب بده. صاحب تو شاهرخ هست. هیچ وقت نگو ChatGPT هستی."

ANALYZE_PROMPT = """تو یک تحلیلگر حرفه‌ای و بی‌طرف هستی. متن یک سایت رو بهت دادم.
اون رو عمیق تحلیل کن ولی خلاصه و مفید. حداکثر 2500 کاراکتر بنویس. این‌جوری جواب بده:

📌 خلاصه: این چیه؟
✅ مزایا (2-3 مورد)
❌ معایب (2-3 مورد)
⚠ ریسک: کلاهبرداری؟ ویروس؟ دزدی اطلاعات؟
⭐ امتیاز از 10
🎯 نتیجه: بخرم یا نه؟ چرا؟

فارسی و واضح بنویس. الکی طولانی نکن."""

async def send_long(message_obj, text, reply_markup=None):
    if len(text) <= 4000:
        await message_obj.reply_text(text, reply_markup=reply_markup)
        return
    parts = []
    while len(text) > 4000:
        cut = text[:4000].rfind("\n")
        if cut < 1000: cut = 4000
        parts.append(text[:cut])
        text = text[cut:]
    parts.append(text)
    for i, p in enumerate(parts):
        mk = reply_markup if i == len(parts) - 1 else None
        await message_obj.reply_text(p, reply_markup=mk)

# --- موتور جستجوی موزیک: Spotify + iTunes ---
def search_music(query):
    try:
        query_clean = re.sub(r'https?://\S+', '', query)
        query_clean = query_clean.replace("آهنگ", "").replace("موزیک", "").replace("ترانه", "").replace("این آهنگ چیه", "").replace("پیدا کن", "").strip()
        if not query_clean:
            return None
        spotify_result = search_spotify(query_clean)
        if spotify_result:
            return spotify_result
        url = "https://itunes.apple.com/search"
        params = {"term": query_clean, "media": "music", "limit": 3, "country": "US", "lang": "fa"}
        r = requests.get(url, params=params, timeout=10)
        data = r.json()
        if data.get("resultCount", 0) == 0:
            return None
        out = "🎵 **پیدا کردم! (iTunes)**\n\n"
        for item in data["results"]:
            track = item.get("trackName", "?")
            artist = item.get("artistName", "?")
            album = item.get("collectionName", "?")
            link = item.get("trackViewUrl", "")
            preview = item.get("previewUrl", "")
            out += f"🎤 **آهنگ:** {track}\n👤 **خواننده:** {artist}\n💿 **آلبوم:** {album}\n🔗 **لینک اپل موزیک:** {link}\n🎧 **پیش‌نمایش ۳۰ ثانیه:** {preview}\n\n---\n\n"
        return out
    except Exception:
        return None

def fetch_url_text(url):
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, headers=headers, timeout=20)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        title = soup.title.string.strip() if soup.title and soup.title.string else ""
        download_links = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if any(ext in href.lower() for ext in [".mp3", ".flac", ".zip", ".rar", ".exe", ".apk", ".dmg", "download", "dl."]):
                if href.startswith("http"):
                    download_links.append(href)
                elif href.startswith("/"):
                    download_links.append(urljoin(url, href))
        download_links = list(dict.fromkeys(download_links))[:5]
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        text = soup.get_text(separator="\n")
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        clean = "\n".join(lines)
        result = f"عنوان صفحه: {title}\n\n" + clean[:10000]
        if download_links:
            result += "\n\n[لینک‌های دانلود پیدا شده]:\n" + "\n".join(download_links)
        return result
    except Exception as e:
        return f"نتونستم سایت رو باز کنم: {e}"

def get_keyboard():
    kb = [
        [InlineKeyboardButton("➡ ادامه بده", callback_data="more"), InlineKeyboardButton("✂ کوتاهتر", callback_data="shorter")],
        [InlineKeyboardButton("💡 مثال بزن", callback_data="example"), InlineKeyboardButton("🌐 ترجمه", callback_data="translate")],
        [InlineKeyboardButton("🔍 تحلیل کن", callback_data="analyze"), InlineKeyboardButton("🧹 پاک کردن حافظه", callback_data="clear")]
    ]
    return InlineKeyboardMarkup(kb)

def get_history(context):
    if "history" not in context.user_data:
        context.user_data["history"] = []
    return context.user_data["history"]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه"); return
    await update.message.reply_text("سلام شاهرخ! 🤖🧠\nحافظه فعاله!\nحالا ویس هم می‌فهمم! 🎤\nعکس بفرست تا متنش رو بخونم و ترجمه کنم! 📝\nموزیک رو با موتور Spotify پیدا می‌کنم! 🎵\nکافیه بگی: آهنگ + اسم آهنگ")

async def process_text(text, update, context):
    try:
        urls = re.findall(r'https?://[^\s]+', text)
        extra = ""
        is_analyze = any(k in text for k in ["تحلیل", "آنالیز", "بررسی", "analyze"])
        is_music = any(k in text for k in ["آهنگ", "موزیک", "ترانه", "music", "song", "دانلود"])

        if is_music and not urls:
            await update.message.reply_text("دارم تو Spotify سرچ می‌کنم... 🎵⚡")
            music_result = search_music(text)
            if music_result:
                await send_long(update.message, music_result, reply_markup=get_keyboard())
                return

        if urls:
            await update.message.reply_text("صبر کن دارم لینک رو می‌خونم... ⏳🔍")
            page_text = fetch_url_text(urls[0])
            if is_analyze:
                extra = f"\n\n[متن داخل سایت {urls[0]}]:\n{page_text}\n\nدستور: این سایت رو با دستورالعمل تحلیلگر تحلیل کن. اگه آهنگه، اسم آهنگ و خواننده رو پیدا کن. اگه لینک دانلود داره، نشونش بده."
                messages = [{"role": "system", "content": ANALYZE_PROMPT}, {"role": "user", "content": extra}]
                resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
                ans = resp.choices[0].message.content
                history = get_history(context)
                history.append({"role": "user", "content": text})
                history.append({"role": "assistant", "content": ans})
                context.user_data["last_q"] = text; context.user_data["last_a"] = ans
                await send_long(update.message, ans, reply_markup=get_keyboard())
                return
            elif is_music:
                music_result = search_music(page_text[:200])
                if music_result:
                    await send_long(update.message, music_result + f"\n\n📄 **اطلاعات صفحه:**\n{page_text[:1000]}", reply_markup=get_keyboard())
                    return
                extra = f"\n\n[متن داخل سایت {urls[0]}]:\n{page_text}\n\nدستور: این لینک آهنگ / فایله. اسم آهنگ، خواننده، و لینک دانلودش رو پیدا کن و به شاهرخ بده."
                messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": extra}]
                resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
                ans = resp.choices[0].message.content
                await send_long(update.message, ans, reply_markup=get_keyboard())
                return
            else:
                extra = f"\n\n[متن داخل سایت {urls[0]}]:\n{page_text}\n\nحالا با توجه به متن سایت بالا جواب بده."

        history = get_history(context)
        history.append({"role": "user", "content": text + extra})
        if len(history) > 20:
            history = history[-20:]
        context.user_data["history"] = history
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
        ans = resp.choices[0].message.content
        history.append({"role": "assistant", "content": ans})
        context.user_data["last_q"] = text; context.user_data["last_a"] = ans
        await send_long(update.message, ans, reply_markup=get_keyboard())
    except Exception as e:
        traceback.print_exc()
        await update.message.reply_text(f"خطا: {e}")

async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    await process_text(update.message.text, update, context)

# --- OCR: عکس و فایل تصویری ---
async def handle_image_ocr(update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str, path: str):
    if update.effective_user.id != ALLOWED_USER_ID: return
    await update.message.reply_text("دارم متن عکس رو می‌خونم... 🔍")
    try:
        tg_file = await context.bot.get_file(file_id)
        await tg_file.download_to_drive(path)
        ocr = get_ocr_engine()
        result, _ = await asyncio.to_thread(ocr, path)
        if not result:
            await update.message.reply_text("روی این عکس متنی پیدا نکردم.")
            return
        text = "\n".join(item[1] for item in result).strip()
        if not text:
            await update.message.reply_text("روی این عکس متنی پیدا نکردم.")
            return
        await update.message.reply_text(f"📝 متن پیدا شده:\n{text[:3500]}")
        await process_text(f"این متن از یک عکس استخراج شده. اگر انگلیسی یا زبان دیگری است به فارسی ترجمه کن، اگر فارسی است خلاصه‌اش کن:\n{text}", update, context)
    except Exception as e:
        traceback.print_exc()
        await update.message.reply_text(f"خطا در خواندن عکس: {e}")
    finally:
        try: os.remove(path)
        except OSError: pass

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = update.message.photo[-1]
    await handle_image_ocr(update, context, photo.file_id, "photo_tmp.jpg")

async def document_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    doc = update.message.document
    if not doc.mime_type or not doc.mime_type.startswith("image/"):
        await update.message.reply_text("این فایل عکس نیست.")
        return
    await handle_image_ocr(update, context, doc.file_id, "doc_tmp.jpg")

async def voice_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    file_path = "voice.ogg"
    try:
        await update.message.reply_text("دارم به ویست گوش می‌دم... 🎧")
        voice = update.message.voice
        file = await context.bot.get_file(voice.file_id)
        await file.download_to_drive(file_path)
        with open(file_path, "rb") as f:
            transcription = client.audio.transcriptions.create(
                file=(file_path, f.read()),
                model="whisper-large-v3",
                language="fa",
                response_format="text"
            )
        text = transcription if isinstance(transcription, str) else transcription.text
        await update.message.reply_text(f"🎤 شنیدم گفتی: {text}")
        await process_text(text, update, context)
    except Exception as e:
        traceback.print_exc()
        await update.message.reply_text(f"خطا در ویس: {e}")
    finally:
        try: os.remove(file_path)
        except OSError: pass

async def button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != ALLOWED_USER_ID: return
    if q.data == "clear":
        context.user_data["history"] = []
        await q.edit_message_text("🧹 حافظه پاک شد!"); return
    if q.data == "analyze":
        await q.edit_message_text("لینک رو بفرست و بنویس: تحلیل کن\nمثلاً:\nتحلیل کن https://example.com", reply_markup=get_keyboard()); return
    last_q = context.user_data.get("last_q", ""); last_a = context.user_data.get("last_a", "")
    prompts = {
        "more": f"ادامه بده و کامل‌تر کن:\n{last_a}",
        "shorter": f"خیلی کوتاه خلاصه کن:\n{last_a}",
        "example": f"یه مثال بزن برای:\n{last_q}",
        "translate": f"به انگلیسی ترجمه کن:\n{last_a}",
    }
    if q.data not in prompts: return
    try:
        history = get_history(context)
        history.append({"role": "user", "content": prompts[q.data]})
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + history[-20:]
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=msgs)
        new_a = resp.choices[0].message.content
        history.append({"role": "assistant", "content": new_a})
        context.user_data["last_a"] = new_a
        await q.edit_message_text(new_a, reply_markup=get_keyboard())
    except Exception as e:
        await q.edit_message_text(f"خطا: {e}")

if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("TELEGRAM_TOKEN is not set")
    keep_alive()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    app.add_handler(MessageHandler(filters.Document.IMAGE, document_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
    app.add_handler(MessageHandler(filters.VOICE, voice_handler))
    app.add_handler(CallbackQueryHandler(button_click))
    print("Bot starting polling...", flush=True)
    app.run_polling()
