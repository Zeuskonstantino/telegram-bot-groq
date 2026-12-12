import os, threading, asyncio, re, requests, base64, time, hashlib
# ===== پورت رندر رو همین اول باز کن! (قبل از هر چیزی - اگه این دیر بشه رندر Port timeout میده!) =====
def _start_keepalive_early():
    try:
        import http.server as _hs, socketserver as _ss
        _port = int(os.environ.get("PORT", 10000))
        class _H(_hs.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200); self.send_header("Content-Type","text/plain"); self.end_headers(); self.wfile.write(b"Shahrokh Bot is alive!")
            def log_message(self, *a): pass
        _ss.TCPServer.allow_reuse_address = True
        _srv = _ss.TCPServer(("0.0.0.0", _port), _H)
        threading.Thread(target=_srv.serve_forever, daemon=True).start()
        print(f"KEEP-ALIVE EARLY on PORT {_port}", flush=True)
    except Exception as _e:
        print(f"keep-alive early failed: {_e}", flush=True)
_start_keepalive_early()
from http.server import BaseHTTPRequestHandler, HTTPServer
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq
from downloader_new import is_media_url, media_keyboard, handle_media_download
TOKEN = os.getenv("TELEGRAM_TOKEN")
try:
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
except Exception as _e:
    print(f"Groq client init failed (will retry per-request): {_e}", flush=True)
    client = None
ALLOWED_USER_ID = 116430854
VT_API_KEY = os.getenv("VT_API_KEY", "")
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
        return f"🔍 نتیجه اسکن از روی اثر انگشت فایل (بدون آپلود):\n📁 {filename}\n🔑 SHA256: {sha256[:16]}...\n\n" + vt_format_stats(stats)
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
            return f"📁 فایلت خیلی بزرگه! اثر انگشت: `{sha}` - برو توی virustotal.com خودت آپلود کن"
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
        return "⏳ اسکن فایل هنوز تموم نشده. ۱ دقیقه دیگه دوباره همین فایل رو بفرست."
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
                return f"📥 لینک فایل رو چک کردم: حجمش {size_mb:.1f} مگابایته! برای آپلود به VirusTotal خیلی بزرگه."
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30, stream=True)
        if r.status_code != 200: return None
        ctype = r.headers.get("Content-Type", "").lower()
        if "text/html" in ctype and not is_file_url(url): return None
        content = b""
        for chunk in r.iter_content(chunk_size=1024*1024):
            if not chunk: continue
            content += chunk
            if len(content) > 32 * 1024 * 1024: return "❌ فایل لینک بزرگ‌تر از ۳۲ مگابایته!"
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

