"""Show the TCP scenario on a temporary world. The user's own database is untouched."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile

from scenario import commands
from test_offline import frames, roundtrip


def main():
    with tempfile.TemporaryDirectory() as directory:
        db = Path(directory) / "demo.sqlite3"
        steps = commands()
        print("Гостевой город 1.14.28  •  тест локального сервера на ПК")
        print("Создаю временный профиль, назначаю рабочих и развиваю город.")
        result = roundtrip(b"".join(steps[:-1]), db)
        print("Перезапускаю сервер и открываю сохранение.")
        result += roundtrip(steps[-1], db)
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
            values = [
                ("Уровень печи", "SELECT level FROM buildings WHERE bid=301", 2),
                ("Рабочие на местах", "SELECT count(*) FROM jobs", 2),
                ("Уровень героя", "SELECT level FROM heroes WHERE id=50000", 11),
                ("Бойцы в городе", "SELECT sum(count) FROM troops", 10),
                ("Исследования", "SELECT count(*) FROM science", 1),
                ("Завершённые главы", "SELECT count(*) FROM chapters", 1),
                ("Получено предметов", "SELECT amount FROM inventory WHERE item=600002", 14),
            ]
            for label, query, expected in values:
                actual, = con.execute(query).fetchone()
                print(f"  {label:<26} {actual}")
                if actual != expected:
                    raise SystemExit(f"Ошибка проверки поля «{label}»")
        count = len(list(frames(result)))
        if count != 137:
            raise SystemExit(f"Неожиданное число сообщений — {count}")
        print(f"Проверка пройдена. Команд — {len(steps)}, сообщений — {count}.")
    print("Временный профиль удалён. Основное сохранение не менялось.")


if __name__ == "__main__":
    main()
