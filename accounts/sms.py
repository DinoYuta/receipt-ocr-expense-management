def send_sms(phone: str, message: str):
    # DEV: in ra terminal để test
    print(f"[SMS to {phone}] {message}")

    # PROD: gắn API SMS thật (Twilio/Vonage/Nhà mạng VN…)
    # requests.post(...)