# ---------- مبدل ریال <-> تومان ----------
def fa_num_to_words(n):
    try: n = int(n)
    except: return ""
    if n == 0: return "صفر"
    if n < 0: return "منفی " + fa_num_to_words(-n)
    ones = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه"]
    tens = ["", "ده", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
    teens = ["ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"]
    hundreds = ["", "یکصد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]
    scales = ["", "هزار", "میلیون", "میلیارد", "تریلیون", "کوادریلیون", "کوینتیلیون", "سکستیلیون", "سپتیلیون", "اکتیلیون", "نونیلیون", "دسیلیون"]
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
        elif i < len(scales): out.append(w + " " + scales[i] if w else scales[i])
        else: out.append(w + f" × 10^{i*3}")
    return " و ".join(reversed(out))
def fmt_dec(d):
    # Decimal -> "7,394,821,500.75" بدون نماد علمی E
    from decimal import Decimal, getcontext
    getcontext().prec = 60
    s = format(Decimal(str(d).replace(",","").replace("،","")), "f")
    if "." in s:
        ip, fp = s.split(".", 1); fp = fp.rstrip("0")
        return f"{int(ip):,}" + (f".{fp}" if fp else "")
    return f"{int(s):,}"
def fa_decimal_to_words(num_str):
    # "123456789012.75" -> "یکصد و بیست و سه میلیارد ... ممیز هفتاد و پنج صدم"
    from decimal import Decimal
    num_str = format(Decimal(str(num_str).replace(",","").replace("،","").translate(FA_DIGITS)), "f") if str(num_str).replace(",","").replace("،","").translate(FA_DIGITS).strip() not in ("", ".") else "0"
    if "." not in num_str and "/" not in num_str and "٫" not in num_str:
        return fa_num_to_words(int(num_str)) if num_str else ""
    for sep in (".", "/", "٫"):
        if sep in num_str:
            ip, fp = num_str.split(sep, 1); break
    ip = ip or "0"; fp = (fp or "0").rstrip("0") or "0"
    int_words = fa_num_to_words(int(ip)) if int(ip) != 0 else "صفر"
    frac_val = int(fp)
    frac_words = fa_num_to_words(frac_val)
    unit_frac = {1: "دهم", 2: "صدم", 3: "هزارم", 4: "ده‌هزارم"}.get(len(fp), "دهم")
    return f"{int_words} ممیز {frac_words} {unit_frac}"
def fa_decimal_to_words_simple(num_str):
    return fa_decimal_to_words(num_str)

FA_WORD_NUM = {"یک":1,"دو":2,"سه":3,"چهار":4,"پنج":5,"شش":6,"هفت":7,"هشت":8,"نه":9,"ده":10,"یازده":11,"دوازده":12,"سیزده":13,"چهارده":14,"پانزده":15,"شانزده":16,"هفده":17,"هجده":18,"نوزده":19,"بیست":20,"سی":30,"چهل":40,"پنجاه":50,"شصت":60,"هفتاد":70,"هشتاد":80,"نود":90,"صد":100,"یکصد":100,"دویست":200,"سیصد":300,"چهارصد":400,"پانصد":500,"ششصد":600,"هفتصد":700,"هشتصد":800,"نهصد":900,"هزار":1000,"میلیون":1000000,"میلیارد":1000000000,"تریلیون":1000000000000,"کوادریلیون":1000000000000000,"کوینتیلیون":1000000000000000000,"سکستیلیون":1000000000000000000000,"سپتیلیون":1000000000000000000000000,"اکتیلیون":1000000000000000000000000000,"نونیلیون":1000000000000000000000000000000,"دسیلیون":1000000000000000000000000000000000}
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
    if "به عدد" in low:
        unit = "ریال" if "ریال" in low else ("تومان" if ("تومان" in low or "تومن" in low) else "")
        num = fa_words_to_num(low)
        if num is not None and unit:
            if unit == "ریال":
                eq_num = num // 10 if num % 10 == 0 else num / 10
                eq_str = f"{eq_num:,}" if isinstance(eq_num, int) else f"{eq_num:,.1f}"
                eq_words = fa_num_to_words(int(eq_num)) if num % 10 == 0 else f"{fa_num_to_words(int(eq_num))} و نیم"
                return (f"🔢 تبدیل حروف به عدد\n\n📝 {low.strip()}\n= {num:,} ریال\n= {fa_num_to_words(num)} ریال\n\n💱 معادلش:\n= {eq_str} تومان\n= {eq_words} تومان")
            else:
                eq_num = num * 10
                return (f"🔢 تبدیل حروف به عدد\n\n📝 {low.strip()}\n= {num:,} تومان\n= {fa_num_to_words(num)} تومان\n\n💱 معادلش:\n= {eq_num:,} ریال\n= {fa_num_to_words(eq_num)} ریال")
        if num is not None:
            return (f"🔢 تبدیل حروف به عدد\n\n📝 {low.strip()}\n\n⚠️ واحد رو نگفتی! پس هر دو رو میگم:\n\n💰 اگه منظورت تومانه:\n= {num:,} تومان (= {num*10:,} ریال)\n\n💰 اگه منظورت ریاله:\n= {num:,} ریال (= {num//10 if num%10==0 else num/10:,} تومان)\n\n👉 دفعه بعد بگو: ... تومان به عدد / ... ریال به عدد")
        return None
    if "به حروف" in low:
        m = re.search(r'([\d,،۰-۹]+(?:[./٫][\d۰-۹]+)?)\s*(دسیلیون|نونیلیون|اکتیلیون|سپتیلیون|سکستیلیون|کوینتیلیون|کوادریلیون|میلیارد|تریلیون|میلیون|هزار)?', low)
        if not m: return None
        base_str = m.group(1).replace(",","").replace("،","").translate(FA_DIGITS)
        # جدا کردن صحیح و اعشار: 123.75 -> 123 + .75
        if any(s in base_str for s in (".", "/", "٫")):
            for _s in (".", "/", "٫"):
                if _s in base_str: _ip, _fp = base_str.split(_s, 1); break
            base_int = int(_ip or "0"); base_frac = _fp or "0"
        else:
            base_int = int(base_str); base_frac = ""
        base = base_int
        scale_word = m.group(2) or ""
        mult = {"هزار":1000,"میلیون":1000000,"میلیارد":1000000000,"تریلیون":1000000000000,"کوادریلیون":1000000000000000,"کوینتیلیون":1000000000000000000,"سکستیلیون":1000000000000000000000,"سپتیلیون":1000000000000000000000000,"اکتیلیون":1000000000000000000000000000,"نونیلیون":1000000000000000000000000000000,"دسیلیون":1000000000000000000000000000000000}.get(scale_word,1)
        # اگه اعشار داشت: 1.5 میلیون = 1500000 - اعشار رو هم ضرب کن
        if base_frac:
            from decimal import Decimal
            total_dec = Decimal(base_str) * Decimal(mult)
            total = int(total_dec) if total_dec == int(total_dec) else float(total_dec)
            total_str = fmt_dec(total_dec)
        else:
            total = base * mult
            total_str = str(total)
        unit = "ریال" if "ریال" in low else ("تومان" if ("تومان" in low or "تومن" in low) else "")
        if scale_word and base_int >= 1000:
            words_only_num = fa_decimal_to_words(base_str)
            words_total = fa_decimal_to_words(total_str)
            return (f"⚠️ صبر کن استاد! اینجا یه دوگانگی هست!\n\n📝 تو نوشتی: {low.strip()}\n\nیعنی هم عدد رو کامل نوشتی ({base:,}) هم گفتی {scale_word}!\nاگه این دو تا رو ضرب کنیم میشه:\n= {total:,} = {words_total} {unit or 'ریال/تومان'}\n\nولی احتمالا منظورت یکی از این دو تاست، درسته؟\n\n1️⃣ اگه منظورت {base:,} {unit or 'ریال'} بوده:\n= {words_only_num} {unit or 'ریال'}\n\n2️⃣ اگه منظورت {base} {scale_word} {unit or 'ریال'} بوده:\n= {words_total} {unit or 'ریال'}\n\n👉 درستش رو بگو:\n• {base} {unit or 'ریال'} به حروف بنویس\n• {base} {scale_word} {unit or 'ریال'} به حروف بنویس")
        if not unit:
            words = fa_decimal_to_words(total_str)
            return (f"📝 تبدیل عدد به حروف\n\n💰 {total_str}\n\n⚠️ واحد رو نگفتی! پس هر دو رو میگم:\n\n💵 اگه منظورت تومانه:\n= {words} تومان\n(= {total*10:,} ریال)\n\n💵 اگه منظورت ریاله:\n= {words} ریال\n(= {total//10 if total%10==0 else total/10:,} تومان)\n\n👉 دفعه بعد بگو:\n• 500000000 تومان به حروف بنویس\n• 500000000 ریال به حروف بنویس")
        if unit == "ریال":
            from decimal import Decimal
            eq_dec = Decimal(str(total_str).replace(",","").replace("،","")) / Decimal(10)
            eq_str = fmt_dec(eq_dec)
            eq_words = fa_decimal_to_words(fmt_dec(eq_dec))
            total_fmt = fmt_dec(Decimal(str(total_str).replace(",","").replace("،","")))
            return (f"📝 تبدیل عدد به حروف\n\n💰 {total_fmt} ریال\n= {fa_decimal_to_words(total_str)} ریال\n\n💱 معادلش:\n= {eq_str} تومان\n= {eq_words} تومان")
        else:
            from decimal import Decimal
            eq_dec = Decimal(str(total_str).replace(",","").replace("،","")) * Decimal(10)
            eq_str = fmt_dec(eq_dec)
            total_fmt = fmt_dec(Decimal(str(total_str).replace(",","").replace("،","")))
            return (f"📝 تبدیل عدد به حروف\n\n💰 {total_fmt} تومان\n= {fa_decimal_to_words(total_str)} تومان\n\n💱 معادلش:\n= {eq_str} ریال\n= {fa_decimal_to_words(str(eq_dec))} ریال")
    return None
def convert_currency(text):
    m = re.search(r'([\d,،۰-۹]+)\s*(تومان|تومن|تومان|ریال)', text)
    if not m: return None
    num_str = m.group(1).replace(",", "").replace("،", "").translate(FA_DIGITS)
    try: num = int(num_str)
    except: return None
    src = m.group(2)
    is_toman = src in ("تومان", "تومن")
    if "به ریال" in text: to_rial = True
    elif "به تومان" in text or "به تومن" in text: to_rial = False
    else: to_rial = is_toman
    if to_rial:
        res = num * 10
        return (f"💱 تبدیل تومان به ریال\n\n💰 {num:,} تومان\n= {res:,} ریال\n\n📝 به حروف: {fa_num_to_words(res)} ریال\n\n💡 فرمول: تومان × 10 = ریال")
    else:
        res_str = f"{num//10:,}" if num % 10 == 0 else f"{num/10:,.1f}"
        return (f"💱 تبدیل ریال به تومان\n\n💰 {num:,} ریال\n= {res_str} تومان\n\n📝 به حروف: {fa_num_to_words(num//10)} تومان\n\n💡 فرمول: ریال ÷ 10 = تومان")
# ---------- ارز زنده: دلار / یورو / ... به تومان - قیمت به‌روز ----------
# منبع 1: بازار آزاد ایران (بدون کلید) - https://raw.githubusercontent.com/iran-market/iran-market.github.io/main/data/popular.json
# منبع 2: نرخ‌های جهانی بانک مرکزی اروپا / ExchangeRate-API - https://open.er-api.com/v6/latest/USD
# چرا دو منبع؟ چون نرخ رسمی بانک مرکزی (حدود 42 هزار تومان قدیم / حدود 200 هزار تومان جدید) با نرخ بازار آزاد (حدود 290 هزار تومان) فرق داره!
# مردم پول رو با نرخ بازار آزاد می‌دن، نه نرخ رسمی! پس دلار به تومان رو از منبع بازار آزاد می‌گیریم، بقیه ارزها رو از نرخ جهانی × دلار آزاد.
FX_CURRENCIES = {
    "دلار": ("USD", "🇺🇸", "دلار آمریکا"), "دلار آمریکا": ("USD", "🇺🇸", "دلار آمریکا"), "usd": ("USD", "🇺🇸", "دلار آمریکا"), "$": ("USD", "🇺🇸", "دلار آمریکا"),
    "یورو": ("EUR", "🇪🇺", "یورو"), "eur": ("EUR", "🇪🇺", "یورو"), "€": ("EUR", "🇪🇺", "یورو"),
    "پوند": ("GBP", "🇬🇧", "پوند انگلیس"), "پوند انگلیس": ("GBP", "🇬🇧", "پوند انگلیس"), "gbp": ("GBP", "🇬🇧", "پوند انگلیس"), "£": ("GBP", "🇬🇧", "پوند انگلیس"),
    "درهم": ("AED", "🇦🇪", "درهم امارات"), "درهم امارات": ("AED", "🇦🇪", "درهم امارات"), "aed": ("AED", "🇦🇪", "درهم امارات"),
    "لیر": ("TRY", "🇹🇷", "لیر ترکیه"), "لیر ترکیه": ("TRY", "🇹🇷", "لیر ترکیه"), "try": ("TRY", "🇹🇷", "لیر ترکیه"),
    "ین": ("JPY", "🇯🇵", "ین ژاپن"), "ین ژاپن": ("JPY", "🇯🇵", "ین ژاپن"), "jpy": ("JPY", "🇯🇵", "ین ژاپن"),
    "یوان": ("CNY", "🇨🇳", "یوان چین"), "یوان چین": ("CNY", "🇨🇳", "یوان چین"), "cny": ("CNY", "🇨🇳", "یوان چین"),
    "فرانک": ("CHF", "🇨🇭", "فرانک سوئیس"), "فرانک سوئیس": ("CHF", "🇨🇭", "فرانک سوئیس"), "chf": ("CHF", "🇨🇭", "فرانک سوئیس"),
    "دلار کانادا": ("CAD", "🇨🇦", "دلار کانادا"), "cad": ("CAD", "🇨🇦", "دلار کانادا"),
    "دلار استرالیا": ("AUD", "🇦🇺", "دلار استرالیا"), "aud": ("AUD", "🇦🇺", "دلار استرالیا"),
    "کرون": ("SEK", "🇸🇪", "کرون سوئد"), "کرون سوئد": ("SEK", "🇸🇪", "کرون سوئد"), "sek": ("SEK", "🇸🇪", "کرون سوئد"),
    "روبل": ("RUB", "🇷🇺", "روبل روسیه"), "rub": ("RUB", "🇷🇺", "روبل روسیه"),
    "دینار": ("KWD", "🇰🇼", "دینار کویت"), "دینار کویت": ("KWD", "🇰🇼", "دینار کویت"), "kwd": ("KWD", "🇰🇼", "دینار کویت"),
    "ریال قطر": ("QAR", "🇶🇦", "ریال قطر"), "qar": ("QAR", "🇶🇦", "ریال قطر"),
    "ریال عربستان": ("SAR", "🇸🇦", "ریال عربستان"), "sar": ("SAR", "🇸🇦", "ریال عربستان"),
    "وون": ("KRW", "🇰🇷", "وون کره"), "وون کره": ("KRW", "🇰🇷", "وون کره"), "krw": ("KRW", "🇰🇷", "وون کره"),
    "روپیه": ("INR", "🇮🇳", "روپیه هند"), "روپیه هند": ("INR", "🇮🇳", "روپیه هند"), "inr": ("INR", "🇮🇳", "روپیه هند"),
    "تتر": ("USDT", "🪙", "تتر (USDT)"), "usdt": ("USDT", "🪙", "تتر (USDT)"),
    # ارزهای جدید - از تست شاهرخ: سامانی + ارزهای رایج جهان که Groq اشتباه گفته بود!
    "سامانی": ("TJS", "🇹🇯", "سامانی تاجیکستان"), "سومونی": ("TJS", "🇹🇯", "سامانی تاجیکستان"), "tjs": ("TJS", "🇹🇯", "سامانی تاجیکستان"),
    "دلار نیوزیلند": ("NZD", "🇳🇿", "دلار نیوزیلند"), "nzd": ("NZD", "🇳🇿", "دلار نیوزیلند"),
    "دلار سنگاپور": ("SGD", "🇸🇬", "دلار سنگاپور"), "sgd": ("SGD", "🇸🇬", "دلار سنگاپور"),
    "دلار هنگ کنگ": ("HKD", "🇭🇰", "دلار هنگ کنگ"), "hkd": ("HKD", "🇭🇰", "دلار هنگ کنگ"),
    "پزوی مکزیک": ("MXN", "🇲🇽", "پزوی مکزیک"), "پزو": ("MXN", "🇲🇽", "پزوی مکزیک"), "mxn": ("MXN", "🇲🇽", "پزوی مکزیک"),
    "رئال برزیل": ("BRL", "🇧🇷", "رئال برزیل"), "رئال": ("BRL", "🇧🇷", "رئال برزیل"), "brl": ("BRL", "🇧🇷", "رئال برزیل"),
    "راند": ("ZAR", "🇿🇦", "راند آفریقای جنوبی"), "راند آفریقای جنوبی": ("ZAR", "🇿🇦", "راند آفریقای جنوبی"), "zar": ("ZAR", "🇿🇦", "راند آفریقای جنوبی"),
    "بات": ("THB", "🇹🇭", "بات تایلند"), "بات تایلند": ("THB", "🇹🇭", "بات تایلند"), "thb": ("THB", "🇹🇭", "بات تایلند"),
    "رینگیت": ("MYR", "🇲🇾", "رینگیت مالزی"), "رینگیت مالزی": ("MYR", "🇲🇾", "رینگیت مالزی"), "myr": ("MYR", "🇲🇾", "رینگیت مالزی"),
    "روپیه اندونزی": ("IDR", "🇮🇩", "روپیه اندونزی"), "idr": ("IDR", "🇮🇩", "روپیه اندونزی"),
    "پزوی فیلیپین": ("PHP", "🇵🇭", "پزوی فیلیپین"), "php": ("PHP", "🇵🇭", "پزوی فیلیپین"),
    "هریونیا": ("UAH", "🇺🇦", "هریونیای اوکراین"), "uah": ("UAH", "🇺🇦", "هریونیای اوکراین"),
    "لئو": ("RON", "🇷🇴", "لئوی رومانی"), "لئوی رومانی": ("RON", "🇷🇴", "لئوی رومانی"), "ron": ("RON", "🇷🇴", "لئوی رومانی"),
    "زلوتی": ("PLN", "🇵🇱", "زلوتی لهستان"), "zł": ("PLN", "🇵🇱", "زلوتی لهستان"), "pln": ("PLN", "🇵🇱", "زلوتی لهستان"),
    "فورینت": ("HUF", "🇭🇺", "فورینت مجارستان"), "huf": ("HUF", "🇭🇺", "فورینت مجارستان"),
    "کرون چک": ("CZK", "🇨🇿", "کرون چک"), "czk": ("CZK", "🇨🇿", "کرون چک"),
    "کرون نروژ": ("NOK", "🇳🇴", "کرون نروژ"), "nok": ("NOK", "🇳🇴", "کرون نروژ"),
    "کرون دانمارک": ("DKK", "🇩🇰", "کرون دانمارک"), "dkk": ("DKK", "🇩🇰", "کرون دانمارک"),
    "تنگه": ("KZT", "🇰🇿", "تنگه قزاقستان"), "تنگه قزاقستان": ("KZT", "🇰🇿", "تنگه قزاقستان"), "kzt": ("KZT", "🇰🇿", "تنگه قزاقستان"),
    "دینار بحرین": ("BHD", "🇧🇭", "دینار بحرین"), "bhd": ("BHD", "🇧🇭", "دینار بحرین"),
    "ریال عمان": ("OMR", "🇴🇲", "ریال عمان"), "omr": ("OMR", "🇴🇲", "ریال عمان"),
    "دینار اردن": ("JOD", "🇯🇴", "دینار اردن"), "jod": ("JOD", "🇯🇴", "دینار اردن"),
    "دونگ": ("VND", "🇻🇳", "دونگ ویتنام"), "دونگ ویتنام": ("VND", "🇻🇳", "دونگ ویتنام"), "vnd": ("VND", "🇻🇳", "دونگ ویتنام"),
    "افغانی": ("AFN", "🇦🇫", "افغانی افغانستان"), "afn": ("AFN", "🇦🇫", "افغانی افغانستان"),
    "سوم": ("UZS", "🇺🇿", "سوم ازبکستان"), "سوم ازبکستان": ("UZS", "🇺🇿", "سوم ازبکستان"), "uzs": ("UZS", "🇺🇿", "سوم ازبکستان"),
    "منات": ("AZN", "🇦🇿", "منات آذربایجان"), "منات آذربایجان": ("AZN", "🇦🇿", "منات آذربایجان"), "azn": ("AZN", "🇦🇿", "منات آذربایجان"),
    "درهم مراکش": ("MAD", "🇲🇦", "درهم مراکش"), "mad": ("MAD", "🇲🇦", "درهم مراکش"),
    "دینار عراق": ("IQD", "🇮🇶", "دینار عراق"), "iqd": ("IQD", "🇮🇶", "دینار عراق"),
}
FX_CACHE = {"time": 0, "usd_toman": None, "rates": {}, "updated": "", "source": ""}
def _find_price(obj, keywords):
    # جستجوی بازگشتی توی JSON برای پیدا کردن قیمت دلار: کلیدهای حاوی usd/dollar/دلار
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if any(kw in kl for kw in keywords):
                if isinstance(v, (int, float)) and v > 1000: return float(v)
                if isinstance(v, dict):
                    for kk in ("price", "value", "rate", "sell", "buy", "toman", "irr"):
                        if kk in v and isinstance(v[kk], (int, float)) and v[kk] > 1000: return float(v[kk])
                    r = _find_price(v, keywords)
                    if r: return r
        for v in obj.values():
            r = _find_price(v, keywords)
            if r: return r
    elif isinstance(obj, list):
        for it in obj:
            r = _find_price(it, keywords)
            if r: return r
    return None
def get_fx_rates(force=False):
    import time as _time
    now = _time.time()
    if not force and FX_CACHE["usd_toman"] and now - FX_CACHE["time"] < 300:
        return FX_CACHE
    usd_toman = None; rates = {}; updated = ""; source = ""
    # 1) بازار آزاد ایران: دلار به تومان
    try:
        r = requests.get("https://raw.githubusercontent.com/iran-market/iran-market.github.io/main/data/popular.json", timeout=15)
        if r.status_code == 200:
            data = r.json()
            # ساختارهای مختلف رو امتحان کن: ممکنه قیمت به ریال باشه (2,900,000) یا تومان (290,000)
            price = _find_price(data, ("usd", "dollar", "دلار", "dollar_usd"))
            if price:
                # اگه بیشتر از 1 میلیون بود، به ریاله -> تقسیم بر 10 = تومان
                usd_toman = price / 10 if price > 1000000 else price
                source = "بازار آزاد ایران (iran-market)"
    except Exception as e:
        print(f"FX iran-market error: {e}")
    if not usd_toman:
        # پشتیبان: nabz
        try:
            r = requests.get("https://raw.githubusercontent.com/itsyebekhe/nabz/main/market.json", timeout=15)
            if r.status_code == 200:
                price = _find_price(r.json(), ("usd", "dollar", "دلار"))
                if price: usd_toman = price / 10 if price > 1000000 else price; source = "بازار آزاد ایران (nabz)"
        except Exception as e: print(f"FX nabz error: {e}")
    # 2) نرخ‌های جهانی: 1 دلار = چند یورو / پوند / ... (از ECB / ExchangeRate-API)
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=15)
        if r.status_code == 200:
            j = r.json()
            rates = j.get("rates", {}) or {}
            updated = j.get("time_last_update_utc", "") or ""
            if not source: source = "ExchangeRate-API (ECB)"
            else: source += " + ExchangeRate-API (ECB)"
    except Exception as e:
        print(f"FX global error: {e}")
        try:
            r = requests.get("https://api.frankfurter.app/latest?from=USD", timeout=15)
            if r.status_code == 200:
                j = r.json(); rates = j.get("rates", {}) or {}; updated = j.get("date", ""); source += " + Frankfurter (ECB)"
        except Exception as e2: print(f"FX frankfurter error: {e2}")
    FX_CACHE.update({"time": now, "usd_toman": usd_toman, "rates": rates, "updated": updated, "source": source})
    return FX_CACHE
def _parse_fx_amount(text):
    # "5000 هزار دلار" -> 5000000 | "2.5 میلیون تومان" -> 2500000 | "1000000 تومان" -> 1000000
    m = re.search(r'([\d,،۰-۹]+(?:[./٫][\d۰-۹]+)?)\s*(هزار|میلیون|میلیارد)?', text)
    if not m: return None
    base = float(m.group(1).replace(",", "").replace("،", "").translate(FA_DIGITS))
    mult = {"هزار": 1000, "میلیون": 1000000, "میلیارد": 1000000000}.get(m.group(2) or "", 1)
    return base * mult
def _find_fx_currency(text):
    low = text.lower()
    # اول عبارت‌های دو کلمه‌ای (دلار کانادا، ریال قطر...) بعد تک کلمه‌ای - تا "دلار" با "دلار کانادا" قاطی نشه!
    for name in sorted(FX_CURRENCIES.keys(), key=len, reverse=True):
        if name in text or name in low:
            return FX_CURRENCIES[name]
    return None
def fx_convert_text(text):
    low = text.lower()
    has_price_word = any(k in text for k in ["قیمت", "نرخ", "چنده", "چقدره", "چقدر میشه", "چند میشه", "ارز"])
    has_currency = _find_fx_currency(text) is not None
    has_toman_rial = any(k in text for k in ["تومان", "تومن", "ریال"])
    # اگه گفت "قیمت ..." یا "ارزهای رایج" بذار بره جلو تا جواب زنده بگیره، نه اینکه برگرده None و بره سراغ Groq!
    is_price_query = text.strip().startswith(("قیمت", "نرخ")) or any(k in text for k in ["قیمت ارز", "نرخ ارز", "لیست ارز", "ارزهای رایج", "ارزهای جهان"])
    if not (has_currency or (has_price_word and has_toman_rial) or is_price_query):
        return None
    # --- حالت 0: اگه گفت "قیمت فلان" ولی اون ارز رو نمی‌شناسیم، نذار بره سراغ Groq که دروغ بگه!
    if text.strip().startswith(("قیمت", "نرخ")) and not has_currency and not has_toman_rial and not any(k in text for k in ["قیمت ارز", "نرخ ارز", "لیست ارز", "ارزهای رایج", "ارزهای جهان", "ارزهای مهم", "همه ارز"]):
        return ("❌ این ارز رو نمی‌شناسم!\n\nارزهای پشتیبانی‌شده:\n🇺🇸 دلار، 🇪🇺 یورو، 🇬🇧 پوند، 🇦🇪 درهم، 🇹🇷 لیر، 🇹🇯 سامانی، 🇨🇦 دلار کانادا، 🇨🇭 فرانک، 🇨🇳 یوان، 🇦🇺 دلار استرالیا، 🇳🇿 دلار نیوزیلند، 🇸🇬 دلار سنگاپور، 🇧🇷 رئال، 🇿🇦 راند، 🇹🇭 بات، 🇰🇷 وون، 🇷🇺 روبل، 🇰🇼 دینار کویت، 🇶🇦 ریال قطر، 🇸🇦 ریال عربستان، 🇦🇫 افغانی، 🪙 تتر و ...\n\n👉 بگو: قیمت سامانی / قیمت یورو / قیمت ارزها")
    # --- حالت 0.5: "تومان به یورو" بدون عدد - نرخ رو بگو، عدد نخواد! (قبلا می‌رفت سراغ Groq و 140 هزار رو دروغ می‌گفت!)
    if not re.search(r'[\d۰-۹]', text) and has_currency and has_toman_rial and any(k in text for k in ["به", "چند", "چقدر"]):
        fx0 = get_fx_rates()
        if not fx0["usd_toman"]:
            return "❌ نتونستم قیمت زنده رو بگیرم! چند دقیقه دیگه دوباره بگو."
        code_c0, flag0, fa0 = _find_fx_currency(text)
        usd_t0 = fx0["usd_toman"]; rates0 = fx0["rates"]
        if code_c0 == "USD": rate0 = usd_t0
        elif code_c0 == "USDT": rate0 = usd_t0
        elif code_c0 in rates0 and rates0[code_c0]: rate0 = usd_t0 / rates0[code_c0]
        else: return f"❌ نرخ {fa0} توی منبع جهانی نبود!"
        return (f"{flag0} نرخ زنده {fa0} ({code_c0})\n\n💰 1 {fa0} = {rate0:,.0f} تومان\n= {rate0*10:,.0f} ریال\n\n👉 حالا مقدار رو بگو، مثلا:\n• 1000000 تومان چند {fa0} میشه\n• 100 {fa0} به تومان\n\nمنبع: {fx0['source']}\n⏰ {fx0['updated'] or 'همین چند دقیقه پیش'}")
    # --- حالت 1: لیست قیمت ارزها ---
    if any(k in text for k in ["قیمت ارز", "نرخ ارز", "لیست ارز", "همه ارز", "ارزها چنده", "ارزهای رایج", "ارزهای جهان", "ارزهای مهم"]) or text.strip() in ("قیمت دلار", "قیمت ارز", "نرخ دلار", "دلار چنده", "دلار امروز چنده", "قیمت دلار امروز"):
        fx = get_fx_rates()
        if not fx["usd_toman"]:
            return "❌ نتونستم قیمت زنده رو بگیرم! اینترنت رندر قطع بود یا منبع در دسترس نبود. چند دقیقه دیگه دوباره بگو: قیمت دلار"
        usd_t = fx["usd_toman"]; rates = fx["rates"]
        lines = [f"💱 قیمت زنده ارزها (بازار آزاد)\n\nمنبع: {fx['source']}\n⏰ آخرین بروزرسانی: {fx['updated'] or 'همین چند دقیقه پیش'}\n"]
        for name in ["دلار", "یورو", "پوند", "درهم", "لیر", "سامانی", "دلار کانادا", "فرانک", "یوان", "دلار استرالیا", "دلار نیوزیلند", "دلار سنگاپور", "رئال برزیل", "راند", "بات", "وون", "روبل", "افغانی"]:
            code_c, flag, fa = FX_CURRENCIES[name]
            if code_c == "USD": toman = usd_t
            elif code_c in rates and rates[code_c]:
                # rates = 1 دلار = X ارز -> 1 ارز = usd_toman / X تومان
                toman = usd_t / rates[code_c]
            else: continue
            lines.append(f"{flag} 1 {fa} = {toman:,.0f} تومان (= {toman*10:,.0f} ریال)")
        lines.append("\n💡 برای تبدیل بگو: 5000 دلار به تومان / 1000000 تومان چند دلار میشه")
        return "\n".join(lines)
    # --- حالت 2: قیمت یک ارز ---
    if has_price_word and not re.search(r'[\d۰-۹]', text) and has_currency:
        fx = get_fx_rates()
        if not fx["usd_toman"]:
            return "❌ نتونستم قیمت زنده رو بگیرم! چند دقیقه دیگه دوباره بگو: قیمت دلار"
        code_c, flag, fa = _find_fx_currency(text)
        usd_t = fx["usd_toman"]; rates = fx["rates"]
        if code_c == "USD": toman = usd_t
        elif code_c == "USDT": toman = usd_t  # تتر تقریبا = دلار
        elif code_c in rates and rates[code_c]: toman = usd_t / rates[code_c]
        else: return f"❌ نرخ {fa} توی منبع جهانی نبود! بگو: قیمت دلار"
        return (f"{flag} قیمت زنده {fa} ({code_c})\n\n💰 1 {fa} = {toman:,.0f} تومان\n= {toman*10:,.0f} ریال\n\n📝 به حروف: {fa_num_to_words(int(toman))} تومان\n\nمنبع: {fx['source']}\n⏰ {fx['updated'] or 'همین چند دقیقه پیش'}\n⚠️ نرخ بازار آزاده، نه نرخ رسمی بانک مرکزی!")
    # --- حالت 3: تبدیل مبلغ ---
    if not re.search(r'[\d۰-۹]', text):
        return None
    # جهت: "تومان به دلار" یا "دلار به تومان" یا "تومان چند دلار"
    src_is_toman = has_toman_rial and ("تومان" in text.split("به")[0] if "به" in text else ("تومان" in text and "دلار" in text and text.find("تومان") < text.find("دلار")))
    # دقیق‌تر: اگه "تومان به دلار" یا "تومان چند دلار" -> تومان -> ارز | اگه "دلار به تومان" -> ارز -> تومان
    if re.search(r'(تومان|تومن|ریال).*?(به|چند|چقدر).*?(دلار|یورو|پوند|درهم|لیر|یوان|فرانک|تتر)', text) or re.search(r'(تومان|تومن|ریال).*?(دلار|یورو|پوند)', text) and "به" not in text:
        src_is_toman = True
    if re.search(r'(دلار|یورو|پوند|درهم|لیر|یوان|فرانک|تتر).*?(به|چند|چقدر).*?(تومان|تومن|ریال)', text):
        src_is_toman = False
    amount = _parse_fx_amount(text)
    if amount is None: return None
    fx = get_fx_rates()
    if not fx["usd_toman"]:
        return "❌ نتونستم قیمت زنده رو بگیرم! چند دقیقه دیگه دوباره بگو."
    usd_t = fx["usd_toman"]; rates = fx["rates"]
    target = _find_fx_currency(text)
    if not target:
        target = ("USD", "🇺🇸", "دلار آمریکا")
    code_c, flag, fa = target
    # نرخ 1 واحد ارز به تومان
    if code_c == "USD": rate_toman = usd_t
    elif code_c == "USDT": rate_toman = usd_t
    elif code_c in rates and rates[code_c]: rate_toman = usd_t / rates[code_c]
    else: return f"❌ نرخ {fa} توی منبع جهانی نبود!"
    if src_is_toman:
        # تومان -> ارز: اول بفهم ریال بوده یا تومان
        is_rial = "ریال" in text and "تومان" not in text.split("به")[0] if "به" in text else ("ریال" in text and "تومان" not in text)
        toman_amount = amount / 10 if is_rial else amount
        res = toman_amount / rate_toman
        unit_src = "ریال" if is_rial else "تومان"
        return (f"{flag} تبدیل {unit_src} به {fa} (نرخ زنده)\n\n💰 {amount:,.0f} {unit_src} (= {toman_amount:,.0f} تومان)\n= {res:,.2f} {fa} ({code_c})\n\n📝 به حروف: {fa_num_to_words(int(res))} {fa}\n\n💱 نرخ الان: 1 {fa} = {rate_toman:,.0f} تومان\nمنبع: {fx['source']}\n⏰ {fx['updated'] or 'همین چند دقیقه پیش'}")
    else:
        # ارز -> تومان
        toman_res = amount * rate_toman
        return (f"{flag} تبدیل {fa} به تومان (نرخ زنده)\n\n💰 {amount:,.0f} {fa} ({code_c})\n= {toman_res:,.0f} تومان\n= {toman_res*10:,.0f} ریال\n\n📝 به حروف: {fa_num_to_words(int(toman_res))} تومان\n\n💱 نرخ الان: 1 {fa} = {rate_toman:,.0f} تومان\nمنبع: {fx['source']}\n⏰ {fx['updated'] or 'همین چند دقیقه پیش'}")
    return None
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
# --- QR Code Reader (مثل Google Lens) - برای جیمیل / تایید دو مرحله‌ای ---
import hashlib as _hashlib_qr, hmac as _hmac_qr, struct as _struct_qr, base64 as _b64_qr, urllib.parse as _urlparse_qr
def _totp_code(secret):
    try:
        key = _b64_qr.b32decode(secret.strip().replace(" ", "").upper())
        counter = int(time.time() // 30)
        msg = _struct_qr.pack(">Q", counter)
        h = _hmac_qr.new(key, msg, _hashlib_qr.sha1).digest()
        o = h[-1] & 0x0F
        code_num = (_struct_qr.unpack(">I", h[o:o+4])[0] & 0x7FFFFFFF) % 1000000
        remain = 30 - int(time.time() % 30)
        return f"{code_num:06d}", remain
    except Exception:
        return None, 0
def _parse_otpauth(data):
    try:
        u = _urlparse_qr.urlparse(data)
        q = _urlparse_qr.parse_qs(u.query)
        secret = (q.get("secret", [""])[0] or "").strip()
        issuer = (q.get("issuer", [""])[0] or "").strip()
        label = _urlparse_qr.unquote(u.path.lstrip("/"))
        account = label.split(":", 1)[-1] if ":" in label else label
        if not issuer and ":" in label: issuer = label.split(":", 1)[0]
        return {"secret": secret, "issuer": issuer, "account": account}
    except Exception:
        return None
def decode_qr_from_bytes(img_bytes):
    try:
        import cv2, numpy as np
        arr = np.frombuffer(img_bytes, np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None: return []
        det = cv2.QRCodeDetector()
        # نسخه‌های مختلف عکس رو امتحان کن - برای QR های شلوغ / تار / کوچیک
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        variants = [img, gray]
        try:
            _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            variants.append(th)
            variants.append(cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 51, 10))
            variants.append(cv2.bitwise_not(gray))
        except Exception: pass
        for base in variants:
            for scale in [1.0, 2.0, 3.0, 0.5]:
                try:
                    test = base if scale == 1.0 else cv2.resize(base, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
                    try:
                        ok, texts, _, _ = det.detectAndDecodeMulti(test)
                        if ok and texts:
                            out = [t for t in texts if t]
                            if out: return out
                    except Exception: pass
                    data, _, _ = det.detectAndDecode(test)
                    if data: return [data]
                except Exception: continue
        # تلاش آخر با pyzbar اگه نصب بود
        try:
            from pyzbar.pyzbar import decode as _zbar
            for d in _zbar(gray):
                try:
                    t = d.data.decode("utf-8", errors="ignore")
                    if t: return [t]
                except Exception: pass
        except Exception: pass
        return []
    except Exception as e:
        print(f"QR decode error: {e}")
        return []
def decode_qr_from_url(url):
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, headers=headers, timeout=20)
        r.raise_for_status()
        return decode_qr_from_bytes(r.content)
    except Exception as e:
        print(f"QR URL error: {e}")
        return []
def format_qr_result(data):
    data = (data or "").strip()
    if not data: return None
    if data.startswith("otpauth://"):
        info = _parse_otpauth(data)
        if info and info["secret"]:
            code_num, remain = _totp_code(info["secret"])
            out = "✅ QR رو خوندم! این QR تایید دو مرحله‌ایه!\n\n"
            if info["issuer"]: out += f"🏢 سرویس: {info['issuer']}\n"
            if info["account"]: out += f"👤 اکانت: {info['account']}\n"
            out += f"🔑 Secret: `{info['secret']}`\n\n"
            if code_num:
                out += f"🔢 کد الان (6 رقمی): **{code_num}**\n⏰ تا {remain} ثانیه دیگه معتبره!\n\n"
                out += "👉 همین کد رو توی جیمیل بزن تا تایید بشه!\n"
                out += "👉 اگه نشد، 30 ثانیه صبر کن و دوباره عکس رو بفرست تا کد جدید بدم!\n"
            out += "\n⚠️ این Secret رو به هیچ‌کس نده! هرکی داشته باشه می‌تونه به حسابت وارد بشه!"
            return out
        return f"✅ QR رو خوندم!\n\n📄 متن داخلش:\n`{data}`"
    if data.startswith("http"):
        share = make_qr_share_link(data)
        return f"✅ QR رو خوندم!\n\n🔗 لینک داخلش:\n{data}\n\n👉 روش کلیک کن تا باز بشه!\n\n🔄 لینک QR این متن برای ارسال:\n{share}\n\n👉 این لینک رو برای هرکی بفرستی، QR رو می‌بینه!"
    share = make_qr_share_link(data)
    return f"✅ QR رو خوندم!\n\n📄 متن داخلش:\n{data}\n\n🔄 لینک QR این متن برای ارسال:\n{share}\n\n👉 این لینک رو برای هرکی بفرستی، QR رو می‌بینه!"

# --- ساخت QR + تبدیل QR به لینک قابل ارسال ---
def make_qr_share_link(text):
    # لینک قابل ارسال که هرکی باز کنه QR رو می‌بینه - بدون نیاز به آپلود عکس!
    import urllib.parse as _up
    return "https://api.qrserver.com/v1/create-qr-code/?size=500x500&data=" + _up.quote(text or "")
def make_qr_image_bytes(text):
    # ساخت عکس QR از متن / لینک - اول با کتابخانه qrcode، اگه نبود با api.qrserver
    try:
        import qrcode, io
        img = qrcode.make(text)
        buf = io.BytesIO(); img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        try:
            r = requests.get(make_qr_share_link(text), timeout=20)
            r.raise_for_status()
            return r.content
        except Exception as e:
            print(f"QR make error: {e}")
            return None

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
        [InlineKeyboardButton("💱 تومان ↔ ریال", callback_data="convert"), InlineKeyboardButton("💵 قیمت ارز", callback_data="fx"), InlineKeyboardButton("🧠 عمیق فکر کن", callback_data="think"), InlineKeyboardButton("⚖️ از 2 طرف ببین", callback_data="debate")],
        [InlineKeyboardButton("➡ ادامه بده", callback_data="more"), InlineKeyboardButton("✂ کوتاهتر", callback_data="shorter")],
        [InlineKeyboardButton("💡 مثال بزن", callback_data="example"), InlineKeyboardButton("🌐 ترجمه", callback_data="translate")],
        [InlineKeyboardButton("🔍 تحلیل کن", callback_data="analyze"), InlineKeyboardButton("🧹 پاک کردن حافظه", callback_data="clear")],
        [InlineKeyboardButton("📷 QR بخون", callback_data="qr_help")],
        [InlineKeyboardButton("✨ ساخت QR", callback_data="qr_make_help")],
        [InlineKeyboardButton("🔍 سرچ گوگل", callback_data="search_help"), InlineKeyboardButton("📷 عکس 1 تا 8 مگ", callback_data="pic_help")],
        [InlineKeyboardButton("🌐 باز کردن گوگل", callback_data="google_help")]
    ]
    return InlineKeyboardMarkup(kb)

def get_history(context):
    if "history" not in context.user_data: context.user_data["history"] = []
    return context.user_data["history"]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه"); return
    await update.message.reply_text("سلام شاهرخ! 🤖🧠\nحافظه فعاله!\nحالا ویس هم میفهمم! 🎤\nموزیک رو با موتور Spotify پیدا میکنم! 🎵\nکافیه بگی: آهنگ + اسم آهنگ\n\n📷 جدید: QR هم می‌خونم!\nعکس QR جیمیل رو بفرست تا کد تایید دو مرحله‌ای رو بدم!")


def parse_tor_bridges(text):
    # پیدا کردن خط‌های obfs4 / obfs3 / snowflake / meek / webtunnel توی متن
    bridges = []
    # obfs4 می‌تونه چند خطی باشه: cert=... ممکنه توی خط بعدی باشه (تلگرام می‌شکنه)
    flat = re.sub(r'\s+', ' ', text or '')
    # الگوی کامل obfs4: obfs4 IP:PORT FINGERPRINT cert=... iat-mode=...
    pat = re.compile(r'obfs4\s+([0-9]{1,3}(?:\.[0-9]{1,3}){3}:\d{1,5})\s+([0-9A-Fa-f]{40})\s+cert=([A-Za-z0-9+/=]+)(?:\s+iat-mode=(\d))?')
    for m in pat.finditer(flat):
        ipport, fp, cert, iat = m.group(1), m.group(2).upper(), m.group(3), m.group(4) or '?'
        ip = ipport.split(':')[0]
        ok_ip = all(0 <= int(x) <= 255 for x in ip.split('.'))
        bridges.append({"type": "obfs4", "addr": ipport, "fp": fp, "cert": cert, "iat": iat, "valid": ok_ip and len(cert) >= 20})
    # snowflake / webtunnel / meek ساده
    for kw in ["snowflake", "webtunnel", "meek", "obfs3"]:
        if kw in (text or '').lower():
            for m in re.finditer(kw + r'\s+[^\n]{5,200}', text or '', re.I):
                bridges.append({"type": kw, "addr": m.group(0).strip()[:200], "fp": "", "cert": "", "iat": "", "valid": True})
    return bridges

def analyze_tor_bridges(text):
    bridges = parse_tor_bridges(text)
    if not bridges:
        return None
    # تکراری‌ها
    seen = set(); uniq = []
    for b in bridges:
        key = (b.get("addr"), b.get("fp"))
        if key not in seen:
            seen.add(key); uniq.append(b)
    valid = [b for b in uniq if b.get("valid")]
    invalid = [b for b in uniq if not b.get("valid")]
    iat0 = sum(1 for b in uniq if b.get("iat") == "0")
    iat1 = sum(1 for b in uniq if b.get("iat") == "1")
    iat2 = sum(1 for b in uniq if b.get("iat") == "2")
    ips = [b["addr"].split(":")[0] for b in uniq if b.get("addr")]
    out = []
    out.append(f"🌉 تحلیل پل‌های تور (obfs4) - {len(uniq)} پل پیدا کردم!")
    out.append(f"\n✅ سالم (فرمت درست): {len(valid)} تا")
    if invalid:
        out.append(f"❌ خراب / ناقص: {len(invalid)} تا - اینا رو ذخیره نکن!")
    out.append(f"\n📊 iat-mode (نحوه مخفی‌سازی ترافیک):")
    out.append(f"• iat-mode=0: {iat0} تا (سریع‌تر، مخفی‌سازی کمتر)")
    out.append(f"• iat-mode=1: {iat1} تا (تعادل سرعت و مخفی‌سازی)")
    out.append(f"• iat-mode=2: {iat2} تا (بیشترین مخفی‌سازی، کندتر)")
    out.append(f"\n🌍 IP های متفاوت: {len(set(ips))} تا")
    if len(set(ips)) < len(uniq):
        out.append("⚠️ چند پل روی یه IP هستن - اگه اون IP فیلتر بشه، همه‌شون می‌پرن!")
    out.append("\n📋 خلاصه هر پل:")
    for i, b in enumerate(uniq, 1):
        mark = "✅" if b.get("valid") else "❌"
        out.append(f"{mark} {i}. {b.get('addr')} | iat={b.get('iat')} | fp={b.get('fp','')[:8]}...")
    out.append("\n💡 نظر من:")
    if len(valid) >= 3:
        out.append("• این لیست به درد ذخیره کردن می‌خوره! حداقل ۳ تا پل سالم داری.")
        out.append("• همه رو یه جا نذار - ۳ تا رو توی Tor Browser بذار، بقیه رو برای بعد نگه دار (پشتیبان).")
        out.append("• اگه یه پل وصل نشد، یعنی از کار افتاده یا فیلتر شده - پاکش کن و بعدی رو امتحان کن.")
    elif len(valid) >= 1:
        out.append("• فقط ۱-۲ تا پل سالم داری - ذخیره کن ولی کافی نیست، چند تا پل دیگه هم بگیر.")
    else:
        out.append("• هیچ پل سالمی پیدا نکردم - این لیست رو ذخیره نکن، یه لیست جدید بگیر.")
    out.append("\n⚙️ نحوه استفاده (کلی): توی Tor Browser برو به Settings > Connection > Bridges > گزینه 'Provide a bridge' رو بزن و این خط‌ها رو همون‌طوری که هستن، کامل کپی کن (با cert و iat-mode). هر خط = یه پل.")
    out.append("\n⚠️ نکته امنیتی: پل‌ها رو برای کسی نفرست! پل خصوصی‌تر = دیرتر فیلتر میشه. و هیچ‌وقت پل رو با اطلاعات شخصیت قاطی نکن.")
    out.append("\n🔁 می‌خوای دوباره تست کنم؟ فقط پل‌های جدید رو بفرست + بنویس: 'تحلیل پل'")
    return "\n".join(out)


# ============ متخصص VPN / پروکسی ============
VPN_EXPERT_PROMPT = """تو متخصص فیلترشکن و پروکسی هستی. کار تو:
1. از روی متن عکس (OCR) یا کانفیگ، بگو این چه برنامه‌ایه (V2rayNG, NekoBox, Hiddify, Streisand, Tor Browser, WireGuard, OpenVPN, ...)
2. ساختار داخلیش رو توضیح بده: هر دکمه / فیلد چیه و چیکار می‌کنه
3. قدم به قدم راهنمایی کن که کجا چی رو بزنه تا وصل بشه
4. اگه کانفیگ خرابه، بگو کجاش خرابه
5. هیچ‌وقت رمز / کلید خصوصی کاربر رو برای کسی نفرست، فقط تحلیل کن.
قانون مهم: اگه بینایی گفته v2rayN ولی منوی چپ Home / Profiles / Proxy / Settings هست و سمت راست TUN + System proxy + Chain proxy + Local proxies 8080/1080 هست، برنامه Usque هست نه v2rayN - اسم رو تصحیح کن و نگو v2rayN! اسم برنامه رو از نوار عنوان پنجره (بالا چپ) بخون، حدس نزن. هیچ‌وقت از تگ HTML مثل <br> یا <table> استفاده نکن - فقط متن ساده و خط جدید! جواب رو به فارسی ساده، قدم به قدم، با شماره بده. اگه مطمئن نیستی، بگو 'مطمئن نیستم' و حدس نزن."""
def _b64url_decode(s):
    import base64 as _b
    s = (s or '').strip().replace('-', '+').replace('_', '/')
    s += '=' * (-len(s) % 4)
    try: return _b.b64decode(s).decode('utf-8', errors='ignore')
    except Exception: return ''

def parse_vpn_configs(text):
    out = []
    t = text or ''
    # VLESS
    for m in re.finditer(r'vless://([^@\s#]+)@([^:\s#]+):(\d+)([^\s#]*)(?:#([^\s]*))?', t):
        q = {}
        try:
            import urllib.parse as _up
            q = dict(_up.parse_qsl(m.group(4).lstrip('?')))
        except Exception: pass
        out.append({"proto": "VLESS", "name": __import__("urllib.parse", fromlist=["unquote"]).unquote(m.group(5) or ''), "addr": m.group(2), "port": m.group(3), "uuid": m.group(1), "transport": q.get('type','tcp'), "tls": q.get('security','none'), "sni": q.get('sni',''), "host": q.get('host',''), "path": q.get('path',''), "flow": q.get('flow',''), "raw": m.group(0)[:300]})
    # VMess
    for m in re.finditer(r'vmess://([A-Za-z0-9+/=]+)', t):
        try:
            import json as _j
            d = _j.loads(_b64url_decode(m.group(1)))
            out.append({"proto": "VMess", "name": d.get('ps',''), "addr": d.get('add',''), "port": str(d.get('port','')), "uuid": d.get('id',''), "transport": d.get('net','tcp'), "tls": d.get('tls','none'), "sni": d.get('sni',''), "host": d.get('host',''), "path": d.get('path',''), "flow": '', "raw": m.group(0)[:300]})
        except Exception: pass
    # Trojan
    for m in re.finditer(r'trojan://([^@\s#]+)@([^:\s#]+):(\d+)([^\s#]*)(?:#([^\s]*))?', t):
        q = {}
        try:
            import urllib.parse as _up
            q = dict(_up.parse_qsl(m.group(4).lstrip('?')))
        except Exception: pass
        out.append({"proto": "Trojan", "name": m.group(5) or '', "addr": m.group(2), "port": m.group(3), "uuid": '***password***', "transport": q.get('type','tcp'), "tls": 'tls', "sni": q.get('sni',''), "host": q.get('host',''), "path": q.get('path',''), "flow": '', "raw": m.group(0)[:200]})
    # Shadowsocks
    for m in re.finditer(r'(?<![A-Za-z])ss://([^\s#]+)(?:#([^\s]*))?', t):
        dec = _b64url_decode(m.group(1))
        addr = ''
        if '@' in dec: addr = dec.split('@')[-1]
        out.append({"proto": "Shadowsocks", "name": m.group(2) or '', "addr": addr.split(':')[0] if ':' in addr else addr, "port": addr.split(':')[1] if ':' in addr else '', "uuid": '', "transport": 'tcp', "tls": '-', "sni": '', "host": '', "path": '', "flow": '', "raw": m.group(0)[:200]})
    # Hysteria2 / TUIC / WireGuard / SOCKS / HTTP
    for proto, pat in [("Hysteria2", r'hysteria2://([^\s#]+)'), ("TUIC", r'tuic://([^\s#]+)'), ("WireGuard", r'wireguard://([^\s#]+)'), ("SOCKS", r'socks5?://([^\s#]+)'), ("HTTP Proxy", r'http://([^\s#]+:\d+)')]:
        for m in re.finditer(pat, t):
            if proto == "HTTP Proxy" and 'api.qrserver' in m.group(0): continue
            out.append({"proto": proto, "name": '', "addr": m.group(1).split(':')[0][:80], "port": '', "uuid": '', "transport": '', "tls": '', "sni": '', "host": '', "path": '', "flow": '', "raw": m.group(0)[:200]})
    return out

def analyze_vpn_configs(text):
    cfgs = parse_vpn_configs(text)
    bridges = parse_tor_bridges(text) if 'obfs4' in (text or '').lower() else []
    if not cfgs and not bridges:
        return None
    lines = [f"🔐 تحلیل کانفیگ VPN / پروکسی - {len(cfgs)} کانفیگ + {len(bridges)} پل تور پیدا کردم!"]
    for i, c in enumerate(cfgs, 1):
        lines.append(f"\n--- کانفیگ {i} ---")
        lines.append(f"📡 پروتکل: {c['proto']}")
        if c.get('name'): lines.append(f"🏷️ اسم: {c['name']}")
        lines.append(f"🌐 سرور: {c.get('addr')} : {c.get('port')}")
        if c.get('transport'): lines.append(f"🚚 انتقال (Transport): {c['transport']}")
        if c.get('tls'): lines.append(f"🔒 امنیت (TLS): {c['tls']}")
        if c.get('sni'): lines.append(f"🎯 SNI: {c['sni']}")
        if c.get('host'): lines.append(f"🏠 Host: {c['host']}")
        if c.get('path'): lines.append(f"📁 Path: {c['path']}")
        if c.get('flow'): lines.append(f"🌊 Flow: {c['flow']}")
        # هشدارهای ساده
        if c['proto'] == 'VLESS' and c.get('tls') in ('none',''):
            lines.append("⚠️ هشدار: این VLESS بدون TLS هست - ترافیکت رمزنگاری قوی نداره!")
        if not c.get('addr') or not c.get('port'):
            lines.append("❌ این کانفیگ ناقصه - آدرس یا پورت نداره!")
        else:
            lines.append("✅ فرمت کانفیگ درسته!")
    if bridges:
        lines.append(f"\n🌉 {len(bridges)} پل تور هم توی متن بود - برای تحلیل کامل پل‌ها بنویس: تحلیل پل")
    lines.append("\n📥 نحوه وارد کردن (کلی):")
    lines.append("• V2rayNG / NekoBox / Hiddify: دکمه + > Import from Clipboard > کانفیگ رو کپی کن و Paste کن")
    lines.append("• Tor Browser: Settings > Connection > Bridges > Provide a bridge")
    lines.append("• WireGuard: دکمه + > Scan QR / Import from file")
    lines.append("\n💡 می‌خوای قدم به قدم راهنماییت کنم؟ عکس از صفحه برنامه بفرست + بنویس: 'این برنامه چیه؟ چیکار کنم؟'")
    return "\n".join(lines)

def ocr_image_bytes(img_bytes):
    try:
        import io as _io, numpy as _np
        from PIL import Image as _PIL
        from rapidocr_onnxruntime import RapidOCR as _ROCR
        img = _PIL.open(_io.BytesIO(img_bytes))
        if img.mode != 'RGB': img = img.convert('RGB')
        engine = RapidOCR()
        variants = []
        variants.append(img)
        w, h = img.size
        if max(w, h) < 1600:
            r = 1600 / max(w, h)
            variants.append(img.resize((int(w*r), int(h*r)), _PIL.LANCZOS))
        try:
            import cv2 as _cv
            gray = _cv.cvtColor(_np.array(img), _cv.COLOR_RGB2GRAY)
            _, th = _cv.threshold(gray, 0, 255, _cv.THRESH_BINARY + _cv.THRESH_OTSU)
            variants.append(_PIL.fromarray(th))
            variants.append(_PIL.fromarray(gray))
        except Exception: pass
        for v in variants:
            try:
                result, _ = engine(_np.array(v))
                if not result: continue
                texts = []
                for item in result:
                    try:
                        if len(item) >= 2 and item[1]: texts.append(str(item[1]))
                    except Exception: pass
                joined = chr(10).join(texts)
                if len(joined.strip()) >= 10: return joined
            except Exception as e2:
                print(f"OCR variant error: {e2}")
                continue
        return ''
    except Exception as e:
        print(f"OCR error: {e}")
        return ''

def vision_describe_image(img_bytes):
    # returns (text, error) - error خالی یعنی موفق
    try:
        import base64 as _b, requests as _rq
        key = os.getenv("GROQ_API_KEY")
        if not key: return '', 'NO_GROQ_KEY'
        try:
            import io as _io
            from PIL import Image as _PIL
            im = _PIL.open(_io.BytesIO(img_bytes))
            if im.mode != 'RGB': im = im.convert('RGB')
            w, h = im.size
            if max(w, h) > 1000:
                r = 1000 / max(w, h); im = im.resize((int(w*r), int(h*r)))
            buf = _io.BytesIO(); im.save(buf, format='JPEG', quality=75)
            b64 = _b.b64encode(buf.getvalue()).decode()
        except Exception as e2:
            b64 = _b.b64encode(img_bytes).decode()
        last_err = ""
        # مدل‌های بینایی زنده گروک (آذر 1405 / دسامبر 2026 - طبق صفحه deprecation گروک): qwen3.8-27b مدل بینایی فعلی هست. llama-4-scout (مرده 2026-07-17)، llama-4-maverick (مرده 2026-03-09)، llama-3.2-vision (مرده 2025-04-14)، qwen3.6-27b (مرده 2026-09-14) رو حذف کردم!
        for model in ["qwen/qwen3.8-27b", "qwen/qwen3.6-27b"]:
            try:
                r = _rq.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"}, json={"model": model, "max_tokens": 1000, "messages": [{"role": "user", "content": [{"type": "text", "text": "STEP 1 - Read the app name from the WINDOW TITLE BAR at the very top-left of the window (e.g. Usque, V2rayNG, NekoBox, Hiddify). That title IS the app name - do NOT guess another app. STEP 2 - Is it Connected or Disconnected? STEP 3 - List all visible buttons, menus, fields and settings, and transcribe all visible text. IMPORTANT: If the left menu is Home / Profiles / Proxy / Settings AND the right panel has TUN + System proxy + Chain proxy + Local proxies 127.0.0.1:8080 and 127.0.0.1:1080, the app is Usque, NOT v2rayN - even if the UI looks similar. Never call Usque v2rayN."}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]}, timeout=90)
                if r.status_code == 200:
                    txt = (r.json().get("choices", [{}])[0].get("message", {}).get("content", "") or "").strip()
                    if txt: return txt, ""
                    last_err += model + ": empty reply; "
                else:
                    last_err += model + ": HTTP " + str(r.status_code) + " " + r.text[:200] + "; "
            except Exception as e3:
                last_err += model + ": " + str(e3)[:200] + "; "
        print(f"Vision all models failed: {last_err}")
        return "", last_err
    except Exception as e:
        print(f"Vision error: {e}")
        return "", str(e)[:200]

APP_KNOWLEDGE = {
    "usque": "Usque - VPN desktop client (Windows/Mac) based on sing-box. Supports VLESS, VMess, Trojan, Hysteria2, TUIC, Shadowsocks, WireGuard, WARP. Left menu: Home (main + Connect button), Profiles (configs/subscriptions), Proxy (outbound selection / Chain proxy), Settings. Home: big Connect button = connect/disconnect. Right side: TUN (capture traffic from all apps), System proxy (for browsers), Chain proxy (e.g. WARP via WireGuard), Local proxies: HTTP on 127.0.0.1:8080 and SOCKS5 on 127.0.0.1:1080. If Disconnected: go to Profiles, pick a config, back to Home, press Connect.",
    "v2rayng": "V2rayNG - Android client for VLESS/VMess/Trojan. + button = add config (Import from Clipboard / Scan QR). Rocket button = connect.",
    "nekobox": "NekoBox - Android client based on sing-box. Like V2rayNG but also Hysteria2 and TUIC. + = add, Play = connect.",
    "hiddify": "Hiddify - simple client. + = add link/subscription, big center button = connect.",
    "streisand": "Streisand - iOS client. + = add config/subscription, Connect = connect.",
    "tor": "Tor Browser. Settings > Connection > Bridges = add bridges. Connect = connect to Tor.",
    "wireguard": "WireGuard. + = add tunnel (Scan QR / Import file). Toggle = on/off.",
    "openvpn": "OpenVPN Connect. + = add profile (.ovpn), toggle = connect.",
}
def app_knowledge_for(text):
    low = (text or '').lower()
    for k, v in APP_KNOWLEDGE.items():
        if k in low: return v
    return ''
def clean_ai_text(t):
    import re as _re2
    t = _re2.sub(r"<[^>]+>", "", t or "")
    t = t.replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return t.strip()


async def process_text(text, update, context):
       try:
          _media = is_media_url(text or "")
          if _media:
              context.user_data["last_media_url"] = _media
              await update.message.reply_text(
                  f"🔗 لینک رو گرفتم!\n\n{_media}\n\nچی میخوای استاد؟ 👇",
                  reply_markup=media_keyboard())
              return
                  # کانفیگ VPN رو اول از همه چک کن! (چون IP و عدد دارن و نباید با قیمت ارز قاطی بشن!)
        if any(k in (text or '').lower() for k in ['vless://', 'vmess://', 'trojan://', 'ss://', 'hysteria2://', 'tuic://', 'wireguard://', 'socks5://', 'socks://']):
            vpn_res = analyze_vpn_configs(text)
            if vpn_res:
                await update.message.reply_text("دارم کانفیگ رو تحلیل میکنم... 🔐🔍")
                await send_long(update.message, vpn_res, reply_markup=get_keyboard())
                # اگه سوال هم پرسیده بود، با هوش مصنوعی هم جواب بده
                if any(k in text for k in ['؟', '?', 'چطور', 'چگونه', 'چیه', 'چیست', 'نصب', 'تنظیم', 'راهنما', 'توضیح']):
                    try:
                        msgs = [{"role": "system", "content": VPN_EXPERT_PROMPT}, {"role": "user", "content": f"این کانفیگ رو تحلیل کردم:\n{vpn_res}\n\nسوال کاربر: {text}\nقدم به قدم راهنماییش کن"}]
                        resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=msgs)
                        await send_long(update.message, resp.choices[0].message.content, reply_markup=get_keyboard())
                    except Exception as e: print(f"VPN AI error: {e}")
                    return
                return
        # پل‌های تور رو اول از همه چک کن! چون IP و عدد دارن و نباید با قیمت ارز / تبدیل تومان قاطی بشن!
        if 'obfs4' in (text or '').lower() or 'snowflake' in (text or '').lower() or 'webtunnel' in (text or '').lower():
            bridge_res = analyze_tor_bridges(text)
            if bridge_res:
                await update.message.reply_text("دارم پل‌ها رو تحلیل می‌کنم... 🌉🔍")
                await send_long(update.message, bridge_res, reply_markup=get_keyboard())
                return
        urls = re.findall(r'https?://[^\s]+', text)
        extra = ""
        is_analyze = any(k in text for k in ["تحلیل", "آنالیز", "بررسی", "analyze", "تحلیل کن"])
        is_music = any(k in text for k in ["آهنگ", "موزیک", "ترانه", "music", "song", "دانلود", "آهنگ چیه"])

        if is_music and not urls:
            await update.message.reply_text("دارم تو Spotify سرچ میکنم... 🎵⚡")
            music_result = search_music(text)
            if music_result:
                await send_long(update.message, music_result, reply_markup=get_keyboard())
                return

        # ساخت QR از متن / لینک + تبدیل به لینک قابل ارسال
        # مثال: qr بساز https://google.com  یا  ساخت qr سلام
        low = text.lower().strip()
        make_triggers = ["qr بساز", "ساخت qr", "ساختن qr", "qr درست کن", "درست کن qr", "qr بفرست", "کد qr بساز", "بساز qr", "make qr", "create qr", "qr code بساز"]
        if any(low.startswith(t) for t in make_triggers) or low in ["qr بساز", "ساخت qr"]:
            target = text.strip()
            for t in make_triggers:
                if low.startswith(t):
                    target = text.strip()[len(t):].strip(" :\n-")
                    break
            if not target:
                await update.message.reply_text("چی رو به QR تبدیل کنم؟\n\nمثال:\n• `qr بساز https://google.com`\n• `qr بساز سلام شاهرخ`\n\nبعدش هم عکس QR رو می‌فرستم هم لینکش رو!")
                return
            await update.message.reply_text("دارم QR می‌سازم... 📷✨")
            img_bytes = make_qr_image_bytes(target)
            share = make_qr_share_link(target)
            caption = f"✅ QR ساخته شد!\n\n📄 متن داخلش:\n{target}\n\n🔄 لینک QR برای ارسال:\n{share}\n\n👉 این لینک رو برای هرکی بفرستی، QR رو می‌بینه!"
            if img_bytes:
                await update.message.reply_photo(photo=img_bytes, caption=caption)
            else:
                await update.message.reply_text(caption)
            return
        # QR از روی لینک عکس: اگه گفت "QR" یا لینک عکس فرستاد
        if urls and any(k in text for k in ["qr", "کیو آر", "کیوآر", "اسکن", "بارکد"]):
            await update.message.reply_text("دارم QR رو می‌خونم... 📷🔍")
            for u in urls:
                results = decode_qr_from_url(u)
                if results:
                    for d in results:
                        await send_long(update.message, format_qr_result(d), reply_markup=get_keyboard())
                    return
            await update.message.reply_text("❌ توی این لینک QR پیدا نکردم!\nعکس رو مستقیم بفرست (بدون فشرده‌سازی) یا مطمئن شو لینک عکس باشه (jpg/png).")
            return
        if urls:
            if not is_music:
                await update.message.reply_text("لینک رو گرفتم! دارم با VirusTotal اسکن میکنم... 🔍🦠\nممکنه ۳۰ ثانیه طول بکشه...")
                vt_res = vt_scan_url(urls[0])
                if "t.me" not in urls[0] and "telegram" not in urls[0]:
                    file_res = vt_scan_link_file(urls[0])
                    if file_res and "کلید VirusTotal" not in file_res:
                        vt_res = vt_res + f"\n\n---\n\n{file_res}"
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

        if ("به عدد" in text or "به حروف" in text) and ("تومان" in text or "تومن" in text or "ریال" in text or re.search(r'[\d۰-۹]', text)):
            conv2 = convert_words_or_number(text)
            if conv2:
                await send_long(update.message, conv2, reply_markup=get_keyboard())
                return
        # ارز زنده: اول چک کن! (اگه پل تور باشه، اصلا اینجا نمی‌رسیم - بالا برگشته!)\n        if "obfs4" in text.lower():\n            pass\n        # ارز زنده: اول چک کن! چون "تومان به دلار" هم تومان داره و نباید بره توی مبدل تومان<->ریال!
        fx_res = fx_convert_text(text)
        if fx_res:
            await send_long(update.message, fx_res, reply_markup=get_keyboard())
            return
        if any(k in text for k in ["تومان", "تومن", "ریال"]) and re.search(r'[\d۰-۹]', text):
            conv = convert_currency(text)
            if conv:
                await send_long(update.message, conv, reply_markup=get_keyboard())
                return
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
            await update.message.reply_text("⚠️ متن صفحه خیلی بزرگ بود و Groq قبول نکرد! ولی نگران نباش - اسکن VirusTotal که بالا انجام شد معتبره! ✅")
        else:
            await update.message.reply_text(f"خطا: {e}")


