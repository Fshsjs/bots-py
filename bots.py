import asyncio
import os
import json
import logging
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "9028597903:AAEI2YjAG283FVqB1loe8zmuLY0-GF6xWNc")
ADMINS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "8338127649,7623342993").split(",") if x.strip().isdigit()}
CARD = "2200701225750055"

DATA_DIR = os.getenv("DATA_DIR", "/data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_FILE = os.path.join(DATA_DIR, "db.json")
CFG_DIR = os.path.join(DATA_DIR, "cfgs")
os.makedirs(CFG_DIR, exist_ok=True)

logging.basicConfig(level=logging.INFO)
router = Router()

bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())
dp.include_router(router)


# ---------- DB ----------
def load_db():
    if not os.path.exists(DB_FILE):
        data = {"users": {}, "cfgs": [], "next_cfg_id": 1, "orders": [], "next_order_id": 1, "tickets": [], "next_ticket_id": 1}
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return data
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_user(uid: int, username: str = None):
    db = load_db()
    key = str(uid)
    if key not in db["users"]:
        db["users"][key] = {
            "id": uid,
            "username": username or "",
            "balance": 0,
            "reg_date": datetime.now().strftime("%d.%m.%Y %H:%M"),
            "blocked": False,
            "block_until": None,
            "block_reason": None,
        }
        save_db(db)
    else:
        if username and db["users"][key].get("username") != username:
            db["users"][key]["username"] = username
            save_db(db)
    return db["users"][key]


def is_blocked(uid: int):
    db = load_db()
    u = db["users"].get(str(uid))
    if not u or not u.get("blocked"):
        return False, None, None
    until = u.get("block_until")
    if until:
        try:
            dt = datetime.strptime(until, "%d.%m.%Y %H:%M")
            if datetime.now() >= dt:
                u["blocked"] = False
                u["block_until"] = None
                u["block_reason"] = None
                save_db(db)
                return False, None, None
        except:
            pass
    return True, u.get("block_until"), u.get("block_reason")


def find_user_by_username(username: str):
    db = load_db()
    username = username.lstrip("@").lower()
    for uid, u in db["users"].items():
        if u.get("username", "").lower() == username:
            return uid, u
    return None, None


def add_balance(uid: int, amount: int):
    db = load_db()
    key = str(uid)
    if key not in db["users"]:
        db["users"][key] = {
            "id": uid,
            "username": "",
            "balance": 0,
            "reg_date": datetime.now().strftime("%d.%m.%Y %H:%M"),
            "blocked": False,
            "block_until": None,
            "block_reason": None,
        }
    db["users"][key]["balance"] += amount
    save_db(db)
    return True


# ---------- KB ----------
def main_menu_kb(user_id: int = None):
    rows = [
        [KeyboardButton(text="🛒 Покупка кфг")],
        [KeyboardButton(text="👤 Профиль"), KeyboardButton(text="💰 Пополнить баланс")],
        [KeyboardButton(text="📦 Мои заказы"), KeyboardButton(text="🆘 Тех поддержка")],
    ]
    if user_id in ADMINS:
        rows.append([KeyboardButton(text="🛠 Админ панель")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def admin_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📤 Выложить кфг"), KeyboardButton(text="🗑 Удалить кфг")],
            [KeyboardButton(text="📊 Статистика"), KeyboardButton(text="💰 Заявки на пополнение")],
            [KeyboardButton(text="🆘 Обращения"), KeyboardButton(text="💸 Выдать Negas Coin")],
            [KeyboardButton(text="🧹 Обнулить баланс"), KeyboardButton(text="🚫 Блокировка/Разблокировка")],
            [KeyboardButton(text="⬅️ Выйти из админ панели")],
        ],
        resize_keyboard=True
    )


def admin_add_preview_kb():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🚫 Без превью")]],
        resize_keyboard=True
    )


def sections_kb(cfgs):
    kb = []
    for c in cfgs:
        kb.append([InlineKeyboardButton(text=f"{c['name']} — {c['price']} NC", callback_data=f"cfg:{c['id']}")])
    return InlineKeyboardMarkup(inline_keyboard=kb) if kb else InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Пусто", callback_data="empty")]]
    )


