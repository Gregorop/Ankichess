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
ANKI_OUTPUT_FILE = "chess_cards_black.txt"
BACKUP_FILE = "chess_backup_black.pkl"

MAX_ITERATIONS = 30
TOP_WHITE_MOVES = 5
ADVANTAGE_LIMIT = 3.0

# Фиксированные симметричные ходы черных (в ответ на ходы белых)
# Первый ход черных всегда Nf6, затем d6, затем g6
BLACK_PRIORITY_MOVES = [
    "d7d6",  # d7-d6 (симметрично d2d3)
    "g8f6",  # Ng8-f6 (симметрично g1f3)
    "g7g6",  # g7-g6 (симметрично g2g3)
    "f8g7",  # Bf8-g7 (симметрично f1g2)
    "e8g8",  # O-O (симметрично e1g1 - короткая рокировка)
    "b8d7",  # Nb8-d7 (симметрично b1d2)
    "e7e5",  # e7-e5 (симметрично e2e4)
]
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


def get_black_move(fen, black_move_num):
    sf.set_fen_position(fen)
    top_moves = sf.get_top_moves(1)

    if not top_moves or top_moves[0]["Centipawn"] is None:
        return None, None, False

    best_move = top_moves[0]["Move"]
    best_eval_white_perspective = (
        top_moves[0]["Centipawn"] / 100
    )  # оценка с точки зрения белых

    if black_move_num > len(BLACK_PRIORITY_MOVES):
        return best_move, -best_eval_white_perspective, False

    desired_move = BLACK_PRIORITY_MOVES[black_move_num - 1]

    board = chess.Board(fen)
    move = chess.Move.from_uci(desired_move)

    if move not in board.legal_moves:
        return best_move, best_eval_white_perspective, False

    board.push(move)
    sf.set_fen_position(board.fen())

    eval_obj = sf.get_evaluation()

    if eval_obj["type"] == "cp":
        raw_eval = eval_obj["value"] / 100  # всё ещё с точки зрения белых
        move_eval_black_perspective = -raw_eval  # конвертируем в точку зрения черных
    else:
        move_eval_black_perspective = -100 if eval_obj["value"] > 0 else 100

    # Правильное вычисление ухудшения:
    # Нужно привести обе оценки к одной перспективе (например, к перспективе белых)
    # Или к перспективе черных - но тогда знаки должны совпадать

    # Приводим best_eval к перспективе черных:
    best_eval_black_perspective = -best_eval_white_perspective

    # Теперь worsening - насколько позиция стала хуже для черных
    # (если положительное - черные ухудшили свою позицию)
    worsening = best_eval_black_perspective - move_eval_black_perspective

    # ИЛИ проще: сравниваем оценку для черных до и после
    # worsening = (стало_лучше_для_черных) - (было_лучше_для_черных)
    # Если worsening > 0, значит черные ухудшили позицию

    if worsening > 3:  # черные ухудшили позицию больше чем на 3 пешки
        return best_move, best_eval_white_perspective, False

    return desired_move, move_eval_black_perspective, True


def get_normalized_fen(fen):
    """Нормализует FEN: оставляет только позицию фигур и права на рокировку"""
    parts = fen.split()
    normalized = f"{parts[0]} {parts[1]} {parts[2]}"
    return normalized


def board_to_png(fen, filename):
    board = chess.Board(fen)
    # orientation=chess.BLACK - переворачивает доску (чёрные снизу)
    svg = chess.svg.board(
        board=board, 
        size=400, 
        orientation=chess.BLACK,
        fill=dict(light="#f0d9b5", dark="#b58863")  # Lichess стиль
    )
    png_data = cairosvg.svg2png(bytestring=svg.encode("utf-8"))
    
    # Сжатие изображения
    img = Image.open(io.BytesIO(png_data))
    img_balanced = img.resize((100, 100), Image.Resampling.LANCZOS)  # Уменьшаем в 16 раз
    
    output = io.BytesIO()
    img_balanced.convert('P', palette=Image.ADAPTIVE).save(
        output, format='PNG', optimize=True, compress_level=9
    )
    
    path = os.path.join(ANKI_MEDIA_COLLECTION, filename)
    with open(path, "wb") as f:
        f.write(output.getvalue())
    
    return filename


