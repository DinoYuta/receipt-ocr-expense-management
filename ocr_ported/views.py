import json
import os
import re
import calendar
import unicodedata

from datetime import timedelta

from datetime import datetime
from django.conf import settings
from django.db.models import Sum
from django.db.models import Sum, Count
from django.http import JsonResponse
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from .models import OCRRecord, OCRAmountEditLog
from openpyxl import Workbook
from .models import OCRRecord, OCRAmountEditLog, BudgetSetting, VendorRule
from collections import OrderedDict



from PIL import Image

import pytesseract

from . import services
from .logic import classify_category_scoring, extract_amount_from_quick_text, extract_total_from_ocr_text, classify_category
from ocr_ported.utils.receipt_check import looks_like_receipt as looks_like_receipt_text

# =========================
# Pages
# =========================
@login_required
def ocr_page(request):
    return render(request, "ocr.html", {"active_menu": "ocr"})

@login_required
def profile_page(request):
    return render(request, "profile.html", {"active_menu": "profile"})

@login_required
def my_dropdown(request):
    qs = (OCRRecord.objects
          .filter(user=request.user)
          .order_by("-created_at"))

    grouped = OrderedDict()
    for rec in qs:
        month_key = rec.created_at.strftime("%m/%Y")
        grouped.setdefault(month_key, []).append(rec)

    return render(request, "my_dropdown.html", {
        "active_menu": "dropdown",
        "grouped": grouped,
    })


# =========================
# API: Upload temp image
# =========================
@csrf_exempt
def upload_temp(request):
    if request.method != "POST":
        return JsonResponse({"success": False, "message": "Invalid request"}, status=405)

    file = request.FILES.get("image")
    if not file:
        return JsonResponse({"success": False, "message": "Missing image"}, status=400)

    temp_dir = os.path.join(settings.MEDIA_ROOT, "temp")
    os.makedirs(temp_dir, exist_ok=True)

    ts = timezone.now().strftime("%Y%m%d%H%M%S%f")
    filename = f"temp_{ts}_{file.name}"
    temp_path = os.path.join(temp_dir, filename)

    with open(temp_path, "wb+") as f:
        for chunk in file.chunks():
            f.write(chunk)

    try:
        # Dùng EasyOCR trong services.py trước, không phụ thuộc mỗi pytesseract lang="vie"
        text = services.run_ocr(temp_path)
        print("===== OCR TEMP TEXT =====")
        print(text)
        print("=========================")
    except Exception as e:
        print("OCR upload_temp error:", e)
        if os.path.exists(temp_path):
            os.remove(temp_path)

        return JsonResponse({
            "success": False,
            "error_code": "OCR_FAIL",
            "message": "Không đọc được nội dung ảnh"
        }, status=400)

    if not text or len(text.strip()) < 5:
        if os.path.exists(temp_path):
            os.remove(temp_path)

        return JsonResponse({
            "success": False,
            "error_code": "OCR_EMPTY",
            "message": "OCR chưa đọc được chữ trong ảnh này. Vui lòng thử ảnh rõ hơn."
        }, status=400)

    if not looks_like_receipt_text(text):
        if os.path.exists(temp_path):
            os.remove(temp_path)

        return JsonResponse({
            "success": False,
            "error_code": "NOT_RECEIPT",
            "message": "Ảnh tải lên không phải là hóa đơn"
        }, status=400)

    temp_url = f"{settings.MEDIA_URL}temp/{filename}"

    return JsonResponse({
        "success": True,
        "temp_url": temp_url,
        "raw_text": text
    })


