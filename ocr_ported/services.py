import re
import easyocr
import numpy as np
import cv2
from PIL import Image

try:
    import pytesseract
except Exception:
    pytesseract = None

reader = easyocr.Reader(["en", "vi"], gpu=False)

AMOUNT_REGEXES = [
    r"(?i)(?:total|amount|tổng|thanh toán|số tiền|so tien)\s*[:\-]?\s*([\d\.,\s]+)",
    r"([\d]{1,3}(?:[.,][\d]{3})*(?:[.,][\d]{1,2})?)\s*(?:VND|VNĐ|USD|USD\$|\$|đ)?",
]


def extract_amounts(text: str):
    lines = (text or "").splitlines()
    candidates = []

    for line in lines:
        for rx in AMOUNT_REGEXES:
            m = re.search(rx, line)
            if not m:
                continue

            raw = m.group(1)
            raw_clean = raw.replace(" ", "").replace(".", "").replace(",", "")

            try:
                val = int(raw_clean)
            except Exception:
                continue

            cur = None
            if re.search(r"vnd|vnđ|đ", line, re.I):
                cur = "VND"
            elif re.search(r"\$", line) or re.search(r"usd", line, re.I):
                cur = "USD"

            candidates.append((val, cur, line.strip()))

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0]


def _read_image_unicode_safe(image_path: str):
    """
    Đọc ảnh bằng np.fromfile + cv2.imdecode để tránh lỗi đường dẫn có dấu tiếng Việt.
    """
    data = np.fromfile(image_path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)

    if img is None:
        return None

    return img


def run_ocr(image_path: str) -> str:
    raw_text = ""

    # Ưu tiên EasyOCR nhưng đọc ảnh kiểu unicode-safe
    try:
        img = _read_image_unicode_safe(image_path)
        if img is not None:
            ocr_result = reader.readtext(img, detail=0)
            raw_text = "\n".join(ocr_result)
    except Exception as e:
        print("EasyOCR error:", e)
        raw_text = ""

    # Fallback sang pytesseract nếu EasyOCR không đọc được
    if not raw_text and pytesseract is not None:
        try:
            img = Image.open(image_path)
            raw_text = pytesseract.image_to_string(img, lang="vie+eng")
        except Exception as e:
            print("Tesseract OCR error:", e)
            raw_text = ""

    return raw_text or ""