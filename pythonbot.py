import asyncio
import logging
import sqlite3
from contextlib import closing
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message
from aiogram.filters import CommandStart

# =====================
# CONFIG
# =====================

BOT_TOKEN = "6430632739:AAEdHY6pi5iRkVa95lXiAMlZqbc3OYSnD7I"
DB_PATH = "state.db"

NOTIFY_TEXT = "🔔 پیام بروزرسانی شد"
NOTIFY_LIFETIME = 3  # seconds

# =====================
# LOGGING
# =====================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# =====================
# DATABASE
# =====================

def init_db():
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cur = conn.cursor()

        cur.execute("""
            CREATE TABLE IF NOT EXISTS state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                message_text TEXT NOT NULL
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS mirrors (
                chat_id INTEGER PRIMARY KEY,
                message_id INTEGER NOT NULL
            )
        """)

        cur.execute("""
            INSERT OR IGNORE INTO state (id, message_text)
            VALUES (1, 'هنوز پیامی ثبت نشده است')
        """)

        conn.commit()


def get_message_text():
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cur = conn.cursor()
        cur.execute("SELECT message_text FROM state WHERE id = 1")
        return cur.fetchone()[0]


def update_message_text(text: str):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE state SET message_text = ? WHERE id = 1",
            (text,)
        )
        conn.commit()


def get_all_mirrors():
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cur = conn.cursor()
        cur.execute("SELECT chat_id, message_id FROM mirrors")
        return cur.fetchall()


def upsert_mirror(chat_id: int, message_id: int):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO mirrors (chat_id, message_id)
            VALUES (?, ?)
            ON CONFLICT(chat_id)
            DO UPDATE SET message_id = excluded.message_id
        """, (chat_id, message_id))
        conn.commit()

# =====================
# BOT
# =====================

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
lock = asyncio.Lock()

# =====================
# HELPERS
# =====================

def get_user_display_name(message: Message) -> str:
    """
    Priority:
    1) username
    2) first_name + last_name
    3) first_name
    """
    user = message.from_user

    if user.username:
        return f"@{user.username}"

    if user.last_name:
        return f"{user.first_name} {user.last_name}"

    return user.first_name


async def delete_later(chat_id: int, message_id: int):
    await asyncio.sleep(NOTIFY_LIFETIME)
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception:
        pass

# =====================
# HANDLERS
# =====================

@dp.message(CommandStart())
async def handle_start(message: Message):
    text = get_message_text()
    sent = await message.answer(text)
    upsert_mirror(sent.chat.id, sent.message_id)


@dp.message(F.text & ~F.command)
async def handle_text(message: Message):
    async with lock:
        new_text = message.text.strip()
        if not new_text:
            return

        sender_name = get_user_display_name(message)

        # delete user message
        try:
            await message.delete()
        except Exception:
            pass

        stamp = datetime.now().strftime("%H:%M:%S")

        final_text = (
            f"✍️ توسط: {sender_name}\n\n"
            f"{new_text}\n\n"
            f"🕒 بروزرسانی: {stamp}"
        )

        update_message_text(final_text)

        for chat_id, msg_id in get_all_mirrors():
            try:
                # 1) notify
                notify = await bot.send_message(
                    chat_id=chat_id,
                    text=NOTIFY_TEXT
                )

                # 2) edit main message
                try:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=msg_id,
                        text=final_text
                    )

                except Exception:
                    # message is gone or not editable → send new one
                    sent = await bot.send_message(
                        chat_id=chat_id,
                        text=final_text
                    )
                    upsert_mirror(chat_id, sent.message_id)


                # 3) delete notify later
                asyncio.create_task(
                    delete_later(chat_id, notify.message_id)
                )

            except Exception:
                pass

# =====================
# MAIN
# =====================

async def main():
    init_db()
    logging.info("Bot is running...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
