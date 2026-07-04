from django.contrib import admin, messages
from django.utils.html import format_html
from django.db.models import Sum
from .models import OCRRecord
from django.urls import path
from django.template.response import TemplateResponse
from datetime import date
from collections import OrderedDict
from django.core.paginator import Paginator
from django.contrib.auth import get_user_model
from django.db.models import Q
User = get_user_model()


# ====== Filter nâng cao cho khoảng tiền ======
class AmountRangeFilter(admin.SimpleListFilter):
    title = "Khoảng tiền"
    parameter_name = "amount_range"

    def lookups(self, request, model_admin):
        return [
            ("<100k", "Dưới 100.000"),
            ("100-500k", "100.000 - 500.000"),
            (">500k", "Trên 500.000"),
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if value == "<100k":
            return queryset.filter(total_amount__lt=100000)
        if value == "100-500k":
            return queryset.filter(
                total_amount__gte=100000,
                total_amount__lte=500000,
            )
        if value == ">500k":
            return queryset.filter(total_amount__gt=500000)
        return queryset


# ====== Đăng ký model ======
@admin.register(OCRRecord)
class OCRRecordAdmin(admin.ModelAdmin):
    # Giao diện danh sách
    list_display = (
        "id",
        "user_display",
        "image_preview",
        "category", 
        "total_amount_display",
        "short_note",
        "created_at",
    )
    list_filter = (
        ("user", admin.RelatedOnlyFieldListFilter),  
        "category",
        "created_at",
        AmountRangeFilter,
    )
    search_fields = ("user__name", "user__phone", "raw_text", "note")
    ordering = ("-created_at",)
    list_per_page = 20

    # Form chi tiết
    readonly_fields = ("created_at", "image_preview")
    fieldsets = (
        ("Người dùng",
            {"fields": ("user",)
        }),
        ("Ảnh & OCR", {
            "fields": ("image", "image_preview", "raw_text"),
        }),
        ("Thông tin chi tiêu", {
            "fields": ("total_amount", "category", "note"),
        }),
        ("Hệ thống", {
            "fields": ("created_at",),
        }),
    )

    change_list_template = "admin/ocr_ported/ocrrecord/change_list.html"

    # ====== Hiển thị custom ======
    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="height: 60px;" />', obj.image.url)
        return "—"
    image_preview.short_description = "Ảnh"

    def total_amount_display(self, obj):
        return f"{obj.total_amount:,} đ"
    total_amount_display.short_description = "Tổng tiền"

    def short_note(self, obj):
        if not obj.note:
            return ""
        return (obj.note[:25] + "...") if len(obj.note) > 25 else obj.note
    short_note.short_description = "Ghi chú"

    # ====== Admin actions ======
    actions = [
        "set_category_food",
        "set_category_house",
        "export_to_csv",
        "run_ocr_action",  # optional: chỗ này tí nữa nói
    ]

    def user_display(self, obj):
        if obj.user:
            return f"{obj.user.name} ({obj.user.phone})"
        return "—"
    user_display.short_description = "Người dùng"

    def set_category_food(self, request, queryset):
        updated = queryset.update(category="food")
        self.message_user(request, f"Đã đặt {updated} hóa đơn thành 'Tiền ăn'.")
    set_category_food.short_description = "Đặt category = Tiền ăn"

    def set_category_house(self, request, queryset):
        updated = queryset.update(category="house")
        self.message_user(request, f"Đã đặt {updated} hóa đơn thành 'Tiền nhà'.")
    set_category_house.short_description = "Đặt category = Tiền nhà"

    def run_ocr_action(self, request, queryset):
        from . import services  # giả sử bạn có file services.py

        updated = 0
        for rec in queryset:
            if not rec.image:
                continue
            try:
                text, amount = services.run_ocr(rec.image.path)
                rec.raw_text = text
                if amount is not None:
                    rec.total_amount = amount
                rec.save()
                updated += 1
            except Exception:
                # có thể log lỗi nếu muốn
                pass

        messages.success(request, f"Đã chạy OCR cho {updated} hóa đơn.")
    run_ocr_action.short_description = "Chạy lại OCR cho hóa đơn đã chọn"

    # ====== Action xuất CSV (phần 2 sẽ viết) ======

    def export_to_csv(self, request, queryset):
        import csv
        from django.http import HttpResponse

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = "attachment; filename=ocr_records.csv"

        writer = csv.writer(response)
        writer.writerow(["ID", "Category", "Amount", "Note", "Created at"])

        for rec in queryset:
            writer.writerow([
                rec.id,
                rec.get_category_display(),
                rec.total_amount,
                rec.note,
                rec.created_at.strftime("%Y-%m-%d %H:%M"),
            ])

        return response

    export_to_csv.short_description = "Xuất CSV những hóa đơn được chọn"

    # ====== Trang thống kê trong admin (phần 3) ======
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "stats/",
                self.admin_site.admin_view(self.stats_view),
                name="ocr_ocrrecord_stats",
            ),
            path(
                "by-user/",
                self.admin_site.admin_view(self.by_user_view),
                name="ocr_ocrrecord_by_user",
        ),
        ]
        return custom_urls + urls

    def stats_view(self, request):
        qs = self.get_queryset(request)
        total_spent = qs.aggregate(total=Sum("total_amount"))["total"] or 0
        by_category = (
            qs.values("category")
            .annotate(total=Sum("total_amount"))
            .order_by("category")
        )

        context = dict(
            self.admin_site.each_context(request),
            total_spent=total_spent,
            by_category=by_category,
            opts=self.model._meta,
        )
        return TemplateResponse(
            request,
            "admin/ocr_ported/ocrrecord/stats.html",
            context,
        )
    
    @staticmethod
    def _parse_yyyy_mm(s: str):
        if not s:
            return None
        y, m = s.split("-")
        return int(y), int(m)

    @staticmethod
    def _month_start(y, m):
        return date(y, m, 1)

    @staticmethod
    def _next_month_start(y, m):
        if m == 12:
            return date(y + 1, 1, 1)
        return date(y, m + 1, 1)

    def by_user_view(self, request):
        if not request.user.is_superuser:
            return TemplateResponse(
                request,
                "admin/ocr_ported/ocrrecord/by_user.html",
                dict(self.admin_site.each_context(request), msg="Bạn không có quyền.")
            )

        start = request.GET.get("start", "").strip()
        end = request.GET.get("end", "").strip()
        q = request.GET.get("q", "").strip()
        open_user = request.GET.get("u", "").strip()

        qs = OCRRecord.objects.select_related("user").order_by("-created_at")

        # ===== lọc theo tháng =====
        s = self._parse_yyyy_mm(start) if start else None
        e = self._parse_yyyy_mm(end) if end else None
        if s:
            qs = qs.filter(created_at__date__gte=self._month_start(*s))
        if e:
            qs = qs.filter(created_at__date__lt=self._next_month_start(*e))

        from accounts.models import User

        users_qs = User.objects.filter(
            ocr_ported_records__in=qs
        ).distinct()

        # ===== 🔍 lọc theo tên / phone =====
        if q:
            users_qs = users_qs.filter(
                Q(name__icontains=q) |
                Q(phone__icontains=q)
            )

        users_qs = users_qs.order_by("created_at")  # user cũ → mới

        # ===== phân trang =====
        paginator = Paginator(users_qs, 2)  
        page_number = request.GET.get("page", 1)
        page_obj = paginator.get_page(page_number)

        users_page = page_obj.object_list

        # ===== group record theo user =====
        user_ids = users_page.values_list("id", flat=True)
        qs_page = qs.filter(user_id__in=user_ids)

        grouped = {}
        for rec in qs_page:
            uid = rec.user_id
            month_key = rec.created_at.strftime("%m/%Y")
            grouped.setdefault(uid, {}).setdefault(month_key, []).append(rec)

        context = dict(
            self.admin_site.each_context(request),
            users=users_page,
            grouped=grouped,
            page_obj=page_obj,
            q=q,
            start=start,
            end=end,
            open_user=open_user,
            opts=self.model._meta,
            title="Users Dropdown OCR",
        )

        return TemplateResponse(request, "admin/ocr_ported/ocrrecord/by_user.html", context)




# Tuỳ bạn, có thể đặt luôn mấy dòng này ở đây để đổi title trang admin
admin.site.site_header = "Trang quản trị OCR Hóa đơn"
admin.site.site_title = "OCR Admin"
admin.site.index_title = "Quản lý hóa đơn & chi tiêu"
