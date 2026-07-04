from django.db import models
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
import hashlib
import secrets
from datetime import timedelta
from django.db import models
from django.utils import timezone
from django.conf import settings


class CustomUserManager(BaseUserManager):
    def create_user(self, phone, password=None, name="", **extra_fields):
        if not phone:
            raise ValueError("User must have a phone number")

        user = self.model(
            phone=phone,
            name=name,
            **extra_fields
        )
        user.set_password(password)   # Django hash mật khẩu
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, name="", **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(phone, password, name, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    # ====== THÔNG TIN CHÍNH ======
    phone = models.CharField(max_length=15, unique=True)
    name = models.CharField(max_length=100)
    locked_until = models.DateTimeField(null=True, blank=True)
    total_money = models.BigIntegerField(default=0)

    # ====== TRẠNG THÁI ======
    is_active = models.BooleanField(default=True)  
    is_staff = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    strike_count = models.PositiveIntegerField(default=0)
    is_banned = models.BooleanField(default=False)
    locked_until = models.DateTimeField(null=True, blank=True)

    objects = CustomUserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["name"]

    @property
    def username(self):
        # để admin template (Unfold / Django admin) không bị lỗi
        return self.phone
    
    def is_locked(self):
        return self.locked_until and self.locked_until > timezone.now()

    def __str__(self):
        return f"{self.name} ({self.phone})"

class OTPVerification(models.Model):
    phone = models.CharField(max_length=15, db_index=True)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveIntegerField(default=0)
    is_used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    @staticmethod
    def hash_code(code: str) -> str:
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    @classmethod
    def create_otp(cls, phone: str, minutes_valid: int = 5) -> str:
        code = f"{secrets.randbelow(10**6):06d}"  # 6 digits
        cls.objects.create(
            phone=phone,
            code_hash=cls.hash_code(code),
            expires_at=timezone.now() + timedelta(minutes=minutes_valid),
        )
        return code

    def verify(self, code: str, max_attempts: int = 5) -> bool:
        if self.is_used:
            return False
        if timezone.now() > self.expires_at:
            return False
        if self.attempts >= max_attempts:
            return False

        self.attempts += 1
        ok = (self.code_hash == self.hash_code(code))
        if ok:
            self.is_used = True
        self.save(update_fields=["attempts", "is_used"])
        return ok

class ModerationIncident(models.Model):
    class Level(models.TextChoices):
        CLEAN = "clean", "Clean"
        WARN = "warn", "Warn"
        REVIEW = "review", "Review"
        BAN = "ban", "Ban"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RESOLVED = "resolved", "Resolved"
        AUTO_BANNED = "auto_banned", "Auto banned"

    class Action(models.TextChoices):
        NONE = "none", "None"
        LOCK_10M = "lock_10m", "Lock 10 minutes"
        BAN = "ban", "Ban"
        IGNORE = "ignore", "Ignore"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="moderation_incidents")

    level = models.CharField(max_length=10, choices=Level.choices, default=Level.CLEAN)
    reason = models.CharField(max_length=255, blank=True, default="")
    score = models.FloatField(default=0.0)

    image_hash = models.CharField(max_length=64, db_index=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    action_taken = models.CharField(max_length=20, choices=Action.choices, default=Action.NONE)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user_id} {self.level} {self.status}"

