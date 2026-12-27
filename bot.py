import asyncio
import logging
import os
import sys
from io import BytesIO
from typing import Optional, Dict

from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MessageOriginChannel,
    MessageOriginChat,
    MessageOriginHiddenUser,
    MessageOriginUser,
)
from dotenv import load_dotenv

from generator import CardGenerator

# Завантажуємо змінні середовища з .env (якщо файл існує)
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    logging.critical("Не знайдено BOT_TOKEN у змінних середовища!")
    sys.exit(1)

# Налаштування логування
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("TruexaCardBot")

# Ініціалізація бота та диспетчера
bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher()
generator = CardGenerator(template_path="template.html")

# Сховище обраного формату для кожного користувача (у пам'яті)
# Можливі значення: "auto", "4:5", "1:1"
user_settings: Dict[int, dict] = {}


def get_user_config(user_id: int) -> dict:
    """Повертає поточні налаштування користувача або значення за замовчуванням."""
    if user_id not in user_settings:
        user_settings[user_id] = {
            "aspect_ratio": "auto",  # "auto" | "4:5" | "1:1"
            "highlight_first": False,  # виділяти перший абзац жирним
        }
    return user_settings[user_id]


def build_settings_keyboard(user_id: int) -> InlineKeyboardMarkup:
    """Створює інлайн-клавіатуру для вибору формату та опцій."""
    cfg = get_user_config(user_id)
    ratio = cfg["aspect_ratio"]
    hl = cfg["highlight_first"]

    def mark(val: str, label: str) -> str:
        return f"✅ {label}" if ratio == val else label

    hl_label = "✅ Жирний 1-й абзац" if hl else "⬜ Жирний 1-й абзац"

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=mark("auto", "Адаптивний"), callback_data="ratio:auto"),
                InlineKeyboardButton(text=mark("4:5", "4:5 Стрічка"), callback_data="ratio:4:5"),
                InlineKeyboardButton(text=mark("1:1", "1:1 Квадрат"), callback_data="ratio:1:1"),
            ],
            [
                InlineKeyboardButton(text=hl_label, callback_data="toggle:highlight"),
            ],
        ]
    )


@dp.message(CommandStart())
async def cmd_start(message: types.Message) -> None:
    """Обробник команди /start."""
    welcome_text = (
        "👋 <b>Вітаю! Я бот для створення новинних карток у стилі ТР ХА.</b>\n\n"
        "<b>Як користуватися:</b>\n"
        "1. Просто <b>перешліть (Forward)</b> мені будь-який пост із каналу, чату чи від користувача.\n"
        "2. Я автоматично підтягну назву, аватарку, синю галочку верифікації та весь текст.\n"
        "3. У відповідь ви отримаєте стильну PNG-картку у високій роздільній здатності (фото + файл без стиснення).\n\n"
        "⚙️ <b>Налаштування формату картки:</b>"
    )
    await message.answer(
        welcome_text,
        reply_markup=build_settings_keyboard(message.from_user.id),
    )


@dp.message(Command("format", "settings"))
async def cmd_format(message: types.Message) -> None:
    """Команда для швидкого виклику налаштувань формату."""
    await message.answer(
        "📐 <b>Оберіть формат та стиль картки:</b>",
        reply_markup=build_settings_keyboard(message.from_user.id),
    )


@dp.callback_query(F.data.startswith("ratio:"))
async def cb_change_ratio(callback: CallbackQuery) -> None:
    """Зміна співвідношення сторін картки."""
    new_ratio = callback.data.split(":", 1)[1]
    cfg = get_user_config(callback.from_user.id)
    cfg["aspect_ratio"] = new_ratio
    await callback.answer(f"Формат змінено на: {new_ratio}")
    try:
        await callback.message.edit_reply_markup(
            reply_markup=build_settings_keyboard(callback.from_user.id)
        )
    except Exception:
        pass


@dp.callback_query(F.data == "toggle:highlight")
async def cb_toggle_highlight(callback: CallbackQuery) -> None:
    """Увімкнення/вимкнення жирного виділення першого абзацу."""
    cfg = get_user_config(callback.from_user.id)
    cfg["highlight_first"] = not cfg["highlight_first"]
    state_text = "увімкнено" if cfg["highlight_first"] else "вимкнено"
    await callback.answer(f"Виділення 1-го абзацу {state_text}")
    try:
        await callback.message.edit_reply_markup(
            reply_markup=build_settings_keyboard(callback.from_user.id)
        )
    except Exception:
        pass


async def fetch_avatar_bytes(chat_id: int) -> Optional[bytes]:
    """Намагається завантажити фото профілю каналу/користувача через Telegram API."""
    try:
        chat_info = await bot.get_chat(chat_id)
        if not chat_info.photo or not chat_info.photo.small_file_id:
            return None
        file = await bot.get_file(chat_info.photo.small_file_id)
        buffer = BytesIO()
        await bot.download_file(file.file_path, destination=buffer)
        return buffer.getvalue()
    except Exception as e:
        logger.warning(f"Не вдалося завантажити аватар для chat_id={chat_id}: {e}")
        return None