def delete_cfg_kb(cfgs):
    kb = []
    for c in cfgs:
        kb.append([InlineKeyboardButton(text=f"🗑 {c['name']} — {c['price']} NC", callback_data=f"delcfg:{c['id']}")])
    return InlineKeyboardMarkup(inline_keyboard=kb) if kb else InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Пусто", callback_data="empty")]]
    )


# ---------- States ----------
class TopUp(StatesGroup):
    waiting_receipt = State()


class Ticket(StatesGroup):
    waiting_text = State()


class AdminAdd(StatesGroup):
    waiting_file = State()
    waiting_name = State()
    waiting_section = State()
    waiting_price = State()
    waiting_preview = State()


class AdminGive(StatesGroup):
    waiting_username = State()
    waiting_amount = State()


class AdminBlock(StatesGroup):
    choosing_action = State()
    waiting_username = State()
    waiting_reason = State()
    waiting_days = State()


class AdminReset(StatesGroup):
    waiting_username = State()


class AdminApprove(StatesGroup):
    waiting_amount = State()


# ---------- Helpers ----------
async def check_block_msg(message: Message):
    b, until, reason = is_blocked(message.from_user.id)
    if b:
        await message.answer(f"🚫 Вы заблокированы.\nПричина: {reason or 'не указана'}\nДата разблокировки: {until or 'навсегда'}")
        return True
    return False


async def check_block_cb(cb: CallbackQuery):
    b, until, reason = is_blocked(cb.from_user.id)
    if b:
        await cb.answer("Вы заблокированы", show_alert=True)
        return True
    return False


# ---------- User ----------
@router.message(CommandStart())
async def start(message: Message):
    if await check_block_msg(message):
        return
    get_user(message.from_user.id, message.from_user.username)
    await message.answer(
        f"👋 Добро пожаловать в <b>Negas Coin</b>, {message.from_user.first_name}!\n\n"
        f"Здесь ты можешь купить конфиги и пополнить баланс.",
        reply_markup=main_menu_kb(message.from_user.id)
    )


@router.message(F.text == "👤 Профиль")
async def profile(message: Message):
    if await check_block_msg(message):
        return
    u = get_user(message.from_user.id, message.from_user.username)
    await message.answer(
        f"👤 <b>Профиль</b>\n\n"
        f"🆔 ID: <code>{u['id']}</code>\n"
        f"🔗 Юзернейм: @{u.get('username') or 'нет'}\n"
        f"💰 Баланс: <b>{u['balance']} Negas Coin</b>\n"
        f"📅 Дата регистрации: {u['reg_date']}"
    )


@router.message(F.text == "💰 Пополнить баланс")
async def topup(message: Message, state: FSMContext):
    if await check_block_msg(message):
        return
    await message.answer(
        f"💳 <b>Пополнение баланса</b>\n\n"
        f"Переведите на карту:\n<code>{CARD}</code>\n\n"
        f"Курс: <b>10₽ = 10 Negas Coin</b>\n"
        f"Минимальная сумма — 10₽.\n\n"
        f"После перевода отправьте скриншот чека в этот чат."
    )
    await state.set_state(TopUp.waiting_receipt)


@router.message(TopUp.waiting_receipt, F.photo | F.document | F.text)
async def topup_receipt(message: Message, state: FSMContext):
    get_user(message.from_user.id, message.from_user.username)
    db = load_db()
    ticket_id = db["next_ticket_id"]
    db["next_ticket_id"] += 1
    db["tickets"].append({
        "id": ticket_id,
        "type": "topup",
        "user_id": message.from_user.id,
        "username": message.from_user.username or "",
        "text": "Запрос на пополнение баланса",
        "status": "pending",
        "created": datetime.now().strftime("%d.%m.%Y %H:%M"),
    })
    save_db(db)

    for adm in ADMINS:
        try:
            await bot.send_message(adm, f"💰 <b>Новая заявка #{ticket_id}</b>\nОт: @{message.from_user.username or message.from_user.id}")
            await message.forward(adm)
        except Exception as e:
            logging.warning(f"Не смог переслать админу {adm}: {e}")

    await message.answer("⏳ Ожидайте одобрения от администратора.", reply_markup=main_menu_kb(message.from_user.id))
    await state.clear()


