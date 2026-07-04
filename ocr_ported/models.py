from django.db import models
from django.conf import settings

class VendorRule(models.Model):
    pattern = models.CharField(max_length=255, unique=True)
    category = models.CharField(max_length=20, default="other")
    priority = models.IntegerField(default=10)

    def __str__(self):
        return f"{self.pattern} -> {self.category} ({self.priority})"


class BudgetSetting(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="budget_setting"
    )
    monthly_budget = models.IntegerField(default=3000000)

    def __str__(self):
        return f"{self.user} - {self.monthly_budget}"


class OCRRecord(models.Model):
    CATEGORY_CHOICES = [
        ("food", "Ăn uống"),
        ("house", "Nhà cửa"),
        ("move", "Đi lại"),
        ("stuff", "Tiêu dùng"),
        ("other", "Khác"),
    ]

    SOURCE_CHOICES = [
        ("ocr", "OCR"),
        ("quick", "Quick"),
    ]

    image = models.ImageField(upload_to="uploads/", null=True, blank=True)
    raw_text = models.TextField(blank=True, null=True)

    total_amount = models.IntegerField(default=0)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="other")
    note = models.CharField(max_length=255, blank=True, null=True)

    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="ocr")

    created_at = models.DateTimeField(auto_now_add=True)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ocr_ported_records",
        null=True, blank=True,  
    )

    def __str__(self):
        return f"{self.category} - {self.total_amount} ({self.source})"


class OCRAmountEditLog(models.Model):
    record = models.ForeignKey(OCRRecord, on_delete=models.CASCADE, related_name="amount_logs")
    old_amount = models.IntegerField()
    new_amount = models.IntegerField()
    reason = models.CharField(max_length=255, blank=True, null=True)
    edited_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.record_id}: {self.old_amount} -> {self.new_amount}"
    