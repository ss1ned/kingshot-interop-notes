"""Interactive local guest exercise with a separate persistent save."""
from pathlib import Path
import time

from . import expedition, hospital, wire
from .mobile import MobileWorld


class Console:
    def __init__(self, folder):
        self.guest = MobileWorld(folder, "Guest")
        self.db = self.guest.world.session.db
        self.serial = 0

    def send(self, kind, args=None):
        self.serial += 1
        out = self.guest.exchange(wire.frame({0: kind, 1: self.serial}, args))
        size = int.from_bytes(out[:2], "big")
        _, body = wire.read_ints(wire.unpack(out[2:2+size]), {1})
        if kind != 22 and body[2:4] != b"\x02\x00":
            raise ValueError("Действие недоступно. Проверь число бойцов, цель и занятость отрядов.")

    def draw(self):
        self.send(22)
        print("\n  Город @    Противник M    Ресурс R    Восстановление ·")
        visible = expedition.available(self.db)
        print("       " + " ".join(f"{x:3}" for x in range(8,27)))
        for y in range(15,19):
            cells = []
            for x in range(8,27):
                p = x,y
                symbol = "."
                if p == expedition.HOME:
                    symbol = "@"
                elif p in visible:
                    kind, lv, _, _ = expedition.REGION[p]
                    symbol = ("M" if kind == expedition.MONSTER else "R") + str(lv)
                elif p in expedition.REGION:
                    symbol = "·"
                cells.append(symbol.rjust(3))
            print(f"  y={y} " + " ".join(cells))
        print("  Ряды ресурсов с 15 по 18 — еда, дерево, уголь, железо.")
        active, = self.db.execute("SELECT count FROM troops WHERE unit=10100").fetchone()
        injured, treating = self.db.execute("SELECT wounds,treating FROM patients WHERE unit=10100").fetchone()
        wins, losses, gathered, healed = self.db.execute(
            "SELECT wins,losses,gathered,healed FROM campaign").fetchone()
        print(f"\n  В городе {active}    Ранены {injured}    Лечатся {treating}    Вылечено {healed}")
        print(f"  Победы {wins}    Поражения {losses}    Собрано {gathered}")
        for mid,x,y,end in self.db.execute("SELECT id,x,y,back FROM marches"):
            print(f"  Отряд {mid} → ({x}, {y})   до возвращения {max(0,end-int(time.time()))} с")

    def command(self, text):
        fields = text.split()
        if not fields:
            return
        args = [int(n) for n in fields[1:]]
        if any(n < 0 or n > 10000 for n in args):
            raise ValueError("Ожидается число от 0 до 10000.")
        if fields[0] == "1" and len(args)==1:
            self.send(2251, {0:10100, 1:args[0], 2:True})
            self.send(2252, {0:b"\x04"+(321).to_bytes(4,"little")})
        elif fields[0] == "2" and len(args)==3:
            x,y,n = args
            kind = expedition.REGION.get((x,y), (0,))[0]
            if kind not in (2,3):
                raise ValueError("Укажи координаты M или R.")
            group = wire.message({0:b"", 1:hospital.pairs([(10100,n)])})
            self.send(5701, {0:3 if kind==3 else 4, 1:expedition.pt((x,y)), 2:group})
        elif fields[0] == "3" and len(args)==1:
            self.send(2351, {0:hospital.pairs([(10100,args[0])]), 1:True})
        elif fields[0] == "4" and len(args)==1:
            self.send(5702, {0:args[0]})
        else:
            raise ValueError("Используй номер команды и параметры через пробел.")


def main():
    console = Console(Path("region-save"))
    try:
        print("GuestWorld / Регион 1     Сохранение в region-save")
        while True:
            console.draw()
            print("\n  1 30          Подготовить 30 бойцов")
            print("  2 17 17 20    Отправить 20 бойцов на клетку x=17 y=17")
            print("  3 2           Вылечить двоих")
            print("  4 1           Отозвать отряд 1")
            print("  Enter         Обновить карту        0   Выйти")
            line = input("\n  > ").strip()
            if line == "0":
                break
            try:
                console.command(line)
            except ValueError as exc:
                print(exc)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        console.guest.close()


if __name__ == "__main__":
    main()
