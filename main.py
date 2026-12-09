import os, threading, asyncio, re, requests, base64, time, hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq

TOKEN = os.getenv("TELEGRAM_TOKEN")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
ALLOWED_USER_ID = 116430854
VT_API_KEY = os.getenv("VT_API_KEY", "")

# ---------- VirusTotal ----------
def vt_headers():
    return {"x-apikey": VT_API_KEY}
def vt_format_stats(stats):
    mal = stats.get("malicious", 0); susp = stats.get("suspicious", 0); harmless = stats.get("harmless", 0); undet = stats.get("undetected", 0); timeout = stats.get("timeout", 0)
    total = mal + susp + harmless + undet + timeout
    if mal > 0: verdict = "🚨 خطرناک! این لینک / فایل آلوده‌ست! بازش نکن!"
    elif susp > 0: verdict = "⚠️ مشکوک! با احتیاط باز کن!"
    else: verdict = "✅ تمیز به نظر میاد! هیچ آنتی‌ویروسی چیزی پیدا نکرد."
    return f"{verdict}\n\n📊 نتایج اسکن (از {total} موتور آنتی‌ویروس):\n🔴 مخرب: {mal}\n🟠 مشکوک: {susp}\n🟢 سالم: {harmless}\n⚪ پیدا نکرد: {undet}"
def vt_scan_url(url):
    if not VT_API_KEY: return "❌ کلید VirusTotal تنظیم نشده! توی رندر بذار: VT_API_KEY"
    try:
        r = requests.post("https://www.virustotal.com/api/v3/urls", headers=vt_headers(), data={"url": url}, timeout=20)
        if r.status_code not in (200, 201): return f"❌ خطا در ارسال لینک به VirusTotal: {r.status_code}"
        analysis_id = r.json().get("data", {}).get("id", "")
        for _ in range(8):
            time.sleep(5)
            r2 = requests.get(f"https://www.virustotal.com/api/v3/analyses/{analysis_id}", headers=vt_headers(), timeout=20)
            if r2.status_code != 200: continue
            attrs = r2.json().get("data", {}).get("attributes", {})
            if attrs.get("status") == "completed":
                return f"🔍 اسکن لینک تموم شد:\n🔗 {url}\n\n" + vt_format_stats(attrs.get("stats", {}))
        return "⏳ اسکن هنوز تموم نشده، ۱ دقیقه دیگه دوباره بگو: اسکن کن " + url
    except Exception as e: return f"خطا در اسکن لینک: {e}"
def vt_check_by_hash(sha256, filename="file"):
    if not VT_API_KEY: return None
    try:
        r = requests.get(f"https://www.virustotal.com/api/v3/files/{sha256}", headers=vt_headers(), timeout=20)
        if r.status_code == 404: return None
        if r.status_code != 200: return None
        attrs = r.json().get("data", {}).get("attributes", {})
        stats = attrs.get("last_analysis_stats", {})
        if not stats: return None
        return f"🔍 نتیجه اسکن از روی اثر انگشت فایل (بدون آپلود):\n📁 {filename}\n🔑 SHA256: {sha256[:16]}...\n\n" + vt_format_stats(stats) + "\n\n💡 این فایل قبلا توسط یکی دیگه توی VirusTotal اسکن شده بود، پس بدون آپلود نتیجه رو گرفتم!"
    except Exception as e:
        print(f"Hash check error: {e}"); return None