# ---------- Purchase ----------
@router.message(F.text == "🛒 Покупка кфг")
async def purchase(message: Message):
    if await check_block_msg(message):
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🖤 Кфг на нуар", callback_data="section:noir")],
        [InlineKeyboardButton(text="💀 Кфг на зенин", callback_data="section:zenin")],
    ])
    await message.answer("Выберите раздел:", reply_markup=kb)


@router.callback_query(F.data.startswith("section:"))
async def show_section(cb: CallbackQuery):
    if await check_block_cb(cb):
        return
    await cb.answer()
    section = cb.data.split(":")[1]
    db = load_db()
    cfgs = [c for c in db["cfgs"] if c["section"] == section]
    title = "🖤 Нуар кфг" if section == "noir" else "💀 Зенин кфг"
    if not cfgs:
        await cb.message.edit_text(f"{title}\n\nПока пусто.")
        return
    await cb.message.edit_text(f"{title}\nВыберите кфг:", reply_markup=sections_kb(cfgs))


@router.callback_query(F.data.startswith("cfg:"))
async def view_cfg(cb: CallbackQuery):
    if await check_block_cb(cb):
        return
    await cb.answer()
    cfg_id = int(cb.data.split(":")[1])
    db = load_db()
    cfg = next((c for c in db["cfgs"] if c["id"] == cfg_id), None)
    if not cfg:
        await cb.message.answer("❌ Кфг не найден.")
        return

    text = f"📄 <b>{cfg['name']}</b>\n💰 Цена: <b>{cfg['price']} Negas Coin</b>"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Купить", callback_data=f"buy:{cfg_id}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"section:{cfg['section']}")]
    ])

    preview_type = cfg.get("preview_type")
    preview_id = cfg.get("preview_id")
    if preview_type == "photo" and preview_id:
        await bot.send_photo(cb.from_user.id, preview_id, caption=text, reply_markup=kb)
        await cb.message.delete()
    elif preview_type == "video" and preview_id:
        await bot.send_video(cb.from_user.id, preview_id, caption=text, reply_markup=kb)
        await cb.message.delete()
    else:
        await cb.message.edit_text(text, reply_markup=kb)


@router.callback_query(F.data.startswith("buy:"))
async def buy_cfg(cb: CallbackQuery):
    logging.info(f"BUY callback from {cb.from_user.id}, data={cb.data}")
    try:
        await cb.answer("Обрабатываю...")
    except Exception as e:
        logging.error(f"answer error: {e}")

    if await check_block_cb(cb):
        return

    try:
        cfg_id = int(cb.data.split(":")[1])
    except Exception as e:
        logging.error(f"bad cfg_id: {e}")
        await cb.message.answer("❌ Ошибка ID кфг.")
        return

    db = load_db()
    cfg = next((c for c in db["cfgs"] if c["id"] == cfg_id), None)
    if not cfg:
        logging.error(f"cfg {cfg_id} not found in db")
        await cb.message.answer("❌ Кфг не найден.")
        return

    logging.info(f"cfg found: {cfg['name']}, file={cfg['file']}")

    u = get_user(cb.from_user.id, cb.from_user.username)
    if u["balance"] < cfg["price"]:
        await cb.message.answer(f"❌ Недостаточно средств. Нужно: {cfg['price']} NC")
        return

    file_path = cfg.get("file")
    if not file_path or not os.path.exists(file_path):
        logging.error(f"file missing: {file_path}")
        await cb.message.answer("⚠️ Файл кфг недоступен. Напишите администратору.")
        return

    db = load_db()
    db["users"][str(cb.from_user.id)]["balance"] -= cfg["price"]
    order_id = db["next_order_id"]
    db["next_order_id"] += 1
    db["orders"].append({
        "id": order_id,
        "user_id": cb.from_user.id,
        "username": cb.from_user.username or "",
        "cfg_name": cfg["name"],
        "price": cfg["price"],
        "status": "completed",
        "created": datetime.now().strftime("%d.%m.%Y %H:%M"),
    })
    save_db(db)

    try:
        with open(file_path, "rb") as f:
            await bot.send_document(cb.from_user.id, f, caption=f"✅ Ваш кфг: {cfg['name']}")
    except Exception as e:
        logging.error(f"send_document error: {e}")
        await cb.message.answer(f"⚠️ Ошибка отправки файла: {e}")
        return

    await cb.message.answer(f"✅ Покупка совершена!\n📦 Заказ №{order_id}\n📄 {cfg['name']}\n💰 Списано: {cfg['price']} NC")


