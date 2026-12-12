# ============================================================
# downloader_new.py - وصله دانلودر جدید برای ربات شاهرخ
# روش استفاده: این فایل رو کنار main.py قدیمی بذار
# و فقط این 2 تا کار رو بکن:
#  1) توی main.py قدیمی، تابع handle_media_download قدیمی (که OFF بود)
#     رو پاک کن و به جاش بنویس: from downloader_new import *
#  2) توی requirements.txt اضافه کن: yt-dlp
# هیچ قابلیت قدیمی پاک نمیشه - فقط دانلودر اضافه میشه.
# ============================================================
import os, re, glob as _glob, uuid as _uuid, asyncio, tempfile, shutil

# --- 1) تشخیص لینک مدیا - از هر سایتی + فوروارد ---
ANY_URL_RE = re.compile(r'https?://[^\s]+', re.I)
MEDIA_DOMAINS = ("youtube.com","youtu.be","instagram.com","facebook.com","fb.watch","fb.gg",
 "tiktok.com","vm.tiktok.com","twitter.com","x.com","twitch.tv","vimeo.com","dailymotion.com",
 "reddit.com","pinterest.","soundcloud.com","vk.com","ok.ru","t.me","aparat.com",
 "bilibili.com","streamable.com","rutube.ru","spotify.com","mixcloud.com","youtube-nocookie.com")
# این کلمه‌ها یعنی کاربر مدیا نمی‌خواد - مثل قبل
NON_MEDIA_KEYWORDS = ("vpn","فیلترشکن","تحلیل","qr","اسکن","scan","قیمت","ارز","دلار",
 "خبر","ویروس","virustotal","بساز","ترجمه","خلاصه","ادامه","پل تور","obfs4")

def is_media_url(text: str):
    """لینک مدیا رو از متن یا فوروارد پیدا می‌کنه. اگه نبود None برمی‌گردونه."""
    if not text: return None
    low = text.lower()
    if text.strip().startswith("/"): return None
    if any(k in low for k in NON_MEDIA_KEYWORDS): return None
    m = ANY_URL_RE.search(text)
    if not m: return None
    url = m.group(0).strip().rstrip(".,)]}")
    host = url.lower()
    # 1) دامنه شبکه اجتماعی / ویدیویی باشه -> حتما مدیاست
    if any(d in host for d in MEDIA_DOMAINS): return url
    # 2) کل پیام فقط یه لینک باشه (فوروارد شده یا کپی شده) -> امتحانش کن
    stripped = text.strip()
    if stripped == url or len(stripped.split()) == 1: return url
    return None

# --- 2) کیبورد کیفیت - دقیقا مثل عکس ---
# 360p=پایین‌ترین - 2160p=4K=بالاترین + MP3 320
def media_keyboard():
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎬 360p - کم حجم", callback_data="dl_360")],
        [InlineKeyboardButton("🎬 480p", callback_data="dl_480")],
        [InlineKeyboardButton("🎬 720p HD", callback_data="dl_720")],
        [InlineKeyboardButton("🎬 1080p Full HD", callback_data="dl_1080")],
        [InlineKeyboardButton("🎬 1440p 2K", callback_data="dl_1440")],
        [InlineKeyboardButton("🎬 2160p 4K 👑", callback_data="dl_2160")],
        [InlineKeyboardButton("🎵 MP3 320kbps - فقط صدا", callback_data="dl_mp3")],
    ])

QUALITY_LABEL = {
    "dl_360": "🎬 360p", "dl_480": "🎬 480p", "dl_720": "🎬 720p HD",
    "dl_1080": "🎬 1080p Full HD", "dl_1440": "🎬 1440p 2K",
    "dl_2160": "🎬 2160p 4K", "dl_mp3": "🎵 MP3 320kbps",
}
QUALITY_HEIGHT = {"dl_360": "360", "dl_480": "480", "dl_720": "720",
                  "dl_1080": "1080", "dl_1440": "1440", "dl_2160": "2160"}

