
import os
import random
import re
import time

try:
    import requests
except ImportError:
    requests = None

BOARD_SIZE = 10
FLEET = (4, 3, 3, 2, 2, 2, 1, 1, 1, 1)

WATER = "~"
SHIP = "#"
MISS = "o"
HIT = "x"
SUNK = "X"

EXTRA_SHOT_ON_HIT = True


class Ship:
    def __init__(self, cells):
        self.cells = tuple(cells)
        self.hits = set()

    @property
    def size(self):
        return len(self.cells)

    @property
    def is_sunk(self):
        return len(self.hits) == self.size

    def register_hit(self, cell):
        self.hits.add(cell)


class Board:
    def __init__(self, size=BOARD_SIZE):
        self.size = size
        self.grid = []
        self.ships = []
        self.reset()

    def reset(self):
        self.grid = [[WATER for _ in range(self.size)] for _ in range(self.size)]
        self.ships = []

    def inside(self, y, x):
        return 0 <= y < self.size and 0 <= x < self.size

    def ship_at(self, y, x):
        for ship in self.ships:
            if (y, x) in ship.cells:
                return ship
        return None

    def _area_is_free(self, cells):
        for y, x in cells:
            if not self.inside(y, x):
                return False
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if self.inside(ny, nx) and self.grid[ny][nx] == SHIP:
                        return False
        return True

    def place_ship(self, y, x, length, horizontal):
        if horizontal:
            cells = [(y, x + i) for i in range(length)]
        else:
            cells = [(y + i, x) for i in range(length)]

        if not self._area_is_free(cells):
            return False

        ship = Ship(cells)
        self.ships.append(ship)
        for cy, cx in cells:
            self.grid[cy][cx] = SHIP
        return True

    def _place_lengths_random(self, lengths):
        for length in lengths:
            options = []
            for horizontal in (True, False):
                for y in range(self.size):
                    for x in range(self.size):
                        if horizontal:
                            cells = [(y, x + i) for i in range(length)]
                        else:
                            cells = [(y + i, x) for i in range(length)]
                        if self._area_is_free(cells):
                            options.append((y, x, horizontal))

            if not options:
                return False

            y, x, horizontal = random.choice(options)
            self.place_ship(y, x, length, horizontal)

        return True

    def place_fleet_random(self, fleet=FLEET):
        lengths = tuple(sorted(fleet, reverse=True))
        for _ in range(300):
            self.reset()
            if self._place_lengths_random(lengths):
                return True
        raise RuntimeError("Не вдалося випадково розставити флот")

    def shoot(self, y, x):
        if not self.inside(y, x):
            return "invalid", None

        value = self.grid[y][x]
        if value in (MISS, HIT):
            return "repeat", None

        if value == SHIP:
            ship = self.ship_at(y, x)
            ship.register_hit((y, x))
            self.grid[y][x] = HIT
            return ("sunk" if ship.is_sunk else "hit"), ship

        self.grid[y][x] = MISS
        return "miss", None

    def all_sunk(self):
        return bool(self.ships) and all(ship.is_sunk for ship in self.ships)

    def render_lines(self, hide_ships=False):
        lines = ["    " + "".join(f"{x:2d}" for x in range(self.size))]

        for y in range(self.size):
            row = []
            for x in range(self.size):
                value = self.grid[y][x]

                if value == HIT:
                    ship = self.ship_at(y, x)
                    value = SUNK if (ship and ship.is_sunk) else HIT
                elif value == SHIP and hide_ships:
                    value = WATER

                row.append(f" {value}")

            lines.append(f"{y:2d}  " + "".join(row))

        return lines

    def fleet_summary(self):
        alive = {}
        for ship in self.ships:
            if not ship.is_sunk:
                alive[ship.size] = alive.get(ship.size, 0) + 1

        if not alive:
            return "флот знищено"

        parts = [f"{size}x{alive[size]}" for size in sorted(alive, reverse=True)]
        return "залишилось: " + ", ".join(parts)


