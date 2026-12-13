"""Bounded OpenAI Responses transport. No retries or credential-bearing redirects."""

import json
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENDPOINT = "https://api.openai.com/v1/responses"
MAX_BYTES = 512 * 1024
_slots = threading.BoundedSemaphore(8)


class ProviderError(Exception):
    def __init__(self, code, *, unknown=False):
        self.code, self.unknown = code, unknown
        super().__init__(code)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def complete(*, api_key, model, instructions, input_data, schema, name, timeout=25, transport=None):
    """Hard caller deadline; timed-out IO owns no application/DB context.

    At most eight daemon transports can remain in flight. Their slots are released
    only after IO ends, so repeated timeouts cannot create unbounded paid requests.
    Unknown outcomes must not be automatically retried by product modules.
    """
    if not api_key or not model:
        raise ProviderError("provider_unconfigured")
    budget = min(max(float(timeout), 0.001), 25)
    payload = {
        "model": model,
        "instructions": instructions,
        "input": input_data,
        "store": False,
        "max_output_tokens": 6000,
        "text": {"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}},
    }
    request = Request(
        ENDPOINT,
        method="POST",
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
        data=json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"),
    )
    if not _slots.acquire(blocking=False):
        raise ProviderError("provider_busy")
    done, outcome = threading.Event(), {}
    started = time.monotonic()

    def perform():
        try:
            opener = transport or build_opener(NoRedirect())
            with opener.open(request, timeout=budget) as response:
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ProviderError("response_too_large")
            result = json.loads(raw)
            if not isinstance(result, dict) or result.get("status") != "completed":
                raise ProviderError("incomplete_response")
            parts = []
            for message in result.get("output", []):
                for item in message.get("content", []):
                    if item.get("type") == "refusal":
                        raise ProviderError("provider_refused")
                    if item.get("type") == "output_text" and isinstance(item.get("text"), str):
                        parts.append(item["text"])
            if not parts:
                raise ProviderError("refused_or_empty")
            document = json.loads("".join(parts))
            usage = result.get("usage") or {}
            if not isinstance(usage, dict):
                usage = {}
            outcome["result"] = (
                document,
                {k: usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")},
            )
        except ProviderError as error:
            outcome["error"] = error
        except HTTPError as error:
            outcome["error"] = ProviderError(
                "rate_limited" if error.code == 429 else "provider_rejected",
                unknown=error.code >= 500,
            )
        except URLError, TimeoutError, OSError:
            outcome["error"] = ProviderError("provider_outcome_unknown", unknown=True)
        except ValueError, TypeError, KeyError, AttributeError:
            outcome["error"] = ProviderError("invalid_response")
        except Exception:
            outcome["error"] = ProviderError("provider_outcome_unknown", unknown=True)
        finally:
            _slots.release()
            done.set()

    try:
        threading.Thread(target=perform, name="openai-responses", daemon=True).start()
    except RuntimeError:
        _slots.release()
        raise ProviderError("provider_busy") from None
    if not done.wait(max(0, budget - (time.monotonic() - started))):
        raise ProviderError("provider_timeout", unknown=True)
    if "error" in outcome:
        raise outcome["error"]
    return outcome["result"]
