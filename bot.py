# Varianta actualizată a bot.py (doar fișier complet; modificări relevante în confirm_callback și reminders_job)
import os
import uuid
import logging
from datetime import datetime, timedelta, time as dtime
import locale
import asyncio

from dotenv import load_dotenv
from telegram import (
    Update,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
    Contact,
)
from telegram.constants import ParseMode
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
TELEGRAM_GROUP_ID = os.getenv("TELEGRAM_GROUP_ID")  # notification group/chat id
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")  # JSON content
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

# Scheduler for reminders
scheduler = AsyncIOScheduler(timezone=TIMEZONE)


def format_date_label(dt: datetime, lang: str) -> str:
    weekday = WEEKDAYS_RO[dt.weekday()] if lang == "ro" else WEEKDAYS_RU[dt.weekday()]
    return f"{weekday}, {dt.strftime('%d.%m')}"

def parse_time_string(t: str) -> datetime.time:
    return datetime.strptime(t, "%H:%M").time()

def generate_time_slots(start: str, end: str, slot_minutes=30):
    start_dt = datetime.strptime(start, "%H:%M")
    end_dt = datetime.strptime(end, "%H:%M")
    slots = []
    cur = start_dt
    while cur <= (end_dt - timedelta(minutes=slot_minutes)):
        slots.append(cur.strftime("%H:%M"))
        cur += timedelta(minutes=slot_minutes)
    return slots

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [
            InlineKeyboardButton("Română 🇷🇴", callback_data="lang:ro"),
            InlineKeyboardButton("Русский 🇷🇺", callback_data="lang:ru"),
        ]
    ]
    await update.message.reply_text(
        "Bun venit! / Добро пожаловать!\nAlege limba / Выберите язык:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return LANG

async def choose_lang_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    lang = query.data.split(":")[1]
    context.user_data["lang"] = lang
    # Welcome message and dates
    now = datetime.now()
    dates = [now + timedelta(days=i) for i in range(0, 7)]
    buttons = []
    for d in dates:
        label = format_date_label(d, "ro" if lang == "ro" else "ru")
        buttons.append([InlineKeyboardButton(label, callback_data=f"date:{d.strftime('%Y-%m-%d')}")])
    # Back / Cancel
    buttons.append([InlineKeyboardButton("❌ Anulează" if lang == "ro" else "❌ Отмена", callback_data="cancel")])
    text = "Bine ați venit la Wolf Detailing! 🚗\nAlege ziua pentru programare:" if lang == "ro" else "Добро пожаловать в Wolf Detailing! 🚗\nВыберите день для записи:"
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(buttons))
    return DATE

