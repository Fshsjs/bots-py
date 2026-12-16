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

# ================= НАСТРОЙКИ =================
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "9028597903:AAEI2YjAG283FVqB1loe8zmuLY0-GF6xWNc")
ADMINS = {8338127649, 7623342993}
CARD = "2200701225750055"

# Папка для данных (на Railway /data — если подключишь Volume)
DATA_DIR = os.getenv("DATA_DIR", "/data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_FILE = os.path.join(DATA_DIR, "db.json")
CFG_DIR = os.path.join(DATA_DIR, "cfgs")
os.makedirs(CFG_DIR, exist_ok=True)
# =============================================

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
    if key in db["users"]:
        db["users"][key]["balance"] += amount
        save_db(db)
        return True
    return False


# ---------- Keyboards ----------
def main_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛒 Покупка кфг")],
            [KeyboardButton(text="👤 Профиль"), KeyboardButton(text="💰 Пополнить баланс")],
            [KeyboardButton(text="📦 Мои заказы"), KeyboardButton(text="🆘 Тех поддержка")],
        ],
        resize_keyboard=True
    )


def admin_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📤 Выложить кфг"), KeyboardButton(text="📊 Статистика")],
            [KeyboardButton(text="🆘 Обращения"), KeyboardButton(text="💸 Выдать Negas Coin")],
            [KeyboardButton(text="🚫 Блокировка/Разблокировка"), KeyboardButton(text="🧹 Обнулить баланс")],
            [KeyboardButton(text="⬅️ Выйти из админ панели")],
        ],
        resize_keyboard=True
    )


def sections_kb(cfgs):
    kb = []
    for c in cfgs:
        kb.append([InlineKeyboardButton(text=f"{c['name']} — {c['price']} NC", callback_data=f"buy:{c['id']}")])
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


# ---------- Start ----------
@router.message(CommandStart())
async def start(message: Message):
    if await check_block_msg(message):
        return
    get_user(message.from_user.id, message.from_user.username)
    await message.answer(
        f"👋 Добро пожаловать в <b>Negas Coin</b>, {message.from_user.first_name}!\n\n"
        f"Здесь ты можешь купить конфиги и пополнить баланс.",
        reply_markup=main_menu_kb()
    )


# ---------- Profile ----------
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


# ---------- Top up ----------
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
            await bot.send_message(adm, f"💰 <b>Запрос на пополнение</b>\nОт: @{message.from_user.username or message.from_user.id} (ID: {message.from_user.id})")
            await message.forward(adm)
        except Exception as e:
            logging.warning(f"Не смог переслать админу {adm}: {e}")

    await message.answer("⏳ Ожидайте одобрения от администратора. Ваш чек отправлен на проверку.", reply_markup=main_menu_kb())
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
    section = cb.data.split(":")[1]
    db = load_db()
    cfgs = [c for c in db["cfgs"] if c["section"] == section]
    title = "🖤 Нуар кфг" if section == "noir" else "💀 Зенин кфг"
    if not cfgs:
        await cb.message.edit_text(f"{title}\n\nПока пусто.")
        return
    await cb.message.edit_text(f"{title}\nВыберите кфг:", reply_markup=sections_kb(cfgs))


@router.callback_query(F.data.startswith("buy:"))
async def buy_cfg(cb: CallbackQuery):
    if await check_block_cb(cb):
        return
    cfg_id = int(cb.data.split(":")[1])
    db = load_db()
    cfg = next((c for c in db["cfgs"] if c["id"] == cfg_id), None)
    if not cfg:
        await cb.answer("Кфг не найден", show_alert=True)
        return

    u = get_user(cb.from_user.id, cb.from_user.username)
    if u["balance"] < cfg["price"]:
        await cb.answer(f"❌ Недостаточно средств. Нужно: {cfg['price']} NC", show_alert=True)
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
        with open(cfg["file"], "rb") as f:
            await bot.send_document(cb.from_user.id, f, caption=f"✅ Ваш кфг: {cfg['name']}")
    except Exception as e:
        await cb.message.answer(f"⚠️ Ошибка отправки файла: {e}")
        return

    await cb.message.answer(f"✅ Покупка совершена!\n📦 Заказ №{order_id}\n📄 {cfg['name']}\n💰 Списано: {cfg['price']} NC")
    await cb.answer("Успешно")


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
            await bot.send_message(adm, f"🆘 <b>Обращение #{ticket_id}</b>\nОт: @{message.from_user.username or message.from_user.id} (ID: {message.from_user.id})")
            if message.photo or message.document:
                await message.forward(adm)
            else:
                await bot.send_message(adm, message.text)
        except Exception as e:
            logging.warning(e)

    await message.answer(f"✅ Обращение #{ticket_id} отправлено. Ожидайте ответа.", reply_markup=main_menu_kb())
    await state.clear()


