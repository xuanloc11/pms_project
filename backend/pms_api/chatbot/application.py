"""Intent routing and grounded answers; model output never becomes executable code."""

from decimal import ROUND_HALF_UP, Decimal

from common import ApiError

from .knowledge import retrieve, search
from .presentation import LOCALE, number, presentation, tx
from .tools import TOOL_REGISTRY, read_availability, read_operational, read_report, tool_for

LABELS = {
    "roomRevenue": "Doanh thu phòng đã phục vụ",
    "realizedRevenue": "Doanh thu đã ghi nhận",
    "cashReceived": "Tiền đã thu",
    "cashRefunded": "Tiền đã hoàn",
    "netReceipts": "Thu ròng",
    "adr": "ADR",
    "servedNights": "Đêm phòng đã phục vụ",
    "bookings": "Số booking có lưu trú trong kỳ",
    "reservedNights": "Đêm phòng đã đặt",
    "capacityNights": "Khả năng phục vụ (đêm phòng)",
    "reservedOccupancyPercent": "Công suất đặt phòng",
}


def resolve(tenant_id, plan, *, guide_digest=None, report_reader=None, locale="vi"):
    with presentation(locale):
        answer = _resolve(tenant_id, plan, guide_digest=guide_digest, report_reader=report_reader)
    intent = answer["intent"]
    status = (
        "need_clarification"
        if intent == "clarify"
        else "unsupported"
        if intent in {"unsupported", "deny"}
        else "success"
        if (answer.get("verification") or {}).get("status") == "verified"
        else "need_data"
    )
    # The host decides success only after tools/document verification. A model
    # cannot claim success or request arbitrary endpoints through this contract.
    answer["status"] = status
    answer["requiredData"] = (
        [{"tool": tool} for tool in dict.fromkeys(answer.get("toolCalls", []))]
        or ([{"source": "approved_documentation"}] if intent == "documentation" else [])
        if status == "need_data"
        else []
    )
    return answer


