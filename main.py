import os, threading, asyncio, re, requests, base64, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq
try:
    from PIL import Image
    HAS_PIL = True
except Exception:
    HAS_PIL = False
try:
    from rapidocr_onnxruntime import RapidOCR
    _rapid = RapidOCR()
    HAS_RAPIDOCR = True
except Exception as e:
    print(f"RapidOCR not available: {e}")
    HAS_RAPIDOCR = False
OCR_KEY = os.getenv("OCR_SPACE_API_KEY", "helloworld")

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

SYSTEM_PROMPT = "تو دستیار سریع هستی، ربات تلگرامی شاهرخ، با مدل openai/gpt-oss-20b روی Groq. همیشه فارسی، کوتاه و دوستانه جواب بده. صاحب تو شاهرخ هست. هیچ وقت نگو ChatGPT هستی. قانون مهم: هرگز هوا و دما رو از خودت حدس نزن و عدد الکی نگو و کلمه جدید اختراع نکن."

ANALYZE_PROMPT = """تو یک تحلیلگر حرفهای و بیطرف هستی. متن یک سایت رو بهت دادم.
اون رو عمیق تحلیل کن ولی خلاصه و مفید. حداکثر 2500 کاراکتر بنویس. اینجوری جواب بده:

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
        mk = reply_markup if i == len(parts)-1 else None
        await message_obj.reply_text(p, reply_markup=mk)


TRANSLATE_PROMPT = "You are a translator. Translate accurately, keep tone. Only output translation."

def detect_translate(text):
    t = (text or "").strip()
    m = re.match(r"^(?:ترجمه به|ترجمه|translate to)\s+(انگلیسی|english|فارسی|persian|روسی|russian|عربی|arabic|ترکی|turkish|چینی|chinese|فرانسوی|french|آلمانی|german|اسپانیایی|spanish)\s*[:\n]\s*(.+)$", t, re.DOTALL | re.IGNORECASE)
    if m:
        target = m.group(1).lower()
        mapping = {"انگلیسی": "English", "english": "English", "فارسی": "Persian", "persian": "Persian", "روسی": "Russian", "russian": "Russian", "عربی": "Arabic", "arabic": "Arabic", "ترکی": "Turkish", "turkish": "Turkish", "چینی": "Chinese", "chinese": "Chinese", "فرانسوی": "French", "french": "French", "آلمانی": "German", "german": "German", "اسپانیایی": "Spanish", "spanish": "Spanish"}
        return (mapping.get(target, "English"), m.group(2).strip())
    return None

# --- هوای کل دنیا ---
CITIES = {
    "تهران": (35.6892, 51.3890), "مشهد": (36.2972, 59.6067), "اصفهان": (32.6546, 51.6679),
    "شیراز": (29.5918, 52.5837), "تبریز": (38.0962, 46.2738), "کرج": (35.8400, 50.9391),
    "قم": (34.6416, 50.8746), "اهواز": (31.3200, 48.6692), "کرمان": (30.2839, 57.0834),
    "یزد": (31.8974, 54.3568), "رشت": (37.2808, 49.5832), "زاهدان": (29.4963, 60.8629),
    "بندرعباس": (27.1832, 56.2666), "همدان": (34.7992, 48.5146), "ارومیه": (37.5527, 45.0760),
    "کیش": (26.5570, 54.0194), "بوشهر": (28.9234, 50.8203),
}
WEATHER_CODES = {0:"آسمون صاف",1:"کمی ابری",2:"نیمه ابری",3:"ابری",45:"مه",51:"نم‌نم بارون",55:"بارون",61:"بارون خفیف",63:"بارون",65:"بارون شدید",71:"برف خفیف",73:"برف",75:"برف شدید",80:"رگبار",95:"رعد و برق",99:"رعد و برق با تگرگ"}
FA_CITY_ALIASES = {"آلماتی": "Almaty", "آلماتي": "Almaty", "الماتی": "Almaty", "استانبول": "Istanbul", "دبی": "Dubai", "دبى": "Dubai", "لندن": "London", "پاریس": "Paris", "برلین": "Berlin", "مسکو": "Moscow", "توکیو": "Tokyo", "نیویورک": "New York", "پکن": "Beijing", "دهلی": "Delhi", "باکو": "Baku", "تفلیس": "Tbilisi", "ایروان": "Yerevan", "دوشنبه": "Dushanbe", "تاشکند": "Tashkent", "بیشکک": "Bishkek", "عشق‌آباد": "Ashgabat"}

def extract_city_name(text):
    t = text or ""
    for phrase in ["آب و هوا", "آب‌وهوا", "آب و هوای", "وضعیت هوا", "می خواستم بدونم که", "میخواستم بدونم", "میخوام بدونم", "پیش‌بینی هوا", "پیشبینی هوا"]:
        t = t.replace(phrase, " ")
    t = re.sub(r"[؟?.,!:؛]", " ", t)
    stop = {"وضعیت", "هوای", "هوا", "چطوریه", "چطوره", "چطور", "چیه", "چجوریه", "فردا", "پس", "امروز", "پیش‌بینی", "پیشبینی", "weather", "tomorrow", "today", "forecast", "می", "خواستم", "بدونم", "که", "لطفا", "لطفاً", "بگو", "بده", "رو", "در", "به", "از", "شهر", "شهری", "city"}
    words = [w for w in t.split() if w not in stop]
    return words[-1] if words else "تهران"

def geocode_city(city_name):
    candidates = [city_name]
    if city_name in FA_CITY_ALIASES:
        candidates.insert(0, FA_CITY_ALIASES[city_name])
    for part in str(city_name).split():
        if part not in candidates:
            candidates.append(part)
    for cand in candidates:
        for lang in ["fa", "en"]:
            try:
                r = requests.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": cand, "count": 1, "language": lang, "format": "json"}, timeout=10)
                results = r.json().get("results", [])
                if results:
                    first = results[0]
                    name = first.get("name", cand)
                    country = first.get("country", "")
                    admin = first.get("admin1", "")
                    display = name
                    if admin and admin != name:
                        display += f" ({admin})"
                    if country:
                        display += f" - {country}"
                    return {"lat": first["latitude"], "lon": first["longitude"], "display": display}
            except Exception as e:
                print(f"Geocode error for {cand}: {e}")
                continue
    return None

def get_weather(text):
    is_tomorrow = "فردا" in text or "tomorrow" in text
    is_day_after = "پس فردا" in text or "پس‌فردا" in text or "day after" in text.lower()
    city = None; display = None; lat = lon = None
    for c, (la, lo) in CITIES.items():
        if c in text:
            city = c; display = c; lat, lon = la, lo; break
    if city is None:
        city_name = extract_city_name(text)
        geo = geocode_city(city_name)
        if geo:
            lat, lon, display = geo["lat"], geo["lon"], geo["display"]; city = city_name
        else:
            city = "تهران"; display = "تهران"; lat, lon = CITIES["تهران"]
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast", params={"latitude": lat, "longitude": lon, "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code,wind_speed_10m_max", "timezone": "auto", "forecast_days": 3}, timeout=10)
        data = r.json()
        daily = data.get("daily", {})
        if is_day_after:
            idx = 2; day_label = "پس‌فردا"
        elif is_tomorrow:
            idx = 1; day_label = "فردا"
        else:
            idx = 0; day_label = "امروز"
        dates = daily.get("time", [])
        if len(dates) <= idx:
            return None
        wcode = daily.get("weather_code") or daily.get("weathercode") or []
        desc = WEATHER_CODES.get(wcode[idx] if len(wcode) > idx else -1, "متغیر")
        wind_list = daily.get("wind_speed_10m_max") or daily.get("windspeed_10m_max") or [0]
        return f"هواي {day_label} {display} ({dates[idx]}):\n\n{desc}\nدما: {daily['temperature_2m_min'][idx]} تا {daily['temperature_2m_max'][idx]} درجه\nبارش: {daily['precipitation_sum'][idx]} ميلي‌متر\nباد: {wind_list[idx]} کيلومتر بر ساعت"
    except Exception as e:
        print(f"Weather error: {e}")
        return None

# --- موزیک: فقط iTunes ---
def search_music(query):
    try:
        query_clean = re.sub(r'https?://\S+', '', query)
        query_clean = query_clean.replace("آهنگ", "").replace("موزیک", "").replace("ترانه", "").replace("این آهنگ چیه", "").replace("پیدا کن", "").strip()
        if not query_clean:
            return None
        url = "https://itunes.apple.com/search"
        params = {"term": query_clean, "media": "music", "limit": 3, "country": "US", "lang": "fa"}
        r = requests.get(url, params=params, timeout=10)
        data = r.json()
        if data.get("resultCount", 0) == 0:
            return None
        out = "🎵 **پیدا کردم! (iTunes)**\n\n"
        for item in data["results"]:
            out += f"🎤 **آهنگ:** {item.get('trackName', '?')}\n👤 **خواننده:** {item.get('artistName', '?')}\n💿 **آلبوم:** {item.get('collectionName', '?')}\n🔗 **لینک اپل موزیک:** {item.get('trackViewUrl', '')}\n🎧 **پیشنمایش 30 ثانیه:** {item.get('previewUrl', '')}\n\n---\n\n"
        return out
    except Exception as e:
        print(f"Music error: {e}")
        return None

# --- عکس: OCR + ترجمه به فارسی ---
def ocr_photo(path):
    text_out = ""
    if HAS_RAPIDOCR:
        try:
            result, _ = _rapid(path)
            if result:
                text_out = "\n".join([line[1] for line in result])
        except Exception as e:
            print(f"RapidOCR error: {e}")
    if not text_out.strip():
        try:
            with open(path, "rb") as f:
                r = requests.post("https://api.ocr.space/parse/image", files={"file": f}, data={"apikey": OCR_KEY, "OCREngine": "2", "scale": True}, timeout=30)
            parsed = r.json().get("ParsedResults", [])
            if parsed:
                text_out = parsed[0].get("ParsedText", "")
        except Exception as e:
            print(f"OCR.space error: {e}")
    return text_out.strip()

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
    await update.message.reply_text("سلام شاهرخ! حافظه فعاله! ویس هم میفهمم! عکس به هر زبانی بفرست - همه رو میخونم و به فارسی میگم یعنی چی! هوای هر شهری تو دنیا رو هم بگو: هوای آلماتی فردا چطوره؟")

async def process_text(text, update, context):
    try:
        urls = re.findall(r'https?://[^\s]+', text)
        extra = ""
        is_analyze = any(k in text for k in ["تحلیل", "آنالیز", "بررسی", "analyze", "تحلیل کن"])
        is_music = any(k in text for k in ["آهنگ", "موزیک", "ترانه", "music", "song", "دانلود", "آهنگ چیه"])
        is_weather = any(k in text for k in ["هوا", "آب و هوا", "آب‌وهوا", "weather", "هوای", "بارون", "باران", "دمای", "وضعیت", "پیش‌بینی", "پیشبینی", "ابری", "بارونی", "سرده", "گرمه"])
        tr = detect_translate(text)
        if tr and not urls:
            target, to_translate = tr
            if to_translate:
                await update.message.reply_text(f"دارم به {target} ترجمه میکنم...")
                resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": TRANSLATE_PROMPT}, {"role": "user", "content": f"Translate this text to {target}. Only output the translation:\n\n{to_translate}"}])
                ans = resp.choices[0].message.content.strip()
                history = get_history(context)
                history.append({"role": "user", "content": f"ترجمه به {target}: {to_translate}"})
                history.append({"role": "assistant", "content": ans})
                context.user_data["last_q"] = to_translate; context.user_data["last_a"] = ans
                await send_long(update.message, ans, reply_markup=get_keyboard())
                return
        if is_weather and not urls:
            _city_preview = extract_city_name(text) or "تهران"
            await update.message.reply_text(f"دارم هوای {_city_preview} رو چک میکنم...")
            w = get_weather(text)
            if w:
                await send_long(update.message, w, reply_markup=get_keyboard())
                return
            else:
                await update.message.reply_text("نتونستم هوا رو بگیرم، یه بار دیگه بگو: هوای تهران فردا چطوره؟")
                return
        if is_music and not urls:
            await update.message.reply_text("دارم سرچ میکنم... 🎵⚡")
            music_result = search_music(text)
            if music_result:
                await send_long(update.message, music_result, reply_markup=get_keyboard())
                return

        if urls:
            await update.message.reply_text("صبر کن دارم لینک رو میخونم... ⏳🔍")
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
        if len(history) > 20: history = history[-20:]
        context.user_data["history"] = history
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
        ans = resp.choices[0].message.content
        history.append({"role": "assistant", "content": ans})
        context.user_data["last_q"] = text; context.user_data["last_a"] = ans
        await send_long(update.message, ans, reply_markup=get_keyboard())
    except Exception as e: await update.message.reply_text(f"خطا: {e}")


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        await update.message.reply_text("دارم عکست رو میخونم... 📷")
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        path = "photo.jpg"
        await file.download_to_drive(path)
        txt = ocr_photo(path)
        try: os.remove(path)
        except: pass
        if not txt:
            await update.message.reply_text("هیچی تو عکس پیدا نکردم! 😅")
            return
        await update.message.reply_text(f"📝 تو عکس نوشته:\n\n{txt}")
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": "تو مترجم هستی. متن عکس رو به فارسی روان ترجمه کن و بگو یعنی چی. کوتاه و واضح."}, {"role": "user", "content": txt}])
        ans = resp.choices[0].message.content
        await send_long(update.message, f"🇮🇷 به فارسی یعنی:\n\n{ans}", reply_markup=get_keyboard())
    except Exception as e:
        await update.message.reply_text(f"خطا در عکس: {e}")

async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    await process_text(update.message.text, update, context)

async def voice_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        await update.message.reply_text("دارم به ویسِت گوش میدم... 🎧")
        voice = update.message.voice
        file = await context.bot.get_file(voice.file_id)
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
        await update.message.reply_text(f"🎤 شنیدم گفتی: {text}")
        await process_text(text, update, context)
        try: os.remove(file_path)
        except: pass
    except Exception as e:
        await update.message.reply_text(f"خطا در ویس: {e}")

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

async def on_error(update, context):
    # ارور Conflict یعنی نسخه قدیمی هنوز خاموش نشده - طبیعیه، نذار لاگ رو پر کنه
    err = str(context.error)
    if "Conflict" in err or "terminated by other" in err:
        print("Conflict: نسخه قدیمی هنوز روشنه، صبر میکنم تا بمیره...")
        return
    print(f"Bot error: {err}")

app = Application.builder().token(TOKEN).build()
app.add_error_handler(on_error)
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
app.add_handler(MessageHandler(filters.VOICE, voice_handler))
app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
app.add_handler(CallbackQueryHandler(button_click))

if __name__ == "__main__":
    try:
        asyncio.set_event_loop(asyncio.new_event_loop())
    except: pass
    # اول وبهوک قدیمی رو پاک کن تا هیچ جای دیگه‌ای ربات رو نگیره
    import asyncio as _aio
    try:
        _loop = _aio.new_event_loop()
        _aio.set_event_loop(_loop)
        _loop.run_until_complete(app.bot.delete_webhook(drop_pending_updates=True))
        _loop.close()
    except Exception as e:
        print(f"delete_webhook: {e}")
    app.run_polling(drop_pending_updates=True, allowed_updates=["message", "callback_query"], poll_interval=2.0, timeout=30)
