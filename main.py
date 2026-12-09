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
try:
    import jdatetime
    HAS_JDATETIME = True
except Exception:
    HAS_JDATETIME = False
OCR_KEY = os.getenv("OCR_SPACE_API_KEY", "helloworld")

TOKEN = os.getenv("TELEGRAM_TOKEN")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
ALLOWED_USER_ID = 116430854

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
        print(f"Spotify token error: {e}")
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
            print(f"Spotify search error: {r.text}")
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
        print(f"Spotify search exception: {e}")
        return None

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"Bot is alive!")
        def log_message(self, *a): pass
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), H).serve_forever(), daemon=True).start()
keep_alive()

SYSTEM_PROMPT = "تو دستیار سریع هستی، ربات تلگرامی شاهرخ، با مدل openai/gpt-oss-20b روی Groq. همیشه فارسی، کوتاه و دوستانه جواب بده. صاحب تو شاهرخ هست. هیچ وقت نگو ChatGPT هستی. قانون مهم: هرگز هوا و دما رو از خودت حدس نزن و عدد الکی نگو و کلمه جدید اختراع نکن. اگه کاربر چند تا سوال رو با هم توی یه پیام فرستاد، همه رو جواب بده."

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

# --- موتور جستجوی موزیک جدید: Spotify + iTunes fallback ---
def search_music(query):
    try:
        query_clean = re.sub(r'https?://\S+', '', query)
        query_clean = query_clean.replace("آهنگ", "").replace("موزیک", "").replace("ترانه", "").replace("این آهنگ چیه", "").replace("پیدا کن", "").strip()
        if not query_clean:
            return None
        # 1. اول Spotify
        spotify_result = search_spotify(query_clean)
        if spotify_result:
            return spotify_result
        # 2. اگه اسپاتیفای پیدا نکرد، iTunes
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
            out += f"🎤 **آهنگ:** {track}\n👤 **خواننده:** {artist}\n💿 **آلبوم:** {album}\n🔗 **لینک اپل موزیک:** {link}\n🎧 **پیشنمایش 30 ثانیه:** {preview}\n\n---\n\n"
        return out
    except Exception as e:
        return None


TRANSLATE_PROMPT = "You are a translator. Translate accurately, keep tone. Only output translation."
def detect_translate(text):
    t = (text or "").strip()
    m = re.match(r"^(?:ترجمه به|ترجمه|translate to)\s+(انگلیسی|english|فارسی|persian|روسی|russian|عربی|arabic|ترکی|turkish|چینی|chinese|فرانسوی|french|آلمانی|german|اسپانیایی|spanish)\s*[:\n]\s*(.+)$", t, re.DOTALL | re.IGNORECASE)
    if m:
        mapping = {"انگلیسی": "English", "english": "English", "فارسی": "Persian", "persian": "Persian", "روسی": "Russian", "russian": "Russian", "عربی": "Arabic", "arabic": "Arabic", "ترکی": "Turkish", "turkish": "Turkish", "چینی": "Chinese", "chinese": "Chinese", "فرانسوی": "French", "french": "French", "آلمانی": "German", "german": "German", "اسپانیایی": "Spanish", "spanish": "Spanish"}
        return (mapping.get(m.group(1).lower(), "English"), m.group(2).strip())
    return None
def fetch_json_retry(url, params=None, tries=3):
    last_err = None
    for attempt in range(tries):
        try:
            r = requests.get(url, params=params, timeout=10)
            if r.status_code == 200: return r.json()
        except Exception as e:
            last_err = e; print(f"fetch retry {attempt+1}/{tries} failed for {url}: {e}"); time.sleep(1)
    print(f"fetch failed after {tries} tries: {url} err={last_err}"); return None
CITIES = {"تهران": (35.6892, 51.3890), "مشهد": (36.2972, 59.6067), "اصفهان": (32.6546, 51.6679), "شیراز": (29.5918, 52.5837), "تبریز": (38.0962, 46.2738), "کرج": (35.8400, 50.9391), "قم": (34.6416, 50.8746), "اهواز": (31.3200, 48.6692), "کرمان": (30.2839, 57.0834), "یزد": (31.8974, 54.3568), "رشت": (37.2808, 49.5832), "زاهدان": (29.4963, 60.8629), "بندرعباس": (27.1832, 56.2666), "همدان": (34.7992, 48.5146), "ارومیه": (37.5527, 45.0760), "کیش": (26.5570, 54.0194), "بوشهر": (28.9234, 50.8203)}
WEATHER_CODES = {0:"آسمون صاف",1:"کمی ابری",2:"نیمه ابری",3:"ابری",45:"مه",51:"نم‌نم بارون",55:"بارون",61:"بارون خفیف",63:"بارون",65:"بارون شدید",71:"برف خفیف",73:"برف",75:"برف شدید",80:"رگبار",95:"رعد و برق",99:"رعد و برق با تگرگ"}
FA_CITY_ALIASES = {"آلماتی": "Almaty", "آلماتي": "Almaty", "الماتی": "Almaty", "استانبول": "Istanbul", "دبی": "Dubai", "دبى": "Dubai", "لندن": "London", "پاریس": "Paris", "برلین": "Berlin", "مسکو": "Moscow", "توکیو": "Tokyo", "نیویورک": "New York", "پکن": "Beijing", "دهلی": "Delhi", "باکو": "Baku", "تفلیس": "Tbilisi", "ایروان": "Yerevan", "دوشنبه": "Dushanbe", "تاشکند": "Tashkent", "بیشکک": "Bishkek", "عشق‌آباد": "Ashgabat"}
def extract_city_name(text):
    t = text or ""
    for phrase in ["آب و هوا", "آب‌وهوا", "آب و هوای", "وضعیت هوا", "می خواستم بدونم که", "میخواستم بدونم", "میخوام بدونم", "پیش‌بینی هوا", "پیشبینی هوا"]:
        t = t.replace(phrase, " ")
    t = re.sub(r"[؟?.,!:؛]", " ", t)
    stop = {"وضعیت", "هوای", "هوا", "چطوریه", "چطوره", "چطور", "چیه", "چجوریه", "فردا", "پس", "امروز", "پیش‌بینی", "پیشبینی", "weather", "tomorrow", "today", "forecast", "می", "خواستم", "بدونم", "که", "لطفا", "لطفاً", "بگو", "بده", "رو", "در", "به", "از", "شهر", "شهری", "city", "یه", "ی", "هست", "است", "هستش", "میشه", "می‌شه", "باشه", "کن", "ببینم", "ببین"}
    words = [w for w in t.split() if w not in stop]
    return words[-1] if words else "تهران"
