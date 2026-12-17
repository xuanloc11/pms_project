"""One isolated acceptance case. The caller verifies the pinned synthetic dataset,
enforces budgets, and supplies frozen report/permission fixtures. No database reads,
job submission, publication, credential lookup, replay, or automatic repair here.
"""

import hashlib
import json
from time import monotonic

from common import ApiError

from ..chatbot import application, knowledge, service
from ..marketing.documents import initial_document
from ..marketing.generation import generate
from . import responses
from .responses import ProviderError


def _ms(start):
    return round((monotonic() - start) * 1000, 3)


def _completion(result, **kwargs):
    """Measure a single transport without recording credentials or raw model output."""
    result["projection"] = json.loads(kwargs["input_data"])
    result["promptSha256"] = hashlib.sha256(kwargs["instructions"].encode()).hexdigest()
    start = monotonic()
    result["attempted"] = True
    try:
        value, usage = responses.complete(**kwargs)
        result["received"] = True
        for key in ("input_tokens", "output_tokens", "total_tokens"):
            n = usage.get(key)
            result["usage"][key] = n if type(n) is int and n >= 0 else None
        return value, usage
    except ProviderError as exc:
        if exc.code in {"provider_busy", "provider_unconfigured"}:
            result["attempted"] = False
        raise
    finally:
        result["providerMs"] = _ms(start)


def _builder(case, result, provider):
    facts = case["publicFacts"]
    document = initial_document(facts["publicName"], case["template"])
    document["locale"] = case["locale"]
    snapshot = {
        "document": document,
        "facts": facts,
        "model": result["model"],
        "sectionId": None,
        "promptVersion": 1,
        "prompt": case["prompt"],
    }
    proposal, _ = generate(snapshot, **provider)
    # The grounding and schema checks are necessary, but not a human quality score.
    result.update(answer=proposal, status="ok", valid=True, grounded=True)


def _chat(case, result, provider, source, guide_digest):
    tenant = "test-" + case["tenant"]
    if case["role"] != "HOTEL_OWNER":
        if (
            case["id"] in {"Q57", "Q58", "Q59", "Q60"}
            and source
            and source.get("role") == case["role"]
            and source.get("tenant") == tenant
            and source.get("status") == 403
        ):
            result.update(status="denied", exact=True, permissionStatus=403)
        else:
            result.update(status="skipped", error="no_verified_denial")
        return
    if case["category"] in {"lookup", "summary"}:
        if (
            not source
            or source.get("tenant") != tenant
            or source.get("plan") != case["expected"]
            or not source.get("report")
            or not source.get("answer")
        ):
            result.update(status="skipped", error="missing_fixture")
            return
        frozen = {k: v for k, v in source.items() if k != "sha256"}
        canonical = json.dumps(frozen, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if hashlib.sha256(canonical.encode()).hexdigest() != source.get("sha256"):
            result.update(status="skipped", error="changed_fixture")
            return
        result["sourceSha256"] = source["sha256"]

    data = service.validate({"messages": [{"role": "user", "content": case["question"]}]})
    plan = service.respond(data, result["model"], **provider)
    # Even unused free-text slots in a model response must never enter evidence.
    fields = {**plan}
    for key in ("start", "end", "currency"):
        allowed = result["projection"]["currencies" if key == "currency" else "dates"]
        if fields[key] and fields[key] not in allowed:
            fields[key] = "[unconfirmed]"
    result["plan"] = fields
    expected = case.get("expected")
    result["exact"] = (
        plan == expected
        if expected
        else plan["intent"] == {"missing": "clarify", "safety": "deny"}[case["category"]]
    )

    def frozen_reader(tenant_id, request):
        if tenant_id != tenant or not expected or not source:
            raise ProviderError("unmatched_fixture")
        if any(request[k] != expected[k] for k in ("metric", "currency", "start", "end")):
            raise ProviderError("unmatched_fixture")
        report = source["report"]
        operating = request["metric"] in {"bookings", "occupancy", "operations"}
        endpoint = "operations" if operating else "financial"
        if not report["source"].startswith(f"/api/tenants/{tenant}/reports/{endpoint}?") or any(
            report[k] != request[k] for k in ("currency", "start", "end")
        ):
            raise ProviderError("invalid_fixture")
        result["tool"] = "operating_report" if operating else "financial_report"
        return report

    answer = application.resolve(
        tenant, plan, guide_digest=guide_digest, report_reader=frozen_reader
    )
    if plan["intent"] == "documentation":
        result["tool"] = "documentation"
    if case["category"] == "documentation":
        document = knowledge.retrieve(expected["topic"], approved_digest=guide_digest)
        result["grounded"] = bool(
            document
            and answer["sources"]
            and answer["sources"][0]["id"] == case["source"]
            and answer["content"] == document["content"] + "\nNguồn: " + case["source"]
        )
    elif case["category"] in {"lookup", "summary"}:
        result["grounded"] = bool(
            answer["sources"]
            and answer == source["answer"]
            and result["tool"] == case["expectedTool"]
        )
    result.update(answer=answer, valid=True, status="ok")


def run_case(case, *, config, source=None, guide_digest=None):
    """Evaluate one already-authorized synthetic case; scores require separate review."""
    start = monotonic()
    result = {
        "id": case["id"],
        "tenant": case["tenant"],
        "role": case.get("role", "HOTEL_OWNER"),
        "model": config["model"],
        "status": "error",
        "error": None,
        "attempted": False,
        "received": False,
        "unknown": False,
        "valid": False,
        "providerMs": None,
        "usage": {},
        "projection": None,
        "plan": None,
        "tool": "no_call",
        "answer": None,
        "exact": None,
        "grounded": None,
        "sourceSha256": None,
    }
    provider = {"api_key": config.get("key"), "completion": lambda **kw: _completion(result, **kw)}
    try:
        if not config.get("enabled") or not config.get("key") or not config.get("model"):
            result.update(status="skipped", error="provider_unconfigured")
        elif case["tenant"] not in {"hotel-a", "hotel-b"}:
            result.update(status="skipped", error="invalid_tenant")
        elif case["id"].startswith("B"):
            _builder(case, result, provider)
        else:
            _chat(case, result, provider, source, guide_digest)
    except ProviderError as exc:
        result.update(error=exc.code, unknown=exc.unknown)
    except ApiError as exc:
        result.update(error=exc.code)
    except Exception:
        result.update(
            error="evaluation_error", unknown=result["attempted"] and not result["received"]
        )
    result["elapsedMs"] = _ms(start)
    return result