class BattleshipAI:
    def __init__(self, size=BOARD_SIZE):
        self.size = size
        self.shots = set()

    def _inside(self, y, x):
        return 0 <= y < self.size and 0 <= x < self.size

    def _is_unknown(self, y, x):
        return self._inside(y, x) and (y, x) not in self.shots

    def choose_shot(self):
        cells = [
            (y, x)
            for y in range(self.size)
            for x in range(self.size)
            if self._is_unknown(y, x)
        ]
        return random.choice(cells) if cells else None

    def update(self, y, x):
        self.shots.add((y, x))


FALLBACK_API_KEY = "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"


def load_api_key():
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if key:
        return key

    key_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".openrouter_key")
    try:
        with open(key_file, encoding="utf-8") as file:
            return file.read().strip()
    except OSError:
        pass

    return FALLBACK_API_KEY


class LLMAdvisor:
    MAX_FAILURES = 3

    def __init__(self, api_key, model=None):
        self.api_key = api_key
        self.model = model or os.getenv("OPENROUTER_MODEL", "openrouter/auto")
        self.failures = 0

    @property
    def available(self):
        return (
            bool(self.api_key)
            and requests is not None
            and self.failures < self.MAX_FAILURES
        )

    def suggest(self, ai, board):
        if not self.available:
            return None

        available = [
            (y, x)
            for y in range(board.size)
            for x in range(board.size)
            if ai._is_unknown(y, x)
        ]
        if not available:
            return None

        history = []
        for y, x in sorted(ai.shots):
            value = board.grid[y][x]
            if value == MISS:
                status = "MISS"
            elif value == HIT:
                ship = board.ship_at(y, x)
                status = "SUNK" if (ship and ship.is_sunk) else "HIT"
            else:
                status = "UNKNOWN"
            history.append(f"({y},{x}) {status}")

        prompt = f"""You are playing Battleship on a {board.size}x{board.size} board.
Rows (y) and columns (x) are numbered from 0 to {board.size - 1}.
You are the AI. Find and sink all player ships.

Previous shots:
{", ".join(history) if history else "none"}

Available cells (you MUST choose one of these):
{", ".join(f"({y},{x})" for y, x in available)}

Rules:
1. Never choose a cell that is not in the available list.
2. If there are HIT cells that are not SUNK, prefer cells next to them.
3. Return ONLY one coordinate in the format: y,x
"""
        try:
            response = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                },
                timeout=30,
            )
            response.raise_for_status()
            answer = response.json()["choices"][0]["message"]["content"]
        except Exception as error:
            self._fail(f"LLM недоступний ({error})")
            return None

        valid = set(available)
        for match in re.finditer(r"\(?\s*(\d+)\s*,\s*(\d+)\s*\)?", answer):
            y, x = int(match.group(1)), int(match.group(2))
            if (y, x) in valid:
                self.failures = 0
                return y, x

        self._fail("LLM повернув некоректну відповідь")
        return None

    def _fail(self, message):
        self.failures += 1
        print(f"\n{message}. Використовую локальний AI.")
        if self.failures >= self.MAX_FAILURES:
            print("LLM вимкнено до кінця гри.")


def parse_coordinates(text, size):
    normalized = text.replace(",", " ").replace(";", " ").strip()
    parts = normalized.split()
    if len(parts) != 2:
        return None

    try:
        y, x = int(parts[0]), int(parts[1])
    except ValueError:
        return None

    if not (0 <= y < size and 0 <= x < size):
        return None

    return y, x


def show_board(board, title, hide_ships=False):
    print(f"\n{title}")
    for line in board.render_lines(hide_ships):
        print(line)