def geocode_city(city_name):
    candidates = [city_name]
    if city_name in FA_CITY_ALIASES: candidates.insert(0, FA_CITY_ALIASES[city_name])
    for part in str(city_name).split():
        if part not in candidates: candidates.append(part)
    for cand in candidates:
        for lang in ["fa", "en"]:
            try:
                r = requests.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": cand, "count": 1, "language": lang, "format": "json"}, timeout=10)
                results = r.json().get("results", [])
                if results:
                    first = results[0]; name = first.get("name", cand); country = first.get("country", ""); admin = first.get("admin1", "")
                    display = name
                    if admin and admin != name: display += f" ({admin})"
                    if country: display += f" - {country}"
                    return {"lat": first["latitude"], "lon": first["longitude"], "display": display}
            except Exception as e: print(f"Geocode error for {cand}: {e}"); continue
    return None
def find_city(text):
    for c, (la, lo) in CITIES.items():
        if c in text: return (c, la, lo)
    for fa_name, en_name in FA_CITY_ALIASES.items():
        if fa_name in text:
            geo = geocode_city(en_name)
            if geo: return (geo["display"], geo["lat"], geo["lon"])
            return (fa_name, CITIES["تهران"][0], CITIES["تهران"][1])
    return None
def get_weather(text):
    is_tomorrow = "فردا" in text or "tomorrow" in text
    is_day_after = "پس فردا" in text or "پس‌فردا" in text or "day after" in text.lower()
    found = find_city(text)
    if found: display, lat, lon = found; city = display
    else:
        city_name = extract_city_name(text); geo = geocode_city(city_name)
        if geo: lat, lon, display = geo["lat"], geo["lon"], geo["display"]; city = city_name
        else: city = "تهران"; display = "تهران"; lat, lon = CITIES["تهران"]
    try:
        data = fetch_json_retry("https://api.open-meteo.com/v1/forecast", params={"latitude": lat, "longitude": lon, "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code,wind_speed_10m_max", "timezone": "auto", "forecast_days": 3}, tries=3)
        if not data: return None
        daily = data.get("daily", {})
        if is_day_after: idx = 2; day_label = "پس‌فردا"
        elif is_tomorrow: idx = 1; day_label = "فردا"
        else: idx = 0; day_label = "امروز"
        dates = daily.get("time", [])
        if len(dates) <= idx: return None
        wcode = daily.get("weather_code") or daily.get("weathercode") or []
        desc = WEATHER_CODES.get(wcode[idx] if len(wcode) > idx else -1, "متغیر")
        wind_list = daily.get("wind_speed_10m_max") or daily.get("windspeed_10m_max") or [0]
        return f"هواي {day_label} {display} ({dates[idx]}):\n\n{desc}\nدما: {daily['temperature_2m_min'][idx]} تا {daily['temperature_2m_max'][idx]} درجه\nبارش: {daily['precipitation_sum'][idx]} ميلي‌متر\nباد: {wind_list[idx]} کيلومتر بر ساعت"
    except Exception as e: print(f"Weather error: {e}"); return None
def get_time(text):
    found = find_city(text)
    if found: display, lat, lon = found; city = display
    else: city = "تهران"; display = "تهران"; lat, lon = CITIES["تهران"]
    try:
        data = fetch_json_retry("https://timeapi.io/api/Time/current/coordinate", params={"latitude": lat, "longitude": lon}, tries=3)
        if not data: return None
        dt_str = data.get("dateTime", "")
        if "T" in dt_str:
            date_part, time_part = dt_str.split("T"); time_part = time_part[:5]
            return f"🕐 ساعت الان {display}:\n\n{time_part}\n📅 تاریخ: {date_part}"
        return None
    except Exception as e: print(f"Time error: {e}"); return None
def ocr_photo(path):
    text_out = ""
    if HAS_RAPIDOCR:
        try:
            result, _ = _rapid(path)
            if result: text_out = "\n".join([line[1] for line in result])
        except Exception as e: print(f"RapidOCR error: {e}")
    if not text_out.strip():
        try:
            with open(path, "rb") as f:
                r = requests.post("https://api.ocr.space/parse/image", files={"file": f}, data={"apikey": OCR_KEY, "OCREngine": "2", "scale": True}, timeout=30)
            parsed = r.json().get("ParsedResults", [])
            if parsed: text_out = parsed[0].get("ParsedText", "")
        except Exception as e: print(f"OCR.space error: {e}")
    return text_out.strip()