# ---------- Admin ----------
@router.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("🛠 <b>Админ панель</b>", reply_markup=admin_menu_kb())


@router.message(F.text == "⬅️ Выйти из админ панели")
async def exit_admin(message: Message):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("Вышли из админ панели.", reply_markup=main_menu_kb())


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
        await message.answer("❌ Нужен файл .cfg. Попробуйте снова.")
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
    await state.update_data(section=cb.data.split(":")[1])
    await cb.message.edit_text("4️⃣ Введите цену в Negas Coin (число):")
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
    data = await state.get_data()
    db = load_db()
    cfg_id = db["next_cfg_id"]
    db["next_cfg_id"] += 1
    db["cfgs"].append({
        "id": cfg_id,
        "name": data["name"],
        "file": data["file"],
        "section": data["section"],
        "price": price,
    })
    save_db(db)
    await message.answer(f"✅ Кфг «{data['name']}» добавлен в раздел {data['section']} за {price} NC.", reply_markup=admin_menu_kb())
    await state.clear()


@router.message(F.text == "📊 Статистика")
async def stats(message: Message):
    if message.from_user.id not in ADMINS:
        return
    db = load_db()
    users = db["users"]
    total_users = len(users)
    blocked = sum(1 for u in users.values() if u.get("blocked"))
    total_balance = sum(u.get("balance", 0) for u in users.values())
    total_cfgs = len(db["cfgs"])
    total_orders = len(db["orders"])
    total_tickets = len(db["tickets"])
    text = (
        f"📊 <b>Статистика</b>\n\n"
        f"👥 Пользователей: <b>{total_users}</b>\n"
        f"🚫 Заблокировано: <b>{blocked}</b>\n"
        f"💰 Общий баланс: <b>{total_balance} NC</b>\n"
        f"📄 Кфг в базе: <b>{total_cfgs}</b>\n"
        f"📦 Заказов: <b>{total_orders}</b>\n"
        f"🆘 Обращений: <b>{total_tickets}</b>"
    )
    await message.answer(text)


@router.message(F.text == "🆘 Обращения")
async def tickets(message: Message):
    if message.from_user.id not in ADMINS:
        return
    db = load_db()
    pending = [t for t in db["tickets"] if t["status"] == "pending"]
    if not pending:
        await message.answer("Нет новых обращений.")
        return
    text = "🆘 <b>Новые обращения</b>\n\n"
    for t in pending[-10:]:
        text += f"#{t['id']} [{t['type']}] @{t['username'] or t['user_id']}\n{t['text'][:80]}\n{t['created']}\n\n"
    await message.answer(text)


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
        await message.answer("❌ Пользователь не найден. Возможно у него нет username.")
        await state.clear()
        return
    await state.update_data(target_uid=int(uid))
    await message.answer(f"Пользователь: @{u['username']}\nВведите сумму выдачи:")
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
    await message.answer(f"✅ Выдано {amt} NC пользователю ID {data['target_uid']}.", reply_markup=admin_menu_kb())
    try:
        await bot.send_message(data["target_uid"], f"💰 Вам начислено {amt} Negas Coin!")
    except:
        pass
    await state.clear()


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
    action = cb.data.split(":")[1]
    await state.update_data(action=action)
    await cb.message.edit_text("Введите юзернейм (без @):")
    await state.set_state(AdminBlock.waiting_username)


