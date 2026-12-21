from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    choose_service = State()
    choose_master = State()
    choose_date = State()
    choose_slot = State()
    enter_phone = State()
    confirm = State()


class StateManager:
    async def set(self, state: FSMContext, key: str, value: object) -> None:
        data = await state.get_data()
        data[key] = value
        await state.update_data(data)

    async def get(self, state: FSMContext, key: str, default=None):
        data = await state.get_data()
        return data.get(key, default)

    async def clear(self, state: FSMContext) -> None:
        await state.clear()
