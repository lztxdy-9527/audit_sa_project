"""TASK061: configuration, structure preflight, presentation rebuild and portable demo.

These helpers never approve a batch or run business algorithms. Material changes
require a new calculation; a review-only rebuild preserves the original calculation.
"""
import argparse
import datetime
import hashlib
import html
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from audit_supplementary_inputs import captured, load_supplementary, strict_json

ROOT = Path(__file__).resolve().parents[1]
STAGES = ROOT / "data/runtime_initial_judgment_recording_tests"


def identity(path):
    raw = Path(path).read_bytes()
    return {"byte_size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def write_json(path, value):
    raw = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n"
    with Path(path).open("xb") as handle:
        handle.write(raw)
    if Path(path).read_bytes() != raw:
        raise ValueError("写后读回不一致：" + str(path))


def path_in_project(raw):
    path = Path(raw)
    path = path if path.is_absolute() else ROOT / path
    if not path.resolve().is_relative_to(ROOT):
        raise ValueError("路径越出项目：" + str(path))
    # Preserve the raw chain until reparse checking has completed.
    for part in (*reversed(path.absolute().parents), path.absolute()):
        if part.exists():
            info = part.lstat()
            if part.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ValueError("路径链不得包含重解析点：" + str(part))
    return path.resolve()


def preflight(config_path):
    config, config_id = captured(path_in_project(config_path))
    inputs = config.get("inputs") if type(config) is dict else None
    if type(inputs) is not dict:
        raise ValueError("配置inputs必须是对象")
    paths, files = {}, []
    for key in ("batch_dir", "task043_input_root", "gl_root"):
        if type(inputs.get(key)) is not str or not inputs[key]:
            raise ValueError("配置缺少inputs." + key)
        paths[key] = path_in_project(inputs[key])
        if not paths[key].is_dir():
            raise ValueError("配置输入目录不存在：" + key)
    batch, batch_id = captured(paths["batch_dir"] / "batch_manifest.json")
    if batch.get("mode") != "DEVELOPMENT_ONLY" or batch.get("batch_status") != "DEV_GATE1_PACKET_READY":
        raise ValueError("只接受已接收的开发态合成批次")
    workbook = paths["batch_dir"] / "source/input.xlsx"
    workbook_id = identity(workbook)
    if workbook_id["sha256"] != (batch.get("hashes") or {}).get("snapshot_after_check"):
        raise ValueError("工作簿身份与接收清单不一致")
    for parent_key, manifest_name, required_version in (
        ("task043_input_root", "input_manifest.json", None),
        ("gl_root", "gl_manifest.json", "gl-1.0"),
    ):
        manifest, mid = captured(paths[parent_key] / manifest_name)
        if required_version and manifest.get("version") != required_version:
            raise ValueError("GL清单版本不支持")
        entries = manifest.get("files")
        if parent_key == "task043_input_root":
            if manifest.get("batch_id") != batch.get("batch_id") or type(entries) is not list:
                raise ValueError("证据清单批次/结构不一致")
            if any(type(e) is not dict for e in entries):
                raise ValueError("证据清单条目须为对象")
            entries = [(e.get("relative"), e) for e in entries]
        else:
            if type(entries) is not dict or (manifest.get("batch") or {}).get("batch_manifest_sha256") != batch_id["sha256"]:
                raise ValueError("GL清单批次身份/结构不一致")
            entries = list(entries.items())
        if not entries:
            raise ValueError("输入文件清单为空")
        seen = set()
        for name, descriptor in entries:
            if type(name) is not str or not name or name in seen or Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("清单文件路径重复或非法")
            seen.add(name)
            document, did = captured(paths[parent_key] / name)
            if type(document) not in (dict, list):
                raise ValueError("结构化输入顶层须为对象或数组")
            if type(descriptor.get("byte_size")) is not int or descriptor["byte_size"] != did["byte_size"] or descriptor.get("sha256") != did["sha256"]:
                raise ValueError("清单文件身份不符：" + name)
            files.append(did)
        files.append(mid)
    supplemental = load_supplementary(path_in_project(inputs["supplementary_root"]) if inputs.get("supplementary_root") else None,
                                      paths["batch_dir"] / "batch_manifest.json")
    return {"status": "STRUCTURE_CHECKED", "scope": "STRUCTURE_AND_DECLARED_IDENTITIES_ONLY",
            "config": config_id, "batch": batch_id, "workbook": workbook_id,
            "files": files, "supplementary": supplemental.get("source_refs", {}),
            "business_algorithms_executed": 0, "real_approval": None, "ai_enabled": False,
            "not_verified": ["业务勾稽", "本轮SQLite依赖的证据契约", "总体完整性与来源真实性", "人类判断"],
            "note": "结构预检不能替代正式六阶段运行，不能称为业务通过。"}


def configure(batch_dir, evidence_input, gl_root, out, supplementary_root=None):
    output = path_in_project(out)
    if output.exists():
        raise ValueError("配置已存在，拒绝覆盖")
    paths = {"batch_dir": batch_dir, "task043_input_root": evidence_input, "gl_root": gl_root}
    if supplementary_root:
        paths["supplementary_root"] = supplementary_root
    config = {"inputs": {k: path_in_project(v).relative_to(ROOT).as_posix() for k, v in paths.items()},
              "output_root": "outputs", "open_browser": True, "review_notes": None,
              "export_portable": True}
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, config)
    return {"status": "CONFIG_WRITTEN", "config": str(output), "business_algorithms_executed": 0}


