import os, threading, asyncio, re, requests, time, json, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from bs4 import BeautifulSoup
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
            self.send_response(200); self.end_headers(); self.wfile.write(b"Bot is alive!")
        def log_message(self, *a): pass
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), H).serve_forever(), daemon=True).start()
keep_alive()

SYSTEM_PROMPT = "تو دستیار سریع هستی، ربات تلگرامی شاهرخ، با مدل openai/gpt-oss-20b روی Groq. همیشه فارسی، کوتاه و دوستانه جواب بده. صاحب تو شاهرخ هست. هیچ وقت نگو ChatGPT هستی."

# --- ترجمه: فارسی <-> همه زبان‌های زنده دنیا ---
TRANSLATE_PROMPT = """تو یک مترجم حرفه‌ای هستی. فقط ترجمه کن، هیچ توضیح اضافه نده، هیچ چت نکن.
متن رو دقیق، روان و طبیعی ترجمه کن. اسم‌ها، لحن و معنی رو حفظ کن.
فقط خود ترجمه رو بنویس."""

LANGS = {
    "انگلیسی": "English", "انگليسي": "English", "english": "English",
    "فارسی": "Persian", "فارسي": "Persian", "persian": "Persian",
    "عربی": "Arabic", "عربي": "Arabic", "arabic": "Arabic",
    "ترکی": "Turkish", "ترکی استانبولی": "Turkish", "turkish": "Turkish",
    "فرانسوی": "French", "فرانسه": "French", "french": "French",
    "آلمانی": "German", "آلمان": "German", "german": "German",
    "اسپانیایی": "Spanish", "اسپانیا": "Spanish", "spanish": "Spanish",
    "ایتالیایی": "Italian", "ایتالیا": "Italian", "italian": "Italian",
    "روسی": "Russian", "روسیه": "Russian", "russian": "Russian",
    "چینی": "Chinese", "چین": "Chinese", "chinese": "Chinese",
    "ژاپنی": "Japanese", "ژاپن": "Japanese", "japanese": "Japanese",
    "کره‌ای": "Korean", "کره ای": "Korean", "کره": "Korean", "korean": "Korean",
    "هندی": "Hindi", "هند": "Hindi", "hindi": "Hindi",
    "اردو": "Urdu", "پشتو": "Pashto", "کردی": "Kurdish",
    "آذری": "Azerbaijani", "آذربایجانی": "Azerbaijani",
    "هلندی": "Dutch", "سوئدی": "Swedish", "نروژی": "Norwegian", "دانمارکی": "Danish",
    "فنلاندی": "Finnish", "لهستانی": "Polish", "یونانی": "Greek", "عبری": "Hebrew",
    "پرتغالی": "Portuguese", "پرتغال": "Portuguese", "تایلندی": "Thai",
    "ویتنامی": "Vietnamese", "اندونزیایی": "Indonesian", "مالزیایی": "Malay",
    "فیلیپینی": "Filipino", "بنگالی": "Bengali", "تامیل": "Tamil", "تلوگو": "Telugu",
    "اوکراینی": "Ukrainian", "رومانیایی": "Romanian", "مجارستانی": "Hungarian",
    "چکی": "Czech", "اسلواکی": "Slovak", "کرواتی": "Croatian", "صربی": "Serbian",
    "بلغاری": "Bulgarian", "ارمنی": "Armenian", "گرجی": "Georgian",
    "لاتی": "Latin", "لاتین": "Latin", "عربی مصری": "Egyptian Arabic",
}

