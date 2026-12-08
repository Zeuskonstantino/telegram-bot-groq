import os, threading, asyncio, re, requests, base64, io
from http.server import BaseHTTPRequestHandler, HTTPServer
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq
try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    Image = None
    HAS_PIL = False
# OCR محلی - بدون اینترنت، بدون کلید، بدون محدودیت
try:
    from rapidocr_onnxruntime import RapidOCR
    HAS_RAPIDOCR = True
except ImportError:
    RapidOCR = None
    HAS_RAPIDOCR = False
_rapid_engine = None
def get_rapid_engine():
    global _rapid_engine
    if _rapid_engine is None and HAS_RAPIDOCR:
        try:
            # مدل چندزبانه: روسی + انگلیسی + همه زبان‌های لاتین
            _rapid_engine = RapidOCR()
        except Exception as e:
            print(f"RapidOCR init failed: {e}")
            _rapid_engine = False
    return _rapid_engine if _rapid_engine else None

TOKEN = os.getenv("TELEGRAM_TOKEN")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
ALLOWED_USER_ID = 116430854
OCR_KEY = os.getenv("OCR_SPACE_API_KEY", "helloworld")

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"Bot is alive!")
        def log_message(self, *a): pass
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), H).serve_forever(), daemon=True).start()
keep_alive()

SYSTEM_PROMPT = "تو دستيار سريع هستي، ربات تلگرامي شاهرخ، با مدل openai/gpt-oss-20b روي Groq. هميشه فارسي، کوتاه و دوستانه جواب بده. صاحب تو شاهرخ هست. هيچ وقت نگو ChatGPT هستي. قانون مهم: هرگز هوا و دما رو از خودت حدس نزن و عدد الکی نگو و کلمه جدید اختراع نکن."
ANALYZE_PROMPT = "تو يک تحليلگر حرفه‌اي و بيطرف هستي. متن يک سايت رو بهت دادم. عميق تحليل کن ولي خلاصه و مفيد."
TRANSLATE_PROMPT = "تو يک مترجم حرفه‌اي هستي. فقط ترجمه کن، هيچ توضيح اضافه نده. متن رو دقيق، روان و طبيعي ترجمه کن. اسم‌هاي خاص رو با املاي درست و رايج در فارسي بنويس."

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
    "آذری": "Azerbaijani", "هلندی": "Dutch", "سوئدی": "Swedish",
    "پرتغالی": "Portuguese", "تایلندی": "Thai", "ویتنامی": "Vietnamese",
    "اوکراینی": "Ukrainian", "یونانی": "Greek", "عبری": "Hebrew",
}

def detect_translate(text):
    t = (text or "").strip()
    low = t.lower()
    if "ترجمه" not in t and "translate" not in low:
        return None
    target = None
    for fa, en in LANGS.items():
        if fa in t or fa.lower() in low:
            target = en
            break
    if not target:
        has_fa = any("\u0600" <= ch <= "\u06FF" for ch in t)
        target = "English" if has_fa else "Persian"
    clean = t
    for w in ["ترجمه کن", "ترجمه", "translate", "اینو", "این رو", "این", "به", "کن", ":", "؟", "?", "لطفا", "لطفاً"]:
        clean = clean.replace(w, " ")
    for fa in LANGS:
        clean = clean.replace(fa, " ")
        clean = clean.replace(fa.lower(), " ")
    clean = " ".join(clean.split()).strip()
    if len(clean) < 2:
        return (target, "")
    return (target, clean)

def get_target_lang_from_caption(caption):
    if not caption:
        return None
    for fa, en in LANGS.items():
        if fa in caption:
            return en
    return None