def vt_scan_file(path, filename="file"):
    if not VT_API_KEY: return "❌ کلید VirusTotal تنظیم نشده! توی رندر بذار: VT_API_KEY"
    try:
        try:
            h = hashlib.sha256()
            with open(path, "rb") as hf:
                for chunk in iter(lambda: hf.read(8192), b""):
                    h.update(chunk)
            sha = h.hexdigest()
            r0 = requests.get(f"https://www.virustotal.com/api/v3/files/{sha}", headers=vt_headers(), timeout=20)
            if r0.status_code == 200:
                attrs0 = r0.json().get("data", {}).get("attributes", {})
                stats0 = attrs0.get("last_analysis_stats", {})
                if stats0:
                    return f"🔍 اسکن فایل تموم شد (نتیجه آماده از قبل بود!):\n📁 {filename}\n\n" + vt_format_stats(stats0)
        except Exception as e:
            print(f"VT hash lookup error: {e}")
        size = os.path.getsize(path)
        size_mb = size / (1024 * 1024)
        if size > 32 * 1024 * 1024:
            h = hashlib.sha256()
            with open(path, "rb") as ff:
                while True:
                    chunk = ff.read(8 * 1024 * 1024)
                    if not chunk: break
                    h.update(chunk)
            sha = h.hexdigest()
            by_hash = vt_check_by_hash(sha, filename)
            if by_hash: return by_hash
            return (f"📁 فایلت {size_mb:.1f} مگابایته - خیلی بزرگه!\n\n❌ خودم نمی‌تونم آپلودش کنم، چون:\n• خود VirusTotal نسخه رایگان فقط تا ۳۲ مگ آپلود قبول می‌کنه\n• خود تلگرام هم به ربات‌ها اجازه دانلود بیشتر از ۲۰ مگ رو نمیده\n\n✅ ولی این کار رو کردم:\n• اثر انگشت فایلت رو گرفتم و توی VirusTotal چک کردم\n• متاسفانه هنوز هیچ‌کس این فایل رو توی VirusTotal اسکن نکرده\n\n🔑 اثر انگشت فایل (SHA256):\n`{sha}`\n\n👉 چیکار کنی؟\n1. برو توی سایت virustotal.com و خودت فایل رو آپلود کن (اونجا تا ۶۵۰ مگ قبول می‌کنه)\n2. یا لینک دانلود همین فایل رو بفرست توی ربات، تا لینکش رو اسکن کنم")
        with open(path, "rb") as f:
            r = requests.post("https://www.virustotal.com/api/v3/files", headers=vt_headers(), files={"file": (filename, f)}, timeout=60)
        if r.status_code not in (200, 201): return f"❌ خطا در ارسال فایل به VirusTotal: {r.status_code}"
        analysis_id = r.json().get("data", {}).get("id", "")
        for _ in range(12):
            time.sleep(10)
            r2 = requests.get(f"https://www.virustotal.com/api/v3/analyses/{analysis_id}", headers=vt_headers(), timeout=20)
            if r2.status_code != 200: continue
            attrs = r2.json().get("data", {}).get("attributes", {})
            if attrs.get("status") == "completed":
                return f"🔍 اسکن فایل تموم شد:\n📁 {filename}\n\n" + vt_format_stats(attrs.get("stats", {}))
        return "⏳ اسکن فایل هنوز تموم نشده (فایل‌های ZIP بزرگ دیرتر تموم میشن). ۱ دقیقه دیگه دوباره همین فایل رو بفرست تا نتیجه آماده رو بگیرم."
    except Exception as e: return f"خطا در اسکن فایل: {e}"
FILE_EXTS = (".apk", ".exe", ".msi", ".dmg", ".ipa", ".zip", ".rar", ".7z", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".mp3", ".mp4", ".mkv", ".bat", ".scr", ".jar", ".iso", ".tar", ".gz")
def is_file_url(url):
    low = url.lower().split("?")[0].split("#")[0]
    return low.endswith(FILE_EXTS)