def detect_translate(text):
    # برمی‌گردونه (زبان مقصد, متن برای ترجمه) یا None
    t = text.strip()
    low = t.lower()
    # حالت 1: ترجمه کن به انگلیسی: متن
    # حالت 2: به انگلیسی ترجمه کن متن
    # حالت 3: اینو به فرانسوی ترجمه کن
    if "ترجمه" not in t and "translate" not in low:
        return None
    # زبان مقصد رو پیدا کن
    target = None
    for fa, en in LANGS.items():
        if fa in t or fa.lower() in low:
            target = en
            break
    if not target:
        # اگه زبان نگفت، پیش‌فرض: اگه فارسی بود -> انگلیسی، اگه انگلیسی بود -> فارسی
        has_fa = any("\u0600" <= ch <= "\u06FF" for ch in t)
        target = "English" if has_fa else "Persian"
    # متن رو تمیز کن: کلمه ترجمه و زبان رو حذف کن
    clean = t
    for w in ["ترجمه کن", "ترجمه", "translate", "اینو", "این رو", "این", "به", "کن", ":", "؟", "?", "لطفا", "لطفاً"]:
        clean = clean.replace(w, " ")
    # اسم زبان رو هم حذف کن
    for fa in LANGS:
        clean = clean.replace(fa, " ")
        clean = clean.replace(fa.lower(), " ")
    clean = " ".join(clean.split()).strip()
    if len(clean) < 2:
        return None
    return (target, clean)

ANALYZE_PROMPT = """تو یک تحلیلگر حرفهای و بیطرف هستی. متن یک سایت رو بهت دادم.
اون رو عمیق تحلیل کن ولی خلاصه و مفید. حداکثر 2500 کاراکتر بنویس. اینجوری جواب بده:

📌 خلاصه: این چیه؟
✅ مزایا (2-3 مورد)
❌ معایب (2-3 مورد)
⚠ ریسک: کلاهبرداری؟ ویروس؟ دزدی اطلاعات؟
⭐ امتیاز از 10
🎯 نتیجه: بخرم یا نه؟ چرا؟

فارسی و واضح بنویس. الکی طولانی نکن."""

# --- آب و هوا: Open-Meteo، بدون کلید، واقعی ---
# تهران: 35.6892, 51.3890
CITIES = {
    "تهران": (35.6892, 51.3890), "مشهد": (36.2972, 59.6067), "اصفهان": (32.6546, 51.6679),
    "شیراز": (29.5918, 52.5837), "تبریز": (38.0962, 46.2738), "کرج": (35.8400, 50.9391),
    "قم": (34.6416, 50.8746), "اهواز": (31.3200, 48.6692), "کرمان": (30.2839, 57.0834),
    "یزد": (31.8974, 54.3568), "رشت": (37.2808, 49.5832), "زاهدان": (29.4963, 60.8629),
    "بندرعباس": (27.1832, 56.2666), "همدان": (34.7992, 48.5146), "ارومیه": (37.5527, 45.0760),
    "کیش": (26.5570, 54.0194), "بوشهر": (28.9234, 50.8203),
}
WEATHER_CODES = {0:"آسمون صاف ☀️",1:"کمی ابری 🌤️",2:"نیمه ابری ⛅",3:"ابری ☁️",45:"مه 🌫️",48:"مه یخ‌زده 🌫️",51:"نم‌نم بارون 🌦️",53:"بارون خفیف 🌦️",55:"بارون 🌧️",61:"بارون خفیف 🌧️",63:"بارون 🌧️",65:"بارون شدید ⛈️",71:"برف خفیف 🌨️",73:"برف 🌨️",75:"برف شدید ❄️",80:"رگبار 🌧️",81:"رگبار 🌧️",82:"رگبار شدید ⛈️",95:"رعد و برق ⛈️",96:"رعد و برق با تگرگ ⛈️",99:"رعد و برق با تگرگ ⛈️"}

