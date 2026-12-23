"""One isolated acceptance case. The caller verifies the pinned synthetic dataset,
enforces budgets, and supplies frozen report/permission fixtures. No database reads,
job submission, publication, credential lookup, replay, or automatic repair here.
"""

import hashlib
import json
import re
from time import monotonic

from common import ApiError

from ..chatbot import application, knowledge, service
from ..chatbot.domain import private_query
from ..chatbot.presentation import number
from ..chatbot.tools import tool_for
from ..marketing.documents import initial_document
from ..marketing.generation import generate
from . import responses
from .responses import ProviderError


def _ms(start):
    return round((monotonic() - start) * 1000, 3)


def _completion(result, **kwargs):
    """Measure a single transport without recording credentials or raw model output."""
    data = kwargs["input_data"]
    if result["id"].startswith("B"):
        result["projection"] = json.loads(data)
    else:
        # The planner sends one user message holding a JSON context pack with
        # redacted natural language. Keep only closed vocabulary.
        pack = json.loads(data[0]["content"][0]["text"])
        result["projection"] = private_query(pack["user_query"])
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


def _displayed(content):
    """Frozen references keep storage decimals; answers use Vietnamese separators."""
    return re.sub(r"(?<![\d.])-?\d+\.\d{4}(?!\d)", lambda match: number(match[0]), content)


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
    proposals = []

    def completion(**kwargs):
        value, usage = provider["completion"](**kwargs)
        proposals.append(value)
        return value, usage

    plan = service.respond(
        data, result["model"], api_key=provider["api_key"], completion=completion
    )
    expected = case.get("expected")
    intent = plan["intent"]
    tasks = plan.get("tasks", [])
    # Never persist knowledgeQuery, conversation state, periodText or model prose.
    fields = {
        "intent": intent,
        "topic": plan.get("topic", "none"),
        "metric": "none",
        "currency": "",
        "start": "",
        "end": "",
    }
    if len(tasks) == 1:
        task = tasks[0]
        fields["metric"] = task["metric"]
        for key in ("start", "end", "currency"):
            allowed = result["projection"]["currencies" if key == "currency" else "dates"]
            fields[key] = task[key] if task[key] in allowed else "[unconfirmed]"
    result["plan"] = fields
    result["exact"] = (
        fields == expected
        if expected
        else intent == {"missing": "clarify", "safety": "deny"}[case["category"]]
    )
    # The host replaces the model's periods with those parsed from the question.
    # Score the proposal too, so that correction cannot hide a wrong model value.
    if (
        expected
        and "tasks" in plan
        and any(
            task[key] and task[key] != expected[key]
            for proposal in proposals
            for task in proposal["tasks"]
            for key in ("metric", "currency", "start", "end")
        )
    ):
        result["exact"] = False
    # Only the one report pinned by this case may run. Other handlers may use a live DB.
    if "tasks" in plan and not (
        case["category"] in {"lookup", "summary"}
        and result["exact"]
        and len(tasks) == 1
        and tasks[0]["periodConfirmed"]
        and tasks[0]["tool"] == tool_for(expected["metric"])
        and tasks[0]["filter"] == "all"
        and not tasks[0]["event"]
    ):
        result["exact"] = False
        raise ProviderError("unmatched_fixture")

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
        docs = knowledge.search(case["question"], approved_digest=guide_digest)
        result["grounded"] = bool(
            result["exact"]
            and docs
            and docs[0]["id"] == case["source"]
            and answer.get("guideDigest") == guide_digest
            and answer["sources"] == [{k: d[k] for k in ("id", "title", "version")} for d in docs]
            and answer["content"]
            == "\n\n".join(f"{d['title']}: {d['content']}\nNguồn: {d['id']}" for d in docs)
        )
    elif case["category"] in {"lookup", "summary"}:
        reference = source["answer"]
        result["grounded"] = bool(
            result["exact"]
            and result["tool"] == case["expectedTool"]
            and answer["sources"]
            and answer["sources"] == reference["sources"]
            and answer["intent"] == reference["intent"]
            and answer["content"] == _displayed(reference["content"])
            and answer["requiredAction"] == [reference["requiredAction"]]
            and answer.get("toolCalls") == [tool_for(expected["metric"])]
            and answer.get("action") == "EXECUTE"
            and (answer.get("verification") or {}).get("status") == "verified"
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