@router.message(AdminBlock.waiting_username, F.text)
async def block_username(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    data = await state.get_data()
    action = data["action"]
    uid, u = find_user_by_username(message.text)
    if not uid:
        await message.answer("❌ Пользователь не найден.")
        await state.clear()
        return
    if action == "block":
        await state.update_data(target_uid=int(uid))
        await message.answer("Введите причину блокировки:")
        await state.set_state(AdminBlock.waiting_reason)
    else:
        db = load_db()
        db["users"][uid]["blocked"] = False
        db["users"][uid]["block_until"] = None
        db["users"][uid]["block_reason"] = None
        save_db(db)
        await message.answer(f"✅ Пользователь @{u['username']} разблокирован.", reply_markup=admin_menu_kb())
        try:
            await bot.send_message(int(uid), "✅ Вы были разблокированы администратором.")
        except:
            pass
        await state.clear()


@router.message(AdminBlock.waiting_reason, F.text)
async def block_reason(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await state.update_data(reason=message.text)
    await message.answer("На сколько дней? (число):")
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
    await message.answer(f"✅ Пользователь {uid} заблокирован до {until}.", reply_markup=admin_menu_kb())
    try:
        await bot.send_message(uid, f"🚫 Вы заблокированы.\nПричина: {data['reason']}\nДата разблокировки: {until}")
    except:
        pass
    await state.clear()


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


@router.message()
async def fallback(message: Message):
    if await check_block_msg(message):
        return
    await message.answer("Используйте кнопки меню 👇", reply_markup=main_menu_kb())


async def main():
    logging.info("Bot started")
    while True:
        try:
            await dp.start_polling(bot)
        except Exception as e:
            logging.error(f"Ошибка polling: {e}")
            logging.info("Перезапуск через 10 секунд...")
            await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(main()) import asyncio
import os
import json
import logging
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
)

# ================= НАСТРОЙКИ =================
TOKEN = "9028597903:AAEI2YjAG283FVqB1loe8zmuLY0-GF6xWNc"
ADMINS = {8338127649, 7623342993}
CARD = "2200701225750055"

# ПРОКСИ: укажи свой, например "socks5://127.0.0.1:10808" или "http://127.0.0.1:8080"
# Если прокси не нужен — поставь None
PROXY_URL = "socks5://127.0.0.1:10808"

DB_FILE = "db.json"
CFG_DIR = "cfgs"
# =============================================

os.makedirs(CFG_DIR, exist_ok=True)

logging.basicConfig(level=logging.INFO)
router = Router()

# Создание сессии с прокси (если указан)
if PROXY_URL:
    session = AiohttpSession(proxy=PROXY_URL)
    bot = Bot(token=TOKEN, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
else:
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
    if key in db["users"]:
        db["users"][key]["balance"] += amount
        save_db(db)
        return True
    return False


# ---------- Keyboards ----------
def main_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛒 Покупка кфг")],
            [KeyboardButton(text="👤 Профиль"), KeyboardButton(text="💰 Пополнить баланс")],
            [KeyboardButton(text="📦 Мои заказы"), KeyboardButton(text="🆘 Тех поддержка")],
        ],
        resize_keyboard=True
    )


def admin_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📤 Выложить кфг"), KeyboardButton(text="📊 Статистика")],
            [KeyboardButton(text="🆘 Обращения"), KeyboardButton(text="💸 Выдать Negas Coin")],
            [KeyboardButton(text="🚫 Блокировка/Разблокировка"), KeyboardButton(text="🧹 Обнулить баланс")],
            [KeyboardButton(text="⬅️ Выйти из админ панели")],
        ],
        resize_keyboard=True
    )


def sections_kb(cfgs):
    kb = []
    for c in cfgs:
        kb.append([InlineKeyboardButton(text=f"{c['name']} — {c['price']} NC", callback_data=f"buy:{c['id']}")])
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


