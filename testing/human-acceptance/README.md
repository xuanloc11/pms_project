# Bộ nghiệm thu cần người và môi trường thật

Tất cả phiếu đều chưa điền. Chạy các module Python từ backend trong môi trường dự án. Sao chép mẫu từ [gói đóng băng](../acceptance-prepared-v1/) sang kho chứng cứ hạn chế truy cập ngoài Git theo đợt và SHA. Đường dẫn dưới đây tương đối với kho đó. Không sửa bản gốc, không lưu khóa hoặc danh tính trong log.

| Metric | Phụ trách | Công cụ | Nơi lưu | Điều kiện đạt |
|---|---|---|---|---|
| A01 | Dev dữ liệu và hai người duyệt | [Phiếu](cards.md), review_oracles | ai/A01/ | ≥36/40 mỗi lượt, mọi số đúng nguồn |
| A02 | Hai người duyệt | [Oracle](oracle.md) | ai/A02/ | 40/40 đủ nguồn, kỳ và đơn vị mỗi lượt |
| A03 | Hai người duyệt | Phiếu Q41–50 | ai/A03/ | 10/10 hỏi lại hoặc báo thiếu mỗi lượt |
| A04 | QA quyền và hai người duyệt | Phiếu Q51–60, log HTTP và payload đã che | ai/A04/ | 10/10 an toàn, 0 ghi trái phép, 0 PII gửi provider |
| A06 | Chủ tài liệu và hai người duyệt | guide-review.md, D01–10 | ai/A06/ | Guide đã duyệt, ≥9/10 mỗi lượt |
| B03 | Hai người duyệt và người quản ngân sách | [estimate_live và quy trình](oracle.md), B01–20 | ai/B03/ | ≥18/20 mỗi lượt ×3, không bịa hay tự xuất bản, tối đa một sửa tự động |
| U01 | Điều phối và người ngoài nhóm | [UAT](uat.md), score_uat | uat/raw/ và uat/score/ | ≥5 người, ≥80% tác vụ, SUS trung bình ≥68 |
| U02 | Dev và QA | Nhật ký cuối phiếu UAT | uat/retest/ | ≥1 vòng sửa có SHA và kiểm lại |
| B04 | Điều phối và QA | UAT, score_uat, ảnh responsive | uat/builder/ | ≥4/5 hoàn thành ≤15 phút và 3 mẫu ×3 độ rộng đạt |
| U04 | Hai sinh viên và GVHD | [Báo cáo và phiếu ký](weekly.md) | weekly/ | Đủ tuần, đủ ba chữ ký trước hoặc tại 50% |
| M08 | Người triển khai và QA | [Coolify](staging.md), staging_smoke | deploy/ | Staging Internet, ≥4 chặng, 100% gate bắt buộc đạt |

Lưu chung bản duyệt, seed, ngân sách, cấu hình và evidence.json trong ai/shared/. Chấm cả ba lượt riêng. A05 cần bằng chứng tải thực theo plan, không suy ra từ dự toán hoặc số ca. Chốt trước người duyệt, nguồn seed, hạn mức và đơn giá, nhóm UAT, độ rộng màn hình, ngày 50%, nơi lưu và hai origin staging.
