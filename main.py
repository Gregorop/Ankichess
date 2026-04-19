import os
import chess
import chess.svg
from stockfish import Stockfish
import cairosvg
import hashlib
import pickle
from PIL import Image
import io

# ========== НАСТРОЙКИ ==========
STOCKFISH_PATH = "stockfish.exe"
ANKI_MEDIA_COLLECTION = (
    r"C:\Users\opyegor\AppData\Roaming\Anki2\egorka\collection.media"
)
ANKI_OUTPUT_FILE = "chess_cards.txt"
BACKUP_FILE = "chess_backup.pkl"

MAX_ITERATIONS = 30
TOP_BLACK_MOVES = 5
ADVANTAGE_LIMIT = 3.0

# Новая структура: для каждого номера хода белых список приоритетных ходов
WHITE_PRIORITY_MOVES = {
    1: ["g1f3"],                    # 1. Nf3
    2: ["d2d3"],                    # 2. d3
    3: ["g2g3"],                    # 3. g3
    4: ["f1g2"],                    # 4. Bg2
    5: ["e1g1"],                    # 5. O-O
    6: ["b1d2"],                    # 6. Nbd2
    7: ["e2e4"],                    # 7. e4
    8: ["c2c3","Re1"],              # 
}

# Порог ухудшения для разных этапов игры
# (номер хода: максимальное ухудшение в пешках)
ADVANTAGE_THRESHOLDS = {
    1: 3.0,   # 1-7 ходы: можно ухудшиться на 3 пешки
    2: 3.0,
    3: 3.0,
    4: 3.0,
    5: 3.0,
    6: 3.0,
    7: 3.0,
    # Начиная с 8 хода: максимум 1 пешка ухудшения
    8: 1.0,
    9: 1.0,
    10: 1.0,
    11: 1.0,
    12: 1.0,
    13: 1.0,
    14: 1.0,
    15: 1.0,
    16: 1.0,
    17: 1.0,
    18: 1.0,
}
# ================================


sf = Stockfish(path=STOCKFISH_PATH, depth=15, parameters={"Threads": 2, "Hash": 256})


def uci_to_san(board, move_uci):
    move = chess.Move.from_uci(move_uci)
    return board.san(move)


def best_moves_from_position(fen, top_n=5):
    sf.set_fen_position(fen)
    moves = sf.get_top_moves(top_n)

    result = []
    for m in moves:
        if m and m["Move"]:
            result.append((m["Move"], m["Centipawn"]))
    return result


def get_best_priority_move(fen, white_move_num, best_move, best_eval):
    """
    Выбирает лучший ход из приоритетных для данного номера хода.
    Возвращает (move, eval, is_priority_used)
    """
    if white_move_num not in WHITE_PRIORITY_MOVES:
        return best_move, best_eval, False
    
    priority_moves = WHITE_PRIORITY_MOVES[white_move_num]
    board = chess.Board(fen)
    
    # Получаем порог ухудшения для этого хода
    threshold = ADVANTAGE_THRESHOLDS.get(white_move_num, 1.0)
    
    best_priority_move = None
    best_priority_eval = -float('inf')
    
    for move_uci in priority_moves:
        move = chess.Move.from_uci(move_uci)
        
        # Проверяем, легален ли ход
        if move not in board.legal_moves:
            continue
        
        # Делаем ход и смотрим оценку
        board_copy = board.copy()
        board_copy.push(move)
        sf.set_fen_position(board_copy.fen())
        
        eval_obj = sf.get_evaluation()
        
        if eval_obj["type"] == "cp":
            raw_eval = eval_obj["value"] / 100
            # Инвертируем знак (оценка дана для чёрных)
            move_eval = -raw_eval
        else:
            # Мат
            move_eval = -100 if eval_obj["value"] > 0 else 100
        
        # Проверяем, не слишком ли плох ход
        worsening = best_eval - move_eval
        
        if worsening <= threshold:
            # Ход приемлем, выбираем лучший по оценке
            if move_eval > best_priority_eval:
                best_priority_eval = move_eval
                best_priority_move = move_uci
    
    if best_priority_move:
        return best_priority_move, best_priority_eval, True
    else:
        # Нет приемлемого приоритетного хода, используем лучший ход движка
        return best_move, best_eval, False


