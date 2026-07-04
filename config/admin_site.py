from django.contrib.admin import AdminSite

class MyAdminSite(AdminSite):
    site_header = "Trang quản trị OCR Hóa đơn"
    site_title = "OCR Admin"
    index_title = "Quản lý hệ thống"

    def get_app_list(self, request, app_label=None):
        app_list = super().get_app_list(request, app_label)

        # ✅ Ẩn app "ocr" khỏi index (không hiện Ocr records nữa)
        app_list = [app for app in app_list if app.get("app_label") != "ocr"]

        # ✅ Ẩn app auth (Groups/Users mặc định của Django)
        # (Nếu bạn chỉ muốn ẩn Groups mà vẫn dùng Permissions thì comment dòng này)
        app_list = [app for app in app_list if app.get("app_label") != "auth"]

        return app_list

admin_site = MyAdminSite(name="myadmin")