@router.callback_query(F.data == "empty")
async def empty_cb(cb: CallbackQuery):
    await cb.answer("Пусто")


# ---------- Orders ----------
@router.message(F.text == "📦 Мои заказы")
async def orders(message: Message):
    if await check_block_msg(message):
        return
    db = load_db()
    user_orders = [o for o in db["orders"] if o["user_id"] == message.from_user.id]
    if not user_orders:
        await message.answer("📦 У вас пока нет заказов.")
        return
    text = "📦 <b>Ваши заказы</b>\n\n"
    for o in user_orders[-10:]:
        status = {"completed": "✅ Выполнен", "pending": "⏳ В ожидании"}.get(o["status"], o["status"])
        text += f"№{o['id']} — {o['cfg_name']}\n💰 {o['price']} NC | {status} | {o['created']}\n\n"
    await message.answer(text)


# ---------- Support ----------
@router.message(F.text == "🆘 Тех поддержка")
async def support(message: Message, state: FSMContext):
    if await check_block_msg(message):
        return
    await message.answer("📝 Опишите ваш запрос. Можно отправить текст или скриншот.")
    await state.set_state(Ticket.waiting_text)


@router.message(Ticket.waiting_text, F.photo | F.document | F.text)
async def support_send(message: Message, state: FSMContext):
    db = load_db()
    ticket_id = db["next_ticket_id"]
    db["next_ticket_id"] += 1
    db["tickets"].append({
        "id": ticket_id,
        "type": "support",
        "user_id": message.from_user.id,
        "username": message.from_user.username or "",
        "text": message.text or "[медиа]",
        "status": "pending",
        "created": datetime.now().strftime("%d.%m.%Y %H:%M"),
    })
    save_db(db)

    for adm in ADMINS:
        try:
            await bot.send_message(adm, f"🆘 <b>Обращение #{ticket_id}</b>\nОт: @{message.from_user.username or message.from_user.id}")
            if message.photo or message.document:
                await message.forward(adm)
            else:
                await bot.send_message(adm, message.text)
        except Exception as e:
            logging.warning(e)

    await message.answer(f"✅ Обращение #{ticket_id} отправлено.", reply_markup=main_menu_kb(message.from_user.id))
    await state.clear()


# ---------- Admin ----------
@router.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("🛠 <b>Админ панель</b>", reply_markup=admin_menu_kb())


@router.message(F.text == "🛠 Админ панель")
async def admin_panel_btn(message: Message):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("🛠 <b>Админ панель</b>", reply_markup=admin_menu_kb())


@router.message(F.text == "⬅️ Выйти из админ панели")
async def exit_admin(message: Message):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("Вышли из админ панели.", reply_markup=main_menu_kb(message.from_user.id))


