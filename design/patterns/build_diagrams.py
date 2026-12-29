"""Render source-backed PMS pattern diagrams as Mermaid, SVG, PNG and a PDF.

Dependencies: Pillow and ReportLab. No network access or application database.
The graph data below must be reviewed against backend/pms_api after source changes.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTPUT = ROOT / "outputs" / "design-patterns"
WIDTH, HEIGHT, SCALE = 1800, 1300, 2
NODE_W, NODE_H = 360, 185
REGULAR = Path("C:/Windows/Fonts/arial.ttf")
BOLD = Path("C:/Windows/Fonts/arialbd.ttf")
COLORS = {
    "primary": ("#EEF5FC", "#346A9A"),
    "strategy": ("#EDF7F0", "#3D7D56"),
    "event": ("#FFF5E8", "#B37B30"),
    "repository": ("#F3EFF9", "#8062A5"),
    "contract": ("#F5F7FA", "#718096"),
    "external": ("#EAF6F7", "#347D83"),
    "error": ("#FDEEEE", "#B65A5A"),
}


@dataclass
class Node:
    id: str
    x: int
    y: int
    title: str
    body: str
    kind: str = "primary"
    w: int = NODE_W
    h: int = NODE_H

    def port(self, side):
        return {
            "L": (self.x, self.y + self.h / 2),
            "R": (self.x + self.w, self.y + self.h / 2),
            "T": (self.x + self.w / 2, self.y),
            "B": (self.x + self.w / 2, self.y + self.h),
        }[side]


@dataclass
class Edge:
    start: str
    end: str
    ports: str = "RL"
    label: str = ""
    via: list = field(default_factory=list)
    label_at: tuple | None = None
    dashed: bool = False
    error: bool = False


@dataclass
class Graph:
    stem: str
    title: str
    subtitle: str
    nodes: list[Node]
    edges: list[Edge]
    note: str
    source: str


GRAPHS = [
    Graph(
        "00-overview", "CÁC DESIGN PATTERN PHỐI HỢP TRONG PMS",
        "Luồng sử dụng thực tế sau khi nối Strategy, Observer và factory vào backend",
        [
            Node("app", 70, 200, "Application Factory", "create_app()\nTạo Flask và cấu hình\nLắp ghép dịch vụ riêng"),
            Node("compose", 490, 200, "compose_services()", "EventBus, OTA factory\nBa repository dùng\ndb.session theo ngữ cảnh"),
            Node("http", 70, 510, "HTTP / bảo mật", "Nhận request\nXác thực, phân quyền\nGọi application"),
            Node("usecase", 490, 510, "Application", "Điều phối nghiệp vụ\nĐặt phòng, giá, OTA\nLàm chủ luồng xử lý"),
            Node("repo", 910, 510, "Repository", "runtime().reservations\nruntime().pricing\nTruy vấn theo tenant", "repository"),
            Node("db", 1330, 510, "PostgreSQL", "Lưu dữ liệu nghiệp vụ\nAudit / Notification\nChannelJob và receipt", "external"),
            Node("strategy", 490, 830, "Strategy", "Tính mức giảm giá\nPercentagePromotion\nStayPayPromotion", "strategy"),
            Node("observer", 910, 830, "Observer", "audit → EventBus\nGhi thông báo và\nlập lịch OTA trong DB", "event"),
            Node("ota", 1330, 830, "Factory + Adapter", "Worker / API lấy client\nqua factory; adapter\ngọi Channex HTTP", "external"),
        ],
        [
            Edge("app", "compose"), Edge("app", "http", "BT"),
            Edge("compose", "usecase", "BT", "cung cấp dịch vụ", dashed=True),
            Edge("http", "usecase"), Edge("usecase", "repo"), Edge("repo", "db"),
            Edge("usecase", "strategy", "BT"),
            Edge("usecase", "observer", "BT", via=[(670, 775), (1090, 775)]),
            Edge("db", "ota", "BT", "job đã commit"),
            Edge("observer", "db", "RT", via=[(1285, 922), (1285, 470), (1510, 470)]),
        ],
        "Repository chưa bao phủ toàn backend. Observer chạy đồng bộ; worker gọi mạng từ job đã lưu. Các dịch vụ được tạo riêng cho từng app, không phải Singleton.",
        "__init__.py, composition.py, events.py, pricing/engine.py, channels/service.py",
    ),
    Graph(
        "01-application-factory", "APPLICATION FACTORY: TẠO VÀ LẮP GHÉP ỨNG DỤNG",
        "Mỗi lần create_app tạo EventBus, OTA factory và các repository riêng",
        [
            Node("entry", 70, 220, "1. create_app()", "Nhận environ / env_file\nĐiểm vào WSGI, CLI\nhoặc kiểm thử"),
            Node("flask", 490, 220, "2. Flask + cấu hình", "Tạo Flask(__name__)\nload_config()\nĐăng ký models"),
            Node("compose", 910, 220, "3. compose_services()", "Tạo bus và subscriber\nTạo OTA factory\nLắp ghép repository"),
            Node("services", 1330, 220, "4. app.extensions", "Lưu pms_services\nDịch vụ thuộc app\nKhông gọi DB / mạng"),
            Node("return", 70, 590, "7. Trả về app", "Request / CLI sử dụng\nứng dụng đã cấu hình\nCó thể tạo app thứ hai"),
            Node("routes", 490, 590, "6. Security / routes", "Đăng ký security hooks\nBlueprint, CLI\nWorkspace URL"),
            Node("db", 910, 590, "5. SQLAlchemy / Migrate", "db.init_app(app)\nKhởi tạo Flask-Migrate\nCORS theo cấu hình", "repository"),
            Node("runtime", 1330, 900, "FlaskRuntime", "Tra current_app\nLấy đúng pms_services\ncho ngữ cảnh hiện tại", "contract"),
        ],
        [
            Edge("entry", "flask"), Edge("flask", "compose"), Edge("compose", "services"),
            Edge("services", "db", "BT", via=[(1510, 500), (1090, 500)]),
            Edge("db", "routes", "LR"), Edge("routes", "return", "LR"),
            Edge("runtime", "services", "RT", "tra cứu theo app", via=[(1740, 992), (1740, 170), (1510, 170)], label_at=(1550, 820), dashed=True),
        ],
        "FlaskRuntime dùng current_app; db.session theo ngữ cảnh. Hai app không chia sẻ danh sách subscriber hoặc registry factory.",
        "__init__.py:create_app; composition.py:compose_services; adapters/flask_runtime.py",
    ),
    Graph(
        "02-channel-factory", "SIMPLE FACTORY: TẠO OTA ADAPTER TẠI MỘT NƠI",
        "Registry chọn builder; mặc định chỉ đăng ký nhà cung cấp channex",
        [
            Node("caller", 70, 220, "1. API / worker", "Đã xác thực ngữ cảnh\nĐọc cấu hình OTA\nenvironment và API key"),
            Node("helper", 490, 220, "2. channel_adapter()", "Lấy runtime().channels\nprovider mặc định:\nchannex"),
            Node("factory", 910, 220, "3. Factory.create()", "Tìm builder theo provider\ntrong bảng _builders\nđược tạo riêng cho app"),
            Node("registry", 1330, 220, "Registry", "channex → builder\nregister(name, builder)\nTừ chối tên đăng ký trùng", "contract"),
            Node("use", 70, 610, "6. Dùng adapter", "Application / worker\ngọi property, feed, ARI\nhoặc booking revision"),
            Node("client", 490, 610, "5. ChannexClient", "Builder tạo instance\nKiểm tra environment\nvà API key", "external"),
            Node("builder", 910, 610, "4. Gọi builder", "builder(environment,\napi_key)\nTrả adapter tương ứng"),
            Node("error", 1330, 900, "ProviderError", "Không có provider:\nchannel_provider_\nunsupported", "error"),
        ],
        [
            Edge("caller", "helper"), Edge("helper", "factory"),
            Edge("registry", "factory", "LR", dashed=True),
            Edge("factory", "builder", "BT", "đã đăng ký"),
            Edge("builder", "client", "LR"), Edge("client", "use", "LR"),
            Edge("factory", "error", "BT", "chưa đăng ký", via=[(1090, 500), (1740, 500), (1740, 850), (1510, 850)], label_at=(1550, 750), error=True),
        ],
        "Đây là Simple Factory có registry. Thêm provider thật cần adapter và kiểm thử riêng; registry không tự chuyển đổi nghiệp vụ Channex.",
        "composition.py:channel_adapter; channels/factory.py:ChannelAdapterFactory",
    ),
    Graph(
        "03-channel-adapter", "ADAPTER: CHUYỂN THAO TÁC PMS THÀNH CHANNEX HTTP",
        "ChannexClient đáp ứng hợp đồng bằng structural typing của Python Protocol",
        [
            Node("caller", 70, 300, "1. Application / worker", "Gọi revision / feed / ack\nhoặc push_availability\nvà push_restrictions"),
            Node("client", 490, 300, "2. ChannexClient", "Kiểm tra remote ID\nChuyển thao tác PMS\nthành request nhà cung cấp", "external"),
            Node("request", 910, 300, "3. _request()", "Tạo URL cố định\nHeader xác thực và JSON\nGửi qua transport.open", "external"),
            Node("remote", 1330, 300, "4. Channex API", "Hệ thống bên ngoài\nTrả HTTP / JSON\nhoặc lỗi kết nối", "external"),
            Node("contract", 490, 840, "ChannelAdapter", "Protocol mô tả các\nthao tác booking / ARI\nKhông là lớp bọc runtime", "contract"),
            Node("validated", 910, 670, "5. Kết quả kiểm tra", "Giới hạn kích thước\nKiểm tra cấu trúc JSON\nĐưa dữ liệu về PMS"),
            Node("error", 1330, 930, "ProviderError", "Chuẩn hóa lỗi HTTP\nLỗi mạng / phản hồi sai\nCờ retryable phù hợp", "error"),
        ],
        [
            Edge("caller", "client"), Edge("client", "request"), Edge("request", "remote"),
            Edge("remote", "validated", "BL", via=[(1510, 610), (850, 610), (850, 762)]),
            Edge("validated", "caller", "LB", "kết quả hợp lệ", via=[(850, 762), (850, 575), (250, 575)], label_at=(550, 545)),
            Edge("contract", "client", "TB", "đáp ứng hợp đồng", label_at=(670, 640), dashed=True),
            Edge("request", "error", "BR", "lỗi HTTP / kết nối", via=[(1090, 550), (1740, 550), (1740, 1022)], label_at=(1540, 720), error=True),
            Edge("validated", "error", "BT", "lỗi được chuẩn hóa", via=[(1090, 895), (1510, 895)], error=True),
        ],
        "Adapter xử lý giao thức của provider. Worker quyết định retry và quản lý giao dịch; transport giả được dùng khi kiểm thử để tránh gọi Internet.",
        "channels/ports.py:ChannelAdapter; channels/client.py:ChannexClient; channels/errors.py",
    ),
    Graph(
        "04-repository", "REPOSITORY: TRUY CẬP DỮ LIỆU QUA HỢP ĐỒNG",
        "Ví dụ đặt phòng; pricing và revision có repository tương ứng",
        [
            Node("application", 70, 260, "1. Booking application", "find_reservation()\ntotals()\nload_booking_data()"),
            Node("runtime", 490, 260, "2. runtime().reservations", "FlaskRuntime lấy dịch vụ\nqua current_app.extensions\nhoặc runtime được inject"),
            Node("repository", 910, 260, "3. SQLAlchemyReservation\nRepository", "Đóng gói truy vấn\nLọc tenant_id\nKhóa khi locked=True", "repository"),
            Node("contract", 1330, 260, "ReservationRepository", "Protocol của thao tác\nfind / rows / totals\nvà load_booking_data", "contract"),
            Node("result", 70, 650, "6. Kết quả nghiệp vụ", "Application nhận model\nhoặc dữ liệu tổng hợp\nđể tiếp tục xử lý"),
            Node("database", 490, 650, "5. PostgreSQL", "Truy vấn theo khách sạn\nSELECT FOR UPDATE\nkhi cần khóa bản ghi", "external"),
            Node("session", 910, 650, "4. SQLAlchemy session", "Session do composition\ncung cấp; repository\nkhông tự commit", "repository"),
            Node("fake", 1330, 940, "use_runtime(fake)", "Kiểm thử thay phụ thuộc\nbằng đối tượng Python\nKhôi phục khi thoát scope", "contract"),
        ],
        [
            Edge("application", "runtime"), Edge("runtime", "repository"),
            Edge("repository", "contract", dashed=True),
            Edge("repository", "session", "BT"),
            Edge("session", "database", "LR"), Edge("database", "result", "LR"),
            Edge("fake", "runtime", "LT", "inject cho kiểm thử", via=[(1260, 1032), (1260, 895), (435, 895), (435, 205), (670, 205)], dashed=True),
        ],
        "Repository được áp dụng ở một phần backend. Nhiều thao tác application vẫn dùng db.session trực tiếp; chủ giao dịch là HTTP hook hoặc worker / CLI.",
        "bookings/ports.py; bookings/repository.py; bookings/application.py; ports.py",
    ),
    Graph(
        "05-pricing-strategy", "STRATEGY: HOÁN ĐỔI THUẬT TOÁN KHUYẾN MÃI",
        "Engine lựa chọn ứng viên; Strategy chỉ tính mức giảm cho từng promotion",
        [
            Node("engine", 70, 210, "1. apply_pricing()", "Áp dụng giá theo ngày\nvà quy tắc giá\nLấy promotion đủ điều kiện"),
            Node("discount", 490, 210, "2. promotional_discount()", "Gọi selector bằng\npolicy[\"kind\"]\nTruyền policy và nightly", "strategy"),
            Node("select", 910, 210, "3. promotion_strategy()", "staypay → StayPay\nCác loại phần trăm\n→ PercentagePromotion", "strategy"),
            Node("contract", 1330, 210, "PromotionStrategy", "discount(policy, nightly)\nTrả Decimal\nHợp đồng thuật toán", "contract"),
            Node("percent", 490, 600, "PercentagePromotion", "Tổng giá × percent / 100\nLàm tròn 4 chữ số\nVí dụ: 12,5% × 200 = 25", "strategy"),
            Node("staypay", 1330, 600, "StayPayPromotion", "Gom đêm theo từng phòng\nMiễn đêm rẻ theo chu kỳ\nVí dụ: 3 trả 2 → giảm 20", "strategy"),
            Node("best", 910, 910, "4. Engine chọn kết quả", "Chọn giảm nhiều nhất\nID phân xử khi bằng nhau\nPhân bổ và lưu snapshot"),
            Node("quote", 70, 910, "5. Báo giá", "Ba đêm: 100, 20, 80\nChọn giảm 25 thay vì 20\nTổng còn 175"),
        ],
        [
            Edge("engine", "discount"), Edge("discount", "select"),
            Edge("select", "contract", dashed=True),
            Edge("select", "percent", "BT", "kind khác staypay", via=[(1090, 510), (670, 510)]),
            Edge("select", "staypay", "BT", "kind = staypay", via=[(1090, 510), (1510, 510)]),
            Edge("percent", "best", "BT", via=[(670, 845), (1090, 845)]),
            Edge("staypay", "best", "BT", via=[(1510, 845), (1090, 845)]),
            Edge("best", "quote", "LR"),
        ],
        "Ví dụ hai promotion cùng đủ điều kiện, không có voucher. Voucher có luồng riêng; điều kiện, ưu tiên và phân bổ giảm giá vẫn nằm ở engine / domain.",
        "pricing/strategies.py; pricing/engine.py:promotional_discount, apply_pricing; pricing/domain.py",
    ),
    Graph(
        "06-audit-observer", "OBSERVER: AUDIT, THÔNG BÁO VÀ LẬP LỊCH OTA",
        "Subscriber chạy đồng bộ, theo thứ tự và cùng giao dịch với nghiệp vụ",
        [
            Node("audit", 70, 240, "1. security.audit()", "Tạo AuditLog\nThêm vào session\nPublish entry hiện tại", "event"),
            Node("bus", 490, 240, "2. EventBus.publish()", "Bus riêng của app\nDuyệt subscriber\nđã đăng ký trong composition", "event"),
            Node("notify", 910, 240, "3. notify_audit()", "Gọi emit_audit(entry)\nGhi Notification khi\nđúng sự kiện / người nhận", "event"),
            Node("enqueue", 1330, 240, "4. enqueue_channel_audit()", "Có tenant mới gọi OTA\nGhi / gộp ChannelJob\nhoặc giữ khoảng ARI chờ", "event"),
            Node("rollback", 490, 660, "Lỗi subscriber", "Ngoại lệ về chủ giao dịch\nHTTP lỗi → rollback\nKhông commit riêng", "error"),
            Node("commit", 1330, 660, "5. HTTP thành công", "finish_transaction()\nCommit nghiệp vụ, audit\nthông báo và lịch OTA", "repository"),
            Node("remote", 490, 940, "7. Channex", "Adapter gửi request\nRetry theo trạng thái job\nKhông commit phân tán", "external"),
            Node("worker", 910, 940, "6. OTA worker", "Đọc job đã commit\nLấy adapter qua factory\nThực hiện đồng bộ từ xa", "primary"),
        ],
        [
            Edge("audit", "bus"), Edge("bus", "notify"), Edge("notify", "enqueue"),
            Edge("enqueue", "commit", "BT", "các handler thành công", label_at=(1510, 605)),
            Edge("notify", "rollback", "BT", "handler phát sinh lỗi", via=[(1090, 580), (670, 580)], error=True),
            Edge("enqueue", "rollback", "BL", via=[(1510, 540), (440, 540), (440, 752)], error=True),
            Edge("commit", "worker", "BT", "sau commit", via=[(1510, 890), (1090, 890)]),
            Edge("worker", "remote", "LR"),
        ],
        "Sơ đồ mô tả HTTP ghi dữ liệu thông thường; một số nhánh có commit_on_error. Bus không gọi mạng; ChannelJob và receipt cho phép worker phục hồi / retry.",
        "composition.py; events.py; security.py:audit, finish_transaction; channels/service.py",
    ),
]


def font(size, bold=False):
    return ImageFont.truetype(str(BOLD if bold else REGULAR), size)


def wrap(text, size, max_width, bold=False):
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    result = []
    for paragraph in text.split("\n"):
        words = paragraph.split(" ")
        line = ""
        for word in words:
            candidate = word if not line else line + " " + word
            if measure.textlength(candidate, font=font(size, bold)) > max_width and line:
                result.append(line)
                line = word
            else:
                line = candidate
        result.append(line)
    for line in result:
        if measure.textlength(line, font=font(size, bold)) > max_width:
            raise ValueError(f"Text exceeds its box: {line!r}")
    return result


def render(graph):
    # Render at 2x and keep all geometry in logical pixels for SVG consistency.
    picture = Image.new("RGB", (WIDTH * SCALE, HEIGHT * SCALE), "white")
    draw = ImageDraw.Draw(picture)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img">',
           f"<title>{escape(graph.title)}</title>",
           f"<desc>{escape(graph.subtitle)}</desc>",
           '<rect width="100%" height="100%" fill="white"/>']

    def line(points, color="#536477", width=2.5, dashed=False):
        scaled = [(int(x * SCALE), int(y * SCALE)) for x, y in points]
        if dashed:
            for (x1, y1), (x2, y2) in zip(scaled, scaled[1:]):
                length = math.hypot(x2 - x1, y2 - y1)
                if not length:
                    continue
                for distance in range(0, int(length), 22):
                    a, b = distance / length, min(distance + 12, length) / length
                    draw.line([(x1 + (x2 - x1) * a, y1 + (y2 - y1) * a),
                               (x1 + (x2 - x1) * b, y1 + (y2 - y1) * b)],
                              fill=color, width=max(1, int(width * SCALE)))
        else:
            draw.line(scaled, fill=color, width=max(1, int(width * SCALE)), joint="curve")
        coords = " ".join(f"{x:g},{y:g}" for x, y in points)
        dash = ' stroke-dasharray="6 5"' if dashed else ""
        svg.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"{dash}/>')

    def rect(x, y, w, h, fill, border, radius=14, dashed=False):
        bounds = (x * SCALE, y * SCALE, (x + w) * SCALE, (y + h) * SCALE)
        draw.rounded_rectangle(bounds, radius=radius * SCALE, fill=fill,
                               outline=border, width=2 * SCALE)
        dash = ' stroke-dasharray="7 5"' if dashed else ""
        svg.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{radius}" fill="{fill}" stroke="{border}" stroke-width="2"{dash}/>')

    def text(text, x, y, size, bold=False, color="#172C40", anchor="start"):
        f = font(size * SCALE, bold)
        width = draw.textlength(text, font=f)
        px = x * SCALE - (width / 2 if anchor == "middle" else 0)
        if px < 0 or px + width > WIDTH * SCALE:
            raise ValueError(f"Text falls outside diagram bounds: {text!r}")
        draw.text((px, y * SCALE), text, font=f, fill=color)
        svg.append(f'<text x="{x:g}" y="{y + size * 0.94:g}" font-family="Arial, sans-serif" font-size="{size}" font-weight="{700 if bold else 400}" text-anchor="{anchor}" fill="{color}">{escape(text)}</text>')

    text(graph.title, 70, 47, 35, True)
    text(graph.subtitle, 70, 103, 23, color="#536477")
    line([(70, 151), (1730, 151)], "#CFD9E4", 1.5)

    lookup = {node.id: node for node in graph.nodes}
    for edge in graph.edges:
        a, b = lookup[edge.start], lookup[edge.end]
        points = [a.port(edge.ports[0]), *edge.via, b.port(edge.ports[1])]
        color = "#B65A5A" if edge.error else "#536477"
        line(points, color, dashed=edge.dashed)
        (x1, y1), (x2, y2) = points[-2:]
        angle = math.atan2(y2 - y1, x2 - x1)
        triangle = [(x2, y2),
                    (x2 - 13 * math.cos(angle - 0.45), y2 - 13 * math.sin(angle - 0.45)),
                    (x2 - 13 * math.cos(angle + 0.45), y2 - 13 * math.sin(angle + 0.45))]
        draw.polygon([(x * SCALE, y * SCALE) for x, y in triangle], fill=color)
        svg.append('<polygon points="' + " ".join(f"{x:g},{y:g}" for x, y in triangle) + f'" fill="{color}"/>')
        if edge.label:
            if edge.label_at:
                x, y = edge.label_at
            else:
                # Put labels on the first segment long enough to fit them.
                segments = list(zip(points, points[1:]))
                start, end = max(segments, key=lambda pair: math.dist(*pair))
                x, y = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2 - 28
            width = ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(edge.label, font=font(19))
            rect(x - width / 2 - 7, y - 2, width + 14, 29, "white", "white", radius=3)
            text(edge.label, x, y, 19, anchor="middle", color=color)

    for node in graph.nodes:
        fill, border = COLORS[node.kind]
        rect(node.x, node.y, node.w, node.h, fill, border, dashed=node.kind == "contract")
        titles = wrap(node.title, 25, node.w - 32, bold=True)
        body = wrap(node.body, 22, node.w - 36)
        height = len(titles) * 31 + 12 + len(body) * 28
        if height > node.h - 25:
            raise ValueError(f"Node content too tall: {graph.stem}/{node.id}: {height}")
        y = node.y + (node.h - height) / 2 - 2
        for title in titles:
            text(title, node.x + node.w / 2, y, 25, True, anchor="middle")
            y += 31
        y += 12
        for body_line in body:
            text(body_line, node.x + node.w / 2, y, 22, anchor="middle")
            y += 28

    note_lines = wrap(graph.note, 21, 1660)
    for i, note_line in enumerate(note_lines):
        text(note_line, 70, 1183 + i * 27, 21, color="#3D4C5B")
    source = "Nguồn: backend/pms_api/" + graph.source
    for i, source_line in enumerate(wrap(source, 18, 1660)):
        text(source_line, 70, 1251 + i * 23, 18, color="#627385")
    svg.append("</svg>")
    svg_text = "\n".join(svg)
    ElementTree.fromstring(svg_text)
    svg_path = HERE / (graph.stem + ".svg")
    svg_path.write_text(svg_text, encoding="utf-8")
    png_path = HERE / (graph.stem + ".png")
    picture.save(png_path, dpi=(300, 300), optimize=True)

    mermaid = ["flowchart TB"]
    for node in graph.nodes:
        label = escape(node.title + "\n" + node.body, quote=True).replace("\n", "<br/>")
        mermaid.append(f'    {node.id}["{label}"]:::{node.kind}')
    for edge in graph.edges:
        label = f'|"{escape(edge.label, quote=True)}"|' if edge.label else ""
        arrow = "-.->" if edge.dashed else "-->"
        mermaid.append(f"    {edge.start} {arrow}{label} {edge.end}")
    for kind, (fill, border) in COLORS.items():
        mermaid.append(f"    classDef {kind} fill:{fill},stroke:{border},color:#172C40")
    for i, edge in enumerate(graph.edges):
        if edge.error:
            mermaid.append(f"    linkStyle {i} stroke:#B65A5A")
    (HERE / (graph.stem + ".mmd")).write_text("\n".join(mermaid) + "\n", encoding="utf-8")
    return {"name": graph.stem, "nodes": len(graph.nodes), "edges": len(graph.edges),
            "png": str(png_path), "svg": str(svg_path), "pngSize": picture.size}


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    results = [render(graph) for graph in GRAPHS]
    pdf_path = OUTPUT / "PMS_Backend_Design_Patterns.pdf"
    pdf = canvas.Canvas(str(pdf_path), pagesize=landscape(A4))
    pdf.setTitle("Design pattern trong backend PMS")
    pdf.setAuthor("PMS project")
    page_w, page_h = landscape(A4)
    for graph in GRAPHS:
        # Match the 1800:1300 graph aspect ratio without cropping.
        scale = min((page_w - 24) / WIDTH, (page_h - 24) / HEIGHT)
        width, height = WIDTH * scale, HEIGHT * scale
        pdf.drawImage(str(HERE / (graph.stem + ".png")),
                      (page_w - width) / 2, (page_h - height) / 2,
                      width=width, height=height)
        pdf.showPage()
    pdf.save()
    manifest = {"diagrams": results, "pdf": str(pdf_path), "pages": len(GRAPHS)}
    (OUTPUT / "diagram-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"diagrams": len(results), "pdf": str(pdf_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