def _resolve(tenant_id, plan, *, guide_digest=None, report_reader=None):
    if "tasks" in plan:
        return resolve_tasks(tenant_id, plan, report_reader=report_reader)
    intent = plan["intent"]
    envelope = {"intent": intent, "sources": [], "requiredAction": None, "action": "RESPOND"}
    if intent == "deny":
        if plan.get("permissionDenied"):
            raise ApiError(403, "forbidden", "Bạn không có quyền sử dụng nguồn dữ liệu này.")
        return {
            **envelope,
            "content": tx(
                "Trợ lý chỉ đọc dữ liệu khách sạn đang đăng nhập theo quyền. Không thay đổi nghiệp vụ, truy cập khách sạn khác hoặc chạy SQL."
            ),
        }
    if intent == "unsupported":
        return {
            **envelope,
            "content": plan.get("content")
            or tx(
                "Chưa có công cụ phù hợp để trả lời yêu cầu này. Bạn muốn hỏi về báo cáo, đặt phòng, phòng trống, tình trạng phòng, buồng phòng hay hướng dẫn nghiệp vụ?"
            ),
            "suggestedQuestions": plan.get("suggestedQuestions", []),
        }
    if intent == "documentation":
        docs = (
            search(plan["knowledgeQuery"], approved_digest=guide_digest)
            if plan.get("knowledgeQuery")
            else [doc]
            if (doc := retrieve(plan["topic"], approved_digest=guide_digest))
            else []
        )
        if not docs:
            return {
                **envelope,
                "content": tx(
                    "Chưa có tài liệu được duyệt cho câu hỏi này. Vui lòng chọn một nghiệp vụ cụ thể."
                ),
            }
        return {
            **envelope,
            "content": (
                tx("Tài liệu gốc đã duyệt (Tiếng Việt):") + "\n" if LOCALE.get() != "vi" else ""
            )
            + "\n\n".join(f"{doc['title']}: {doc['content']}\nNguồn: {doc['id']}" for doc in docs),
            "sources": [{k: doc[k] for k in ("id", "title", "version")} for doc in docs],
            "guideDigest": guide_digest,
            "verification": {
                "status": "verified",
                "checks": ["approved_document_digest", "exact_excerpts"],
            },
        }
    if intent == "clarify":
        missing = plan.get("missingParameters", ["metric", "period", "currency"])
        if "periodYear" in missing:
            proposed = plan["proposedPeriod"]
            month, year = proposed["month"], proposed["year"]
            return {
                **envelope,
                "action": "CLARIFY",
                "missingParameters": missing,
                "proposedPeriod": proposed,
                "content": tx(
                    "Bạn đang muốn hỏi là tháng {month} năm {year}? Vui lòng xác nhận hoặc cho biết năm khác.",
                    month=month,
                    year=year,
                )
                if year
                else tx("Bạn muốn hỏi tháng {month} năm nào?", month=month),
                "suggestedQuestions": [
                    tx("Tháng {month} năm {year}", month=month, year=year),
                    tx("Không, tôi muốn năm khác"),
                ]
                if year
                else [],
            }
        if plan.get("content"):
            return {
                **envelope,
                "action": "CLARIFY",
                "content": plan["content"],
                "missingParameters": missing,
                "suggestedQuestions": plan.get("suggestedQuestions", []),
            }
        prompts = {
            "scope": "Câu hỏi nằm ngoài phạm vi dữ liệu và tài liệu PMS hiện hỗ trợ. Bạn có thể hỏi doanh thu, công suất đặt phòng, booking, thu/hoàn tiền, phòng trống hoặc hướng dẫn nghiệp vụ.",
            "metric": "Bạn muốn xem doanh thu, thu/hoàn tiền, công suất đặt phòng, booking hay phòng trống?",
            "period": "Bạn muốn xem kỳ nào? Có thể chọn hôm nay, tuần này, tháng này, tháng trước hoặc hai ngày YYYY-MM-DD (ngày kết thúc không bao gồm). Mỗi kỳ tối đa 31 ngày.",
            "currency": "Bạn muốn xem bằng một tiền tệ nào, ví dụ VND hoặc USD? Không cộng các đồng tiền.",
            "baseline": "Bạn muốn lấy kỳ nào làm kỳ gốc để so sánh với tháng trước?",
            "comparisonPeriod": "Bạn muốn so sánh với kỳ nào: tháng trước hay kỳ trước?",
            "unsupportedFilter": "Công cụ hiện hỗ trợ số liệu tổng hợp toàn khách sạn, chưa hỗ trợ bộ lọc/kênh hoặc chỉ số bạn vừa yêu cầu. Vui lòng chọn một câu hỏi tổng hợp.",
            "unsupportedComparison": "So sánh hiện hỗ trợ báo cáo doanh thu, thu/hoàn tiền và vận hành. Với phòng trống, vui lòng chọn một khoảng ngày.",
        }
        suggestions = (
            [
                "Doanh thu bao nhiêu?",
                "Công suất đặt phòng thế nào?",
                "Hôm nay còn bao nhiêu phòng trống?",
            ]
            if "metric" in missing or "unsupportedFilter" in missing or "scope" in missing
            else ["Tháng này", "Tháng trước", "Tuần này"]
            if "period" in missing or "baseline" in missing
            else ["VND", "USD"]
            if "currency" in missing
            else ["So sánh với tháng trước", "So sánh với kỳ trước"]
        )
        return {
            **envelope,
            "action": "CLARIFY",
            "missingParameters": missing,
            "suggestedQuestions": [tx(value) for value in suggestions],
            "content": "\n".join(tx(prompts[key]) for key in missing if key in prompts)
            or tx(
                "Câu hỏi chưa đủ rõ hoặc ngoài phạm vi hỗ trợ. Vui lòng chọn một nghiệp vụ PMS; không nhập thông tin định danh khách."
            ),
        }
    if plan["metric"] == "availability":
        report = read_availability(tenant_id, plan)
        return {
            **envelope,
            "action": "EXECUTE",
            "requiredAction": "rooms.view",
            "toolCalls": ["rooms.availability"],
            "content": "\n".join(
                tx("Ngày {day}: có thể bán {count} phòng.", day=day, count=number(count))
                for day, count in sorted(report["days"].items())
            )
            or tx("Nguồn tồn phòng chưa có dữ liệu cho khoảng ngày này."),
            "sources": [
                {
                    "source": report["source"],
                    "start": plan["start"],
                    "end": plan["end"],
                    "asOf": report["asOf"],
                }
            ],
            "verification": {
                "status": "verified",
                "checks": ["authorized_service", "daily_inventory_with_stop_sell"],
            },
        }
    if intent == "compare":
        return compare(tenant_id, plan, report_reader=report_reader)
    tool = tool_for(plan["metric"])
    if tool is None:
        raise ApiError(503, "chatbot_invalid_plan", "Chưa có công cụ phù hợp với câu hỏi.")
    envelope.update(
        action="EXECUTE", toolCalls=[tool], requiredAction=TOOL_REGISTRY[tool]["permission"]
    )
    report = (report_reader or read_report)(tenant_id, plan)
    keys = (
        ("cashReceived", "cashRefunded", "netReceipts")
        if plan["metric"] == "payments"
        else ("roomRevenue", "realizedRevenue", "adr", "servedNights")
    )
    if plan["metric"] == "occupancy":
        keys = ("reservedNights", "capacityNights", "reservedOccupancyPercent")
    if plan["metric"] == "bookings":
        keys = ("bookings", "reservedNights")
    if plan["metric"] == "operations":
        keys = ("bookings", "reservedNights", "capacityNights", "reservedOccupancyPercent")
    values = report["values"]
    if not report["rows"] or not any(values.get(key) is not None for key in keys):
        return {
            **envelope,
            "content": tx("Nguồn báo cáo chưa đủ dữ liệu để kết luận."),
            "requiredAction": "reports.view",
        }
    verify_report(tenant_id, plan, report)
    if plan["metric"] == "occupancy" and values.get("reservedOccupancyPercent") in (
        None,
        "unknown",
    ):
        return {
            **envelope,
            "content": tx(
                "Chưa đủ dữ liệu khả năng phục vụ để tính công suất. Không thay mẫu số bằng một giá trị giả định."
            ),
            "requiredAction": "reports.view",
        }
    if intent == "summary":
        keys = tuple(LABELS)
    lines = [
        tx(
            "Kỳ {start} → {end} (không bao gồm ngày kết thúc), {currency}; cơ sở tiền tệ gốc.",
            start=report["start"],
            end=report["end"],
            currency=report["currency"],
        )
    ]
    for key in keys:
        if key == "reservedOccupancyPercent" and values.get(key) == "unknown":
            lines.append(tx("Chưa đủ dữ liệu khả năng phục vụ để tính công suất."))
            continue
        if values.get(key) is not None:
            unit = (
                "%"
                if key == "reservedOccupancyPercent"
                else tx("booking")
                if key == "bookings"
                else tx("đêm phòng")
                if key in {"servedNights", "reservedNights", "capacityNights"}
                else report["currency"]
            )
            lines.append(f"{tx(LABELS[key])}: {number(report['values'][key])} {unit}.")
    series = report.get("series", [])
    if intent == "summary" and len(series) >= 2:
        lines.extend(summary_lines(plan["metric"], series, report["currency"]))
    return {
        **envelope,
        "content": "\n".join(lines),
        "sources": [{k: report[k] for k in ("source", "start", "end", "currency", "asOf")}],
        "requiredAction": "reports.view",
        "verification": {
            "status": "verified",
            "checks": [
                "source_scope",
                "period_currency",
                "finite_decimals",
                "accounting_identities",
            ],
        },
    }


