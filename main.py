import os, threading, asyncio, re, requests, base64, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq

TOKEN = os.getenv("TELEGRAM_TOKEN")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
ALLOWED_USER_ID = 116430854


# --- تمیز کردن اسم آهنگ ---
ALIASES = {"هایدر": "هایده", "حایده": "هایده", "هايده": "هایده", "هایدره": "هایده", "هایدهه": "هایده", "هیدر": "هایده", "حیدر": "هایده"}
STOP_WORDS = ["سلام","میخوام","میخواهم","بر","من","برام","برایم","لطفا","پیدا","کنی","کن","بیارش","بیار","تو","همین","روبات","ربات","خودت","اینجا","رو","را","های","بفرست","بده"]

# برای اسپاتیفای: اسم فارسی -> انگلیسی
# دیکشنری کامل خواننده‌های ایرانی: فارسی -> انگلیسی (برای اسپاتیفای)
LATIN_NAMES = {
    # قدیمی‌ها و کلاسیک
    "هایده": "Hayedeh", "مهستی": "Mahasti", "گوگوش": "Googoosh", "ابی": "Ebi", "داریوش": "Dariush",
    "معین": "Moein", "ستار": "Sattar", "فرهاد": "Farhad Mehrad", "فریدون فروغی": "Fereydoun Foroughi",
    "فروغی": "Foroughi", "ویگن": "Viguen", "حمیرا": "Homeyra", "لیلا فروهر": "Leila Forouhar",
    "شهره": "Shohreh", "شهرام شب پره": "Shahram Shabpareh", "شب پره": "Shabpareh", "اندی": "Andy",
    "کوروس": "Kourosh", "منصور": "Mansour", "سیاوش قمیشی": "Siavash Ghomayshi", "قمیشی": "Ghomayshi",
    "حسن شماعی زاده": "Hassan Shamaizadeh", "شماعی زاده": "Shamaizadeh", "عارف": "Aref",
    "فرامرز اصلانی": "Faramarz Aslani", "اصلانی": "Aslani", "ابی": "Ebi", "مرتضی": "Morteza",
    "نسرین": "Nasrin", "الهه": "Elaheh", "دلکش": "Delkash", "مرضیه": "Marzieh", "بنان": "Banan",
    "شجریان": "Shajarian", "همایون شجریان": "Homayoun Shajarian", "علیرضا قربانی": "Alireza Ghorbani",
    "قربانی": "Ghorbani", "محسن چاوشی": "Mohsen Chavoshi", "چاوشی": "Chavoshi",
    # پاپ جدید
    "شادمهر": "Shadmehr", "شادمهر عقیلی": "Shadmehr Aghili", "عقیلی": "Aghili",
    "مازیار فلاحی": "Mazyar Fallahi", "فلاحی": "Fallahi", "احسان خواجه امیری": "Ehsan Khajeh Amiri",
    "خواجه امیری": "Khajeh Amiri", "محمد علیزاده": "Mohammad Alizadeh", "علیزاده": "Alizadeh",
    "رضا صادقی": "Reza Sadeghi", "صادقی": "Sadeghi", "بنیامین بهادری": "Benyamin Bahadori",
    "بنیامین": "Benyamin", "فرزاد فرزین": "Farzad Farzin", "فرزین": "Farzin",
    "بابک جهانبخش": "Babak Jahanbakhsh", "جهانبخش": "Jahanbakhsh",
    "مرتضی پاشایی": "Morteza Pashaei", "پاشایی": "Pashaei",
    "علی یاسینی": "Ali Yasini", "یاسینی": "Yasini", "مهراد جم": "Mehrad Jam", "جم": "Mehrad Jam",
    "آرش": "Arash", "سامی بیگی": "Sami Beigi", "بیگی": "Beigi",
    "سیروان خسروی": "Sirvan Khosravi", "خسروی": "Khosravi", "زانیار خسروی": "Xaniar Khosravi",
    "زانیار": "Xaniar", "اشوان": "Ashvan", "مسیح": "Masih", "آرش": "Arash", "مسیح و آرش": "Masih Arash",
    "راغب": "Ragheb", "حامد همایون": "Hamed Homayoun", "همایون": "Homayoun",
    "علیرضا طلیسچی": "Alireza Talischi", "طلیسچی": "Talischi",
    "بهنام بانی": "Behnam Bani", "بانی": "Bani", "مسعود صادقلو": "Masoud Sadeghloo", "صادقلو": "Sadeghloo",
    "هوروش بند": "Horosh Band", "هوروش": "Horosh", "ماکان بند": "Makan Band", "ماکان": "Makan",
    "مهدی دارابی": "Mehdi Darabi", "دارابی": "Darabi", "مهدی احمدوند": "Mehdi Ahmadvand", "احمدوند": "Ahmadvand",
    "حامد سلطانی": "Hamed Soltani", "مجید رضوی": "Majid Razavi", "رضوی": "Razavi",
    "امیر عظیمی": "Amir Azimi", "عظیمی": "Azimi", "نیما": "Nima", "شروین حاجی پور": "Shervin Hajipour",
    "شروین": "Shervin", "حاجی پور": "Hajipour", "معین زد": "Moein Z", "زد": "Z",
    # رپ و هیپ هاپ
    "تتلو": "Tataloo", "امیر تتلو": "Amir Tataloo", "پیشرو": "Pishro", "رضا پیشرو": "Reza Pishro",
    "یاس": "Yas", "یاسر": "Yas", "هیچکس": "Hichkas", "سروش هیچکس": "Hichkas",
    "بهزاد لیتو": "Behzad Leito", "لیتو": "Leito", "سپهر خلسه": "Sepehr Khalse", "خلسه": "Khalse",
    "علی سورنا": "Ali Sorena", "سورنا": "Sorena", "مهراد هیدن": "Mehrzad Hidden", "هیدن": "Hidden",
    "سهراب ام جی": "Sohrab MJ", "ام جی": "MJ", "پوری": "Puri", "پوتک": "Putak",
    "شایع": "Shayea", "خشی": "Khashi", "دلو": "Delo", "فدایی": "Fadaei",
    "مهراد": "Mehrzad", "جیدال": "Gedal", "سهراب": "Sohrab", "حصین": "Hossein",
    "عرفان": "Erfan", "امیر خلوت": "Amir Khalvat", "خلوت": "Khalvat",
    "سعید دهقان": "Saeed Dehghan", "شاهین نجفی": "Shahin Najafi", "نجفی": "Najafi",
    "زدبازی": "Zedbazi", "سامان ویلسون": "Saman Wilson", "ویلسون": "Wilson",
    "سهراب پاکزاد": "Sohrab Pakzad", "پاکزاد": "Pakzad",
    # زن‌های جدید
    "سارا نائینی": "Sara Naeini", "نائینی": "Naeini", "هلیا": "Helia",
    "آوا": "Ava", "سحر": "Sahar", "یگانه": "Yeganeh", "رها": "Raha",
    "نگار": "Negar", "مریم": "Maryam", "الناز": "Elnaz", "ترانه": "Taraneh",
    # سنتی و تلفیقی
    "کیهان کلهر": "Kayhan Kalhor", "کلهر": "Kalhor", "علیرضا افتخاری": "Alireza Eftekhari", "افتخاری": "Eftekhari",
    "سالار عقیلی": "Salar Aghili", "عقیلی": "Aghili", "پرواز همای": "Parvaz Homay", "همای": "Homay",
    "محمد اصفهانی": "Mohammad Esfahani", "اصفهانی": "Esfahani", "محمد رضا گلزار": "Mohammad Reza Golzar", "گلزار": "Golzar",
    "رضا بهرام": "Reza Bahram", "بهرام": "Bahram", "گرشا رضایی": "Garsha Rezaei", "رضایی": "Rezaei",
    "میثم ابراهیمی": "Meysam Ebrahimi", "ابراهیمی": "Ebrahimi",
    "احمد سلو": "Ahmad Solo", "سلو": "Solo", "مصطفی راغب": "Mostafa Ragheb",

    # --- خواننده‌های خارجی: فارسی -> انگلیسی ---
    "ادل": "Adele", "ادله": "Adele",
    "بیلی آیلیش": "Billie Eilish", "بیلی": "Billie Eilish", "آیلیش": "Billie Eilish",
    "اد شیرن": "Ed Sheeran", "ادشیرن": "Ed Sheeran", "شیرن": "Ed Sheeran",
    "تیلور سویفت": "Taylor Swift", "تیلور": "Taylor Swift", "سویفت": "Taylor Swift",
    "آریانا گرانده": "Ariana Grande", "آریانا": "Ariana Grande", "گرانده": "Ariana Grande",
    "جاستین بیبر": "Justin Bieber", "جاستین": "Justin Bieber", "بیبر": "Justin Bieber",
    "سلنا گومز": "Selena Gomez", "سلنا": "Selena Gomez", "گومز": "Selena Gomez",
    "شکیرا": "Shakira", "شاکیرا": "Shakira",
    "ریهانا": "Rihanna", "ریحانا": "Rihanna",
    "بیانسه": "Beyonce", "بیانسه": "Beyonce",
    "لیدی گاگا": "Lady Gaga", "گاگا": "Lady Gaga",
    "کتی پری": "Katy Perry", "کیتی پری": "Katy Perry",
    "برونو مارس": "Bruno Mars", "برونو": "Bruno Mars",
    "د ویکند": "The Weeknd", "ویکند": "The Weeknd",
    "دریک": "Drake", "امینه": "Eminem", "امینم": "Eminem",
    "پست مالون": "Post Malone", "مالون": "Post Malone",
    "تراویس اسکات": "Travis Scott", "تراویس": "Travis Scott",
    "کانیه وست": "Kanye West", "کانیه": "Kanye West",
    "جی زی": "Jay-Z", "جی‌زی": "Jay-Z",
    "مایکل جکسون": "Michael Jackson", "مایکل": "Michael Jackson", "جکسون": "Michael Jackson",
    "مدونا": "Madonna", "ویتنی هیوستون": "Whitney Houston", "ویتنی": "Whitney Houston",
    "سلین دیون": "Celine Dion", "سلین": "Celine Dion",
    "التون جان": "Elton John", "التون": "Elton John",
    "فردی مرکوری": "Freddie Mercury", "فردی": "Freddie Mercury",
    "کوئین": "Queen", "بیتلز": "The Beatles", "بیتلز": "The Beatles",
    "کولد پلی": "Coldplay", "کولدپلی": "Coldplay",
    "ایمجین دراگونز": "Imagine Dragons", "ایمجین": "Imagine Dragons",
    "مسی": "Masih", "مارون ۵": "Maroon 5", "مارون": "Maroon 5",
    "انریکه ایگلسیاس": "Enrique Iglesias", "انریکه": "Enrique Iglesias",
    "جنیفر لوپز": "Jennifer Lopez", "جنیفر": "Jennifer Lopez", "لوپز": "Jennifer Lopez",
    "پیتبول": "Pitbull", "دوا لیپا": "Dua Lipa", "دوا": "Dua Lipa", "لیپا": "Dua Lipa",
    "هری استایلز": "Harry Styles", "هری": "Harry Styles",
    "اولیویا رودریگو": "Olivia Rodrigo", "اولیویا": "Olivia Rodrigo",
    "شان مندز": "Shawn Mendes", "شان": "Shawn Mendes",
    "کمیلا کابیو": "Camila Cabello", "کمیلا": "Camila Cabello",
    "نیکی میناژ": "Nicki Minaj", "نیکی": "Nicki Minaj",
    "کاردی بی": "Cardi B", "کاردی": "Cardi B",
    "بی تی اس": "BTS", "بی‌تی‌اس": "BTS",
    "بلک پینک": "BLACKPINK", "بلک‌پینک": "BLACKPINK",
    "بی تی اس": "BTS",
    "انریکو": "Enrico", "لانا دل ری": "Lana Del Rey", "لانا": "Lana Del Rey",
    "لئونارد کوهن": "Leonard Cohen", "باب دیلن": "Bob Dylan",
    "الویس پریسلی": "Elvis Presley", "الویس": "Elvis Presley",
    "پینک فلوید": "Pink Floyd", "متالیکا": "Metallica",
    "لینکین پارک": "Linkin Park", "وان دایرکشن": "One Direction",
    "آبا": "ABBA", "بانی ام": "Boney M",
    "خولیو ایگلسیاس": "Julio Iglesias", "خولیو": "Julio Iglesias",
    "آندره بوچلی": "Andrea Bocelli", "بوچلی": "Andrea Bocelli",
    "سارا برایتمن": "Sarah Brightman", "سارا": "Sarah Brightman",
}