# --- 3) کوکی (مثل قبل، ولی روشن) ---
def _get_cookiefile():
    try:
        if os.getenv("YT_COOKIES") and len(os.getenv("YT_COOKIES")) > 100:
            p = "/tmp/cookies.txt"
            open(p, "w", encoding="utf-8").write(os.getenv("YT_COOKIES"))
            return p
        for cand in ("cookies.txt", "./cookies.txt", "/tmp/cookies.txt",
                     "www.youtube.com_cookies.txt", "./www.youtube.com_cookies.txt"):
            if os.path.exists(cand) and os.path.getsize(cand) > 100:
                try:
                    t = open(cand, encoding="utf-8", errors="ignore").read()
                    if "SID" in t or "youtube" in t.lower():
                        return cand
                except:
                    return cand
    except Exception as e:
        print(f"cookie check failed: {e}")
    return None

# --- 4) دانلود اصلی با yt-dlp ---
def _run_ytdlp(url: str, mode: str, outdir: str):
    import yt_dlp
    uid = _uuid.uuid4().hex[:8]
    base = os.path.join(outdir, uid)
    is_yt = "youtube.com" in url or "youtu.be" in url
    has_cookie = _get_cookiefile() is not None
    print(f"yt-dlp: mode={mode} has_cookie={has_cookie} url={url[:80]}")

    if is_yt:
        if has_cookie:
            attempts = [{"player_client": ["web"]},
                        {"player_client": ["web", "android", "ios"]},
                        {"player_client": ["android"], "player_skip": ["webpage", "configs"]},
                        {"player_client": ["ios"], "player_skip": ["webpage", "configs"]}]
        else:
            attempts = [{"player_client": ["android"], "player_skip": ["webpage", "configs"]},
                        {"player_client": ["ios"], "player_skip": ["webpage", "configs"]},
                        {"player_client": ["web", "android", "ios"]},
                        {"player_client": ["android_music"], "player_skip": ["webpage"]}]
    else:
        attempts = [{}]

    last_err = None
    for ai, ext_args in enumerate(attempts):
        try:
            if mode == "dl_mp3":
                opts = {"format": "bestaudio/best", "outtmpl": base + ".%(ext)s",
                        "postprocessors": [{"key": "FFmpegExtractAudio",
                                            "preferredcodec": "mp3", "preferredquality": "320"}],
                        "quiet": True, "no_warnings": True, "noplaylist": True,
                        "max_filesize": 500*1024*1024,
                        "http_headers": {"User-Agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"},
                        "extractor_args": {"youtube": ext_args} if is_yt else {}}
            else:
                h = QUALITY_HEIGHT[mode]
                # بهترین ویدیو تا همون کیفیت + بهترین صدا - اگه اون کیفیت نبود، پایین‌تر رو می‌گیره
                opts = {"format": f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<={h}]+bestaudio/best[height<={h}]/best",
                        "outtmpl": base + ".%(ext)s", "merge_output_format": "mp4",
                        "quiet": True, "no_warnings": True, "noplaylist": True,
                        "max_filesize": 500*1024*1024,
                        "http_headers": {"User-Agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"},
                        "extractor_args": {"youtube": ext_args} if is_yt else {}}
            cf = _get_cookiefile()
            if cf: opts["cookiefile"] = cf
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = (info or {}).get("title", "media") or "media"
            cands = _glob.glob(base + ".*")
            if not cands: raise RuntimeError("فایل دانلود نشد!")
            cands.sort(key=lambda x: (x.endswith(".mp3"), os.path.getsize(x)), reverse=True)
            return cands[0], title
        except Exception as e:
            last_err = e
            print(f"yt-dlp attempt {ai+1}/{len(attempts)} failed: {e}")
            for f in _glob.glob(base + ".*"):
                try: os.remove(f)
                except: pass
            if ai < len(attempts)-1: continue
            raise last_err
    raise last_err or RuntimeError("دانلود نشد!")