CITIES = {
    "تهران": (35.6892, 51.3890), "مشهد": (36.2972, 59.6067), "اصفهان": (32.6546, 51.6679),
    "شیراز": (29.5918, 52.5837), "تبریز": (38.0962, 46.2738), "کرج": (35.8400, 50.9391),
    "قم": (34.6416, 50.8746), "اهواز": (31.3200, 48.6692), "کرمان": (30.2839, 57.0834),
    "یزد": (31.8974, 54.3568), "رشت": (37.2808, 49.5832), "زاهدان": (29.4963, 60.8629),
    "بندرعباس": (27.1832, 56.2666), "همدان": (34.7992, 48.5146), "ارومیه": (37.5527, 45.0760),
    "کیش": (26.5570, 54.0194), "بوشهر": (28.9234, 50.8203),
}
WEATHER_CODES = {0:"آسمون صاف",1:"کمی ابری",2:"نیمه ابری",3:"ابری",45:"مه",51:"نم‌نم بارون",55:"بارون",61:"بارون خفیف",63:"بارون",65:"بارون شدید",71:"برف خفیف",73:"برف",75:"برف شدید",80:"رگبار",95:"رعد و برق",99:"رعد و برق با تگرگ"}

def extract_city_name(text):
    """اسم شهر رو از جمله دربیار"""
    import re as _re
    t = text or ""
    for phrase in ["آب و هوا", "آب‌وهوا", "آب و هوای", "وضعیت هوا", "می خواستم بدونم که", "میخواستم بدونم", "میخوام بدونم", "پیش‌بینی هوا", "پیشبینی هوا"]:
        t = t.replace(phrase, " ")
    t = _re.sub(r"[؟?.,!:؛]", " ", t)
    stop = {"وضعیت", "هوای", "هوا", "چطوریه", "چطوره", "چطور", "چیه", "چجوریه", "فردا", "پس", "امروز", "پیش‌بینی", "پیشبینی", "weather", "tomorrow", "today", "forecast", "می", "خواستم", "بدونم", "که", "لطفا", "لطفاً", "بگو", "بده", "رو", "در", "به", "از", "شهر", "شهری", "city"}
    words = [w for w in t.split() if w not in stop]
    if not words:
        return "تهران"
    return words[-1]

FA_CITY_ALIASES = {"آلماتی": "Almaty", "آلماتي": "Almaty", "الماتی": "Almaty", "استانبول": "Istanbul", "دبی": "Dubai", "دبى": "Dubai", "لندن": "London", "پاریس": "Paris", "برلین": "Berlin", "مسکو": "Moscow", "توکیو": "Tokyo", "نیویورک": "New York", "پکن": "Beijing", "دهلی": "Delhi", "باکو": "Baku", "تفلیس": "Tbilisi", "ایروان": "Yerevan", "دوشنبه": "Dushanbe", "تاشکند": "Tashkent", "بیشکک": "Bishkek", "عشق‌آباد": "Ashgabat"}

def geocode_city(city_name):
    """هر شهری تو دنیا رو با اسمش پیدا کن"""
    candidates = [city_name]
    if city_name in FA_CITY_ALIASES:
        candidates.insert(0, FA_CITY_ALIASES[city_name])
    # اگه اسم دو کلمه‌ای بود، تک‌تکش هم امتحان کن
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
    # اول شهرهای ایران که تو لیست داریم - سریع‌تر
    city = None
    display = None
    lat = lon = None
    for c, (la, lo) in CITIES.items():
        if c in text:
            city = c
            display = c
            lat, lon = la, lo
            break
    if city is None:
        city_name = extract_city_name(text)
        # اگه اسم شهر انگلیسی یا فارسی بود، با Geocoding پیداش کن
        geo = geocode_city(city_name)
        if geo:
            lat, lon, display = geo["lat"], geo["lon"], geo["display"]
            city = city_name
        else:
            # پیدا نشد - تهران پیش‌فرض
            city = "تهران"
            display = "تهران"
            lat, lon = CITIES["تهران"]
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast", params={"latitude": lat, "longitude": lon, "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code,wind_speed_10m_max", "timezone": "auto", "forecast_days": 3}, timeout=10)
        data = r.json()
        daily = data.get("daily", {})
        if is_day_after:
            idx = 2
            day_label = "پس‌فردا"
        elif is_tomorrow:
            idx = 1
            day_label = "فردا"
        else:
            idx = 0
            day_label = "امروز"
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
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        text = soup.get_text(separator="\n")
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        return f"عنوان صفحه: {title}\n\n" + "\n".join(lines)[:10000]
    except Exception as e:
        return f"نتونستم سایت رو باز کنم: {e}"

