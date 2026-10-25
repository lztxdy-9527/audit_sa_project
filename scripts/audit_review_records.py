"""Append-only follow-up review sidecars; separate from the frozen initial judgment."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVIEW_ROOT = ROOT / "data/audit_work_reviews"
VERSION = "audit-review-1.0"
STATUSES = ("PENDING", "NEEDS_EVIDENCE", "EVIDENCE_RECEIVED_PENDING_REVIEW",
            "SUPPORTED_EXPLANATION", "DIFFERENCE_PENDING", "UNABLE_TO_DETERMINE")
HUMAN_FIELDS = ("reviewer_id", "reviewed_at_raw", "procedures_performed", "evidence_refs",
                "explanation", "assessment", "reason")
KEYS = ("version", "materials_fingerprint", "issue_id", *HUMAN_FIELDS)
BOUNDARIES = {"initial_judgment_overwritten": False, "identity_authenticated": False,
              "audit_conclusion_formed": False, "real_approval": None,
              "next_step_allowed": False, "ai_enabled": False}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _read_json(raw):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("review JSON contains a duplicate key: " + key)
            obj[key] = value
        return obj
    def constant(value):
        raise ValueError("review JSON contains a nonfinite number: " + value)
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def validate_reviewed_at(value):
    if type(value) is not str:
        raise ValueError("reviewed_at_raw must be an original date/time string")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("reviewed_at_raw is not an exact ISO date")
        return
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})", value):
        raise ValueError("reviewed_at_raw must be a date or second-precision time with timezone")
    if value[-1] != "Z":
        hours, minutes = int(value[-5:-3]), int(value[-2:])
        if minutes >= 60 or hours > 14 or (hours == 14 and minutes != 0):
            raise ValueError("reviewed_at_raw timezone is not a valid offset within ±14:00")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    offset = parsed.utcoffset()
    if offset is None or abs(offset.total_seconds()) > 14 * 3600:
        raise ValueError("reviewed_at_raw timezone is outside ±14:00")


def review_template(materials_fingerprint, issue_id=None):
    return {"version": VERSION, "materials_fingerprint": materials_fingerprint,
            "issue_id": issue_id, **{key: None for key in HUMAN_FIELDS}}


def validate_review(submission, *, expected_materials_fingerprint, allowed_issue_ids):
    if (type(expected_materials_fingerprint) is not str
            or re.fullmatch(r"[0-9a-f]{64}", expected_materials_fingerprint) is None):
        raise ValueError("expected materials fingerprint must be lowercase SHA-256")
    if type(submission) is not dict or set(submission) != set(KEYS):
        raise ValueError("review must have exactly the declared metadata and human fields")
    if submission["version"] != VERSION:
        raise ValueError("review.version is unsupported")
    if submission["materials_fingerprint"] != expected_materials_fingerprint:
        raise ValueError("review materials_fingerprint does not bind current materials")
    if type(submission["issue_id"]) is not str or submission["issue_id"] not in allowed_issue_ids:
        raise ValueError("review issue_id is outside current issues")
    for key in ("reviewer_id", "explanation", "assessment", "reason"):
        if type(submission[key]) is not str or not submission[key].strip():
            raise ValueError(key + " must be supplied by the human as a nonempty original string")
    validate_reviewed_at(submission["reviewed_at_raw"])
    if submission["assessment"] not in STATUSES:
        raise ValueError("assessment is outside the follow-up status vocabulary")
    for key in ("procedures_performed", "evidence_refs"):
        values = submission[key]
        if type(values) is not list or any(type(value) is not str or not value.strip() for value in values):
            raise ValueError(key + " must be a human-supplied string array")
    if submission["assessment"] == "SUPPORTED_EXPLANATION" and (
            not submission["procedures_performed"] or not submission["evidence_refs"]):
        raise ValueError("SUPPORTED_EXPLANATION requires performed procedures and supporting evidence")
    return submission


def _path(raw):
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    for component in (*reversed(path.parents), path):
        if component.exists():
            info = component.lstat()
            if component.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ValueError("review path chain must not contain reparse points")
    target = path.resolve()
    if target == REVIEW_ROOT.resolve() or not target.is_relative_to(REVIEW_ROOT.resolve()):
        raise ValueError("review must use an independent leaf under data/audit_work_reviews")
    return target


def save_review(submission, record_dir, *, expected_materials_fingerprint, allowed_issue_ids):
    validate_review(submission, expected_materials_fingerprint=expected_materials_fingerprint,
                    allowed_issue_ids=allowed_issue_ids)
    target = _path(record_dir)
    if target.exists():
        raise FileExistsError("review leaf already exists; append using a new leaf")
    record_raw = json.dumps(submission, ensure_ascii=False, sort_keys=True, indent=2,
                            allow_nan=False).encode("utf-8") + b"\n"
    registration = {"registration_version": "audit-review-registration-1.0",
                    "registered_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "record_file_sha256": _digest(record_raw), "record_byte_size": len(record_raw),
                    "record_fingerprint": _digest(canonical(submission)), "boundaries": dict(BOUNDARIES),
                    "note": "技术登记时间与人类原文审阅时间分列；不是认证或原运行层初判。"}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir()
    with (target / "record.json").open("xb") as stream:
        stream.write(record_raw)
    with (target / "registration.json").open("xb") as stream:
        stream.write(json.dumps(registration, ensure_ascii=False, sort_keys=True,
                                indent=2).encode("utf-8") + b"\n")
    return inspect_review(target, expected_materials_fingerprint=expected_materials_fingerprint,
                          allowed_issue_ids=allowed_issue_ids)


def inspect_review(record_dir_or_record_json, *, expected_materials_fingerprint, allowed_issue_ids):
    target = _path(record_dir_or_record_json)
    if target.name == "record.json":
        target = target.parent
    if not target.is_dir() or {entry.name for entry in target.iterdir()} != {"record.json", "registration.json"}:
        raise ValueError("review leaf must contain exactly record.json and registration.json")
    for name in ("record.json", "registration.json"):
        item = target / name
        info = item.lstat()
        if (not item.is_file() or item.is_symlink()
                or getattr(info, "st_file_attributes", 0) & 0x400):
            raise ValueError("review files must be ordinary files, without reparse points")
    record_raw, registration_raw = ((target / name).read_bytes()
                                    for name in ("record.json", "registration.json"))
    record, registration = _read_json(record_raw), _read_json(registration_raw)
    validate_review(record, expected_materials_fingerprint=expected_materials_fingerprint,
                    allowed_issue_ids=allowed_issue_ids)
    if (type(registration) is not dict
            or registration.get("registration_version") != "audit-review-registration-1.0"
            or type(registration.get("record_byte_size")) is not int
            or registration.get("record_byte_size") != len(record_raw)
            or registration.get("record_file_sha256") != _digest(record_raw)
            or registration.get("record_fingerprint") != _digest(canonical(record))
            or canonical(registration.get("boundaries")) != canonical(BOUNDARIES)):
        raise ValueError("review registration and actual record identity differ")
    if (target / "record.json").read_bytes() != record_raw or (target / "registration.json").read_bytes() != registration_raw:
        raise ValueError("review bytes changed during read-only inspection")
    return {"status": "VERIFIED", "record": record, "registration": registration,
            "record_file_sha256": _digest(record_raw), "boundaries": dict(BOUNDARIES)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="独立审计跟进 sidecar；保存只接受人类原文")
    parser.add_argument("--materials-fingerprint", required=True)
    parser.add_argument("--issue-id", action="append", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--template-out")
    mode.add_argument("--submission")
    mode.add_argument("--inspect")
    parser.add_argument("--record-dir")
    args = parser.parse_args(argv)
    try:
        if args.template_out:
            target = Path(args.template_out)
            with target.open("xb") as stream:
                stream.write(json.dumps(review_template(args.materials_fingerprint, args.issue_id[0]),
                                         ensure_ascii=False, indent=2).encode("utf-8") + b"\n")
            result = {"status": "NULL_HUMAN_TEMPLATE", "path": str(target)}
        elif args.submission:
            if not args.record_dir:
                raise ValueError("--record-dir is required for append-only saving")
            result = save_review(_read_json(Path(args.submission).read_bytes()), args.record_dir,
                                 expected_materials_fingerprint=args.materials_fingerprint,
                                 allowed_issue_ids=args.issue_id)
        else:
            result = inspect_review(args.inspect, expected_materials_fingerprint=args.materials_fingerprint,
                                    allowed_issue_ids=args.issue_id)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, OSError, TypeError) as exc:
        print(json.dumps({"status": "BLOCKED", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
