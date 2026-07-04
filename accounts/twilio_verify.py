import random
from django.core.cache import cache
from django.conf import settings

OTP_EXPIRE_SECONDS = 300  # 5 phút

def generate_otp():
    return f"{random.randint(0, 999999):06d}"


def send_otp(phone_e164: str):
    """
    DEMO OTP (không gửi SMS thật)
    """
    otp = generate_otp()
    cache_key = f"otp:{phone_e164}"

    # lưu OTP
    cache.set(cache_key, otp, timeout=OTP_EXPIRE_SECONDS)

    # log ra terminal
    print(
        f"\n[OTP DEMO]"
        f"\n Phone : {phone_e164}"
        f"\n OTP   : {otp}"
        f"\n Expire: {OTP_EXPIRE_SECONDS // 60} minutes\n"
    )

    return True


def check_otp(phone_e164: str, code: str) -> bool:
    cache_key = f"otp:{phone_e164}"
    real_otp = cache.get(cache_key)

    if real_otp and real_otp == code:
        cache.delete(cache_key)  # dùng xong xoá luôn
        return True

    return False