def update_latest(out_dir, summary):
    out_dir = path_in_project(out_dir)
    parent, marker = out_dir.parent, "audit-managed-latest-v1"
    target = parent / "latest.html"
    if target.exists() and marker not in target.read_text(encoding="utf-8"):
        raise ValueError("latest.html已存在且不属于本工具，拒绝覆盖")
    link = out_dir.name + "/index.html"
    raw = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>最近完成的审计辅助报告</title>'
           '<!--%s--><body><h1>最近完成的合成报告</h1><p>程序：%s；机器勾稽：%s。</p>'
           '<p>有差异的完整报告也会出现在这里；不是财务通过或审计结论。</p>'
           '<p><a href="%s">打开报告：%s</a></p></body></html>' %
           (marker, html.escape(summary["overall"]), html.escape(summary["financial_status"]),
            html.escape(link, quote=True), "最近生成的中文报告")).encode()
    from audit_ui_zh import localize_html
    raw = localize_html(raw)
    target.write_bytes(raw)
    if target.read_bytes() != raw:
        raise ValueError("latest入口写后不一致")
    return str(target)


def trace_path(summary):
    step = next(s for s in summary["steps"] if s["id"] == "trace_index")
    cmd = step["command"]
    return path_in_project(cmd[cmd.index("--out-dir") + 1]) / "trace_index.json"