def get_keyboard():
    kb = [
        [InlineKeyboardButton("ادامه بده", callback_data="more"), InlineKeyboardButton("کوتاهتر", callback_data="shorter")],
        [InlineKeyboardButton("مثال بزن", callback_data="example"), InlineKeyboardButton("ترجمه", callback_data="translate")],
        [InlineKeyboardButton("تحلیل کن", callback_data="analyze"), InlineKeyboardButton("پاک کردن حافظه", callback_data="clear")]
    ]
    return InlineKeyboardMarkup(kb)

def get_history(context):
    if "history" not in context.user_data: context.user_data["history"] = []
    return context.user_data["history"]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("این ربات خصوصیه"); return
    await update.message.reply_text("سلام شاهرخ! حافظه فعاله! ویس هم میفهمم! عکس به هر زبانی بفرست - روسی، چینی، ژاپنی، عربی، ترکی، فرانسوی... همه رو میخونم و به فارسی میگم یعنی چی!")

async def do_translate(text_to_translate, target, update, context):
    resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": TRANSLATE_PROMPT}, {"role": "user", "content": f"Translate this text to {target}. Only output the translation:\n\n{text_to_translate}"}])
    ans = resp.choices[0].message.content.strip()
    history = get_history(context)
    history.append({"role": "user", "content": f"ترجمه به {target}: {text_to_translate}"})
    history.append({"role": "assistant", "content": ans})
    context.user_data["last_q"] = text_to_translate; context.user_data["last_a"] = ans
    await send_long(update.message, ans, reply_markup=get_keyboard())
    return ans

async def process_text(text, update, context):
    try:
        urls = re.findall(r'https?://[^\s]+', text)
        extra = ""
        is_analyze = any(k in text for k in ["تحلیل", "آنالیز", "بررسی", "analyze", "تحلیل کن"])
        is_weather = any(k in text for k in ["هوا", "آب و هوا", "آب‌وهوا", "weather", "هوای", "بارون", "باران", "دمای", "وضعیت", "پیش‌بینی", "پیشبینی", "ابری", "بارونی", "سرده", "گرمه"])
        tr = detect_translate(text)
        if tr and not urls:
            target, to_translate = tr
            if to_translate:
                await update.message.reply_text(f"دارم به {target} ترجمه میکنم...")
                await do_translate(to_translate, target, update, context)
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
        if urls:
            await update.message.reply_text("صبر کن دارم لینک رو میخونم...")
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
        await update.message.reply_text("دارم به ویسِت گوش میدم...")
        msg = update.message
        file_id = None
        if msg.voice: file_id = msg.voice.file_id
        elif msg.audio: file_id = msg.audio.file_id
        elif msg.video_note: file_id = msg.video_note.file_id
        elif msg.document: file_id = msg.document.file_id
        if not file_id:
            await update.message.reply_text("این فایل صوتی نیست، یه ویس بفرست")
            return
        file = await context.bot.get_file(file_id)
        file_path = "voice.ogg"
        await file.download_to_drive(file_path)
        with open(file_path, "rb") as f:
            transcription = client.audio.transcriptions.create(file=(file_path, f.read()), model="whisper-large-v3", language="fa", response_format="text")
        text = transcription if isinstance(transcription, str) else transcription.text
        text = (text or "").strip()
        if not text:
            await update.message.reply_text("صدات رو نشنیدم، یه بار دیگه بلندتر بگو")
            return
        await update.message.reply_text(f"شنیدم گفتی: {text}")
        await process_text(text, update, context)
        try: os.remove(file_path)
        except: pass
    except Exception as e:
        print(f"Voice error: {e}")
        await update.message.reply_text(f"خطا در ویس: {e}")