def save_card_to_anki(card_data):
    # Используем нормализованную FEN для уникальности
    norm_fen = get_normalized_fen(card_data["fen_after_white"])
    img_filename = f"chess_black_{hashlib.md5(norm_fen.encode()).hexdigest()[:10]}.png"
    board_to_png(card_data["fen_after_white"], img_filename)

    question = f'<img src="{img_filename}">'
    answer = f'<div style="font-size:24px;"><b>{card_data["black_san"]}</b></div>'

    # Создаем теги: цвет игрока (black) и номер хода
    move_number = card_data.get("move_number", "1")
    tags = f"black move_{move_number}"

    with open(ANKI_OUTPUT_FILE, "a", encoding="utf-8") as f:
        f.write(f"{norm_fen}\t{question}\t{answer}\t{tags}\n")


def analyze_position(current_fen, iteration, black_move_num, seen_white_positions):
    print(f"\n[Итерация {iteration}] {current_fen[:50]}...")

    # Белые ходят первыми, получаем их лучшие ходы
    white_moves = best_moves_from_position(current_fen, TOP_WHITE_MOVES)
    results = []

    for idx, (white_move, _) in enumerate(white_moves, 1):
        board = chess.Board(current_fen)

        try:
            board.push(chess.Move.from_uci(white_move))
        except:
            continue

        fen_after_white = board.fen()
        normalized_fen_after_white = get_normalized_fen(fen_after_white)

        if normalized_fen_after_white in seen_white_positions:
            continue

        seen_white_positions.add(normalized_fen_after_white)

        # Черные отвечают фиксированным ходом
        black_reply, black_eval, is_priority = get_black_move(
            fen_after_white, black_move_num
        )

        if black_reply is None:
            continue

        board.push(chess.Move.from_uci(black_reply))
        final_fen = board.fen()

        board_before_white = chess.Board(current_fen)
        white_san = uci_to_san(board_before_white, white_move)
        board_before_white.push_uci(white_move)
        black_san = uci_to_san(board_before_white, black_reply)

        # Номер хода черных (сколько раз черные уже сходили)
        move_number = black_move_num

        results.append(
            {
                "white_move": white_move,
                "black_reply": black_reply,
                "fen_before_white": current_fen,
                "fen_final": final_fen,
                "advantage": black_eval,
                "white_san": white_san,
                "black_san": black_san,
                "fen_after_white": fen_after_white,
                "move_number": move_number,
                "is_priority": is_priority,
            }
        )

    return results


def save_backup(
    iteration,
    current_positions,
    visited,
    seen_white_positions,
    total_cards,
    processed_positions=None,
):
    seen_white_list = list(seen_white_positions) if seen_white_positions else []

    backup_data = {
        "iteration": iteration,
        "current_positions": current_positions,
        "visited": visited,
        "seen_white_positions": seen_white_list,
        "total_cards": total_cards,
        "processed_positions": processed_positions if processed_positions else [],
    }

    with open(BACKUP_FILE, "wb") as f:
        pickle.dump(backup_data, f)

    print(
        f"\n✅ Бэкап сохранён: итерация {iteration}, позиций {len(current_positions)}, карточек {total_cards}"
    )


def load_backup():
    if not os.path.exists(BACKUP_FILE):
        return None

    try:
        with open(BACKUP_FILE, "rb") as f:
            backup_data = pickle.load(f)
        if "seen_white_positions" in backup_data and isinstance(
            backup_data["seen_white_positions"], list
        ):
            backup_data["seen_white_positions"] = set(
                backup_data["seen_white_positions"]
            )
        else:
            backup_data["seen_white_positions"] = set()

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
    if os.path.exists(BACKUP_FILE):
        os.remove(BACKUP_FILE)
        print("🗑️ Бэкап удалён")