# ===== دانلودر مدیا (یوتیوب / اینستا / تیک‌تاک) - نسخه 1506 =====
import subprocess, glob as _glob, uuid as _uuid
# 1507: همه سایت‌ها - نه فقط یوتیوب/اینستا! yt-dlp از 1000+ سایت پشتیبانی می‌کنه
ANY_URL_RE = re.compile(r'https?://[^\s]+', re.I)
# سایت‌های ویدیویی/صوتی معروف - اینا همیشه مدیا هستن
MEDIA_DOMAINS = ("youtube.com","youtu.be","instagram.com","facebook.com","fb.watch","fb.gg","tiktok.com","vm.tiktok.com","twitter.com","x.com","twitch.tv","vimeo.com","dailymotion.com","reddit.com","pinterest.","soundcloud.com","vk.com","ok.ru","telegram.org","t.me","aparat.com","youtube-nocookie.com","bilibili.com","twitch.com","streamable.com","rutube.ru","yandex.ru/video","spotify.com","mixcloud.com")
# اگه این کلمه‌ها توی پیام باشه، لینک مدیا نیست - کار دیگه‌ست (VPN، تحلیل، QR، اسکن...)
NON_MEDIA_KEYWORDS = ("vpn","وی‌پی‌ان","فیلترشکن","تحلیل","qr","اسکن","scan","قیمت","ارز","دلار","خبر","ویروس","virustotal","بساز","ترجمه","خلاصه","ادامه")
def is_media_url(text: str):
    if not text: return None
    low = text.lower()
    # دستور / کامند = مدیا نیست
    if text.strip().startswith("/"): return None
    if any(k in low for k in NON_MEDIA_KEYWORDS): return None
    m = ANY_URL_RE.search(text)
    if not m: return None
    url = m.group(0).strip().rstrip(".,)]}")
    host = url.lower()
    # 1) اگه دامنه‌اش مدیا باشه -> حتماً مدیاست (حتی اگه توی جمله باشه)
    if any(d in host for d in MEDIA_DOMAINS): return url
    # 2) اگه کل پیام فقط یه لینکه (فوروارد شده یا کپی شده) -> امتحانش کن با yt-dlp
    #    اگه سایت ویدیو نداشت، دانلودر خودش میگه "ویدیو نداشت" و برمی‌گردیم به چت
    stripped = text.strip()
    if stripped == url or stripped == url + "\n" or len(stripped.split()) == 1:
        return url
    # 3) فوروارد: تلگرام متن فوروارد رو هم با همین متن می‌فرسته، پس حالت 2 کافیه
    return None
