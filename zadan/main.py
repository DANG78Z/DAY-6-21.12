import asyncio

from aiogram import Bot, Dispatcher

from booking_bot.bot_handlers import BotHandlers
from booking_bot.booking_service import BookingService
from booking_bot.config import load_settings
from booking_bot.notification_scheduler import NotificationScheduler
from booking_bot.repository import Repository
from booking_bot.state_manager import StateManager


async def main() -> None:
    settings = load_settings()
    repository = Repository(settings.db_path)
    repository.initialize()

    bot = Bot(token=settings.bot_token)
    dispatcher = Dispatcher()

    booking_service = BookingService(repository)
    state_manager = StateManager()
    handlers = BotHandlers(
        repository, booking_service, state_manager, settings.admin_ids
    )
    dispatcher.include_router(handlers.router)

    scheduler = NotificationScheduler(bot, repository, settings.timezone)
    scheduler.start()

    try:
        await dispatcher.start_polling(bot)
    finally:
        scheduler.stop()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
