from app.schemas import Difficulty


DIFFICULTY_ORDER = [Difficulty.easy, Difficulty.medium, Difficulty.hard]


def next_difficulty(current: Difficulty, answered_correctly: bool) -> Difficulty:
    idx = DIFFICULTY_ORDER.index(current)
    if answered_correctly:
        return DIFFICULTY_ORDER[min(idx + 1, len(DIFFICULTY_ORDER) - 1)]
    return DIFFICULTY_ORDER[max(idx - 1, 0)]


def mastery_to_difficulty(score: int, accuracy: float, attempts: int) -> Difficulty:
    if attempts < 2:
        return Difficulty.easy if score < 60 else Difficulty.medium
    if score < 40 or accuracy < 45:
        return Difficulty.easy
    if score < 75 or accuracy < 75:
        return Difficulty.medium
    return Difficulty.hard