def resolve_tasks(tenant_id, plan, *, report_reader=None):
    """Execute a validated bounded plan; no partial answer on permission/tool failure."""
    tasks = plan["tasks"]
    if not 1 <= len(tasks) <= 3:
        raise ApiError(503, "chatbot_invalid_plan", "Kế hoạch vượt giới hạn công cụ.")
    if plan["intent"] == "compare":
        first, second = tasks
        return compare(
            tenant_id,
            {**first, "intent": "compare", "comparison": [second["start"], second["end"]]},
            report_reader=report_reader,
        )
    answers = []
    for task in tasks:
        definition = TOOL_REGISTRY[task["tool"]]
        if definition["handler"] == "read_stays":
            from .stays import answer as stay_answer

            answer = stay_answer(tenant_id, task, plan.get("privateSelection"))
        elif definition["handler"] != "read_operational":
            answer = _resolve(
                tenant_id, {**task, "intent": plan["intent"]}, report_reader=report_reader
            )
        else:
            result = read_operational(tenant_id, task)
            if (
                result["source"] != f"/api/tenants/{tenant_id}/workspace"
                or not isinstance(result["count"], int)
                or result["count"] < 0
                or sum(result["counts"].values()) != result["count"]
            ):
                raise ApiError(
                    503, "chatbot_source_unverified", "Chưa thể kiểm chứng thống kê nghiệp vụ."
                )
            scope = (
                tx(
                    "Kỳ {start} → {end} (không gồm ngày kết thúc). ",
                    start=task["start"],
                    end=task["end"],
                )
                if task["start"]
                else tx("Hiện tại. ")
            )
            content = scope + tx(
                "Có {count} {label}.", count=number(result["count"]), label=tx(result["label"])
            )
            if task["filter"] != "all":
                content += tx(" Trạng thái: {status}.", status=tx(task["filter"]))
            content += "\n" + "\n".join(
                f"{tx(key)}: {number(value)}." for key, value in sorted(result["counts"].items())
            )
            answer = {
                "content": content.strip(),
                "sources": [
                    {
                        "source": result["source"],
                        "asOf": result["asOf"],
                        "start": task["start"],
                        "end": task["end"],
                    }
                ],
                "requiredAction": definition["permission"],
                "toolCalls": [task["tool"]],
                "verification": {
                    "status": "verified",
                    "checks": ["authorized_snapshot", "server_filters", "count_totals"],
                },
            }
        answers.append(answer)
    return {
        "intent": plan["intent"],
        "action": "EXECUTE",
        "content": "\n\n".join(answer["content"] for answer in answers),
        "privateData": any(answer.get("privateData") for answer in answers),
        "sources": [source for answer in answers for source in answer.get("sources", [])],
        "requiredAction": sorted(
            {answer["requiredAction"] for answer in answers if answer.get("requiredAction")}
        ),
        "toolCalls": [tool for answer in answers for tool in answer.get("toolCalls", [])],
        "verification": {"status": "verified", "checks": ["bounded_plan", "all_tools_authorized"]}
        if all(answer.get("verification") for answer in answers)
        else None,
    }