def media_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎵 MP3 320 - دانلود صدا", callback_data="dl_mp3")],
        [InlineKeyboardButton("🎬 Video 1080 - تماشا + دانلود", callback_data="dl_1080")],
        [InlineKeyboardButton("🎬 Video 1440 - تماشا + دانلود", callback_data="dl_1440")],
    ])

_EMBEDDED_COOKIES = ''

def _get_cookiefile():
    return None
def _get_cookiefile_DISABLED():
    try:
        if _EMBEDDED_COOKIES and "SID" in _EMBEDDED_COOKIES:
            _p = "/tmp/cookies.txt"
            open(_p,"w",encoding="utf-8").write(_EMBEDDED_COOKIES)
            return _p
        if os.getenv("YT_COOKIES") and len(os.getenv("YT_COOKIES")) > 100:
            p = "/tmp/cookies.txt"
            open(p,"w",encoding="utf-8").write(os.getenv("YT_COOKIES"))
            return p
        for cand in ("cookies.txt","./cookies.txt","/tmp/cookies.txt","www.youtube.com_cookies.txt","./www.youtube.com_cookies.txt"):
            if os.path.exists(cand) and os.path.getsize(cand) > 100:
                try:
                    _t = open(cand, encoding="utf-8", errors="ignore").read()
                    if ("SID" in _t or "youtube" in _t.lower()):
                        return cand
                except:
                    return cand
        print("cookie: NOT FOUND!")
    except Exception as e:
        print(f"cookie check failed: {e}")
    return None

def _cookie_status_text():
    cf = _get_cookiefile()
    if not cf:
        return "KOOKI_NIST"
    try:
        sz = os.path.getsize(cf)
        lines = len(open(cf, encoding="utf-8", errors="ignore").readlines())
        return f"KOOKI_HAST: {cf} | {sz} bytes | {lines} lines"
    except Exception as e:
        return f"KOOKI_HAST: {cf}"

def _try_piped(url: str, mode: str, outdir: str):
    # Piped: مثل Invidious ولی API ساده‌تر و معمولاً پایدارتر!
    import requests as _rq, re as _re
    m = _re.search(r'(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})', url)
    if not m: raise RuntimeError("لینک یوتیوب نیست!")
    vid = m.group(1)
    instances = ["https://pipedapi.kavin.rocks","https://pipedapi.adminforge.de","https://pipedapi.leptons.xyz","https://pipedapi.r4fo.com","https://api-piped.mha.fi"]
    last=None
    for base in instances:
        try:
            r = _rq.get(f"{base}/streams/{vid}", timeout=20, headers={"User-Agent":"Mozilla/5.0"})
            if r.status_code!=200: continue
            j=r.json()
            title=_re.sub(r'[^\w\s\-\.]','',j.get("title","media") or "media")[:80] or "media"
            if mode=="dl_mp3":
                cands=[f for f in (j.get("audioStreams") or []) if f.get("url")]
                cands.sort(key=lambda x: x.get("bitrate",0), reverse=True)
                if not cands: continue
                rr=_rq.get(cands[0]["url"], timeout=120, headers={"User-Agent":"Mozilla/5.0"})
                if rr.status_code!=200 or len(rr.content)<10000: continue
                import subprocess as _sp
                raw=os.path.join(outdir,_uuid.uuid4().hex[:8]+".webm")
                open(raw,"wb").write(rr.content)
                out=os.path.join(outdir,_uuid.uuid4().hex[:8]+".mp3")
                try:
                    _sp.run(["ffmpeg","-y","-i",raw,out], capture_output=True, timeout=90)
                    if os.path.exists(out) and os.path.getsize(out)>10000:
                        try: os.remove(raw)
                        except: pass
                        return out,title
                except: pass
                try: os.rename(raw,out)
                except: pass
                return out,title
            else:
                h=1080 if mode=="dl_1080" else 1440
                cands=[]
                for f in (j.get("videoStreams") or []):
                    if not f.get("url"): continue
                    try: res=int(str(f.get("quality","0p")).replace("p",""))
                    except: res=0
                    # فقط mp4 با صدا (نه فقط ویدیو!)
                    if res<=h and res>0 and f.get("mimeType","").startswith("video/mp4"):
                        cands.append((res,f))
                if not cands:
                    # اگه mp4 با صدا نبود، هر ویدیویی رو بگیر (yt-dlp هم جدا می‌گیره، ولی Piped جدا نمی‌ده!)
                    for f in (j.get("videoStreams") or []):
                        if f.get("url"):
                            try: res=int(str(f.get("quality","0p")).replace("p",""))
                            except: res=0
                            if res<=h: cands.append((res,f))
                cands.sort(key=lambda x: x[0], reverse=True)
                if not cands: continue
                rr=_rq.get(cands[0][1]["url"], timeout=180, headers={"User-Agent":"Mozilla/5.0"})
                if rr.status_code!=200 or len(rr.content)<10000: continue
                out=os.path.join(outdir,_uuid.uuid4().hex[:8]+".mp4")
                open(out,"wb").write(rr.content)
                return out,title
        except Exception as e:
            last=e; print(f"piped {base} failed: {e}"); continue
    raise RuntimeError(f"Piped هم نتونست: {last}")

def _try_invidious(url: str, mode: str, outdir: str):
    # فالبک طلایی: Invidious - سرورهای Invidious از طرف خودشون ویدیو رو از یوتیوب می‌گیرن، IP رندر مهم نیست!
    import requests as _rq, re as _re
    m = _re.search(r'(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})', url)
    if not m: raise RuntimeError("این لینک یوتیوب نیست!")
    vid = m.group(1)
    instances = ["https://inv.nadeko.net","https://inv.us.projectsegfau.lt","https://invidious.privacyredirect.com","https://yv.privacyredirect.com","https://iv.datura.network","https://inv.vern.cc","https://invidious.flokinet.to"]
    last = None
    for base in instances:
        try:
            r = _rq.get(f"{base}/api/v1/videos/{vid}", timeout=20, headers={"User-Agent":"Mozilla/5.0"})
            if r.status_code != 200: continue
            j = r.json()
            title = j.get("title","media") or "media"
            title = _re.sub(r'[^\w\s\-\.]','',title)[:80] or "media"
            cands = []
            if mode == "dl_mp3":
                # بهترین صدا
                for f in (j.get("adaptiveFormats") or []):
                    if f.get("type","").startswith("audio/"):
                        cands.append(f)
                cands.sort(key=lambda x: x.get("bitrate",0), reverse=True)
                ext = "mp3"
                # Invidious صدا رو معمولاً webm/opus میده - باید به mp3 تبدیل بشه، اگه ffmpeg نبود همون فایل رو می‌فرستیم!
                # برای سادگی: فایل رو با پسوند درست دانلود می‌کنیم، تلگرام خودش پخشش می‌کنه!
                if cands:
                    dl = cands[0].get("url")
                    if dl:
                        rr = _rq.get(dl, timeout=120, headers={"User-Agent":"Mozilla/5.0"})
                        if rr.status_code==200 and len(rr.content)>10000:
                            # سعی کن با ffmpeg به mp3 تبدیل کنی، اگه نشد همون رو بفرست
                            import tempfile as _tf, subprocess as _sp
                            raw = os.path.join(outdir, _uuid.uuid4().hex[:8] + ".webm")
                            open(raw,"wb").write(rr.content)
                            out = os.path.join(outdir, _uuid.uuid4().hex[:8] + ".mp3")
                            try:
                                _sp.run(["ffmpeg","-y","-i",raw,out], capture_output=True, timeout=90)
                                if os.path.exists(out) and os.path.getsize(out)>10000:
                                    try: os.remove(raw)
                                    except: pass
                                    return out, title
                            except: pass
                            # ffmpeg نبود: همون webm رو به اسم mp3 برگردون (تلگرام پخش می‌کنه!)
                            try: os.rename(raw, out)
                            except: pass
                            return out, title
            else:
                h = 1080 if mode=="dl_1080" else 1440
                for f in (j.get("formatStreams") or []):
                    try:
                        res = int(str(f.get("resolution","0p")).replace("p",""))
                    except: res = 0
                    if res <= h and f.get("url"):
                        cands.append((res,f))
                cands.sort(key=lambda x: x[0], reverse=True)
                if cands:
                    dl = cands[0][1].get("url")
                    rr = _rq.get(dl, timeout=180, headers={"User-Agent":"Mozilla/5.0"})
                    if rr.status_code==200 and len(rr.content)>10000:
                        out = os.path.join(outdir, _uuid.uuid4().hex[:8] + ".mp4")
                        open(out,"wb").write(rr.content)
                        return out, title
            last = "Invidious فرمت مناسب پیدا نکرد"
        except Exception as e:
            last = e
            print(f"invidious {base} failed: {e}")
            continue
    raise RuntimeError(f"Invidious هم نتونست: {last}")

def _try_cobalt(url: str, mode: str, outdir: str):
    # فالبک: اگه یوتیوب yt-dlp رو بلاک کرد، از Cobalt استفاده کن (سرور Cobalt IP تمیز داره!)
    # Cobalt API: https://api.cobalt.tools
    import requests as _rq
    is_audio = (mode == "dl_mp3")
    payload = {"url": url, "vCodec": "h264", "vQuality": "1080" if mode=="dl_1080" else "1440",
               "aFormat": "mp3" if is_audio else "best", "isAudioOnly": is_audio, "isNoTTWatermark": True, "filenamePattern": "basic"}
    if mode == "dl_1080": payload["vQuality"] = "1080"
    if mode == "dl_1440": payload["vQuality"] = "1440"
    # Cobalt instance های عمومی - به ترتیب امتحان کن
    for api in ("https://api.cobalt.tools", "https://cobalt-api.kwiatekmiki.com", "https://api.cobalt.tools/"):
        try:
            r = _rq.post(api, json=payload, headers={"Accept":"application/json","Content-Type":"application/json"}, timeout=30)
            if r.status_code != 200: continue
            j = r.json()
            tunnel = j.get("url")
            if not tunnel: continue
            ext = "mp3" if is_audio else "mp4"
            out = os.path.join(outdir, _uuid.uuid4().hex[:8] + "." + ext)
            rr = _rq.get(tunnel, timeout=120, headers={"User-Agent":"Mozilla/5.0"})
            if rr.status_code != 200 or len(rr.content) < 10000: continue
            open(out,"wb").write(rr.content)
            title = j.get("filename","media") or "media"
            return out, title
        except Exception as e:
            print(f"cobalt {api} failed: {e}")
            continue
    raise RuntimeError("Cobalt هم نتونست دانلود کنه!")

def _run_ytdlp(url: str, mode: str, outdir: str):
    import yt_dlp
    uid = _uuid.uuid4().hex[:8]
    base = os.path.join(outdir, uid)
    is_yt = "youtube.com" in url or "youtu.be" in url
    _has_cookie = _get_cookiefile() is not None
    print(f"yt-dlp: has_cookie={_has_cookie}")
    if is_yt:
        if _has_cookie:
            attempts = [
                {"player_client": ["web"]},
                {"player_client": ["web","android","ios"]},
                {"player_client": ["android"], "player_skip": ["webpage","configs"]},
                {"player_client": ["ios"], "player_skip": ["webpage","configs"]},
            ]
        else:
            attempts = [
                {"player_client": ["android"], "player_skip": ["webpage","configs"]},
                {"player_client": ["ios"], "player_skip": ["webpage","configs"]},
                {"player_client": ["web","android","ios"]},
                {"player_client": ["android_music"], "player_skip": ["webpage"]},
            ]
    else:
        attempts = [{}]
    last_err = None
    for ai, ext_args in enumerate(attempts):
        try:
            if mode == "dl_mp3":
                opts = {"format": "bestaudio/best", "outtmpl": base + ".%(ext)s",
                        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "320"}],
                        "quiet": True, "no_warnings": True, "noplaylist": True, "max_filesize": 500*1024*1024,
                        "http_headers": {"User-Agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"},
                        "extractor_args": {"youtube": ext_args} if is_yt else {}}
            else:
                h = "1080" if mode == "dl_1080" else "1440"
                opts = {"format": f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<={h}]+bestaudio/best[height<={h}]/best",
                        "outtmpl": base + ".%(ext)s", "merge_output_format": "mp4",
                        "quiet": True, "no_warnings": True, "noplaylist": True, "max_filesize": 500*1024*1024,
                        "http_headers": {"User-Agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"},
                        "extractor_args": {"youtube": ext_args} if is_yt else {}}
            _cf = _get_cookiefile()
            if _cf: opts["cookiefile"] = _cf
            # PO Token: اگه پلاگین bgutil نصب باشه، yt-dlp خودش ازش استفاده می‌کنه!
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = (info or {}).get("title", "media") or "media"
            cands = _glob.glob(base + ".*")
            if not cands:
                raise RuntimeError("فایل دانلود نشد!")
            cands.sort(key=lambda x: (x.endswith(".mp3"), os.path.getsize(x)), reverse=True)
            return cands[0], title
        except Exception as e:
            last_err = e
            print(f"yt-dlp attempt {ai+1}/{len(attempts)} failed: {e}")
            # فایل‌های ناقص رو پاک کن تا تلاش بعدی تمیز باشه
            for f in _glob.glob(base + ".*"):
                try: os.remove(f)
                except: pass
            # اگه خطا "Sign in / not a bot" بود، برو تلاش بعدی - اگه آخرین تلاش بود، خطا رو بده بالا
            if ai < len(attempts)-1:
                continue
            raise last_err
    # اگه همه تلاش‌های yt-dlp برای یوتیوب شکست خورد: اول Piped، بعد Invidious، بعد Cobalt!
    if is_yt:
        try:
            print("yt-dlp failed, trying Piped fallback...")
            return _try_piped(url, mode, outdir)
        except Exception as pe:
            print(f"Piped fallback failed: {pe}")
        try:
            print("Piped failed, trying Invidious fallback...")
            return _try_invidious(url, mode, outdir)
        except Exception as ie:
            print(f"Invidious fallback failed: {ie}")
        try:
            print("Invidious failed, trying Cobalt fallback...")
            return _try_cobalt(url, mode, outdir)
        except Exception as ce:
            print(f"Cobalt fallback failed: {ce}")
    raise last_err or RuntimeError("دانلود نشد!")