# --- 5) هندلر دکمه‌ها - اینو توی button_click صدا بزن ---
async def handle_media_download(update, context, mode: str):
    q = update.callback_query
    url = context.user_data.get("last_media_url")
    if not url:
        await q.edit_message_text("❌ لینک پیدا نشد! دوباره لینک رو بفرست."); return
    label = QUALITY_LABEL.get(mode, mode)
    try: await q.edit_message_text(f"⏳ دارم دانلود می‌کنم... {label}\n🔗 {url}\n\n(ممکنه ۳۰ ثانیه تا ۲ دقیقه طول بکشه، صبر کن!)")
    except: pass
    tmpdir = tempfile.mkdtemp(prefix="media_")
    try:
        loop = asyncio.get_running_loop()
        fpath, title = await loop.run_in_executor(None, _run_ytdlp, url, mode, tmpdir)
        size = os.path.getsize(fpath)
        size_mb = size / 1024 / 1024
        safe_title = re.sub(r'[^\w\s\-\.]', '', title)[:80] or "media"
        if size_mb > 49.5:
            await q.message.reply_text(
                f"⚠ فایل خیلی بزرگه: {size_mb:.1f} مگ!\nتلگرام بیشتر از ۵۰ مگ نمی‌فرسته!\n\n"
                f"💡 راه‌حل:\n• برای ویدیوهای طولانی، MP3 320 رو بزن (خیلی کوچیک‌تره!)\n"
                f"• یا یه کیفیت پایین‌تر رو امتحان کن، مثلا 720p به جای 2160p!\n\n🏷 {safe_title}")
            return
        cap = f"✅ آماده‌ست استاد!\n\n🏷 {safe_title}\n{label} | 📦 {size_mb:.1f} مگ\n\n👀 برای تماشا: روی Play بزن!\n⬇ برای دانلود: روی ۳ نقطه → Save بزن!"
        with open(fpath, "rb") as f:
            if mode == "dl_mp3":
                await q.message.reply_audio(audio=f, caption=cap, title=safe_title, performer="Shahrokh Bot")
            else:
                await q.message.reply_video(video=f, caption=cap, supports_streaming=True)
        # برگردوندن کیبورد اصلی ربات (اگه get_keyboard توی main.py هست)
        try:
            from main import get_keyboard
            await q.message.reply_text("✅ فرستادم! هم می‌تونی تماشا / گوش کنی، هم دانلود کنی! 🎉", reply_markup=get_keyboard())
        except Exception:
            await q.message.reply_text("✅ فرستادم! هم می‌تونی تماشا / گوش کنی، هم دانلود کنی! 🎉")
    except Exception as e:
        err = str(e)
        if "Private" in err or "Login required" in err or "login" in err.lower():
            msg = "❌ این پست خصوصیه یا نیاز به لاگین داره!\nپیج‌های عمومی رو بفرست، اونا اوکی‌ان!"
        elif "Sign in to confirm" in err or "not a bot" in err or "cookies" in err.lower():
            msg = ("❌ یوتیوب IP رندر رو بلاک کرده!\n\n💡 راه قطعی: فایل cookies.txt یوتیوب رو بذار توی گیت‌هاب!\n"
                   "(با افزونه Get cookies.txt Locally خروجی بگیر، بذار کنار main.py)")
        elif "Video unavailable" in err or "removed" in err.lower():
            msg = "❌ این ویدیو پاک شده یا در دسترس نیست!"
        elif "ffmpeg" in err.lower() or "ffprobe" in err.lower():
            msg = "❌ تبدیل MP3 نیاز به ffmpeg داره! دوباره 1080 رو امتحان کن!"
        elif "Unsupported URL" in err or "No video" in err or "Unable to extract" in err:
            msg = "❌ این لینک ویدیو / صدا نداشت!\n💡 لینک ویدیو (یوتیوب، اینستا، فیسبوک، تیک‌تاک، آپارات، توییتر، توییچ، ویمو و ...) رو بفرست!"
        else:
            msg = f"❌ دانلود نشد!\nخطا: {err[:400]}\n\n💡 دوباره امتحان کن، یا یه لینک دیگه بفرست!"
        try: await q.message.reply_text(msg)
        except: await q.edit_message_text(msg)
    finally:
        try: shutil.rmtree(tmpdir, ignore_errors=True)
        except: pass

# --- 6) تکه کدی که باید توی chat() قدیمی بذاری (بالای process_text) ---
# _txt = (update.message.text or "") + " " + (update.message.caption or "")
# _media = is_media_url(_txt)
# if _media:
#     context.user_data["last_media_url"] = _media
#     await update.message.reply_text(
#         f"🔗 لینک رو گرفتم!\\n\\n{_media}\\n\\nچی می‌خوای استاد؟ 👇",
#         reply_markup=media_keyboard())
#     return
#
# و توی button_click():
# if q.data in ("dl_360","dl_480","dl_720","dl_1080","dl_1440","dl_2160","dl_mp3"):
#     await handle_media_download(update, context, q.data); return
