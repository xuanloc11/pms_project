# M08 • Coolify staging Internet

Theo [backend README](../../backend/README.md#deploy-backend-trên-coolify) và [CI](../../.github/workflows/ci.yml). Mỗi chặng lưu SHA, UTC, người thực hiện, log đã che bí mật và kết luận. Dừng khi bất kỳ gate nào lỗi hoặc thiếu.

1. **Build**. Chốt SHA và image bất biến. Tạo hai ứng dụng riêng, backend Base Directory /backend, Dockerfile /Dockerfile, port 8000, Gunicorn. Build frontend theo [README](../../frontend/README.md) với VITE_API_BASE_URL là origin HTTPS API công khai. Không nhúng URL DB hay khóa. Chuẩn bị DNS, TLS, backup và phiên bản quay lui.
2. **Test**. Đối chiếu đủ ba job CI xanh trên cùng SHA, không bỏ qua bước bắt buộc.
   - [ ] backend · pip installer và công cụ audit cô lập theo hash wheel. pip_audit strict đủ requirements, dev, installer, audit. Cài dev có hash, pip check, ruff format --check ., ruff check ., python scripts/run_unit_tests.py. PostgreSQL tạm mật khẩu riêng, hai mô phỏng Channex HTTP và rate safety, python scripts/ci_database.py kiểm migration, RLS non-superuser, domain bắt buộc. Kiểm dọn mô phỏng và DB.
   - [ ] frontend · đúng npm ghim, npm ci --ignore-scripts, npm audit --package-lock-only --audit-level=high, npm audit signatures, npm run format:check, npm run lint, npm test, npm run build.
   - [ ] browser · backend cô lập, cài phụ thuộc trình duyệt và npm run test:browser trên SQLite dùng một lần và AI giả lập.
3. **Deploy**. PostgreSQL staging riêng cùng Docker network, không công khai 5432. Theo SQL trong README cấp pms_migrator sở hữu schema và default privileges cho pms_app, cả hai NOSUPERUSER NOBYPASSRLS. APP_ENV=production, PORT=8000, DATABASE_URL runtime và DATABASE_MIGRATION_URL migrator chỉ lúc chạy, CORS_ORIGINS đúng origin frontend. Đưa backend lên trước, healthcheck /api/health. Giữ frontend chưa nối nghiệp vụ.
4. **Migrate**. Trong container mới dùng post-deployment hoặc terminal, kiểm `python manage.py db current` và `python manage.py db heads`, chạy `python manage.py db upgrade` một lần khi đổi schema. Kiểm log và revision dù Coolify báo thành công. /api/ready phải 200, database và schema ok. Nếu 503 kiểm mạng, role và migration. Dừng phát hành, quay lại image tương thích hoặc phục hồi backup đã kiểm theo phê duyệt.
5. **Smoke**. Nối frontend và từ máy ngoài mạng nội bộ chạy trong backend với hai origin thật đã được phép.

```sh
python -m scripts.staging_smoke "$API_ORIGIN" --frontend "$WEB_ORIGIN" > smoke.json
```

Nếu chung origin bỏ --frontend. Chỉ GET, không theo redirect. Đòi HTTPS chứng chỉ hợp lệ, 200 cả ba, HTML ở / và JSON đúng trạng thái API, đối chiếu chính xác bảy header production trong security.py. HTTP loopback chỉ để kiểm thử, không thể đạt. Kiểm mã thoát 0 và ok=true, điều tra invalidHeaders kể cả khi proxy sửa header. API hiện không cung cấp SHA mặc định, lưu SHA từ log deploy và image digest bên cạnh JSON. Lưu ảnh URL công khai và liên kết CI, không dùng smoke thay bằng chứng triển khai.