async def handle_media_download(update, context, mode: str):
    try:
        q=update.callback_query
        await q.answer("YouTube download OFF")
        await q.message.reply_text("📵 دانلود یوتیوب خاموشه استاد! برگشتیم به تنظیمات اولیه ✅", reply_markup=get_keyboard())
    except Exception: pass
    return
async def handle_media_download_DISABLED(update, context, mode: str):
    q = update.callback_query
    url = context.user_data.get("last_media_url")
    if not url:
        await q.edit_message_text("❌ لینک پیدا نشد! دوباره لینک رو بفرست."); return
    label = {"dl_mp3": "🎵 MP3 320", "dl_1080": "🎬 Video 1080", "dl_1440": "🎬 Video 1440"}[mode]
    try: await q.edit_message_text(f"⏳ دارم دانلود می‌کنم... {label}\n🔗 {url}\n\n(ممکنه ۳۰ ثانیه تا ۲ دقیقه طول بکشه، صبر کن!)")
    except: pass
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="media_")
    try:
        loop = asyncio.get_running_loop()
        fpath, title = await loop.run_in_executor(None, _run_ytdlp, url, mode, tmpdir)
        size = os.path.getsize(fpath)
        size_mb = size / 1024 / 1024
        safe_title = re.sub(r'[^\w\s\-\.]', '', title)[:80] or "media"
        if size_mb > 49.5:
            await q.message.reply_text(f"⚠️ فایل خیلی بزرگه: {size_mb:.1f} مگ!\nتلگرام بیشتر از ۵۰ مگ نمی‌فرسته!\n\n💡 راه‌حل:\n• برای ویدیوهای طولانی، MP3 320 رو بزن (خیلی کوچیک‌تره!)\n• یا 1080 رو به جای 1440 امتحان کن!\n\n🏷 {safe_title}")
            return
        cap = f"✅ آماده‌ست استاد!\n\n🏷 {safe_title}\n{label} | 📦 {size_mb:.1f} مگ\n\n👀 برای تماشا: روی Play بزن!\n⬇️ برای دانلود: روی ۳ نقطه → Save بزن!"
        # ارسال: ویدیو = قابل تماشا + دانلود، صدا = قابل گوش دادن + دانلود
        with open(fpath, "rb") as f:
            if mode == "dl_mp3":
                await q.message.reply_audio(audio=f, caption=cap, title=safe_title, performer="Shahrokh Bot")
            else:
                await q.message.reply_video(video=f, caption=cap, supports_streaming=True)
        await q.message.reply_text("✅ فرستادم! هم می‌تونی تماشا / گوش کنی، هم دانلود کنی! 🎉", reply_markup=get_keyboard())
    except Exception as e:
        err = str(e)
        if "Private" in err or "Login required" in err or "login" in err.lower():
            msg = "❌ این پست خصوصیه یا نیاز به لاگین داره!\nپیج‌های عمومی رو بفرست، اونا اوکی‌ان!"
        elif "Sign in to confirm" in err or "not a bot" in err or "cookies" in err.lower():
            msg = "❌ یوتیوب IP رندر رو بلاک کرده! (yt-dlp + Piped + Invidious + Cobalt رو امتحان کردم!)\n\n💡 راه قطعی: فایل cookies.txt یوتیوب رو بذار توی گیت‌هاب!\n(توی مرورگرت با اکانت گوگل لاگین کن، با افزونه Get cookies.txt Locally خروجی بگیر، فایل رو بذار کنار main.py)\n\n❌ یوتیوب گفت: مطمئن نیستم ربات نیستی! (IP رندر رو بلاک کرده!)\n\n💡 راه‌حل:\n1️⃣ 5 دقیقه صبر کن، دوباره همون لینک رو بفرست (گاهی خودش درست میشه!)\n2️⃣ یه لینک دیگه از همون آهنگ بفرست!\n3️⃣ اگه بازم نشد، بگو کوکی یوتیوب رو به ربات اضافه کنم (با یه فایل cookies.txt)!"
        elif "Video unavailable" in err or "removed" in err.lower():
            msg = "❌ این ویدیو پاک شده یا در دسترس نیست!"
        elif "ffmpeg" in err.lower() or "ffprobe" in err.lower():
            msg = "❌ تبدیل MP3 نیاز به ffmpeg داره که روی رندر نصب نیست! دوباره 1080 رو امتحان کن، یا بگو نصبش کنم!"
        elif "Unsupported URL" in err or "No video" in err or "Unable to extract" in err:
            msg = "❌ این لینک ویدیو / صدا نداشت!\n\nاین سایت توی لیست yt-dlp نبود یا فقط عکس/متن بود!\n💡 لینک ویدیو (یوتیوب، اینستا، فیسبوک، تیک‌تاک، آپارات، توییتر، توییچ، ویمو و ...) رو بفرست!"
        else:
            msg = f"❌ دانلود نشد!\nخطا: {err[:400]}\n\n💡 دوباره امتحان کن، یا یه لینک دیگه بفرست!"
        try: await q.message.reply_text(msg, reply_markup=get_keyboard())
        except: await q.edit_message_text(msg)
    finally:
        try:
            import shutil as _sh; _sh.rmtree(tmpdir, ignore_errors=True)
        except: pass


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        _t=(update.message.text or "").strip() if update.message else ""
        if _t.startswith("سرچ ") or _t.startswith("سرچ:"):
            _qq=_clean_q(_t[4:].strip().lstrip(":").strip())
            context.args=_qq.split() if _qq else []
            await search_cmd(update, context); return
        if _t.startswith("عکس ") or _t.startswith("عکس:"):
            _qq=_clean_q(_t[3:].strip().lstrip(":").strip())
            context.args=_qq.split() if _qq else []
            await pic_cmd(update, context); return
        # --- اسم خالی = عکس! مثلا فقط بنویسی "nicole kidman" بدون /pic ---
        import re as _re_name
        _t_clean=_t.strip()
        _words=_t_clean.split()
        _block={"hello","hi","hey","سلام","خوبی","چطوری","مرسی","ممنون","باشه","ok","okay","how are","what is","who is","چیه","چیست","سلام استاد","good morning","good night","خداحافظ"}
        _is_name = (
            2<=len(_words)<=3
            and len(_t_clean)>=3 and len(_t_clean)<=40
            and "?" not in _t_clean and "؟" not in _t_clean and "/" not in _t_clean and "." not in _t_clean and "," not in _t_clean
            and _t_clean.lower() not in _block
            and all(_re_name.fullmatch(r"[A-Za-z\u0600-\u06FF\u200c\-\']+", w) for w in _words)
            and not any(w.lower() in ("how","what","who","when","where","why","is","are","the","and","please","لطفا","چرا","چی","کی","کجا") for w in _words)
        )
        print(f"PLAIN-NAME check: text={_t_clean!r} is_name={_is_name} words={_words}")
        if _is_name:
            # اگه فقط اسم سوژه بود، مستقیم برو سراغ انتخاب کیفیت عکس - بدون /pic!
            context.args=_t_clean.split()
            await pic_cmd(update, context); return
    except Exception as _e: print(f"search chat hook failed: {_e}")
    if update.effective_user.id != ALLOWED_USER_ID: return
    # اگه کاربر محتوای کوکی رو به صورت متن پیست کرد (نه فایل!)، ذخیره‌اش کن!
    _paste = (update.message.text or "")
    if len(_paste) > 500 and (".youtube.com" in _paste) and ("SID" in _paste or "LOGIN_INFO" in _paste):
        try:
            open("cookies.txt","w",encoding="utf-8").write(_paste)
            await update.message.reply_text("✅ کوکی رو از متنی که فرستادی ذخیره کردم!\n\nحالا بزن /cookie تا چک کنی! بعد لینک رو بفرست!")
        except Exception as e:
            await update.message.reply_text(f"❌ نشد ذخیره کنم: {e}")
        return
    # اگه کاربر /cookie رو به صورت متن فرستاد (نه کامند)، بازم جواب بده!
    _raw = (update.message.text or "").strip().lower()
    if _raw in ("/cookie","cookie","/cookies","cookies"):
        await cookie_status_handler(update, context)
        return
    _txt = (update.message.text or "") + " " + (update.message.caption or "")
    _media = is_media_url(_txt)
    if _media:
        context.user_data["last_media_url"] = _media
        await update.message.reply_text(f"🔗 لینک رو گرفتم!\n\n{_media}\n\nچی می‌خوای استاد؟ 👇\n🎵 MP3 320 = فقط صدا (بهترین کیفیت)\n🎬 1080 / 1440 = ویدیو (تماشا + دانلود داخل همین ربات!)", reply_markup=media_keyboard())
        return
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


async def cookie_status_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    cf = _get_cookiefile()
    if not cf:
        await update.message.reply_text("❌ کوکی پیدا نشد!\n\nیعنی هنوز فایل کوکی رو نفرستادی، یا رندر ری‌استارت شده و پاکش کرده!\n\n✅ راه ماندگار: فایل cookies.txt رو بذار توی گیت‌هاب کنار main.py!\n✅ راه سریع: همین الان فایل www.youtube.com_cookies.txt رو دوباره بفرست!", reply_markup=get_keyboard())
    else:
        sz = os.path.getsize(cf)
        await update.message.reply_text(f"✅ کوکی هست!\n📁 فایل: {cf}\n📦 حجم: {sz} بایت\n\nحالا لینک یوتیوب رو بفرست!", reply_markup=get_keyboard())

async def document_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    import uuid as _uuid, glob as _glob, shutil as _sh
    # اول بگو رسیدم! حتی قبل از چک آیدی - تا معلوم بشه هندلر صدا خورده!
    try:
        await update.message.reply_text("👀 فایلت رسید! دارم بررسی می‌کنم...")
    except Exception:
        pass
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text(f"⛔ این ربات خصوصیه. آیدی تو: {update.effective_user.id}"); return
    try:
        doc = update.message.document
        if not doc: return
        fname = doc.file_name or "file"
        _fl = fname.lower()
        # اول سریع بگو گرفتم! تا کاربر بفهمه هندلر کار کرده!
        await update.message.reply_text(f"📁 فایل {fname} رو گرفتم! دارم بررسی می‌کنم...")
        # دانلود فایل به یه فایل موقت - بعد بر اساس اسم یا محتوا تصمیم بگیر!
        file = await context.bot.get_file(doc.file_id)
        _tmp = "doc_tmp_" + (_uuid.uuid4().hex[:6] + (".json" if _fl.endswith(".json") else ".txt"))
        await file.download_to_drive(_tmp)
        try:
            _content = open(_tmp, encoding="utf-8", errors="ignore").read()
        except:
            _content = ""
        _is_cookie = ("cookie" in _fl and (_fl.endswith(".txt") or _fl.endswith(".json"))) or (".youtube.com" in _content and ("SID" in _content or "SIDCC" in _content or "LOGIN_INFO" in _content))
        if _is_cookie:
            # اگه JSON بود، تبدیلش کن به Netscape txt
            try:
                if _fl.endswith(".json") or _content.strip().startswith("[") or _content.strip().startswith("{"):
                    import json as _js
                    try:
                        _data = _js.loads(_content)
                        _cookies = _data if isinstance(_data, list) else _data.get("cookies", _data)
                        _lines = ["# Netscape HTTP Cookie File", "# https://curl.haxx.se/rfc/cookie_spec.html", ""]
                        for _c in _cookies:
                            _dom = _c.get("domain",".youtube.com"); _flag = "TRUE" if _dom.startswith(".") else "FALSE"
                            _path = _c.get("path","/"); _sec = "TRUE" if _c.get("secure") else "FALSE"
                            _exp = int(_c.get("expirationDate", 0) or 0)
                            _name = _c.get("name",""); _val = _c.get("value","")
                            _lines.append(f"{_dom}\t{_flag}\t{_path}\t{_sec}\t{_exp}\t{_name}\t{_val}")
                        open("cookies.txt","w",encoding="utf-8").write("\n".join(_lines))
                    except Exception as _je:
                        import shutil as _sh; _sh.copy(_tmp, "cookies.txt")
                else:
                    import shutil as _sh; _sh.copy(_tmp, "cookies.txt")
            except Exception as _ce:
                print(f"cookie convert failed: {_ce}")
                import shutil as _sh
                try: _sh.copy(_tmp, "cookies.txt")
                except: pass
            try:
                import shutil as _sh; _sh.copy("cookies.txt","/tmp/cookies.txt")
            except: pass
            try: os.remove(_tmp)
            except: pass
            sz = os.path.getsize("cookies.txt") if os.path.exists("cookies.txt") else 0
            await update.message.reply_text(f"✅ کوکی ذخیره شد! ({fname} -> {sz} بایت)\n\nحالا بزن /cookie تا چک کنی! بعد لینک یوتیوب رو بفرست!", reply_markup=get_keyboard())
            return
        # اگه کوکی نبود، برو سراغ اسکن ویروس مثل قبل!
        await update.message.reply_text(f"📁 فایل {fname} رو گرفتم! دارم با VirusTotal اسکن میکنم... 🔍🦠")
        res = vt_scan_file(_tmp, fname)
        try: os.remove(_tmp)
        except: pass
        await send_long(update.message, res, reply_markup=get_keyboard())
    except Exception as e:
        await update.message.reply_text(f"خطا در اسکن فایل: {e}")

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
    if q.data in ("dl_mp3", "dl_1080", "dl_1440"):
        await handle_media_download(update, context, q.data); return
    if q.data == "clear":
        context.user_data["history"] = []
        await q.edit_message_text("🧹 حافظه پاک شد!"); return
    if q.data == "qr_help":
        await q.edit_message_text("📷 خوندن QR - مثل Google Lens!\n\n1️⃣ عکس QR رو بفرست (اسکرین‌شات از صفحه جیمیل)\n2️⃣ یا لینک عکس رو بفرست + بنویس: qr\n\nاگه QR مربوط به تایید دو مرحله‌ای باشه، کد 6 رقمی الان رو بهت میدم!\n\n👉 حالا عکس رو بفرست!", reply_markup=get_keyboard()); return
    if q.data == "qr_make_help":
        await q.edit_message_text("✨ ساخت QR - تبدیل متن / لینک به QR!\n\nبفرست:\n• `qr بساز https://google.com`\n• `qr بساز سلام شاهرخ`\n\nبعدش هم عکس QR رو می‌فرستم هم لینکش رو تا بتونی برای هرکی بفرستی!", reply_markup=get_keyboard()); return
    if q.data == "analyze":
        await q.edit_message_text("لینک رو بفرست و بنویس: تحلیل کن\nمثلا:\nتحلیل کن https://example.com", reply_markup=get_keyboard()); return
    last_q = context.user_data.get("last_q", ""); last_a = context.user_data.get("last_a", "")
    if q.data == "fx":
        fx_res = fx_convert_text("قیمت ارزها")
        await q.edit_message_text(fx_res or "بگو: قیمت دلار", reply_markup=get_keyboard()); return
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

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    await update.message.reply_text("دارم عکس رو می‌خونم... 📷🔍")
    img_bytes = None
    last_err = ""
    for attempt in range(3):
        try:
            photo = update.message.photo[-1]
            f = await context.bot.get_file(photo.file_id)
            img_bytes = bytes(await f.download_as_bytearray())
            break
        except Exception as e:
            last_err = str(e)
            print(f"photo download retry {attempt+1}: {e}")
            await asyncio.sleep(1)
    if img_bytes is None:
        await update.message.reply_text(f"⚠️ دانلود عکس تایم‌اوت خورد (اینترنت تلگرام کند بود)!\n\nدوباره همون عکس رو بفرست، این دفعه می‌خونمش! 🙏\n(خطا: {last_err})")
        return
    try:
        results = decode_qr_from_bytes(img_bytes)
        if not results:
            # QR نبود؟ شاید اسکرین‌شات فیلترشکنه! متن عکس رو بخون و تحلیل کن!
            await update.message.reply_text("QR پیدا نکردم! دارم متن عکس رو می‌خونم (OCR)... 📝🔍")
            _vision_err = ""
            _cap = (update.message.caption or "")
            _know0 = app_knowledge_for(_cap)
            if _know0:
                await send_long(update.message, "📱 این برنامه رو از روی کپشنت شناختم!" + chr(10) + chr(10) + _know0 + chr(10) + chr(10) + "💡 اگه می‌خوای دقیق‌تر بگم کجا چی رو بزنی، بگو: وضعیتش چیه؟ (متصل / قطع) و چی می‌خوای انجام بدی؟", reply_markup=get_keyboard())
                # بازم ادامه بده تا OCR / بینایی هم امتحان بشه - اگه چیزی خوند، کامل‌تر می‌گم
            ocr_text = ocr_image_bytes(img_bytes)
            if not ocr_text or len(ocr_text.strip()) < 20:
                await update.message.reply_text("OCR چیزی نخوند! دارم خود عکس رو با هوش بینایی می‌بینم...")
                _vis, _verr = vision_describe_image(img_bytes)
                if not _vis:
                    await update.message.reply_text("بینایی بار اول جواب نداد (سرور سرد بود)! یه بار دیگه امتحان می‌کنم... 🔄")
                    await asyncio.sleep(2)
                    _vis, _verr = vision_describe_image(img_bytes)
                if _vis: ocr_text = _vis
                else: _vision_err = _verr
            if ocr_text:
                # اگه توی عکس کانفیگ / پل تور بود، تحلیل کن
                if any(k in ocr_text.lower() for k in ['vless', 'vmess', 'trojan', 'obfs4', 'shadowsocks', 'hysteria', 'wireguard', 'socks', 'proxy', 'فیلترشکن', 'v2ray', 'nekobox', 'hiddify']):
                    vpn2 = analyze_vpn_configs(ocr_text)
                    if vpn2:
                        await send_long(update.message, vpn2, reply_markup=get_keyboard())
                        return
                    # پل تور توی عکس؟
                    br = analyze_tor_bridges(ocr_text)
                    if br:
                        await send_long(update.message, br, reply_markup=get_keyboard())
                        return
                # وگرنه با هوش مصنوعی، ساختار برنامه رو توضیح بده
                caption = (update.message.caption or '')
                try:
                    _know = app_knowledge_for(ocr_text + ' ' + caption)
                    _know_txt = ''
                    if _know: _know_txt = ' [اطلاعات قطعی برنامه]: ' + _know
                    msgs = [{"role": "system", "content": VPN_EXPERT_PROMPT}, {"role": "user", "content": f"متن خونده‌شده از عکس (OCR):\n{ocr_text[:3000]}\n\nتوضیح کاربر (کپشن عکس): {caption}{_know_txt}\n\nاین عکس از چه برنامه فیلترشکن / پروکسی‌ایه؟ ساختار داخلیش چیه؟ قدم به قدم بگو کجا چی رو بزنه تا وصل بشه. اگه مطمئن نیستی بگو مطمئن نیستم."}]
                    resp = client.chat.completions.create(model="openai/gpt-oss-20b", messages=msgs)
                    await send_long(update.message, "📱 تحلیل عکس:" + chr(10) + chr(10) + clean_ai_text(resp.choices[0].message.content), reply_markup=get_keyboard())
                    return
                except Exception as e:
                    await update.message.reply_text(f"📝 متنی که از عکس خوندم:\n{ocr_text[:1000]}\n\n(تحلیل هوش مصنوعی خطا خورد: {e})")
                    return
            await update.message.reply_text("❌ نتونستم متن عکس رو بخونم!" + chr(10) + chr(10) + "علتش: OCR چیزی پیدا نکرد و هوش بینایی هم خطا داد: " + (_vision_err or "نامشخص")[:300] + chr(10) + chr(10) + "💡 ولی ناامید نشو! این کارا رو بکن:" + chr(10) + "1. عکس رو به صورت File (فایل) بفرست، نه Photo - تا فشرده نشه!" + chr(10) + "2. با کپشن بنویس اسم برنامه رو، مثلا: Usque - این چیه؟ چیکار کنم؟" + chr(10) + "3. یا بگو: Usque هست، وضعیتش Disconnected هست - قدم به قدم بگو چیکار کنم؟" + chr(10) + chr(10) + "اگه اسم برنامه رو بگی، بدون خوندن عکس هم راهنماییت می‌کنم!")
            return
        for d in results:
            await send_long(update.message, format_qr_result(d), reply_markup=get_keyboard())
    except Exception as e:
        await update.message.reply_text(f"خطا در خوندن عکس: {e} - دوباره بفرستش!")

