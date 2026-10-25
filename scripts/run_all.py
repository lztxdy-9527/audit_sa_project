#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""六阶段一键机器核对：GL契约→当前批次演示→GL核对→索引→站点→底稿。

经济差异完整出页，默认退出1；--allow-differences仅将该情形改为退出0，
overall仍为COMPLETED_WITH_FINDINGS。技术失败、非法输入与输入漂移恒退出2。
R01—R04另列待核查；程序完成与机器勾稽一致均不表示财务或审计通过。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_ROOT = ROOT / "data/runtime_initial_judgment_recording_tests"
PY = sys.executable
UNPERFORMED = [
    "函证（银行/往来）", "监盘（存货）", "期后付款检查", "截止测试",
    "收入/成本截止与截止性分析", "关联方与舞弊专项程序",
]
BOUNDARIES = {
    "audit_conclusion": None, "real_approval": None, "batch_approved": False,
    "real_initial_judgment_saved": False, "development_checkpoint": "0008",
    "next_step_allowed": False, "ai_enabled": False, "identity_authenticated": False,
}
RUNTIME_BOUNDARIES = {
    "workflow_connected", "execution_allowed", "next_step_allowed", "ai_enabled",
    "identity_authenticated", "source_authenticity_proven", "audit_conclusion_formed",
    "final_judgment_recorded", "global_history_completeness_proven",
}
SNAPSHOT_FILES = {"expectations.json", "judgment_result.json", "manifest.json",
                  "materials.json", "prior_history.json", "submission.json"}
ENVELOPE_FILES = {"context.json", "receipt.json", "started.json"}
GL_CHECKS = {"journal_balance", "trial_balance", "ledger_to_voucher",
             "general_to_subsidiary", "ledger_to_report", "bank_reconcile", "attachments"}
GL_STATUSES = {"MATCHED", "DIFFERENCES", "INCOMPLETE", "INVALID"}
BANK_STATUSES = GL_STATUSES | {"RECONCILING_ITEMS", "REQUIRES_ADJUSTMENT"}
CONCLUSIONS = {"ALL_MATCHED", "DIFFERENCES_FOUND"}
RUN_ID_PATTERN = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
SHA_PATTERN = re.compile(r"\A[0-9a-f]{64}\Z")
STEPS = (
    ("gl_contract", "GL v1 契约校验"),
    ("demo", "当前批次运行层与账证账实核对"),
    ("gl_reconcile", "GL 六类及附件核对"),
    ("trace_index", "证据链索引（含 gl）"),
    ("site", "站点（含借贷核对页）"),
    ("workbook", "Excel 底稿（含借贷核对页）"),
)


class RunAllError(Exception):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def identity(path):
    raw = Path(path).read_bytes()
    return {"byte_size": len(raw), "file_sha256": hashlib.sha256(raw).hexdigest()}


def snapshots(paths):
    result = {}
    for path in paths:
        path = Path(path)
        if path.is_file():
            result[str(path)] = identity(path)
        elif path.is_dir():
            for item in sorted(path.rglob("*")):
                if item.is_file():
                    result[str(item)] = identity(item)
    return result


def resolve(value):
    path = Path(value)
    return (path if path.is_absolute() else ROOT / path).resolve()


def read_object(path):
    value = json.loads(Path(path).read_bytes())
    if type(value) is not dict:
        raise RunAllError("content", "必须是JSON对象：%s" % path)
    return value


def load_config(path):
    if not path.is_file():
        raise RunAllError("usage", "配置不存在：%s" % path)
    config = read_object(path)
    inputs = config.get("inputs")
    if type(inputs) is not dict:
        raise RunAllError("usage", "配置inputs必须是对象")
    for key in ("batch_dir", "task043_input_root", "gl_root"):
        if type(inputs.get(key)) is not str or not inputs[key]:
            raise RunAllError("usage", "配置缺少合法inputs.%s" % key)
    if config.get("review_notes") not in (None, ""):
        raise RunAllError("usage", "一键流程不执行review_notes审阅合并；"
                          "请先独立运行审阅合并并另行核验，不能将配置视作已执行。")
    if "open_browser" in config and type(config["open_browser"]) is not bool:
        raise RunAllError("usage", "open_browser必须为布尔值")
    return config


def default_run_id():
    return "run_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")


def require(condition, field):
    if not condition:
        raise RunAllError("content", "阶段产物不完整或状态非法：%s" % field)


