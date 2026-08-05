from aiogram.fsm.state import State, StatesGroup


class Teacher(StatesGroup):
    in_chat = State()
