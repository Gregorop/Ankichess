import chess
from stockfish import Stockfish

STOCKFISH_PATH = "stockfish.exe"
# Инициализация Stockfish (укажите свой путь)
sf = Stockfish(path=STOCKFISH_PATH, depth=15, parameters={"Threads": 2, "Hash": 256})
sf.set_depth(15)

# Тестируемая позиция
fen = "rnb1kbnr/ppp1pp1p/3q2p1/3p4/2PPP3/6P1/PP3P1P/RNBQKBNR b KQkq - 0 4"


def get_black_move(fen):
    sf.set_fen_position(fen)
    top_moves = sf.get_top_moves(5)

    if not top_moves or top_moves[0]["Centipawn"] is None:
        return None, None, False

    best_move = top_moves[0]["Move"]
    best_eval_white_perspective = (
        top_moves[0]["Centipawn"] / 100
    )  # оценка с точки зрения белых

    print("бест ход", best_move, "оценкка", best_eval_white_perspective)

    desired_move = "d6a3"

    board = chess.Board(fen)
    move = chess.Move.from_uci(desired_move)

    if move not in board.legal_moves:
        return best_move, best_eval_white_perspective, False

    board.push(move)
    sf.set_fen_position(board.fen())

    eval_obj = sf.get_evaluation()

    if eval_obj["type"] == "cp":
        raw_eval = eval_obj["value"] / 100  # всё ещё с точки зрения белых
        print(raw_eval, "без смены знака")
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

    print(worsening, "результат ухудшения")
    if worsening > 3:  # черные ухудшили позицию больше чем на 3 пешки
        return best_move, best_eval_white_perspective, False

    return desired_move, move_eval_black_perspective, True


result_move, result_eval, prior = get_black_move(fen)

print("\n" + "=" * 50)
print(f"ИТОГ: функция вернула {result_move} (оценка: {result_eval})")
print("=" * 50)