def project_file(relative):
    require(type(relative) is str and bool(relative), "relative")
    path = Path(relative)
    require(not path.is_absolute() and ".." not in path.parts, "relative")
    path = (ROOT / path).resolve()
    require(path.is_relative_to(ROOT), "relative")
    return path


def check_descriptors(items, directory, names, *, project_relative=False):
    require(type(items) is list and len(items) == len(names), "file_descriptors")
    observed = set()
    for item in items:
        require(type(item) is dict, "file_descriptor")
        relative = item.get("relative")
        require(type(relative) is str, "file_descriptor.relative")
        path = project_file(relative) if project_relative else directory / relative
        require(path.parent == directory and path.name in names, "file_descriptor.relative")
        require(path.name not in observed, "file_descriptor.duplicate")
        observed.add(path.name)
        require(type(item.get("byte_size")) is int and item["byte_size"] >= 0
                and type(item.get("file_sha256")) is str
                and SHA_PATTERN.fullmatch(item["file_sha256"]), "file_descriptor.identity")
        require(identity(path) == {key: item[key] for key in ("byte_size", "file_sha256")},
                "file_descriptor.readback")
    require(observed == names, "file_descriptors.names")


def demo_outcome(demo_dir, batch_dir, returncode):
    """完整且来源一致的VERIFIED产物才能将rc=1解释为经济差异。"""
    summary = read_object(demo_dir / "demo_summary.json")
    record = summary.get("record")
    require(type(record) is dict and record.get("status") ==
            "RT_HUMAN_INITIAL_JUDGMENT_VERIFIED", "demo.record.status")
    for key in ("record_fingerprint", "manifest_file_sha256"):
        require(type(record.get(key)) is str and SHA_PATTERN.fullmatch(record[key]),
                "demo.record." + key)
    human_identity = record.get("identity")
    require(type(human_identity) is dict and all(type(human_identity.get(key)) is str
            and human_identity[key] for key in ("batch_id", "event_id", "request_id")),
            "demo.record.identity")
    boundaries = summary.get("boundaries")
    require(type(boundaries) is dict and set(boundaries) == RUNTIME_BOUNDARIES
            and all(value is False for value in boundaries.values())
            and summary.get("boundaries_all_false") is True, "demo.boundaries")
    require("real_approval" in summary and summary["real_approval"] is None
            and summary.get("next_step_allowed") is False
            and summary.get("ai_enabled") is False, "demo.business_boundaries")
    batch = summary.get("batch")
    require(type(batch) is dict and project_file(batch.get("source_batch_relative")) == batch_dir,
            "demo.batch.source_batch_relative")
    name = demo_dir.name
    record_dir = ROOT / "data/human_initial_judgment_records" / name / "bound/rec_0001"
    envelope_dir = ROOT / "data/runtime" / name / "normal.initial"
    require(project_file(record.get("record_relative")) == record_dir, "demo.record.record_relative")
    check_descriptors(record.get("six_files"), record_dir, SNAPSHOT_FILES)
    check_descriptors(record.get("three_envelopes"), envelope_dir, ENVELOPE_FILES,
                      project_relative=True)
    sources = summary.get("ledger_sources")
    require(type(sources) is dict, "demo.ledger_sources")
    for relative_key, identity_key, expected in (
        ("normalized_relative", "normalized_file", ROOT / "data/runtime" / name /
         "normal.load/normalized.json"),
        ("database_relative", "database_file", ROOT / "data/sqlite_tests" / name /
         "normal/runtime.sqlite3"),
    ):
        require(project_file(sources.get(relative_key)) == expected
                and sources.get(identity_key) == identity(expected),
                "demo.ledger_sources." + relative_key)
    four = summary.get("four_way")
    require(type(four) is dict and type(four.get("contract")) is dict
            and four["contract"].get("conclusion") == "INPUT_V1_ACCEPTED", "demo.four_way.contract")
    registry = read_object(demo_dir / "task043_input_check/input_registry.json")
    require(registry.get("conclusion") == "INPUT_V1_ACCEPTED", "demo.input_registry")
    conclusions = {}
    for key, report in (("account_voucher", "task044_match/voucher_match_report.json"),
                        ("account_reality", "task045_reconcile/bank_reconcile_report.json")):
        section = four.get(key)
        require(type(section) is dict and section.get("conclusion") in CONCLUSIONS,
                "demo.four_way." + key)
        conclusion = section["conclusion"]
        require(read_object(demo_dir / report).get("conclusion") == conclusion, "demo.report." + key)
        conclusions[key] = conclusion
    differences = any(value != "ALL_MATCHED" for value in conclusions.values())
    require(returncode == (1 if differences else 0), "demo.exit_code")
    counts = (summary.get("rules") or {}).get("counts")
    require(type(counts) is dict and all(type(counts.get(rule)) is int
            and counts[rule] >= 0 for rule in ("R01", "R02", "R03", "R04")), "demo.rules")
    clues = [{"rule_id": rule, "count": counts[rule], "status": "PENDING_HUMAN_REVIEW",
              "note": "待核查线索，不是舞弊、损失或审计结论。"}
             for rule in ("R01", "R02", "R03", "R04") if counts[rule]]
    return differences, conclusions, clues