# ---------- عکس: 3 روش مختلف، اگه یکیش نشد بعدی ----------
def shrink_image(photo_path):
    if not HAS_PIL:
        return photo_path, None
    try:
        img = Image.open(photo_path)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGB")
        # کراپ حاشیه‌های سفید/اضافی اسکرین‌شات نه، فقط کوچیک کردن
        img.thumbnail((1400, 1400), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=85, optimize=True)
        data = out.getvalue()
        print(f"Image shrunk: {len(data)} bytes")
        with open("photo_small.jpg", "wb") as f:
            f.write(data)
        return "photo_small.jpg", data
    except Exception as e:
        print(f"Shrink failed: {e}")
        return photo_path, None

def ocr_via_local(small_path):
    """روش 1 - بهترین روش: OCR داخل خود ربات، بدون کلید، بدون اینترنت، بدون محدودیت"""
    if not HAS_RAPIDOCR:
        print("RapidOCR not installed")
        return None
    engine = get_rapid_engine()
    if not engine:
        return None
    try:
        result, _ = engine(small_path)
        if not result:
            print("RapidOCR: no text found")
            return None
        # result = [[box, text, confidence], ...]
        texts = []
        for item in result:
            try:
                txt = item[1].strip() if len(item) > 1 else ""
                conf = item[2] if len(item) > 2 else 1.0
                if txt and conf > 0.3:
                    texts.append(txt)
            except Exception:
                continue
        joined = "\n".join(texts).strip()
        print(f"RapidOCR OK, found {len(texts)} lines, {len(joined)} chars")
        return joined if len(joined) >= 2 else None
    except Exception as e:
        print(f"RapidOCR failed: {e}")
        return None

