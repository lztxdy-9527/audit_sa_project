"""TASK061: exact, read-only supplemental materials capture, not business approval."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = {"population_controls.json": "population_controls", "period_end.json": "period_end",
         "bank_business_links.json": "bank_business_links"}


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("重复JSON键：" + key)
            result[key] = value
        return result
    def constant(value):
        raise ValueError("非法JSON数值：" + value)
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def captured(path):
    path = Path(path)
    for part in (*reversed(path.absolute().parents), path.absolute()):
        info = part.lstat()
        if part.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("补充材料路径含重解析点：" + str(part))
    raw = path.read_bytes()
    return strict_json(raw), {"document": path.resolve().relative_to(ROOT).as_posix(),
                             "byte_size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def load_supplementary(directory, batch_manifest):
    if directory is None:
        return {"source_refs": {}, "capture_note": "NOT_PROVIDED"}
    directory = Path(directory).absolute()
    if not directory.resolve().is_relative_to(ROOT / "data/evidence_inputs"):
        raise ValueError("补充材料必须在data/evidence_inputs下")
    manifest, manifest_identity = captured(directory / "supplementary_manifest.json")
    batch, batch_identity = captured(batch_manifest)
    if (type(manifest) is not dict or manifest.get("version") != "audit-supplementary-1.0"
            or manifest.get("batch_id") != batch.get("batch_id")
            or manifest.get("batch_manifest_sha256") != batch_identity["sha256"]):
        raise ValueError("补充清单未绑定本次接收批次")
    entries = manifest.get("files")
    if type(entries) is not list or not entries:
        raise ValueError("补充清单files必须为非空数组")
    result = {"source_refs": {}, "manifest_identity": manifest_identity}
    names = set()
    for item in entries:
        if type(item) is not dict:
            raise ValueError("补充清单条目非法")
        name = item.get("relative")
        if type(name) is not str or Path(name).name != name or not name.endswith(".json") or name in names or name == "supplementary_manifest.json":
            raise ValueError("补充文件名非法或重复")
        names.add(name)
        document, identity = captured(directory / name)
        if type(item.get("byte_size")) is not int or item["byte_size"] != identity["byte_size"] or item.get("sha256") != identity["sha256"]:
            raise ValueError("补充文件身份不符：" + name)
        role = ROLES.get(name, name.removesuffix(".json"))
        result[role] = document
        result["source_refs"][role] = identity
    actual = {p.name for p in directory.iterdir()}
    if actual != names | {"supplementary_manifest.json"}:
        raise ValueError("补充材料存在未登记文件或子目录")
    controls = result.get("population_controls")
    if controls is not None:
        if type(controls) is not dict:
            raise ValueError("总体控制材料必须为对象")
        identities = {Path(i["document"]).name: i for i in result["source_refs"].values()}
        for ref in controls.get("source_refs", []):
            if type(ref) is not dict or ref.get("document") not in identities or ref["document"] == "population_controls.json":
                raise ValueError("总体独立控制来源必须引用已登记的单独原件")
    return result