def portable_export(run_dir, destination):
    run_dir, destination = path_in_project(run_dir), path_in_project(destination)
    if destination.exists() or destination.with_suffix(".zip").exists():
        raise ValueError("便携包目标已存在，拒绝覆盖")
    summary, summary_identity = captured(run_dir / "run_summary.json")
    if summary.get("program_status") != "COMPLETED" or summary.get("audit_conclusion") is not None:
        raise ValueError("只导出完整合成报告")
    index, index_identity = captured(trace_path(summary))
    if summary.get("boundaries", {}).get("real_approval") is not None or summary.get("boundaries", {}).get("ai_enabled") is not False:
        raise ValueError("报告边界不支持演示导出")
    batch_dir = path_in_project(summary["inputs"]["batch_dir"])
    batch, _ = captured(batch_dir / "batch_manifest.json")
    if batch.get("mode") != "DEVELOPMENT_ONLY":
        raise ValueError("只导出声明的开发态合成资料")
    destination.mkdir(parents=True)
    sources = set()
    expected_sources = {}
    def expect(path, descriptor):
        path = path_in_project(path)
        expected_sources[path] = {"byte_size": descriptor["byte_size"], "sha256": descriptor["sha256"]}
    for entry in index["engagement"]["materials_binding"]["runtime_materials"]:
        if Path(entry["document"]).name == "batch_manifest.json":
            sources.add(path_in_project(entry["document"]))
            expect(entry["document"], entry)
    supp_manifest = index["engagement"].get("supplementary_manifest_identity")
    if supp_manifest:
        sources.add(path_in_project(supp_manifest["document"]))
        expect(supp_manifest["document"], supp_manifest)
    workbook = path_in_project(index["meta"]["source_identity"]["relative"])
    sources.add(workbook)
    expect(workbook, index["meta"]["source_identity"])
    gl_manifest = index.get("gl", {}).get("source", {}).get("manifest")
    if gl_manifest:
        sources.add(path_in_project(gl_manifest["relative"]))
        expect(gl_manifest["relative"], gl_manifest)
    for item in index.get("gl", {}).get("source", {}).get("files", []):
        sources.add(path_in_project(item["relative"]))
        expect(item["relative"], item)
    evidence_root = path_in_project(summary["inputs"]["task043_input_root"])
    im, evidence_manifest_identity = captured(evidence_root / "input_manifest.json")
    bound_manifest = index["engagement"]["materials_binding"]["voucher_input_manifest"]
    if {k: evidence_manifest_identity[k] for k in ("byte_size", "sha256")} != {k: bound_manifest[k] for k in ("byte_size", "sha256")}:
        raise ValueError("证据清单在原计算后变化")
    expect(evidence_root / "input_manifest.json", bound_manifest)
    sources.add(evidence_root / "input_manifest.json")
    for item in im["files"]:
        sources.add(path_in_project(evidence_root / item["relative"]))
        expect(evidence_root / item["relative"], item)
    for item in index.get("engagement", {}).get("supplementary_sources", {}).values():
        # The authorization fixture is test provenance, not audit evidence for HR.
        if Path(item["document"]).name != "authorized_review_fixture.json":
            sources.add(path_in_project(item["document"]))
            expect(item["document"], item)
    copied_sources = []
    for source in sorted(sources):
        target = destination / "sources" / source.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = source.read_bytes()
        if {"byte_size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()} != expected_sources[source]:
            raise ValueError("原计算材料在导出时身份变化：" + str(source))
        with target.open("xb") as f:
            f.write(raw)
        copied_sources.append({"relative": target.relative_to(destination).as_posix(), "byte_size": len(raw),
                               "sha256": hashlib.sha256(raw).hexdigest()})
    for source in sorted(run_dir.glob("*.html")):
        shutil.copyfile(source, destination / source.name)
    for name in ("review-template.json",):
        if (run_dir / name).is_file():
            shutil.copyfile(run_dir / name, destination / name)
    (destination / "gl").mkdir()
    for name in ("gl_reconcile_report.json", "gl_reconcile_report.md"):
        shutil.copyfile(run_dir / "gl" / name, destination / "gl" / name)
    sanitized = {k: summary.get(k) for k in ("run_id", "overall", "program_status", "financial_status",
                                           "exit_code", "audit_conclusion", "open_machine_clues", "boundaries")}
    sanitized["note"] = "便携演示摘录；原日志与本机绝对路径未打包。不是原始计算记录或审计意见。"
    write_json(destination / "run_summary.json", sanitized)
    from openpyxl import load_workbook
    original_excel = run_dir / "excel/证据链底稿.xlsx"
    book = load_workbook(original_excel)
    omitted_links = []
    for sheet in book:
        for row in sheet:
            for cell in row:
                if not cell.hyperlink or not cell.hyperlink.target or cell.hyperlink.target.startswith("#"):
                    continue
                target = cell.hyperlink.target.replace("\\", "/")
                if target == workbook.as_posix():
                    cell.hyperlink = "../sources/" + workbook.relative_to(ROOT).as_posix()
                else:
                    omitted_links.append({"sheet": sheet.title, "cell": cell.coordinate,
                                          "reason": "此外部链接不在便携包材料范围内，未复制或推断目标"})
                    cell.hyperlink = None
    (destination / "excel").mkdir()
    book.save(destination / "excel/证据链底稿.xlsx")
    book.close()
    (destination / "README.txt").write_text("合成审计辅助演示包。先解压，再打开index.html；Excel原表链接已改为包内相对路径。\n"
        "没有真实审计批准或审计结论；材料索引匹配不证明原件真实性。\n"
        "期末反查/拟调整/执行复核均按页面明确状态展示；空模板和演示记录不是实际签字。\n", encoding="utf-8")
    files = []
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            files.append({"relative": path.relative_to(destination).as_posix(), **identity(path)})
    manifest = {"version": "portable-audit-demo-1.0", "source_run_summary": summary_identity,
                "source_trace_index": index_identity, "source_workbook": identity(workbook),
                "source_excel": identity(original_excel), "excel_is_presentation_derivative": True,
                "files": files, "copied_sources": copied_sources, "omitted_external_links": omitted_links,
                "audit_conclusion": None, "real_approval": None, "ai_enabled": False}
    write_json(destination / "portable_manifest.json", manifest)
    verify_portable(destination)
    zip_path = destination.with_suffix(".zip")
    with zipfile.ZipFile(zip_path, "x", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(destination.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(destination).as_posix())
    return {"status": "PORTABLE_EXPORTED", "directory": str(destination), "zip": str(zip_path),
            "files": len(files), "zip_identity": identity(zip_path), "business_algorithms_executed": 0}


def verify_portable(directory):
    directory = path_in_project(directory)
    manifest, _ = captured(directory / "portable_manifest.json")
    if manifest.get("version") != "portable-audit-demo-1.0":
        raise ValueError("便携清单版本不支持")
    names = set()
    for item in manifest["files"]:
        name = item["relative"]
        if type(name) is not str or Path(name).is_absolute() or ".." in Path(name).parts or name in names:
            raise ValueError("便携清单路径非法或重复")
        names.add(name)
        if identity(directory / name) != {k: item[k] for k in ("byte_size", "sha256")}:
            raise ValueError("便携文件身份不符：" + name)
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file()}
    if actual != names | {"portable_manifest.json"}:
        raise ValueError("便携包存在未登记文件")
    return {"status": "PORTABLE_VERIFIED", "files": len(names), "business_algorithms_executed": 0}


def rebuild_review(run_dir, review_record, out_dir):
    """Rebuild derived reports from an existing calculation. No gate/SQL/run API."""
    import run_all
    run_dir, out_dir = path_in_project(run_dir), path_in_project(out_dir)
    summary, old_identity = captured(run_dir / "run_summary.json")
    if summary.get("program_status") != "COMPLETED" or out_dir.exists():
        raise ValueError("来源须已完成，目标须全新")
    source_index = trace_path(summary)
    index, _ = captured(source_index)
    protected = {run_dir / "run_summary.json", source_index}
    material = index["engagement"]["materials_binding"]
    for entry in material["runtime_materials"] + material["engine_files"] + [material["voucher_input_manifest"], material["voucher_report"], material["bank_report"]]:
        protected.add(path_in_project(entry["document"]))
    gl_source = index["gl"]["source"]
    for entry in gl_source["files"] + [gl_source["manifest"], gl_source["report"]]:
        protected.add(path_in_project(entry["relative"]))
    for entry in index["engagement"]["supplementary_sources"].values():
        protected.add(path_in_project(entry["document"]))
    review_path = path_in_project(review_record)
    review_dir = review_path.parent if review_path.name == "record.json" else review_path
    protected.update(review_dir / n for n in ("record.json", "registration.json"))
    before = {p.relative_to(ROOT).as_posix(): identity(p) for p in sorted(protected)}
    old = next(s for s in summary["steps"] if s["id"] == "trace_index")["command"]
    suffix = "task061_review_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    paths = {"trace_index": STAGES / ("task057_index_" + suffix),
             "site": STAGES / ("task057_site_" + suffix), "workbook": STAGES / ("task057_workbook_" + suffix)}
    paths["gl_reconcile"] = path_in_project(index["gl"]["source"]["report"]["relative"]).parent
    command = list(old)
    command[command.index("--out-dir") + 1] = str(paths["trace_index"])
    command += ["--review-record", str(path_in_project(review_record))]
    commands = {"trace_index": command,
                "site": [sys.executable, "-B", str(ROOT / "scripts/build_drilldown_site.py"), "--index", str(paths["trace_index"] / "trace_index.json"), "--out-dir", str(paths["site"])],
                "workbook": [sys.executable, "-B", str(ROOT / "scripts/build_excel_workbook.py"), "--index", str(paths["trace_index"] / "trace_index.json"), "--out-dir", str(paths["workbook"])]}
    out_dir.mkdir(parents=True)
    logs = out_dir / "logs"; logs.mkdir()
    steps = []
    for key in ("trace_index", "site", "workbook"):
        completed = subprocess.run(commands[key], cwd=ROOT, capture_output=True)
        (logs / (key + ".stdout.txt")).write_bytes(completed.stdout)
        (logs / (key + ".stderr.txt")).write_bytes(completed.stderr)
        steps.append({"id": key, "command": commands[key], "exit_code": completed.returncode})
        if completed.returncode:
            write_json(out_dir / "rebuild_failure.json", {"status": "FAILED", "steps": steps,
                       "business_algorithms_executed": 0})
            raise ValueError("只读派生报告失败：" + key)
    outputs = run_all.publish(paths, out_dir, summary["overall"], summary["financial_status"], summary["open_machine_clues"])
    updated = dict(summary)
    updated.update(run_id=out_dir.name, steps=steps, outputs=outputs,
                   calculation_source={"run_dir": run_dir.relative_to(ROOT).as_posix(), "run_summary": old_identity},
                   business_algorithms_reexecuted=0, review_record=path_in_project(review_record).relative_to(ROOT).as_posix())
    after = {p.relative_to(ROOT).as_posix(): identity(p) for p in sorted(protected)}
    updated["presentation_rebuild_sources_before"] = before
    updated["presentation_rebuild_sources_after"] = after
    updated["presentation_rebuild_read_only_ok"] = before == after
    if before != after:
        write_json(out_dir / "rebuild_failure.json", {"status": "SOURCE_DRIFT", "before": before, "after": after})
        raise ValueError("只读重建期间材料变化")
    write_json(out_dir / "run_summary.json", updated)
    update_latest(out_dir, updated)
    return {"status": "REVIEW_REPORT_REBUILT", "output": str(out_dir), "business_algorithms_executed": 0,
            "financial_status": updated["financial_status"], "audit_conclusion": None}