# ---------- Add CFG ----------
@router.message(F.text == "📤 Выложить кфг")
async def admin_add_cfg(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("1️⃣ Отправьте файл .cfg", reply_markup=ReplyKeyboardRemove())
    await state.set_state(AdminAdd.waiting_file)


@router.message(AdminAdd.waiting_file, F.document)
async def add_cfg_file(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    doc = message.document
    if not doc.file_name.endswith(".cfg"):
        await message.answer("❌ Нужен файл .cfg.")
        return
    file_path = os.path.join(CFG_DIR, f"{doc.file_id}.cfg")
    await bot.download(doc, destination=file_path)
    await state.update_data(file=file_path)
    await message.answer("2️⃣ Введите название кфг:")
    await state.set_state(AdminAdd.waiting_name)


@router.message(AdminAdd.waiting_name, F.text)
async def add_cfg_name(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await state.update_data(name=message.text)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🖤 Нуар кфг", callback_data="asection:noir")],
        [InlineKeyboardButton(text="💀 Зенин кфг", callback_data="asection:zenin")],
    ])
    await message.answer("3️⃣ Выберите раздел:", reply_markup=kb)
    await state.set_state(AdminAdd.waiting_section)


@router.callback_query(F.data.startswith("asection:"))
async def add_cfg_section(cb: CallbackQuery, state: FSMContext):
    if cb.from_user.id not in ADMINS:
        return
    await cb.answer()
    await state.update_data(section=cb.data.split(":")[1])
    await cb.message.edit_text("4️⃣ Введите цену в Negas Coin:")
    await state.set_state(AdminAdd.waiting_price)


@router.message(AdminAdd.waiting_price, F.text)
async def add_cfg_price(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    try:
        price = int(message.text)
    except:
        await message.answer("❌ Введите число.")
        return
    await state.update_data(price=price)
    await message.answer("5️⃣ Прикрепите фото/видео или нажмите «Без превью»:", reply_markup=admin_add_preview_kb())
    await state.set_state(AdminAdd.waiting_preview)


@router.message(AdminAdd.waiting_preview, F.photo)
async def add_cfg_preview_photo(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await state.update_data(preview_type="photo", preview_id=message.photo[-1].file_id)
    await save_new_cfg(message, state)


@router.message(AdminAdd.waiting_preview, F.video)
async def add_cfg_preview_video(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await state.update_data(preview_type="video", preview_id=message.video.file_id)
    await save_new_cfg(message, state)


@router.message(AdminAdd.waiting_preview, F.text == "🚫 Без превью")
async def add_cfg_preview_none(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await state.update_data(preview_type=None, preview_id=None)
    await save_new_cfg(message, state)


async def save_new_cfg(message: Message, state: FSMContext):
    data = await state.get_data()
    db = load_db()
    cfg_id = db["next_cfg_id"]
    db["next_cfg_id"] += 1
    db["cfgs"].append({
        "id": cfg_id,
        "name": data["name"],
        "file": data["file"],
        "section": data["section"],
        "price": data["price"],
        "preview_type": data.get("preview_type"),
        "preview_id": data.get("preview_id"),
    })
    save_db(db)
    await message.answer(f"✅ Кфг «{data['name']}» добавлен (ID {cfg_id}).", reply_markup=admin_menu_kb())
    await state.clear()


# ---------- Delete CFG ----------
@router.message(F.text == "🗑 Удалить кфг")
async def admin_delete_cfg(message: Message):
    if message.from_user.id not in ADMINS:
        return
    db = load_db()
    if not db["cfgs"]:
        await message.answer("Кфг нет.")
        return
    await message.answer("Выберите кфг для удаления:", reply_markup=delete_cfg_kb(db["cfgs"]))


@router.callback_query(F.data.startswith("delcfg:"))
async def delete_cfg_do(cb: CallbackQuery):
    if cb.from_user.id not in ADMINS:
        return
    await cb.answer()
    cfg_id = int(cb.data.split(":")[1])
    db = load_db()
    cfg = next((c for c in db["cfgs"] if c["id"] == cfg_id), None)
    if not cfg:
        await cb.message.answer("❌ Кфг не найден.")
        return
    db["cfgs"] = [c for c in db["cfgs"] if c["id"] != cfg_id]
    save_db(db)
    await cb.message.edit_text(f"✅ Кфг «{cfg['name']}» удалён.")
    await cb.message.answer("🛠 <b>Админ панель</b>", reply_markup=admin_menu_kb())


# ---------- Stats ----------
@router.message(F.text == "📊 Статистика")
async def stats(message: Message):
    if message.from_user.id not in ADMINS:
        return
    db = load_db()
    users = db["users"]
    text = (
        f"📊 <b>Статистика</b>\n\n"
        f"👥 Пользователей: <b>{len(users)}</b>\n"
        f"🚫 Заблокировано: <b>{sum(1 for u in users.values() if u.get('blocked'))}</b>\n"
        f"💰 Общий баланс: <b>{sum(u.get('balance', 0) for u in users.values())} NC</b>\n"
        f"📄 Кфг: <b>{len(db['cfgs'])}</b>\n"
        f"📦 Заказов: <b>{len(db['orders'])}</b>\n"
        f"🆘 Обращений: <b>{len(db['tickets'])}</b>"
    )
    await message.answer(text)


# ---------- Tickets ----------
@router.message(F.text == "🆘 Обращения")
async def tickets(message: Message):
    if message.from_user.id not in ADMINS:
        return
    db = load_db()
    pending = [t for t in db["tickets"] if t["status"] == "pending" and t["type"] == "support"]
    if not pending:
        await message.answer("Нет новых обращений.")
        return
    text = "🆘 <b>Новые обращения</b>\n\n"
    for t in pending[-10:]:
        text += f"#{t['id']} @{t['username'] or t['user_id']}\n{t['text'][:80]}\n{t['created']}\n\n"
    await message.answer(text)


# ---------- Topup Requests ----------
@router.message(F.text == "💰 Заявки на пополнение")
async def topup_requests(message: Message):
    if message.from_user.id not in ADMINS:
        return
    db = load_db()
    pending = [t for t in db["tickets"] if t["type"] == "topup" and t["status"] == "pending"]
    if not pending:
        await message.answer("Нет новых заявок на пополнение.")
        return
    for t in pending[-10:]:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Одобрить", callback_data=f"approve:{t['id']}"),
             InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{t['id']}")]
        ])
        await message.answer(
            f"💰 Заявка #{t['id']}\nОт: @{t['username'] or t['user_id']} (ID: {t['user_id']})\nДата: {t['created']}",
            reply_markup=kb
        )


@router.callback_query(F.data.startswith("approve:"))
async def approve_start(cb: CallbackQuery, state: FSMContext):
    if cb.from_user.id not in ADMINS:
        return
    await cb.answer()
    ticket_id = int(cb.data.split(":")[1])
    await state.update_data(ticket_id=ticket_id)
    await cb.message.answer("Введите сумму в Negas Coin:")
    await state.set_state(AdminApprove.waiting_amount)


@router.message(AdminApprove.waiting_amount, F.text)
async def approve_amount(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    try:
        amount = int(message.text)
    except:
        await message.answer("❌ Введите число.")
        return
    data = await state.get_data()
    ticket_id = data.get("ticket_id")
    db = load_db()
    t = next((x for x in db["tickets"] if x["id"] == ticket_id), None)
    if not t:
        await message.answer("❌ Заявка не найдена.")
        await state.clear()
        return
    t["status"] = "approved"
    save_db(db)

    db = load_db()
    uid = str(t["user_id"])
    if uid not in db["users"]:
        db["users"][uid] = {
            "id": int(t["user_id"]),
            "username": t.get("username", ""),
            "balance": 0,
            "reg_date": datetime.now().strftime("%d.%m.%Y %H:%M"),
            "blocked": False,
            "block_until": None,
            "block_reason": None,
        }
    db["users"][uid]["balance"] += amount
    save_db(db)
    try:
        await bot.send_message(int(uid), f"✅ Ваша заявка одобрена! Начислено {amount} Negas Coin.")
    except:
        pass
    await message.answer(f"✅ Заявка #{ticket_id} одобрена. Начислено {amount} NC.", reply_markup=admin_menu_kb())
    await state.clear()


@router.callback_query(F.data.startswith("reject:"))
async def reject_cb(cb: CallbackQuery):
    if cb.from_user.id not in ADMINS:
        return
    await cb.answer()
    ticket_id = int(cb.data.split(":")[1])
    db = load_db()
    t = next((x for x in db["tickets"] if x["id"] == ticket_id), None)
    if not t:
        await cb.message.answer("❌ Заявка не найдена.")
        return
    t["status"] = "rejected"
    save_db(db)
    try:
        await bot.send_message(int(t["user_id"]), "❌ Ваша заявка на пополнение отклонена.")
    except:
        pass
    await cb.message.edit_text(cb.message.text + "\n\n❌ Отклонено")


# ---------- Give coins ----------
@router.message(F.text == "💸 Выдать Negas Coin")
async def give_coins(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("Введите юзернейм (без @):")
    await state.set_state(AdminGive.waiting_username)


@router.message(AdminGive.waiting_username, F.text)
async def give_coins_username(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    uid, u = find_user_by_username(message.text)
    if not uid:
        await message.answer("❌ Пользователь не найден.")
        await state.clear()
        return
    await state.update_data(target_uid=int(uid))
    await message.answer(f"Пользователь: @{u['username']}\nВведите сумму:")
    await state.set_state(AdminGive.waiting_amount)


@router.message(AdminGive.waiting_amount, F.text)
async def give_coins_amount(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    try:
        amt = int(message.text)
    except:
        await message.answer("Введите число.")
        return
    data = await state.get_data()
    add_balance(data["target_uid"], amt)
    await message.answer(f"✅ Выдано {amt} NC.", reply_markup=admin_menu_kb())
    try:
        await bot.send_message(data["target_uid"], f"💰 Вам начислено {amt} Negas Coin!")
    except:
        pass
    await state.clear()


# ---------- Block ----------
@router.message(F.text == "🚫 Блокировка/Разблокировка")
async def block_menu(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚫 Заблокировать", callback_data="blk:block")],
        [InlineKeyboardButton(text="✅ Разблокировать", callback_data="blk:unblock")],
    ])
    await message.answer("Выберите действие:", reply_markup=kb)
    await state.set_state(AdminBlock.choosing_action)


@router.callback_query(F.data.startswith("blk:"))
async def block_action(cb: CallbackQuery, state: FSMContext):
    if cb.from_user.id not in ADMINS:
        return
    await cb.answer()
    await state.update_data(action=cb.data.split(":")[1])
    await cb.message.edit_text("Введите юзернейм (без @):")
    await state.set_state(AdminBlock.waiting_username)


@router.message(AdminBlock.waiting_username, F.text)
async def block_username(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    data = await state.get_data()
    uid, u = find_user_by_username(message.text)
    if not uid:
        await message.answer("❌ Пользователь не найден.")
        await state.clear()
        return
    if data["action"] == "block":
        await state.update_data(target_uid=int(uid))
        await message.answer("Введите причину блокировки:")
        await state.set_state(AdminBlock.waiting_reason)
    else:
        db = load_db()
        db["users"][uid]["blocked"] = False
        db["users"][uid]["block_until"] = None
        db["users"][uid]["block_reason"] = None
        save_db(db)
        await message.answer(f"✅ @{u['username']} разблокирован.", reply_markup=admin_menu_kb())
        try:
            await bot.send_message(int(uid), "✅ Вы разблокированы.")
        except:
            pass
        await state.clear()


@router.message(AdminBlock.waiting_reason, F.text)
async def block_reason(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await state.update_data(reason=message.text)
    await message.answer("На сколько дней?")
    await state.set_state(AdminBlock.waiting_days)


@router.message(AdminBlock.waiting_days, F.text)
async def block_days(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    try:
        days = int(message.text)
    except:
        await message.answer("Введите число.")
        return
    data = await state.get_data()
    uid = data["target_uid"]
    until = (datetime.now() + timedelta(days=days)).strftime("%d.%m.%Y %H:%M")
    db = load_db()
    db["users"][str(uid)]["blocked"] = True
    db["users"][str(uid)]["block_until"] = until
    db["users"][str(uid)]["block_reason"] = data["reason"]
    save_db(db)
    await message.answer(f"✅ Заблокирован до {until}.", reply_markup=admin_menu_kb())
    try:
        await bot.send_message(uid, f"🚫 Вы заблокированы до {until}.\nПричина: {data['reason']}")
    except:
        pass
    await state.clear()


# ---------- Reset balance ----------
@router.message(F.text == "🧹 Обнулить баланс")
async def reset_balance(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("Введите юзернейм (без @):")
    await state.set_state(AdminReset.waiting_username)


@router.message(AdminReset.waiting_username, F.text)
async def reset_balance_do(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    uid, u = find_user_by_username(message.text)
    if not uid:
        await message.answer("❌ Пользователь не найден.")
        await state.clear()
        return
    db = load_db()
    db["users"][uid]["balance"] = 0
    save_db(db)
    await message.answer(f"✅ Баланс @{u['username']} обнулён.", reply_markup=admin_menu_kb())
    await state.clear()


# ---------- Fallback ----------
@router.message()
async def fallback(message: Message):
    if await check_block_msg(message):
        return
    await message.answer("Используйте кнопки меню 👇", reply_markup=main_menu_kb(message.from_user.id))


async def main():
    logging.info("Bot started")
    try:
        await bot.delete_webhook(drop_pending_updates=True)
    except Exception as e:
        logging.warning(f"delete_webhook: {e}")
    while True:
        try:
            await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
        except Exception as e:
            logging.error(f"Ошибка polling: {e}")
            await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(main())