# =========================
# API: OCR + Save record
# =========================
@csrf_exempt
def ocr_save(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request"}, status=405)

    file = request.FILES.get("image")
    if not file:
        return JsonResponse({"error": "Missing image"}, status=400)

    category = (request.POST.get("category") or "other").strip()
    if category not in {"food", "house", "move", "stuff", "other", "auto"}:
        category = "other"

    raw_text = ""
    total = 0

    if pytesseract is None:
        return JsonResponse(
            {"error": "Hệ thống OCR chưa sẵn sàng."},
            status=500
        )

    try:
        temp_dir = os.path.join(settings.MEDIA_ROOT, "temp")
        os.makedirs(temp_dir, exist_ok=True)

        ts = timezone.now().strftime("%Y%m%d%H%M%S%f")
        temp_filename = f"ocr_{ts}_{file.name}"
        temp_path = os.path.join(temp_dir, temp_filename)

        with open(temp_path, "wb+") as f:
            for chunk in file.chunks():
                f.write(chunk)

        raw_text = services.run_ocr(temp_path)

        print("===== OCR SAVE TEXT =====")
        print(raw_text)
        print("=========================")

        total = extract_total_from_ocr_text(raw_text) or 0

        # reset lại file để Django còn lưu ảnh vào model
        file.seek(0)

    except Exception as e:
        print("OCR ocr_save error:", e)
        return JsonResponse(
            {"error": "Không đọc được nội dung từ ảnh."},
            status=400
        )

        if not looks_like_receipt_text(raw_text):
            return JsonResponse(
                {"error": "Ảnh không phải hóa đơn hoặc nội dung không hợp lệ."},
                status=400
            )

    conf = None
    meta = {}
    final_category = category

    if category == "auto":
        final_category, conf, meta = classify_category(raw_text)

    record = OCRRecord.objects.create(
        user=request.user,
        image=file,
        category=final_category,
        raw_text=raw_text,
        total_amount=int(total),
        source="ocr",
    )

    return JsonResponse({
        "id": record.id,
        "total_amount": record.total_amount,
        "category": record.category,
        "raw_text": record.raw_text,
        "ai": {
            "confidence": conf if category == "auto" else None,
            "mode": meta.get("mode") if category == "auto" else None,
            "vendor": meta.get("vendor") if category == "auto" else None,
        }
    })


# =========================
# API: Update note (and optionally category)
# =========================
@csrf_exempt
def update_note(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request"}, status=405)

    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    rec_id = data.get("id")
    note = data.get("note", "")
    category = data.get("category")

    if not rec_id:
        return JsonResponse({"error": "Missing id"}, status=400)

    try:
        record = OCRRecord.objects.get(id=rec_id, user=request.user)
    except OCRRecord.DoesNotExist:
        return JsonResponse({"error": "Record not found"}, status=404)

    record.note = note

    if category in {"food", "house", "move", "stuff", "other"}:
        record.category = category

    record.save(update_fields=["note", "category"])
    return JsonResponse({"ok": True})


# =========================
# API: AI classify from quick text
# =========================
@csrf_exempt
def ai_classify_text(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request"}, status=405)

    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    text = (data.get("text") or "").strip()
    amount = extract_amount_from_quick_text(text) or 0
    #category = classify_category_from_text(text)
    category, conf, meta = classify_category(text)

    return JsonResponse({
        "category": category,
        "amount": amount or 0,
        "confidence": conf,
        "mode": meta.get("mode"),
        "vendor": meta.get("vendor"),
        })


# =========================
# API: Save quick add
# =========================
@csrf_exempt
def quick_add(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request"}, status=405)

    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    text = (data.get("text") or "").strip()
    if not text:
        return JsonResponse({"error": "Missing text"}, status=400)

    category = (data.get("category") or "auto").strip()
    note = (data.get("note") or "").strip()

    if category == "auto":
        category, conf, meta = classify_category(text)

    if category not in {"food", "house", "move", "stuff", "other"}:
        category = "other"

    amount = extract_amount_from_quick_text(text) or 0

    record = OCRRecord.objects.create(
        user=request.user,
        image=None,
        raw_text=text,
        total_amount=int(amount),
        category=category,
        note=note,
        source="quick",
    )

    return JsonResponse({
        "id": record.id,
        "total_amount": record.total_amount,
        "category": record.category,
    })


@csrf_exempt
def remember_vendor_rule(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request"}, status=405)

    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    pattern = (data.get("pattern") or "").strip()
    category = (data.get("category") or "other").strip()
    priority = data.get("priority", 10)

    if not pattern:
        return JsonResponse({"error": "Missing pattern"}, status=400)
    if category not in {"food","house","move","stuff","other"}:
        return JsonResponse({"error": "Invalid category"}, status=400)

    try:
        priority = int(priority)
    except:
        priority = 10

    obj, _ = VendorRule.objects.update_or_create(
        pattern=pattern,
        defaults={"category": category, "priority": priority}
    )

    return JsonResponse({"ok": True, "pattern": obj.pattern, "category": obj.category, "priority": obj.priority})

remember_vendor = remember_vendor_rule


# =========================
# API: Stats (today/month/top category)
# =========================
CATEGORY_LABEL = {
    "food": "Ăn uống",
    "house": "Nhà cửa",
    "move": "Đi lại",
    "stuff": "Tiêu dùng",
    "other": "Khác",
}
def _month_range(year: int, month: int, tz):
    last_day = calendar.monthrange(year, month)[1]
    start = datetime(year, month, 1, 0, 0, 0, tzinfo=tz)
    end = datetime(year, month, last_day, 23, 59, 59, 999999, tzinfo=tz)
    return start, end, last_day

def _prev_year_month(year: int, month: int):
    if month == 1:
        return year - 1, 12
    return year, month - 1

def stats(request):
    if request.method != "GET":
        return JsonResponse({"error": "Invalid request"}, status=405)

    tz = timezone.get_current_timezone()
    now = timezone.localtime(timezone.now())

    try:
        year = int(request.GET.get("year") or now.year)
        month = int(request.GET.get("month") or now.month)
        if month < 1 or month > 12:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Invalid year/month"}, status=400)

    start_month, end_month, last_day = _month_range(year, month, tz)
    prev_year, prev_month = _prev_year_month(year, month)
    start_prev, end_prev, prev_last_day = _month_range(prev_year, prev_month, tz)

    qs_month = OCRRecord.objects.filter(user=request.user, created_at__gte=start_month, created_at__lte=end_month)
    qs_prev = OCRRecord.objects.filter(user=request.user, created_at__gte=start_prev, created_at__lte=end_prev)

    month_total = qs_month.aggregate(s=Sum("total_amount"))["s"] or 0
    prev_total = qs_prev.aggregate(s=Sum("total_amount"))["s"] or 0

    budget_obj = get_budget(request.user)
    monthly_budget = int(budget_obj.monthly_budget or 0)

    is_over_budget = (monthly_budget > 0 and int(month_total) > monthly_budget)
    budget_percent = None
    if monthly_budget > 0:
        budget_percent = round(int(month_total) * 100.0 / monthly_budget, 2)

    start_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_total = OCRRecord.objects.filter(user=request.user, created_at__gte=start_day).aggregate(s=Sum("total_amount"))["s"] or 0

    if prev_total and prev_total > 0:
        growth_pct = round((month_total - prev_total) * 100.0 / prev_total, 2)
    else:
        growth_pct = None  

    by_cat = list(
        qs_month.values("category")
        .annotate(total=Sum("total_amount"))
        .order_by("-total")
    )
    top_category = by_cat[0]["category"] if by_cat else "other"

    day_map = {d: 0 for d in range(1, last_day + 1)}
    daily = (qs_month.extra(select={"day": "EXTRACT(day FROM created_at)"})
                    .values("day")
                    .annotate(total=Sum("total_amount"))
                    .order_by("day"))
    for row in daily:
        d = int(row["day"])
        day_map[d] = int(row["total"] or 0)

    return JsonResponse({
        "meta": {
            "year": year,
            "month": month,
            "prev_year": prev_year,
            "prev_month": prev_month,
        },
        "kpi": {
            "today_total": int(today_total),
            "month_total": int(month_total),
            "prev_month_total": int(prev_total),
            "growth_pct": growth_pct,
            "top_category": top_category,
            "top_category_label": CATEGORY_LABEL.get(top_category, top_category),
        },
        "chart_daily": {
            "labels": [str(d) for d in range(1, last_day + 1)],
            "values": [day_map[d] for d in range(1, last_day + 1)],
        },
        "chart_category": {
            "labels": [CATEGORY_LABEL.get(x["category"], x["category"]) for x in by_cat],
            "values": [int(x["total"]) for x in by_cat],
        },
        "budget": {
            "monthly_budget": monthly_budget,
            "is_over_budget": is_over_budget,
            "budget_percent": budget_percent,
        }
    })


@csrf_exempt
def update_amount(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request"}, status=405)

    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    rec_id = data.get("id")
    new_amount = data.get("new_amount")
    reason = (data.get("reason") or "").strip()

    if not rec_id:
        return JsonResponse({"error": "Missing id"}, status=400)

    try:
        new_amount = int(str(new_amount).replace(",", "").replace(".", ""))
    except Exception:
        return JsonResponse({"error": "Invalid new_amount"}, status=400)

    try:
        record = OCRRecord.objects.get(id=rec_id, user=request.user)
    except OCRRecord.DoesNotExist:
        return JsonResponse({"error": "Record not found"}, status=404)

    old_amount = int(record.total_amount or 0)
    if new_amount != old_amount:
        OCRAmountEditLog.objects.create(
            record=record,
            old_amount=old_amount,
            new_amount=new_amount,
            reason=reason or None
        )
        record.total_amount = new_amount
        record.save(update_fields=["total_amount"])

    return JsonResponse({"ok": True, "old_amount": old_amount, "new_amount": new_amount})


def get_amount_logs(request, record_id: int):
    if request.method != "GET":
        return JsonResponse({"error": "Invalid request"}, status=405)

    logs = (OCRAmountEditLog.objects
            .filter(record_id=record_id, record__user=request.user)
            .order_by("-edited_at")[:50])

    return JsonResponse({
        "record_id": record_id,
        "logs": [
            {
                "old_amount": l.old_amount,
                "new_amount": l.new_amount,
                "reason": l.reason or "",
                "edited_at": l.edited_at.isoformat(),
            }
            for l in logs
        ]
    })

RECEIPT_KEYWORDS = [
    "hóa đơn", "hoa don", "vat", "tổng", "tong", "thành tiền", "thanh tien",
    "subtotal", "total", "cash", "change", "vnd", "vnđ", "đ", "đồng",
    "cửa hàng", "sieu thi", "siêu thị", "mart", "invoice", "receipt"
]

def export_report_excel(request):
    try:
        month = int(request.GET.get("month"))
        year = int(request.GET.get("year"))
    except:
        return HttpResponse("Invalid month/year", status=400)

    tz = timezone.get_current_timezone()
    last_day = calendar.monthrange(year, month)[1]
    start = timezone.datetime(year, month, 1, tzinfo=tz)
    end = timezone.datetime(year, month, last_day, 23, 59, 59, tzinfo=tz)

    records = OCRRecord.objects.filter(
        user=request.user,
        created_at__gte=start,
        created_at__lte=end
    ).order_by("created_at")

    wb = Workbook()
    ws = wb.active
    ws.title = "Chi tiêu"

    ws.append([
        "STT", "Ngày", "Danh mục", "Số tiền (VND)",
        "Nguồn", "Ghi chú"
    ])

    total = 0
    for idx, r in enumerate(records, start=1):
        note_text = r.note or ""

        edits_qs = (OCRAmountEditLog.objects
                    .filter(record=r)
                    .order_by("edited_at"))

        edits = list(edits_qs)
        if edits:
            max_show = 10
            total_edits = len(edits)
            show_edits = edits[-max_show:]  
            remaining = total_edits - len(show_edits)

            parts = []
            for e in show_edits:
                old_v = f"{int(e.old_amount):,}".replace(",", ".")
                new_v = f"{int(e.new_amount):,}".replace(",", ".")
                ts = timezone.localtime(e.edited_at).strftime("%d/%m %H:%M")
                p = f"[{ts}] {old_v} → {new_v}"
                if e.reason:
                    p += f" ({e.reason})"
                parts.append(p)

            edit_info = "Sửa tiền: " + "; ".join(parts)
            if remaining > 0:
                edit_info += f"; ...(còn {remaining} lần sửa)"

            note_text = (note_text + " | " if note_text else "") + edit_info

        ws.append([
            idx,
            r.created_at.strftime("%d/%m/%Y"),
            r.get_category_display(),
            r.total_amount,
            r.get_source_display(),
            note_text
        ])
        total += r.total_amount


    ws.append([])
    ws.append(["", "", "TỔNG CỘNG", total])

    filename = f"bao_cao_chi_tieu_{month}_{year}.xlsx"
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    wb.save(response)
    return response

def get_budget(user):
    obj, _ = BudgetSetting.objects.get_or_create(user=user, defaults={"monthly_budget": 3000000})
    return obj

@csrf_exempt
@login_required
def set_budget(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request"}, status=405)

    try:
        data = json.loads(request.body or "{}")
        budget = int(str(data.get("monthly_budget")).replace(",", "").replace(".", ""))
        if budget <= 0:
            raise ValueError
    except:
        return JsonResponse({"error": "Invalid monthly_budget"}, status=400)

    obj = get_budget(request.user)
    obj.monthly_budget = budget
    obj.save(update_fields=["monthly_budget"])

    return JsonResponse({"ok": True, "monthly_budget": obj.monthly_budget})

@csrf_exempt
@login_required
def get_budget_api(request):
    if request.method != "GET":
        return JsonResponse({"error": "Invalid request"}, status=405)

    obj = get_budget(request.user)

    return JsonResponse({
        "monthly_budget": int(obj.monthly_budget or 0)
    })