# ---------- Start ----------
@router.message(CommandStart())
async def start(message: Message):
    if await check_block_msg(message):
        return
    get_user(message.from_user.id, message.from_user.username)
    await message.answer(
        f"👋 Добро пожаловать в <b>Negas Coin</b>, {message.from_user.first_name}!\n\n"
        f"Здесь ты можешь купить конфиги и пополнить баланс.",
        reply_markup=main_menu_kb()
    )


# ---------- Profile ----------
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


# ---------- Top up ----------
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
            await bot.send_message(adm, f"💰 <b>Запрос на пополнение</b>\nОт: @{message.from_user.username or message.from_user.id} (ID: {message.from_user.id})")
            await message.forward(adm)
        except Exception as e:
            logging.warning(f"Не смог переслать админу {adm}: {e}")

    await message.answer("⏳ Ожидайте одобрения от администратора. Ваш чек отправлен на проверку.", reply_markup=main_menu_kb())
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
    section = cb.data.split(":")[1]
    db = load_db()
    cfgs = [c for c in db["cfgs"] if c["section"] == section]
    title = "🖤 Нуар кфг" if section == "noir" else "💀 Зенин кфг"
    if not cfgs:
        await cb.message.edit_text(f"{title}\n\nПока пусто.")
        return
    await cb.message.edit_text(f"{title}\nВыберите кфг:", reply_markup=sections_kb(cfgs))


@router.callback_query(F.data.startswith("buy:"))
async def buy_cfg(cb: CallbackQuery):
    if await check_block_cb(cb):
        return
    cfg_id = int(cb.data.split(":")[1])
    db = load_db()
    cfg = next((c for c in db["cfgs"] if c["id"] == cfg_id), None)
    if not cfg:
        await cb.answer("Кфг не найден", show_alert=True)
        return

    u = get_user(cb.from_user.id, cb.from_user.username)
    if u["balance"] < cfg["price"]:
        await cb.answer(f"❌ Недостаточно средств. Нужно: {cfg['price']} NC", show_alert=True)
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
        with open(cfg["file"], "rb") as f:
            await bot.send_document(cb.from_user.id, f, caption=f"✅ Ваш кфг: {cfg['name']}")
    except Exception as e:
        await cb.message.answer(f"⚠️ Ошибка отправки файла: {e}")
        return

    await cb.message.answer(f"✅ Покупка совершена!\n📦 Заказ №{order_id}\n📄 {cfg['name']}\n💰 Списано: {cfg['price']} NC")
    await cb.answer("Успешно")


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
            await bot.send_message(adm, f"🆘 <b>Обращение #{ticket_id}</b>\nОт: @{message.from_user.username or message.from_user.id} (ID: {message.from_user.id})")
            if message.photo or message.document:
                await message.forward(adm)
            else:
                await bot.send_message(adm, message.text)
        except Exception as e:
            logging.warning(e)

    await message.answer(f"✅ Обращение #{ticket_id} отправлено. Ожидайте ответа.", reply_markup=main_menu_kb())
    await state.clear()


# ---------- Admin ----------
@router.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("🛠 <b>Админ панель</b>", reply_markup=admin_menu_kb())


@router.message(F.text == "⬅️ Выйти из админ панели")
async def exit_admin(message: Message):
    if message.from_user.id not in ADMINS:
        return
    await message.answer("Вышли из админ панели.", reply_markup=main_menu_kb())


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
        await message.answer("❌ Нужен файл .cfg. Попробуйте снова.")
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
    await state.update_data(section=cb.data.split(":")[1])
    await cb.message.edit_text("4️⃣ Введите цену в Negas Coin (число):")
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
    data = await state.get_data()
    db = load_db()
    cfg_id = db["next_cfg_id"]
    db["next_cfg_id"] += 1
    db["cfgs"].append({
        "id": cfg_id,
        "name": data["name"],
        "file": data["file"],
        "section": data["section"],
        "price": price,
    })
    save_db(db)
    await message.answer(f"✅ Кфг «{data['name']}» добавлен в раздел {data['section']} за {price} NC.", reply_markup=admin_menu_kb())
    await state.clear()


