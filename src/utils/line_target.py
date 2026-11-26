"""LINE 推播目標判斷工具。"""


def is_group_chat(chat_id) -> bool:
    """
    判斷 LINE 推播目標是否為群組 (C 開頭) 或多人聊天室 (R 開頭)。
    個人聊天室 ID 以 U 開頭。
    """
    cid = str(chat_id or "").strip()
    return cid[:1] in ("C", "R")