def get_weather(text):
    # شهر رو پیدا کن، پیش‌فرض تهران
    city = "تهران"
    for c in CITIES:
        if c in text:
            city = c
            break
    is_tomorrow = any(k in text for k in ["فردا", "tomorrow"])
    is_today = any(k in text for k in ["امروز", "today"])
    try:
        lat, lon = CITIES[city]
        r = requests.get("https://api.open-meteo.com/v1/forecast", params={"latitude": lat, "longitude": lon, "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,weathercode,windspeed_10m_max", "timezone": "Asia/Tehran", "forecast_days": 3}, timeout=10)
        data = r.json()
        daily = data.get("daily", {})
        idx = 1 if is_tomorrow else 0
        dates = daily.get("time", [])
        if len(dates) <= idx:
            return None
        date = dates[idx]
        tmax = daily["temperature_2m_max"][idx]
        tmin = daily["temperature_2m_min"][idx]
        rain = daily["precipitation_sum"][idx]
        code = daily["weathercode"][idx]
        wind = daily["windspeed_10m_max"][idx]
        desc = WEATHER_CODES.get(code, "متغیر")
        day_label = "فردا" if is_tomorrow else "امروز"
        # تاریخ شمسی ساده: فقط تاریخ میلادی رو نشون بده
        return f"🌤️ **هوای {day_label} {city} ({date}):**\n\n{desc}\n🌡️ دما: {tmin} تا {tmax} درجه\n🌧️ بارش: {rain} میلی‌متر\n💨 باد: {wind} کیلومتر بر ساعت"
    except Exception as e:
        print(f"Weather error: {e}")
        return None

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
        mk = reply_markup if i == len(parts)-1 else None
        await message_obj.reply_text(p, reply_markup=mk)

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
                    from urllib.parse import urljoin
                    download_links.append(urljoin(url, href))
        download_links = list(dict.fromkeys(download_links))[:5]
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        text = soup.get_text(separator="\n")
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        clean = "\n".join(lines)
        result = f"عنوان صفحه: {title}\n\n" + clean[:10000]
        if download_links:
            result += "\n\n[لینک های دانلود پیدا شده]:\n" + "\n".join(download_links)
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
    if "history" not in context.user_data: context.user_data["history"] = []
    return context.user_data["history"]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه"); return
    await update.message.reply_text("سلام شاهرخ! 🤖🧠\nحافظه فعاله!\nویس هم میفهمم! 🎤\n🌐 ترجمه به همه زبان‌ها هم بلدم!\nمثلا بنویس:\nترجمه کن به انگلیسی: سلام چطوری؟\nیا: اینو به فرانسوی ترجمه کن\nمثلا بپرس: هوای فردای تهران چطوره؟ 🌤️")

async def process_text(text, update, context):
    try:
        urls = re.findall(r'https?://[^\s]+', text)
        extra = ""
        is_analyze = any(k in text for k in ["تحلیل", "آنالیز", "بررسی", "analyze", "تحلیل کن"])
        # --- ترجمه ---
        tr = detect_translate(text)
        if tr and not urls:
            target, to_translate = tr
            await update.message.reply_text(f"دارم به {target} ترجمه میکنم... 🌐")
            try:
                resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": TRANSLATE_PROMPT}, {"role": "user", "content": f"Translate this text to {target}. Only output the translation:\n\n{to_translate}"}])
                ans = resp.choices[0].message.content.strip()
                history = get_history(context)
                history.append({"role": "user", "content": text})
                history.append({"role": "assistant", "content": ans})
                context.user_data["last_q"] = text; context.user_data["last_a"] = ans
                await send_long(update.message, ans, reply_markup=get_keyboard())
                return
            except Exception as e:
                await update.message.reply_text(f"خطا در ترجمه: {e}")
                return

        is_weather = any(k in text for k in ["هوا", "آب و هوا", "آب‌وهوا", "weather", "هوای", "بارون", "باران", "دمای"])

        if is_weather and not urls:
            await update.message.reply_text("دارم هوای تهران رو چک میکنم... 🌤️")
            w = get_weather(text)
            if w:
                await send_long(update.message, w, reply_markup=get_keyboard())
                return
            # اگه API خراب بود، برو سراغ Groq ولی بگو تقریبیه

        if urls:
            await update.message.reply_text("صبر کن دارم لینک رو میخونم... ⏳🔍")
            page_text = fetch_url_text(urls[0])
            if is_analyze:
                extra = f"\n\n[متن داخل سایت {urls[0]}]:\n{page_text}\n\nدستور: این سایت رو با دستورالعمل تحلیلگر تحلیل کن."
                messages = [{"role": "system", "content": ANALYZE_PROMPT}, {"role": "user", "content": extra}]
                resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
                ans = resp.choices[0].message.content
                history = get_history(context)
                history.append({"role": "user", "content": text})
                history.append({"role": "assistant", "content": ans})
                context.user_data["last_q"] = text; context.user_data["last_a"] = ans
                await send_long(update.message, ans, reply_markup=get_keyboard())
                return
            else:
                extra = f"\n\n[متن داخل سایت {urls[0]}]:\n{page_text}\n\nحالا با توجه به متن سایت بالا جواب بده."

        history = get_history(context)
        history.append({"role": "user", "content": text + extra})
        if len(history) > 20: history = history[-20:]
        context.user_data["history"] = history
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
        ans = resp.choices[0].message.content
        history.append({"role": "assistant", "content": ans})
        context.user_data["last_q"] = text; context.user_data["last_a"] = ans
        await send_long(update.message, ans, reply_markup=get_keyboard())
    except Exception as e:
        await update.message.reply_text(f"خطا: {e}")

