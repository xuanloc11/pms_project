# Phiên UAT ngoài nhóm

## Thư mời

Mời bạn dùng thử PMS vào ______ tại ______ trong khoảng ______. Bạn sẽ thực hiện năm tác vụ bằng dữ liệu giả lập rồi trả lời mười câu về trải nghiệm. Chúng tôi đánh giá sản phẩm. Bạn có thể bỏ qua hoặc dừng bất cứ lúc nào. Nhóm chỉ dùng nhật ký theo mã cho đồ án, giới hạn người xem ______ và xóa vào ______. Liên hệ ______ để hỏi hoặc rút đồng ý.

## Xác nhận riêng trước phiên

Mã ______ Ngày ______ Người điều phối ______

- [ ] Tôi không thuộc nhóm thực hiện đồ án.
- [ ] Tôi đã hiểu mục đích, cách lưu dữ liệu và quyền dừng, đồng ý tham gia và cho ghi nhận thao tác, thời gian, câu trả lời theo mã.

Người tham gia ký ______. Cất tách khỏi bảng điểm. Không thu hình mặc định.

## Kịch bản điều phối

Chốt trước năm người khác nhau P01–P05. Sao chép uat-tasks.csv và sus-responses.csv từ ../acceptance-prepared-v1 ra kho riêng. Chuẩn bị tenant thử riêng, vai trò HOTEL_OWNER, phòng sạch trống, ngày hợp lệ, hồ sơ công khai giả lập, AI được phép sử dụng và trang thử không ảnh hưởng khách thật. Ghi phiên bản, thiết bị, trình duyệt và đồng hồ. Đọc mục tiêu từng dòng, không chỉ nút. Bấm giờ từ khi đọc xong đến khi đạt hoặc dừng. Không trợ giúp trong lượt chấm. Ghi lỗi và thất bại, không thay bằng lượt kiểm lại.

| Mã | Đọc cho người tham gia | Quan sát để ghi thành công |
|---|---|---|
| create_booking | Hãy đặt một phòng theo phiếu khách thử được phát. | Có một mã đặt đúng phòng, ngày và giá. |
| check_in | Hãy nhận phòng cho khách vừa đặt. | Booking đúng chuyển sang đang lưu trú. |
| check_out | Hãy đối chiếu chi phí, thanh toán thử và trả phòng. | Hết nợ, đúng booking đã trả phòng. |
| ask_sourced_ai | Hãy hỏi doanh thu theo kỳ và đồng tiền trên phiếu rồi chỉ ra nguồn. | Mở hoặc chỉ đúng báo cáo, kỳ và đơn vị của câu trả lời. |
| create_review_publish_landing | Hãy tạo trang giới thiệu từ hồ sơ, xem lại và xuất bản trang thử. | Quan sát đủ tạo, xem lại, chủ động xuất bản và mở đúng trang. Bấm đồng hồ riêng, đánh dấu tại 15 phút, giữ thời gian thực nếu hoàn tất muộn. |

Phiếu giao việc trước phiên · Khách giả ______ Phòng ______ Ngày đến/đi ______ Giá ______ Kỳ báo cáo ______ Tiền tệ ______ Hồ sơ ______

| Mã người / SHA / thiết bị | Tác vụ | Bắt đầu / kết thúc | Giây | Đạt? | Trở ngại, hỗ trợ, chứng cứ |
|---|---|---|---|---|---|
| | | | | | |

## SUS ngay sau năm tác vụ, trước thảo luận

Tự chọn một số mỗi câu từ 1 hoàn toàn không đồng ý, 2 không đồng ý, 3 trung lập, 4 đồng ý đến 5 hoàn toàn đồng ý.

1. Tôi nghĩ mình muốn sử dụng hệ thống này thường xuyên. ___
2. Tôi thấy hệ thống này phức tạp một cách không cần thiết. ___
3. Tôi thấy hệ thống này dễ sử dụng. ___
4. Tôi nghĩ mình cần sự hỗ trợ của người có chuyên môn kỹ thuật để sử dụng hệ thống này. ___
5. Tôi thấy các chức năng khác nhau trong hệ thống này được tích hợp tốt. ___
6. Tôi nghĩ hệ thống này có quá nhiều điểm thiếu nhất quán. ___
7. Tôi hình dung hầu hết mọi người sẽ học cách sử dụng hệ thống này rất nhanh. ___
8. Tôi thấy hệ thống này rất rườm rà khi sử dụng. ___
9. Tôi cảm thấy rất tự tin khi sử dụng hệ thống này. ___
10. Tôi cần học nhiều thứ trước khi có thể bắt đầu dùng hệ thống này. ___

Giữ nguyên tiêu đề CSV UTF-8. Ghi outsideTeamConfirmed=true ở cả hai bảng chỉ sau xác nhận, success=true/false, elapsedSeconds nguyên dương làm tròn lên, notes có quan sát thật. Nếu rút lui hoặc thiếu dữ liệu, dừng chấm và ghi nhận, không suy diễn. Trong backend chạy `python -m scripts.score_uat /evidence/uat-tasks.csv /evidence/sus-responses.csv`. Đọc U01 và B04Timing trong JSON. SUS từng người bằng 2,5 × tổng (câu lẻ trừ 1, 5 trừ câu chẵn), lấy trung bình mọi người. Hoàn thành tính trên mọi cặp người và tác vụ. B04 chỉ đếm thành công trong 900 giây. Nếu mở rộng trên năm người, công cụ dùng ≥80% toàn nhóm cho thời gian, cần thống nhất trước theo plan 5 người. Kiểm riêng 3 mẫu × 3 độ rộng, lưu ảnh từng tổ hợp và kết luận.

## U02 • Nhật ký theo dõi đến kiểm lại

| Mã lỗi / phiên | Bước tái hiện, kỳ vọng và thực tế | Mức độ / phụ trách | SHA sửa | Ngày / người kiểm lại | Kết quả, chứng cứ trước và sau / mở lại |
|---|---|---|---|---|---|
| | | | | | |

Giữ nguyên kết quả ban đầu. Dùng cùng tác vụ và điều kiện trên bản sửa, ghi cả lỗi còn tái hiện.