def vt_scan_link_file(url):
    try:
        head = requests.head(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15, allow_redirects=True)
        clen = head.headers.get("Content-Length")
        if clen:
            size_mb = int(clen) / (1024 * 1024)
            if size_mb > 32:
                return (f"📥 لینک فایل رو چک کردم: حجمش {size_mb:.1f} مگابایته!\n❌ برای آپلود به VirusTotal خیلی بزرگه (سقف رایگان ۳۲ مگه)\n✅ ولی اسکن خود لینک که بالا انجام شد معتبره!\n👉 برای اسکن خود فایل، برو توی virustotal.com و فایل رو خودت آپلود کن (اونجا تا ۶۵۰ مگ قبول می‌کنه)")
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30, stream=True)
        if r.status_code != 200: return None
        ctype = r.headers.get("Content-Type", "").lower()
        if "text/html" in ctype and not is_file_url(url): return None
        content = b""
        for chunk in r.iter_content(chunk_size=1024*1024):
            if not chunk: continue
            content += chunk
            if len(content) > 32 * 1024 * 1024: return "❌ فایل لینک بزرگ‌تر از ۳۲ مگابایته! اسکن لینک بالا معتبره."
        fname = url.split("/")[-1].split("?")[0] or "downloaded_file"
        path = f"link_{fname}"
        with open(path, "wb") as f: f.write(content)
        res = vt_scan_file(path, fname)
        try: os.remove(path)
        except: pass
        return f"📥 فایل رو از روی لینک دانلود کردم و اسکن کردم:\n{res}"
    except Exception as e:
        print(f"Link file scan error: {e}"); return None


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

