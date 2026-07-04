import re
import unicodedata
from .models import VendorRule

# CATEGORY_RULES: giữ nguyên y như bạn dán (copy vào đây)
CATEGORY_RULES = {
    "food": [
            # ===== QUÁN / THƯƠNG HIỆU (RẤT MẠNH) =====
        ("quan an", 12),
        ("nha hang", 12),
        ("quan com", 12),
        ("quan bun", 12),
        ("quan pho", 12),
        ("quan nhau", 12),

        ("highlands", 12),
        ("the coffee house", 12),
        ("phuc long", 12),
        ("starbucks", 12),
        ("gong cha", 12),
        ("koi the", 12),

        ("kfc", 10),
        ("lotteria", 10),
        ("mcdonald", 10),
        ("pizza hut", 10),
        ("domino", 10),

        # ===== ĐỒ UỐNG / MÓN (NHẸ HƠN) =====
        ("cafe", 2),
        ("ca phe", 2),
        ("coffee", 2),
        ("bac xiu", 2),
        ("tra sua", 2),
        ("tra chanh", 2),
        ("nuoc ep", 2),

        ("com", 1),
        ("pho", 1),
        ("bun", 1),
        ("mi", 1),
        ("hu tieu", 1),
        ("banh mi", 1),
        ("do an", 1),
    ],
    "move": [
        # app
        ("grab", 12), ("be", 12), ("gojek", 12),

        # xăng / gửi xe
        ("xang", 12), ("gui xe", 6), ("parking", 6),

        # xe khách / vận tải
        ("ve xe", 12),
        ("xe khach", 12),
        ("tuyen duong", 10),
        ("van tai", 10),
        ("nha xe", 10),
        ("ben xe", 10),

        # taxi / bus
        ("taxi", 8), ("bus", 6),
    ],

    "house": [
        # tiền nhà / trọ
        ("tien nha", 12),
        ("tien phong", 12),
        ("tien tro", 12),
        ("thue nha", 10),
        ("hop dong thue", 10),

        # điện
        ("tien dien", 12),
        ("dien luc", 10),
        ("hoa don dien", 12),
        ("evn", 10),
        ("cong ty dien", 8),

        # nước
        ("tien nuoc", 12),
        ("hoa don nuoc", 12),
        ("cap nuoc", 10),
        ("nuoc sach", 8),

        # internet / truyền hình
        ("internet", 10),
        ("wifi", 6),
        ("mang", 6),
        ("cap quang", 10),
        ("truyen hinh", 6),
        ("vtvcab", 8),

        # nhà mạng phổ biến VN
        ("vnpt", 10),
        ("viettel", 10),
        ("fpt", 10),
    ],
    "stuff": [
            # ===== SIÊU THỊ / CỬA HÀNG LỚN =====
        ("winmart", 12),
        ("coopmart", 12),
        ("bach hoa xanh", 12),
        ("go mart", 12),
        ("big c", 12),
        ("lotte mart", 12),
        ("aeon", 12),
        ("emart", 12),
        ("mega market", 12),

        # ===== CỬA HÀNG TIỆN LỢI =====
        ("circle k", 12),
        ("circlek", 12),
        ("gs25", 12),
        ("familymart", 12),
        ("mini stop", 12),
        ("7 eleven", 12),
        ("7-eleven", 12),
        ("7eleven", 12),
        ("kingfood", 10),

        # ===== NHÀ THUỐC / TIỆM TẠP HÓA =====
        ("guardian", 10),
        ("pharmacity", 12),
        ("long chau", 12),
        ("nhathuoc", 10),
        ("nha thuoc", 10),
        ("tap hoa", 8),
        ("tieu dung", 6),

        # ===== MUA SẮM ONLINE =====
        ("shopee", 12),
        ("lazada", 12),
        ("tiki", 12),
        ("sendo", 12),
        ("tiktok shop", 12),
        ("shop online", 10),
        ("don hang", 8),

        # ===== TỪ KHÓA CHUNG =====
        ("sieu thi", 8),
        ("cua hang", 6),
        ("ban le", 6),
        ("mart", 4),
    ],
    "other": []
}

def normalize_text(s: str) -> str:
    s = (s or "").lower()
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

# ... copy y nguyên classify_category_scoring, extract_vendor ...
def classify_category_scoring(text: str):
    s = normalize_text(text)
    scores = {k: 0 for k in CATEGORY_RULES.keys()}

    for cat, rules in CATEGORY_RULES.items():
        for kw, w in rules:
            if kw in s:
                scores[cat] += w

    best = max(scores, key=scores.get)
    confidence = scores[best]
    return (best if confidence > 0 else "other"), confidence, scores

