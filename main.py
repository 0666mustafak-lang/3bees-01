import asyncio
import random
import string
import re
import os
from telethon import TelegramClient, events, Button
from telethon.errors import SessionPasswordNeededError

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["BOT_TOKEN"]

bot = TelegramClient("bot", API_ID, API_HASH).start(bot_token=BOT_TOKEN)
state = {}

def rnd_name():
    return ''.join(random.choices(string.ascii_letters + string.digits, k=10)) + ".mp4"

def clean_caption(txt):
    return re.sub(r'@\w+|https?://\S+', '', txt or '')

# ===== START BOT =====
@bot.on(events.NewMessage(pattern="/start"))
async def start(event):
    uid = event.sender_id
    state[uid] = {
        "step": "phone",
        "phone": None,
        "phone_code_hash": None,
        "tmp": None,
        "client": None,
        "mode": None,
        "send_mode": None,
        "link": None,
        "delay": 0,
        "batch": 0,
        "limit": None,
        "order": "start",  # start = البداية → النهاية, end = النهاية → البداية
        "running": False,
        "sent": 0,
        "total": 0,
        "status": None
    }
    await event.respond("📱 أرسل رقم الهاتف مع المفتاح الدولي")

# ===== FLOW =====
@bot.on(events.NewMessage)
async def flow(event):
    uid = event.sender_id
    if uid not in state:
        return
    s = state[uid]
    txt = (event.text or "").strip()

    # --- رقم الهاتف ---
    if s["step"] == "phone":
        s["phone"] = txt
        c = TelegramClient(f"s_{uid}", API_ID, API_HASH)
        await c.connect()
        sent = await c.send_code_request(txt)
        s["phone_code_hash"] = sent.phone_code_hash
        s["tmp"] = c
        s["step"] = "code"
        await event.respond("🔑 أرسل كود التحقق")
        return

    # --- كود التحقق ---
    if s["step"] == "code":
        try:
            await s["tmp"].sign_in(
                phone=s["phone"],
                code=txt,
                phone_code_hash=s["phone_code_hash"]
            )
        except SessionPasswordNeededError:
            s["step"] = "2fa"
            await event.respond("🔐 أرسل رمز 2FA")
            return
        s["client"] = s["tmp"]
        s["step"] = "mode"
        await choose_mode(event)
        return

    # --- 2FA ---
    if s["step"] == "2fa":
        await s["tmp"].sign_in(password=txt)
        s["client"] = s["tmp"]
        s["step"] = "mode"
        await choose_mode(event)
        return

    # --- حدّد عدد المقاطع (للنقل) ---
    if s["step"] == "limit" and s["mode"] == "transfer":
        s["limit"] = int(txt)
        s["step"] = "link"
        await event.respond("🔗 أرسل رابط الكروب أو القناة")
        return

    # --- الرابط ---
    if s["step"] == "link":
        s["link"] = txt
        s["running"] = True
        s["sent"] = 0
        s["status"] = await event.respond(
            "🚀 بدء العملية...",
            buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
        )
        asyncio.create_task(run(s))
        return

# ===== CHOOSE MODE =====
async def choose_mode(event):
    await event.respond(
        "اختر العملية:",
        buttons=[
            [Button.inline("📤 نقل للكروبات أو القنوات", b"transfer")],
            [Button.inline("🕵️‍♂️ سرقة للرسائل المحفوظة", b"steal")]
        ]
    )

# ===== CHOOSE SEND MODE (سرقة فقط) =====
async def choose_send_mode(event):
    await event.answer()
    await event.respond(
        "🕵️‍♂️ اختر طريقة السرقة:",
        buttons=[
            [Button.inline("⚡ إرسال دفعة", b"fast")],
            [Button.inline("🛡️ إرسال آمن", b"safe")],
            [Button.inline("📦 تجميع 100 ثم إرسال", b"batch")],
            [Button.inline("📦 تجميع كل المقاطع ثم إرسال", b"all")],
            [Button.inline("🔢 تحديد عدد المقاطع", b"limit")]
        ]
    )