async def document_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        doc = update.message.document
        name = (doc.file_name or "").lower()
        if not any(name.endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp", ".bmp"]):
            return
        await update.message.reply_text("دارم فایل عکس رو می‌خونم... 📷🔍")
        img_bytes = None
        for _ in range(3):
            try:
                f = await context.bot.get_file(doc.file_id)
                img_bytes = bytes(await f.download_as_bytearray())
                break
            except Exception: await asyncio.sleep(1)
        if img_bytes is None:
            await update.message.reply_text("⚠️ دانلود فایل تایم‌اوت خورد! دوباره بفرستش!")
            return
        results = decode_qr_from_bytes(img_bytes)
        if not results:
            await update.message.reply_text("QR پیدا نکردم! دارم متن فایل عکس رو می‌خونم (OCR)...")
            _cap2 = (update.message.caption or "")
            _know2 = app_knowledge_for(_cap2)
            if _know2:
                await send_long(update.message, "📱 این برنامه رو از روی کپشنت شناختم!" + chr(10) + chr(10) + _know2, reply_markup=get_keyboard())
            ocr_text2 = ocr_image_bytes(img_bytes)
            if not ocr_text2 or len(ocr_text2.strip()) < 20:
                _vis2, _verr2 = vision_describe_image(img_bytes)
                if _vis2: ocr_text2 = _vis2
            if ocr_text2:
                if any(k in ocr_text2.lower() for k in ['vless', 'vmess', 'trojan', 'obfs4', 'usque', 'proxy', 'v2ray']):
                    vpn2 = analyze_vpn_configs(ocr_text2) or analyze_tor_bridges(ocr_text2)
                    if vpn2:
                        await send_long(update.message, vpn2, reply_markup=get_keyboard())
                        return
                _know3 = app_knowledge_for(ocr_text2 + ' ' + _cap2)
                _kt = (' [اطلاعات قطعی برنامه]: ' + _know3) if _know3 else ''
                try:
                    msgs2 = [{"role": "system", "content": VPN_EXPERT_PROMPT}, {"role": "user", "content": "متن عکس (OCR/بینایی): " + chr(10) + ocr_text2[:3000] + chr(10) + "کپشن: " + _cap2 + _kt + chr(10) + "این عکس از چه برنامه فیلترشکنی هست؟ ساختار داخلیش چیه؟ قدم به قدم بگو چیکار کنه."}]
                    resp2 = client.chat.completions.create(model="openai/gpt-oss-20b", messages=msgs2)
                    await send_long(update.message, "📱 تحلیل عکس:" + chr(10) + chr(10) + clean_ai_text(resp2.choices[0].message.content), reply_markup=get_keyboard())
                    return
                except Exception as e2:
                    await update.message.reply_text("متن عکس: " + ocr_text2[:1000])
                    return
            await update.message.reply_text("❌ توی این فایل نه QR پیدا کردم نه متنی خوندم! عکس رو با کپشن اسم برنامه بفرست، مثلا: Usque - این چیه؟")
            return
        for d in results:
            await send_long(update.message, format_qr_result(d), reply_markup=get_keyboard())
    except Exception as e:
        await update.message.reply_text(f"خطا: {e}")

# ============ VPN / PROXY / DNS WATCHER (شاهراه اطلاعات - گیت‌هاب) ============
# لیست استاد شاهرخ از روی عکس پوشه filters (23 تا) + فیلترشکن‌های روسی و چینی + بهترین‌های خودم
VPN_WATCH_FILE = "vpn_seen.json"
VPN_LIST_FILE = "vpn_list.json"
VPN_WATCH_LIST = [
  {"name": "DeltaTor", "repo": "", "cat": "Tor", "country": "IR", "note": "از پوشه filters استاد - تور"},
  {"name": "digital-bypass", "repo": "", "cat": "AntiDPI", "country": "IR", "note": "از پوشه filters استاد - دور زدن DPI"},
  {"name": "DNSHop", "repo": "", "cat": "DNS", "country": "IR", "note": "از پوشه filters استاد - DNS"},
  {"name": "fg80", "repo": "", "cat": "Proxy", "country": "IR", "note": "از پوشه filters استاد - fg80sp.exe"},
  {"name": "Lantern", "repo": "getlantern/lantern", "cat": "VPN", "country": "US", "note": "از پوشه filters استاد"},
  {"name": "mischiefpingu", "repo": "", "cat": "Proxy", "country": "IR", "note": "از پوشه filters استاد"},
  {"name": "New USF", "repo": "", "cat": "VPN", "country": "IR", "note": "از پوشه filters استاد - New usf"},
  {"name": "Nova", "repo": "", "cat": "VPN", "country": "IR", "note": "از پوشه filters استاد"},
  {"name": "OnionHop V3", "repo": "", "cat": "Tor", "country": "IR", "note": "از پوشه filters استاد - پیاز"},
  {"name": "OpenRung", "repo": "", "cat": "Proxy", "country": "IR", "note": "از پوشه filters استاد"},
  {"name": "rdnbenet", "repo": "", "cat": "Proxy", "country": "IR", "note": "از پوشه filters استاد - rdnbenet.exe"},
  {"name": "SDC", "repo": "", "cat": "Proxy", "country": "IR", "note": "از پوشه filters استاد"},
  {"name": "Se7en Pro", "repo": "", "cat": "VPN", "country": "IR", "note": "از پوشه filters استاد"},
  {"name": "SoftEther VPN", "repo": "SoftEtherVPN/SoftEtherVPN", "cat": "VPN", "country": "JP", "note": "از پوشه filters استاد - SoftEther Client Manager"},
  {"name": "Throne", "repo": "", "cat": "VPN", "country": "IR", "note": "از پوشه filters استاد"},
  {"name": "Tor Browser", "repo": "torproject/tor", "cat": "Tor", "country": "US", "note": "از پوشه filters استاد"},
  {"name": "UAC Spoofer", "repo": "", "cat": "Spoofer", "country": "IR", "note": "از پوشه filters استاد - UAC Spoofer Desktop"},
  {"name": "Usque", "repo": "", "cat": "VPN", "country": "IR", "note": "از پوشه filters استاد - sing-box"},
  {"name": "WhiteAesther", "repo": "", "cat": "VPN", "country": "IR", "note": "از پوشه filters استاد"},
  {"name": "WhiteDNS", "repo": "", "cat": "DNS", "country": "IR", "note": "از پوشه filters استاد - WhiteDNS Desktop"},
  {"name": "WhiteVPN", "repo": "", "cat": "VPN", "country": "IR", "note": "از پوشه filters استاد - WhiteVPN Desktop"},
  {"name": "Zarp", "repo": "", "cat": "Proxy", "country": "IR", "note": "از پوشه filters استاد"},
  {"name": "ZAPUSK AntiDPI", "repo": "", "cat": "AntiDPI", "country": "RU", "note": "از پوشه filters استاد - روسی - ZAPUSK gareck AntiDPI .cmd"},
  {"name": "GoodbyeDPI", "repo": "ValdikSS/GoodbyeDPI", "cat": "AntiDPI", "country": "RU", "note": "روسی - بهترین دور زدن DPI ویندوز"},
  {"name": "zapret", "repo": "bol-van/zapret", "cat": "AntiDPI", "country": "RU", "note": "روسی - دور زدن DPI لینوکس/ویندوز"},
  {"name": "ByeDPI", "repo": "hufrea/byedpi", "cat": "AntiDPI", "country": "RU", "note": "روسی - ByeDPI اندروید/دسکتاپ"},
  {"name": "AmneziaVPN", "repo": "amnezia-vpn/amnezia-client", "cat": "VPN", "country": "RU", "note": "روسی - Amnezia VPN"},
  {"name": "PowerTunnel", "repo": "krlvm/PowerTunnel", "cat": "AntiDPI", "country": "RU", "note": "روسی - PowerTunnel اندروید"},
  {"name": "V2rayN", "repo": "2dust/v2rayN", "cat": "VPN", "country": "CN", "note": "چینی - V2rayN ویندوز"},
  {"name": "V2rayNG", "repo": "2dust/v2rayNG", "cat": "VPN", "country": "CN", "note": "چینی - V2rayNG اندروید"},
  {"name": "NekoBox", "repo": "MatsuriDayo/NekoBoxForAndroid", "cat": "VPN", "country": "CN", "note": "چینی - NekoBox اندروید sing-box"},
  {"name": "NekoRay", "repo": "MatsuriDayo/NekoRay", "cat": "VPN", "country": "CN", "note": "چینی - NekoRay دسکتاپ"},
  {"name": "Clash Meta / Mihomo", "repo": "MetaCubeX/mihomo", "cat": "Proxy", "country": "CN", "note": "چینی - Clash Meta هسته پروکسی"},
  {"name": "Clash for Windows", "repo": "Dreamacro/clash", "cat": "Proxy", "country": "CN", "note": "چینی - Clash هسته"},
  {"name": "FlClash", "repo": "chen08209/FlClash", "cat": "Proxy", "country": "CN", "note": "چینی - FlClash چندپلتفرم"},
  {"name": "sing-box", "repo": "SagerNet/sing-box", "cat": "Core", "country": "INT", "note": "هسته Usque / NekoBox / Hiddify"},
  {"name": "Xray-core", "repo": "XTLS/Xray-core", "cat": "Core", "country": "INT", "note": "هسته VLESS / VMess / Trojan"},
  {"name": "Hysteria2", "repo": "apernet/hysteria", "cat": "Core", "country": "INT", "note": "هسته Hysteria2"},
  {"name": "Hiddify", "repo": "hiddify/hiddify-app", "cat": "VPN", "country": "IR", "note": "Hiddify - ساده و قوی"},
  {"name": "Streisand", "repo": "", "cat": "VPN", "country": "INT", "note": "Streisand iOS"},
  {"name": "WireGuard", "repo": "WireGuard/wireguard-windows", "cat": "VPN", "country": "INT", "note": "WireGuard ویندوز"},
  {"name": "OpenVPN", "repo": "OpenVPN/openvpn", "cat": "VPN", "country": "INT", "note": "OpenVPN"},
  {"name": "Psiphon", "repo": "Psiphon-Labs/psiphon-tunnel-core", "cat": "VPN", "country": "CA", "note": "Psiphon - سایفون"},
  {"name": "Outline", "repo": "Jigsaw-Code/outline-client", "cat": "VPN", "country": "US", "note": "Outline - اوت‌لاین گوگل"},
  {"name": "SpoofDPI", "repo": "xvzc/SpoofDPI", "cat": "AntiDPI", "country": "KR", "note": "SpoofDPI - دور زدن DPI"},
  {"name": "WARP / cloudflared", "repo": "cloudflare/cloudflared", "cat": "VPN", "country": "US", "note": "Cloudflare WARP / cloudflared"},
  {"name": "Shadowsocks", "repo": "shadowsocks/shadowsocks-windows", "cat": "Proxy", "country": "INT", "note": "Shadowsocks ویندوز"},
  {"name": "Trojan", "repo": "trojan-gfw/trojan", "cat": "Core", "country": "INT", "note": "Trojan هسته"},
  {"name": "DNSCrypt-proxy", "repo": "DNSCrypt/dnscrypt-proxy", "cat": "DNS", "country": "INT", "note": "DNSCrypt - رمزگذاری DNS"},
  {"name": "AdGuard Home", "repo": "AdguardTeam/AdGuardHome", "cat": "DNS", "country": "INT", "note": "AdGuard Home - DNS + تبلیغ‌زدا"},
  {"name": "dnsx (DNS Scanner)", "repo": "projectdiscovery/dnsx", "cat": "DNS Scanner", "country": "INT", "note": "DNS Scanner - اسکن DNS"},
  {"name": "massdns (DNS Scanner)", "repo": "blechschmidt/massdns", "cat": "DNS Scanner", "country": "INT", "note": "DNS Scanner - اسکن انبوه DNS"},
  {"name": "DNSRecon (DNS Scanner)", "repo": "darkoperator/dnsrecon", "cat": "DNS Scanner", "country": "INT", "note": "DNS Scanner - شناسایی DNS"},
  {"name": "Subfinder (DNS Scanner)", "repo": "projectdiscovery/subfinder", "cat": "DNS Scanner", "country": "INT", "note": "DNS Scanner - پیدا کردن ساب‌دامین"},
]
# ============ فقط معتبرها! - فیلتر سختگیرانه (دستور استاد) ============
VPN_DENYLIST = {"forcecarpenterhearth/freelllm-hub", "topazbroot/proton-vpn-unlimited", "kjgx66f/homeiphunter", "alexcalic/cloudfriend-security", "brickedoctrix/kaspersky-vpn-unlimited", "modulefab/hotspot-shield-premium", "linequartermaster/expressvpn-prime-free"}
# 7 تای جعلی قبلی (freelllm-hub = LLM نه VPN، بقیه = کرک / پریمیوم رایگان / جعلی) - هرگز اضافه نشن!
VPN_BLOCK_WORDS = ["premium", "unlimited", "prime-free", "prime free", "crack", "cracked", "keygen", "license key", "hack", "mod apk", "modded", "unlocked", "pro free", "paid free", "vip free", "freelllm", "llm", "chatgpt", "openai", "ai hub", "ai-hub", "crypto", "bitcoin", "miner", "casino", "betting"]
VPN_MUST_WORDS = ["vpn", "proxy", "antidpi", "anti-dpi", "dpi bypass", "bypass", "dns", "shadowsocks", "vless", "vmess", "trojan", "wireguard", "tor", "sing-box", "xray", "clash", "hysteria", "tuic", "outline", "psiphon", "goodbyedpi", "byedpi", "zapret", "spoofdpi", "dnscrypt", "socks", "openvpn", "amnezia"]
def vpn_is_valid_candidate(repo_full, desc, stars, is_fork):
    if not repo_full: return False
    if repo_full.lower() in VPN_DENYLIST: return False
    if is_fork: return False
    if (stars or 0) < 200: return False
    hay = (repo_full + " " + (desc or "")).lower()
    if any(w in hay for w in VPN_BLOCK_WORDS): return False
    if not any(w in hay for w in VPN_MUST_WORDS): return False
    return True
def vpn_filter_list(lst):
    out = []
    for x in lst:
        r = (x.get("repo") or "").lower()
        if r in VPN_DENYLIST: continue
        if x.get("cat") == "NEW":
            if not vpn_is_valid_candidate(x.get("repo",""), x.get("note",""), x.get("stars",0), False): continue
        out.append(x)
    return out
def vpn_load_json(fname, default):
    try:
        import json as _j
        with open(fname, encoding="utf-8") as f: return _j.load(f)
    except Exception: return default
def vpn_save_json(fname, data):
    try:
        import json as _j
        with open(fname, "w", encoding="utf-8") as f: _j.dump(data, f, ensure_ascii=False, indent=1)
    except Exception as e: print(f"vpn save error: {e}")
def vpn_get_list():
    extra = vpn_load_json(VPN_LIST_FILE, [])
    seen_names = {x.get("name","").lower() for x in VPN_WATCH_LIST}
    out = list(VPN_WATCH_LIST)
    for x in extra:
        if x.get("name","").lower() not in seen_names: out.append(x)
    return vpn_filter_list(out)
def github_headers():
    h = {"Accept": "application/vnd.github+json", "User-Agent": "Shahrokh-VPN-Watcher"}
    tok = os.getenv("GITHUB_TOKEN")
    if tok: h["Authorization"] = "Bearer " + tok
    return h
def github_latest_release(repo):
    try:
        import requests as _rq
        r = _rq.get("https://api.github.com/repos/" + repo + "/releases/latest", headers=github_headers(), timeout=20)
        if r.status_code != 200: return None
        d = r.json()
        assets = []
        for a in d.get("assets", [])[:10]:
            assets.append({"name": a.get("name",""), "size": a.get("size",0), "url": a.get("browser_download_url","")})
        return {"tag": d.get("tag_name",""), "name": d.get("name",""), "published": (d.get("published_at","") or "")[:10], "body": (d.get("body","") or "")[:600], "html_url": d.get("html_url",""), "assets": assets}
    except Exception as e:
        print(f"github release error {repo}: {e}")
        return None
def vpn_pick_asset(rel):
    if not rel: return None
    cands = [a for a in rel.get("assets", []) if a.get("size",0) > 0 and a.get("size",0) <= 2048*1024*1024]
    if not cands: return None
    def _score(a):
        n = a["name"].lower()
        for i, e in enumerate([".exe", ".apk", ".msi", ".dmg", ".zip", ".tar.gz", ".pkg"]):
            if n.endswith(e): return (i, a["size"])
        return (99, a["size"])
    cands.sort(key=_score)
    return cands[0]
async def vpn_send_file(bot, chat_id, rel, item_name):
    # نسخه استاد: استریم - فایل 2 گیگ رو هم تیکه تیکه می‌فرسته، بدون اینکه کل فایل توی حافظه / دیسک بمونه!
    try:
        asset = vpn_pick_asset(rel)
        if not asset: return False
        import requests as _rq, os as _os, math as _m
        size = asset["size"]; name = asset["name"]
        # قانون استاد: حداقل 20 تیکه! ولی هر تیکه نباید از 44 مگ بیشتر بشه (تلگرام قبول نمی‌کنه!)
        # 2 گیگ / 20 = 100 مگ -> تلگرام رد می‌کنه! پس برای 2 گیگ، 46 تیکه 44 مگی میشه!
        import math as _mm
        CH = min(44*1024*1024, max(1, _mm.ceil(size / 20))) if size > 44*1024*1024 else size
        nparts = _m.ceil(size / CH)
        await bot.send_message(chat_id=chat_id, text="📥 فایل " + name + " - " + str(round(size/1024/1024,1)) + " MB" + chr(10) + ("✅ زیر 45 مگ - یه تیکه می‌فرستم!" if size <= 44*1024*1024 else "✂️ بزرگه (" + str(round(size/1024/1024,1)) + " MB) - تیکه‌اش می‌کنم به " + str(nparts) + " تیکه (حداقل 20 تیکه، هر تیکه " + str(round(CH/1024/1024,1)) + " مگ)! صبر کن...") + chr(10) + "🔗 لینک: " + asset["url"])
        r = _rq.get(asset["url"], headers={"User-Agent": "Shahrokh-VPN-Watcher"}, timeout=600, stream=True)
        if r.status_code != 200: return False
        part_no = 1; buf = bytearray(); sent = 0
        async def _flush(is_last=False):
            nonlocal buf, part_no, sent
            if not buf: return
            ptmp = "/tmp/vpn_part_" + str(part_no) + ".bin"
            with open(ptmp, "wb") as pf: pf.write(bytes(buf))
            fname = name if (nparts == 1) else (name + ".part" + str(part_no) + "_of_" + str(nparts))
            cap = "📦 " + item_name + " - " + name + chr(10) + ("تیکه " + str(part_no) + " از " + str(nparts) + chr(10) + "بعد از دانلود همه تیکه‌ها:" + chr(10) + "ویندوز: copy /b " + name + ".part* " + name + chr(10) + "لینوکس/مک: cat " + name + ".part* > " + name if nparts > 1 else "") + chr(10) + "🔗 " + asset["url"] + chr(10) + "⚠️ قبل از نصب با VirusTotal چک کن!"
            with open(ptmp, "rb") as pf: await bot.send_document(chat_id=chat_id, document=pf, filename=fname, caption=cap)
            try: _os.remove(ptmp)
            except Exception: pass
            sent += len(buf); buf = bytearray(); part_no += 1
            await asyncio.sleep(1)
        for chunk in r.iter_content(chunk_size=1024*1024):
            if not chunk: continue
            buf.extend(chunk)
            if len(buf) >= CH: await _flush()
        await _flush(is_last=True)
        return True
    except Exception as e:
        print(f"vpn_send_file error: {e}")
        try: await bot.send_message(chat_id=chat_id, text="⚠️ ارسال فایل نصفه موند! (سرعت پایین / قطع شد) - از لینک مستقیم دانلود کن: " + (asset["url"] if "asset" in dir() else ""))
        except Exception: pass
        return False

def github_search_new_vpn():
    try:
        import requests as _rq, datetime as _dt
        week_ago = (_dt.date.today() - _dt.timedelta(days=7)).isoformat()
        q = "vpn+OR+proxy+OR+antidpi+OR+dns+created:>" + week_ago
        r = _rq.get("https://api.github.com/search/repositories?q=" + q + "&sort=stars&order=desc&per_page=20", headers=github_headers(), timeout=20)
        if r.status_code != 200: return []
        out = []
        for d in r.json().get("items", []):
            if not vpn_is_valid_candidate(d.get("full_name",""), d.get("description",""), d.get("stargazers_count",0), d.get("fork", False)): continue
            out.append({"name": d.get("full_name",""), "repo": d.get("full_name",""), "cat": "NEW", "country": "?", "note": (d.get("description","") or "")[:150] + " | stars: " + str(d.get("stargazers_count",0)), "stars": d.get("stargazers_count",0)})
        return out
    except Exception as e:
        print(f"github search error: {e}")
        return []
async def vpn_check_one(update_or_bot, item, seen, silent=False):
    repo = item.get("repo","")
    if not repo: return None
    rel = github_latest_release(repo)
    if not rel: return None
    key = repo.lower()
    old_tag = seen.get(key, "")
    if old_tag == rel["tag"]: return None
    seen[key] = rel["tag"]
    vpn_save_json(VPN_WATCH_FILE, seen)
    is_new = (old_tag == "")
    if silent and is_new: return None
    txt = ("🆕 آپدیت جدید!" if not is_new else "✅ به لیست اضافه شد - آخرین نسخه:") + chr(10) + chr(10)
    txt += "📌 " + item.get("name","") + " (" + item.get("cat","") + ")" + chr(10)
    txt += "🏷 نسخه: " + rel["tag"] + chr(10)
    txt += "📅 تاریخ: " + rel["published"] + chr(10)
    if rel["body"]: txt += chr(10) + "📝 تغییرات:" + chr(10) + rel["body"][:400] + chr(10)
    txt += chr(10) + "🔗 صفحه ریلیز: " + rel["html_url"] + chr(10)
    small = [a for a in rel["assets"] if a["size"] > 0 and a["size"] < 45*1024*1024 and any(a["name"].lower().endswith(e) for e in [".exe",".apk",".zip",".msi",".dmg",".tar.gz"])]
    if small:
        txt += chr(10) + "📦 فایل + لینک: فایل رو جدا می‌فرستم + لینکش اینجاست:" + chr(10)
        for a in small[:4]: txt += "• " + a["name"] + " (" + str(round(a["size"]/1024/1024,1)) + " MB)" + chr(10) + "  " + a["url"] + chr(10)
    else:
        txt += chr(10) + "📦 فایل: بالای 45 مگ یا فقط سورس - از لینک ریلیز دانلود کن (بعد با VirusTotal چک کن!)" + chr(10)
    txt += chr(10) + "⚠️ قبل از نصب، فایل رو با VirusTotal چک کن!"
    vpn_check_one.last_rel = rel
    return txt
async def vpn_check_all(context_or_bot, send_fn, silent_first=False, bot=None, chat_id=None):
    seen = vpn_load_json(VPN_WATCH_FILE, {})
    lst = vpn_get_list()
    sent = 0
    for item in lst:
        try:
            txt = await vpn_check_one(None, item, seen, silent=silent_first)
            if txt:
                await send_fn(txt)
                sent += 1
                if bot is not None and chat_id is not None:
                    try: await vpn_send_file(bot, chat_id, getattr(vpn_check_one, "last_rel", None), item.get("name",""))
                    except Exception as _e: print(f"send file in check_all: {_e}")
                await asyncio.sleep(1)
        except Exception as e: print(f"vpn check {item.get(chr(39)+chr(39)+chr(39)) if False else item.get(chr(39)+chr(110)+chr(97)+chr(109)+chr(101)+chr(39)) if False else item.get(chr(110)+chr(97)+chr(109)+chr(101))}: {e}")
        await asyncio.sleep(0.5)
    return sent
async def vpn_watcher_loop(app):
    await asyncio.sleep(60)
    first = True
    while True:
        try:
            async def _send(txt):
                await app.bot.send_message(chat_id=ALLOWED_USER_ID, text=txt)
            await vpn_check_all(None, _send, silent_first=first, bot=app.bot, chat_id=ALLOWED_USER_ID)
            first = False
            newbies = github_search_new_vpn()
            cur = vpn_get_list()
            cur_repos = {x.get("repo","").lower() for x in cur}
            extra = vpn_load_json(VPN_LIST_FILE, [])
            changed = False
            pending = vpn_load_json("vpn_pending.json", [])
            pending_repos = {x.get("repo","").lower() for x in pending}
            for nb in newbies:
                if nb["repo"].lower() in cur_repos or nb["repo"].lower() in pending_repos: continue
                pending.append(nb)
                vpn_save_json("vpn_pending.json", pending)
                await app.bot.send_message(chat_id=ALLOWED_USER_ID, text="🆕 فیلترشکن جدید پیدا شد - ولی خودش اضافه نکردم! اول تو تایید کن:" + chr(10) + chr(10) + "📌 " + nb["repo"] + chr(10) + "⭐ ستاره: " + str(nb.get("stars",0)) + chr(10) + "📝 " + nb.get("note","") + chr(10) + chr(10) + "🔗 https://github.com/" + nb["repo"] + chr(10) + chr(10) + "✅ اگه معتبره، بفرست:" + chr(10) + "/vpnadd " + nb["repo"].split("/")[-1] + " | " + nb["repo"] + chr(10) + "❌ اگه جعلیه، کاری نکن - خودش به لیست اضافه نمیشه!" + chr(10) + "⚠️ قبل از نصب، با VirusTotal چک کن!")
        except Exception as e: print(f"watcher loop error: {e}")
        await asyncio.sleep(7200)
async def vpnlist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    lst = vpn_get_list()
    cats = {}
    for x in lst: cats.setdefault(x.get("cat","?"), []).append(x)
    txt = "📋 لیست فیلترشکن‌ها (" + str(len(lst)) + " تا):" + chr(10) + chr(10)
    for c, items in cats.items():
        txt += "── " + c + " (" + str(len(items)) + ")" + chr(10)
        for x in items: txt += "• " + x.get("name","") + " [" + x.get("country","") + "]" + (" | " + x.get("repo","") if x.get("repo") else "") + chr(10)
        txt += chr(10)
    txt += "دستورات:" + chr(10) + "/vpncheck = چک کردن الان" + chr(10) + "/vpnadd نام | owner/repo = اضافه کردن" + chr(10) + "/vpndel نام = حذف کردن" + chr(10) + "/vpn نام = اطلاعات یه فیلترشکن"
    await send_long(update.message, txt, reply_markup=get_keyboard())
async def vpncheck_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    await update.message.reply_text("دارم گیت‌هاب رو چک می‌کنم... 🔍 (ممکنه 1-2 دقیقه طول بکشه)")
    seen = vpn_load_json(VPN_WATCH_FILE, {})
    sent = 0
    for item in vpn_get_list():
        if not item.get("repo"): continue
        rel = github_latest_release(item["repo"])
        if not rel: continue
        key = item["repo"].lower()
        if seen.get(key) == rel["tag"]: continue
        txt = await vpn_check_one(None, item, seen, silent=False)
        if txt:
            await send_long(update.message, txt, reply_markup=get_keyboard()); sent += 1
            try: await vpn_send_file(context.bot, update.effective_chat.id, getattr(vpn_check_one, "last_rel", None), item.get("name",""))
            except Exception as _e: print(f"send file in vpncheck: {_e}")
        await asyncio.sleep(0.5)
    if sent == 0: await update.message.reply_text("✅ همه به‌روزن! آپدیت جدیدی نیومده!")
    else: await update.message.reply_text(f"✅ {sent} تا آپدیت جدید پیدا شد و فرستادم!")
async def vpnadd_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    arg = " ".join(context.args or [])
    if "|" not in arg: await update.message.reply_text("فرمت: /vpnadd نام | owner/repo" + chr(10) + "مثال: /vpnadd MyVPN | user/myvpn"); return
    name, repo = [x.strip() for x in arg.split("|", 1)]
    if repo.lower() in VPN_DENYLIST: await update.message.reply_text("🚨 این ریپو توی لیست سیاهه (جعلی / کرک / LLM)! اضافه نکردم!"); return
    if any(w in (name + " " + repo).lower() for w in VPN_BLOCK_WORDS): await update.message.reply_text("🚨 اسم یا ریپو کلمه مشکوک داره (premium / unlimited / crack / ...)! اضافه نکردم - اگه مطمئنی معتبره، بگو!"); return
    extra = vpn_load_json(VPN_LIST_FILE, [])
    if any(x.get("name","").lower() == name.lower() for x in extra) or any(x.get("name","").lower() == name.lower() for x in VPN_WATCH_LIST): await update.message.reply_text("این اسم قبلا توی لیسته!"); return
    extra.append({"name": name, "repo": repo, "cat": "USER", "country": "?", "note": "اضافه شده توسط استاد"})
    vpn_save_json(VPN_LIST_FILE, extra)
    await update.message.reply_text(f"✅ {name} به لیست اضافه شد! ({repo})" + chr(10) + "حالا با /vpncheck چکش می‌کنم...")
async def vpndel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    name = " ".join(context.args or []).strip().lower()
    if not name: await update.message.reply_text("فرمت: /vpndel نام"); return
    extra = vpn_load_json(VPN_LIST_FILE, [])
    new_extra = [x for x in extra if x.get("name","").lower() != name]
    if len(new_extra) != len(extra): vpn_save_json(VPN_LIST_FILE, new_extra); await update.message.reply_text(f"✅ {name} حذف شد!"); return
    await update.message.reply_text("این اسم توی لیست قابل حذف (دستی) نیست - یا توی لیست اصلیه یا پیدا نشد!")
async def vpninfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER_ID: return
    name = " ".join(context.args or []).strip().lower()
    if not name: await update.message.reply_text("فرمت: /vpn نام" + chr(10) + "مثال: /vpn Usque"); return
    for item in vpn_get_list():
        if name in item.get("name","").lower():
            txt = "📌 " + item["name"] + chr(10) + "دسته: " + item.get("cat","") + " | کشور: " + item.get("country","") + chr(10) + "📝 " + item.get("note","") + chr(10)
            if item.get("repo"):
                txt += "🔗 https://github.com/" + item["repo"] + chr(10)
                rel = github_latest_release(item["repo"])
                if rel: txt += "🏷 آخرین نسخه: " + rel["tag"] + " (" + rel["published"] + ")" + chr(10) + "🔗 " + rel["html_url"]
            else: txt += "🔗 ریپوی گیت‌هاب نداره - با سرچ اسمش توی گیت‌هاب پیداش می‌کنم!"
            await send_long(update.message, txt, reply_markup=get_keyboard()); return
    await update.message.reply_text("پیدا نکردم! با /vpnlist لیست رو ببین!")


# ============ PIC FINAL - FIX Conflict + No Reaction ============
import urllib.parse as _up, concurrent.futures as _cf, time as _time
def _clean_q(q: str) -> str:
    import re as _re2
    q=q or ""
    q=_re2.sub(r"\{\{/?IE_\d+\}\}", "", q)
    q=_re2.sub(r"\{\{.*?\}\}", "", q)
    q=q.replace("{","").replace("}","").replace("IE_30000","").strip()
    return " ".join(q.split())
async def search_cmd(update, context):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه"); return
    q=_clean_q(" ".join(context.args) if context.args else "")
    if not q:
        await update.message.reply_text("🔍 سرچ - Shahrokh\n\nبزن:\n/search قیمت طلا"); return
    await update.message.reply_text(f"🔍 دارم سرچ میکنم: {q} ...")
    results=[]
    try:
        import requests as _rq
        from bs4 import BeautifulSoup as _BS
        r=_rq.get("https://html.duckduckgo.com/html/", params={"q": q}, headers={"User-Agent":"Mozilla/5.0"}, timeout=10)
        soup=_BS(r.text, "html.parser")
        for a in soup.select("a.result__a")[:5]:
            title=a.get_text(strip=True); href=a.get("href","")
            try:
                if "uddg=" in href: href=_up.unquote(href.split("uddg=",1)[1].split("&")[0])
            except Exception: pass
            if title and href.startswith("http"): results.append((title, href))
    except Exception as e: print(f"search failed: {e}")
    gurl="https://www.google.com/search?q="+_up.quote(q)
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("🌐 باز کردن گوگل", url=gurl)]])
    if results:
        txt=f"🔍 نتایج سرچ برای: {q}\n\n"
        for i,(t,u) in enumerate(results,1): txt+=f"{i}. {t}\n{u}\n\n"
        await update.message.reply_text(txt, reply_markup=kb)
    else:
        await update.message.reply_text(f"🔍 سرچ: {q}\n\nنتایج مستقیم پیدا نشد، لینک گوگل رو بزن!", reply_markup=kb)