def clean_music_query(text):
    q = text
    # حذف علائم: ، , . ! ؟ ?
    for ch in ["،", ",", ".", "!", "؟", "?", ":", ";", '"', "'"]:
        q = q.replace(ch, " ")
    q = q.replace("آهنگ"," ").replace("موزیک"," ").replace("ترانه"," ").replace("پیدا کن"," ")
    for w,c in ALIASES.items():
        q = q.replace(w,c)
    extra_stop = ["نه","بله","آره","نه،","خوب","ببین","یعنی"]
    words = []
    for w in q.split():
        w = w.strip()
        if w in STOP_WORDS or w in extra_stop or len(w) <= 1:
            continue
        if w not in words:  # حذف تکراری: هایده هایده -> هایده
            words.append(w)
    q = " ".join(words).strip()
    if len(q.split()) > 4:
        q = " ".join(q.split()[:4])
    return q

def to_latin_query(q):
    # همه اسم‌ها رو تبدیل کن، اول اسم‌های طولانی‌تر (مثلا "شادمهر عقیلی" قبل از "شادمهر")
    out = q
    for fa in sorted(LATIN_NAMES.keys(), key=len, reverse=True):
        if fa in out:
            out = out.replace(fa, LATIN_NAMES[fa])
    return out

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
        # اول با اسم انگلیسی امتحان کن (اسپاتیفای فارسی نمی‌فهمه)
        q_try = to_latin_query(query)
        r = requests.get("https://api.spotify.com/v1/search",
            headers={"Authorization": f"Bearer {token}"},
            params={"q": q_try, "type": "track", "limit": 5, "market": "US"}, timeout=10)
        if r.status_code != 200:
            print(f"Spotify search error: {r.text}")
            return None
        items = r.json().get("tracks", {}).get("items", [])
        # اگه با انگلیسی پیدا نکرد، با فارسی هم امتحان کن
        if not items and q_try != query:
            r2 = requests.get("https://api.spotify.com/v1/search",
                headers={"Authorization": f"Bearer {token}"},
                params={"q": query, "type": "track", "limit": 5, "market": "US"}, timeout=10)
            if r2.status_code == 200:
                items = r2.json().get("tracks", {}).get("items", [])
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
        query_clean = clean_music_query(query)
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
    await update.message.reply_text("سلام شاهرخ! 🤖🧠\nحافظه فعاله!\nحالا ویس هم میفهمم! 🎤\nموزیک رو با موتور Spotify پیدا میکنم! 🎵\nکافیه بگی: آهنگ + اسم آهنگ")