def gl_outcome(report_path, returncode):
    report = read_object(report_path)
    checks = report.get("checks")
    require(type(report.get("checks_performed")) is int and report["checks_performed"] == 7
            and type(checks) is list and len(checks) == 7, "gl.checks_performed")
    statuses = {}
    for check in checks:
        require(type(check) is dict and check.get("id") in GL_CHECKS
                and check["id"] not in statuses, "gl.check.id")
        allowed = BANK_STATUSES if check["id"] == "bank_reconcile" else GL_STATUSES
        status = check.get("status")
        require(type(status) is str and status in allowed and status != "INVALID",
                "gl.check." + check["id"] + ".status")
        require(type(check.get("findings")) is list and type(check.get("summary")) is dict,
                "gl.check." + check["id"] + ".content")
        statuses[check["id"]] = status
    require(set(statuses) == GL_CHECKS, "gl.checks.complete")
    differences = any(status != "MATCHED" for status in statuses.values())
    overall = "DIFFERENCES_FOUND" if differences else "ALL_MATCHED"
    section = report.get("summary")
    require(type(section) is dict and section.get("overall") == overall
            and section.get("statuses") == statuses
            and section.get("six") == {key: value for key, value in statuses.items()
                                       if key != "attachments"}, "gl.summary")
    require(returncode == (1 if differences else 0), "gl.exit_code")
    return differences, statuses


def engagement_outcome(index_path):
    section = read_object(index_path).get("engagement")
    require(type(section) is dict, "engagement")
    status = (section.get("population") or {}).get("status")
    require(status in {"NOT_PROVIDED", "MATCHED_DECLARED_CONTROLS_ONLY", "DIFFERENCE"},
            "engagement.population.status")
    return status == "DIFFERENCE", {"population_controls": status}


def rebase_gl_alias_links(text):
    """A root page copied into gl/ needs its relative links shifted one level."""
    from urllib.parse import urlsplit
    def replace(match):
        quote, href = match.group(1), match.group(2)
        value = urlsplit(href)
        if href and not value.scheme and not href.startswith(('/', '#')):
            href = '../' + href
        return 'href=' + quote + href + quote
    return re.sub(r'\bhref\s*=\s*([\"\'])(.*?)\1', replace, text)


def publish(step_dirs, out_dir, overall, financial_status, open_clues):
    site = step_dirs["site"]
    workbook = step_dirs["workbook"] / "证据链底稿.xlsx"
    require((site / "index.html").is_file() and workbook.is_file(), "publish.required_files")
    for path in sorted(site.glob("*.html")):
        if path.name != "index.html":
            shutil.copy2(path, out_dir / path.name)
    if (site / "review-template.json").is_file():
        shutil.copy2(site / "review-template.json", out_dir / "review-template.json")
    gl_dir = out_dir / "gl"
    gl_dir.mkdir()
    for path in sorted(site.glob("gl-*.html")):
        (gl_dir / path.name).write_text(rebase_gl_alias_links(path.read_text(encoding="utf-8")), encoding="utf-8")
    for name in ("gl_reconcile_report.json", "gl_reconcile_report.md"):
        source = step_dirs["gl_reconcile"] / name
        require(source.is_file(), "publish." + name)
        shutil.copy2(source, gl_dir / name)
    (out_dir / "excel").mkdir()
    shutil.copy2(workbook, out_dir / "excel" / workbook.name)
    followup = (' · <a href="audit-followup.html">审计跟进清单</a>'
                if (out_dir / "audit-followup.html").is_file() else "")
    banner = ('<section style="margin:16px;padding:16px;border:3px solid #b45309;'
              'background:#fff7ed;color:#431407" aria-label="本次运行状态">'
              '<strong>程序完成：%s；机器勾稽：%s。</strong>'
              '<p>待人类核查的规则线索：%d条。程序完成、允许差异运行、机器勾稽一致，'
              '均不表示财务通过或审计通过；审计结论未形成。</p>'
              '<a href="run_summary.json">本次运行状态与完整日志索引</a>%s</section>'
              % (html.escape(overall), html.escape(financial_status),
                 sum(item["count"] for item in open_clues), followup))
    source_html = (site / "index.html").read_text(encoding="utf-8")
    rendered, count = re.subn(r"(<body\b[^>]*>)", lambda match: match.group(1) + banner,
                             source_html, count=1, flags=re.IGNORECASE)
    require(count == 1, "publish.index_body")
    from audit_ui_zh import localize_html
    (out_dir / "index.html").write_text(localize_html(rendered), encoding="utf-8")
    return {"index": "index.html", "gl": "gl/", "excel": "excel/" + workbook.name,
            "logs": "logs/", "run_summary": "run_summary.json",
            "audit_followup": "audit-followup.html" if followup else None}


