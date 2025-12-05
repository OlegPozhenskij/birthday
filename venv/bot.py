import asyncio
import logging
import sqlite3
from datetime import datetime

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import Message
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from dotenv import load_dotenv
import os

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise ValueError("Помести токен в файл .env как BOT_TOKEN=123456:ABCDEF...")

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

conn = sqlite3.connect('birthdays.db', check_same_thread=False)
cursor = conn.cursor()
cursor.execute('''
CREATE TABLE IF NOT EXISTS birthdays (
    user_id INTEGER,
    name TEXT NOT NULL,
    birthday TEXT NOT NULL,
    PRIMARY KEY (user_id, name)
)
''')
conn.commit()


def parse_date(date_str: str) -> str:
    date_str = date_str.strip().replace('-', '.')
    try:
        datetime.strptime(date_str, '%d.%m')
        return date_str[:5]
    except ValueError:
        raise ValueError("Неверный формат даты. Используй ДД.ММ (например, 15.03)")

def get_next_birthday(birthday_str: str) -> datetime:
    day, month = map(int, birthday_str.split('.'))
    now = datetime.now()
    candidate = datetime(now.year, month, day)
    if candidate < now:
        candidate = datetime(now.year + 1, month, day)
    return candidate


async def send_reminders():
    today = datetime.now()
    cursor.execute('SELECT DISTINCT user_id FROM birthdays')
    users = cursor.fetchall()

    for (user_id,) in users:
        cursor.execute('SELECT name, birthday FROM birthdays WHERE user_id = ?', (user_id,))
        records = cursor.fetchall()
        messages = []

        for name, bday in records:
            next_bday = get_next_birthday(bday)
            days_left = (next_bday - today).days

            if days_left == 0:
                messages.append(f"Сегодня день рождения у {name}!")
            elif days_left == 1:
                messages.append(f"Завтра день рождения у {name}!")
            elif days_left <= 3:
                messages.append(f"Через {days_left} дней ({next_bday.strftime('%d.%m')}) день рождения у {name}!")

        if messages:
            try:
                await bot.send_message(user_id, "\n".join(messages))
            except Exception as e:
                logging.error(f"Не удалось отправить напоминание пользователю {user_id}: {e}")


@dp.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "Привет! Я бот-напоминалка о днях рождения\n"
        "Используй /help, чтобы посмотреть все команды"
    )

@dp.message(Command("help"))
async def help_cmd(message: Message):
    help_text = """
Команды:
/add Олег 15.03 — добавить день рождения
/delete Олег — удалить
/list — показать все сохранённые дни рождения
/help — эта справка
    """
    await message.answer(help_text.strip())

@dp.message(Command("add"))
async def add_birthday(message: Message):
    try:
        parts = message.text.split(maxsplit=2)
        if len(parts) < 3:
            raise ValueError("Недостаточно аргументов")
        name = parts[1].strip()
        date_str = parts[2].strip()

        if not name:
            raise ValueError("Имя не может быть пустым")

        birthday = parse_date(date_str)
        user_id = message.from_user.id

        cursor.execute(
            "INSERT OR REPLACE INTO birthdays (user_id, name, birthday) VALUES (?, ?, ?)",
            (user_id, name, birthday)
        )
        conn.commit()
        await message.answer(f"Добавлен день рождения: {name} — {birthday}")
    except ValueError as e:
        await message.answer(f"Ошибка: {e}\nПример: /add Маша 22.07")
    except Exception as e:
        await message.answer("Неизвестная ошибка. Проверь формат команды.")

@dp.message(Command("delete"))
async def delete_birthday(message: Message):
    try:
        name = message.text.split(maxsplit=1)[1].strip()
        user_id = message.from_user.id
        cursor.execute("DELETE FROM birthdays WHERE user_id = ? AND name = ?", (user_id, name))
        conn.commit()
        if cursor.rowcount:
            await message.answer(f"Удалён день рождения: {name}")
        else:
            await message.answer(f"Не найдено дня рождения с именем {name}")
    except IndexError:
        await message.answer("Укажи имя: /delete Иван")
    except Exception:
        await message.answer("Ошибка при удалении")

@dp.message(Command("list"))
async def list_birthdays(message: Message):
    user_id = message.from_user.id
    cursor.execute("SELECT name, birthday FROM birthdays WHERE user_id = ? ORDER BY birthday", (user_id,))
    rows = cursor.fetchall()

    if not rows:
        await message.answer("Ты ещё не добавил ни одного дня рождения")
        return

    text = "Твои дни рождения:\n\n"
    for name, bday in rows:
        next_bday = get_next_birthday(bday)
        days_left = (next_bday - datetime.now()).days
        text += f"{name} — {bday}"
        if days_left == 0:
            text += " — Сегодня!\n"
        elif days_left == 1:
            text += " — Завтра!\n"
        elif days_left <= 7:
            text += f" — через {days_left} дн.\n"
        else:
            text += "\n"
    await message.answer(text)


async def main():
    scheduler = AsyncIOScheduler()
    scheduler.add_job(send_reminders, CronTrigger(hour=9, minute=0))
    scheduler.start()

    logging.info("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())