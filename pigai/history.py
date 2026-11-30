MAX_TURNS = 6
MAX_HISTORY_BYTES = 12 * 1024
MAX_MESSAGE_BYTES = MAX_HISTORY_BYTES // 2
TRUNCATION_MARK = "\n[…]"

History = list[tuple[str, str]]


def shorten(text: str) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= MAX_MESSAGE_BYTES:
        return text
    limit = MAX_MESSAGE_BYTES - len(TRUNCATION_MARK.encode("utf-8"))
    return encoded[:limit].decode("utf-8", errors="ignore") + TRUNCATION_MARK


def remember_turn(history: History, prompt: str, answer: str) -> History:
    turns = [*history[-(MAX_TURNS - 1):], (shorten(prompt), shorten(answer))]
    remaining = MAX_HISTORY_BYTES
    for index in range(len(turns) - 1, -1, -1):
        user_text, bot_text = turns[index]
        remaining -= len(user_text.encode("utf-8")) + len(bot_text.encode("utf-8"))
        if remaining < 0:
            return turns[index + 1:]
    return turns