def main():
    print("=== ГЕНЕРАТОР ШАХМАТНЫХ КАРТОЧЕК (ЧЕРНЫЕ - ФИКСИРОВАННЫЕ ХОДЫ) ===\n")

    backup = load_backup()
    start_from_backup = False

    if backup:
        choice = input("Найден бэкап! Начать с него? (y/n): ").lower()
        if choice == "y":
            start_from_backup = True

    if start_from_backup:
        iteration = backup["iteration"]
        current_positions = backup["current_positions"]
        visited = backup["visited"]
        seen_white_positions = backup["seen_white_positions"]
        total_cards = backup["total_cards"]
        processed_positions = backup.get("processed_positions", [])

        print(
            f"\n▶️ Продолжаем с итерации {iteration}, позиций для обработки: {len(current_positions)}"
        )
        print(f"📊 Уже обработано позиций в этой итерации: {len(processed_positions)}")

        if not os.path.exists(ANKI_OUTPUT_FILE):
            open(ANKI_OUTPUT_FILE, "w", encoding="utf-8").close()
    else:
        print("▶️ Начинаем с нуля")

        # Начальная позиция - стандартная, ход белых
        start_board = chess.Board()
        current_fen = start_board.fen()

        open(ANKI_OUTPUT_FILE, "w", encoding="utf-8").close()

        visited = set()
        visited.add(get_normalized_fen(chess.Board(current_fen).fen()))

        # (позиция, номер хода черных) - черные еще не ходили, номер = 1
        current_positions = [(current_fen, 1)]
        seen_white_positions = set()
        total_cards = 0
        iteration = 0
        processed_positions = []

    for iteration in range(iteration, MAX_ITERATIONS):
        print(f"\n{'='*50}")
        print(
            f"ИТЕРАЦИЯ {iteration+1} (ход черных №{current_positions[0][1] if current_positions else '?'})"
        )
        print(f"{'='*50}")

        if not start_from_backup or iteration != backup.get("iteration", -1):
            processed_positions = []
            next_positions = []
        else:
            next_positions = []
            start_from_backup = False

        save_backup(
            iteration,
            current_positions,
            visited,
            seen_white_positions,
            total_cards,
            processed_positions,
        )

        count_to_backup = 0
        for idx, (fen, black_move_num) in enumerate(current_positions, 1):
            if (fen, black_move_num) in processed_positions:
                print(
                    f"\n--- Пропускаем уже обработанную позицию {idx}/{len(current_positions)} ---"
                )
                continue

            print(
                f"\n--- Обработка позиции {idx}/{len(current_positions)} (ход черных №{black_move_num}) ---"
            )

            cards = analyze_position(
                fen, iteration + 1, black_move_num, seen_white_positions
            )

            for card in cards:
                # Сохраняем карточку ТОЛЬКО если это НЕ приоритетный ход черных
                if not card["is_priority"]:
                    save_card_to_anki(card)
                    total_cards += 1
                    print(
                        f"  ✅ Карточка сохранена: {card['white_san']} → {card['black_san']} (оценка: {card['advantage']:.2f})"
                    )
                # else:
                #     print(
                #         f"  ⏭️ Приоритетный ход черных, карточка НЕ сохранена: {card['white_san']} → {card['black_san']}"
                #     )

                if card["advantage"] < ADVANTAGE_LIMIT:
                    board = chess.Board(card["fen_final"])
                    normalized_final = get_normalized_fen(board.fen())

                    if normalized_final not in visited:
                        visited.add(normalized_final)
                        next_positions.append((card["fen_final"], black_move_num + 1))

            processed_positions.append((fen, black_move_num))

            if count_to_backup % 25 == 0:
                count_to_backup = 0
                save_backup(
                    iteration,
                    current_positions,
                    visited,
                    seen_white_positions,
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

    save_backup(
        iteration + 1, current_positions, visited, seen_white_positions, total_cards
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