@router.message(F.text == "📊 Статистика")
async def stats(message: Message):
    if message.from_user.id not in ADMINS:
        return
    db = load_db()
    users = db["users"]
    total_users = len(users)
    blocked = sum(1 for u in users.values() if u.get("blocked"))
    total_balance = sum(u.get("balance", 0) for u in users.values())
    total_cfgs = len(db["cfgs"])
    total_orders = len(db["orders"])
    total_tickets = len(db["tickets"])
    text = (
        f"📊 <b>Статистика</b>\n\n"
        f"👥 Пользователей: <b>{total_users}</b>\n"
        f"🚫 Заблокировано: <b>{blocked}</b>\n"
        f"💰 Общий баланс: <b>{total_balance} NC</b>\n"
        f"📄 Кфг в базе: <b>{total_cfgs}</b>\n"
        f"📦 Заказов: <b>{total_orders}</b>\n"
        f"🆘 Обращений: <b>{total_tickets}</b>"
    )
    await message.answer(text)


@router.message(F.text == "🆘 Обращения")
async def tickets(message: Message):
    if message.from_user.id not in ADMINS:
        return
    db = load_db()
    pending = [t for t in db["tickets"] if t["status"] == "pending"]
    if not pending:
        await message.answer("Нет новых обращений.")
        return
    text = "🆘 <b>Новые обращения</b>\n\n"
    for t in pending[-10:]:
        text += f"#{t['id']} [{t['type']}] @{t['username'] or t['user_id']}\n{t['text'][:80]}\n{t['created']}\n\n"
    await message.answer(text)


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
        await message.answer("❌ Пользователь не найден. Возможно у него нет username.")
        await state.clear()
        return
    await state.update_data(target_uid=int(uid))
    await message.answer(f"Пользователь: @{u['username']}\nВведите сумму выдачи:")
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
    await message.answer(f"✅ Выдано {amt} NC пользователю ID {data['target_uid']}.", reply_markup=admin_menu_kb())
    try:
        await bot.send_message(data["target_uid"], f"💰 Вам начислено {amt} Negas Coin!")
    except:
        pass
    await state.clear()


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
    action = cb.data.split(":")[1]
    await state.update_data(action=action)
    await cb.message.edit_text("Введите юзернейм (без @):")
    await state.set_state(AdminBlock.waiting_username)


@router.message(AdminBlock.waiting_username, F.text)
async def block_username(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    data = await state.get_data()
    action = data["action"]
    uid, u = find_user_by_username(message.text)
    if not uid:
        await message.answer("❌ Пользователь не найден.")
        await state.clear()
        return
    if action == "block":
        await state.update_data(target_uid=int(uid))
        await message.answer("Введите причину блокировки:")
        await state.set_state(AdminBlock.waiting_reason)
    else:
        db = load_db()
        db["users"][uid]["blocked"] = False
        db["users"][uid]["block_until"] = None
        db["users"][uid]["block_reason"] = None
        save_db(db)
        await message.answer(f"✅ Пользователь @{u['username']} разблокирован.", reply_markup=admin_menu_kb())
        try:
            await bot.send_message(int(uid), "✅ Вы были разблокированы администратором.")
        except:
            pass
        await state.clear()


@router.message(AdminBlock.waiting_reason, F.text)
async def block_reason(message: Message, state: FSMContext):
    if message.from_user.id not in ADMINS:
        return
    await state.update_data(reason=message.text)
    await message.answer("На сколько дней? (число):")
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
    await message.answer(f"✅ Пользователь {uid} заблокирован до {until}.", reply_markup=admin_menu_kb())
    try:
        await bot.send_message(uid, f"🚫 Вы заблокированы.\nПричина: {data['reason']}\nДата разблокировки: {until}")
    except:
        pass
    await state.clear()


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


@router.message()
async def fallback(message: Message):
    if await check_block_msg(message):
        return
    await message.answer("Используйте кнопки меню 👇", reply_markup=main_menu_kb())


async def main():
    logging.info("Bot started")
    while True:
        try:
            await dp.start_polling(bot)
        except Exception as e:
            logging.error(f"Ошибка polling: {e}")
            logging.info("Перезапуск через 10 секунд...")
            await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(main())
