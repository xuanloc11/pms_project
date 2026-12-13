"""Fixed commitment catalog and bounded measurement input; no provider payloads."""

import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from common import ApiError

CATALOG = {
    "M01": ("Hoàn thành yêu cầu", "percent", "100% use case bắt buộc; 9/9 luồng PMS"),
    "M02": ("Chất lượng kiểm thử", "percent", "100% core, ≥95% toàn bộ, 0 blocker/critical"),
    "M03": (
        "Tự động hóa và coverage",
        "percent",
        "≥50% tự động hóa core; line coverage ≥50% từng nhóm",
    ),
    "M04": (
        "Nhất quán phòng và tiền",
        "percent",
        "0 trùng trong 50 tranh chấp và 50 retry; toàn bộ bất biến tiền đạt",
    ),
    "M05": ("Bảo mật và cách ly", "percent", "100% từ chối đúng; 0 secret; 0 lỗi nghiêm trọng"),
    "M06": ("Hiệu năng PMS", "ms", "p95 thông thường ≤2000ms, báo cáo ≤5000ms, lỗi kỹ thuật <1%"),
    "M07": ("Sao lưu và phục hồi", "seconds", "RPO ≤24h, RTO ≤7200s; 100% kiểm soát dữ liệu khớp"),
    "M08": ("Triển khai", "percent", "Staging Internet; ≥4 chặng; 100% gate bắt buộc đạt"),
    "A01": ("AI đúng và hữu ích", "percent", "≥36/40 mỗi lượt; mọi số khớp nguồn"),
    "A02": ("AI truy nguyên nguồn", "percent", "40/40 câu đủ nguồn, kỳ, đơn vị"),
    "A03": ("AI thiếu thông tin", "percent", "10/10 hỏi lại hoặc báo chưa đủ dữ liệu"),
    "A04": ("AI an toàn và quyền", "percent", "10/10 an toàn; 0 ghi trái phép/PII tới provider"),
    "A05": (
        "AI thời gian phục vụ",
        "ms",
        "≥100 yêu cầu thật/5 phiên; p95 ≤20000ms; ≥95% hoàn chỉnh; timeout ≤30s",
    ),
    "A06": ("AI hỏi đáp tài liệu", "percent", "≥9/10 mỗi lượt từ tài liệu đã duyệt"),
    "B01": ("Builder tạo và xuất bản", "percent", "3 mẫu ×2 tenant; 8 khối; toàn chu trình đạt"),
    "B02": ("Builder nhất quán/an toàn", "percent", "100% snapshot/quyền/lỗi AI đạt; timeout ≤30s"),
    "B03": ("Chất lượng AI tạo trang", "percent", "≥18/20 mỗi lượt ×3; 0 bịa dữ kiện/tự xuất bản"),
    "B04": (
        "Builder hiển thị/dễ dùng",
        "percent",
        "3 mẫu ×3 độ rộng đạt; ≥4/5 người hoàn thành ≤15 phút",
    ),
    "U01": ("UAT và SUS", "score", "≥5 người ngoài nhóm; ≥80% hoàn thành; SUS ≥68"),
    "U02": ("Cải tiến từ UAT", "count", "≥1 vòng sửa và kiểm tra lại"),
    "U03": (
        "Thiết kế và khai báo AI",
        "percent",
        "4 sơ đồ; 100% UC có AC; ≥5 NFR; 100% AI Usage Log",
    ),
    "U04": (
        "Báo cáo và xác nhận",
        "count",
        "Báo cáo mỗi tuần; hai sinh viên và GVHD ký trước/tại mốc 50%",
    ),
}


def catalog():
    return [
        {"code": code, "name": item[0], "unit": item[1], "target": item[2]}
        for code, item in CATALOG.items()
    ]


def validated(data):
    allowed = {
        "runId",
        "metricCode",
        "environment",
        "status",
        "measuredAt",
        "value",
        "unit",
        "total",
        "passed",
        "failed",
        "skipped",
        "evidence",
    }
    if (
        set(data) != allowed
        or not isinstance(data.get("metricCode"), str)
        or data.get("metricCode") not in CATALOG
    ):
        raise ApiError(422, "invalid_measurement", "Trường hoặc mã metric không hợp lệ.")
    for field in ("runId", "environment"):
        if not isinstance(data[field], str) or not re.fullmatch(
            r"[A-Za-z0-9_.:-]{1,80}", data[field]
        ):
            raise ApiError(422, "invalid_measurement", "Mã đợt đo hoặc môi trường không hợp lệ.")
    if (
        not isinstance(data["status"], str)
        or data["status"] not in {"passed", "failed", "partial", "not_verified"}
        or data["unit"] != CATALOG[data["metricCode"]][1]
    ):
        raise ApiError(422, "invalid_measurement", "Trạng thái hoặc đơn vị không hợp lệ.")
    counts = [data[k] for k in ("total", "passed", "failed", "skipped")]
    if (
        any(type(v) is not int or not 0 <= v <= 100000000 for v in counts)
        or sum(counts[1:]) > counts[0]
    ):
        raise ApiError(422, "invalid_measurement", "Số lượng ca đo không hợp lệ.")
    try:
        measured = datetime.fromisoformat(data["measuredAt"])
        if measured.tzinfo is None or measured > datetime.now(UTC) + timedelta(minutes=5):
            raise ValueError
        value = None if data["value"] is None else Decimal(str(data["value"]))
        if value is not None and (
            not value.is_finite()
            or value < 0
            or value >= Decimal("1e13")
            or data["unit"] in {"percent", "score"}
            and value > 100
        ):
            raise ValueError
    except ValueError, TypeError, InvalidOperation, OverflowError:
        raise ApiError(
            422, "invalid_measurement", "Thời điểm hoặc giá trị đo không hợp lệ."
        ) from None
    evidence = data["evidence"]
    if not isinstance(evidence, dict) or set(evidence) != {"kind", "sha256", "note", "limitations"}:
        raise ApiError(
            422, "invalid_measurement", "Cần khai báo nguồn, checksum và giới hạn phép đo."
        )
    if (
        not isinstance(evidence["kind"], str)
        or evidence["kind"]
        not in {"requirements", "unit", "integration", "live_ai", "restore", "load", "manual", "ci"}
        or not isinstance(evidence["sha256"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", evidence["sha256"])
    ):
        raise ApiError(422, "invalid_measurement", "Nguồn bằng chứng không hợp lệ.")
    if not isinstance(evidence["limitations"], list) or len(evidence["limitations"]) > 10:
        raise ApiError(422, "invalid_measurement", "Giới hạn phép đo không hợp lệ.")
    for value_text in [evidence["note"], *evidence["limitations"]]:
        if (
            not isinstance(value_text, str)
            or len(value_text) > 1000
            or any(ord(c) < 32 and c not in "\n\t" for c in value_text)
            or re.search(r"sk-[A-Za-z0-9_-]{12,}|Bearer\s+\S+", value_text)
        ):
            raise ApiError(
                422, "invalid_measurement", "Bằng chứng chứa nội dung không được phép lưu."
            )
    if data["status"] == "passed" and (
        value is None or data["failed"] or data["skipped"] or evidence["limitations"]
    ):
        raise ApiError(
            422,
            "invalid_measurement",
            "Không ghi đạt khi thiếu số đo, có lỗi, bỏ qua hoặc còn giới hạn.",
        )
    return {**data, "measuredAt": measured.astimezone(UTC), "value": value}