# ===== تقویم همه کشورها - استخراج از تقویم رسمی هر کشور =====
# قانون: فقط تاریخ‌های ثابت میلادی اینجا هستن. مناسبت‌های متحرک (عید پاک، شکرگزاری، عید فطر، تاسوعا...) رو API ها حساب می‌کنن.
IRAN_FIXED = {(1,1): "🎉 سال نو میلادی", (2,11): "🇮🇷 روز پیروزی انقلاب اسلامی (۲۲ بهمن)", (3,19): "🛢 روز ملی شدن صنعت نفت", (3,21): "🌸 عید نوروز - سال نو ایرانی", (4,1): "🇮🇷 روز جمهوری اسلامی", (4,2): "🌿 روز طبیعت - سیزده‌بدر", (6,4): "🏴 سالگرد ارتحال امام خمینی", (6,5): "🏴 قیام ۱۵ خرداد", (9,23): "🍂 روز اول مهر - بازگشایی مدارس", (10,2): "🍁 جشن مهرگان", (10,29): "👑 روز بزرگداشت کوروش بزرگ", (12,21): "🍉 شب یلدا - بلندترین شب سال", (12,25): "🎄 کریسمس"}
GLOBAL_FIXED = {(1,1): "🎉 سال نو میلادی - تعطیل رسمی در بیشتر دنیا", (1,6): "✨ عید ظهور - Epiphany", (1,7): "🎄 کریسمس ارتدوکس - روسیه، اوکراین، صربستان، مصر", (2,14): "❤️ روز ولنتاین - روز عشق", (3,8): "🌹 روز جهانی زن", (3,21): "🌸 روز جهانی نوروز", (4,1): "😂 دروغ اول آوریل", (4,22): "🌍 روز جهانی زمین", (5,1): "👷 روز جهانی کارگر - تعطیل در بیشتر دنیا", (5,8): "🕊 روز پیروزی در اروپا", (6,21): "🎵 روز جهانی موسیقی - بلندترین روز سال", (8,15): "🙏 عید عروج مریم - تعطیل در فرانسه، ایتالیا، اسپانیا", (10,31): "🎃 هالووین", (11,1): "🕯 روز همه قدیسان", (11,2): "💀 روز مردگان - مکزیک", (11,11): "🕊 روز یادبود سربازان", (12,24): "🎄 شب کریسمس - Christmas Eve", (12,25): "🎄 کریسمس - تعطیل رسمی در بیشتر دنیا", (12,26): "🎁 روز باکسینگ - انگلیس، کانادا، استرالیا", (12,31): "🎆 شب سال نو"}
COUNTRY_NATIONAL_DAYS = {
"China": {(4,5): "🏮 جشن چینگ‌مینگ - روز رفتن به مزار", (5,4): "🎓 روز جوانان چین", (6,1): "👧 روز کودک چین", (7,1): "🚩 روز تأسیس حزب کمونیست چین", (8,1): "🪖 روز ارتش چین", (9,10): "👩‍🏫 روز معلم چین", (10,1): "🇨🇳 روز ملی چین"},
"Japan": {(2,11): "🇯🇵 روز بنیان‌گذاری ملی ژاپن", (2,23): "👑 زادروز امپراتور ژاپن", (4,29): "👑 روز شووا ژاپن", (5,3): "📜 روز قانون اساسی ژاپن", (5,4): "🌿 روز سرسبزی ژاپن", (5,5): "🎏 روز کودک ژاپن", (7,7): "🎋 جشنواره تاناباتا ژاپن", (8,11): "⛰ روز کوهستان ژاپن", (11,3): "🎌 روز فرهنگ ژاپن", (11,23): "🙏 روز شکرگزاری کار ژاپن"},
"Korea": {(3,1): "🇰🇷 روز جنبش استقلال کره", (5,5): "👧 روز کودک کره", (6,6): "🕊 روز یادبود کره", (7,17): "📜 روز قانون اساسی کره", (8,15): "🇰🇷 روز آزادی کره", (10,3): "🇰🇷 روز تأسیس ملی کره", (10,9): "🔤 روز هانگول کره", (12,25): "🎄 کریسمس کره"},
"India": {(1,26): "🇮🇳 روز جمهوری هند", (8,15): "🇮🇳 روز استقلال هند", (10,2): "🕊 زادروز مهاتما گاندی"},
"USA": {(2,14): "❤️ روز ولنتاین آمریکا", (3,17): "☘️ روز سنت پاتریک آمریکا", (6,19): "✊ روز جون‌تینث - آزادی بردگان", (7,4): "🇺🇸 روز استقلال آمریکا", (10,31): "🎃 هالووین آمریکا", (11,11): "🎖 روز کهنه‌سربازان آمریکا"},
"UK": {(1,25): "🏴 شب برنز اسکاتلند", (3,1): "🏴 روز سنت دیوید ولز", (3,17): "☘️ روز سنت پاتریک", (4,23): "🏴 روز سنت جرج انگلیس", (11,5): "🎆 شب گای فاکس - شب آتش‌بازی", (11,11): "🌺 روز یادبود بریتانیا", (11,30): "🏴 روز سنت اندرو اسکاتلند", (12,25): "🎄 کریسمس بریتانیا", (12,26): "🎁 روز باکسینگ بریتانیا"},
"France": {(1,6): "✨ عید تجلی فرانسه", (2,2): "🕯 جشن شمع‌دان فرانسه", (5,1): "👷 روز کارگر فرانسه", (5,8): "🕊 روز پیروزی ۱۹۴۵ فرانسه", (6,21): "🎵 جشن موسیقی فرانسه", (7,14): "🇫🇷 روز باستیل - روز ملی فرانسه", (8,15): "🙏 عروج مریم فرانسه", (11,1): "🕯 روز همه قدیسان فرانسه", (11,11): "🕊 روز آتش‌بس فرانسه", (12,25): "🎄 کریسمس فرانسه", (12,26): "🎄 روز سنت استفان فرانسه"},
"Germany": {(1,6): "✨ عید تجلی آلمان", (1,22): "🤝 روز فرانسوی-آلمانی", (5,1): "👷 روز کارگر آلمان", (5,9): "🇪🇺 روز اروپا آلمان", (5,23): "📜 روز قانون اساسی آلمان", (8,15): "🙏 عروج مریم آلمان", (10,3): "🇩🇪 روز وحدت آلمان", (10,31): "📖 روز اصلاحات آلمان", (11,1): "🕯 عید همه قدیسان آلمان", (11,9): "🧱 سالگرد سقوط دیوار برلین", (11,11): "🎭 آغاز کارناوال آلمان", (12,25): "🎄 کریسمس آلمان", (12,26): "🎄 روز دوم کریسمس آلمان"},
"Russia": {(1,7): "🎄 کریسمس ارتدوکس روسیه", (1,14): "🎉 سال نوی قدیم روسیه", (1,25): "🎓 روز دانشجو روسیه - روز تاتیانا", (2,23): "🪖 روز مدافعان میهن روسیه", (3,8): "🌹 روز جهانی زن روسیه", (4,12): "🚀 روز فضانوردی روسیه", (5,1): "🌸 روز بهار و کارگر روسیه", (5,9): "🎖 روز پیروزی روسیه", (6,6): "📚 روز زبان روسی - روز پوشکین", (6,12): "🇷🇺 روز روسیه - روز ملی روسیه", (6,22): "🕯 روز یادبود و اندوه روسیه", (7,8): "❤️ روز خانواده روسیه", (8,22): "🇷🇺 روز پرچم روسیه", (9,1): "📚 روز دانش روسیه", (11,4): "🤝 روز وحدت ملی روسیه"},
"Turkey": {(4,23): "👧 روز حاکمیت ملی و کودکان ترکیه", (5,1): "👷 روز کارگر ترکیه", (5,19): "🏃 روز آتاتورک و جوانان ترکیه", (7,15): "🇹🇷 روز دموکراسی و وحدت ملی ترکیه", (8,30): "🎖 روز پیروزی ترکیه", (10,29): "🇹🇷 روز جمهوری ترکیه"},
"Kazakhstan": {(3,22): "🌸 نوروز قزاقستان", (5,1): "🤝 روز وحدت قزاقستان", (5,7): "🪖 روز مدافع میهن قزاقستان", (5,9): "🎖 روز پیروزی قزاقستان", (7,6): "🏛 روز پایتخت قزاقستان", (8,30): "📜 روز قانون اساسی قزاقستان", (10,25): "🇰🇿 روز جمهوری قزاقستان", (12,16): "🇰🇿 روز استقلال قزاقستان"},
"Italy": {(4,25): "🕊 روز آزادی ایتالیا", (6,2): "🇮🇹 روز جمهوری ایتالیا", (12,8): "🙏 عید لقاح پاک مریم ایتالیا"},
"Spain": {(10,12): "🇪🇸 روز ملی اسپانیا", (12,6): "📜 روز قانون اساسی اسپانیا", (12,8): "🙏 عید لقاح پاک اسپانیا"},
"Netherlands": {(4,27): "👑 روز پادشاه هلند - جشن نارنجی", (5,5): "🕊 روز آزادی هلند"},
"Greece": {(3,25): "🇬🇷 روز استقلال یونان", (10,28): "🇬🇷 روز اوهی یونان"},
"Poland": {(5,3): "📜 روز قانون اساسی لهستان", (11,11): "🇵🇱 روز استقلال لهستان"},
"Ukraine": {(1,7): "🎄 کریسمس ارتدوکس اوکراین", (8,24): "🇺🇦 روز استقلال اوکراین"},
"Belgium": {(7,21): "🇧🇪 روز ملی بلژیک"},
"Portugal": {(6,10): "🇵🇹 روز ملی پرتغال"},
"Ireland": {(3,17): "☘️ روز سنت پاتریک ایرلند", (12,26): "🎁 روز سنت استفان ایرلند"},
"Iceland": {(6,17): "🇮🇸 روز ملی ایسلند"},
"Romania": {(12,1): "🇷🇴 روز ملی رومانی"},
"Hungary": {(3,15): "🇭🇺 روز انقلاب مجارستان", (8,20): "🇭🇺 روز سنت استفان مجارستان"},
"Czech": {(5,1): "👷 روز کارگر چک", (10,28): "🇨🇿 روز استقلال چک"},
"Croatia": {(6,22): "🇭🇷 روز مبارزه با فاشیسم کرواسی", (10,8): "🇭🇷 روز استقلال کرواسی"},
"Serbia": {(1,7): "🎄 کریسمس ارتدوکس صربستان", (2,15): "🇷🇸 روز ملی صربستان"},
"Bulgaria": {(3,3): "🇧🇬 روز آزادی بلغارستان"},
"Switzerland": {(8,1): "🇨🇭 روز ملی سوئیس"},
"Austria": {(10,26): "🇦🇹 روز ملی اتریش"},
"Sweden": {(6,6): "🇸🇪 روز ملی سوئد"},
"Norway": {(5,17): "🇳🇴 روز قانون اساسی نروژ"},
"Denmark": {(6,5): "🇩🇰 روز قانون اساسی دانمارک"},
"Finland": {(12,6): "🇫🇮 روز استقلال فنلاند"},
"Canada": {(7,1): "🇨🇦 روز کانادا", (9,30): "🧡 روز ملی حقیقت و آشتی کانادا", (11,11): "🌺 روز یادبود کانادا"},
"Brazil": {(4,21): "🇧🇷 روز تیرادنتس برزیل", (9,7): "🇧🇷 روز استقلال برزیل", (10,12): "🙏 روز بانوی آپارسیدا برزیل", (11,2): "🕯 روز ارواح برزیل"},
"Mexico": {(9,16): "🇲🇽 روز استقلال مکزیک", (11,2): "💀 روز مردگان مکزیک", (11,20): "🇲🇽 روز انقلاب مکزیک"},
"Cuba": {(1,1): "🇨🇺 روز آزادی کوبا"},
"Argentina": {(5,25): "🇦🇷 روز انقلاب آرژانتین", (7,9): "🇦🇷 روز استقلال آرژانتین"},
"Chile": {(9,18): "🇨🇱 روز استقلال شیلی"},
"Colombia": {(7,20): "🇨🇴 روز استقلال کلمبیا"},
"Peru": {(7,28): "🇵🇪 روز استقلال پرو"},
"Australia": {(1,26): "🇦🇺 روز استرالیا", (4,25): "🌺 روز آنزاک استرالیا"},
"Thailand": {(4,6): "👑 روز چاکری تایلند", (4,13): "💦 جشن سونگکران تایلند - سال نو تایلندی", (5,4): "👑 روز تاج‌گذاری تایلند", (8,12): "👩 روز مادر تایلند", (12,5): "👑 روز پدر تایلند", (12,10): "📜 روز قانون اساسی تایلند"},
"Vietnam": {(4,30): "🇻🇳 روز اتحاد ویتنام", (9,2): "🇻🇳 روز ملی ویتنام"},
"Indonesia": {(8,17): "🇮🇩 روز استقلال اندونزی"},
"Malaysia": {(8,31): "🇲🇾 روز ملی مالزی"},
"Singapore": {(8,9): "🇸🇬 روز ملی سنگاپور"},
"Philippines": {(6,12): "🇵🇭 روز استقلال فیلیپین", (8,21): "🕊 روز نینوی آکینو فیلیپین", (8,31): "🏅 روز قهرمانان ملی فیلیپین", (11,30): "🇵🇭 روز بونیفاسیو فیلیپین", (12,30): "🇵🇭 روز ریزال فیلیپین"},
"Pakistan": {(2,5): "🇵🇰 روز کشمیر پاکستان", (3,23): "🇵🇰 روز پاکستان", (5,28): "💥 روز یوم تکبیر پاکستان", (8,14): "🇵🇰 روز استقلال پاکستان", (11,9): "📚 روز اقبال پاکستان", (12,25): "🇵🇰 روز قائداعظم پاکستان"},
"Bangladesh": {(2,21): "🔤 روز زبان مادری بنگلادش", (3,26): "🇧🇩 روز استقلال بنگلادش", (12,16): "🇧🇩 روز پیروزی بنگلادش"},
"Nepal": {(1,11): "🇳🇵 روز وحدت ملی نپال", (4,14): "🎉 سال نوی نپالی", (5,29): "🇳🇵 روز جمهوری نپال"},
"Mongolia": {(7,11): "🏇 جشن نادام مغولستان", (11,26): "🇲🇳 روز جمهوری مغولستان"},
"Saudi Arabia": {(2,22): "🇸🇦 روز تأسیس عربستان", (3,11): "🇸🇦 روز پرچم عربستان", (9,23): "🇸🇦 روز ملی عربستان"},
"UAE": {(12,2): "🇦🇪 روز ملی امارات", (12,3): "🇦🇪 روز ملی امارات"},
"Qatar": {(12,18): "🇶🇦 روز ملی قطر"},
"Egypt": {(1,25): "🇪🇬 روز انقلاب و پلیس مصر", (4,25): "🇪🇬 روز آزادسازی سینا مصر", (6,30): "🇪🇬 روز انقلاب ۳۰ ژوئن مصر", (7,23): "🇪🇬 روز انقلاب ۲۳ ژوئیه مصر", (10,6): "🎖 روز نیروهای مسلح مصر"},
"Iraq": {(1,6): "🪖 روز ارتش عراق", (7,14): "🇮🇶 روز جمهوری عراق", (10,3): "🇮🇶 روز ملی عراق", (12,10): "🎖 روز پیروزی عراق"},
"Afghanistan": {(8,19): "🇦🇫 روز استقلال افغانستان"},
"Tajikistan": {(3,21): "🌸 نوروز تاجیکستان", (9,9): "🇹🇯 روز استقلال تاجیکستان"},
"Uzbekistan": {(3,21): "🌸 نوروز ازبکستان", (9,1): "🇺🇿 روز استقلال ازبکستان"},
"Azerbaijan": {(3,20): "🌸 نوروز آذربایجان", (5,28): "🇦🇿 روز جمهوری آذربایجان", (10,18): "🇦🇿 روز استقلال آذربایجان"},
"Armenia": {(9,21): "🇦🇲 روز استقلال ارمنستان"},
"Georgia": {(5,26): "🇬🇪 روز استقلال گرجستان"},
"Israel": {(5,14): "🇮🇱 روز استقلال اسرائیل"},
"Lebanon": {(11,22): "🇱🇧 روز استقلال لبنان"},
"Syria": {(4,17): "🇸🇾 روز استقلال سوریه"},
"Jordan": {(5,25): "🇯🇴 روز استقلال اردن"},
"Yemen": {(5,22): "🇾🇪 روز وحدت یمن"},
"Libya": {(12,24): "🇱🇾 روز استقلال لیبی"},
"Tunisia": {(3,20): "🇹🇳 روز استقلال تونس"},
"Algeria": {(7,5): "🇩🇿 روز استقلال الجزایر"},
"Morocco": {(11,18): "🇲🇦 روز استقلال مراکش"},
"Nigeria": {(10,1): "🇳🇬 روز استقلال نیجریه"},
"Kenya": {(12,12): "🇰🇪 روز استقلال کنیا"},
"Ethiopia": {(5,28): "🇪🇹 روز ملی اتیوپی"},
"South Africa": {(4,27): "🇿🇦 روز آزادی آفریقای جنوبی"},
"Lithuania": {(2,16): "🇱🇹 روز استقلال لیتوانی"},
"Latvia": {(11,18): "🇱🇻 روز استقلال لتونی"},
"Estonia": {(2,24): "🇪🇪 روز استقلال استونی"},
"Slovakia": {(9,1): "🇸🇰 روز قانون اساسی اسلواکی"},
}
COUNTRY_CODES = {"Iran": "IR", "USA": "US", "France": "FR", "Germany": "DE", "UK": "GB", "Russia": "RU", "China": "CN", "Japan": "JP", "India": "IN", "Turkey": "TR", "Kazakhstan": "KZ", "Italy": "IT", "Spain": "ES", "Netherlands": "NL", "Switzerland": "CH", "Austria": "AT", "Sweden": "SE", "Norway": "NO", "Denmark": "DK", "Finland": "FI", "Canada": "CA", "Brazil": "BR", "Australia": "AU", "UAE": "AE", "Saudi Arabia": "SA", "Qatar": "QA", "Egypt": "EG", "Iraq": "IQ", "Afghanistan": "AF", "Tajikistan": "TJ", "Uzbekistan": "UZ", "Azerbaijan": "AZ", "Armenia": "AM", "Georgia": "GE", "Korea": "KR", "Greece": "GR", "Poland": "PL", "Ukraine": "UA", "Belgium": "BE", "Portugal": "PT", "Ireland": "IE", "Iceland": "IS", "Romania": "RO", "Hungary": "HU", "Czech": "CZ", "Croatia": "HR", "Serbia": "RS", "Bulgaria": "BG", "Mexico": "MX", "Argentina": "AR", "Chile": "CL", "Colombia": "CO", "Peru": "PE", "Cuba": "CU", "Vietnam": "VN", "Thailand": "TH", "Indonesia": "ID", "Malaysia": "MY", "Singapore": "SG", "Philippines": "PH", "Pakistan": "PK", "Nepal": "NP", "Mongolia": "MN", "Israel": "IL", "Lebanon": "LB", "Syria": "SY", "Jordan": "JO", "Yemen": "YE", "Libya": "LY", "Tunisia": "TN", "Algeria": "DZ", "Morocco": "MA", "Nigeria": "NG", "Kenya": "KE", "Ethiopia": "ET", "South Africa": "ZA", "Lithuania": "LT", "Latvia": "LV", "Estonia": "EE", "Slovakia": "SK", "Bangladesh": "BD"}
HIJRI_OCCASIONS = {(1,9): "🏴 تاسوعا - روز نهم محرم", (1,10): "🏴 عاشورا - روز دهم محرم - شهادت امام حسین (ع)", (1,1): "🌙 اول محرم - آغاز سال هجری قمری", (2,28): "🏴 رحلت پیامبر اسلام (ص) - ۲۸ صفر", (3,12): "🌙 میلاد پیامبر اسلام (ص) - ۱۲ ربیع‌الاول (اهل سنت)", (3,17): "🌙 میلاد پیامبر اسلام (ص) - ۱۷ ربیع‌الاول (شیعه)", (7,27): "🌙 مبعث پیامبر اسلام (ص) - ۲۷ رجب", (8,15): "🌙 نیمه شعبان - میلاد امام زمان (عج)", (9,1): "🌙 اول ماه رمضان - آغاز روزه", (9,19): "🌙 شب قدر - ۱۹ رمضان", (9,21): "🌙 شب قدر - ۲۱ رمضان", (9,23): "🌙 شب قدر - ۲۳ رمضان", (10,1): "🎉 عید فطر - اول شوال", (12,10): "🎉 عید قربان - دهم ذی‌الحجه", (12,18): "🌙 عید غدیر خم - ۱۸ ذی‌الحجه"}
WEEKDAYS_FA = {"Monday": "دوشنبه", "Tuesday": "سه‌شنبه", "Wednesday": "چهارشنبه", "Thursday": "پنجشنبه", "Friday": "جمعه", "Saturday": "شنبه", "Sunday": "یکشنبه"}
MONTHS_FA = {1: "ژانویه", 2: "فوریه", 3: "مارس", 4: "آوریل", 5: "مه", 6: "ژوئن", 7: "ژوئیه", 8: "اوت", 9: "سپتامبر", 10: "اکتبر", 11: "نوامبر", 12: "دسامبر"}
COUNTRY_FA = {"ایران": "Iran", "آلمان": "Germany", "آلماتی": "Kazakhstan", "قزاقستان": "Kazakhstan", "فرانسه": "France", "پاریس": "France", "انگلیس": "UK", "انگلستان": "UK", "لندن": "UK", "آمریکا": "USA", "ترکیه": "Turkey", "آنکارا": "Turkey", "استانبول": "Turkey", "روسیه": "Russia", "مسکو": "Russia", "چین": "China", "پکن": "China", "ژاپن": "Japan", "توکیو": "Japan", "هند": "India", "دهلی": "India", "عراق": "Iraq", "افغانستان": "Afghanistan", "تاجیکستان": "Tajikistan", "ازبکستان": "Uzbekistan", "آذربایجان": "Azerbaijan", "باکو": "Azerbaijan", "ارمنستان": "Armenia", "گرجستان": "Georgia", "دبی": "UAE", "امارات": "UAE", "عربستان": "Saudi Arabia", "قطر": "Qatar", "کویت": "Kuwait", "بحرین": "Bahrain", "عمان": "Oman", "مصر": "Egypt", "ایتالیا": "Italy", "اسپانیا": "Spain", "هلند": "Netherlands", "سوئیس": "Switzerland", "اتریش": "Austria", "سوئد": "Sweden", "نروژ": "Norway", "دانمارک": "Denmark", "فنلاند": "Finland", "کانادا": "Canada", "برزیل": "Brazil", "استرالیا": "Australia", "کره": "Korea", "کره جنوبی": "Korea", "ویتنام": "Vietnam", "تایلند": "Thailand", "اندونزی": "Indonesia", "مالزی": "Malaysia", "سنگاپور": "Singapore", "فیلیپین": "Philippines", "پاکستان": "Pakistan", "بنگلادش": "Bangladesh", "نپال": "Nepal", "مغولستان": "Mongolia", "اسرائیل": "Israel", "فلسطین": "Palestine", "لبنان": "Lebanon", "سوریه": "Syria", "اردن": "Jordan", "یمن": "Yemen", "لیبی": "Libya", "تونس": "Tunisia", "الجزایر": "Algeria", "مراکش": "Morocco", "نیجریه": "Nigeria", "کنیا": "Kenya", "اتیوپی": "Ethiopia", "آفریقای جنوبی": "South Africa", "آرژانتین": "Argentina", "شیلی": "Chile", "کلمبیا": "Colombia", "پرو": "Peru", "مکزیک": "Mexico", "کوبا": "Cuba", "یونان": "Greece", "لهستان": "Poland", "اوکراین": "Ukraine", "بلژیک": "Belgium", "پرتغال": "Portugal", "ایرلند": "Ireland", "ایسلند": "Iceland", "رومانی": "Romania", "مجارستان": "Hungary", "چک": "Czech", "اسلواکی": "Slovakia", "کرواسی": "Croatia", "صربستان": "Serbia", "بلغارستان": "Bulgaria", "لیتوانی": "Lithuania", "لتونی": "Latvia", "استونی": "Estonia"}
def get_api_holidays(country_en, y, m, d):
    cc = COUNTRY_CODES.get(country_en)
    if not cc: return []
    try:
        data = fetch_json_retry(f"https://date.nager.at/api/v3/PublicHolidays/{y}/{cc}", tries=2)
        if not data: return []
        today_str = f"{y:04d}-{m:02d}-{d:02d}"
        out = []
        for h in data:
            if h.get("date") == today_str:
                name = h.get("localName") or h.get("name") or ""
                out.append(f"🏛 تعطیل رسمی: {name}")
        return out
    except Exception as e: print(f"Nager holidays error: {e}"); return []
