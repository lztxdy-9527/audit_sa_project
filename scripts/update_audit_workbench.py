"""Editable Chinese intake -> a fresh synthetic audit run -> a current workbench.

The mutable intake never changes prior calculation snapshots or human records.
Only complete runs whose original intake is still current may become the latest.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
MANAGED = 'dynamic-audit-workbench-v1'
BOUNDARIES = {'real_approval': None, 'real_initial_judgment_saved': False,
              'ai_enabled': False, 'next_step_allowed': False,
              'audit_conclusion': None, 'identity_authenticated': False}


def load(path):
    from audit_supplementary_inputs import strict_json
    return strict_json(Path(path).read_bytes())


def raw_json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + '\n').encode('utf-8')


def create_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = raw_json(value)
    with path.open('xb') as stream:
        stream.write(raw)
    if path.read_bytes() != raw:
        raise ValueError('记录写后核对失败：' + str(path))


def atomic_replace(path, raw):
    path = Path(path)
    temporary = path.with_name(path.name + '.pending')
    # Exclusive creation also preserves a prior interrupted publication.
    with temporary.open('xb') as stream:
        stream.write(raw)
    if temporary.read_bytes() != raw:
        raise ValueError('页面写后核对失败：' + str(path))
    os.replace(temporary, path)


def safe_path(raw):
    from audit_run_tools import path_in_project
    return path_in_project(raw)


def relative(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def identity(path):
    raw = Path(path).read_bytes()
    return {'byte_size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def manifest_files(directory):
    return {p.relative_to(directory).as_posix(): identity(p)
            for p in sorted(directory.rglob('*.json'))}


def seal_inputs(capture, batch):
    """Make NEW material manifests, never adapt a prior decision to new inputs."""
    old = ROOT / 'data/evidence_inputs/audit_practice_061'
    batch_value = load(batch / 'batch_manifest.json')
    batch_id = batch_value['batch_id']
    batch_sha = identity(batch / 'batch_manifest.json')['sha256']
    task = Path(capture['task043_input_root'])
    gl = Path(capture['gl_root'])
    supp = Path(capture['supplementary_root'])
    # Entity and protocol metadata are fixed; document lists come from this capture.
    tm = load(old / 'task043_input/input_manifest.json')
    tm['batch_id'] = batch_id
    tm['files'] = [{'relative': name, **entry} for name, entry in manifest_files(task).items()]
    create_json(task / 'input_manifest.json', tm)
    gm = load(old / 'gl/gl_manifest.json')
    gm['batch'] = {'batch_id': batch_id, 'batch_manifest_sha256': batch_sha,
                   'source_workbook': 'source/input.xlsx'}
    gm['files'] = manifest_files(gl)
    gm['generator_version'] = MANAGED
    create_json(gl / 'gl_manifest.json', gm)
    sm = {'version': 'audit-supplementary-1.0', 'batch_id': batch_id,
          'batch_manifest_sha256': batch_sha,
          'files': [{'relative': name, **entry} for name, entry in manifest_files(supp).items()]}
    create_json(supp / 'supplementary_manifest.json', sm)
    return {'batch_dir': relative(batch), 'task043_input_root': relative(task),
            'gl_root': relative(gl), 'supplementary_root': relative(supp)}


def input_changes(previous, current):
    before = {row['relative']: (row['byte_size'], row['sha256']) for row in previous}
    after = {row['relative']: (row['byte_size'], row['sha256']) for row in current}
    return {'added': sorted(after.keys() - before.keys()),
            'removed': sorted(before.keys() - after.keys()),
            'modified': sorted(key for key in before.keys() & after.keys() if before[key] != after[key])}


def issue_observations(index):
    observations = {}
    for issue in index['engagement']['issues']:
        findings = sorted(({'rule': f.get('rule_id'), 'title': f.get('title')}
                           for f in issue.get('finding_refs', [])),
                          key=lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True))
        anchor = None
        for kind in ('AP', 'PAYMENT', 'REFUND', 'ALLOCATION'):
            ids = sorted(ref['ledger_id'] for ref in issue.get('ledger_refs', []) if ref['ledger_type'] == kind)
            if ids:
                anchor = [kind, ids]
                break
        if anchor is None:
            # Sequential GL numbering is also unstable; settlement title is its business identity.
            anchor = ['GL', issue['title']] if issue['issue_id'].startswith('ISSUE-GL-') else ['ITEM', issue['issue_id']]
        key = hashlib.sha256(raw_json(anchor)).hexdigest()
        if key in observations:
            raise ValueError('事项业务标识重复，无法可靠进行跨轮比较')
        observations[key] = {'title': issue['title'],
            'amounts': issue.get('amounts'), 'findings': findings,
            'pending_actions': issue.get('pending_actions')}
    return observations


def issue_changes(previous, current):
    # Canonical JSON is type-sensitive, unlike Python equality (False == 0).
    return {'added': sorted(current.keys() - previous.keys()),
            'not_repeated': sorted(previous.keys() - current.keys()),
            'changed': sorted(key for key in current.keys() & previous.keys()
                              if raw_json(previous[key]) != raw_json(current[key]))}


def page(title, body):
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<!--' + MANAGED + '--><title>' + html.escape(title) + '</title>'
            '<style>body{font:17px/1.7 "Microsoft YaHei",sans-serif;max-width:1100px;'
            'margin:32px auto;padding:0 22px;background:#f7f9fb;color:#172c40}'
            'section{background:white;border:1px solid #d7e0e8;border-radius:10px;'
            'padding:18px;margin:18px 0}a{color:#075f9b}li{margin:7px 0}'
            '.warning{border-left:5px solid #b76b13;background:#fff7e8}'
            '.error{border-left:5px solid #be2433;background:#fff0f1}'
            'h1{font-size:29px}h2{font-size:22px}code{overflow-wrap:anywhere}'
            'table{width:100%;border-collapse:collapse}td,th{border:1px solid #d7e0e8;'
            'padding:9px;text-align:left}</style><body><h1>' + html.escape(title) + '</h1>'
            + body + '</body></html>').encode('utf-8')


def link(from_dir, target, label):
    address = quote(os.path.relpath(target, from_dir).replace('\\', '/'), safe='/.:')
    return '<a href="' + address + '">' + html.escape(label) + '</a>'


def render_run(run_dir, result, capture, previous):
    changes = result['input_changes']
    rows = []
    for key, title in [('added', '新增资料'), ('modified', '更新资料'), ('removed', '移除资料')]:
        names = changes[key]
        rows.append('<li><b>' + title + '：' + str(len(names)) + '份</b>'
                    + ('<ul>' + ''.join('<li>' + html.escape(n) + '</li>' for n in names) + '</ul>' if names else '') + '</li>')
    report = ROOT / result['report_relative']
    change = result['issue_changes']
    labels = [('added', '新增事项'), ('changed', '金额、线索或待办发生变化'),
              ('not_repeated', '本次未再出现的事项（不代表已审结）')]
    issue_rows = ''.join('<li>' + label + '：' + str(len(change[key])) + '项</li>' for key, label in labels)
    issue_details = []
    for key, label in labels:
        for issue_id in change[key]:
            observation = (result['issues'] if key != 'not_repeated' else (previous or {}).get('issues', {})).get(issue_id, {})
            issue_details.append('<li>' + html.escape(label + '：' + observation.get('title', issue_id)) + '</li>')
    attachments = ''.join('<li>' + html.escape(row['evidence_id'] + '：') + link(run_dir, Path(capture['snapshot_root']) / row['relative'], row['relative'])
                          + ' — ' + html.escape(row.get('description') or '未填写说明')
                          + '</li>' for row in capture.get('attachment_files', []))
    prior = ''
    if previous:
        prior = '<p>' + link(run_dir, ROOT / previous['index_relative'], '查看上一次完整结果') + '</p>'
    body = '<section><h2>本次资料已重新计算</h2><p>' + link(run_dir, report, '打开本次完整中文审计报告')
    body += ' · ' + link(run_dir, report.parent / 'excel/证据链底稿.xlsx', '下载本次电子表格底稿') + '</p>'
    body += '<p>程序已完成；' + ('仍有差异、待补记或待处理事项。' if result['business_exit_code'] == 1 else '未检出机器勾稽差异，仍需审阅待核查线索。')
    body += '</p><p>本次完成时间：' + html.escape(result['completed_at_utc']) + '（世界协调时间）</p>' + prior + '</section>'
    body += '<section><h2>与上次相比，哪些资料变了？</h2><ul>' + ''.join(rows) + '</ul>'
    body += '<p>同名文件按本次内容重新读取，不把旧版金额与新版金额叠加。首次运行全部列为新增。</p></section>'
    body += '<section><h2>业务事项的变化</h2><ul>' + issue_rows + '</ul><ul>' + ''.join(issue_details) + '</ul></section>'
    body += '<section class="warning"><h2>人工复核需要重新确认</h2>'
    body += '<p>补充证据可以改变机器核对结果，但不会自动变成“人工已复核”。本次事项均待人类复核；旧版复核原文留在旧版，不覆盖、不自动套用。</p>'
    body += '<p>运行层初判及Gate字段沿用已登记的合成演示夹具，仅验证技术流程，不表示人类对本次新增资料作出判断。</p>'
    body += '<p>金额口径分别展示，不能加总为损失；机器未再命中也不等于事项已经审结。</p></section>'
    body += '<section><h2>本次附件</h2><ul>' + (attachments or '<li>未提供附件。</li>')
    body += '</ul><p>附件仅供打开查阅和关联登记，本程序未识别扫描件内容，也未核实凭据真实性。</p></section>'
    body += '<section class="warning"><p>仅用于澄明商贸有限公司、人民币、2026年9月合成资料。真实批准为空，真实初判未保存，后续步骤和人工智能功能关闭；不构成审计意见。</p></section>'
    (run_dir / 'index.html').write_bytes(page('审计资料更新结果', body))


def publish_workbench(state):
    target = ROOT / '工作台.html'
    if target.exists() and MANAGED not in target.read_text(encoding='utf-8'):
        raise ValueError('工作台.html不是本程序生成，拒绝覆盖')
    body = '<section><h2>使用顺序</h2><p>修改或补充中文资料 → 保存并关闭Excel → 双击“更新审计工作台” → 查看本页最新结果。</p>'
    body += '<p>' + link(ROOT, ROOT / 'docs/DYNAMIC_WORKBENCH_GUIDE.md', '查看新手投放指南') + '</p><ul>'
    for folder, title in [('01_采购付款台账', '采购付款台账'), ('02_银行流水', '银行流水'),
                           ('03_总账账套', '总账账套'), ('04_补充审计证据', '补充审计证据'),
                           ('05_原始附件', '原始附件（需在补充证据中登记）')]:
        intake_relative = state.get('intake_relative', '资料投放')
        body += '<li>' + link(ROOT, ROOT / intake_relative / folder, title) + '：' + html.escape(intake_relative + '/' + folder) + '</li>'
    body += '</ul></section>'
    attempt = state.get('last_attempt') or {}
    success = state.get('last_success')
    if attempt.get('status') == 'FAILED':
        body += '<section class="error"><h2>本次更新未完成</h2><p>' + html.escape(attempt.get('error', '请查阅本次日志'))
        body += '</p><p>下方保留的是此前完整结果，未混入本次失败资料。修正资料后重新启动即可。</p></section>'
    if success:
        body += '<section><h2>最近一次完整结果</h2><p>' + link(ROOT, ROOT / success['index_relative'], '打开最新资料变化与审计报告')
        body += '</p><p>生成时间：' + html.escape(success['completed_at_utc']) + '（世界协调时间）</p></section>'
    else:
        body += '<section><h2>尚未生成完整报告</h2><p>已准备中文资料目录；请检查示例或填入同范围合成资料，再次运行主入口。</p></section>'
    body += '<section class="warning">全部为合成资料，不是批次批准、人工审计判断或审计结论。</section>'
    atomic_replace(target, page('审计工作台', body))


def save_state(state_path, state):
    atomic_replace(state_path, raw_json(state))
    publish_workbench(state)


def run_command(command, log_dir, name):
    with (log_dir / (name + '.stdout.txt')).open('xb') as out, (log_dir / (name + '.stderr.txt')).open('xb') as err:
        return subprocess.run(command, cwd=ROOT, stdout=out, stderr=err).returncode


def update(intake_root, *, initialize_only=False, open_browser=False):
    from dynamic_audit_inputs import initialize_intake, capture_inputs, inventory
    intake = safe_path(intake_root)
    storage = safe_path(ROOT / 'data/dynamic_workbench')
    storage.mkdir(parents=True, exist_ok=True)
    state_path = storage / 'state.json'
    lock = storage / 'update.lock'
    try:
        with lock.open('x', encoding='utf-8') as handle:
            handle.write('技术更新锁；若异常中断，请核查进程后由维护人员处理。')
    except FileExistsError:
        raise ValueError('已有更新正在进行或上次异常中断，请勿同时启动；请维护人员核查技术锁。')
    state = {'version': MANAGED, 'last_success': None, 'last_attempt': None,
             'intake_relative': relative(intake)}
    run_dir = None
    previous_success = None
    diagnostics_allowed = not state_path.exists()
    try:
        if state_path.exists():
            state = load(state_path)
            if state.get('version') != MANAGED:
                raise ValueError('工作台状态版本不支持')
            previous_success = copy.deepcopy(state.get('last_success'))
            diagnostics_allowed = True
            if state.get('intake_relative') != relative(intake):
                raise ValueError('已有工作台使用另一个投放目录，请继续使用原目录，避免混合两个项目。')
        previous_success = copy.deepcopy(state.get('last_success'))
        for target in (ROOT / '工作台.html', state_path):
            safe_path(target)
        if (ROOT / '工作台.html').exists() and MANAGED not in (ROOT / '工作台.html').read_text(encoding='utf-8'):
            raise ValueError('工作台.html不是本程序生成，拒绝覆盖')
        if not intake.exists() and state_path.exists() and not initialize_only:
            raise ValueError('此前的资料投放目录已不存在，拒绝自动补入旧示例；请找回资料目录。')
        if initialize_only and previous_success and not intake.exists():
            raise ValueError('已有完整结果，不允许在同一工作台重新填入示例替代缺失资料；请找回原目录。')
        if initialize_only or not intake.exists():
            initialize_intake(ROOT, intake)
        if initialize_only:
            publish_workbench(state)
            return {'status': 'INITIALIZED', 'exit_code': 0, 'intake': str(intake), 'boundaries': BOUNDARIES}
        before = inventory(intake)
        run_id = 'dynamic_' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
        run_dir = safe_path(ROOT / 'outputs/dynamic' / run_id)
        run_dir.mkdir(parents=True)
        logs = run_dir / 'logs'
        logs.mkdir()
        capture = capture_inputs(intake, safe_path(ROOT / 'data/evidence_inputs' / run_id))
        create_json(run_dir / 'intake_capture.json', capture)
        if before != capture['input_files'] or before != inventory(intake):
            raise ValueError('读取过程中投放资料发生变化，请保存并关闭Excel后重试。')
        batch = ROOT / 'data/batches' / run_id / 'batch_normal'
        intake_code = run_command([sys.executable, '-B', str(ROOT / 'scripts/receive_demo_batch.py'),
            '--workbook', capture['batch_workbook'], '--out-dir', str(batch),
            '--source-description', '动态工作台本次合成资料；不是真实批次批准或来源认证'], logs, 'intake')
        if intake_code != 0:
            raise ValueError('采购付款台账未通过资料核验，请检查本次日志中的质量报告；本次未发布。')
        inputs = seal_inputs(capture, batch)
        config_path = run_dir / 'run_config.json'
        create_json(config_path, {'inputs': inputs, 'output_root': relative(run_dir / 'report'),
                                 'open_browser': False, 'review_notes': None, 'export_portable': False})
        from audit_run_tools import preflight
        preflight(config_path)
        code = run_command([sys.executable, '-B', str(ROOT / 'scripts/run_all.py'),
            '--config', str(config_path), '--run-id', run_id, '--no-open'], logs, 'audit')
        report_dir = run_dir / 'report' / run_id
        summary = load(report_dir / 'run_summary.json')
        if code not in (0, 1) or summary['exit_code'] != code or summary['program_status'] != 'COMPLETED' or summary['failed_step'] is not None or summary['read_only_ok'] is not True:
            stage_title = {'gl_contract': '总账资料校验', 'demo': '采购付款与凭据核对',
                           'gl_reconcile': '账簿及银行核对', 'trace_index': '证据及事项整理',
                           'site': '中文网页生成', 'workbook': '电子表格底稿生成',
                           'delivery': '结果交付', 'read_only_guard': '资料版本检查', 'publish': '报告发布'}
            stage = stage_title.get(summary.get('failed_step'), '结果完整性检查')
            raise ValueError('本次计算未完整完成（阶段：' + stage + '），上次完整结果保持可用。')
        if before != inventory(intake):
            raise ValueError('计算期间资料已被修改，本次仅保留过程记录；请重新更新后查看最新结果。')
        trace_step = next(step for step in summary['steps'] if step['id'] == 'trace_index')
        command = trace_step['command']
        trace_path = Path(command[command.index('--out-dir') + 1]) / 'trace_index.json'
        observations = issue_observations(load(trace_path))
        previous = state.get('last_success')
        result = {'version': MANAGED, 'status': 'COMPLETED', 'run_id': run_id,
            'completed_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'business_exit_code': code, 'index_relative': relative(run_dir / 'index.html'),
            'report_relative': relative(report_dir / 'index.html'), 'input_files': before,
            'input_changes': input_changes((previous or {}).get('input_files', []), before),
            'issues': observations, 'issue_changes': issue_changes((previous or {}).get('issues', {}), observations),
            'review_status': 'PENDING_NEW_MATERIALS', 'boundaries': BOUNDARIES}
        render_run(run_dir, result, capture, previous)
        create_json(run_dir / 'update_result.json', result)
        if before != inventory(intake):
            raise ValueError('发布前资料发生变化，请重新更新；本次结果未设为最新。')
        state['last_success'] = result
        state['last_attempt'] = {'status': 'COMPLETED', 'run_id': run_id}
        save_state(state_path, state)
        if open_browser:
            try:
                os.startfile(str(ROOT / '工作台.html'))
            except (AttributeError, OSError):
                print('报告已生成，请手动打开项目根目录的工作台.html。', file=sys.stderr)
        return {'status': 'COMPLETED', 'exit_code': code, 'run_id': run_id,
                'index': str(ROOT / '工作台.html'), 'boundaries': BOUNDARIES}
    except Exception as exc:
        # Failure diagnostics do not replace the primary error.
        try:
            if not diagnostics_allowed:
                raise ValueError('状态尚未安全读取，保留原状态文件')
            state['last_success'] = previous_success
            state['last_attempt'] = {'status': 'FAILED', 'error': str(exc),
                                     'exception_type': type(exc).__name__,
                                     'run_relative': relative(run_dir) if run_dir else None}
            if run_dir:
                create_json(run_dir / 'update_failure.json', state['last_attempt'])
            save_state(state_path, state)
        except Exception as diagnostic:
            print('更新失败，且诊断保存失败：' + type(diagnostic).__name__, file=sys.stderr)
        raise
    finally:
        lock.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description='读取中文投放资料，重新核对并更新审计工作台（仅合成资料）')
    parser.add_argument('--init', action='store_true', help='仅初始化中文模板，不运行审计计算')
    parser.add_argument('--intake', default='资料投放', help='项目内中文投放目录；默认资料投放')
    parser.add_argument('--open', dest='open_browser', action='store_true', default=True)
    parser.add_argument('--no-open', dest='open_browser', action='store_false')
    args = parser.parse_args(argv)
    try:
        result = update(args.intake, initialize_only=args.init, open_browser=args.open_browser)
        print(json.dumps(result, ensure_ascii=False))
        return result['exit_code']
    except Exception as exc:
        print(json.dumps({'status': 'FAILED', 'exit_code': 2, 'error': str(exc),
                          'exception_type': type(exc).__name__, 'boundaries': BOUNDARIES}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