async def google_cmd(update, context):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه"); return
    q=_clean_q(" ".join(context.args) if context.args else "")
    url="https://www.google.com/search?q="+_up.quote(q) if q else "https://www.google.com"
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("🌐 باز کردن گوگل", url=url)]])
    await update.message.reply_text("🌐 گوگل - Shahrokh", reply_markup=kb)
async def pic_cmd(update, context):
    if update.effective_user.id != ALLOWED_USER_ID:
        await update.message.reply_text("⛔ این ربات خصوصیه"); return
    q=_clean_q(" ".join(context.args) if context.args else "")
    if not q:
        await update.message.reply_text("📷 عکس - Shahrokh\n\nفقط اسم رو بنویس! مثلا:\nnicole kidman\nیا بزن:\n/pic monica bellucci"); return
    context.user_data["pic_q"]=q
    kb=[
      [InlineKeyboardButton("💾 همه - از 1 تا 8 مگابایت ✅", callback_data="picmb:1-8")],
      [InlineKeyboardButton("💾 1 مگ", callback_data="picmb:1"), InlineKeyboardButton("💾 2 مگ", callback_data="picmb:2"), InlineKeyboardButton("💾 3 مگ", callback_data="picmb:3"), InlineKeyboardButton("💾 4 مگ", callback_data="picmb:4")],
      [InlineKeyboardButton("💾 5 مگ", callback_data="picmb:5"), InlineKeyboardButton("💾 6 مگ", callback_data="picmb:6"), InlineKeyboardButton("💾 7 مگ", callback_data="picmb:7"), InlineKeyboardButton("💾 8 مگ", callback_data="picmb:8")],
      [InlineKeyboardButton("💾 فقط بزرگها - 5 تا 8 مگ", callback_data="picmb:5-8"), InlineKeyboardButton("💾 فقط کوچیکها - 1 تا 3 مگ", callback_data="picmb:1-3")],
    ]
    await update.message.reply_text(f"📷 عکس: {q}\n\nکدوم کیفیت رو میخوای استاد؟\nکیفیت = حجم عکس!\nاز 1 مگابایت تا 8 مگابایت! بیشتر از 8 مگ نمیارم!\n🔢 تعداد: 10 تا 60 تا | 🧍 پرتره هم داره!\n🔍 از 11 منبع: Openverse + Wikimedia + Bing + DuckDuckGo + Yahoo + Yandex + Google + Pexels + Unsplash + Pixabay + Flickr 👇", reply_markup=InlineKeyboardMarkup(kb))
async def picmb_callback(update, context):
    qq=update.callback_query
    try: await qq.answer("انتخاب شد استاد ✅")
    except Exception: pass
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        filt=qq.data.split(":",1)[1]
        qtxt=_clean_q(context.user_data.get("pic_q",""))
        if not qtxt:
            await qq.message.reply_text("❌ اسم عکس یادم رفت استاد!\nدوباره فقط اسم رو بنویس! مثلا:\nnicole kidman\nیا بزن:\n/pic monica bellucci"); return
        if "-" in filt:
            lo,hi=map(float, filt.split("-",1)); label=f"از {lo:.0f} تا {hi:.0f} مگابایت"; target=(lo+hi)/2
        else:
            lo=float(filt)-0.7; hi=float(filt)+0.7; label=f"حدود {filt} مگابایت"; target=float(filt)
        context.user_data["pic_lo"]=lo; context.user_data["pic_hi"]=hi; context.user_data["pic_label"]=label; context.user_data["pic_target"]=target
        kb=[
          [InlineKeyboardButton("🔟 10 تا", callback_data="piccount:10"), InlineKeyboardButton("2️⃣0️⃣ 20 تا", callback_data="piccount:20"), InlineKeyboardButton("3️⃣0️⃣ 30 تا", callback_data="piccount:30")],
          [InlineKeyboardButton("4️⃣0️⃣ 40 تا", callback_data="piccount:40"), InlineKeyboardButton("5️⃣0️⃣ 50 تا", callback_data="piccount:50"), InlineKeyboardButton("6️⃣0️⃣ 60 تا", callback_data="piccount:60")],
        ]
        await qq.message.reply_text(f"📷 {qtxt}\n💾 کیفیت: {label}\n\nچند تا عکس بیارم استاد؟ 👇", reply_markup=InlineKeyboardMarkup(kb))
    except Exception as e:
        print(f"picmb_callback CRASH: {e}"); import traceback; traceback.print_exc()
        try: await qq.message.reply_text(f"❌ خطا! دوباره بزن:\n/pic {context.user_data.get('pic_q','monica bellucci')}")
        except Exception: pass
async def piccount_callback(update, context):
    qq=update.callback_query
    try: await qq.answer("چند تا انتخاب شد ✅")
    except Exception: pass
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        cnt=int(qq.data.split(":",1)[1]); context.user_data["pic_count"]=cnt
        qtxt=context.user_data.get("pic_q",""); label=context.user_data.get("pic_label","")
        kb=[
          [InlineKeyboardButton("🖼️ همه عکس‌ها", callback_data="pictype:all")],
          [InlineKeyboardButton("🧍 فقط پرتره / تکی (عمودی)", callback_data="pictype:portrait")],
          [InlineKeyboardButton("📐 فقط 2000×3000 (پرتره دقیق)", callback_data="pictype:2000x3000")],
          [InlineKeyboardButton("🌄 فقط افقی (Landscape)", callback_data="pictype:landscape")],
          [InlineKeyboardButton("🧍📐 عکس پرتره تکی - افقی و عمودی", callback_data="pictype:portrait_both")],
          [InlineKeyboardButton("💃📸 مدل و مدلینگ و استودیو - پوزیشن‌های مختلف", callback_data="pictype:model")],
          [InlineKeyboardButton("🔀 خودکار - خودش متفاوت بیاره (بدون دکمه زدن!)", callback_data="pictype:auto")],
        ]
        await qq.message.reply_text(f"📷 {qtxt}\n💾 {label}\n🔢 تعداد: {cnt} تا\n\nچه نوع عکسی بیارم استاد؟ 👇\n🧍 پرتره = عکس تکی و عمودی سوژه", reply_markup=InlineKeyboardMarkup(kb))
    except Exception as e:
        print(f"piccount CRASH: {e}")
async def pictype_callback(update, context):
    qq=update.callback_query
    try: await qq.answer("دارم میارم استاد... ⏳")
    except Exception: pass
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        typ=qq.data.split(":",1)[1]
        # حالت خودکار: هر بار لیست رو قاطی می‌کنه تا عکس‌های متفاوت بیاد + خودش دسته‌ها رو پشت سر هم می‌فرسته
        if typ=="auto":
            import random as _rnd_auto; _rnd_auto.shuffle(context.user_data.get("pic_list",[])) if context.user_data.get("pic_list") else None
            context.user_data["pic_auto"]=True; context.user_data["pic_type"]="all"; typ="all"
        else:
            context.user_data["pic_auto"]=False
        context.user_data["pic_type"]=typ
        qtxt=context.user_data.get("pic_q",""); lo=context.user_data.get("pic_lo",1); hi=context.user_data.get("pic_hi",8); label=context.user_data.get("pic_label",""); target=context.user_data.get("pic_target",1); cnt=context.user_data.get("pic_count",10)
        type_name={"all":"همه","portrait":"فقط پرتره / تکی","2000x3000":"فقط 2000×3000","landscape":"فقط افقی","portrait_both":"پرتره تکی - افقی و عمودی","model":"مدل و مدلینگ و استودیو"}.get(typ,"همه")
        await qq.message.reply_text(f"📷 دارم عکسا رو میارم...\n{qtxt}\n💾 {label} | 🔢 {cnt} تا | 🖼️ {type_name}\nصبر کن استاد... (حداکثر 60 ثانیه)")
        await _pic_mb_send(update, context, qtxt, lo, hi, label, target, cnt, typ)
    except Exception as e:
        print(f"pictype CRASH: {e}"); import traceback; traceback.print_exc()
        try: await qq.message.reply_text(f"❌ خطا! دوباره بزن:\n/pic {context.user_data.get('pic_q','monica bellucci')}")
        except Exception: pass
async def picpage_callback(update, context):
    qq=update.callback_query
    try: await qq.answer()
    except Exception: pass
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        action=qq.data.split(":",1)[1]
        lst=context.user_data.get("pic_list",[])
        if not lst:
            await qq.message.reply_text("❌ لیست عکسا تموم شد! دوباره بزن:\n/pic "+context.user_data.get("pic_q","")); return
        page=context.user_data.get("pic_page",0)
        per=10
        total_pages=(len(lst)+per-1)//per
        if action=="next" and page<total_pages-1: page+=1
        elif action=="prev" and page>0: page-=1
        elif action.startswith("goto"):
            page=int(action[4:]); page=max(0,min(page,total_pages-1))
        context.user_data["pic_page"]=page
        await _pic_send_page(update, context, page)
    except Exception as e:
        print(f"picpage CRASH: {e}")
