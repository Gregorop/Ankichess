import chess
from stockfish import Stockfish

STOCKFISH_PATH = "stockfish.exe"
# Инициализация Stockfish (укажите свой путь)
sf = Stockfish(path=STOCKFISH_PATH, depth=15, parameters={"Threads": 2, "Hash": 256})
sf.set_depth(15)

# Тестируемая позиция
fen = "r1bqk1nr/ppp3pp/2nb4/3p1p2/4p3/3P1NP1/PPPNPPBP/R1BQ1RK1 w kq - 0 1"


def get_white_move_with_priority(fen):
    """Модифицированная функция с конкретным приоритетным ходом"""
    sf.set_fen_position(fen)
    top_moves = sf.get_top_moves(5)

    if not top_moves or top_moves[0]["Centipawn"] is None:
        return None, None

    print(top_moves)
    best_move = top_moves[0]["Move"]
    best_eval = top_moves[0]["Centipawn"] / 100

    print(f"Stockfish best move: {best_move} (eval: {best_eval:.2f})")

    # Захардкоженный desired_move
    desired_move = "e2e4"

    board = chess.Board(fen)
    move = chess.Move.from_uci(desired_move)

    # Проверка легальности хода
    if move not in board.legal_moves:
        print(f"Ход {desired_move} НЕЛЕГАЛЕН в этой позиции!")
        return best_move, best_eval

    print(f"Ход {desired_move} легален, проверяем оценку...")

    board.push(move)
    sf.set_fen_position(board.fen())

    eval_obj = sf.get_evaluation()

    if eval_obj["type"] == "cp":
        raw_eval = eval_obj["value"] / 100
        # КЛЮЧЕВОЕ ИСПРАВЛЕНИЕ: после хода белых оценка дана для черных
        # Нужно инвертировать знак для оценки с точки зрения белых
        move_eval = -raw_eval
    else:
        # Мат: положительное значение означает мат для текущего игрока (черных)
        # Значит для белых это минус
        move_eval = -100 if eval_obj["value"] > 0 else 100

    # print(f"Оценка после {desired_move} (точка зрения черных): {raw_eval:.2f}")
    # print(f"Оценка после {desired_move} (точка зрения белых): {move_eval:.2f}")

    worsening = best_eval - move_eval
    # print(f"Ухудшение позиции: {worsening:.2f}")

    if worsening > 3:
        # print(f"Ухудшение > 3, возвращаем лучший ход {best_move}")
        return best_move, best_eval

    # print(f"Ухудшение <= 3, возвращаем желаемый ход {desired_move}")
    return desired_move, move_eval


result_move, result_eval = get_white_move_with_priority(fen)

print("\n" + "=" * 50)
print(f"ИТОГ: функция вернула {result_move} (оценка: {result_eval})")
print("=" * 50)
