from aiogram.fsm.state import State, StatesGroup


class ProductQA(StatesGroup):
    asking = State()
