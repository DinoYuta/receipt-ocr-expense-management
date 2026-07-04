from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import redirect

urlpatterns = [
    path("", lambda request: redirect("/ocr/")),
    path('admin/', admin.site.urls),
    path("", include("accounts.urls")),
    path("ocr/", include(("ocr_ported.urls", "ocr_ported"), namespace="ocr_ported")),
]

# Cho phép load ảnh từ MEDIA
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
