from datetime import datetime, timedelta
from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from .repository import Repository


class NotificationScheduler:
    def __init__(self, bot: Bot, repository: Repository, timezone: str = "Europe/Moscow"):
        self.bot = bot
        self.repository = repository
        self.scheduler = AsyncIOScheduler(timezone=timezone)

    async def check_reminders(self) -> None:
        now = datetime.now()
        start = now + timedelta(minutes=50)
        end = now + timedelta(minutes=70)
        candidates = self.repository.get_reminder_candidates(start, end)
        for row in candidates:
            try:
                appointment_time = datetime.fromisoformat(row["start_datetime"])
                await self.bot.send_message(
                    row["telegram_id"],
                    (
                        "Напоминание: через час у вас запись.\n"
                        f"Услуга: {row['service_title']}\n"
                        f"Мастер: {row['master_name']}\n"
                        f"Время: {appointment_time.strftime('%d.%m.%Y %H:%M')}"
                    ),
                )
                self.repository.mark_appointment_notified(row["id"])
            except Exception as error:
                print(f"Не удалось отправить напоминание #{row['id']}: {error}")

    def start(self) -> None:
        self.scheduler.add_job(
            self.check_reminders,
            "interval",
            minutes=1,
            id="appointment_reminders",
            replace_existing=True,
        )
        self.scheduler.start()

    def stop(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