def get_white_move(fen, white_move_num):
    sf.set_fen_position(fen)
    top_moves = sf.get_top_moves(1)

    if not top_moves or top_moves[0]["Centipawn"] is None:
        return None, None, False

    best_move = top_moves[0]["Move"]
    best_eval = top_moves[0]["Centipawn"] / 100
    
    # Пытаемся выбрать лучший приоритетный ход
    return get_best_priority_move(fen, white_move_num, best_move, best_eval)


def get_normalized_fen(fen):
    """Нормализует FEN: оставляет только позицию фигур и права на рокировку"""
    parts = fen.split()
    # Оставляем: позицию фигур, чей ход (всегда белых для наших позиций), рокировку
    # Убираем: битое поле, полуходы, полные ходы
    normalized = f"{parts[0]} {parts[1]} {parts[2]}"
    return normalized


def board_to_png(fen, filename):
    board = chess.Board(fen)
    
    svg = chess.svg.board(
        board=board, 
        size=400,
        fill=dict(light="#f0d9b5", dark="#b58863")
    )
    
    png_data = cairosvg.svg2png(bytestring=svg.encode("utf-8"))
    img = Image.open(io.BytesIO(png_data))
    
    # Keep 100x100 (still 16x reduction from 400x400)
    img_balanced = img.resize((100, 100), Image.Resampling.LANCZOS)
    
    output = io.BytesIO()
    # Use palette mode for even smaller files
    img_balanced.convert('P', palette=Image.ADAPTIVE).save(
        output, format='PNG', optimize=True, compress_level=9
    )
    
    path = os.path.join(ANKI_MEDIA_COLLECTION, filename)
    with open(path, "wb") as f:
        f.write(output.getvalue())
    
    return filename


def save_card_to_anki(card_data):
    # Используем нормализованную FEN для уникальности
    norm_fen = get_normalized_fen(card_data["fen_after_black"])
    img_filename = f"chess_{hashlib.md5(norm_fen.encode()).hexdigest()[:10]}.png"
    board_to_png(card_data["fen_after_black"], img_filename)

    question = f'<img src="{img_filename}">'
    answer = f'<div style="font-size:24px;"><b>{card_data["white_san"]}</b></div>'

    # Создаем теги: цвет игрока (white) и номер хода
    move_number = card_data.get("move_number", "1")
    tags = f"white move_{move_number}"

    # Формат для Anki: поле1\tполе2\tполе3\t...\tтеги
    with open(ANKI_OUTPUT_FILE, "a", encoding="utf-8") as f:
        f.write(f"{norm_fen}\t{question}\t{answer}\t{tags}\n")


def analyze_position(current_fen, iteration, white_move_num, seen_black_positions):
    print(f"\n[Итерация {iteration}] {current_fen[:50]}...")

    black_moves = best_moves_from_position(current_fen, TOP_BLACK_MOVES)
    results = []

    for idx, (black_move, _) in enumerate(black_moves, 1):
        board = chess.Board(current_fen)

        try:
            board.push(chess.Move.from_uci(black_move))
        except:
            continue

        fen_after_black = board.fen()
        normalized_fen_after_black = get_normalized_fen(fen_after_black)

        if normalized_fen_after_black in seen_black_positions:
            continue

        seen_black_positions.add(normalized_fen_after_black)

        white_reply, white_eval, is_priority = get_white_move(
            fen_after_black, white_move_num
        )

        if white_reply is None:
            continue

        board.push(chess.Move.from_uci(white_reply))
        final_fen = board.fen()

        board_before_black = chess.Board(current_fen)
        black_san = uci_to_san(board_before_black, black_move)
        board_before_black.push_uci(black_move)
        white_san = uci_to_san(board_before_black, white_reply)

        # Определяем номер хода (белые ходят первыми)
        move_number = white_move_num

        results.append(
            {
                "black_move": black_move,
                "white_reply": white_reply,
                "fen_before_black": current_fen,
                "fen_final": final_fen,
                "advantage": white_eval,
                "black_san": black_san,
                "white_san": white_san,
                "fen_after_black": fen_after_black,
                "move_number": move_number,
                "is_priority": is_priority,  # Добавляем флаг приоритетного хода
            }
        )

    return results


