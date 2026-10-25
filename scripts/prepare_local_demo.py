"""Prepare relocatable synthetic demo inputs without changing prior receipts or cores.

Only a new local intake and copied input manifests are created. No gate decision,
SQL screening, human judgment or approval is performed here.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = {
    'practice': 'audit_practice_061',
    'normal': 'demo_from_inbox',
    'differences': 'demo_diff_bank_conflict',
    'bank': 'practical_bank_reconciliation_20261025',
}


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    raw = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode('utf-8') + b'\n'
    with path.open('xb') as stream:
        stream.write(raw)
    if path.read_bytes() != raw:
        raise ValueError('写后读回不一致：' + str(path))


def prepare(variant):
    from audit_run_tools import preflight
    name = 'public_demo_' + variant
    batch = ROOT / 'data/batches' / name / 'batch_normal'
    target = ROOT / 'data/evidence_inputs' / name
    config_path = ROOT / ('config/run_all_local_' + variant + '.json')
    if config_path.exists():
        config = read(config_path)
        expected = {'batch_dir':batch.relative_to(ROOT).as_posix(),
                    'task043_input_root':(target/'task043_input').relative_to(ROOT).as_posix(),
                    'gl_root':(target/'gl').relative_to(ROOT).as_posix()}
        if any(config.get('inputs', {}).get(k) != v for k,v in expected.items()):
            raise ValueError('既有本地配置的目录不是本工具登记位置，拒绝复用')
        preflight(config_path)
        return {'status':'LOCAL_DEMO_READY','reused':True,'config':config_path.relative_to(ROOT).as_posix(),
                'real_approval':None,'gate_decisions_saved':0}
    if batch.parent.exists() or target.exists():
        raise ValueError('准备目录已存在但无完整本地配置，保留现场并拒绝覆盖；请维护人员核查')
    workbook = ROOT / 'data/batches/task027r1_run_04/batch_normal/source/input.xlsx'
    if hashlib.sha256(workbook.read_bytes()).hexdigest() != '8f6f2a989f3f3069e52ea495ebb6ce96a88e4c2537f9205f72491736c754a341':
        raise ValueError('仅接受已登记合成工作簿，不接受任意替换输入')
    source = ROOT / 'data/evidence_inputs' / VARIANTS[variant]
    # A new receipt is mandatory because old checker reports bind an absolute path.
    batch.parent.mkdir(parents=True)
    process = subprocess.run([sys.executable,'-B',str(ROOT/'scripts/receive_demo_batch.py'),
        '--workbook',str(workbook),'--out-dir',str(batch),
        '--source-description','公开求职作品的本地合成演示准备；不是批次批准或来源真实性确认'],
        cwd=ROOT,capture_output=True)
    (batch.parent/'intake.stdout.txt').write_bytes(process.stdout)
    (batch.parent/'intake.stderr.txt').write_bytes(process.stderr)
    if process.returncode:
        raise ValueError('本地合成接收失败；已保留接收现场和日志')
    batch_raw = (batch/'batch_manifest.json').read_bytes()
    manifest = json.loads(batch_raw)
    batch_sha = hashlib.sha256(batch_raw).hexdigest()
    target.mkdir(parents=True)
    shutil.copytree(source/'task043_input',target/'task043_input')
    shutil.copytree(source/'gl',target/'gl')
    # Rebinding is only for NEW copies, never for old decisions or source records.
    gl_path=target/'gl/gl_manifest.json'
    gl=read(gl_path);gl['batch']['batch_id']=manifest['batch_id'];gl['batch']['batch_manifest_sha256']=batch_sha
    gl_path.write_text(json.dumps(gl,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n',encoding='utf-8')
    inputs={'batch_dir':batch.relative_to(ROOT).as_posix(),
            'task043_input_root':(target/'task043_input').relative_to(ROOT).as_posix(),
            'gl_root':(target/'gl').relative_to(ROOT).as_posix()}
    if (source/'supplementary').is_dir():
        shutil.copytree(source/'supplementary',target/'supplementary')
        supp_path=target/'supplementary/supplementary_manifest.json';supp=read(supp_path)
        supp['batch_id']=manifest['batch_id'];supp['batch_manifest_sha256']=batch_sha
        supp_path.write_text(json.dumps(supp,ensure_ascii=False,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        inputs['supplementary_root']=(target/'supplementary').relative_to(ROOT).as_posix()
    config={'inputs':inputs,'output_root':'outputs','open_browser':True,'review_notes':None,'export_portable':True}
    # Validate in memory with a temporary NEW config before declaring readiness.
    candidate=config_path.with_suffix('.pending.json')
    write(candidate,config)
    preflight(candidate)
    write(config_path,config)
    # Keep the pending preparation record; nothing is deleted or moved.
    return {'status':'LOCAL_DEMO_READY','reused':False,'config':config_path.relative_to(ROOT).as_posix(),
            'batch_manifest_sha256':batch_sha,'real_approval':None,'gate_decisions_saved':0}


def main(argv=None):
    parser=argparse.ArgumentParser(description='首次下载后，在本机准备新的合成接收清单；不批准批次')
    parser.add_argument('--variant',choices=VARIANTS,default='practice')
    args=parser.parse_args(argv)
    try:
        print(json.dumps(prepare(args.variant),ensure_ascii=False));return 0
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(json.dumps({'status':'FAILED','error':str(exc),'exception_type':type(exc).__name__},ensure_ascii=False));return 2


if __name__=='__main__':
    raise SystemExit(main())
