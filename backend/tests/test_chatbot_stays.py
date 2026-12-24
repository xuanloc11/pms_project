"""Scoped stay lookups and the private-selector/provider boundary."""

import json
import unittest
from unittest.mock import Mock, patch

from pms_api.chatbot import application, planner, service, stays


def detail_document(event="search", status="IN_HOUSE"):
    return {
        "intent": "lookup",
        "contextMode": "continue",
        "topic": "none",
        "question": "",
        "suggestions": [],
        "tasks": [
            {
                "tool": "reservations.details",
                "metric": "stay_details",
                "event": event,
                "filter": status,
                "currency": "",
                "start": "",
                "end": "",
                "periodText": "",
            }
        ],
    }


class PrivateBoundaryTests(unittest.TestCase):
    def test_unmatched_search_asks_without_broadening_and_new_topic_drops_old_selector(self):
        plan = {
            "intent": "lookup",
            "tasks": detail_document()["tasks"],
            "conversationState": planner.state(detail_document()["tasks"]),
        }
        value = stays.bind_plan(plan, detail_document(), {"current": {}, "previous": None}, "vi")
        self.assertEqual(value["intent"], "clarify")
        self.assertIn("guestOrRoom", value["missingParameters"])
        value = stays.bind_plan(
            plan,
            {**detail_document(), "contextMode": "new"},
            {"current": {}, "previous": {"guest": ["A"]}},
            "vi",
        )
        self.assertEqual(value["intent"], "clarify")

    def test_new_unknown_name_never_falls_back_to_previous_private_guest(self):
        private = stays.prepare(
            {"messages": [{"role": "user", "content": "Khách tên Nguyễn Văn Bình đang ở đâu?"}]},
            {"guests": ["Nguyễn Văn An"], "rooms": []},
        )
        self.assertTrue(private["requested"])
        self.assertEqual(private["selection"], {})
        plan = {
            "intent": "lookup",
            "tasks": detail_document("list")["tasks"],
            "conversationState": planner.state(detail_document()["tasks"]),
        }
        result = stays.bind_plan(
            plan,
            detail_document("list"),
            {"currentRequested": True, "previous": {"guest": ["Nguyễn Văn An"]}},
            "vi",
        )
        self.assertEqual(result["intent"], "clarify")
        self.assertNotIn("Nguyễn Văn An", json.dumps(result, ensure_ascii=False))

    def test_explicit_list_does_not_reuse_previous_guest_selector(self):
        task = detail_document("list")["tasks"][0]
        plan = {"intent": "lookup", "tasks": [task], "conversationState": planner.state([task])}
        result = stays.bind_plan(
            plan, detail_document("list"), {"previous": {"guest": ["Private"]}}, "vi"
        )
        self.assertNotIn("privateSelection", result)
        self.assertEqual(result["tasks"][0]["event"], "list")

    def test_bare_room_reply_is_resolved_locally_and_unknown_room_does_not_match(self):
        self.assertEqual(
            stays.mask_and_select("D204", {"rooms": ["D204"]}), ("[room]", {"room": ["D204"]})
        )
        self.assertEqual(stays.mask_and_select("Phòng D2040", {"rooms": ["D204"]})[1], {})

    def test_room_moves_show_dated_segments_not_one_invented_current_room(self):
        rows = [
            {
                "guestNames": ["Private Guest"],
                "status": "IN_HOUSE",
                "checkIn": "2026-12-20",
                "checkOut": "2026-12-26",
                "roomStays": [
                    {"room": "101", "start": "2026-12-20", "end": "2026-12-23"},
                    {"room": "202", "start": "2026-12-23", "end": "2026-12-26"},
                ],
            }
        ]
        gate = Mock(side_effect=lambda _permission: lambda handler: handler)
        with (
            patch.object(stays, "require_tenant", gate),
            patch.object(stays, "read_records", return_value=rows),
        ):
            value = application.resolve(
                "hotel-a",
                {
                    "intent": "lookup",
                    "tasks": detail_document()["tasks"],
                    "privateSelection": {"guest": ["Private Guest"]},
                },
            )
        self.assertIn("Phòng 101: từ 2026-12-20 đến 2026-12-23", value["content"])
        self.assertIn("Phòng 202: từ 2026-12-23 đến 2026-12-26", value["content"])
        self.assertTrue(value["privateData"])
        gate.assert_called_with("reservations.view")

    def test_room_period_search_respects_segment_overlap_and_explicit_truncation(self):
        rows = [
            {
                "guestNames": ["A"],
                "status": "IN_HOUSE",
                "checkIn": "2026-12-20",
                "checkOut": "2026-12-26",
                "roomStays": [
                    {"room": "101", "start": "2026-12-20", "end": "2026-12-23"},
                    {"room": "202", "start": "2026-12-23", "end": "2026-12-26"},
                ],
            }
        ]
        selected = {**detail_document()["tasks"][0], "start": "2026-12-23", "end": "2026-12-24"}

        def gate(_permission):
            return lambda handler: handler

        with (
            patch.object(stays, "require_tenant", gate),
            patch.object(stays, "read_records", return_value=rows * 25),
        ):
            self.assertEqual(stays.lookup("hotel-a", selected, {"room": ["101"]})["total"], 0)
            result = stays.lookup("hotel-a", selected, {"room": ["202"]})
            self.assertEqual(result["total"], 25)
            self.assertEqual(len(result["rows"]), 20)
            self.assertTrue(result["truncated"])

    def test_only_masked_question_and_public_memory_are_sent_to_provider(self):
        # This check exercises the actual service->complete boundary, including a
        # canary selector in old server memory and in the separate local argument.
        data = {
            "locale": "vi",
            "messages": [{"role": "user", "content": "Khách [guest] ở phòng nào?"}],
            "_state": {
                **planner.state([]),
                "privateSelection": {"guest": ["CANARY PRIVATE GUEST"]},
            },
        }
        complete = Mock(
            return_value=(
                {
                    "intent": "unsupported",
                    "contextMode": "new",
                    "topic": "none",
                    "tasks": [],
                    "question": "",
                    "suggestions": [],
                },
                {},
            )
        )
        service.respond(
            data,
            "fixture",
            api_key="fixture",
            completion=complete,
            private_selection={"current": {"guest": ["CANARY PRIVATE GUEST"]}},
        )
        sent = json.dumps(complete.call_args.kwargs)
        self.assertNotIn("CANARY", sent)
        self.assertNotIn("privateSelection", sent)
        self.assertNotIn("private_selection", sent)
        self.assertIn("[guest]", sent)

    def test_local_name_match_is_case_and_accent_insensitive_and_masks_all_user_turns(self):
        data = {
            "messages": [
                {"role": "user", "content": "Nguyễn Văn An đang ở đâu?"},
                {"role": "assistant", "content": "PRIVATE REPORT"},
                {"role": "user", "content": "nguyen van an có ở phòng D204 không?"},
            ]
        }
        context = stays.prepare(data, {"guests": ["Nguyễn Văn An"], "rooms": ["D204"]})
        self.assertEqual(context["selection"], {"guest": ["Nguyễn Văn An"], "room": ["D204"]})
        wire = json.dumps(context["messages"], ensure_ascii=False)
        for value in ("Nguyễn", "nguyen", "D204", "PRIVATE REPORT"):
            self.assertNotIn(value, wire)
        self.assertIn("[guest]", wire)
        self.assertIn("[room]", wire)


if __name__ == "__main__":
    unittest.main()