def get_hijri_occasions(y, m, d):
    try:
        data = fetch_json_retry(f"https://api.aladhan.com/v1/gToH/{d:02d}-{m:02d}-{y}", tries=2)
        if not data: return [], None
        hijri = data.get("data", {}).get("hijri", {})
        h_day = int(hijri.get("day", "0") or 0); h_month = int(hijri.get("month", {}).get("number", "0") or 0); h_year = hijri.get("year", ""); h_month_name = hijri.get("month", {}).get("ar", "")
        occ = HIJRI_OCCASIONS.get((h_month, h_day)); info = f"{h_day} {h_month_name} {h_year} قمری"
        return ([occ] if occ else []), info
    except Exception as e: print(f"Hijri error: {e}"); return [], None
def get_date_info(text):
    country_en = "Iran"; country_fa = "ایران"; lat, lon = CITIES["تهران"]
    for fa_name, en_name in COUNTRY_FA.items():
        if fa_name in text: country_fa = fa_name; country_en = en_name; break
    if country_fa in CITIES: lat, lon = CITIES[country_fa]
    else:
        geo = geocode_city(country_fa)
        if geo: lat, lon = geo["lat"], geo["lon"]
    try:
        data = fetch_json_retry("https://timeapi.io/api/Time/current/coordinate", params={"latitude": lat, "longitude": lon}, tries=3)
        if not data: return None
        dt_str = data.get("dateTime", ""); day_of_week = data.get("dayOfWeek", "")
        date_part = dt_str.split("T")[0] if "T" in dt_str else ""; time_part = dt_str.split("T")[1][:5] if "T" in dt_str else ""
        y, m, d = [int(x) for x in date_part.split("-")] if date_part else (0,0,0)
        wd_fa = WEEKDAYS_FA.get(day_of_week, day_of_week); month_fa = MONTHS_FA.get(m, "")
        out = f"📅 امروز در {country_fa}:\n\n🗓 تاریخ میلادی: {wd_fa} {d} {month_fa} {y}\n🕐 ساعت: {time_part}"
        if HAS_JDATETIME and y:
            try:
                jd = jdatetime.date.fromgregorian(day=d, month=m, year=y)
                out += f"\n🇮🇷 تاریخ شمسی: {jd.day} {jd.j_months_fa[jd.month-1]} {jd.year}"
            except Exception as e: print(f"Jalali error: {e}")
        fixed_list = []
        g = GLOBAL_FIXED.get((m, d))
        if g: fixed_list.append(g)
        c_nat = COUNTRY_NATIONAL_DAYS.get(country_en, {}).get((m, d))
        if c_nat: fixed_list.append(c_nat)
        if country_en == "Iran":
            ir = IRAN_FIXED.get((m, d))
            if ir and ir not in fixed_list: fixed_list.append(ir)
        api_hols = get_api_holidays(country_en, y, m, d)
        for h in api_hols:
            if h not in fixed_list: fixed_list.append(h)
        hijri_occs, hijri_info = get_hijri_occasions(y, m, d)
        if hijri_info: out += f"\n🌙 تاریخ قمری: {hijri_info}"
        for h in hijri_occs:
            if h not in fixed_list: fixed_list.append(h)
        if fixed_list: out += f"\n\n🎊 مناسبت امروز:\n" + "\n".join(fixed_list)
        try:
            resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": "تو متخصص تاریخ و مناسبت‌ها هستی. فقط مناسبت‌های واقعی و دقیق امروز رو بگو. اگه مناسبتی نیست، بگو امروز مناسبت خاصی نیست. کوتاه و فارسی."}, {"role": "user", "content": f"امروز {d} {month_fa} {y} میلادی در کشور {country_fa} ({country_en}) چه مناسبت‌های قمری، مذهبی، عزاداری، تاریخی یا جشن محلی هست؟ مثلا تاسوعا، عاشورا، عید فطر، عید قربان، اول ماه رمضان، شب قدر، میلاد پیامبر، عید پاک (ایستر)، روز شکرگزاری، جشن‌های محلی و قومی اون کشور. فقط اگه امروز دقیقا همون روزه، بگو. اگه نیست، الکی نگو. حداکثر ۳ تا، هر کدوم ۱ خط."}])
            occ_text = resp.choices[0].message.content.strip()
            if occ_text and "مناسبت خاصی نیست" not in occ_text:
                out += f"\n\n🎉 مناسبت‌های مذهبی / محلی امروز در {country_fa}:\n{occ_text}"
            elif not fixed_list:
                out += f"\n\n🎉 امروز در {country_fa} مناسبت خاصی نیست."
        except Exception as e: print(f"Occasions error: {e}")
        return out
    except Exception as e: print(f"Date error: {e}"); return None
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
    await update.message.reply_text("سلام شاهرخ! حافظه فعاله! ویس هم میفهمم! عکس به هر زبانی بفرست - همه رو میخونم و به فارسی میگم یعنی چی! هوای هر شهری، ساعت هر شهری، تاریخ و مناسبت‌های همه کشورها رو هم بگو!")