# ===== CALLBACK QUERY =====
@bot.on(events.CallbackQuery)
async def cb(event):
    await event.answer()
    uid = event.sender_id
    s = state.get(uid)
    if not s:
        return

    # --- زر إيقاف ---
    if event.data == b"stop":
        s["running"] = False
        await event.respond("⏹️ تم إيقاف العملية فورًا")
        return

    # --- النقل ---
    if event.data == b"transfer":
        s["mode"] = "transfer"
        s["step"] = "transfer_options"
        await event.respond(
            "اختر طريقة الإرسال:",
            buttons=[
                [Button.inline("🔢 تحديد عدد المقاطع", b"limit")],
                [Button.inline("⬆️ من البداية → للنهاية", b"order_start")],
                [Button.inline("⬇️ من النهاية → للبداية", b"order_end")]
            ]
        )
        return

    if s["mode"] == "transfer":
        if event.data == b"order_start":
            s["order"] = "start"
            await event.respond("⬆️ الإرسال من البداية إلى النهاية")
            return
        if event.data == b"order_end":
            s["order"] = "end"
            await event.respond("⬇️ الإرسال من النهاية إلى البداية")
            return
        if event.data == b"limit":
            s["step"] = "limit"
            await event.respond("🔢 أرسل عدد المقاطع للإرسال")
            return

    # --- السرقة ---
    if event.data == b"steal":
        s["mode"] = "steal"
        s["step"] = "send_mode"
        await choose_send_mode(event)
        return

    # خيارات السرقة
    if s["mode"] == "steal":
        if event.data == b"fast":
            s["send_mode"] = "fast"
            s["delay"] = 0
            s["step"] = "link"
            await event.respond("⚡ إرسال دفعة\n🔗 أرسل الرابط")
            return
        if event.data == b"safe":
            s["send_mode"] = "safe"
            s["delay"] = 1
            s["step"] = "link"
            await event.respond("🛡️ إرسال آمن\n🔗 أرسل الرابط")
            return
        if event.data == b"batch":
            s["send_mode"] = "batch"
            s["batch"] = 100
            s["delay"] = 2
            s["step"] = "link"
            await event.respond("📦 تجميع 100 ثم إرسال\n🔗 أرسل الرابط")
            return
        if event.data == b"all":
            s["send_mode"] = "all"
            s["delay"] = 0
            s["step"] = "link"
            await event.respond("📦 تجميع كل المقاطع ثم إرسال\n🔗 أرسل الرابط")
            return
        if event.data == b"limit":
            s["send_mode"] = "limit"
            s["step"] = "limit"
            await event.respond("🔢 أرسل عدد المقاطع")
            return

# ===== RUN TASK =====
async def run(s):
    c = s["client"]

    # --- السرقة ---
    if s["mode"] == "steal":
        src = await c.get_entity(s["link"])
        dst = await c.get_entity("me")

        # --- تجميع كل المقاطع ثم إرسال لحظي ---
        if s["send_mode"] == "all":
            videos = []
            async for m in c.iter_messages(src):
                if not s["running"]:
                    return
                if m.video:
                    videos.append(m)
            s["total"] = len(videos)
            await s["status"].edit(
                f"📦 تم تجميع {s['total']} مقطع\n🚀 إرسال لحظي بدون تأخير",
                buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
            )
            # إرسال ألبومات 10
            for i in range(0, len(videos), 10):
                if not s["running"]:
                    break
                chunk = videos[i:i+10]
                await c.send_file(dst, [m.video for m in chunk])
                s["sent"] += len(chunk)
                await s["status"].edit(
                    f"📊 التقدم\n🎞️ {s['sent']} / {s['total']}",
                    buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
                )
            return

        # --- باقي أوضاع السرقة (fast, safe, batch) ---
        sent_batch = 0
        async for m in c.iter_messages(src):
            if not s["running"]:
                break
            if not m.video:
                continue
            await c.send_file(dst, m.video, caption=clean_caption(m.text), file_name=rnd_name())
            s["sent"] += 1
            sent_batch += 1
            await s["status"].edit(
                f"📊 التقدم\n🎞️ {s['sent']}",
                buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
            )
            if s["send_mode"] == "batch" and sent_batch >= s["batch"]:
                sent_batch = 0
                if s["delay"] > 0:
                    await asyncio.sleep(s["delay"])
            elif s["delay"] > 0:
                await asyncio.sleep(s["delay"])

    # --- النقل ---
    else:
        src = await c.get_entity("me")
        dst = await c.get_entity(s["link"])
        msgs = await c.get_messages(src, limit=s["limit"])
        if s["order"] == "end":
            msgs = reversed(msgs)
        for m in msgs:
            if not s["running"]:
                break
            if not m.video:
                continue
            await c.send_file(dst, m.video, caption=clean_caption(m.text), file_name=rnd_name())
            s["sent"] += 1
            await s["status"].edit(
                f"📊 التقدم\n🎞️ {s['sent']} / {len(msgs)}",
                buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
            )

bot.run_until_disconnected()
