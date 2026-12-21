import re
from datetime import date, datetime, timedelta
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .booking_service import BookingService
from .repository import Repository
from .state_manager import BookingStates, StateManager


def keyboard(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=text, callback_data=data) for text, data in row]
            for row in rows
        ]
    )


class BotHandlers:
    def __init__(
        self,
        repository: Repository,
        booking_service: BookingService,
        state_manager: StateManager,
        admin_ids: tuple[int, ...],
    ):
        self.repository = repository
        self.booking_service = booking_service
        self.state_manager = state_manager
        self.admin_ids = admin_ids
        self.router = Router()
        self._register_handlers()

    def _register_handlers(self) -> None:
        self.router.message(CommandStart())(self.start)
        self.router.message(Command("start_booking"))(self.start_booking)
        self.router.message(Command("my"))(self.my_appointments)
        self.router.message(Command("admin_schedule"))(self.admin_schedule)
        self.router.message(Command("admin_add_slot"))(self.admin_add_slot)
        self.router.message(Command("admin_remove_slot"))(self.admin_remove_slot)
        self.router.callback_query(F.data == "menu:booking")(self.open_booking)
        self.router.callback_query(F.data.startswith("service:"))(self.choose_service)
        self.router.callback_query(F.data.startswith("master:"))(self.choose_master)
        self.router.callback_query(F.data.startswith("date:"))(self.choose_date)
        self.router.callback_query(F.data.startswith("slot:"))(self.choose_slot)
        self.router.callback_query(F.data.startswith("confirm:"))(self.confirm)
        self.router.callback_query(F.data.startswith("cancel:"))(self.cancel)
        self.router.message(BookingStates.enter_phone)(self.enter_phone)

    async def start(self, message: Message, state: FSMContext) -> None:
        await self.state_manager.clear(state)
        await message.answer(
            "Добро пожаловать в сервис записи.\n"
            "Нажмите «Записаться» или используйте /start_booking.",
            reply_markup=keyboard([[("Записаться", "menu:booking")]]),
        )

    async def start_booking(self, message: Message, state: FSMContext) -> None:
        await self.state_manager.clear(state)
        services = self.repository.get_services()
        if not services:
            await message.answer("Список услуг пуст.")
            return
        await state.set_state(BookingStates.choose_service)
        await message.answer(
            "Выберите услугу:",
            reply_markup=keyboard(
                [
                    [(f"{row['title']} — {row['price']:.0f} руб.", f"service:{row['id']}")]
                    for row in services
                ]
            ),
        )

    async def open_booking(
        self, callback: CallbackQuery, state: FSMContext
    ) -> None:
        await self.state_manager.clear(state)
        services = self.repository.get_services()
        if not services:
            await callback.answer("Список услуг пуст", show_alert=True)
            return
        await state.set_state(BookingStates.choose_service)
        await callback.message.edit_text(
            "Выберите услугу:",
            reply_markup=keyboard(
                [
                    [(f"{row['title']} — {row['price']:.0f} руб.", f"service:{row['id']}")]
                    for row in services
                ]
            ),
        )
        await callback.answer()

    async def choose_service(
        self, callback: CallbackQuery, state: FSMContext
    ) -> None:
        service_id = int(callback.data.split(":", 1)[1])
        service = self.repository.get_service(service_id)
        if service is None:
            await callback.answer("Услуга не найдена", show_alert=True)
            return
        await self.state_manager.set(state, "service_id", service_id)
        await state.set_state(BookingStates.choose_master)
        masters = self.repository.get_masters()
        await callback.message.edit_text(
            f"Услуга: {service['title']}.\nВыберите мастера:",
            reply_markup=keyboard(
                [
                    [(f"{row['name']} — {row['specialization']}", f"master:{row['id']}")]
                    for row in masters
                ]
            ),
        )
        await callback.answer()

    async def choose_master(
        self, callback: CallbackQuery, state: FSMContext
    ) -> None:
        master_id = int(callback.data.split(":", 1)[1])
        master = self.repository.get_master(master_id)
        if master is None:
            await callback.answer("Мастер не найден", show_alert=True)
            return
        await self.state_manager.set(state, "master_id", master_id)
        await state.set_state(BookingStates.choose_date)
        today = date.today()
        dates = [today + timedelta(days=offset) for offset in range(7)]
        await callback.message.edit_text(
            f"Мастер: {master['name']}.\nВыберите дату:",
            reply_markup=keyboard(
                [
                    [(selected.strftime("%d.%m"), f"date:{selected.isoformat()}")]
                    for selected in dates
                ]
            ),
        )
        await callback.answer()

    async def choose_date(
        self, callback: CallbackQuery, state: FSMContext
    ) -> None:
        selected_date = date.fromisoformat(callback.data.split(":", 1)[1])
        master_id = await self.state_manager.get(state, "master_id")
        service_id = await self.state_manager.get(state, "service_id")
        slots = self.booking_service.get_available_slots(
            int(master_id), int(service_id), selected_date
        )
        if not slots:
            await callback.answer("Свободных окон нет", show_alert=True)
            return

        await self.state_manager.set(state, "date", selected_date.isoformat())
        await state.set_state(BookingStates.choose_slot)
        await callback.message.edit_text(
            f"Свободное время на {selected_date.strftime('%d.%m.%Y')}:",
            reply_markup=keyboard(
                [
                    [(slot.strftime("%H:%M"), f"slot:{slot.isoformat(timespec='minutes')}")]
                    for slot in slots
                ]
            ),
        )
        await callback.answer()

    async def choose_slot(
        self, callback: CallbackQuery, state: FSMContext
    ) -> None:
        start_text = callback.data.split(":", 1)[1]
        start = datetime.fromisoformat(start_text)
        await self.state_manager.set(state, "start", start_text)
        await state.set_state(BookingStates.enter_phone)
        await callback.message.edit_text(
            f"Выбранное время: {start.strftime('%d.%m.%Y %H:%M')}.\n"
            "Введите номер телефона в формате +7XXXXXXXXXX:"
        )
        await callback.answer()

    async def enter_phone(
        self, message: Message, state: FSMContext
    ) -> None:
        phone = (message.text or "").strip()
        phone_digits = re.sub(r"\D", "", phone)
        if not re.fullmatch(r"\+?\d{10,15}", phone):
            await message.answer(
                "Некорректный номер. Введите телефон цифрами, например +79001234567."
            )
            return
        if len(phone_digits) < 10:
            await message.answer("Номер должен содержать не менее 10 цифр.")
            return

        await self.state_manager.set(state, "phone", phone)
        await state.set_state(BookingStates.confirm)
        full_name = message.from_user.full_name or "Клиент"
        await self.state_manager.set(state, "full_name", full_name)
        await message.answer(
            f"Проверьте данные:\nТелефон: {phone}\nИмя: {full_name}",
            reply_markup=keyboard([
                [("Подтвердить запись", "confirm:yes")],
                [("Отменить", "confirm:no")],
            ]),
        )

    async def confirm(
        self, callback: CallbackQuery, state: FSMContext
    ) -> None:
        answer = callback.data.split(":", 1)[1]
        if answer == "no":
            await self.state_manager.clear(state)
            await callback.message.edit_text("Запись отменена.")
            await callback.answer()
            return

        telegram_id = callback.from_user.id
        full_name = await self.state_manager.get(state, "full_name")
        phone = await self.state_manager.get(state, "phone")
        master_id = int(await self.state_manager.get(state, "master_id"))
        service_id = int(await self.state_manager.get(state, "service_id"))
        start = datetime.fromisoformat(await self.state_manager.get(state, "start"))

        created = self.booking_service.create_appointment(
            telegram_id, full_name, phone, master_id, service_id, start
        )
        if created:
            master = self.repository.get_master(master_id)
            service = self.repository.get_service(service_id)
            await callback.message.edit_text(
                "Запись успешно оформлена.\n"
                f"Услуга: {service['title']}\n"
                f"Мастер: {master['name']}\n"
                f"Время: {start.strftime('%d.%m.%Y %H:%M')}"
            )
        else:
            await callback.message.edit_text(
                "Не удалось оформить запись: слот уже занят."
            )
        await self.state_manager.clear(state)
        await callback.answer()

    async def my_appointments(
        self, message: Message, state: FSMContext
    ) -> None:
        await self.state_manager.clear(state)
        appointments = self.repository.get_client_appointments(message.from_user.id)
        if not appointments:
            await message.answer("Активных записей нет.")
            return
        rows = []
        text = "Ваши активные записи:\n"
        for row in appointments:
            start = datetime.fromisoformat(row["start_datetime"])
            text += (
                f"\n#{row['id']} {row['service_title']} — {row['master_name']} "
                f"{start.strftime('%d.%m %H:%M')}"
            )
            rows.append([(f"Отменить #{row['id']}", f"cancel:{row['id']}")])
        await message.answer(text, reply_markup=keyboard(rows))

    async def cancel(
        self, callback: CallbackQuery, state: FSMContext
    ) -> None:
        appointment_id = int(callback.data.split(":", 1)[1])
        cancelled = self.repository.cancel_appointment(
            appointment_id, callback.from_user.id
        )
        if cancelled:
            await callback.message.edit_text("Запись отменена.")
        else:
            await callback.answer("Запись не найдена или уже отменена", show_alert=True)
        await callback.answer()

    def _is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids

    async def admin_schedule(self, message: Message, state: FSMContext) -> None:
        if not self._is_admin(message.from_user.id):
            await message.answer("Команда доступна только администратору.")
            return
        parts = (message.text or "").split(maxsplit=1)
        try:
            selected_date = date.fromisoformat(parts[1]) if len(parts) == 2 else date.today()
        except ValueError:
            await message.answer("Использование: /admin_schedule ГГГГ-ММ-ДД")
            return
        schedule = self.repository.get_schedule(selected_date)
        if not schedule:
            await message.answer("На выбранную дату записей нет.")
            return
        text = f"Расписание на {selected_date.strftime('%d.%m.%Y')}:\n"
        for row in schedule:
            start = datetime.fromisoformat(row["start_datetime"])
            text += (
                f"\n#{row['id']} {start.strftime('%H:%M')} — "
                f"{row['service_title']} | {row['master_name']} | "
                f"{row['full_name']} | {row['phone']}"
            )
        await message.answer(text)

    async def admin_add_slot(
        self, message: Message, state: FSMContext
    ) -> None:
        if not self._is_admin(message.from_user.id):
            await message.answer("Команда доступна только администратору.")
            return
        parts = (message.text or "").split()
        try:
            if len(parts) != 4:
                raise ValueError
            selected_date = date.fromisoformat(parts[1])
            master_id = int(parts[2])
            slot = datetime.strptime(parts[3], "%H:%M")
            slot_datetime = datetime.combine(selected_date, slot.time())
        except ValueError:
            await message.answer(
                "Использование: /admin_add_slot ГГГГ-ММ-ДД ID_мастера ЧЧ:ММ"
            )
            return
        if self.repository.get_master(master_id) is None:
            await message.answer("Мастер не найден.")
            return
        self.repository.unblock_slot(master_id, slot_datetime)
        await message.answer(
            f"Слот {slot_datetime.strftime('%d.%m.%Y %H:%M')} открыт."
        )

    async def admin_remove_slot(
        self, message: Message, state: FSMContext
    ) -> None:
        if not self._is_admin(message.from_user.id):
            await message.answer("Команда доступна только администратору.")
            return
        parts = (message.text or "").split()
        try:
            if len(parts) != 4:
                raise ValueError
            selected_date = date.fromisoformat(parts[1])
            master_id = int(parts[2])
            slot = datetime.strptime(parts[3], "%H:%M")
            slot_datetime = datetime.combine(selected_date, slot.time())
        except ValueError:
            await message.answer(
                "Использование: /admin_remove_slot ГГГГ-ММ-ДД ID_мастера ЧЧ:ММ"
            )
            return
        if self.repository.get_master(master_id) is None:
            await message.answer("Мастер не найден.")
            return
        self.repository.block_slot(master_id, slot_datetime)
        await message.answer(
            f"Слот {slot_datetime.strftime('%d.%m.%Y %H:%M')} закрыт."
        )