def show_two_boards(player_board, enemy_board, reveal_enemy=False):
    left = player_board.render_lines(hide_ships=False)
    right = enemy_board.render_lines(hide_ships=not reveal_enemy)
    left_title = "ВАШЕ ПОЛЕ"
    right_title = "ПОЛЕ AI"
    left_info = player_board.fleet_summary()
    right_info = enemy_board.fleet_summary()
    width = max(
        [len(line) for line in left]
        + [len(left_title), len(left_info)]
    ) + 4

    print("\n" + "=" * (width + len(right[0])))

    print(f"{left_title:<{width}}{right_title}")
    print(f"{left_info:<{width}}{right_info}")

    for left_line, right_line in zip(left, right):
        print(f"{left_line:<{width}}{right_line}")

    print("=" * (width + len(right[0])))


def format_lengths(lengths):
    counts = {}
    for length in lengths:
        counts[length] = counts.get(length, 0) + 1
    parts = [f"{length}x{counts[length]}" for length in sorted(counts, reverse=True)]
    return ", ".join(parts)


def manual_placement(board):
    lengths = list(FLEET)

    while lengths:
        length = lengths[0]
        show_board(board, "Розстановка кораблів")
        print(f"\nСтавимо {length}-палубний корабель. Залишилось: {format_lengths(lengths)}")
        print("Формат: y x h  (горизонтально) або y x v  (вертикально)")
        print("Команда 'auto' — розставити весь флот випадково.")

        raw = input("> ").strip().lower()

        if raw == "auto":
            board.place_fleet_random()
            print("Флот розставлено випадково.")
            return

        parts = raw.replace(",", " ").split()
        if len(parts) != 3 or parts[2] not in ("h", "v"):
            print("Потрібно ввести: y x h  або  y x v. Наприклад: 3 4 h")
            continue

        try:
            y, x = int(parts[0]), int(parts[1])
        except ValueError:
            print("Координати мають бути числами від 0 до 9.")
            continue

        if not board.place_ship(y, x, length, parts[2] == "h"):
            print("Сюди не можна поставити корабель: вихід за межі або дотик до іншого.")
            continue

        lengths.pop(0)

    show_board(board, "Ваш флот:")
    print("Розстановку завершено.")


def setup_player_board():
    board = Board()
    print("\nЯк розставити ваші кораблі?")
    print("1 — вручну")
    print("2 — автоматично")
    choice = input("Ваш вибір [2]: ").strip()

    if choice == "1":
        manual_placement(board)
    else:
        board.place_fleet_random()
        show_board(board, "Ваш флот (автоматична розстановка):")

    return board


