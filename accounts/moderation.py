import hashlib

def sha256_file(f) -> str:
    """f là InMemoryUploadedFile/TemporaryUploadedFile"""
    h = hashlib.sha256()
    for chunk in f.chunks():
        h.update(chunk)
    return h.hexdigest()

def moderate_image_demo(file_obj) -> tuple[str, str, float]:
    """
    Return: (level, reason, score)
    CLEAN / WARN / REVIEW / BAN
    Demo rule: file quá lớn / tên file đáng ngờ -> REVIEW/WARN
    (Bạn thay bằng ML thật sau)
    """
    name = (getattr(file_obj, "name", "") or "").lower()
    size = getattr(file_obj, "size", 0) or 0

    # demo rule
    if size > 8 * 1024 * 1024:
        return ("review", "Ảnh quá lớn, cần kiểm duyệt", 0.70)

    suspicious_words = ["gore", "blood", "dead", "horror", "xxx", "porn"]
    if any(w in name for w in suspicious_words):
        return ("review", "Tên file có dấu hiệu nhạy cảm", 0.75)

    # mặc định sạch
    return ("clean", "OK", 0.05)
