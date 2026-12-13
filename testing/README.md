# Kiểm thử PMS AI và bản đồng bộ

## Backend không cần PostgreSQL hoặc OpenAI

Từ thư mục gốc repo:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install --require-hashes --only-binary=:all: -r backend/requirements-dev.txt
cd backend
.venv/Scripts/python.exe scripts/run_unit_tests.py
```

Linux dùng `.venv/bin/python`. Runner tách unit core và hai suite HTTP AI SQLite
thành các tiến trình riêng. Không có URL database/API key cần thiết. Danh sách ca
PostgreSQL và HTTP simulation nằm ngoài lệnh unit được ghi trong
`backend/.test-results/unit-core.json`; chúng không được tính là pass hoặc bị xóa
khỏi bộ integration/CI. `run_ci_tests.py` vẫn yêu cầu database và không cho skip.

Schema local đầy đủ: [hướng dẫn PostgreSQL](../backend/database/local-test/README.md).
Lệnh `scripts/export_test_schema.py` tái sinh SQL trực tiếp từ Alembic và installer.
Bộ integration có TRUNCATE/downgrade; chỉ cấp database test riêng có prefix
`pms_test_`, không dùng database demo cần giữ dữ liệu.

## Frontend unit

```powershell
cd frontend
npm ci --ignore-scripts
npm test
npm run lint
npm run build
```

Mỗi file Node test chạy trong tiến trình riêng để giới hạn bộ nhớ Vite/JSDOM;
không quét hay chạy file Playwright như Node unit test.

## Playwright: React + Flask thật trên SQLite dùng một lần

```powershell
cd frontend
npm run test:browser:install
npm run test:browser
npm run test:browser:report
```

Cần venv backend ở trên. Wrapper lưu Chromium vào `frontend/.cache/ms-playwright`.
Playwright tự khởi động Vite `127.0.0.1:4177` và Flask test host
`127.0.0.1:5091`, không dùng ứng dụng/database đang chạy của bạn. Port đã bận thì
lệnh dừng; không tái sử dụng server lạ. Provider và báo cáo số liệu được ghi rõ là
giả lập; HTTP auth, CSRF, workflow builder và Jinja renderer là code ứng dụng thật.
`tests/browser_host.py` không được import trong app production.

Test bao gồm đổi tenant, quyền báo cáo, CSRF, nội dung inert, source/currency,
review/approval, snapshot live, unpublish, đề xuất/apply, lỗi/timeout/hàng đợi và
ma trận responsive. Trace/screenshot khi lỗi và ảnh landing responsive nằm trong
`frontend/test-results/`; báo cáo HTML ở `frontend/playwright-report/`.

## Coverage và đánh giá AI

`backend/requirements-coverage.txt` là công cụ báo cáo tùy chọn. Chạy coverage riêng
cho core unit và hai suite SQLite bằng `coverage run`, sau đó `coverage combine`
và `coverage json`. Không suy coverage từ số test pass. Coverage từ mock/SQLite
không thay thế kiểm thử PostgreSQL hoặc các nhóm nghiệp vụ chưa có môi trường.

[evaluation/](evaluation/README.md) có bộ 60 câu nghiệp vụ, 10 câu tài liệu riêng và
20 mô tả builder. Tất cả kết quả với provider thật, tải mục tiêu, staging, restore
và UAT phải đo riêng; không dùng số unit/Playwright để nhận các metric đó đã đạt.


## Chạy bộ PostgreSQL theo phần độc lập

`run_ci_tests.py` mặc định vẫn chạy toàn bộ và báo lỗi nếu có skip. Có thể dùng
`--shard-count 3 --shard-index 0 --report .test-results/pg-shard-0.json` (index0–2)
để chia theo lớp test. **Mỗi tiến trình phải dùng database test và runtime role
riêng**; không chạy các phần với cùng TEST_DATABASE_URL vì fixture TRUNCATE.
Không chấp nhận từng phần là đủ: đối chiếu tổng test ID không trùng và bằng toàn
bộ danh sách discovery. Unit của runner kiểm tra tính đầy đủ/không giao nhau.
Các test runner và host browser chặn socket ngoài loopback, chỉ cho provider giả
lập và PostgreSQL local; code production không import lớp chặn mạng này.

Các lệnh coverage tách dữ liệu unit khỏi integration:

```powershell
cd backend
$env:COVERAGE_FILE = '.test-results/unit-coverage'
.venv/Scripts/python.exe -m coverage erase
.venv/Scripts/python.exe -m coverage run scripts/run_unit_tests.py --core
.venv/Scripts/python.exe -m coverage run scripts/run_ai_tests.py chatbot
.venv/Scripts/python.exe -m coverage run scripts/run_ai_tests.py marketing
.venv/Scripts/python.exe -m coverage combine
.venv/Scripts/python.exe -m coverage json -o .test-results/coverage-final.json
```