def main(argv=None):
    parser = argparse.ArgumentParser(description="一键机器核对与证据出页（不是审计结论）")
    parser.add_argument("--config", default=str(ROOT / "config/run_all.json"))
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--check-only", action="store_true", help="只核对输入结构与登记身份，不运行任何业务阶段或创建运行目录")
    parser.add_argument("--out-root", default=None)
    parser.add_argument("--open", dest="open_browser", action="store_true", default=None)
    parser.add_argument("--no-open", dest="open_browser", action="store_false")
    parser.add_argument("--allow-differences", action="store_true", default=False,
                        help="经济差异仍出页并标记COMPLETED_WITH_FINDINGS，退出码由1改0；"
                             "非法输入、技术失败与输入漂移始终退出2")
    args = parser.parse_args(argv)
    try:
        config_path = resolve(args.config)
        config = load_config(config_path)
        if args.check_only:
            from audit_run_tools import preflight
            print(json.dumps(preflight(config_path), ensure_ascii=False))
            return 0
        inputs = config["inputs"]
        batch_dir = resolve(inputs["batch_dir"])
        task043 = resolve(inputs["task043_input_root"])
        gl_root = resolve(inputs["gl_root"])
        supplementary_root = resolve(inputs["supplementary_root"]) if inputs.get("supplementary_root") else None
        if supplementary_root and not supplementary_root.is_dir():
            raise RunAllError("usage", "补充资料目录不存在")
        if "export_portable" in config and type(config["export_portable"]) is not bool:
            raise RunAllError("usage", "export_portable必须为布尔值")
        out_root = resolve(args.out_root or config.get("output_root") or "outputs")
        run_id = args.run_id or default_run_id()
        require(type(run_id) is str and RUN_ID_PATTERN.fullmatch(run_id), "run_id")
        open_browser = config.get("open_browser", True) if args.open_browser is None \
            else args.open_browser
        for label, path in (("batch_dir", batch_dir), ("task043_input_root", task043),
                            ("gl_root", gl_root)):
            if not path.is_dir():
                raise RunAllError("usage", "配置输入目录不存在：%s（%s）" % (label, path))
        require((batch_dir / "batch_manifest.json").is_file(), "batch_manifest")
        out_dir = out_root / run_id
        if out_dir.exists():
            raise RunAllError("usage", "输出目录已存在，拒绝覆盖：%s" % out_dir)
        step_dirs = {
            "demo": TEST_ROOT / ("task059_demo_" + run_id),
            "gl_reconcile": TEST_ROOT / ("task056r1_runall_" + run_id),
            "trace_index": TEST_ROOT / ("task057_index_runall_" + run_id),
            "site": TEST_ROOT / ("task057_site_runall_" + run_id),
            "workbook": TEST_ROOT / ("task057_workbook_runall_" + run_id),
        }
        for path in step_dirs.values():
            if path.exists():
                raise RunAllError("usage", "中间目录已存在，拒绝覆盖：%s" % path)
        guard_paths = (batch_dir, task043, gl_root, config_path) + ((supplementary_root,) if supplementary_root else ())
        for protected in (batch_dir, task043, gl_root) + ((supplementary_root,) if supplementary_root else ()):
            require(not out_dir.is_relative_to(protected), "output_inside_input")
        before = snapshots(guard_paths)
        logs_dir = out_dir / "logs"
        logs_dir.mkdir(parents=True)
        commands = {
            "gl_contract": [PY, "-B", str(ROOT / "scripts/gl_input_contract_v1.py"),
                            "--gl-root", str(gl_root), "--batch", str(batch_dir / "batch_manifest.json")],
            "demo": [PY, "-B", str(ROOT / "scripts/run_runtime_demo.py"),
                     "--out-dir", str(step_dirs["demo"]), "--evidence-input", str(task043),
                     "--batch-dir", str(batch_dir)],
            "gl_reconcile": [PY, "-B", str(ROOT / "scripts/reconcile_gl_v1.py"),
                             "--gl-root", str(gl_root), "--out-dir", str(step_dirs["gl_reconcile"])],
            "trace_index": [PY, "-B", str(ROOT / "scripts/build_trace_index.py"),
                            "--run-root", str(step_dirs["demo"]), "--batch-dir", str(batch_dir),
                            "--out-dir", str(step_dirs["trace_index"]), "--gl-root", str(gl_root),
                            "--gl-report", str(step_dirs["gl_reconcile"] / "gl_reconcile_report.json")],
            "site": [PY, "-B", str(ROOT / "scripts/build_drilldown_site.py"),
                     "--index", str(step_dirs["trace_index"] / "trace_index.json"),
                     "--out-dir", str(step_dirs["site"])],
            "workbook": [PY, "-B", str(ROOT / "scripts/build_excel_workbook.py"),
                         "--index", str(step_dirs["trace_index"] / "trace_index.json"),
                         "--out-dir", str(step_dirs["workbook"])],
        }
        if supplementary_root:
            commands["trace_index"] += ["--supplementary-root", str(supplementary_root)]
        steps, economic_findings, open_clues, tolerated_steps = [], [], [], []
        failed_step = None
        for index, (step_id, title) in enumerate(STEPS, start=1):
            stdout_path = logs_dir / ("%02d_%s_stdout.txt" % (index, step_id))
            stderr_path = logs_dir / ("%02d_%s_stderr.txt" % (index, step_id))
            step = {"id": step_id, "name": title, "command": commands[step_id],
                    "stdout": str(stdout_path.relative_to(out_dir)),
                    "stderr": str(stderr_path.relative_to(out_dir)), "tolerated": False,
                    "error_field": None, "exit_code": None}
            steps.append(step)
            try:
                with stdout_path.open("xb") as out, stderr_path.open("xb") as err:
                    completed = subprocess.run(commands[step_id], cwd=ROOT, stdout=out, stderr=err)
                step["exit_code"] = completed.returncode
                difference, details = False, None
                if step_id == "demo":
                    difference, details, open_clues = demo_outcome(step_dirs["demo"], batch_dir,
                                                                  completed.returncode)
                elif step_id == "gl_reconcile":
                    difference, details = gl_outcome(step_dirs["gl_reconcile"] /
                                                    "gl_reconcile_report.json", completed.returncode)
                else:
                    require(completed.returncode == 0, step_id + ".exit_code")
                    require(read_object(stdout_path).get("status") == "PASS", step_id + ".status")
                    if step_id == "trace_index":
                        difference, details = engagement_outcome(step_dirs["trace_index"] / "trace_index.json")
                if difference:
                    economic_findings.append({"stage": step_id, "statuses": details})
                    step["economic_findings"] = details
                    step["tolerated"] = args.allow_differences
                    if args.allow_differences:
                        tolerated_steps.append(step_id)
                step["program_status"] = "COMPLETED"
            except Exception as exc:
                failed_step = step_id
                step.update(program_status="FAILED", error_field=getattr(exc, "kind", "technical"),
                            exception_type=type(exc).__name__, error=str(exc))
            try:
                guard_ok = snapshots(guard_paths) == before
            except Exception as exc:
                guard_ok = False
                step["guard_error"] = str(exc)
            if not guard_ok:
                failed_step = "read_only_guard"
                step.update(program_status="FAILED", error_field="input_or_config_drift")
            if failed_step:
                break
        overall = "FAILED" if failed_step else (
            "COMPLETED_WITH_FINDINGS" if economic_findings else "COMPLETED")
        financial_status = "NOT_COMPLETED" if failed_step else (
            "FINDINGS_REMAIN" if economic_findings else "NO_RECONCILIATION_DIFFERENCES")
        outputs = None
        if not failed_step:
            try:
                outputs = publish(step_dirs, out_dir, overall, financial_status, open_clues)
            except Exception as exc:
                failed_step, overall, financial_status = "publish", "FAILED", "NOT_COMPLETED"
                steps.append({"id": "publish", "program_status": "FAILED", "error": str(exc),
                              "exception_type": type(exc).__name__, "exit_code": 2})
        read_only_ok = snapshots(guard_paths) == before
        if not read_only_ok:
            failed_step, overall, financial_status = "read_only_guard", "FAILED", "NOT_COMPLETED"
        exit_code = 2 if failed_step else (1 if economic_findings and not args.allow_differences else 0)
        summary = {
            "run_id": run_id, "overall": overall,
            "program_status": "FAILED" if failed_step else "COMPLETED",
            "financial_status": financial_status, "exit_code": exit_code, "audit_conclusion": None,
            "failed_step": failed_step, "allow_differences": args.allow_differences,
            "tolerated_steps": tolerated_steps, "differences_tolerated": bool(tolerated_steps),
            "economic_findings": economic_findings, "open_machine_clues": open_clues,
            "steps": steps, "outputs": outputs, "unperformed": UNPERFORMED,
            "read_only_ok": read_only_ok, "config": str(config_path),
            "inputs": {"batch_dir": str(batch_dir), "task043_input_root": str(task043),
                       "gl_root": str(gl_root), "review_notes": None,
                       "supplementary_root": str(supplementary_root) if supplementary_root else None},
            "input_snapshot_before": before, "input_snapshot_after": snapshots(guard_paths),
            "boundaries": BOUNDARIES,
            "note": "程序完成仅表示已执行的机器核对与出页完成，不能解释为财务通过或审计通过。"
                    "经济差异完整保留；允许差异仅改变退出码，不改变差异状态。"
                    "R01—R04仍为待人类核查线索，审计结论未形成。",
        }
        if not failed_step and config.get("export_portable", False):
            summary["outputs"]["portable_zip"] = "portable_demo.zip"
            summary["outputs"]["portable_directory"] = "portable_demo/"
        raw = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
        with (out_dir / "run_summary.json").open("xb") as handle:
            handle.write(raw)
        require((out_dir / "run_summary.json").read_bytes() == raw, "run_summary.readback")
        if snapshots(guard_paths) != before:
            summary.update(overall="FAILED", program_status="FAILED", financial_status="NOT_COMPLETED",
                           failed_step="read_only_guard", read_only_ok=False, exit_code=2)
            summary["input_snapshot_after"] = snapshots(guard_paths)
            (out_dir / "run_summary.json").write_bytes(json.dumps(summary, ensure_ascii=False,
                indent=2, sort_keys=True).encode("utf-8") + b"\n")
            exit_code = 2
        if summary["program_status"] == "COMPLETED":
            try:
                from audit_run_tools import portable_export, update_latest
                if config.get("export_portable", False):
                    portable_export(out_dir, out_dir / "portable_demo")
                if snapshots(guard_paths) != before:
                    raise RunAllError("content", "导出后输入漂移")
                update_latest(out_dir, summary)
            except Exception as exc:
                summary.update(overall="FAILED", program_status="FAILED", financial_status="NOT_COMPLETED",
                               failed_step="delivery", exit_code=2,
                               delivery_error={"type": type(exc).__name__, "message": str(exc)})
                (out_dir / "run_summary.json").write_bytes(json.dumps(summary, ensure_ascii=False,
                    indent=2, sort_keys=True).encode("utf-8") + b"\n")
                exit_code = 2
        print(json.dumps({"status": summary["overall"], "program_status": summary["program_status"],
                          "financial_status": summary["financial_status"], "exit_code": exit_code,
                          "audit_conclusion": None, "run_id": run_id, "outputs": str(out_dir),
                          "failed_step": summary["failed_step"],
                          "differences_tolerated": summary["differences_tolerated"]}, ensure_ascii=False))
        if outputs and exit_code in (0, 1) and open_browser:
            try:
                os.startfile(str(out_dir / "index.html"))
            except (AttributeError, OSError):
                pass
        return exit_code
    except Exception as exc:
        print(json.dumps({"status": "FAILED", "program_status": "FAILED",
                          "financial_status": "NOT_COMPLETED", "exit_code": 2,
                          "audit_conclusion": None, "kind": getattr(exc, "kind", "technical"),
                          "error": str(exc), "exception_type": type(exc).__name__}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