async def process_text(text, update, context):
    try:
        urls = re.findall(r'https?://[^\s]+', text)
        extra = ""
        is_analyze = any(k in text for k in ["تحلیل", "آنالیز", "بررسی", "analyze", "تحلیل کن"])
        is_music = any(k in text for k in ["آهنگ", "موزیک", "ترانه", "music", "song", "دانلود", "آهنگ چیه"])
        is_weather = any(k in text for k in ["هوا", "آب و هوا", "آب‌وهوا", "weather", "هوای", "بارون", "باران", "دمای", "وضعیت", "پیش‌بینی", "پیشبینی", "ابری", "بارونی", "سرده", "گرمه", "مه هست", "آفتابیه", "آفتابی", "برفه", "برفیه"])
        is_time = ("ساعت" in text or "time" in text.lower() or "الان چنده" in text or "الان ساعت" in text)
        is_date = any(k in text for k in ["مناسبت", "چه روزیه", "چه روزی", "تاریخ امروز", "امروز چه", "جشن", "روز ملی", "تاریخ چنده", "امروز چنده", "چه خبره", "مناسبت امروز", "عید", "تاسوعا", "عاشورا", "نوروز", "یلدا", "کوروش"])
        tr = detect_translate(text)
        if tr and not urls:
            target, to_translate = tr
            if to_translate:
                await update.message.reply_text(f"دارم به {target} ترجمه میکنم...")
                resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": TRANSLATE_PROMPT}, {"role": "user", "content": f"Translate this text to {target}. Only output the translation:\n\n{to_translate}"}])
                ans = resp.choices[0].message.content.strip()
                history = get_history(context); history.append({"role": "user", "content": f"ترجمه به {target}: {to_translate}"}); history.append({"role": "assistant", "content": ans}); context.user_data["last_q"] = to_translate; context.user_data["last_a"] = ans
                await send_long(update.message, ans, reply_markup=get_keyboard()); return
        multi = [x for x in [is_date, is_time, is_weather] if x]
        if len(multi) >= 2 and not urls:
            await update.message.reply_text("چند تا سوال پرسیدی، دارم همه رو چک میکنم... ⏳")
            parts = []
            if is_date:
                d = get_date_info(text)
                if d: parts.append(d)
                else: parts.append("❌ نتونستم تاریخ رو بگیرم، یه بار دیگه بگو: امروز در ایران چه مناسبتیه؟")
            if is_time:
                t = get_time(text)
                if t: parts.append(t)
                else: parts.append("❌ نتونستم ساعت رو بگیرم، یه بار دیگه بگو: آلماتی الان چنده؟")
            if is_weather:
                w = get_weather(text)
                if w: parts.append(w)
                else: parts.append("❌ نتونستم هوا رو بگیرم، یه بار دیگه بگو: هوای آلماتی چطوره؟")
            if parts: await send_long(update.message, "\n\n---\n\n".join(parts), reply_markup=get_keyboard()); return
            else: await update.message.reply_text("نتونستم جواب بدم، دونه دونه بفرست!"); return
        if is_date and not urls:
            await update.message.reply_text("دارم تاریخ و مناسبت‌های امروز رو چک میکنم... 📅")
            d = get_date_info(text)
            if d: await send_long(update.message, d, reply_markup=get_keyboard()); return
            else: await update.message.reply_text("نتونستم تاریخ رو بگیرم، یه بار دیگه بگو: امروز در ایران چه مناسبتیه؟"); return
        if is_time and not urls:
            _found = find_city(text); _city_preview = _found[0] if _found else "تهران"
            await update.message.reply_text(f"دارم ساعت {_city_preview} رو چک میکنم... 🕐")
            t = get_time(text)
            if t: await send_long(update.message, t, reply_markup=get_keyboard()); return
            else: await update.message.reply_text("نتونستم ساعت رو بگیرم، یه بار دیگه بگو: ساعت آلمان چنده؟"); return
        if is_weather and not urls:
            _found = find_city(text); _city_preview = _found[0] if _found else "تهران"
            await update.message.reply_text(f"دارم هوای {_city_preview} رو چک میکنم...")
            w = get_weather(text)
            if w: await send_long(update.message, w, reply_markup=get_keyboard()); return
            else: await update.message.reply_text("نتونستم هوا رو بگیرم، یه بار دیگه بگو: هوای تهران فردا چطوره؟"); return
        if is_music and not urls:
            await update.message.reply_text("دارم تو Spotify سرچ میکنم... 🎵⚡")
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
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text(f"⛔ این ربات خصوصیه. آیدی تو: {update.effective_user.id}"); return
    try:
        await update.message.reply_text("دارم عکست رو میخونم... 📷")
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        path = "photo.jpg"
        await file.download_to_drive(path)
        txt = ocr_photo(path)
        try: os.remove(path)
        except: pass
        if not txt: await update.message.reply_text("هیچی تو عکس پیدا نکردم! 😅"); return
        await update.message.reply_text(f"📝 تو عکس نوشته:\n\n{txt}")
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": "تو مترجم هستی. متن عکس رو به فارسی روان ترجمه کن و بگو یعنی چی. کوتاه و واضح."}, {"role": "user", "content": txt}])
        ans = resp.choices[0].message.content
        await send_long(update.message, f"🇮🇷 به فارسی یعنی:\n\n{ans}", reply_markup=get_keyboard())
    except Exception as e: await update.message.reply_text(f"خطا در عکس: {e}")

async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text(f"⛔ این ربات خصوصیه. آیدی تو: {update.effective_user.id}"); return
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
    err = str(context.error)
    if "Conflict" in err or "terminated by other" in err:
        print("Conflict: نسخه قدیمی هنوز روشنه، صبر میکنم تا بمیره..."); return
    print(f"Bot error: {err}")
app = Application.builder().token(TOKEN).build()
app.add_error_handler(on_error)
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
app.add_handler(MessageHandler(filters.VOICE, voice_handler))
app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
app.add_handler(CallbackQueryHandler(button_click))

if __name__ == "__main__":
    asyncio.set_event_loop(asyncio.new_event_loop())
    app.run_polling(drop_pending_updates=True, allowed_updates=["message", "callback_query"], poll_interval=2.0, timeout=30)
