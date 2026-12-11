#!/usr/bin/env python3
"""csvguard - validate CSV headers against an expected schema, and fix safe drift.

Why this exists: most "the report is broken" incidents are a misspelled or
reordered header, not bad data. csvguard tells you exactly which columns are
missing, extra, duplicated or merely renamed, and can rewrite a working copy
without touching values.

Usage:
    csvguard check  data.csv --expect id,date,region,amount,currency
    csvguard fix    data.csv --expect id,date,region,amount,currency -o fixed.csv
    csvguard check  data.csv --expect-file schema.txt --json

Exit codes: 0 = headers match, 1 = drift found (check) / fixed copy written (fix), 2 = usage or IO error.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import io
import json
import sys
from dataclasses import dataclass, field, asdict

BOM = "\ufeff"


@dataclass
class Report:
    path: str
    delimiter: str
    header: list[str] = field(default_factory=list)
    expected: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    duplicated: list[str] = field(default_factory=list)
    renamed: dict[str, str] = field(default_factory=dict)  # found -> expected
    reordered: bool = False
    rows: int = 0
    ragged_rows: list[int] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.missing or self.extra or self.duplicated or self.renamed)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ok"] = self.ok
        return d


def detect_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.splitlines()[0].count(d) for d in ",;\t|"}
        return max(counts, key=counts.get) if any(counts.values()) else ","


def read_csv(path: str) -> tuple[Report, list[list[str]]]:
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        sample = fh.read(8192)
        fh.seek(0)
        delim = detect_delimiter(sample)
        reader = csv.reader(fh, delimiter=delim)
        rows = [r for r in reader if r and any(cell.strip() for cell in r)]
    if not rows:
        raise ValueError(f"{path}: no rows")
    header = [c.strip().lstrip(BOM) for c in rows[0]]
    return Report(path=path, delimiter=delim, header=header, rows=len(rows) - 1), rows


def compare(rep: Report, expected: list[str], fuzzy: float = 0.75) -> Report:
    rep.expected = list(expected)
    seen: set[str] = set()
    for col in rep.header:
        if col in seen:
            rep.duplicated.append(col)
        seen.add(col)

    remaining = [c for c in expected if c not in rep.header]
    for col in rep.header:
        if col in expected:
            continue
        match = difflib.get_close_matches(col, remaining, n=1, cutoff=fuzzy)
        if match:
            rep.renamed[col] = match[0]
            remaining.remove(match[0])
        else:
            rep.extra.append(col)

    rep.missing = [c for c in expected if c not in rep.header and c not in rep.renamed.values()]
    present = [c for c in rep.header if c in expected or c in rep.renamed]
    rep.reordered = present != [c for c in expected if c in present]
    return rep


def apply_fix(rows: list[list[str]], rep: Report) -> list[list[str]]:
    header = [rep.renamed.get(c, c) for c in rep.header]
    keep = [i for i, c in enumerate(header) if c in rep.expected]
    order = sorted(keep, key=lambda i: rep.expected.index(header[i]))
    out = [[header[i] for i in order]]
    for row in rows[1:]:
        if len(row) != len(header):
            rep.ragged_rows.append(len(rep.ragged_rows) + 2)
        out.append([row[i] if i < len(row) else "" for i in order])
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="csvguard", description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("check", "fix"))
    ap.add_argument("path")
    ap.add_argument("--expect", help="comma-separated expected header, in order")
    ap.add_argument("--expect-file", help="file with one expected column per line")
    ap.add_argument("-o", "--out", help="output path for fix")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--fuzzy", type=float, default=0.75, help="rename similarity cutoff (0-1)")
    args = ap.parse_args(argv)

    if args.expect:
        expected = [c.strip() for c in args.expect.split(",") if c.strip()]
    elif args.expect_file:
        with open(args.expect_file, encoding="utf-8") as fh:
            expected = [
                col.strip()
                for line in fh
                for col in line.split(",")
                if col.strip()
            ]
    else:
        ap.error("one of --expect or --expect-file is required")

    try:
        rep, rows = read_csv(args.path)
    except (OSError, ValueError) as exc:
        print(f"csvguard: {exc}", file=sys.stderr)
        return 2

    compare(rep, expected, fuzzy=args.fuzzy)

    if args.command == "fix":
        fixed = apply_fix(rows, rep)
        buf = io.StringIO()
        csv.writer(buf, delimiter=rep.delimiter, lineterminator="\n").writerows(fixed)
        target = args.out or "-"
        if target == "-":
            sys.stdout.write(buf.getvalue())
        else:
            with open(target, "w", encoding="utf-8", newline="") as fh:
                fh.write(buf.getvalue())

    if args.json:
        print(json.dumps(rep.to_dict(), indent=2))
    else:
        status = "OK" if rep.ok else "DRIFT"
        print(f"{status} {rep.path} delimiter={rep.delimiter!r} rows={rep.rows}")
        for label, items in (
            ("missing", rep.missing),
            ("extra", rep.extra),
            ("duplicated", rep.duplicated),
        ):
            if items:
                print(f"  {label}: {', '.join(items)}")
        for found, want in rep.renamed.items():
            print(f"  renamed: {found!r} -> {want!r}")
        if rep.reordered:
            print("  order differs from expected")
        if rep.ragged_rows:
            print(f"  ragged rows (1-based, incl. header): {rep.ragged_rows[:10]}")

    return 0 if rep.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
