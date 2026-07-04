import re

VN_PHONE_RE = re.compile(r"^0\d{9}$")  # 10 số, bắt đầu bằng 0
VN_PREFIXES = ("03", "05", "07", "08", "09")

def validate_vn_phone(phone: str) -> bool:
    phone = phone.strip()
    if not VN_PHONE_RE.match(phone):
        return False
    return phone.startswith(VN_PREFIXES)

def normalize_phone_to_e164(phone: str) -> str:
    """
    Chuyển:
    0328774884  -> +84328774884
    0971234567  -> +84971234567
    """
    phone = phone.strip()

    # đã là +84 rồi thì dùng luôn
    if phone.startswith("+84"):
        return phone

    # dạng 0xxxxxxxxx
    if phone.startswith("0"):
        return "+84" + phone[1:]

    raise ValueError("Số điện thoại không hợp lệ")