async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    await process_text(update.message.text, update, context)

async def voice_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        await update.message.reply_text("دارم به ویسِت گوش میدم... 🎧")
        msg = update.message
        # ویس کوتاه، فایل صوتی، و ویدیو مسیج - هر سه رو بگیر
        file_id = None
        if msg.voice:
            file_id = msg.voice.file_id
        elif msg.audio:
            file_id = msg.audio.file_id
        elif msg.video_note:
            file_id = msg.video_note.file_id
        elif msg.document:
            file_id = msg.document.file_id
        if not file_id:
            await update.message.reply_text("این فایل صوتی نیست، یه ویس بفرست 🎤")
            return
        file = await context.bot.get_file(file_id)
        file_path = "voice.ogg"
        await file.download_to_drive(file_path)
        with open(file_path, "rb") as f:
            transcription = client.audio.transcriptions.create(
                file=(file_path, f.read()),
                model="whisper-large-v3",
                language="fa",
                response_format="text"
            )
        text = transcription if isinstance(transcription, str) else transcription.text
        text = (text or "").strip()
        if not text:
            await update.message.reply_text("صدات رو نشنیدم، یه بار دیگه بلندتر بگو 🎤")
            return
        await update.message.reply_text(f"🎤 شنیدم گفتی: {text}")
        await update.message.reply_text("دارم جوابش رو آماده میکنم... ⏳")
        await process_text(text, update, context)
        try: os.remove(file_path)
        except: pass
    except Exception as e:
        print(f"Voice error: {e}")
        await update.message.reply_text(f"خطا در ویس: {e}\nدوباره امتحان کن 🎤")

async def button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != ALLOWED_USER_ID: return
    if q.data == "clear":
        context.user_data["history"] = []
        await q.edit_message_text("🧹 حافظه پاک شد!"); return
    if q.data == "analyze":
        await q.edit_message_text("لینک رو بفرست و بنویس: تحلیل کن\nمثلا:\nتحلیل کن https://example.com", reply_markup=get_keyboard()); return
    last_q = context.user_data.get("last_q", ""); last_a = context.user_data.get("last_a", "")
    prompts = {"more": f"ادامه بده و کاملتر کن:\n{last_a}", "shorter": f"خیلی کوتاه خلاصه کن:\n{last_a}", "example": f"یه مثال بزن برای:\n{last_q}", "translate": f"به انگلیسی ترجمه کن:\n{last_a}"}
    try:
        history = get_history(context); history.append({"role": "user", "content": prompts[q.data]})
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + history[-20:]
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=msgs)
        new_a = resp.choices[0].message.content; history.append({"role": "assistant", "content": new_a}); context.user_data["last_a"] = new_a
        await q.edit_message_text(new_a, reply_markup=get_keyboard())
    except Exception as e: await q.edit_message_text(f"خطا: {e}")

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO | filters.VIDEO_NOTE | filters.Document.AUDIO, voice_handler))
app.add_handler(CallbackQueryHandler(button_click))

if __name__ == "__main__":
    try:
        asyncio.set_event_loop(asyncio.new_event_loop())
    except: pass
    app.run_polling()
