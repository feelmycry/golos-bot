from aiogram.fsm.state import State, StatesGroup


class Reverse(StatesGroup):
    in_dialog = State()