def ocr_via_groq(b64):
    """روش 2: مدل بینایی Groq - فقط 1 مدل اصلی، نه 4 تا"""
    for model in ["moonshotai/kimi-k2-instruct-0905", "meta-llama/llama-4-maverick-17b-128e-instruct", "meta-llama/llama-4-scout-17b-16e-instruct"]:
        try:
            resp = client.chat.completions.create(model=model, messages=[{"role": "user", "content": [{"type": "text", "text": "Read ALL text visible in this image exactly as written, in its original language. If there is no text, say NO_TEXT."}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}], max_tokens=3000)
            txt = (resp.choices[0].message.content or "").strip()
            if txt and txt != "NO_TEXT" and len(txt) >= 2:
                print(f"OCR OK vision {model}")
                return txt
        except Exception as e:
            print(f"Vision {model} failed: {e}")
            continue
    return None

def ocr_via_ocrspace(small_bytes, small_path):
    """روش 3: OCR.space - فقط 2 درخواست، نه 34 تا! قبلا 34 بار زنگ می‌زد و بن می‌شد"""
    keys = []
    if OCR_KEY and OCR_KEY != "helloworld":
        keys.append(OCR_KEY)
    keys.append("helloworld")
    # فقط 2 زبان اصلی: روسی+انگلیسی (سیریلیک) و انگلیسی خالی (لاتین) - همین 2 تا 95% عکس‌ها رو پوشش میده
    for key in keys:
        for lang in ["rus+eng", "eng"]:
            for engine in ["2"]:
                try:
                    if small_bytes:
                        b64img = "data:image/jpeg;base64," + base64.b64encode(small_bytes).decode()
                        r = requests.post("https://api.ocr.space/parse/image", data={"apikey": key, "language": lang, "OCREngine": engine, "scale": "true", "detectOrientation": "true", "isOverlayRequired": False, "base64Image": b64img}, timeout=25)
                    else:
                        with open(small_path, "rb") as f:
                            r = requests.post("https://api.ocr.space/parse/image", files={"file": f}, data={"apikey": key, "language": lang, "OCREngine": engine, "scale": "true", "detectOrientation": "true", "isOverlayRequired": False}, timeout=25)
                    data = r.json()
                    if data.get("IsErroredOnProcessing"):
                        print(f"OCR.space {lang} err: {data.get('ErrorMessage')}")
                        continue
                    results = data.get("ParsedResults", [])
                    if not results:
                        continue
                    txt = (results[0].get("ParsedText", "") or "").strip()
                    if len(txt) >= 2:
                        print(f"OCR OK ocr.space {lang}")
                        return txt
                except Exception as e:
                    print(f"OCR.space {lang} failed: {e}")
                    continue
    return None

def ocr_via_freeocr(small_path, small_bytes):
    return None

def ocr_image(photo_path):
    small_path, small_bytes = shrink_image(photo_path)
    # 1. اول محلی - سریع‌ترین و مطمئن‌ترین
    txt = ocr_via_local(small_path)
    if txt:
        return txt
    # 2. بعد Groq
    try:
        with open(small_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
    except Exception:
        b64 = None
    if b64:
        txt = ocr_via_groq(b64)
        if txt:
            return txt
    # 3. آخر OCR.space - فقط 2 درخواست
    txt = ocr_via_ocrspace(small_bytes, small_path)
    if txt:
        return txt
    return None

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        caption = (update.message.caption or "").strip()
        await update.message.reply_text("دارم عکس رو به هر زبانی که باشه میخونم و معنیش رو به فارسی میگم...")
        photo_path = "photo.jpg"
        if update.message.photo:
            photo = update.message.photo[-1]
            file = await context.bot.get_file(photo.file_id)
            await file.download_to_drive(photo_path)
        elif update.message.document:
            file = await context.bot.get_file(update.message.document.file_id)
            await file.download_to_drive(photo_path)
        else:
            await update.message.reply_text("این عکس نیست!")
            return
        target = get_target_lang_from_caption(caption)
        if not target:
            target = "Persian"
        target_fa = "فارسی" if target == "Persian" else target
        ocr_text = ocr_image(photo_path)
        if not ocr_text:
            await update.message.reply_text("روی این عکس متنی پیدا نکردم! عکس رو به صورت فایل (Document) بفرست، نه عکس فشرده. اگه بازم نشد، یه عکس واضح‌تر و نزدیک‌تر بفرست.")
            return
        await update.message.reply_text(f"متن روی عکس رو خوندم، دارم به {target_fa} ترجمه و معنی‌ش رو میگم...")
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": "تو یک مترجم و مفسر حرفه‌ای هستی. همیشه فارسی، ساده و دوستانه جواب بده."}, {"role": "user", "content": f"""این متن روی یک عکس نوشته شده:\n\n{ocr_text}\n\nلطفا اینجوری جواب بده:\n\nمتن روی عکس:\n[همون متن بالا رو دقیق بنویس]\n\nترجمه به {target_fa}:\n[ترجمه دقیق و روان]\n\nیعنی چی؟\n[به زبان ساده فارسی در 2-3 جمله بگو این متن یعنی چی؟]"""}], max_tokens=2500)
        ans = (resp.choices[0].message.content or "").strip()
        if not ans:
            ans = f"متن روی عکس:\n{ocr_text}"
        history = get_history(context)
        history.append({"role": "user", "content": f"[عکس فرستاد] {caption}"})
        history.append({"role": "assistant", "content": ans})
        context.user_data["last_q"] = caption or "متن روی عکس چیه؟"
        context.user_data["last_a"] = ans
        await send_long(update.message, ans, reply_markup=get_keyboard())
        try: os.remove(photo_path)
        except: pass
        try: os.remove("photo_small.jpg")
        except: pass
    except Exception as e:
        print(f"Photo error: {e}")
        await update.message.reply_text("خطا در خواندن عکس، یه عکس دیگه بفرست")

async def button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != ALLOWED_USER_ID: return
    if q.data == "clear":
        context.user_data["history"] = []
        await q.edit_message_text("حافظه پاک شد!"); return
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
app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
app.add_handler(MessageHandler(filters.Document.IMAGE, photo_handler))
app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO | filters.VIDEO_NOTE | filters.Document.AUDIO, voice_handler))
app.add_handler(CallbackQueryHandler(button_click))

if __name__ == "__main__":
    try:
        asyncio.set_event_loop(asyncio.new_event_loop())
    except: pass
    app.run_polling()
