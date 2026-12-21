"""Kiểm tra bản sao bảng duyệt, không cấp phê duyệt."""

import argparse
import csv
from pathlib import Path


def check(path):
    frozen = Path(__file__).resolve().parents[2] / "testing" / "acceptance-prepared-v1"
    if path.resolve().is_relative_to(frozen) or "acceptance-prepared-v1" in path.resolve().parts:
        raise ValueError("Hãy dùng bản sao ngoài gói đóng băng")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    ids = {f"{p}{i:02}" for p, n in (("Q", 60), ("D", 10), ("B", 20)) for i in range(1, n + 1)}
    if len(rows) != 90 or {r.get("caseId") for r in rows} != ids:
        raise ValueError("Cần đúng 90 mã ca duy nhất Q01–60, D01–10, B01–20")
    errors = []
    for row in rows:
        key = row["caseId"]

        def field(name, row=row):
            return " ".join((row.get(name) or "").split()).casefold()

        names = {field("reviewer1"), field("reviewer2")}
        if len(names) != 2 or names & {"", "pending", "n/a", "-"}:
            errors.append(key + " cần hai người duyệt khác nhau")
        if row.get("approval") not in {"APPROVED", "REJECTED", "PENDING"}:
            errors.append(key + " approval không hợp lệ")
        elif row["approval"] != "APPROVED":
            errors.append(key + " chưa được duyệt")
        if "Q01" <= key <= "Q40" and field("independentNumericOracle") in {
            "",
            "pending",
            "n/a",
            "-",
        }:
            errors.append(key + " thiếu independentNumericOracle")
    if errors:
        raise ValueError("\n".join(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("copy", type=Path)
    try:
        check(parser.parse_args().copy)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    print("Đủ trường cho 90 ca. Cần đối chiếu chứng cứ thủ công.")