class Game:
    def __init__(self, player_board, use_llm=False):
        self.player = player_board
        self.enemy = Board()
        self.enemy.place_fleet_random()
        self.ai = BattleshipAI()
        self.llm = LLMAdvisor(load_api_key()) if use_llm else None
        self.extra_shot = EXTRA_SHOT_ON_HIT
        self.stats = {
            "player_shots": 0,
            "player_hits": 0,
            "ai_shots": 0,
            "ai_hits": 0,
        }

    def render(self, reveal_enemy=False):
        show_two_boards(self.player, self.enemy, reveal_enemy=reveal_enemy)

    def _report(self, who, result, ship, y, x):
        if result == "miss":
            print(f"{who}: ({y}, {x}) — промах.")
        elif result == "hit":
            print(f"{who}: ({y}, {x}) — влучання!")
        elif result == "sunk":
            print(f"{who}: ({y}, {x}) — {ship.size}-палубний корабель знищено!")

    def _print_stats(self):
        player_shots = self.stats["player_shots"]
        ai_shots = self.stats["ai_shots"]
        player_accuracy = (
            self.stats["player_hits"] / player_shots * 100 if player_shots else 0
        )
        ai_accuracy = self.stats["ai_hits"] / ai_shots * 100 if ai_shots else 0

        print("\nСтатистика:")
        print(
            f"  Ви:  пострілів {player_shots}, влучань {self.stats['player_hits']} "
            f"({player_accuracy:.1f}%)"
        )
        print(
            f"  AI:  пострілів {ai_shots}, влучань {self.stats['ai_hits']} "
            f"({ai_accuracy:.1f}%)"
        )

    def _ask_player_shot(self):
        while True:
            raw = input("Ваш постріл (y x, 0..9; q — вихід): ").strip()

            if raw.lower() in ("q", "quit", "exit", "вихід"):
                return None

            coords = parse_coordinates(raw, self.enemy.size)
            if coords is None:
                print("Некоректні координати. Приклад: 3 5")
                continue

            y, x = coords
            if self.enemy.grid[y][x] in (MISS, HIT):
                print("Ви вже стріляли в цю клітинку. Виберіть іншу.")
                continue

            return y, x

    def _player_turn(self):
        while True:
            coords = self._ask_player_shot()
            if coords is None:
                return None

            y, x = coords
            result, ship = self.enemy.shoot(y, x)
            if result in ("repeat", "invalid"):
                continue

            self.stats["player_shots"] += 1
            if result in ("hit", "sunk"):
                self.stats["player_hits"] += 1

            self._report("Ви", result, ship, y, x)

            if self.enemy.all_sunk():
                return True

            if not (self.extra_shot and result in ("hit", "sunk")):
                return False

            print("Влучання! У вас додатковий постріл.")
            self.render()

    def _ai_turn(self):
        while True:
            print("\nAI думає...")
            time.sleep(0.4)

            shot = None
            if self.llm is not None and self.llm.available:
                shot = self.llm.suggest(self.ai, self.player)

            if shot is None:
                shot = self.ai.choose_shot()

            if shot is None:
                return False

            y, x = shot
            result, ship = self.player.shoot(y, x)

            if result in ("repeat", "invalid"):
                self.ai.shots.add((y, x))
                continue

            self.ai.update(y, x)
            self.stats["ai_shots"] += 1
            if result in ("hit", "sunk"):
                self.stats["ai_hits"] += 1

            self._report("AI", result, ship, y, x)

            if self.player.all_sunk():
                return True

            if not (self.extra_shot and result in ("hit", "sunk")):
                return False

            print("AI влучив і стріляє ще раз.")
            self.render()

    def play(self):
        print("\nГра почалася! Стріляйте по полю AI.")

        while True:
            self.render()

            player_result = self._player_turn()
            if player_result is None:
                return None
            if player_result:
                self.render()
                print("\n*** ПЕРЕМОГА! Ви знищили весь флот AI. ***")
                self._print_stats()
                return "win"

            if self._ai_turn():
                self.render(reveal_enemy=True)
                print("\n*** ПОРАЗКА. AI знищив ваш флот. ***")
                self._print_stats()
                return "lose"


def choose_mode():
    while True:
        print("\n=== МОРСЬКИЙ БІЙ ===")
        print("1 — випадковий AI")
        print("2 — LLM AI через OpenRouter (потрібен ключ)")
        print("0 — вихід")

        choice = input("Ваш вибір: ").strip()

        if choice == "0":
            return None
        if choice in ("1", "2"):
            use_llm = choice == "2"

            if use_llm:
                key = load_api_key()
                if requests is None:
                    print("\nLLM недоступний: не встановлено бібліотеку requests.")
                    print("Встановіть її командою: pip install requests")
                    print("Буде використано випадковий AI.\n")
                    use_llm = False
                elif not key:
                    print("\nLLM недоступний: не знайдено ключ OpenRouter.")
                    print("Задайте OPENROUTER_API_KEY або створіть файл .openrouter_key.")
                    print("Буде використано випадковий AI.\n")
                    use_llm = False

            return use_llm

        print("Невідомий пункт меню.")
def main():
    print("МОРСЬКИЙ БІЙ")

    while True:
        use_llm = choose_mode()
        if use_llm is None:
            print("До побачення!")
            return

        player_board = setup_player_board()
        game = Game(player_board, use_llm=use_llm)

        result = game.play()
        if result is None:
            print("Гру завершено гравцем.")
            return

        answer = input("\nГрати ще раз? (т/н) [т]: ").strip().lower()
        if answer in ("н", "n", "no", "ні", "0"):
            print("Дякую за гру!")
            return


if __name__ == "__main__":
    main()