async def extract_source_info(message: types.Message) -> dict:
    """
    Витягує метадані про джерело репосту з message.forward_origin.
    Безпечно обробляє закриті канали (MessageOriginHiddenUser).
    """
    source_name = "Невідоме джерело"
    source_username: Optional[str] = None
    is_verified = False
    avatar_bytes: Optional[bytes] = None

    origin = message.forward_origin

    if isinstance(origin, MessageOriginChannel):
        chat = origin.chat
        source_name = chat.title or "Канал"
        source_username = f"@{chat.username}" if chat.username else None
        try:
            full_chat = await bot.get_chat(chat.id)
            is_verified = bool(getattr(full_chat, "is_verified", False))
            if full_chat.photo and full_chat.photo.small_file_id:
                file = await bot.get_file(full_chat.photo.small_file_id)
                buf = BytesIO()
                await bot.download_file(file.file_path, destination=buf)
                avatar_bytes = buf.getvalue()
        except Exception as e:
            logger.warning(f"Помилка get_chat для каналу {chat.id}: {e}")

    elif isinstance(origin, MessageOriginChat):
        chat = origin.sender_chat
        source_name = chat.title or "Чат"
        source_username = f"@{chat.username}" if chat.username else None
        try:
            full_chat = await bot.get_chat(chat.id)
            is_verified = bool(getattr(full_chat, "is_verified", False))
            if full_chat.photo and full_chat.photo.small_file_id:
                file = await bot.get_file(full_chat.photo.small_file_id)
                buf = BytesIO()
                await bot.download_file(file.file_path, destination=buf)
                avatar_bytes = buf.getvalue()
        except Exception as e:
            logger.warning(f"Помилка get_chat для чату {chat.id}: {e}")

    elif isinstance(origin, MessageOriginUser):
        user = origin.sender_user
        source_name = user.full_name or "Користувач"
        source_username = f"@{user.username}" if user.username else None
        try:
            full_chat = await bot.get_chat(user.id)
            is_verified = bool(getattr(full_chat, "is_verified", False))
            if full_chat.photo and full_chat.photo.small_file_id:
                file = await bot.get_file(full_chat.photo.small_file_id)
                buf = BytesIO()
                await bot.download_file(file.file_path, destination=buf)
                avatar_bytes = buf.getvalue()
        except Exception as e:
            logger.warning(f"Не вдалося отримати профіль користувача {user.id}: {e}")

    elif isinstance(origin, MessageOriginHiddenUser):
        # Прихований автор / закритий канал
        source_name = origin.sender_user_name or "Закрите джерело"
        is_verified = False
        avatar_bytes = None

    else:
        # Якщо користувач надіслав власне повідомлення без репосту
        user = message.from_user
        source_name = user.full_name if user else "Автор"
        source_username = f"@{user.username}" if (user and user.username) else None
        if user:
            avatar_bytes = await fetch_avatar_bytes(user.id)

    return {
        "name": source_name,
        "username": source_username,
        "is_verified": is_verified,
        "avatar_bytes": avatar_bytes,
    }


@dp.message(F.text | F.caption)
async def handle_message(message: types.Message) -> None:
    """Обробляє переслані повідомлення (або звичайні текстові повідомлення)."""
    # Ігноруємо команди, які не підійшли вище
    text_content = message.text or message.caption or ""
    if text_content.startswith("/"):
        return

    if not text_content.strip():
        await message.answer("⚠️ У цьому повідомленні немає тексту для створення картки.")
        return

    # Надсилаємо індикатор процесу
    status_msg = await message.answer("⏳ <i>Генерую картку у високій якості...</i>")

    try:
        cfg = get_user_config(message.from_user.id)
        source = await extract_source_info(message)

        # Рендеринг картки через Playwright
        png_bytes = await generator.render_card(
            source_name=source["name"],
            source_tag=source["username"],
            is_verified=source["is_verified"],
            avatar_bytes=source["avatar_bytes"],
            text=text_content,
            aspect_ratio=cfg["aspect_ratio"],
            highlight_first=cfg["highlight_first"],
        )

        filename = f"truexa_card_{message.message_id}.png"
        photo_file = BufferedInputFile(png_bytes, filename=filename)
        doc_file = BufferedInputFile(png_bytes, filename=filename)

        # Відправляємо як фото для швидкого перегляду
        await message.answer_photo(
            photo=photo_file,
            caption=f"✅ Картка готова! Джерело: <b>{source['name']}</b>",
        )
        # Відправляємо як файл без стиснення
        await message.answer_document(
            document=doc_file,
            caption="📎 Версія без стиснення (PNG)",
        )

        await status_msg.delete()

    except Exception as e:
        logger.exception(f"Помилка при генерації картки: {e}")
        await status_msg.edit_text(
            "❌ Сталася помилка під час генерації зображення. Спробуйте ще раз або перевірте текст."
        )


async def main() -> None:
    """Точка входу: запуск браузера Playwright та polling бота."""
    logger.info("Ініціалізація Playwright...")
    await generator.start()
    try:
        logger.info("Бот запущено та готовий до роботи!")
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    finally:
        logger.info("Зупинка Playwright...")
        await generator.stop()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Бот зупинений.")
