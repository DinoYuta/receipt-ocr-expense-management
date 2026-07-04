from django.contrib import admin, messages
from django.urls import path
from django.db.models.functions import TruncMonth
from django.db.models import Count
from django.template.response import TemplateResponse
from django.utils import timezone

from datetime import timedelta

from .models import User, ModerationIncident
from ocr_ported.models import OCRRecord

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.urls import reverse
from django.utils.html import format_html
from django.utils.http import urlencode

from .models import User
from django.shortcuts import redirect
from django.utils.html import format_html
from django.utils.http import urlencode
from django.db.models import Q
from django.core.paginator import Paginator





@admin.register(User)
class CustomUserAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "phone", "is_active_toggle", "row_actions", "created_at")
    list_display_links = ("id", "name")
    list_filter = ("is_active", "is_staff")
    search_fields = ("name", "phone")
    readonly_fields = ("created_at",)
    list_per_page = 5
    ordering = ("id",)

    #  1) khai báo URL custom cho admin
    def get_urls(self):
        urls = super().get_urls()
        my_urls = [
            path(
                "<int:user_id>/toggle-active/",
                self.admin_site.admin_view(self.toggle_active),
                name="accounts_user_toggle_active",
            ),
            path(
                "dropdown/",
                self.admin_site.admin_view(self.dropdown_view),
                name="accounts_user_dropdown",
            ),
        ]
        return my_urls + urls


    #  2) view xử lý toggle
    def toggle_active(self, request, user_id: int):
        obj = self.get_object(request, user_id)
        if not obj:
            self.message_user(request, "Không tìm thấy user", level=messages.ERROR)
            return redirect("..")

        obj.is_active = not obj.is_active
        obj.save(update_fields=["is_active"])
        return redirect(request.META.get("HTTP_REFERER", ".."))

    #  3) cột hiển thị nút toggle
    @admin.display(description="Active", boolean=False)
    def is_active_toggle(self, obj: User):
        url = reverse(
            f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}_toggle_active",
            args=[obj.pk],
        )

        cls = "ios-switch on" if obj.is_active else "ios-switch off"
        return format_html(
            '<a href="{}" class="{}" title="Toggle"></a>',
            url,
            cls,
        )
    
    class Media:
        css = {"all": ("admin/css/ios_switch.css",)}

    # -------------------------
    #  2) Icon Sửa / Xóa
    # -------------------------
    def row_actions(self, obj):
        change_url = reverse("admin:accounts_user_change", args=[obj.pk])
        delete_url = reverse("admin:accounts_user_delete", args=[obj.pk])

        return format_html(
            '''
            <div style="display:flex; gap:10px; align-items:center;">
              <a href="{}" title="Sửa" style="text-decoration:none;">✏️</a>
              <a href="{}" title="Xóa" style="text-decoration:none;">🗑️</a>
            </div>
            ''',
            change_url, delete_url
        )

    row_actions.short_description = "Actions"

    def dropdown_view(self, request):
        now = timezone.localdate()
        q = (request.GET.get("q") or "").strip()
        year_raw = request.GET.get("year")
        month_raw = request.GET.get("month")
        page_number = request.GET.get("page", 1)

        try:
            year = int(year_raw) if year_raw else now.year
        except ValueError:
            year = now.year

        try:
            month = int(month_raw) if month_raw else None
        except ValueError:
            month = None

        users_qs = (
            User.objects
            .filter(ocr_ported_records__created_at__year=year)
            .distinct()
        )

        if month:
            users_qs = users_qs.filter(ocr_ported_records__created_at__month=month)

        if q:
            users_qs = users_qs.filter(Q(name__icontains=q) | Q(phone__icontains=q))

        users_qs = users_qs.order_by("-created_at")

        paginator = Paginator(users_qs, 3)  
        page_obj = paginator.get_page(page_number)
        users_page = page_obj.object_list

        # =========================
        # OCR queryset: chỉ lấy record của users trong TRANG HIỆN TẠI
        # =========================
        user_ids = list(users_page.values_list("id", flat=True))

        ocr_qs = (
            OCRRecord.objects
            .select_related("user")
            .filter(user_id__in=user_ids, created_at__year=year)
            .order_by("-created_at")
        )
        if month:
            ocr_qs = ocr_qs.filter(created_at__month=month)

        grouped = {}
        for rec in ocr_qs:
            key = rec.created_at.strftime("%m/%Y")
            u = rec.user_id
            grouped.setdefault(u, {}).setdefault(key, []).append(rec)

        # =========================
        # Available months (dropdown tháng)
        # =========================
        months_qs = (
            OCRRecord.objects.filter(created_at__year=year)
            .annotate(m=TruncMonth("created_at"))
            .values("m")
            .annotate(cnt=Count("id"))
            .order_by("m")
        )
        available_months = [
            {"month": row["m"].month, "label": row["m"].strftime("%m/%Y"), "cnt": row["cnt"]}
            for row in months_qs if row["m"]
        ]

        context = dict(
            self.admin_site.each_context(request),
            title="Users (Dropdown OCR)",

            users=users_page,
            grouped=grouped,

            q=q,
            selected_year=year,
            selected_month=month,
            available_months=available_months,

            page_obj=page_obj,
        )
        return TemplateResponse(request, "accounts/user/dropdown.html", context)



@admin.register(ModerationIncident)
class ModerationIncidentAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "level", "status", "action_taken", "reason", "created_at")
    list_filter = ("level", "status", "action_taken", "created_at")
    search_fields = ("user__name", "user__phone", "reason", "image_hash")
    ordering = ("-created_at",)

    actions = ["lock_10_minutes", "ban_forever", "ignore_incident"]

    def lock_10_minutes(self, request, queryset):
        now = timezone.now()
        affected_users = set()
        for inc in queryset.select_related("user"):
            u = inc.user
            u.locked_until = max(u.locked_until or now, now) + timedelta(minutes=10)
            u.save(update_fields=["locked_until"])
            inc.status = ModerationIncident.Status.RESOLVED
            inc.action_taken = ModerationIncident.Action.LOCK_10M
            inc.save(update_fields=["status", "action_taken"])
            affected_users.add(u.id)

        messages.success(request, f"Đã khóa 10 phút cho {len(affected_users)} user.")

    lock_10_minutes.short_description = "Khóa 10 phút"

    def ban_forever(self, request, queryset):
        affected_users = set()
        for inc in queryset.select_related("user"):
            u = inc.user
            u.is_banned = True
            u.is_active = False
            u.save(update_fields=["is_banned", "is_active"])
            inc.status = ModerationIncident.Status.RESOLVED
            inc.action_taken = ModerationIncident.Action.BAN
            inc.save(update_fields=["status", "action_taken"])
            affected_users.add(u.id)

        messages.success(request, f"Đã khóa vĩnh viễn {len(affected_users)} user.")

    ban_forever.short_description = "Khóa vĩnh viễn"

    def ignore_incident(self, request, queryset):
        updated = queryset.update(status=ModerationIncident.Status.RESOLVED, action_taken=ModerationIncident.Action.IGNORE)
        messages.success(request, f"Đã bỏ qua {updated} incident.")

    ignore_incident.short_description = "Bỏ qua"