def save_backup(
    iteration,
    current_positions,
    visited,
    seen_black_positions,
    total_cards,
    processed_positions=None,
):
    """Сохраняет текущее состояние для продолжения позже"""
    # Преобразуем seen_black_positions в список для сериализации
    seen_black_list = list(seen_black_positions) if seen_black_positions else []

    backup_data = {
        "iteration": iteration,
        "current_positions": current_positions,
        "visited": visited,
        "seen_black_positions": seen_black_list,
        "total_cards": total_cards,
        "processed_positions": processed_positions if processed_positions else [],
    }

    with open(BACKUP_FILE, "wb") as f:
        pickle.dump(backup_data, f)

    print(
        f"\n✅ Бэкап сохранён: итерация {iteration}, позиций {len(current_positions)}, карточек {total_cards}"
    )


def load_backup():
    """Загружает бэкап если существует"""
    if not os.path.exists(BACKUP_FILE):
        return None

    try:
        with open(BACKUP_FILE, "rb") as f:
            backup_data = pickle.load(f)
        # Восстанавливаем set из списка
        if "seen_black_positions" in backup_data and isinstance(
            backup_data["seen_black_positions"], list
        ):
            backup_data["seen_black_positions"] = set(
                backup_data["seen_black_positions"]
            )
        else:
            backup_data["seen_black_positions"] = set()

        print(
            f"📦 Найден бэкап: итерация {backup_data['iteration']}, "
            f"позиций {len(backup_data['current_positions'])}, "
            f"карточек {backup_data['total_cards']}"
        )
        return backup_data
    except Exception as e:
        print(f"❌ Ошибка загрузки бэкапа: {e}")
        return None


def clear_backup():
    """Удаляет файл бэкапа после успешного завершения"""
    if os.path.exists(BACKUP_FILE):
        os.remove(BACKUP_FILE)
        print("🗑️ Бэкап удалён")