#Lấy tên nhà cung cấp từ text OCR
def extract_vendor(text: str) -> str:
    stopwords = {
        "hoa don", "invoice", "cong ty", "company", "mst", "vat",
        "dia chi", "address", "thank you", "cam on", "tel", "phone",
        "so dien thoai", "dien thoai", "website", "hotline"
    }

    lines = [normalize_text(x) for x in (text or "").splitlines()]
    lines = [l for l in lines if l]

    # xét nhiều hơn 8 dòng một chút, vì có hóa đơn vendor nằm dòng 2-3
    for l in lines[:12]:
        if len(l) < 4:
            continue
        if sum(ch.isdigit() for ch in l) > 2:
            continue
        if any(sw in l for sw in stopwords):
            continue
        return l
    return ""

#Phân loại danh mục với rule nhà cung cấp + scoring
def classify_category(text: str):
    s = normalize_text(text)
    vendor = extract_vendor(text)

    if vendor and len(vendor) >= 6:
        rules = VendorRule.objects.order_by("-priority")
        for r in rules:
            p = normalize_text(r.pattern)
            if not p:
                continue
            if p in vendor or p in s:
                return r.category, 100, {"mode": "vendor_rule", "vendor": vendor, "pattern": r.pattern}

    cat, conf, scores = classify_category_scoring(text)
    return cat, conf, {"mode": "scoring", "vendor": vendor, "scores": scores}

def extract_amount_from_quick_text(text: str):
    if not text:
        return None

    s = text.lower().strip()

    # 25k
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*k\b", s, flags=re.IGNORECASE)
    if m:
        num = m.group(1).replace(",", ".")
        try:
            return int(float(num) * 1000)
        except Exception:
            pass

    # 50.000 / 1.234.567
    m2 = re.findall(r"\d{1,3}(?:[.,]\d{3})+", s)
    if m2:
        vals = []
        for x in m2:
            try:
                vals.append(int(x.replace(".", "").replace(",", "")))
            except Exception:
                pass
        if vals:
            return max(vals)

    # 150000
    m3 = re.findall(r"\b\d{5,9}\b", s)
    if m3:
        return max(int(x) for x in m3)

    return None

def extract_total_from_ocr_text(text: str):
    if not text:
        return 0

    def norm(s: str) -> str:
        s = (s or "").lower()
        s = unicodedata.normalize("NFD", s)
        s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
        s = re.sub(r"\s+", " ", s).strip()
        return s

    def parse_money(raw: str):
        if not raw:
            return None

        raw = str(raw).lower()
        raw = raw.replace("vnd", "")
        raw = raw.replace("vnđ", "")
        raw = raw.replace("đ", "")
        raw = raw.replace(" ", "")
        raw = raw.replace(".", "")
        raw = raw.replace(",", "")

        if not raw.isdigit():
            return None

        value = int(raw)

        # bỏ số lượng / STT quá nhỏ
        if value < 1000:
            return None

        # bỏ MST / SĐT quá dài
        if value > 999999999:
            return None

        return value

    def extract_numbers(line: str):
        patterns = [
            r"\d{1,3}(?:[.,]\d{3})+",
            r"\d{1,3}(?:\s\d{3})+",
            r"\b\d{5,9}\b",
        ]

        values = []
        for pattern in patterns:
            for raw in re.findall(pattern, line):
                value = parse_money(raw)
                if value is not None:
                    values.append(value)

        return values

    lines = [line.strip() for line in text.splitlines() if line.strip()]

    # Ưu tiên số tiền cuối cùng phải trả
    priority_keywords = [
        "so tien",
        "thanh tien",
        "can thanh toan",
        "khach phai tra",
        "tong thanh toan",
        "grand total",
        "amount due",
    ]

    # Ưu tiên thấp hơn vì có thể là trước giảm giá
    secondary_keywords = [
        "tong tien",
        "tong cong",
        "total",
        "tong",
    ]

    def find_by_keywords(keyword_list):
        candidates = []

        for idx, line in enumerate(lines):
            line_norm = norm(line)

            if any(k in line_norm for k in keyword_list):
                candidates.extend(extract_numbers(line))

                # OCR hay tách nhãn và số tiền thành dòng kế tiếp
                if idx + 1 < len(lines):
                    candidates.extend(extract_numbers(lines[idx + 1]))

                if idx + 2 < len(lines):
                    candidates.extend(extract_numbers(lines[idx + 2]))

        return candidates

    priority_candidates = find_by_keywords(priority_keywords)
    if priority_candidates:
        return max(priority_candidates)

    secondary_candidates = find_by_keywords(secondary_keywords)
    if secondary_candidates:
        return max(secondary_candidates)

    # Cuối cùng mới lấy số tiền lớn nhất hợp lý trong toàn bộ hóa đơn
    all_values = []
    for line in lines:
        line_norm = norm(line)

        # bỏ dòng dễ nhiễu
        if any(x in line_norm for x in ["mst", "ma so thue", "tax", "phone", "tel", "hotline", "dien thoai"]):
            continue

        all_values.extend(extract_numbers(line))

    return max(all_values) if all_values else 0