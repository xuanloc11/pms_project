"""Versioned, approval-gated extractive retrieval with BM25 ranking."""

import hashlib
import json
import math
import re
from collections import Counter

from .domain import normalized

ALIASES = {
    "booking": "dat phong booking reservation",
    "checkin": "nhan phong check in check-in",
    "checkout": "tra phong check out check-out cong no",
    "payment": "thanh toan thu tien payment idempotency",
    "refund": "hoan tien refund",
    "housekeeping": "buong phong phong sach don phong housekeeping",
    "rates": "gia ban gia phong rates",
    "ota": "ota channex dong bo anh xa",
    "marketing": "landing marketing xuat ban",
    "security": "quyen bao mat permission security khach san",
}
STOP_WORDS = set(
    "toi ban cho lam the nao cach huong dan quy trinh la va cua cac mot khi co can duoc voi de the how to a the is in do please".split()
)

VERSION = "pms-guide-2026-12-12-v1"
GUIDE = {
    "booking": (
        "Đặt phòng",
        "Chọn khách sạn, phòng và khoảng lưu trú; kiểm tra báo giá trước khi lưu. Không tạo lại booking khi chưa xác định kết quả yêu cầu cũ. Khóa thao tác cũ với nội dung khác bị từ chối.",
    ),
    "checkin": (
        "Nhận phòng",
        "Mở đặt phòng đã xác nhận, kiểm tra ngày lưu trú và tình trạng phòng. Chỉ nhận phòng khi phòng đáp ứng điều kiện buồng phòng và người dùng có quyền. Chatbot không nhận phòng thay người dùng.",
    ),
    "checkout": (
        "Trả phòng",
        "Đối chiếu dịch vụ, tiền đã thu và công nợ trước khi trả phòng. Không trả phòng khi còn nợ theo quy tắc PMS. Kiểm tra nhiệm vụ buồng phòng sau trả phòng.",
    ),
    "payment": (
        "Thu tiền",
        "Kiểm tra khách sạn, booking, tiền tệ, số tiền và phương thức trước khi thu. Khi gửi lại cùng thao tác, dùng lại khóa idempotency để tránh ghi trùng. Không cộng các đồng tiền khác nhau.",
    ),
    "refund": (
        "Hoàn tiền",
        "Chọn khoản thu gốc và số tiền hợp lệ. Không hoàn vượt số tiền có thể hoàn. Khi chưa xác định kết quả, kiểm tra giao dịch cũ trước khi gửi yêu cầu mới.",
    ),
    "housekeeping": (
        "Buồng phòng",
        "Nhân viên cập nhật nhiệm vụ được phân công; người có quyền kiểm tra xác nhận phòng sạch. Hoàn tất nhiệm vụ và xác nhận sạch là hai bước có quyền riêng.",
    ),
    "rates": (
        "Giá bán",
        "Giá theo ngày và gói giá chỉ áp dụng theo điều kiện đã cấu hình. Kiểm tra ngày, tiền tệ, mở/đóng bán và phạm vi trước khi lưu. Giao dịch đã ghi nhận giữ snapshot giá lịch sử.",
    ),
    "ota": (
        "OTA/Channex",
        "Kiểm tra kết nối và ánh xạ loại phòng/gói giá trước khi đồng bộ. Theo dõi hàng đợi, log và ngoại lệ. Retry phải giữ định danh thao tác; kết quả mô phỏng không chứng minh OTA production.",
    ),
    "marketing": (
        "Landing page",
        "Chọn mẫu, sửa bản nháp và lưu. AI chỉ tạo đề xuất; bấm Áp dụng rồi xem trước, duyệt đúng phiên bản và xuất bản. Sửa nháp không đổi trang công khai. Thu hồi để chặn URL công khai.",
    ),
    "security": (
        "Quyền và dữ liệu",
        "Mỗi khách sạn có phạm vi truy cập riêng. Quản trị hệ thống không tự có quyền nghiệp vụ khách sạn. Chatbot chỉ đọc nguồn được cấp phép, không chạy SQL hoặc thay đổi booking, tiền, giá hay xuất bản trang.",
    ),
}


def guide_digest():
    return hashlib.sha256(
        json.dumps(
            {"version": VERSION, "guide": GUIDE},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def retrieve(topic, *, approved_digest=None):
    if approved_digest != guide_digest():
        return None
    if topic == "payments":
        topic = "payment"
    item = GUIDE.get(topic)
    if not item:
        return None
    title, content = item
    return {"id": f"{VERSION}#{topic}", "title": title, "version": VERSION, "content": content}


def tokens(text):
    return [word for word in re.findall(r"\w+", normalized(text)) if word not in STOP_WORDS]


def search(question, *, approved_digest=None, limit=3):
    """BM25(k1=1.5, b=.75); no unapproved text, embeddings or external IO."""
    if approved_digest != guide_digest():
        return []
    documents = {
        topic: Counter(tokens(title + " " + content + " " + ALIASES[topic]))
        for topic, (title, content) in GUIDE.items()
    }
    lengths = {topic: sum(words.values()) for topic, words in documents.items()}
    average = sum(lengths.values()) / len(lengths)
    query = set(tokens(question))
    ranked = []
    for topic, words in documents.items():
        overlap = query & words.keys()
        # Require two content tokens; avoid irrelevant hits on a generic word.
        if len(overlap) < 2 and not (
            query & {"ota", "channex", "housekeeping", "refund", "idempotency"} & words.keys()
        ):
            continue
        score = 0.0
        for term in overlap:
            frequency = sum(term in doc for doc in documents.values())
            inverse = math.log(1 + (len(documents) - frequency + 0.5) / (frequency + 0.5))
            count = words[term]
            score += (
                inverse * count * 2.5 / (count + 1.5 * (0.25 + 0.75 * lengths[topic] / average))
            )
        ranked.append((score, topic))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [
        {**retrieve(topic, approved_digest=approved_digest), "score": round(score, 4)}
        for score, topic in ranked[: max(1, min(limit, 3))]
    ]
