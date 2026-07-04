# accounts/moderation_flow.py
from django.utils import timezone
from datetime import timedelta
from django.db import transaction

from accounts.models import User
from accounts.models import ModerationIncident
from accounts.moderation import sha256_file, moderate_image_demo

@transaction.atomic
def check_upload_and_handle(user: User, image_file):
    """
    Output: dict:
      - ok: bool
      - level: str
      - message: str
      - incident_id: int|None
      - image_hash: str
    """
    # 0) nếu đã ban/lock -> chặn luôn
    if getattr(user, "is_banned", False) or (hasattr(user, "is_locked") and user.is_locked()):
        return {
            "ok": False,
            "level": "ban" if getattr(user, "is_banned", False) else "review",
            "message": "Tài khoản đang bị khóa. Vui lòng thử lại sau.",
            "incident_id": None,
            "image_hash": "",
        }

    img_hash = sha256_file(image_file)

    # 1) AI demo
    level, reason, score = moderate_image_demo(image_file)

    # 2) Nếu BAN => khóa vĩnh viễn, không lưu ảnh
    if level == ModerationIncident.Level.BAN:
        user.is_banned = True
        user.is_active = False
        user.save(update_fields=["is_banned", "is_active"])

        inc = ModerationIncident.objects.create(
            user=user,
            level=ModerationIncident.Level.BAN,
            reason=reason,
            score=score,
            image_hash=img_hash,
            status=ModerationIncident.Status.AUTO_BANNED,
            action_taken=ModerationIncident.Action.BAN,
        )
        return {
            "ok": False,
            "level": "ban",
            "message": "Tài khoản đã bị khóa vĩnh viễn do vi phạm nghiêm trọng.",
            "incident_id": inc.id,
            "image_hash": img_hash,
        }

    # 3) CLEAN => OK
    if level == ModerationIncident.Level.CLEAN:
        return {
            "ok": True,
            "level": "clean",
            "message": "OK",
            "incident_id": None,
            "image_hash": img_hash,
        }

    # 4) WARN/REVIEW => tăng strike
    user.strike_count = (user.strike_count or 0) + 1
    user.save(update_fields=["strike_count"])

    # Lần đầu: cảnh cáo nhưng vẫn cho tiếp tục (không cần admin)
    if user.strike_count == 1:
        ModerationIncident.objects.create(
            user=user,
            level=level,
            reason=reason,
            score=score,
            image_hash=img_hash,
            status=ModerationIncident.Status.RESOLVED,  # coi như đã cảnh cáo auto
            action_taken=ModerationIncident.Action.NONE,
        )
        return {
            "ok": True,
            "level": level,
            "message": f"⚠️ Cảnh cáo: {reason}. Bạn vẫn có thể tiếp tục.",
            "incident_id": None,
            "image_hash": img_hash,
        }

    # Lần 2+: tạo incident PENDING để admin xử lý
    inc = ModerationIncident.objects.create(
        user=user,
        level=level,
        reason=reason,
        score=score,
        image_hash=img_hash,
        status=ModerationIncident.Status.PENDING,
        action_taken=ModerationIncident.Action.NONE,
    )
    return {
        "ok": True,  # vẫn cho tiếp tục upload/ocr, đúng ý bạn
        "level": level,
        "message": f"⚠️ Hệ thống ghi nhận vi phạm ({user.strike_count} lần). Admin sẽ xem xét.",
        "incident_id": inc.id,
        "image_hash": img_hash,
    }
