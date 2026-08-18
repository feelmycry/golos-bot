from aiogram.fsm.state import State, StatesGroup


class Literature(StatesGroup):
    main_menu = State()
    waiting_book_file = State()
    choosing_quiz_book = State()
    in_quiz = State()
