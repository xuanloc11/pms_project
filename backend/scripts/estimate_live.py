"""Dá»± toÃ¡n ngoáº¡i tuyáº¿n, chá»‰ giá»¯ thÃ¢n yÃªu cáº§u trong RAM."""

import argparse
import json
import math
from io import BytesIO
from unittest.mock import patch

from scripts.test_network import loopback_only


class Capture:
    def __init__(self):
        self.payloads = []

    def open(self, request, timeout):
        self.payloads.append(json.loads(request.data))
        return BytesIO(b"{}")


def capture(chat, builder):
    from pms_api.ai import acceptance, evaluation, responses

    data = acceptance.dataset()
    groups = {"chat": [], "builder": []}
    recorder = Capture()
    complete = responses.complete
    with patch.object(
        responses, "complete", lambda transport=None, **kw: complete(**kw, transport=recorder)
    ):
        for case in data["cases"]:
            key = case["id"]
            group = "builder" if key.startswith("B") else "chat"
            config = dict(
                enabled=True, key="offline", model=builder if group == "builder" else chat
            )
            recorder.payloads.clear()
            evaluation.run_case(
                case, config=config, source=data["sources"].get(key), guide_digest=acceptance.GUIDE
            )
            expected = int(key not in {"Q57", "Q58", "Q59", "Q60"})
            if len(recorder.payloads) != expected:
                raise ValueError(f"Sai sá»‘ yÃªu cáº§u {key}")
            groups[group].extend(recorder.payloads)
    if [len(v) for v in groups.values()] != [66, 20]:
        raise ValueError("Bá»™ Ä‘á» Ä‘Ã£ thay Ä‘á»•i")
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for group in ("chat", "builder"):
        parser.add_argument("--" + group + "-model", default="OFFLINE")
        for direction in ("in", "out"):
            parser.add_argument("--" + group + "-" + direction, type=float)
    args = vars(parser.parse_args())
    groups = capture(args["chat_model"], args["builder_model"])
    print("runs group json_chars scenario input output USD")
    for n in (1, 3):
        for group, payloads in groups.items():
            prices = [args[group + "_" + d] for d in ("in", "out")]
            if any(x is not None for x in prices) and not all(
                x is not None and math.isfinite(x) and x >= 0 for x in prices
            ):
                parser.error("Cáº§n Ä‘á»§ cáº·p Ä‘Æ¡n giÃ¡ khÃ´ng Ã¢m")
            chars = sum(len(json.dumps(p, ensure_ascii=False)) for p in payloads) * n
            cap = sum(p["max_output_tokens"] for p in payloads) * n
            for scenario, ratio, fraction in zip(
                ("min", "ká»³_vá»ng", "max"),
                (4, 3, 1),
                ((0.01, 0.025, 1) if group == "chat" else (0.1, 0.5, 1)),
                strict=True,
            ):
                incoming = math.ceil(chars / ratio)
                outgoing = math.ceil(cap * fraction)
                cost = (
                    "â€”"
                    if prices[0] is None
                    else f"{(incoming * prices[0] + outgoing * prices[1]) / 1e6:.8f}"
                )
                print(n, group, chars, scenario, incoming, outgoing, cost)


if __name__ == "__main__":
    with loopback_only():
        main()