def main():
    print("=== ГЕНЕРАТОР ШАХМАТНЫХ КАРТОЧЕК ===\n")

    # Вопрос о старте
    backup = load_backup()
    start_from_backup = False

    if backup:
        choice = input("Найден бэкап! Начать с него? (y/n): ").lower()
        if choice == "y":
            start_from_backup = True

    if start_from_backup:
        # Загружаем состояние из бэкапа
        iteration = backup["iteration"]
        current_positions = backup["current_positions"]
        visited = backup["visited"]
        seen_black_positions = backup["seen_black_positions"]
        total_cards = backup["total_cards"]
        processed_positions = backup.get("processed_positions", [])

        print(
            f"\n▶️ Продолжаем с итерации {iteration}, позиций для обработки: {len(current_positions)}"
        )
        print(f"📊 Уже обработано позиций в этой итерации: {len(processed_positions)}")

        # Открываем файл для добавления (не перезаписываем)
        if not os.path.exists(ANKI_OUTPUT_FILE):
            open(ANKI_OUTPUT_FILE, "w", encoding="utf-8").close()
    else:
        # Начинаем с начала
        print("▶️ Начинаем с нуля")

        start_board = chess.Board()
        start_board.push_san("Nf3")
        current_fen = start_board.fen()

        open(ANKI_OUTPUT_FILE, "w", encoding="utf-8").close()

        visited = set()
        # Нормализуем FEN для visited
        visited.add(get_normalized_fen(chess.Board(current_fen).fen()))

        current_positions = [(current_fen, 2)]
        seen_black_positions = set()
        total_cards = 0
        iteration = 0
        processed_positions = []

    # Основной цикл
    for iteration in range(iteration, MAX_ITERATIONS):
        print(f"\n{'='*50}")
        print(
            f"ИТЕРАЦИЯ {iteration+1} (ход белых №{current_positions[0][1] if current_positions else '?'})"
        )
        print(f"{'='*50}")

        # Если мы не восстанавливаем из бэкапа или восстанавливаем но без processed_positions
        if not start_from_backup or iteration != backup.get("iteration", -1):
            processed_positions = []
            next_positions = []
        else:
            # Восстанавливаем из бэкапа
            next_positions = []
            start_from_backup = False  # Сбрасываем флаг после восстановления

        # Сохраняем бэкап перед началом итерации
        save_backup(
            iteration,
            current_positions,
            visited,
            seen_black_positions,
            total_cards,
            processed_positions,
        )

        count_to_backup = 0
        for idx, (fen, white_move_num) in enumerate(current_positions, 1):
            # Пропускаем уже обработанные позиции при восстановлении
            if (fen, white_move_num) in processed_positions:
                print(
                    f"\n--- Пропускаем уже обработанную позицию {idx}/{len(current_positions)} ---"
                )
                continue

            print(
                f"\n--- Обработка позиции {idx}/{len(current_positions)} (ход белых №{white_move_num}) ---"
            )

            cards = analyze_position(
                fen, iteration + 1, white_move_num, seen_black_positions
            )

            for card in cards:
                # Сохраняем карточку ТОЛЬКО если это НЕ приоритетный ход
                if not card["is_priority"]:
                    save_card_to_anki(card)
                    total_cards += 1
                    print(
                        f"  ✅ Карточка сохранена: {card['black_san']} → {card['white_san']} (оценка: {card['advantage']:.2f})"
                    )
                else:
                    print(
                        f"  ⏭️ Приоритетный ход, карточка НЕ сохранена: {card['black_san']} → {card['white_san']} (приоритетный ход №{white_move_num})"
                    )

                # Позицию считаем дальше в любом случае (и для приоритетных, и для обычных ходов)
                if card["advantage"] < ADVANTAGE_LIMIT:
                    board = chess.Board(card["fen_final"])
                    normalized_final = get_normalized_fen(board.fen())

                    if normalized_final not in visited:
                        visited.add(normalized_final)
                        next_positions.append((card["fen_final"], white_move_num + 1))

            # Отмечаем текущую позицию как обработанную
            processed_positions.append((fen, white_move_num))

            # Сохраняем бэкап ПОСЛЕ КАЖДОЙ 25 обработанной позиции
            if count_to_backup % 25 == 0:
                count_to_backup = 0
                save_backup(
                    iteration,
                    current_positions,
                    visited,
                    seen_black_positions,
                    total_cards,
                    processed_positions,
                )
                print(f"💾 Бэкап сохранён после позиции {idx}/{len(current_positions)}")
            count_to_backup += 1

        current_positions = next_positions

        if not current_positions:
            print(f"\n✨ Нет новых позиций для обработки на итерации {iteration+1}")
            break

        print(f"\n📈 На следующую итерацию переходит {len(current_positions)} позиций")

    # Сохраняем финальный бэкап и удаляем временный
    save_backup(
        iteration + 1, current_positions, visited, seen_black_positions, total_cards
    )
    clear_backup()

    print("\n" + "=" * 50)
    print("✅ ГОТОВО!")
    print(f"📊 Создано карточек: {total_cards}")
    print(f"📁 Файл с карточками: {ANKI_OUTPUT_FILE}")
    print(f"🖼️ Изображения сохранены в: {ANKI_MEDIA_COLLECTION}")
    print("=" * 50)


if __name__ == "__main__":
    main()