async def _pic_send_page(update, context, page):
    lst=context.user_data.get("pic_list",[]); qtxt=context.user_data.get("pic_q",""); label=context.user_data.get("pic_label",""); typ=context.user_data.get("pic_type","all")
    per=10; total_pages=(len(lst)+per-1)//per
    start=page*per; batch=lst[start:start+per]
    type_name={"all":"همه","portrait":"پرتره","2000x3000":"2000×3000","landscape":"افقی","portrait_both":"پرتره تکی افقی+عمودی","model":"مدل/مدلینگ/استودیو"}.get(typ,"همه")
    await update.effective_message.reply_text(f"📂 دسته {page+1} از {total_pages} | 📷 {qtxt}\n💾 {label} | 🖼️ {type_name} | 📊 کل: {len(lst)} عکس")
    sent=0
    for j,(u,mb,w,h) in enumerate(batch, start+1):
        try:
            mb_txt = f"{mb:.2f} مگ" if mb!=-1 else "نامشخص"
            _dl_kb=InlineKeyboardMarkup([[InlineKeyboardButton("⬇️ دانلود با کیفیت اصلی (فایل)", callback_data=f"picdl:{j-1}")]])
            await update.effective_message.reply_photo(photo=u, caption=f"📷 {qtxt} - عکس {j}\n💾 حجم: {mb_txt} | 📐 سایز: {w}×{h}\n⬇️ برای دانلود با کیفیت اصلی، دکمه زیر رو بزن!", reply_markup=_dl_kb)
            sent+=1
        except Exception as e:
            print(f"send page {page} item {j} failed: {e}"); continue
    # دکمه‌های دسته‌بندی
    btns=[]
    if page>0: btns.append(InlineKeyboardButton("◀️ دسته قبلی", callback_data="picpage:prev"))
    if page<total_pages-1: btns.append(InlineKeyboardButton("دسته بعدی ▶️", callback_data="picpage:next"))
    kb=[]
    if btns: kb.append(btns)
    # دکمه‌های پرش سریع به دسته‌ها - اگه بیشتر از 10 دسته بود، فقط 1 و 5 و 10 و آخر
    if total_pages>1:
        jumps=[]
        pages_to_show=[0,1,2] if total_pages<=6 else [0,1,2, total_pages//2, total_pages-2, total_pages-1]
        seen=set()
        for p in pages_to_show:
            if p not in seen and 0<=p<total_pages:
                seen.add(p)
                txt=f"✅ دسته {p+1}" if p==page else f"دسته {p+1}"
                jumps.append(InlineKeyboardButton(txt, callback_data=f"picpage:goto{p}"))
        # 3 تا در هر ردیف
        for i in range(0,len(jumps),3): kb.append(jumps[i:i+3])
    # دکمه خودکار همیشه پایین هر جستجو، پایین دکمه دانلود! - هر بار بزنی، عکس‌های جدید و متفاوت میاره
    kb.append([InlineKeyboardButton("🔀 خودکار - خودش متفاوت بیاره (بدون دکمه زدن!)", callback_data="picmore:auto")])
    # حالت خودکار: بدون دکمه زدن، خودش دسته بعدی متفاوت رو میاره!
    if context.user_data.get("pic_auto") and page<total_pages-1:
        import asyncio as _aio_auto
        await update.effective_message.reply_text(f"🔀 خودکار... دارم دسته {page+2} متفاوت رو میارم... ⏳")
        await _aio_auto.sleep(3)
        context.user_data["pic_page"]=page+1
        await _pic_send_page(update, context, page+1)
        return
    await update.effective_message.reply_text(f"📂 دسته {page+1} از {total_pages} رو دیدی استاد!\n👇 بازم میخوای؟ دکمه خودکار پایین رو بزن، عکس‌های جدید و متفاوت میارم!", reply_markup=InlineKeyboardMarkup(kb))
def _one_source(args):
    name, fn = args
    try:
        r=fn()
        print(f"pic source {name}: {len(r)} urls")
        return r
    except Exception as e:
        print(f"pic source {name} FAILED: {e}")
        return []
def _fetch_pic_urls_fast(qtxt):
    import requests as _rq, re as _re, urllib.parse as _up2
    H={"User-Agent":"ShahrokhBot/1.0 (Telegram bot; contact: bot owner)","Accept":"application/json, text/html"}
    def _openverse():
        out=[]
        try:
            for _pg in [1,2]:
                try:
                    rr=_rq.get("https://api.openverse.org/v1/images/", params={"q":qtxt,"page_size":50,"page":_pg}, headers=H, timeout=12)
                    if rr.status_code!=200: continue
                    for x in rr.json().get("results",[]) or []:
                        u=x.get("url") or x.get("foreign_landing_url")
                        if u and u.startswith("http"): out.append(u)
                except Exception as e: print(f"openverse pg{_pg} fail: {e}")
        except Exception as e: print(f"openverse fail: {e}")
        return out
    def _wiki():
        out=[]
        # روش 1: generator=search
        try:
            r=_rq.get("https://commons.wikimedia.org/w/api.php", params={"action":"query","format":"json","generator":"search","gsrsearch":qtxt+" filetype:bitmap","gsrnamespace":6,"gsrlimit":50,"prop":"imageinfo","iiprop":"url|size|mime","iiurlwidth":1200}, headers=H, timeout=12)
            if r.status_code==200:
                for p in (r.json().get("query",{}).get("pages",{}) or {}).values():
                    ii=(p.get("imageinfo") or [{}])[0]
                    u=ii.get("thumburl") or ii.get("url")
                    if u: out.append(u)
        except Exception as e: print(f"wiki gen fail: {e}")
        # روش 2: list=search - اگه روش 1 کم بود
        if len(out)<10:
            try:
                r=_rq.get("https://commons.wikimedia.org/w/api.php", params={"action":"query","format":"json","list":"search","srsearch":qtxt,"srnamespace":6,"srlimit":50}, headers=H, timeout=12)
                titles=[x.get("title") for x in (r.json().get("query",{}).get("search",[]) or []) if x.get("title")]
                for t in titles[:30]:
                    out.append("https://commons.wikimedia.org/wiki/Special:FilePath/"+_up2.quote(t.replace("File:",""))+"?width=1200")
            except Exception as e: print(f"wiki list fail: {e}")
        return out
    def _bing():
        out=[]
        try:
            r=_rq.get("https://www.bing.com/images/search", params={"q":qtxt,"count":35}, headers={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36"}, timeout=12)
            out.extend(_re.findall(r'"murl":"(https?://[^"]+)"', r.text))
        except Exception as e: print(f"bing fail: {e}")
        return out[:50]
    # فقط 3 منبع مطمئن، موازی - نه 11 تا که رندر رو خفه کنه!
    import concurrent.futures as _cf2
    with _cf2.ThreadPoolExecutor(max_workers=3) as ex:
        futs={ex.submit(fn):name for name,fn in [("openverse",_openverse),("wiki",_wiki),("bing",_bing)]}
        results={}
        for fut in _cf2.as_completed(futs, timeout=25):
            name=futs[fut]
            try: results[name]=fut.result() or []
            except Exception as e: print(f"pic source {name} FAILED: {e}"); results[name]=[]
            print(f"pic source {name}: {len(results[name])} urls")
    urls=[]; seen=set()
    for name in ["openverse","wiki","bing"]:
        for u in results.get(name,[]):
            if u and u.startswith("http") and u not in seen:
                seen.add(u); urls.append(u)
    print(f"pic total urls: {len(urls)}")
    return urls[:150]

async def _pic_mb_send(update, context, qtxt, lo, hi, label, target, cnt=10, typ="all"):
    import requests as _rq, io as _io, re as _re2
    from PIL import Image as _PILImage
    # --- جستجوی چندگانه برای تنوع پوزیشن (مدل/استودیو) ---
    queries=[qtxt]
    if typ=="model":
        queries=[qtxt+" model studio photoshoot", qtxt+" fashion model pose"]
    elif typ=="portrait_both":
        queries=[qtxt+" portrait", qtxt]
    elif typ=="portrait":
        queries=[qtxt+" portrait single", qtxt]
    urls=[]
    # اگه از دکمه "خودکار پایین جستجو" اومده، از لیست تازه استفاده کن (نه سرچ تکراری!)
    if context.user_data.get("_picmore_fresh"):
        urls=list(context.user_data.pop("_picmore_fresh"))
    else:
     try:
        for qq in queries:
            try: urls.extend(_fetch_pic_urls_fast(qq))
            except Exception as e: print(f"fetch subquery {qq} failed: {e}")
     except Exception as e: print(f"fetch crash: {e}"); urls=[]
    # حذف تکراری + قاطی کردن برای تنوع پوزیشن (نه اینکه همه از یه سرچ بیان)
    seen=set(); uniq=[]
    for u in urls:
        if u not in seen: seen.add(u); uniq.append(u)
    urls=uniq
    # خودکار + مدل: قاطی کن تا هر بار عکس‌های متفاوت بیاد (نه تکراری!)
    if context.user_data.get("pic_auto") or typ=="model":
        import random as _rnd, time as _t_rnd; _rnd.seed(int(_t_rnd.time())%100000 if context.user_data.get('pic_auto') else 7); _rnd.shuffle(urls)
    print(f"pic: queries={len(queries)} urls={len(urls)} typ={typ}")
    if not urls:
        await update.effective_message.reply_text(f"❌ هیچ منبعی جواب نداد استاد!\nدوباره بزن:\n/pic {qtxt}"); return
    # ===== اسکن موازی + بینایی (تشخیص چهره) =====
    def _scan_one(u):
        import requests as _rq2, io as _io2, re as _re3, struct as _st
        from PIL import Image as _PILImage2
        def _dims_from_bytes(b):
            # PNG IHDR
            try:
                if b[:8]==b'\x89PNG\r\n\x1a\n' and len(b)>=24:
                    w=_st.unpack(">I", b[16:20])[0]; h=_st.unpack(">I", b[20:24])[0]; return w,h
                if b[:2]==b'\xff\xd8':  # JPEG - پیدا کردن SOF
                    i=2
                    while i+9<len(b):
                        if b[i]!=0xFF: break
                        marker=b[i+1]
                        if marker in (0xC0,0xC1,0xC2):
                            h=_st.unpack(">H", b[i+5:i+7])[0]; w=_st.unpack(">H", b[i+7:i+9])[0]; return w,h
                        if marker in (0xD8,0xD9,0x01) or 0xD0<=marker<=0xD7: i+=2; continue
                        ln=_st.unpack(">H", b[i+2:i+4])[0]; i+=2+ln
                if b[:4]==b'RIFF' and b[8:12]==b'WEBP':
                    # WebP VP8X / VP8L / VP8
                    if len(b)>=30 and b[12:16]==b'VP8X':
                        w=1+_st.unpack("<I", b[24:27]+b'\x00')[0]; h=1+_st.unpack("<I", b[27:30]+b'\x00')[0]; return w,h
                    if len(b)>=30 and b[12:16]==b'VP8 ':
                        w=_st.unpack("<H", b[26:28])[0]&0x3FFF; h=_st.unpack("<H", b[28:30])[0]&0x3FFF; return w,h
            except Exception: pass
            return 0,0
        try:
            mb=None
            try:
                h=_rq2.head(u, headers={"User-Agent":"Mozilla/5.0"}, timeout=4, allow_redirects=True)
                cl=h.headers.get("Content-Length") or h.headers.get("content-length")
                if cl: mb=int(cl)/1024/1024
            except Exception: pass
            w,hgt=0,0; faces=-1; data=b""
            try:
                # اول دانلود جزئی 800K برای هدر سایز
                r=_rq2.get(u, headers={"User-Agent":"Mozilla/5.0","Range":"bytes=0-800000"}, timeout=8)
                if mb is None:
                    cr=r.headers.get("Content-Range") or ""
                    m=_re3.search(r"/(\d+)", cr)
                    if m: mb=int(m.group(1))/1024/1024
                    elif r.headers.get("Content-Length"):
                        try: mb=int(r.headers.get("Content-Length"))/1024/1024
                        except Exception: pass
                data=r.content if r.status_code in (200,206) else b""
                if len(data)>1000:
                    w,hgt=_dims_from_bytes(data)
                    if w==0:
                        # هدر کامل نبود - با PIL روی همون جزئی امتحان کن
                        try:
                            im=_PILImage2.open(_io2.BytesIO(data)); w,hgt=im.size
                        except Exception: w,hgt=0,0
                    if w==0:
                        # آخرین راه: دانلود کامل تا 3 مگ برای سایز دقیق
                        try:
                            r2=_rq2.get(u, headers={"User-Agent":"Mozilla/5.0"}, timeout=10, stream=True)
                            full=b""
                            for chunk in r2.iter_content(65536):
                                full+=chunk
                                if len(full)>3000000: break
                            if mb is None or mb==-1:
                                try: mb=len(full)/1024/1024 if len(full)>100000 else mb
                                except Exception: pass
                            if len(full)>1000:
                                w,hgt=_dims_from_bytes(full)
                                if w==0:
                                    try:
                                        im=_PILImage2.open(_io2.BytesIO(full)); w,hgt=im.size
                                    except Exception: pass
                                data=full
                        except Exception: pass
                    # بینایی فقط اگه دیتا کامل بود
                    try:
                        import cv2 as _cv, numpy as _np
                        arr=_np.frombuffer(data, dtype=_np.uint8)
                        img=_cv.imdecode(arr, _cv.IMREAD_COLOR)
                        if img is not None:
                            small=_cv.resize(img, (0,0), fx=0.4, fy=0.4)
                            gray=_cv.cvtColor(small, _cv.COLOR_BGR2GRAY)
                            cascade=_cv.CascadeClassifier(_cv.data.haarcascades+"haarcascade_frontalface_default.xml")
                            faces=len(cascade.detectMultiScale(gray, 1.1, 4))
                    except Exception: faces=-1
            except Exception: pass
            if w==0: return None
            if w<400 or hgt<400: return None
            if mb is None or mb<=0: mb=-1
            if mb!=-1 and mb>15: return None
            if typ=="portrait" and not (hgt>w*1.15): return None
            if typ=="2000x3000":
                if not (1300<=w<=3000 and 1900<=hgt<=4200): return None
                if not (0.48<=w/hgt<=0.88): return None
            if typ=="landscape" and not (w>hgt*1.15): return None
            if typ=="portrait_both":
                ratio=max(w,hgt)/max(1,min(w,hgt))
                if ratio>2.8: return None
                if faces>2: return None
            if typ=="model":
                ratio=max(w,hgt)/max(1,min(w,hgt))
                if ratio>2.8: return None
                if faces>3: return None
            return (u,mb,w,hgt,faces)
        except Exception: return None
    import concurrent.futures as _cf2
    items_raw=[]
    with _cf2.ThreadPoolExecutor(max_workers=20) as ex2:
        for res in ex2.map(_scan_one, urls[:200]):
            if res: items_raw.append(res)
    items=[(u,mb,w,h) for (u,mb,w,h,f) in items_raw]
    print(f"pic VISION: scanned={len(urls[:200])} kept={len(items)}")
    if not items and items_raw:
        items=[(u,mb,w,h) for (u,mb,w,h,f) in items_raw]
        print("pic FALLBACK relaxed")
    if not items:
        await update.effective_message.reply_text(f"⚠️ اسکن سایز جواب نداد استاد! دارم بدون فیلتر سایز می‌فرستم...")
        chosen_fallback=[(u,target,0,0) for u in urls[:cnt]]
        context.user_data["pic_list"]=chosen_fallback; context.user_data["pic_page"]=0
        await update.effective_message.reply_text(f"📷 نتایج: {qtxt}\n💾 {label} | 📊 {len(chosen_fallback)} عکس (بدون فیلتر سایز)")
        await _pic_send_page(update, context, 0)
        return
    print(f"pic: urls={len(urls)} filtered={len(items)} typ={typ} cnt={cnt}")
    if not items:
        await update.effective_message.reply_text(f"❌ با این فیلتر ({typ} / {label}) عکسی پیدا نشد استاد!\nیه بار با «همه» امتحان کن:\n/pic {qtxt}"); return
    # حجم نامشخص (-1) رو جزو نزدیک‌ها حساب کن، نه حذف!
    in_range=[x for x in items if x[1]==-1 or (lo<=x[1]<=hi)]
    pool=in_range if len(in_range)>=5 else items
    # اگه in_range کم بود، با بقیه پرش کن تا به تعداد خواسته‌شده برسیم
    if len(pool)<cnt and len(items)>len(pool):
        _seen=set(id(x) for x in pool)
        for _x in items:
            if id(_x) not in _seen: pool.append(_x); _seen.add(id(_x))
            if len(pool)>=cnt: break
    pool=sorted(pool, key=lambda x: abs((x[1] if x[1]!=-1 else target)-target))
    chosen=pool[:max(cnt,60)] if len(pool)>cnt else pool
    note=f"💾 {label} | 🖼️ {typ} | 📊 پیدا شده: {len(chosen)} عکس"
    if not in_range: note+=f"\n⚠️ دقیقاً {label} پیدا نشد! نزدیک‌ترین‌ها رو آوردم!"
    context.user_data["pic_list"]=chosen; context.user_data["pic_page"]=0
    await update.effective_message.reply_text(f"📷 نتایج: {qtxt}\n{note}\n\n📂 دارم دسته 1 رو می‌فرستم...")
    await _pic_send_page(update, context, 0)

async def search_callback(update, context):
    qq=update.callback_query
    try: await qq.answer()
    except Exception: pass
    if qq.data=="search_help": await qq.message.reply_text("🔍 سرچ!\n\nبزن:\n/search قیمت طلا")
    elif qq.data=="google_help":
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("🌐 باز کردن گوگل", url="https://www.google.com")]])
        await qq.message.reply_text("🌐 گوگل!", reply_markup=kb)
    elif qq.data=="pic_help": await qq.message.reply_text("📷 عکس!\n\nفقط اسم رو بنویس! مثلا:\nnicole kidman\nیا بزن:\n/pic monica bellucci")
async def picdl_callback(update, context):
    qq=update.callback_query
    try: await qq.answer("دارم دانلود می‌کنم... ⏳")
    except Exception: pass
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        idx=int(qq.data.split(":",1)[1])
        lst=context.user_data.get("pic_list",[]); qtxt=context.user_data.get("pic_q","pic")
        if not lst or idx<0 or idx>=len(lst):
            await qq.message.reply_text("❌ این عکس دیگه توی لیست نیست! دوباره سرچ کن."); return
        u,mb,w,h=lst[idx]
        await qq.message.reply_text(f"⬇️ دارم با کیفیت اصلی دانلود می‌کنم...\n📷 {qtxt} - عکس {idx+1}")
        import requests as _rq_dl, io as _io_dl
        r=_rq_dl.get(u, headers={"User-Agent":"Mozilla/5.0"}, timeout=30)
        data=r.content
        ext=".jpg"
        if data[:8]==b'\x89PNG\r\n\x1a\n': ext=".png"
        elif data[:4]==b'RIFF': ext=".webp"
        fname=f"{qtxt.replace(' ','_')}_{idx+1}{ext}"
        await update.effective_message.reply_document(document=_io_dl.BytesIO(data), filename=fname, caption=f"⬇️ دانلود شد استاد!\n📷 {qtxt} - عکس {idx+1}\n💾 {len(data)/1024/1024:.2f} مگ | 📐 {w}×{h}\nحالا می‌تونی ذخیره‌ش کنی!")
    except Exception as e:
        print(f"picdl CRASH: {e}")
        try: await qq.message.reply_text("❌ دانلود نشد! دوباره بزن.")
        except Exception: pass
async def picmore_callback(update, context):
    qq=update.callback_query
    try: await qq.answer("دارم عکس‌های جدید و متفاوت میارم... ⏳")
    except Exception: pass
    if update.effective_user.id != ALLOWED_USER_ID: return
    try:
        qtxt=context.user_data.get("pic_q",""); lo=context.user_data.get("pic_lo",1); hi=context.user_data.get("pic_hi",8); label=context.user_data.get("pic_label",""); target=context.user_data.get("pic_target",1); cnt=context.user_data.get("pic_count",10)
        if not qtxt:
            await qq.message.reply_text("❌ اسم یادم رفت! دوباره اسم رو بنویس."); return
        # عکس‌های قبلی رو یادمون بمونه تا تکراری نیاریم
        seen_urls=set(context.user_data.get("pic_seen_urls",[]))
        for _u,_mb,_w,_h in context.user_data.get("pic_list",[]): seen_urls.add(_u)
        await qq.message.reply_text(f"🔀 خودکار...\n📷 {qtxt}\nدارم عکس‌های جدید و متفاوت میارم، تکراری‌ها رو نمیارم... ⏳")
        context.user_data["pic_auto"]=True; context.user_data["pic_type"]="all"
        # سرچ تازه با کلمات متفاوت برای تنوع بیشتر (مثل گوگل)
        import random as _rnd_m, time as _t_m
        _suffixes=["", " portrait", " photoshoot", " 2024", " 2025", " red carpet", " photos"]
        _q2=qtxt+_rnd_m.choice(_suffixes)
        urls=_fetch_pic_urls_fast(_q2)
        _rnd_m.seed(int(_t_m.time())%100000); _rnd_m.shuffle(urls)
        # فقط عکس‌های جدید (دیده نشده)
        fresh=[u for u in urls if u not in seen_urls]
        if not fresh:
            fresh=[u for u in urls if u not in set()]
        if not fresh:
            await qq.message.reply_text("❌ عکس جدید پیدا نکردم! دوباره بزن."); return
        # اسکن + ساخت لیست جدید فقط از عکس‌های تازه (دوباره از اول)
        context.user_data["pic_seen_urls"]=list(seen_urls)
        # از تابع اصلی استفاده می‌کنیم ولی لیست قبلی رو موقتاً خالی می‌کنیم تا فقط تازه‌ها بیان
        context.user_data["_picmore_fresh"]=fresh
        await _pic_mb_send(update, context, qtxt, lo, hi, label, target, cnt, "all")
    except Exception as e:
        print(f"picmore CRASH: {e}"); import traceback; traceback.print_exc()
        try: await qq.message.reply_text("❌ خطا! دوباره بزن.")
        except Exception: pass
# ============ END PIC FINAL ============

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("cookie", cookie_status_handler))
app.add_handler(CommandHandler("vpnlist", vpnlist_cmd))
app.add_handler(CommandHandler("vpncheck", vpncheck_cmd))
app.add_handler(CommandHandler("vpnadd", vpnadd_cmd))
app.add_handler(CommandHandler("vpndel", vpndel_cmd))
app.add_handler(CommandHandler("vpn", vpninfo_cmd))
app.add_handler(CommandHandler("search", search_cmd))
app.add_handler(CommandHandler("google", google_cmd))
app.add_handler(CommandHandler("pic", pic_cmd))
app.add_handler(MessageHandler(filters.Document.ALL, document_handler))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
app.add_handler(MessageHandler(filters.VOICE, voice_handler))
app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
app.add_handler(MessageHandler(filters.VIDEO | filters.AUDIO | filters.VIDEO_NOTE | filters.Sticker.ALL, media_file_handler))
app.add_handler(CallbackQueryHandler(search_callback, pattern="^(search_help|google_help|pic_help)$"))
app.add_handler(CallbackQueryHandler(picmb_callback, pattern="^picmb:"))
app.add_handler(CallbackQueryHandler(piccount_callback, pattern="^piccount:"))
app.add_handler(CallbackQueryHandler(pictype_callback, pattern="^pictype:"))
app.add_handler(CallbackQueryHandler(picpage_callback, pattern="^picpage:"))
app.add_handler(CallbackQueryHandler(picdl_callback, pattern="^picdl:"))
app.add_handler(CallbackQueryHandler(picmore_callback, pattern="^picmore:"))
app.add_handler(CallbackQueryHandler(button_click))

async def _vpn_post_init(app):
    asyncio.create_task(vpn_watcher_loop(app))
app.post_init = _vpn_post_init

if __name__ == "__main__":
    try:
        asyncio.set_event_loop(asyncio.new_event_loop())
    except: pass
    # (Keep-alive early already running at top - no second server here)
    # ===== شروع تمیز - بدون دستکاری event loop! (دستکاری loop باعث RuntimeWarning و فریز ربات میشد) =====
    async def _on_error(update, context):
        try:
            print(f"ERROR ignored: {context.error}")
        except Exception: pass
    app.add_error_handler(_on_error)
    # delete_webhook رو بذار توی post_init تا خود PTB با loop درست اجراش کنه
    _orig_post_init = app.post_init
    async def _post_init_fixed(a):
        try:
            await a.bot.delete_webhook(drop_pending_updates=True)
            print("webhook deleted in post_init - only this instance gets updates")
        except Exception as e:
            print(f"delete_webhook in post_init failed (ignore): {e}")
        if _orig_post_init:
            try: await _orig_post_init(a)
            except Exception as e: print(f"orig post_init failed: {e}")
    app.post_init = _post_init_fixed
    print("starting polling (single clean run_polling)...", flush=True)
    app.run_polling(drop_pending_updates=True, allowed_updates=["message","callback_query"])
