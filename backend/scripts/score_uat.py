"""Chấm bản sao UAT và SUS đã điền."""

import argparse
import csv
import json
from pathlib import Path
from statistics import mean

TASKS = (
    "create_booking",
    "check_in",
    "check_out",
    "ask_sourced_ai",
    "create_review_publish_landing",
)
QUESTIONS = [f"Q{i}" for i in range(1, 11)]


def sus(values):
    if len(values) != 10 or any(x not in range(1, 6) for x in values):
        raise ValueError("SUS cần 10 số từ 1 đến 5")
    return 2.5 * sum(5 - x if i % 2 else x - 1 for i, x in enumerate(values))


def read(path, columns):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = ["participant", "outsideTeamConfirmed", *columns]
        if next(reader, None) != header:
            raise ValueError(f"{path} sai tiêu đề")
        for fields in reader:
            row = dict(zip(header, (v.strip() for v in fields), strict=True))
            if not all(row.values()) or row["outsideTeamConfirmed"].lower() != "true":
                raise ValueError(f"{path} dòng {reader.line_num} thiếu dữ liệu hoặc xác nhận")
            yield row


def score(tasks, responses):
    people = {}
    for row in read(responses, QUESTIONS):
        person = row["participant"].casefold()
        if person in people:
            raise ValueError("Trùng người")
        people[person] = sus([int(row[q]) for q in QUESTIONS])
    if len(people) < 5:
        raise ValueError("Cần ít nhất 5 người")
    expected = {(p, t) for p in people for t in TASKS}
    successes = fast = 0
    for row in read(tasks, ["role", "task", "success", "elapsedSeconds", "notes"]):
        key = row["participant"].casefold(), row["task"]
        seconds = int(row["elapsedSeconds"])
        success = row["success"].lower()
        if (
            key not in expected
            or seconds <= 0
            or row["role"] != "HOTEL_OWNER"
            or success not in {"true", "false"}
        ):
            raise ValueError(f"Sai hoặc trùng tác vụ {key}")
        expected.remove(key)
        successes += success == "true"
        fast += success == "true" and seconds <= 900 and key[1] == TASKS[-1]
    if expected:
        raise ValueError("Thiếu tác vụ")
    rate = 100 * successes / (len(people) * len(TASKS))
    average = mean(people.values())
    return dict(
        participants=len(people),
        completionPercent=rate,
        meanSUS=average,
        U01=rate >= 80 and average >= 68,
        builderWithin900s=fast,
        B04Timing=fast * 5 >= 4 * len(people),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", type=Path)
    parser.add_argument("responses", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(score(args.tasks, args.responses), indent=2))
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
