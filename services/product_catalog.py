"""Каталог банковских продуктов: списки по банкам и обучающие карточки (data/products.json)."""
import json
import random
import re
from functools import lru_cache
from pathlib import Path

_PATH = Path(__file__).resolve().parent.parent / "data" / "products.json"

BANK_NAMES = {"sber": "Сбер", "alpha": "Альфа-Банк", "vtb": "ВТБ", "gpb": "Газпромбанк"}

SCREEN_TITLES = [
    "Суть простыми словами",
    "Как это работает",
    "Кому подходит, а кому нет",
    "Риски и частые ошибки",
    "Объяснить клиенту за 30 секунд",
]


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads(_PATH.read_text(encoding="utf-8"))


def updated() -> str:
    return _data()["updated"]


def rates(product_id: str) -> str:
    """Примерные ставки банка по вкладам — ориентир для разговора."""
    return _data()["rates"][get_product(product_id)["bank"]]


def get_product(product_id: str) -> dict | None:
    return _data()["products"].get(product_id)


def bank_products(bank: str | None, segment: str | None) -> list[tuple[str, str]]:
    """[(id, подпись)]. Если у сегмента нет своих продуктов — массовые продукты Альфы."""
    products = _data()["products"]
    own = [(pid, p["label"]) for pid, p in products.items()
           if p["bank"] == bank and p["segment"] == segment]
    if own:
        return own
    return [(pid, p["label"]) for pid, p in products.items() if p["bank"] == "alpha"]


def has_own_products(bank: str | None, segment: str | None) -> bool:
    return any(p["bank"] == bank and p["segment"] == segment for p in _data()["products"].values())


def screens(product_id: str) -> list[str]:
    return _data()["topics"][get_product(product_id)["topic"]]["screens"]


def quiz(product_id: str) -> list[dict]:
    """Вопросы теста. В файле верный ответ стоит первым; здесь порядок стабильно перемешан."""
    result = []
    for i, (question, *options, why) in enumerate(_data()["topics"][get_product(product_id)["topic"]]["quiz"]):
        correct = options[0]
        random.Random(f"{product_id}:{i}").shuffle(options)
        result.append({"question": question, "options": options,
                       "correct": options.index(correct), "why": why})
    return result


def facts_text(product_id: str) -> str:
    """Карточка без разметки — как источник фактов для AI."""
    product = get_product(product_id)
    parts = [product["note"]]
    parts += [f"{title}:\n{text}" for title, text in zip(SCREEN_TITLES, screens(product_id))]
    return re.sub(r"<[^>]+>", "", "\n\n".join(parts))
