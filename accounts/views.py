from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import User
from .models import User, OTPVerification

from .utils import validate_vn_phone, normalize_phone_to_e164

from .twilio_verify import send_otp
from .twilio_verify import check_otp

from .sms import send_sms

import time
from datetime import timedelta

import json
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods
from django.contrib.auth.hashers import check_password


def login_view(request):
    if request.user.is_authenticated:
        return redirect("ocr_ported:ocr_page")

    if request.method == "POST":
        phone = request.POST.get("phone", "").strip()
        password = request.POST.get("password", "")

        user = User.objects.filter(phone=phone).first()
        if not user:
            messages.error(request, "Sai số điện thoại hoặc mật khẩu")
            return redirect("login")

        if user.locked_until and user.locked_until > timezone.now():
            messages.error(request, "Tài khoản đang tạm khóa. Vui lòng thử lại sau.")
            return redirect("login")

        if not user.is_active:
            messages.error(request, "Tài khoản đang tạm khóa.")
            return redirect("login")

        if not check_password(password, user.password):
            messages.error(request, "Sai số điện thoại hoặc mật khẩu")
            return redirect("login")

        login(request, user)
        return redirect("ocr_ported:ocr_page")

    return render(request, "accounts/login.html")


def register_view(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        phone = request.POST.get("phone", "").strip()      # user nhập: 032...
        password = request.POST.get("password", "")
        password2 = request.POST.get("password2", "")

        # 1. Check mật khẩu
        if password != password2:
            messages.error(request, "Mật khẩu không khớp")
            return redirect("register")

        # 2. Check SĐT
        if not validate_vn_phone(phone):
            messages.error(request, "SĐT không hợp lệ (chỉ hỗ trợ đầu số 03/05/07/08/09 và đủ 10 số).")
            return redirect("register")

        # 3. Check trùng SĐT (lưu dạng 032...)
        if User.objects.filter(phone=phone).exists():
            messages.error(request, "Số điện thoại đã tồn tại")
            return redirect("register")

        

        # 4. Chuẩn hoá SĐT để gửi OTP (+84...)
        try:
            phone_e164 = normalize_phone_to_e164(phone)
        except ValueError:
            messages.error(request, "Số điện thoại không hợp lệ")
            return redirect("register")

        # 5. Tạo user (CHƯA ACTIVE)
        with transaction.atomic():
            user = User.objects.create_user(
                phone=phone,          # 👈 lưu DB dạng 032...
                password=password,
                name=name,
                is_active=False,
            )

            # 6. Gửi OTP qua Twilio (dùng +84...)
            send_otp(phone_e164)

        # 7. Lưu session để verify OTP
        request.session["pending_phone_e164"] = phone_e164
        request.session["pending_user_id"] = user.id

        request.session["otp_last_sent_ts"] = int(time.time())
        request.session["otp_resend_count"] = 0
        request.session["otp_cooldown"] = 60
        request.session["otp_verify_attempts"] = 0
        request.session["otp_max_attempts"] = 5

        messages.success(
            request,
            "Đã gửi OTP về số điện thoại. Vui lòng nhập mã để kích hoạt."
        )
        return redirect("otp_verify")

    return render(request, "accounts/register.html")

User = get_user_model()

def otp_verify_view(request):
    phone_e164 = request.session.get("pending_phone_e164")
    user_id = request.session.get("pending_user_id")

    if not phone_e164 or not user_id:
        messages.error(request, "Phiên đăng ký không hợp lệ, vui lòng đăng ký lại.")
        return redirect("register")

    # ====== OTP attempts config (bảo mật) ======
    max_attempts = int(request.session.get("otp_max_attempts", 5))
    attempts = int(request.session.get("otp_verify_attempts", 0))

    if request.method == "POST":
        code = request.POST.get("otp", "").strip()

        # Nếu đã sai quá số lần -> khóa user 10 phút
        if attempts >= max_attempts:
            user = User.objects.get(id=user_id)
            user.locked_until = timezone.now() + timedelta(minutes=10)
            user.save(update_fields=["locked_until"])

            # Xóa session OTP để bắt flow lại
            for k in [
                "pending_phone_e164", "pending_user_id",
                "otp_verify_attempts", "otp_resend_count",
                "otp_last_sent_ts",
            ]:
                request.session.pop(k, None)

            messages.error(request, "Bạn nhập sai OTP quá nhiều lần. Tài khoản bị khóa 10 phút.")
            return redirect("login")

        # VERIFY OTP bằng +84...
        if check_otp(phone_e164, code):
            user = User.objects.get(id=user_id)
            user.is_active = True
            user.locked_until = None  # mở khóa nếu có
            user.save(update_fields=["is_active", "locked_until"])

            login(request, user)

            # reset attempts + xóa session tạm
            for k in [
                "pending_phone_e164", "pending_user_id",
                "otp_verify_attempts", "otp_max_attempts",
                "otp_resend_count", "otp_last_sent_ts", "otp_cooldown",
            ]:
                request.session.pop(k, None)

            messages.success(request, "Xác thực OTP thành công!")
            return redirect("ocr_ported:ocr_page")
        else:
            # Sai OTP -> tăng attempts
            attempts += 1
            request.session["otp_verify_attempts"] = attempts
            remain = max_attempts - attempts
            messages.error(request, f"OTP sai hoặc đã hết hạn. Còn {remain} lần thử.")
            return redirect("otp_verify")

    # ====== GET: render trang OTP + countdown ======
    cooldown = int(request.session.get("otp_cooldown", 60))
    last_sent = int(request.session.get("otp_last_sent_ts", 0))
    now = int(time.time())
    cooldown_remaining = max(0, cooldown - (now - last_sent))

    phone_display = User.objects.get(id=user_id).phone

    return render(request, "accounts/otp.html", {
        "phone": phone_display,
        "cooldown_remaining": cooldown_remaining,
        "max_resend": 5,
        "resend_count": int(request.session.get("otp_resend_count", 0)),
        "attempts_left": max_attempts - attempts,
    })




def otp_resend_view(request):
    phone_e164 = request.session.get("pending_phone_e164")
    user_id = request.session.get("pending_user_id")
    if not phone_e164 or not user_id:
        messages.error(request, "Không có phiên OTP.")
        return redirect("register")

    cooldown = int(request.session.get("otp_cooldown", 60))
    last_sent = int(request.session.get("otp_last_sent_ts", 0))
    resend_count = int(request.session.get("otp_resend_count", 0))
    max_resend = 3

    now = int(time.time())
    remain = cooldown - (now - last_sent)

    if resend_count >= max_resend:
        messages.error(request, "Bạn đã gửi lại OTP quá nhiều lần. Vui lòng đăng ký lại.")
        return redirect("register")

    if remain > 0:
        messages.error(request, f"Vui lòng chờ {remain}s rồi hãy gửi lại OTP.")
        return redirect("otp_verify")

    # gửi lại
    send_otp(phone_e164)

    request.session["otp_last_sent_ts"] = now
    request.session["otp_resend_count"] = resend_count + 1

    messages.success(request, "Đã gửi lại OTP.")
    return redirect("otp_verify")


@login_required
@require_http_methods(["GET"])
def budget_get(request):
    return JsonResponse({
        "total_money": int(getattr(request.user, "total_money", 0) or 0)
    })

@login_required
@require_http_methods(["POST"])
def budget_update(request):
    try:
        if request.content_type and "application/json" in request.content_type:
            data = json.loads(request.body.decode("utf-8"))
            raw = str(data.get("total_money", "")).strip()
        else:
            raw = (request.POST.get("total_money") or "").strip()

        raw = raw.replace(",", "").replace(".", "")
        total_money = int(raw) if raw else 0
        if total_money < 0:
            raise ValueError

    except Exception:
        return JsonResponse({"error": "Tổng tiền không hợp lệ (phải là số >= 0)."}, status=400)

    request.user.total_money = total_money
    request.user.save(update_fields=["total_money"])

    return JsonResponse({"success": True, "total_money": total_money})


def logout_view(request):
    logout(request)
    return redirect("login")