def rebuild_presentation(run_dir, out_dir):
    """Re-present an already completed calculation; no trace/GL/SQL/gate rerun."""
    import run_all
    run_dir, out_dir = path_in_project(run_dir), path_in_project(out_dir)
    summary, original_summary = captured(run_dir / "run_summary.json")
    if summary.get("program_status") != "COMPLETED" or out_dir.exists():
        raise ValueError("来源须已完整生成，中文呈现目录须为全新目录")
    index_file = trace_path(summary)
    index, original_index = captured(index_file)
    original_workbook = run_dir / "excel/证据链底稿.xlsx"
    protected = {p for p in run_dir.rglob("*") if p.is_file()} | {index_file}
    material = index["engagement"]["materials_binding"]
    for entry in material["runtime_materials"] + material["engine_files"] + [material["voucher_input_manifest"], material["voucher_report"], material["bank_report"]]:
        protected.add(path_in_project(entry["document"]))
    gl_source = index["gl"]["source"]
    for entry in gl_source["files"] + [gl_source["manifest"], gl_source["report"]]:
        protected.add(path_in_project(entry["relative"]))
    for entry in index["engagement"]["supplementary_sources"].values():
        protected.add(path_in_project(entry["document"]))
    before = {p.relative_to(ROOT).as_posix(): identity(p) for p in sorted(protected)}
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    site = STAGES / ("task057_site_ui_zh_" + stamp)
    command = [sys.executable,"-B",str(ROOT / "scripts/build_drilldown_site.py"),"--index",str(index_file),"--out-dir",str(site)]
    out_dir.mkdir(parents=True)
    logs = out_dir / "logs"; logs.mkdir()
    completed = subprocess.run(command,cwd=ROOT,capture_output=True)
    (logs / "site.stdout.txt").write_bytes(completed.stdout)
    (logs / "site.stderr.txt").write_bytes(completed.stderr)
    if completed.returncode:
        write_json(out_dir / "presentation_failure.json", {"command":command,"exit_code":completed.returncode,"business_algorithms_executed":0})
        raise ValueError("中文页面生成失败；现场已保留")
    outputs = run_all.publish({"site":site,"workbook":original_workbook.parent,
                              "gl_reconcile":path_in_project(gl_source["report"]["relative"]).parent},out_dir,
                             summary["overall"],summary["financial_status"],summary["open_machine_clues"])
    updated = dict(summary)
    trace = dict(next(s for s in summary["steps"] if s["id"] == "trace_index"))
    trace.update(executed_this_presentation=False, source_run=run_dir.relative_to(ROOT).as_posix())
    updated.update(run_id=out_dir.name, steps=[trace,{"id":"site","command":command,"exit_code":completed.returncode}],
                   outputs=outputs, calculation_source={"run_dir":run_dir.relative_to(ROOT).as_posix(),
                   "summary":original_summary,"trace_index":original_index},business_algorithms_reexecuted=0,
                   presentation_only=True, presentation_language="zh-CN")
    after = {p.relative_to(ROOT).as_posix(): identity(p) for p in sorted(protected)}
    if before != after:
        write_json(out_dir / "presentation_failure.json",{"status":"SOURCE_DRIFT","before":before,"after":after})
        raise ValueError("中文呈现期间原资料变化")
    updated["presentation_sources_before"] = before
    updated["presentation_sources_after"] = after
    updated["presentation_read_only_ok"] = True
    outputs.update(portable_zip="portable_demo.zip",portable_directory="portable_demo/")
    write_json(out_dir / "run_summary.json",updated)
    portable_export(out_dir,out_dir / "portable_demo")
    if {p.relative_to(ROOT).as_posix(): identity(p) for p in sorted(protected)} != before:
        raise ValueError("便携导出后原资料变化")
    update_latest(out_dir,updated)
    return {"status":"CHINESE_PRESENTATION_REBUILT","output":str(out_dir),"business_algorithms_executed":0,
            "source_exit_code":summary["exit_code"],"source_financial_status":summary["financial_status"],
            "audit_conclusion":None,"source_files_unchanged":len(protected)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="合成审计输入与演示便利工具，不作业务批准")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check"); check.add_argument("--config", required=True)
    setup = sub.add_parser("configure")
    for flag in ("--batch-dir", "--evidence-input", "--gl-root", "--out"):
        setup.add_argument(flag, required=True)
    setup.add_argument("--supplementary-root")
    pack = sub.add_parser("pack"); pack.add_argument("--run-dir", required=True); pack.add_argument("--out-dir", required=True)
    verify = sub.add_parser("verify-pack"); verify.add_argument("--bundle-dir", required=True)
    render = sub.add_parser("render"); render.add_argument("--run-dir", required=True); render.add_argument("--review-record", required=True); render.add_argument("--out-dir", required=True)
    present = sub.add_parser("present"); present.add_argument("--run-dir", required=True); present.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "check": result = preflight(args.config)
        elif args.command == "configure": result = configure(args.batch_dir, args.evidence_input, args.gl_root, args.out, args.supplementary_root)
        elif args.command == "pack": result = portable_export(args.run_dir, args.out_dir)
        elif args.command == "verify-pack": result = verify_portable(args.bundle_dir)
        elif args.command == "render": result = rebuild_review(args.run_dir, args.review_record, args.out_dir)
        else: result = rebuild_presentation(args.run_dir, args.out_dir)
        print(json.dumps(result, ensure_ascii=False)); return 0
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc), "exception_type": type(exc).__name__}, ensure_ascii=False)); return 2


if __name__ == "__main__":
    raise SystemExit(main())