async def process_text(text, update, context):
    try:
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
            else:
                await update.message.reply_text("😢 تو اسپاتیفای و آیتونز چیزی برای این پیدا نکردم.\nاسم آهنگ رو دقیق‌تر بگو، مثلا: آهنگ هایده گل سنگم")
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
                response_format="text",
                prompt="آهنگ هایده، مهستی، گوگوش، ابی، داریوش، معین، شادمهر، محسن چاوشی، تتلو، یاس، Adele, Billie Eilish, Ed Sheeran, Taylor Swift, Ariana Grande, خواننده ایرانی و خارجی، آهنگ"
            )
        text = transcription if isinstance(transcription, str) else transcription.text
        await update.message.reply_text(f"🎤 شنیدم گفتی: {text}")
        if any(k in text for k in ["آهنگ","موزیک","ترانه"]):
            _c = clean_music_query(text)
            if _c:
                await update.message.reply_text(f"🔍 فهمیدم منظورت: {_c}")
                text = "آهنگ " + _c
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

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
app.add_handler(MessageHandler(filters.VOICE, voice_handler))
app.add_handler(CallbackQueryHandler(button_click))

if __name__ == "__main__":
    try:
        asyncio.set_event_loop(asyncio.new_event_loop())
    except: pass
    app.run_polling()
