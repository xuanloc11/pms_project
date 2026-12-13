# PostgreSQL local để kiểm thử

Bộ SQL sinh từ **chuỗi Alembic đang dùng và hai installer AI**, không tạo schema
song song với ứng dụng. `manifest.json` ghi migration head và 88 bảng model hiện tại
(90 bảng public sau khi tính hai bảng version).
Bao gồm FK, CHECK, index, loại trừ trùng phòng, RLS và trigger lịch sử bất biến.

Chỉ dùng database mới có tên bắt đầu bằng `pms_test_`. Các script 01–03 tự chặn tên
khác. Không chạy SQL khởi tạo trên database đã có dữ liệu. Không cần OpenAI key
để tạo schema hoặc chạy kiểm thử giả lập.

## Tạo database bằng psql

Trên Windows, nếu đã dùng cluster local riêng của dự án, có thể tự tải/cài bản
PostgreSQL chính thức và áp dụng chính bộ SQL bên dưới bằng các lệnh từ `backend`:

```powershell
.venv/Scripts/python.exe scripts/install_postgres_windows.py
.venv/Scripts/python.exe scripts/local_postgres.py start
.venv/Scripts/python.exe scripts/local_test_database.py create
.venv/Scripts/python.exe scripts/local_test_database.py check
```

Helper tạo `pms_test_local` cùng role runtime/migration riêng, lưu URL test trong
`.local-postgres/test-database.json` được Git ignore. Mật khẩu được sinh ngẫu nhiên.
Database đã có nhưng không có receipt của helper sẽ được giữ nguyên và báo dừng.
Chạy lại trên setup hoàn tất chỉ kiểm tra schema, không xóa dữ liệu. `pms_local`
phục vụ web vẫn là database riêng.

Nếu source đã đổi migration/SQL sau lần tạo database test, `create` chủ động từ
chối receipt cũ. Giữ nguyên database và URL riêng; các fixture PostgreSQL áp
`db upgrade` trước khi kiểm thử. Có thể dùng hai biến TEST_DATABASE_* trong phần
dưới và chạy `python -m unittest tests.test_ai_postgres -v`, rồi chạy helper
`check`. Các test này truncate dữ liệu test, không được trỏ vào `pms_local`.
Receipt cũ vẫn là bằng chứng của lần khởi tạo trước, không sửa nó để giả lập việc
đã chạy lại SQL khởi tạo. Nếu cần bản fresh hoàn toàn, dùng database test mới
theo bộ SQL và một tên bắt đầu bằng `pms_test_`; không chạy 01–03 lên schema đã có.

Cài PostgreSQL 18 và thêm thư mục `bin` vào PATH. Từ thư mục backend:

```powershell
psql -h 127.0.0.1 -U postgres -d postgres -v ON_ERROR_STOP=1 -f database/local-test/00-create-database.sql
psql -h 127.0.0.1 -U postgres -d pms_test_local -v ON_ERROR_STOP=1 -f database/local-test/01-core.sql
psql -h 127.0.0.1 -U postgres -d pms_test_local -v ON_ERROR_STOP=1 -f database/local-test/02-ai-extensions.sql
psql -h 127.0.0.1 -U postgres -d pms_test_local -v ON_ERROR_STOP=1 -f database/local-test/03-runtime-grants.sql
psql -h 127.0.0.1 -U postgres -d pms_test_local -v ON_ERROR_STOP=1 -f database/local-test/04-smoke-check.sql
```

`00` hỏi mật khẩu riêng cho role `pms_test_app`; không ghi mật khẩu vào source.
Nếu database đã tồn tại, script dừng. Tạo tên `pms_test_...` khác thay vì xóa dữ liệu.
File 00 dùng lệnh riêng của **psql**; trong pgAdmin, tạo role/database bằng giao diện,
sau đó chạy riêng 01–03 trong Query Tool của database mới.

## Chạy test PostgreSQL

Đặt biến môi trường cho **phiên PowerShell riêng**, thay mật khẩu và URL-encode ký
tự đặc biệt. Không dùng tài khoản superuser cho ứng dụng/runtime.

```powershell
$env:TEST_DATABASE_URL = 'postgresql://pms_test_app:<PASSWORD_URL_ENCODED>@127.0.0.1:5432/pms_test_local'
$env:TEST_DATABASE_MIGRATION_URL = 'postgresql://postgres:<ADMIN_PASSWORD_URL_ENCODED>@127.0.0.1:5432/pms_test_local'
.venv/Scripts/python.exe -m unittest discover -s tests -t . -v
```

**Bộ integration test xóa/truncate dữ liệu trong database test giữa các ca**; chỉ
cấp hai URL trên cho database dùng riêng để kiểm thử. Không dùng nó làm database
demo cần giữ dữ liệu. Role runtime bị kiểm tra quyền và RLS theo fixture hiện có.

Để chạy ứng dụng local thay vì integration suite, dùng database riêng `pms_local`
qua `scripts/local_postgres.py` và README backend. Không trộn hai môi trường.

## Tái sinh SQL sau khi sửa model/migration

```powershell
.venv/Scripts/python.exe scripts/export_test_schema.py
```

Lệnh này không kết nối database. Kiểm thử unit riêng và Playwright có thể chạy
hoàn toàn không có PostgreSQL; xem `testing/README.md` ở gốc repo.