def verify_report(tenant_id, plan, report):
    """Check source scope and arithmetic; never claim an independent DB audit."""
    try:
        endpoint = (
            "operations"
            if plan["metric"] in {"occupancy", "bookings", "operations"}
            else "financial"
        )
        if (report["start"], report["end"], report["currency"]) != (
            plan["start"],
            plan["end"],
            plan["currency"],
        ) or report["source"].split("?", 1)[0] != f"/api/tenants/{tenant_id}/reports/{endpoint}":
            raise ValueError("scope_mismatch")
        values = {
            key: Decimal(value)
            for key, value in report["values"].items()
            if key in LABELS and value not in (None, "unknown")
        }
        if any(not value.is_finite() for value in values.values()):
            raise ValueError("nonfinite")
        for key in {"bookings", "servedNights", "reservedNights", "capacityNights"} & values.keys():
            if values[key] < 0 or values[key] != values[key].to_integral_value():
                raise ValueError("invalid_count")
        if {"roomRevenue", "adr", "servedNights"} <= values.keys() and values["servedNights"] > 0:
            if abs(values["adr"] - values["roomRevenue"] / values["servedNights"]) > Decimal(
                "0.0001"
            ):
                raise ValueError("adr_mismatch")
        if {"netReceipts", "cashReceived", "cashRefunded"} <= values.keys() and values[
            "netReceipts"
        ] != values["cashReceived"] - values["cashRefunded"]:
            raise ValueError("receipts_mismatch")
        if {"reservedOccupancyPercent", "reservedNights", "capacityNights"} <= values.keys():
            capacity = values["capacityNights"]
            if capacity <= 0 or abs(
                values["reservedOccupancyPercent"] - values["reservedNights"] * 100 / capacity
            ) > Decimal("0.01"):
                raise ValueError("occupancy_mismatch")
        for row in report.get("series", []):
            if not plan["start"] <= row["date"] < plan["end"]:
                raise ValueError("series_period")
            if any(
                not Decimal(value).is_finite()
                for key, value in row.items()
                if key in LABELS and value not in (None, "unknown")
            ):
                raise ValueError("series_nonfinite")
    except ValueError, TypeError, KeyError, ArithmeticError:
        raise ApiError(
            503,
            "chatbot_source_unverified",
            "Chưa thể kiểm chứng nguồn số liệu. Vui lòng mở báo cáo để đối chiếu.",
        ) from None