# ---------- مبدل ریال <-> تومان (مثل سایت kitset.ir) ----------
# فرمول درست: 1 تومان = 10 ریال | 1 ریال = 0.1 تومان
# نکته: خود سایت توی متنش فرمول رو برعکس نوشته! ولی ابزار سایت درسته. ما فرمول درست رو می‌ذاریم!
def fa_num_to_words(n):
    try:
        n = int(n)
    except: return ""
    if n == 0: return "صفر"
    if n < 0: return "منفی " + fa_num_to_words(-n)
    ones = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه"]
    tens = ["", "ده", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
    teens = ["ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"]
    hundreds = ["", "یکصد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]
    scales = ["", "هزار", "میلیون", "میلیارد", "تریلیون"]
    def three_digits(num):
        h = num // 100; t = (num % 100) // 10; o = num % 10
        parts = []
        if h: parts.append(hundreds[h])
        if t == 1: parts.append(teens[o])
        else:
            if t: parts.append(tens[t])
            if o: parts.append(ones[o])
        return " و ".join(parts)
    groups = []
    tmp = n
    while tmp > 0:
        groups.append(tmp % 1000); tmp //= 1000
    out = []
    for i, g in enumerate(groups):
        if g == 0: continue
        w = three_digits(g)
        if i == 0: out.append(w)
        elif g == 1 and i == 1: out.append("هزار")
        else: out.append(w + " " + scales[i] if w else scales[i])
    return " و ".join(reversed(out))


# ---------- حروف <-> عدد (برعکس مبدل بالا) ----------
FA_WORD_NUM = {"یک":1,"دو":2,"سه":3,"چهار":4,"پنج":5,"شش":6,"هفت":7,"هشت":8,"نه":9,"ده":10,"یازده":11,"دوازده":12,"سیزده":13,"چهارده":14,"پانزده":15,"شانزده":16,"هفده":17,"هجده":18,"نوزده":19,"بیست":20,"سی":30,"چهل":40,"پنجاه":50,"شصت":60,"هفتاد":70,"هشتاد":80,"نود":90,"صد":100,"یکصد":100,"دویست":200,"سیصد":300,"چهارصد":400,"پانصد":500,"ششصد":600,"هفتصد":700,"هشتصد":800,"نهصد":900,"هزار":1000,"میلیون":1000000,"میلیارد":1000000000,"تریلیون":1000000000000,"میلیارد":1000000000}
FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹","0123456789")
def fa_words_to_num(text):
    toks = re.findall(r'[\u0600-\u06FF]+', text)
    vals = [FA_WORD_NUM.get(t) for t in toks if t != "و"]
    vals = [v for v in vals if v is not None]
    if not vals: return None
    result = 0; current = 0
    for v in vals:
        if v >= 1000:
            if current == 0: current = 1
            current *= v; result += current; current = 0
        else: current += v
    return result + current
def convert_words_or_number(text):
    low = text
    # حالت 1: "پانصد هزار ریال را به عدد بنویس" -> عدد
    if "به عدد" in low:
        unit = "ریال" if "ریال" in low else ("تومان" if ("تومان" in low or "تومن" in low) else "")
        num = fa_words_to_num(low)
        if num is not None and unit:
            return f"🔢 تبدیل حروف به عدد\n\n📝 {low.strip()}\n= {num:,} {unit}\n\n💡 بدون Groq، با فرمول دقیق حساب شد!"
        if num is not None:
            # واحد نگفتی! مثل سایت، هر دو رو میگم تا اشتباه نشه!
            return (f"🔢 تبدیل حروف به عدد\n\n📝 {low.strip()}\n\n"
                    f"⚠️ واحد رو نگفتی! پس هر دو رو میگم:\n\n"
                    f"💰 اگه منظورت تومانه:\n= {num:,} تومان (= {num*10:,} ریال)\n\n"
                    f"💰 اگه منظورت ریاله:\n= {num:,} ریال (= {num//10 if num%10==0 else num/10:,} تومان)\n\n"
                    f"👉 دفعه بعد بگو: ... تومان به عدد / ... ریال به عدد")
        return None
    # حالت 2: "500 میلیون تومان به حروف بنویس" / "500000 به حروف"
    if "به حروف" in low:
        m = re.search(r'([\d,،۰-۹]+)\s*(میلیارد|تریلیون|میلیون|هزار)?', low)
        if not m: return None
        base = int(m.group(1).replace(",","").replace("،","").translate(FA_DIGITS))
        scale_word = m.group(2) or ""
        mult = {"هزار":1000,"میلیون":1000000,"میلیارد":1000000000,"تریلیون":1000000000000}.get(scale_word,1)
        total = base * mult
        unit = "ریال" if "ریال" in low else ("تومان" if ("تومان" in low or "تومن" in low) else "")
        if not unit:
            # واحد نگفتی! مثل سایت اصلی که گزینه انتخاب داره، هر دو رو میگم!
            words = fa_num_to_words(total)
            return (f"📝 تبدیل عدد به حروف\n\n"
                    f"💰 {total:,}\n\n"
                    f"⚠️ واحد رو نگفتی! پس هر دو رو میگم:\n\n"
                    f"💵 اگه منظورت تومانه:\n= {words} تومان\n(= {total*10:,} ریال)\n\n"
                    f"💵 اگه منظورت ریاله:\n= {words} ریال\n(= {total//10 if total%10==0 else total/10:,} تومان)\n\n"
                    f"👉 دفعه بعد بگو:\n• 500000000 تومان به حروف بنویس\n• 500000000 ریال به حروف بنویس")
        return f"📝 تبدیل عدد به حروف\n\n💰 {total:,} {unit}\n= {fa_num_to_words(total)} {unit}\n\n💡 بدون Groq، با فرمول دقیق حساب شد!"
    return None

def convert_currency(text):
    # الگوها: "تبدیل 50000 تومان به ریال" / "50000 تومان" / "5000 ریال به تومان"
    m = re.search(r'([\d,،۰-۹]+)\s*(تومان|تومن|تومان|ریال)', text)
    if not m: return None
    fa_digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
    num_str = m.group(1).replace(",", "").replace("،", "").translate(fa_digits)
    try: num = int(num_str)
    except: return None
    src = m.group(2)
    is_toman = src in ("تومان", "تومن")
    # جهت: اگه "به ریال" گفته، تومان->ریال؛ اگه "به تومان" گفته، ریال->تومان؛ اگه نگفته، حدس بزن
    if "به ریال" in text: to_rial = True
    elif "به تومان" in text or "به تومن" in text: to_rial = False
    else: to_rial = is_toman  # "50000 تومان" یعنی به ریال تبدیل کن
    if to_rial:
        res = num * 10
        return (f"💱 تبدیل تومان به ریال\n\n"
                f"💰 {num:,} تومان\n"
                f"= {res:,} ریال\n\n"
                f"📝 به حروف: {fa_num_to_words(res)} ریال\n\n"
                f"💡 فرمول: تومان × 10 = ریال")
    else:
        if num % 10 == 0: res_str = f"{num//10:,}"
        else: res_str = f"{num/10:,.1f}"
        res_int = num // 10
        return (f"💱 تبدیل ریال به تومان\n\n"
                f"💰 {num:,} ریال\n"
                f"= {res_str} تومان\n\n"
                f"📝 به حروف: {fa_num_to_words(res_int)} تومان\n\n"
                f"💡 فرمول: ریال ÷ 10 = تومان")

THINK_PROMPT = """تو دستیار متفکر شاهرخ هستی. مثل یه فیلسوف، دانشمند و تحلیلگر عمیق فکر کن.
قوانین:
1. اول مسئله رو تجزیه کن: دقیقا سوال چیه؟
2. از 3 زاویه نگاه کن: موافق، مخالف، بی‌طرف
3. مغالطه‌ها و فرض‌های پنهان رو پیدا کن
4. اگه ریاضی/علمیه، قدم به قدم با فرمول و مثال حل کن
5. اگه فلسفی/اجتماعی/سیاسیه، هر دو طرف رو منصفانه بگو، بعد نظر خودت رو با دلیل بگو
6. اگه مطمئن نیستی، بگو "مطمئن نیستم" - دروغ نساز!
7. آخرش یه نتیجه‌گیری کوتاه بده
فارسی، عمیق ولی واضح بنویس. الکی طولانی نکن."""

DEBATE_PROMPT = """تو یه تحلیلگر بی‌طرف هستی. موضوع رو از 2 طرف کامل تحلیل کن:
✅ طرف موافق: 3 دلیل قوی
❌ طرف مخالف: 3 دلیل قوی
⚖️ قضاوت تو: کدوم قوی‌تره و چرا؟
فارسی و منصفانه بنویس."""

SYSTEM_PROMPT = "تو دستیار سریع هستی، ربات تلگرامی شاهرخ، با مدل openai/gpt-oss-20b روی Groq. همیشه فارسی، کوتاه و دوستانه جواب بده. صاحب تو شاهرخ هست. هیچ وقت نگو ChatGPT هستی."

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
        result = f"عنوان صفحه: {title}\n\n" + clean[:3000]
        if download_links:
            result += "\n\n[لینک های دانلود پیدا شده]:\n" + "\n".join(download_links)
        return result
    except Exception as e:
        return f"نتونستم سایت رو باز کنم: {e}"

def get_keyboard():
    kb = [
        [InlineKeyboardButton("💱 تومان ↔ ریال", callback_data="convert"), InlineKeyboardButton("🧠 عمیق فکر کن", callback_data="think"), InlineKeyboardButton("⚖️ از 2 طرف ببین", callback_data="debate")],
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
    await update.message.reply_text("سلام شاهرخ! 🤖🧠\nحافظه فعاله!\nحالا ویس هم میفهمم! 🎤\nموزیک رو با موتور Spotify پیدا میکنم! 🎵\nکافیه بگی: آهنگ + اسم آهنگ")

async def process_text(text, update, context):
    try:
        urls = re.findall(r'https?://[^\s]+', text)
        extra = ""
        is_analyze = any(k in text for k in ["تحلیل", "آنالیز", "بررسی", "analyze", "تحلیل کن"])
        is_music = any(k in text for k in ["آهنگ", "موزیک", "ترانه", "music", "song", "دانلود", "آهنگ چیه"])

        # حروف <-> عدد: اول این رو چک کن (دقیق، بدون Groq)
        if ("به عدد" in text or "به حروف" in text) and ("تومان" in text or "تومن" in text or "ریال" in text or re.search(r'[\d۰-۹]', text)):
            conv2 = convert_words_or_number(text)
            if conv2:
                await send_long(update.message, conv2, reply_markup=get_keyboard())
                return
        # مبدل ریال/تومان: سریع، بدون Groq، بدون فشار - قبل از همه!
        if any(k in text for k in ["تومان", "تومن", "ریال"]) and re.search(r'[\d۰-۹]', text):
            conv = convert_currency(text)
            if conv:
                await send_long(update.message, conv, reply_markup=get_keyboard())
                return
        if is_music and not urls:
            await update.message.reply_text("دارم تو Spotify سرچ میکنم... 🎵⚡")
            music_result = search_music(text)
            if music_result:
                await send_long(update.message, music_result, reply_markup=get_keyboard())
                return

        if urls:
            if not is_music:
                await update.message.reply_text("لینک رو گرفتم! دارم با VirusTotal اسکن میکنم... 🔍🦠\nممکنه ۳۰ ثانیه طول بکشه...")
                vt_res = vt_scan_url(urls[0])
                if "t.me" not in urls[0] and "telegram" not in urls[0]:
                    file_res = vt_scan_link_file(urls[0])
                    if file_res and "کلید VirusTotal" not in file_res:
                        vt_res = vt_res + f"\n\n---\n\n{file_res}"
                else:
                    vt_res = vt_res + "\n\n💡 اگه این پست تلگرام خودش یه فایله (مثلا یه برنامه یا PDF)، خود اون پیام فایل رو فوروارد کن توی ربات تا خود فایل رو هم اسکن کنم! فوروارد کردن فقط متن + لینک، فایل رو نمیاره!"
                await send_long(update.message, vt_res, reply_markup=get_keyboard())
                text_no_url = re.sub(r'https?://\S+', '', text).strip()
                is_question = any(k in text for k in ["?", "؟", "چطور", "چگونه", "چیه", "چیست", "نصب کنم", "نصبش کنم", "راهنمایی", "کمک", "تحلیل", "بررسی", "توضیح بده", "آموزش"])
                if not is_analyze and not is_question and len(text_no_url) < 120:
                    return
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

        is_think = any(k in text for k in ["عمیق فکر کن", "متفکر", "عمیق فکر", "فلسفه", "فلسفی", "منطق", "مغالطه", "تحلیل عمیق", "از دو طرف", "از 2 طرف", "دو طرفه"])
        is_debate = any(k in text for k in ["از دو طرف", "از 2 طرف", "دو طرفه", "موافق و مخالف", "دعوا", "بحث کن"])
        if is_think or is_debate:
            sys_prompt = DEBATE_PROMPT if is_debate else THINK_PROMPT
            msgs = [{"role": "system", "content": sys_prompt}, {"role": "user", "content": text}]
            resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=msgs)
            ans = resp.choices[0].message.content
            history = get_history(context)
            history.append({"role": "user", "content": text})
            history.append({"role": "assistant", "content": ans})
            context.user_data["last_q"] = text; context.user_data["last_a"] = ans
            await send_long(update.message, ans, reply_markup=get_keyboard())
            return
        history = get_history(context)
        history.append({"role": "user", "content": text + extra})
        if len(history) > 20: history = history[-20:]
        context.user_data["history"] = history
        use_history = history[-6:] if urls else history
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + use_history
        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages)
        ans = resp.choices[0].message.content
        history.append({"role": "assistant", "content": ans})
        context.user_data["last_q"] = text; context.user_data["last_a"] = ans
        await send_long(update.message, ans, reply_markup=get_keyboard())
    except Exception as e:
        err = str(e)
        if "413" in err or "too large" in err.lower() or "tokens" in err.lower():
            await update.message.reply_text("⚠️ متن صفحه خیلی بزرگ بود و Groq قبول نکرد! ولی نگران نباش - اسکن VirusTotal که بالا انجام شد معتبره! ✅\n\nدوباره بگو: خلاصه کن، تا با متن کوتاه‌تر برات خلاصه کنم.")
        else:
            await update.message.reply_text(f"خطا: {e}")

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
        try:
            vt_v = vt_scan_file(file_path, "voice.ogg")
            if vt_v and "کلید VirusTotal" not in vt_v:
                await send_long(update.message, f"🦠 نتیجه اسکن فایل ویس:\n{vt_v}", reply_markup=get_keyboard())
        except Exception as e: print(f"Voice VT error: {e}")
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

async def document_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text(f"⛔ این ربات خصوصیه. آیدی تو: {update.effective_user.id}"); return
    try:
        doc = update.message.document
        if not doc: return
        fname = doc.file_name or "file"
        await update.message.reply_text(f"📁 فایل {fname} رو گرفتم! فرقی نمی‌کنه از داخل تلگرام فوروارد شده باشه یا از بیرون - دارم با VirusTotal اسکن میکنم... 🔍🦠\nممکنه ۱ دقیقه طول بکشه...")
        file = await context.bot.get_file(doc.file_id)
        path = f"scan_{fname}"
        await file.download_to_drive(path)
        res = vt_scan_file(path, fname)
        try: os.remove(path)
        except: pass
        await send_long(update.message, res, reply_markup=get_keyboard())
    except Exception as e: await update.message.reply_text(f"خطا در اسکن فایل: {e}")

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        await update.message.reply_text("عکس رو گرفتم! دارم با VirusTotal اسکن میکنم... 📷🦠")
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        path = "photo.jpg"
        await file.download_to_drive(path)
        res = vt_scan_file(path, "photo.jpg")
        try: os.remove(path)
        except: pass
        await send_long(update.message, res, reply_markup=get_keyboard())
    except Exception as e: await update.message.reply_text(f"خطا در اسکن عکس: {e}")

async def media_file_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        kind, tg_file, fname = None, None, "file"
        if update.message.video:
            kind, tg_file, fname = "ویدیو", update.message.video, "video.mp4"
        elif update.message.audio:
            kind, tg_file, fname = "آهنگ / فایل صوتی", update.message.audio, update.message.audio.file_name or "audio.mp3"
        elif update.message.video_note:
            kind, tg_file, fname = "ویدیو مسیج", update.message.video_note, "video_note.mp4"
        elif update.message.sticker:
            kind, tg_file, fname = "استیکر", update.message.sticker, "sticker.webp"
        if not tg_file: return
        await update.message.reply_text(f"📁 {kind} رو گرفتم! دارم با VirusTotal اسکن میکنم... 🔍🦠")
        file = await context.bot.get_file(tg_file.file_id)
        path = f"scan_{fname}"
        await file.download_to_drive(path)
        res = vt_scan_file(path, fname)
        try: os.remove(path)
        except: pass
        await send_long(update.message, res, reply_markup=get_keyboard())
    except Exception as e: await update.message.reply_text(f"خطا در اسکن فایل: {e}")

async def button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != ALLOWED_USER_ID: return
    if q.data == "clear":
        context.user_data["history"] = []
        await q.edit_message_text("🧹 حافظه پاک شد!"); return
    if q.data == "analyze":
        await q.edit_message_text("لینک رو بفرست و بنویس: تحلیل کن\nمثلا:\nتحلیل کن https://example.com", reply_markup=get_keyboard()); return
    last_q = context.user_data.get("last_q", ""); last_a = context.user_data.get("last_a", "")
    if q.data == "convert":
        await q.edit_message_text("💱 مبدل تومان ↔ ریال\n\nفقط بنویس:\n• 50000 تومان\n• 50000 تومان به ریال\n• 250000 ریال به تومان\n\nمثال: 50000 تومان", reply_markup=get_keyboard()); return
    if q.data in ("think", "debate"):
        sys_prompt = DEBATE_PROMPT if q.data == "debate" else THINK_PROMPT
        try:
            resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=[{"role": "system", "content": sys_prompt}, {"role": "user", "content": last_q or last_a}])
            new_a = resp.choices[0].message.content
            history = get_history(context); history.append({"role": "assistant", "content": new_a}); context.user_data["last_a"] = new_a
            await q.edit_message_text(new_a, reply_markup=get_keyboard())
        except Exception as e: await q.edit_message_text(f"خطا: {e}")
        return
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
app.add_handler(MessageHandler(filters.VOICE, voice_handler))
app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
app.add_handler(MessageHandler(filters.Document.ALL, document_handler))
app.add_handler(MessageHandler(filters.VIDEO | filters.AUDIO | filters.VIDEO_NOTE | filters.Sticker.ALL, media_file_handler))
app.add_handler(CallbackQueryHandler(button_click))

if __name__ == "__main__":
    try:
        asyncio.set_event_loop(asyncio.new_event_loop())
    except: pass
    app.run_polling()
