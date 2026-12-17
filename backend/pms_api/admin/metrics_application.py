"""Append-only measurements, filtered history and latest-status aggregates."""

import hashlib
import json
from datetime import UTC

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from common import ApiError
from pms_api.core_models import MetricMeasurement, uid
from pms_api.extensions import db
from pms_api.ports import runtime
from pms_api.security import audit

from .metrics_domain import CATALOG, catalog, validated


def serialize(row):
    measured = row.measured_at
    if measured.tzinfo is None:
        measured = measured.replace(tzinfo=UTC)
    return {
        "id": row.id,
        "runId": row.run_id,
        "metricCode": row.metric_code,
        "environment": row.environment,
        "status": row.status,
        "measuredAt": measured.isoformat(),
        "value": float(row.value) if row.value is not None else None,
        "unit": row.unit,
        "total": row.total,
        "passed": row.passed,
        "failed": row.failed,
        "skipped": row.skipped,
        "evidence": row.evidence,
    }


def handle_measurements():
    if runtime().request.method == "GET" and runtime().request.args.get("evidence") == "ai-live-v1":
        if runtime().state.user.global_role != "SUPER_ADMIN":
            raise ApiError(403, "forbidden", "Chỉ quản trị viên cấp cao được tải kết quả.")
        from pms_api.ai.acceptance import read_evidence

        response = runtime().json_response(read_evidence())
        response.headers["Content-Disposition"] = 'attachment; filename="loha-ai-live-v1.json"'
        return response
    if runtime().request.method != "GET":
        data = validated(runtime().payload())
        normalized = {
            **data,
            "measuredAt": data["measuredAt"].isoformat(),
            "value": str(data["value"]) if data["value"] is not None else None,
        }
        fingerprint = hashlib.sha256(
            json.dumps(
                normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        row_id = uid()
        db.session.execute(
            insert(MetricMeasurement)
            .values(
                id=row_id,
                run_id=data["runId"],
                metric_code=data["metricCode"],
                environment=data["environment"],
                status=data["status"],
                measured_at=data["measuredAt"],
                value=data["value"],
                unit=data["unit"],
                total=data["total"],
                passed=data["passed"],
                failed=data["failed"],
                skipped=data["skipped"],
                evidence=data["evidence"],
                fingerprint=fingerprint,
                recorded_by=runtime().state.user.id,
            )
            .on_conflict_do_nothing(
                index_elements=[MetricMeasurement.run_id, MetricMeasurement.metric_code]
            )
        )
        row = db.session.scalar(
            select(MetricMeasurement).where(
                MetricMeasurement.run_id == data["runId"],
                MetricMeasurement.metric_code == data["metricCode"],
            )
        )
        if row.fingerprint != fingerprint:
            raise ApiError(
                409,
                "measurement_conflict",
                "Đợt đo và metric đã có nội dung khác; lịch sử được giữ nguyên.",
            )
        if row.id == row_id:
            audit(
                "metric.recorded",
                "metric",
                row.id,
                {"code": row.metric_code, "runId": row.run_id, "status": row.status},
            )
        return {"measurement": serialize(row)}
    code = runtime().request.args.get("metricCode", "M04")
    environment = runtime().request.args.get("environment", "")
    if code not in CATALOG or len(environment) > 80:
        raise ApiError(422, "invalid_measurement_filter", "Bộ lọc metric không hợp lệ.")
    query = select(MetricMeasurement)
    if environment:
        query = query.where(MetricMeasurement.environment == environment)
    ordered = query.order_by(MetricMeasurement.measured_at.desc(), MetricMeasurement.id.desc())
    # Rank the latest observation for each commitment without loading all history.
    ranking = select(
        MetricMeasurement.id,
        func.row_number()
        .over(
            partition_by=MetricMeasurement.metric_code,
            order_by=[MetricMeasurement.measured_at.desc(), MetricMeasurement.id.desc()],
        )
        .label("rank"),
    )
    if environment:
        ranking = ranking.where(MetricMeasurement.environment == environment)
    ranked = ranking.subquery()
    latest_query = (
        select(MetricMeasurement)
        .join(ranked, ranked.c.id == MetricMeasurement.id)
        .where(ranked.c.rank == 1)
        .order_by(MetricMeasurement.metric_code)
    )
    latest = [serialize(row) for row in db.session.scalars(latest_query)]
    history = [
        serialize(row)
        for row in db.session.scalars(
            ordered.where(MetricMeasurement.metric_code == code).limit(200)
        )
    ][::-1]
    summary = dict.fromkeys(["passed", "failed", "partial", "not_verified"], 0)
    for row in latest:
        summary[row["status"]] += 1
    summary["not_verified"] += len(CATALOG) - len(latest)
    environments = db.session.scalars(
        select(MetricMeasurement.environment).distinct().order_by(MetricMeasurement.environment)
    ).all()
    return {
        "catalog": catalog(),
        "latest": latest,
        "history": history,
        "summary": summary,
        "environments": environments,
        "selectedMetric": code,
    }