async def date_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data.split(":")[1]  # YYYY-MM-DD
    context.user_data["date"] = data
    lang = context.user_data.get("lang", "ro")
    # Build time slots excluding booked times
    booked = sheets.get_bookings_for_date(data)  # returns list of dicts
    booked_times = {row["Ora"] for row in booked}
    slots = generate_time_slots(WORK_START, WORK_END, slot_minutes=30)
    buttons = []
    for s in slots:
        if s in booked_times:
            # disabled look
            label = f"{s} ❌"
            buttons.append([InlineKeyboardButton(label, callback_data="disabled")])
        else:
            buttons.append([InlineKeyboardButton(s, callback_data=f"time:{s}")])
    # back and cancel
    back_label = "⬅️ Înapoi" if lang == "ro" else "⬅️ Назад"
    cancel_label = "❌ Anulează" if lang == "ro" else "❌ Отмена"
    buttons.append([InlineKeyboardButton(back_label, callback_data="back_to_lang"),
                    InlineKeyboardButton(cancel_label, callback_data="cancel")])
    await query.edit_message_text(
        (f"Alege ora pentru {data}" if lang == "ro" else f"Выберите время на {data}"),
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return TIME

async def time_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "disabled":
        return TIME
    time_str = query.data.split(":")[1]
    context.user_data["time"] = time_str
    lang = context.user_data.get("lang", "ro")
    # car type selection
    buttons = [[InlineKeyboardButton(ct, callback_data=f"car:{ct}")] for ct in CAR_TYPES]
    back_label = "⬅️ Înapoi" if lang == "ro" else "⬅️ Назад"
    buttons.append([InlineKeyboardButton(back_label, callback_data="back_to_date")])
    await query.edit_message_text(
        ("Alege tipul automobilului:" if lang == "ro" else "Выберите тип автомобиля:"),
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return CAR_TYPE

async def car_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    car = query.data.split(":")[1]
    context.user_data["car_type"] = car
    lang = context.user_data.get("lang", "ro")
    # Services multi-select keyboard
    buttons = []
    # represent selection by storing set
    context.user_data.setdefault("services", set())
    for key, price in SERVICES:
        sel = "✅ " if key in context.user_data["services"] else ""
        buttons.append([InlineKeyboardButton(f"{sel}{key} — de la {price} MDL", callback_data=f"service:{key}")])
    # Continue and back
    buttons.append([
        InlineKeyboardButton("🔁 Înapoi" if lang == "ro" else "🔁 Назад", callback_data="back_to_time"),
        InlineKeyboardButton("➡️ Continuă" if lang == "ro" else "➡️ Продолжить", callback_data="services_done"),
    ])
    await query.edit_message_text(
        ("Alege serviciile (poți selecta mai multe):" if lang == "ro" else "Выберите услуги (можно несколько):"),
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return SERVICES_STATE

async def service_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    if data == "services_done":
        # If none selected, remind
        if not context.user_data.get("services"):
            lang = context.user_data.get("lang", "ro")
            await query.answer("Selectează cel puțin un serviciu." if lang == "ro" else "Выберите хотя бы одну услугу.", show_alert=True)
            return SERVICES_STATE
        # ask for phone
        lang = context.user_data.get("lang", "ro")
        kb = [
            [KeyboardButton("📞 Trimite contactul", request_contact=True)],
        ]
        text = "Trimite numărul de telefon (poți folosi butonul sau scrie direct):" if lang == "ro" else "Отправьте номер телефона (через кнопку или напишите):"
        await query.edit_message_text(text)
        await query.message.reply_text(text, reply_markup=ReplyKeyboardMarkup(kb, one_time_keyboard=True, resize_keyboard=True))
        return PHONE
    # toggle selection
    key = data.split(":")[1]
    services: set = context.user_data.setdefault("services", set())
    if key in services:
        services.remove(key)
    else:
        services.add(key)
    # rebuild keyboard
    lang = context.user_data.get("lang", "ro")
    buttons = []
    for k, price in SERVICES:
        sel = "✅ " if k in services else ""
        buttons.append([InlineKeyboardButton(f"{sel}{k} — de la {price} MDL", callback_data=f"service:{k}")])
    buttons.append([
        InlineKeyboardButton("🔁 Înapoi" if lang == "ro" else "🔁 Назад", callback_data="back_to_time"),
        InlineKeyboardButton("➡️ Continuă" if lang == "ro" else "➡️ Продолжить", callback_data="services_done"),
    ])
    await query.edit_message_text(
        ("Alege serviciile (poți selecta mai multe):" if lang == "ro" else "Выберите услуги (можно несколько):"),
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return SERVICES_STATE

async def phone_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # accept contact or text
    lang = context.user_data.get("lang", "ro")
    contact = None
    if update.message.contact:
        contact = update.message.contact.phone_number
    else:
        contact = update.message.text.strip()
    context.user_data["phone"] = contact
    # ask for name
    text = "Introdu prenumele:" if lang == "ro" else "Введите имя (только имя):"
    await update.message.reply_text(text, reply_markup=None)
    return NAME

async def name_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = update.message.text.strip()
    context.user_data["name"] = name
    # recap
    lang = context.user_data.get("lang", "ro")
    date = context.user_data.get("date")
    time_s = context.user_data.get("time")
    car = context.user_data.get("car_type")
    services = list(context.user_data.get("services", []))
    # compute estimate
    price_map = {k: p for k, p in SERVICES}
    total = sum(price_map[s] for s in services if s in price_map)
    services_text = "\n".join([f"- {s} — de la {price_map.get(s, '?')} MDL" for s in services])
    recap = (
        (f"❗️ Recapitulare:\nZi: {date}\nOra: {time_s}\nTip: {car}\nServicii:\n{services_text}\nNume: {name}\nTelefon: {context.user_data.get('phone')}\n\nTotal estimativ: de la {total} MDL")
        if lang == "ro"
        else (f"❗️ Сводка:\nДень: {date}\nВремя: {time_s}\nТип: {car}\nУслуги:\n{services_text}\nИмя: {name}\nТелефон: {context.user_data.get('phone')}\n\nОриентировочная сумма: от {total} MDL")
    )
    buttons = [
        [
            InlineKeyboardButton("✅ Confirmă programarea" if lang == "ro" else "✅ Подтвердить запись", callback_data="confirm"),
            InlineKeyboardButton("❌ Anulează" if lang == "ro" else "❌ Отменить", callback_data="cancel"),
        ]
    ]
    await update.message.reply_text(recap, reply_markup=InlineKeyboardMarkup(buttons))
    return CONFIRM

async def confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    lang = context.user_data.get("lang", "ro")
    appointment_id = str(uuid.uuid4())
    date = context.user_data.get("date")
    time_s = context.user_data.get("time")
    car = context.user_data.get("car_type")
    services = list(context.user_data.get("services", []))
    name = context.user_data.get("name")
    phone = context.user_data.get("phone")
    # compute estimate
    price_map = {k: p for k, p in SERVICES}
    total = sum(price_map.get(s, 0) for s in services)

    # Get chat id of the user confirming (where the conversation happens)
    try:
        chat_id = query.message.chat.id
    except Exception:
        # fallback to from_user
        chat_id = query.from_user.id if query.from_user else None

    # Save to Google Sheets (include ChatID column)
    row = [
        appointment_id,
        date,
        time_s,
        car,
        "; ".join(services),
        name,
        phone,
        str(chat_id) if chat_id is not None else "",
        "Nou",
        datetime.now().isoformat(timespec="seconds"),
    ]
    sheets.append_row(row)

    # Notify business group
    group_text = (
        f"📨 New booking / Новая запись\nID: {appointment_id}\nData: {date}\nOra: {time_s}\nTip: {car}\nServicii: {', '.join(services)}\nNume: {name}\nTelefon: {phone}\nChatID: {chat_id}"
    )
    # send to group
    try:
        await context.bot.send_message(chat_id=int(TELEGRAM_GROUP_ID), text=group_text)
    except Exception as e:
        log.exception("Failed to send to group: %s", e)
    # send confirmation to user
    user_text = (f"✅ Programarea a fost confirmată!\nID: {appointment_id}\nTe așteptăm la {time_s}, {date}\nAdresă: str. Mircești 114, Chișinău 🚗")
    if lang != "ro":
        user_text = (f"✅ Запись подтверждена!\nID: {appointment_id}\nЖдём вас в {time_s}, {date}\nАдрес: str. Mircești 114, Chișinăу 🚗")
    await query.edit_message_text(user_text)
    context.user_data.clear()
    return ConversationHandler.END

async def cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # cancel flow
    query = update.callback_query
    await query.answer()
    lang = context.user_data.get("lang", "ro")
    text = "Programarea a fost anulată." if lang == "ro" else "Запись отменена."
    await query.edit_message_text(text)
    context.user_data.clear()
    return ConversationHandler.END

async def back_handlers(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    cb = query.data
    if cb == "back_to_lang":
        # go back to language selection
        await choose_lang_callback(update, context)
        return DATE
    if cb == "back_to_date":
        # re-show dates
        await choose_lang_callback(update, context)
        return DATE
    if cb == "back_to_time":
        # re-show times for selected date
        await date_chosen(update, context)
        return TIME
    # default
    return ConversationHandler.END

async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Comandă necunoscută / Неизвестная команда.")

# Reminders job
async def reminders_job(app: Application):
    log.info("Running reminders job...")
    now = datetime.now()
    # find bookings for exactly 1 hour ahead (within the same minute)
    target = now + timedelta(hours=1)
    date_str = target.strftime("%Y-%m-%d")
    time_str = target.strftime("%H:%M")
    rows = sheets.get_bookings_for_datetime(date_str, time_str)
    for r in rows:
        # Do not send if status is Anulat (Cancelled)
        status = (r.get("Status") or "").strip().lower()
        if status == "anulat":
            continue
        # Read ChatID from sheet row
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

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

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

    # Startup tasks: ensure sheet header
    sheets.ensure_header()

    # Setup scheduler
    scheduler.add_job(lambda: asyncio.create_task(reminders_job(app)), "interval", minutes=1)
    scheduler.start()

    log.info("Bot started")
    app.run_polling()

if __name__ == "__main__":
    main()