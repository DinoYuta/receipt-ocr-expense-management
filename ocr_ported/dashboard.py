from django.db.models import Sum, Count
from django.utils import timezone
from datetime import timedelta
from django.db.models.functions import TruncMonth, TruncYear
from ocr_ported.models import OCRRecord
from accounts.models import User
from accounts.models import ModerationIncident

def dashboard_callback(request, context):
    qs = OCRRecord.objects.select_related("user")

    # staff chỉ thấy của mình, superuser thấy tất cả
    if not request.user.is_superuser:
        qs = qs.filter(user=request.user)

    # =========================
    # KPI vận hành (privacy-safe)
    # =========================
    total_records = qs.count()

    # ===== KPI: Vi phạm chờ xử lý =====
    pending_incidents = ModerationIncident.objects.filter(
        status="pending"
    ).count()

    # OCR success: có raw_text (bạn có thể đổi điều kiện nếu muốn)
    success_count = qs.exclude(raw_text__isnull=True).exclude(raw_text="").count()
    success_rate = round((success_count / total_records) * 100, 1) if total_records else 0

    # User active (OTP verified)
    active_users = User.objects.filter(is_active=True).count()

    # =========================
    # Chart: Upload count 7 ngày gần nhất
    # =========================
    today = timezone.localdate()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    upload_labels = [d.strftime("%d/%m") for d in days]
    upload_values = []
    for d in days:
        c = qs.filter(created_at__date=d).count()
        upload_values.append(int(c))

    # =========================
    # Category distribution (count)
    # =========================
    by_category = list(
        qs.values("category")
          .annotate(cnt=Count("id"))
          .order_by("category")
    )
    cat_labels = [row["category"] for row in by_category]
    cat_values = [row["cnt"] for row in by_category]

    # =========================
    # USERS: đăng ký theo tháng/năm (is_active=True)
    # =========================
    now = timezone.localdate()
    selected_year = request.GET.get("year")
    try:
        selected_year = int(selected_year) if selected_year else now.year
    except ValueError:
        selected_year = now.year

    yearly = (
        User.objects.filter(is_active=True)
        .annotate(y=TruncYear("created_at"))
        .values("y")
        .annotate(cnt=Count("id"))
        .order_by("y")
    )
    year_labels = [str(row["y"].year) for row in yearly if row["y"]]
    year_values = [row["cnt"] for row in yearly if row["y"]]

    monthly = (
        User.objects.filter(is_active=True, created_at__year=selected_year)
        .annotate(m=TruncMonth("created_at"))
        .values("m")
        .annotate(cnt=Count("id"))
        .order_by("m")
    )

    month_map = {row["m"].month: row["cnt"] for row in monthly if row["m"]}
    month_labels = [f"{i:02d}" for i in range(1, 13)]
    month_values = [month_map.get(i, 0) for i in range(1, 13)]

    available_years = sorted({row["y"].year for row in yearly if row["y"]}, reverse=True) or [now.year]

    context.update({
        # KPI
        "kpi_pending_incidents": pending_incidents,
        "kpi_active_users": active_users,
        "kpi_total_records": total_records,
        "kpi_ocr_success_rate": success_rate,

        # Upload chart
        "upload_labels": upload_labels,
        "upload_values": upload_values,

        # Category chart
        "cat_labels": cat_labels,
        "cat_values": cat_values,
        "by_category": by_category,

        # User charts
        "user_year_labels": year_labels,
        "user_year_values": year_values,
        "user_month_labels": month_labels,
        "user_month_values": month_values,
        "selected_year": selected_year,
        "available_years": available_years,
    })
    return context
