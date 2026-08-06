import os
import uuid
import logging
from datetime import datetime, timedelta, time as dtime
import asyncio

from dotenv import load_dotenv
from telegram import (
    Update,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
)
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from sheets import SheetsClient

# Load env
load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_GROUP_ID = os.getenv("TELEGRAM_GROUP_ID")
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
SHEET_ID = os.getenv("SHEET_ID")
TIMEZONE = os.getenv("TIMEZONE", "Europe/Chisinau")
WORK_START = os.getenv("WORK_START", "09:00")
WORK_END = os.getenv("WORK_END", "20:00")

if not TELEGRAM_TOKEN or not GOOGLE_SERVICE_ACCOUNT_JSON or not SHEET_ID or not TELEGRAM_GROUP_ID:
    raise RuntimeError("One of required env vars is missing. Check .env.example")

# Logging
logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

# Services and prices (placeholders)
SERVICES = [
    ("Polisare", 800),
    ("Curățare chimică exterior", 500),
    ("Curățare chimică interior", 600),
    ("Lustruire", 400),
    ("Izolare fonică", 1500),
    ("Protecție PPF", 3000),
    ("Antichrome", 700),
]

CAR_TYPES = ["Hatchback", "Sedan", "Crossover", "SUV", "Minivan", "ATV-Motocicletă"]

# Conversation states
(
    LANG,
    DATE,
    TIME,
    CAR_TYPE,
    SERVICES_STATE,
    PHONE,
    NAME,
    CONFIRM,
) = range(8)

# Helpers for localization
WEEKDAYS_RO = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]
WEEKDAYS_RU = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

# Initialize sheets client
sheets = SheetsClient(GOOGLE_SERVICE_ACCOUNT_JSON, SHEET_ID)

# Scheduler for reminders (will be started after app event loop is up)
scheduler = AsyncIOScheduler(timezone=TIMEZONE)


def format_date_label(dt: datetime, lang: str) -> str:
    weekday = WEEKDAYS_RO[dt.weekday()] if lang == "ro" else WEEKDAYS_RU[dt.weekday()]
    return f"{weekday}, {dt.strftime('%d.%m')}"

def generate_time_slots(start: str, end: str, slot_minutes=30):
    start_dt = datetime.strptime(start, "%H:%M")
    end_dt = datetime.strptime(end, "%H:%M")
    slots = []
    cur = start_dt
    while cur <= (end_dt - timedelta(minutes=slot_minutes)):
        slots.append(cur.strftime("%H:%M"))
        cur += timedelta(minutes=slot_minutes)
    return slots

# (rest of handlers unchanged — omitted here for brevity in this snippet)
# ... include start, choose_lang_callback, date_chosen, time_chosen, car_chosen,
# service_toggle, phone_received, name_received, confirm_callback, cancel_callback,
# back_handlers, unknown, reminders_job as in previous version ...

async def reminders_job(app: Application):
    log.info("Running reminders job...")
    now = datetime.now()
    target = now + timedelta(hours=1)
    date_str = target.strftime("%Y-%m-%d")
    time_str = target.strftime("%H:%M")
    rows = sheets.get_bookings_for_datetime(date_str, time_str)
    for r in rows:
        status = (r.get("Status") or "").strip().lower()
        if status == "anulat":
            continue
        chat_id_val = r.get("ChatID") or r.get("Chat Id") or r.get("ChatID".strip())
        if not chat_id_val:
            log.info("No ChatID in sheet for appointment %s — can't send reminder", r.get("ID Programare"))
            continue
        try:
            chat_id = int(chat_id_val)
        except Exception:
            log.exception("Invalid ChatID value for appointment %s: %s", r.get("ID Programare"), chat_id_val)
            continue
        try:
            msg = f"🔔 Reminder: Ai programare la {r['Ora']} pe {r['Data']}\nAdresă: str. Mircești 114, Chișinău\nVă așteptăm! 🚗\nhttps://www.google.com/maps/search/?api=1&query=str.+Mircești+114+Chisinau"
            await app.bot.send_message(chat_id=int(chat_id), text=msg)
            log.info("Sent reminder for %s to chat %s", r["ID Programare"], chat_id)
        except Exception:
            log.exception("Failed sending reminder to %s", chat_id)

# New startup callback that registers the job and starts the scheduler
async def on_startup(app: Application):
    log.info("on_startup: registering scheduler job and starting scheduler")
    # schedule the reminders_job to run every minute — wrap call so it runs in the running loop
    scheduler.add_job(lambda: asyncio.create_task(reminders_job(app)), "interval", minutes=1, id="reminders_job", replace_existing=True)
    scheduler.start()
    log.info("Scheduler started")

def main():
    # Ensure sheet header before starting the bot
    sheets.ensure_header()

    # Build application and register post_init startup callback so scheduler starts after event loop exists
    app = Application.builder().token(TELEGRAM_TOKEN).post_init(on_startup).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            LANG: [CallbackQueryHandler(choose_lang_callback, pattern=r"^lang:")],
            DATE: [
                CallbackQueryHandler(date_chosen, pattern=r"^date:"),
                CallbackQueryHandler(cancel_callback, pattern=r"^cancel$"),
            ],
            TIME: [
                CallbackQueryHandler(time_chosen, pattern=r"^time:"),
                CallbackQueryHandler(back_handlers, pattern=r"^back_to_"),
                CallbackQueryHandler(cancel_callback, pattern=r"^cancel$"),
            ],
            CAR_TYPE: [
                CallbackQueryHandler(car_chosen, pattern=r"^car:"),
                CallbackQueryHandler(back_handlers, pattern=r"^back_to_"),
            ],
            SERVICES_STATE: [
                CallbackQueryHandler(service_toggle, pattern=r"^service:"),
                CallbackQueryHandler(service_toggle, pattern=r"^services_done$"),
                CallbackQueryHandler(back_handlers, pattern=r"^back_to_"),
            ],
            PHONE: [
                MessageHandler(filters.CONTACT | filters.TEXT & ~filters.COMMAND, phone_received)
            ],
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, name_received)],
            CONFIRM: [
                CallbackQueryHandler(confirm_callback, pattern=r"^confirm$"),
                CallbackQueryHandler(cancel_callback, pattern=r"^cancel$"),
            ],
        },
        fallbacks=[CommandHandler("start", start)],
        allow_reentry=True,
    )

    app.add_handler(conv)
    app.add_handler(MessageHandler(filters.COMMAND, unknown))

    log.info("Bot started")
    app.run_polling()

if __name__ == "__main__":
    main()