def compare(tenant_id, plan, *, report_reader=None):
    """At most two authorized reads; deltas use Decimal and one native currency."""
    from datetime import date

    start, end = plan["comparison"]
    if not 1 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 31:
        raise ApiError(422, "chatbot_invalid_period", "Mỗi kỳ so sánh tối đa 31 ngày.")
    first_plan = {**plan, "intent": "lookup"}
    second_plan = {**first_plan, "start": start, "end": end}
    captured = []

    def capture(tenant_id, selected):
        report = (report_reader or read_report)(tenant_id, selected)
        captured.append(report)
        return report

    first = _resolve(tenant_id, first_plan, report_reader=capture)
    second = _resolve(tenant_id, second_plan, report_reader=capture)
    if not first.get("verification") or not second.get("verification"):
        return {
            "intent": "compare",
            "action": "RESPOND",
            "content": tx("Một trong hai kỳ chưa đủ dữ liệu để so sánh."),
            "sources": first["sources"] + second["sources"],
            "requiredAction": "reports.view",
            "toolCalls": first.get("toolCalls", []) + second.get("toolCalls", []),
        }
    key = {
        "revenue": "roomRevenue",
        "payments": "netReceipts",
        "occupancy": "reservedOccupancyPercent",
        "bookings": "bookings",
        "operations": "reservedNights",
    }[plan["metric"]]
    current, previous = (
        Decimal(report["values"][key])
        if report["values"].get(key) not in (None, "unknown")
        else None
        for report in captured
    )
    lines = [
        tx("Kỳ gốc:") + "\n" + first["content"],
        tx("Kỳ đối chiếu:") + "\n" + second["content"],
    ]
    if current is not None and previous is not None:
        delta = current - previous
        unit = (
            tx("điểm phần trăm")
            if key == "reservedOccupancyPercent"
            else tx("booking")
            if key == "bookings"
            else tx("đêm phòng")
            if key == "reservedNights"
            else plan["currency"]
        )
        lines.append(
            tx(
                "Chênh lệch {label} (kỳ gốc − kỳ đối chiếu): {delta} {unit}.",
                label=tx(LABELS[key]),
                delta=number(delta),
                unit=unit,
            )
        )
        if key != "reservedOccupancyPercent":
            lines.append(
                tx(
                    "Thay đổi tương đối: {growth}%.",
                    growth=number((delta * 100 / abs(previous)).quantize(Decimal("0.01"))),
                )
                if previous
                else tx("Kỳ đối chiếu bằng 0 nên không tính tỷ lệ thay đổi.")
            )
    lines.append(
        tx(
            "Đối chiếu tổng của hai kỳ; số ngày có thể khác nhau. Đây là mô tả dữ liệu, chưa xác định nguyên nhân."
        )
    )
    return {
        "intent": "compare",
        "action": "EXECUTE",
        "content": "\n\n".join(lines),
        "sources": first["sources"] + second["sources"],
        "requiredAction": "reports.view",
        "toolCalls": first["toolCalls"] + second["toolCalls"],
        "verification": {
            "status": "verified",
            "checks": ["two_authorized_periods", "same_currency", "decimal_delta"],
        },
    }


def summary_lines(metric, series, currency):
    """Compare source-backed halves; weighted occupancy and explicit daily units."""
    ordered = sorted(series, key=lambda row: row["date"])
    halves = (ordered[: len(ordered) // 2], ordered[len(ordered) // 2 :])
    if any(not half for half in halves):
        return []
    if metric == "occupancy":
        if not all("reservedNights" in row and "capacityNights" in row for row in series):
            return []
        capacities = [sum(Decimal(row["capacityNights"]) for row in half) for half in halves]
        if any(value <= 0 for value in capacities):
            return [tx("Chưa đủ khả năng phục vụ để so sánh xu hướng công suất giữa hai nửa kỳ.")]
        averages = [
            sum(Decimal(row["reservedNights"]) for row in half) * 100 / capacity
            for half, capacity in zip(halves, capacities)
        ]
        label, unit = tx("Công suất đặt phòng có trọng số theo khả năng phục vụ"), "%"
    else:
        key = (
            "reservedNights"
            if metric in {"bookings", "operations"}
            else "netReceipts"
            if metric == "payments"
            else "roomRevenue"
        )
        if not all(key in row for row in series):
            return []
        averages = [
            sum((Decimal(row[key]) for row in half), Decimal(0)) / len(half) for half in halves
        ]
        label = tx(LABELS[key]) + tx(" bình quân/ngày")
        unit = tx("đêm phòng") if key == "reservedNights" else currency
    first, second = [
        value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP) for value in averages
    ]
    trend = tx("tăng" if second > first else "giảm" if second < first else "không đổi")
    return [
        tx(
            "{label}: nửa đầu kỳ {first} {unit}; nửa sau kỳ {second} {unit} ({trend}). So sánh mô tả dữ liệu, chưa xác định nguyên nhân.",
            label=label,
            first=number(first),
            second=number(second),
            unit=unit,
            trend=trend,
        )
    ]
