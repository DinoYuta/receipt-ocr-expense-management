import re

RECEIPT_HINTS = [
    "hóa đơn", "hoa don", "total", "tổng", "tong", "vat", "cảm ơn", "cam on",
    "thành tiền", "thanh tien", "cashier", "invoice"
]

def looks_like_receipt(text: str) -> bool:
    if not text:
        return False
    t = text.lower()

    hint_ok = any(h in t for h in RECEIPT_HINTS)
    money_ok = bool(re.search(r"\b\d{1,3}([.,]\d{3})+\b", t)) or bool(re.search(r"\b\d{4,}\b", t))
    # demo: cần ít nhất 1 hint + có số
    return hint_ok and money_ok
