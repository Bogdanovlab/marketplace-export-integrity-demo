#!/usr/bin/env python3
"""Validate a synthetic paginated export; Python 3.10+, standard library only."""
import argparse
from datetime import date, datetime, time, timezone
import json
from pathlib import Path
import sys


class InputError(ValueError):
    """The document does not follow the teaching schema."""


def utc_timestamp(value):
    if not isinstance(value, str):
        raise InputError("event_at must be an ISO 8601 timestamp with timezone")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InputError("event_at must be an ISO 8601 timestamp with timezone") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise InputError("event_at must include a timezone")
    return parsed.astimezone(timezone.utc)


def validate_export(document):
    """Return integrity findings. Schema failures raise InputError, not success."""
    if not isinstance(document, dict) or type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise InputError("schema_version must be integer 1")
    total = document.get("expected_total")
    if type(total) is not int or total < 0:
        raise InputError("expected_total must be a non-negative integer")
    snapshot = document.get("snapshot_id")
    if not isinstance(snapshot, str) or not snapshot.strip():
        raise InputError("snapshot_id must be a non-empty string")
    period = document.get("period")
    if not isinstance(period, dict):
        raise InputError("period must contain ISO dates start and end")
    try:
        dates = [date.fromisoformat(period[key]) for key in ("start", "end")]
        if any(period[key] != value.isoformat() for key, value in zip(("start", "end"), dates)):
            raise ValueError("Use YYYY-MM-DD")
        start, end = [datetime.combine(value, time.min, timezone.utc) for value in dates]
    except (ValueError, TypeError, KeyError) as exc:
        raise InputError("period must contain ISO dates start and end") from exc
    if start >= end:
        raise InputError("period.start must be before period.end")
    pages = document.get("pages")
    if not isinstance(pages, list) or not pages:
        raise InputError("pages must contain at least one terminal page, even for an empty export")

    errors, identifiers, cursors = [], set(), set()
    expected_cursor, rows = None, 0

    def finding(code, **details):
        errors.append({"code": code, **details})

    for number, page in enumerate(pages, start=1):
        if not isinstance(page, dict) or not all(key in page for key in ("cursor", "next_cursor", "snapshot_id", "items")):
            raise InputError("Each page requires cursor, next_cursor, snapshot_id and items")
        cursor, next_cursor = page["cursor"], page["next_cursor"]
        for value in (cursor, next_cursor):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise InputError("Cursors must be null or non-empty strings")
        if cursor != expected_cursor or (number > 1 and cursor is None):
            finding("cursor_chain", page=number)
        if cursor in cursors:
            finding("repeated_cursor", page=number)
        cursors.add(cursor)
        if next_cursor is not None and next_cursor in cursors:
            finding("cursor_cycle", page=number)
        if number < len(pages) and next_cursor is None:
            finding("premature_terminal", page=number)
        expected_cursor = next_cursor
        if page["snapshot_id"] != snapshot:
            finding("snapshot_changed", page=number)
        if not isinstance(page["items"], list):
            raise InputError("Page items must be an array")
        for item in page["items"]:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip():
                raise InputError("Each item requires a non-empty string id")
            rows += 1
            identifier = item["id"]
            if identifier in identifiers:
                finding("duplicate_id", page=number, id=identifier)
            identifiers.add(identifier)
            event_at = utc_timestamp(item.get("event_at"))
            if not start <= event_at < end:
                finding("out_of_period", page=number, id=identifier)
    if expected_cursor is not None:
        finding("unfinished_pagination")
    if rows != total:
        finding("row_count_mismatch", expected=total, actual=rows)
    if len(identifiers) != total:
        finding("unique_count_mismatch", expected=total, actual=len(identifiers))
    return {"ok": not errors, "pages": len(pages), "rows": rows,
            "unique_ids": len(identifiers), "expected_total": total, "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    args = parser.parse_args()
    try:
        result = validate_export(json.loads(args.export.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, json.JSONDecodeError, InputError) as exc:
        print(json.dumps({"ok": False, "input_error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
