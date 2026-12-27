# TLCN quality and public contract checks

Bộ bổ sung cho mục 3 và mục 5 của hồ sơ TLCN. Các tầng được báo cáo riêng:

- Ruff/Oxlint/Prettier: phân tích tĩnh và quy ước mã.
- `test_secret_scan.py`: unit test cho scanner, kiểm khả năng phát hiện, che giá trị, phạm vi đọc và việc tái sử dụng review theo fingerprint chính xác.
- `frontend/tests/tlcn/public-quality.spec.js`: Playwright kiểm giao diện đăng nhập và ba kích thước màn hình.
- `postman/collections/tlcn-public-quality.postman_collection.json`: Newman kiểm hợp đồng HTTP public bằng GET/OPTIONS; không gửi tài khoản, sửa dữ liệu hoặc gọi AI.
- `collect_github.py`: đọc metadata CI và deployment/status từ GitHub; không kích hoạt workflow hoặc deploy.

## Chuẩn bị

Chạy từ gốc repository, dùng Python 3.14 trong venv backend và Node theo yêu cầu `frontend/package.json`. Cài dependency frontend từ lockfile nếu chưa có. Bộ Playwright dùng bản `@playwright/test` đã ghim trong frontend.

```powershell
npm.cmd install --prefix .tmp/tlcn-quality-runtime --ignore-scripts --no-audit --no-fund --save-exact newman@6.2.3
cd frontend
npm.cmd run test:browser:install
cd ..
```

Newman được cài trong runtime thử riêng, không thêm dependency vào ứng dụng. Khóa dependency của runtime đã dùng được đóng gói trong evidence để tra cứu. Không dùng `--insecure` hoặc tắt kiểm chứng HTTPS.

## Chạy

```powershell
.\backend\.venv\Scripts\python.exe testing/tlcn-quality/run_checks.py
.\backend\.venv\Scripts\python.exe testing/tlcn-quality/collect_github.py
```

`collect_github.py` cần GitHub CLI đã được đăng nhập với quyền đọc repository. Không ghi token vào lệnh hoặc hồ sơ. `run_checks.py` lưu đúng exit code, log, timestamp và tool version; trả nonzero khi một bước bắt buộc thất bại.

Chạy riêng để điều tra lỗi:

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s testing/tlcn-quality -p "test_*.py" -v
cd frontend
npm.cmd run test:browser -- --config=playwright.tlcn.config.js
cd ..
node .tmp/tlcn-quality-runtime/node_modules/newman/bin/newman.js run postman/collections/tlcn-public-quality.postman_collection.json --reporters cli,json,junit --reporter-json-export .tmp/newman-results.json --reporter-junit-export .tmp/newman-junit.xml --ignore-redirects
```

Output hiện được đặt tại `docs/TLCN/HoSo_MinhChung/quality-pipeline-20261227`. Đây là thư mục của lượt bàn giao 27/12; trước lần đo khác cần sao lưu kết quả cũ và chọn thư mục lượt mới trong runner/config. Không dùng báo cáo đã lưu để giả một lần chạy mới.

## Giới hạn

Scanner xét tệp UTF-8 được Git theo dõi và các tệp QA mới được chỉ định. Không đọc `.tmp`, `.env` cá nhân, binary hoặc toàn bộ Git history. Sáu nhóm regex không thay thế một cuộc kiểm toán bí mật toàn diện. Fingerprint chỉ phục vụ đối chiếu review; output không chứa giá trị credential.

Playwright và Newman là kiểm thử UI/API bổ trợ, không phải phân tích tĩnh hoặc bằng chứng đã chạy đủ 189 biến thể nghiệp vụ. Bộ mới hiện có trong workspace; lịch sử CI trên GitHub chỉ chứng minh những workflow/commit thực sự được trả về bởi API, không chứng minh các tệp mới chưa push đã chạy trên GitHub.
