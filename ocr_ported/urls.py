from django.urls import path
from . import views

app_name = "ocr_ported"

urlpatterns = [
    path("", views.ocr_page, name="ocr_page"),
    path("profile/", views.profile_page, name="profile"),
    path("my-dropdown/", views.my_dropdown, name="my_dropdown"),

    path("upload-temp/", views.upload_temp, name="upload_temp"),
    path("ocr-save/", views.ocr_save, name="ocr_save"),
    path("update-note/", views.update_note, name="update_note"),

    path("ai-classify-text/", views.ai_classify_text, name="ai_classify_text"),
    path("quick-add/", views.quick_add, name="quick_add"),
    path("stats/", views.stats, name="stats"),
    path("update-amount/", views.update_amount, name="update_amount"),
    path("amount-logs/<int:record_id>/", views.get_amount_logs, name="get_amount_logs"),
    path("export-report/", views.export_report_excel, name="export_report_excel"),
    path("set-budget/", views.set_budget, name="set_budget"),
    path("get-budget/", views.get_budget_api, name="get_budget"),
    path("remember-vendor/", views.remember_vendor_rule, name="remember_vendor"),
]
