#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""TASK-049：证据链下钻 HTML（多页跳转版 + 单页比对版）。

命令行：
    python -B scripts/build_drilldown_site.py --index <trace_index.json> --out-dir <新证据根>

只读 TASK-048 已接受的 `trace_index.json`（含 cases / ledger / vouchers / source_rows / meta），生成：
- 多页跳转版：问题清单（50 条/页）、事项页、账务行页、凭证页、原始表行页、资料接收记录页；
- 单页比对版：每个事项一页（线索/账务/凭证/原始行同页，`<details>` 折叠，A4 可打印）。
全部离线、单文件无脚本、纯相对链接、无 http(s)/图片/外部字体；可见文本只用审计语言；
动态文本全部转义；核对结论固定"由审计人员填写"，不采集、不虚构。

边界：只读展示既有合成证据；不是批次批准、不是身份认证；`real_approval=null`、
真实独立初判未保存、`next_step_allowed=false`、`ai_enabled=false`；不证明凭证/流水真实，
不构成审计结论。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys

try:
    import audit_ui_zh
except ModuleNotFoundError:
    from scripts import audit_ui_zh
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
TEST_ROOT = ROOT / "data/runtime_initial_judgment_recording_tests"
SITE_VERSION = "TASK-049-drilldown-site-1.1"
GENERATOR = "scripts/build_drilldown_site.py"
CASES_PER_PAGE = 50
BANNER = "合成数据；不是批次批准；不是审计结论；资料版本以资料接收记录为准。"
CONFIRM_TEXT = "由审计人员填写"
IMAGE_TEXT = "模拟数据，当前无对应真实凭证图像"
SHEET_LABEL = {"payables": "应付明细", "payments": "付款/退款主表",
               "allocations": "分摊明细", "invoices": "发票", "contracts": "合同",
               "bank_receipts": "银行回单", "approvals": "审批单",
               "goods_receipts": "入库单"}
LEDGER_FIELD_LABEL = {
    "ap_id": "应付单编号", "ap_number": "应付单号", "supplier_id": "供应商编号",
    "ap_date": "应付日期", "payable_amount_cents": "应付金额（分）", "currency": "币种",
    "payment_id": "付款编号", "transaction_type": "交易类型",
    "original_payment_id": "原付款编号", "payee_supplier_id": "收款供应商",
    "payment_date": "日期", "amount_cents": "金额（分）",
    "settlement_status": "结算状态", "bank_reference": "银行参考号",
    "allocation_id": "分摊编号", "ap_id ": "应付单编号",
    "allocated_amount_cents": "分摊金额（分）", "original_allocation_id": "原分摊编号",
}
VOUCHER_FIELD_LABEL = {
    "voucher_id": "凭证编号", "invoice_no": "发票号", "issue_date": "开票日期",
    "seller_supplier_id": "销售方编号", "seller_name": "销售方",
    "buyer_name": "购买方", "amount_cents": "金额（分）", "tax_cents": "税额（分）",
    "total_cents": "价税合计（分）", "currency": "币种", "contract_no": "合同号",
    "sign_date": "签订日期", "counterparty_supplier_id": "对方编号",
    "counterparty_name": "对方", "receipt_no": "回单号", "bank_txn_id": "流水号",
    "txn_date": "回单日期", "direction": "方向", "counterparty_account": "对方账号",
    "approval_no": "审批单号", "approval_date": "审批日期", "payment_id": "付款编号",
    "status": "状态", "gr_no": "入库单号", "accept_date": "验收日期",
}
TXN_LABEL = {"PAY": "付款", "REFUND": "退款", "OUT": "付款", "IN": "收款"}
STATUS_LABEL = {"SETTLED": "已结算", "APPROVED": "已批准", "PENDING": "待结算"}
KIND_LABEL = {"RULE_FINDING": "待核查线索", "VOUCHER_DIFFERENCE": "凭证差异",
              "VOUCHER_MISSING": "未取得凭证", "BANK_DIFFERENCE": "银行流水差异",
              "BANK_UNMATCHED": "账有实无", "BANK_UNMATCHED_BANK": "实有账无",
              "MULTI_SOURCE": "多来源差异"}
SEVERITY_LABEL = {"red": "差异", "yellow": "待核查", "green": "已核对"}
MACHINE_RESULT = "机器核对结果（程序）"
HUMAN_REVIEW = "人工审阅状态"
HUMAN_ENTRY = "人工审阅录入"
NOT_INCLUDED = "未纳入逐项核对（仅金额勾稽）"
MACHINE_LEGEND = ("机器核对结果（程序）：已核对一致 / 存在差异 / 未取得凭证 / "
                  "未纳入逐项核对（仅金额勾稽）")
REVIEW_LEGEND = ("人工审阅状态：待审阅 / 已审阅-相符 / 已审阅-不符 / 需补充资料；"
                 "默认待审阅；程序不会替人写“已审阅”。")
GUIDE_LINK = "<a href=\"guide.html\">口径与对账指引</a>"
GL_LINK = ("<a href=\"gl-trial-balance.html\">借贷核对</a> · "
           "<a href=\"gl-bank.html\">银行余额调节</a>")
GL_PRESENT = False
WORKLIST_PRESENT = False
ENGAGEMENT_PRESENT = False
BANK_CATEGORY_LABEL = {
    "BANK_RECEIPT_NOT_BOOKED": "银行已收、企业未收",
    "BANK_PAYMENT_NOT_BOOKED": "银行已付、企业未付",
    "BOOK_RECEIPT_NOT_CLEARED": "企业已收、银行未收",
    "BOOK_PAYMENT_NOT_CLEARED": "企业已付、银行未付",
}
BANK_STATUS_LABEL = {
    "RECONCILED": "调节后金额相等，所列未达已解释",
    "RECONCILED_WITH_BOOK_ADJUSTMENTS": "调节后金额相等，企业仍需核实并入账",
    "UNRESOLVED": "存在未解释项目或未调平差额",
    "INCOMPLETE": "资料不完整，不能完成调节",
    "INVALID": "基础资料不一致，调节结果不可依赖",
}
BANK_CLEARING_LABEL = {
    "CLEARED_AFTER_CUTOFF": "期后已结清（按所提供证据）",
    "SUBSEQUENTLY_CLEARED": "期后已结清（按所提供证据）",
    "OPEN_REQUIRES_POSTING": "企业尚未入账，需核实处理",
    "OPEN": "尚未结清",
    "UNSUPPORTED": "缺少支持资料",
    "UNRESOLVED": "未解释",
    "CLEARED_BY_SUPPLIED_SUBSEQUENT_RECORD": "期后银行流水已结清（所提供证据）",
    "POSTED_BY_SUPPLIED_SUBSEQUENT_RECORD": "期后企业已补记（所提供证据）",
    "NOT_SUPPORTED": "未取得充分支持资料",
}


def display_status(status):
    status = status or NOT_INCLUDED
    if status == "未取得":
        return "未取得凭证"
    if status == "未涉及":
        return NOT_INCLUDED
    return status


def legend_html():
    return ("<p class=\"note legend\">%s<br>%s</p>\n"
            % (esc(MACHINE_LEGEND), esc(REVIEW_LEGEND)))


def money2(cents):
    if type(cents) is not int:
        return "—"
    return audit_ui_zh.amount(cents)
LEDGER_TYPE_LABEL = {"AP": "应付单", "PAYMENT": "付款", "REFUND": "退款",
                     "ALLOCATION": "分摊"}
VOUCHER_TYPE_LABEL = {"INVOICE": "发票", "CONTRACT": "合同",
                      "BANK_RECEIPT": "银行回单", "APPROVAL": "审批单",
                      "GOODS_RECEIPT": "入库单"}
FORBIDDEN_WORDS = ("JSON", "hash", "SHA", "API", "script", "pipeline", "解析",
                   "字段类型", "字节", "编码", "版本号")


class SiteError(Exception):
    def __init__(self, kind, message, field=None):
        super().__init__(message)
        self.kind = kind
        self.field = field


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def read_json(path: Path):
    return json.loads(path.read_bytes())


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def money(cents) -> str:
    if type(cents) is not int:
        return "—"
    return audit_ui_zh.amount(cents)


def value_text(field, value):
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if field.endswith("_cents") and type(value) is int:
        return money(value)
    if field == "direction" or field == "transaction_type":
        return TXN_LABEL.get(str(value), str(value))
    if field == "settlement_status" or field == "status":
        return STATUS_LABEL.get(str(value), str(value))
    return str(value)


def field_label(field, labels):
    return labels.get(field, "补充信息")


REVIEW_STATUSES = ("待审阅", "已审阅-相符", "已审阅-不符", "需补充资料")
REVIEW_TOKEN = {"待审阅": "pending", "已审阅-相符": "match",
                "已审阅-不符": "mismatch", "需补充资料": "needmore"}
FILTER_BAR = ('''<div class="filter-bar">状态
<select class="filter-status"><option value="all">全部</option>
<option value="abnormal">仅异常</option><option value="ok">仅机器匹配</option>
<option value="neutral">未纳入逐项核对</option></select>
审阅状态 <select class="filter-review"><option value="all">全部</option>
<option value="pending">待审阅</option><option value="match">已审阅-相符</option>
<option value="mismatch">已审阅-不符</option><option value="needmore">需补充资料</option></select>
关键词 <input class="filter-keyword" type="text" placeholder="输入关键词"></div>''')


def review_badge(review):
    review = review or {}
    status = review.get("status") or "待审阅"
    token = REVIEW_TOKEN.get(status, "pending")
    return ('<span class="badge rv-%s">%s</span>' % (esc(token), esc(status)))


def review_block(record_id, record_type, review):
    review = review or {}
    status = review.get("status") or "待审阅"
    options = "".join('<option value="%s"%s>%s</option>'
                      % (esc(item), " selected" if item == status else "", esc(item))
                      for item in REVIEW_STATUSES)
    return ('''<div class="review" data-record-id="%s" data-record-type="%s">
<div class="review-head">人工审阅状态：%s</div>
<label>人工审阅状态 <select class="rv-status">%s</select></label>
<label>审阅人 <input class="rv-reviewer" value="%s"></label>
<label>审阅日期 <input class="rv-date" value="%s"></label>
<label>审计问题描述 <textarea class="rv-issue" rows="2">%s</textarea></label>
<label>建议处理 <textarea class="rv-suggestion" rows="2">%s</textarea></label>
<button class="export-review" type="button">导出审阅记录</button>
</div>''' % (esc(record_id), esc(record_type), review_badge(review), options,
                              esc(review.get("reviewer") or ""),
                              esc(review.get("date") or ""),
                              esc(review.get("issue") or ""),
                              esc(review.get("suggestion") or "")))
FILTER_SCRIPT = ('''<script>
(function () {
  var version = (document.body && document.body.getAttribute('data-review-version')) || '';
  var bar = document.querySelector('.filter-bar');
  function apply() {
    var mode = bar ? bar.querySelector('.filter-status') : null;
    var reviewMode = bar ? bar.querySelector('.filter-review') : null;
    var keyword = bar ? bar.querySelector('.filter-keyword') : null;
    var classes = [];
    if (mode) { classes.push('filter-' + mode.value); }
    if (reviewMode) { classes.push('rvf-' + reviewMode.value); }
    var query = keyword ? (keyword.value || '').toLowerCase() : '';
    if (query) { classes.push('filter-keyword'); }
    document.body.className = classes.join(' ');
    var rows = document.querySelectorAll('tr.row');
    for (var i = 0; i < rows.length; i += 1) {
      var text = (rows[i].textContent || '').toLowerCase();
      if (query && text.indexOf(query) < 0) { rows[i].classList.remove('match'); }
      else { rows[i].classList.add('match'); }
    }
  }
  function collect() {
    var records = [];
    var blocks = document.querySelectorAll('.review');
    for (var i = 0; i < blocks.length; i += 1) {
      var block = blocks[i];
      var item = {
        record_id: block.getAttribute('data-record-id'),
        record_type: block.getAttribute('data-record-type'),
        status: block.querySelector('.rv-status').value,
        issue: block.querySelector('.rv-issue').value,
        suggestion: block.querySelector('.rv-suggestion').value,
        reviewer: block.querySelector('.rv-reviewer').value,
        date: block.querySelector('.rv-date').value
      };
      records.push(item);
    }
    return { review_version: 'TASK-052-review-1.0', source_version: version,
             records: records };
  }
  function download(name, content, type) {
    var blob = new Blob([content], { type: type });
    var url = URL.createObjectURL(blob);
    var anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = name;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    URL.revokeObjectURL(url);
  }
  function exportRecords() {
    var data = collect();
    download('审阅记录.json', JSON.stringify(data, null, 2), 'application/json');
    var lines = ['record_id,record_type,status,issue,suggestion,reviewer,date'];
    for (var i = 0; i < data.records.length; i += 1) {
      var record = data.records[i];
      var fields = [record.record_id, record.record_type, record.status, record.issue,
                    record.suggestion, record.reviewer, record.date];
      for (var j = 0; j < fields.length; j += 1) {
        fields[j] = '"' + String(fields[j] || '').replace(/"/g, '""') + '"';
      }
      lines.push(fields.join(','));
    }
    download('审阅记录.csv', lines.join('\\n'), 'text/csv');
  }
  function storageKey(block) {
    return 'review:' + version + ':' + block.getAttribute('data-record-type') + ':'
      + block.getAttribute('data-record-id');
  }
  function restore() {
    var blocks = document.querySelectorAll('.review');
    for (var i = 0; i < blocks.length; i += 1) {
      var block = blocks[i];
      var raw = null;
      try { raw = window.localStorage.getItem(storageKey(block)); } catch (e) { raw = null; }
      if (!raw) { continue; }
      var value = null;
      try { value = JSON.parse(raw); } catch (e) { value = null; }
      if (!value) { continue; }
      if (value.status) { block.querySelector('.rv-status').value = value.status; }
      if (value.issue) { block.querySelector('.rv-issue').value = value.issue; }
      if (value.suggestion) { block.querySelector('.rv-suggestion').value = value.suggestion; }
      if (value.reviewer) { block.querySelector('.rv-reviewer').value = value.reviewer; }
      if (value.date) { block.querySelector('.rv-date').value = value.date; }
    }
  }
  function save(block) {
    var value = {
      status: block.querySelector('.rv-status').value,
      issue: block.querySelector('.rv-issue').value,
      suggestion: block.querySelector('.rv-suggestion').value,
      reviewer: block.querySelector('.rv-reviewer').value,
      date: block.querySelector('.rv-date').value
    };
    try { window.localStorage.setItem(storageKey(block), JSON.stringify(value)); }
    catch (e) { return; }
  }
  function bindDrafts() {
    var blocks = document.querySelectorAll('.review');
    for (var i = 0; i < blocks.length; i += 1) {
      (function (block) {
        var inputs = block.querySelectorAll('select, input, textarea');
        for (var j = 0; j < inputs.length; j += 1) {
          inputs[j].addEventListener('change', function () { save(block); apply(); });
          inputs[j].addEventListener('input', function () { save(block); });
        }
      })(blocks[i]);
    }
  }
  if (bar) {
    bar.querySelector('.filter-status').addEventListener('change', apply);
    bar.querySelector('.filter-review').addEventListener('change', apply);
    bar.querySelector('.filter-keyword').addEventListener('input', apply);
    apply();
  }
  var exportButtons = document.querySelectorAll('.export-review');
  for (var buttonIndex = 0; buttonIndex < exportButtons.length; buttonIndex += 1) {
    exportButtons[buttonIndex].addEventListener('click', exportRecords);
  }
  restore();
  bindDrafts();
})();
</script>''')


NAV_MARKER = "<!--AUDIT_GROUPED_NAVIGATION-->"


def navigation_sections():
    sections = []
    if ENGAGEMENT_PRESENT:
        sections.extend([
            ("了解资料", "先确认本次检查谁、哪个期间、资料齐不齐。",
             [("engagement.html", "项目范围"), ("population.html", "总体与覆盖")]),
            ("查看业务事项", "先按业务看全貌，再展开每一条发现。",
             [("issues.html", "业务事项"), ("index.html#findings", "发现明细（原问题清单）")]),
        ])
    else:
        sections.append(("查看发现", "逐条查看现有核对发现。", [("index.html#findings", "发现明细")]))
    tools = []
    if GL_PRESENT:
        tools.extend([("gl-trial-balance.html", "账簿核对（原借贷核对）"),
                      ("gl-bank.html", "银行余额调节")])
    if ENGAGEMENT_PRESENT:
        tools.append(("period-end.html", "期末反查"))
    if tools:
        sections.append(("按需查证", "并行工具：按事项需要选看，可反复返回。", tools))
    followup = []
    if WORKLIST_PRESENT:
        followup.append(("audit-followup.html", "审计跟进清单"))
    if ENGAGEMENT_PRESENT:
        followup.extend([("audit-adjustments.html", "拟调整（需要时）"), ("review-work.html", "执行与复核")])
    if followup:
        sections.append(("记录工作与复核", "待办与已做工作分开；拟调整仅在需要时考虑。", followup))
    return sections


def navigation_group(filename):
    if filename in ("engagement.html", "population.html"):
        return "了解资料"
    if filename.startswith(("issue-", "case-", "compare-", "issues.", "index-")):
        return "查看业务事项"
    if filename.startswith("gl-") or filename == "period-end.html":
        return "按需查证"
    if filename in ("audit-followup.html", "audit-adjustments.html", "review-work.html"):
        return "记录工作与复核"
    return None


def grouped_navigation(filename):
    rows = []
    active = navigation_group(filename)
    for number, (name, note, links) in enumerate(navigation_sections(), 1):
        anchors = []
        for href, title in links:
            current = ' aria-current="page"' if href == filename else ""
            anchors.append('<a href="%s"%s>%s</a>' % (esc(href), current, esc(title)))
        rows.append('<li class="route-step%s"><strong>%s. %s</strong><p>%s</p><div>%s</div></li>' % (
            " current-group" if name == active else "", number, esc(name), esc(note), "".join(anchors)))
    home_current = ' aria-current="page"' if filename == "index.html" else ""
    map_current = ' aria-current="page"' if filename == "workflow.html" else ""
    help_open = " open" if filename.startswith(("all-", "source-", "ledger-", "voucher-", "business-")) or filename in ("guide.html", "glossary.html", "records.html") else ""
    markup = ('<nav class="audit-navigation" aria-label="按工作目的分组的导航">'
              '<div class="nav-heading"><a href="index.html"%s>工作台</a>'
              '<a href="workflow.html"%s>这些入口有什么关系？</a></div>'
              '<p class="nav-caption">建议阅读路线；不是审批流程，也不表示审计程序已经执行。第三组核对工具可以并行选看。</p>'
              '<ol class="route-steps">%s</ol>'
              '<details class="support-navigation"%s><summary>随时查资料或看使用说明</summary>'
              '<div><span>查原始资料：</span><a href="all-ledger.html">全量台账</a><a href="all-vouchers.html">凭据清单</a>'
              '<a href="all-source.html">原始表格记录</a><a href="records.html">资料接收记录</a></div>'
              '<div><span>看说明：</span><a href="guide.html">口径与对账指引</a>'
              '<a href="glossary.html">会计与审计用语词典</a></div></details></nav>') % (
                  home_current, map_current, "".join(rows), help_open)
    return audit_ui_zh.localize_html(markup).encode("utf-8")


def render_workflow_page():
    body = ['<h1>这些入口有什么关系？</h1>'
            '<p class="relationship-lead">它们不全是同一层的选项：有资料前提、有并行核对工具、有发现的不同视图，也有待办和本人工作记录。</p>'
            '<h2>第一次使用，建议这样读</h2>'
            '<div class="relationship-flow" aria-label="建议阅读顺序">'
            '<div><b>先了解资料</b><p>项目范围 → 总体与覆盖</p></div><span aria-hidden="true">→</span>'
            '<div><b>再看业务事项</b><p>把同一业务的发现放在一起</p></div><span aria-hidden="true">→</span>'
            '<div><b>按需核对证据</b><p>账簿、银行、期末三个角度并行选看</p></div><span aria-hidden="true">→</span>'
            '<div><b>记录后续工作</b><p>列待办、判断是否拟调整、保存本人复核</p></div></div>'
            '<p class="note">这只是阅读路线。发现差异后可以回查资料；补充新资料时还需重新核实适用判断，不能把点击页面当作完成程序。</p>'
            '<h2>结果怎样关联</h2>'
            '<p>所提供资料经过规则、凭据和银行等核对，形成逐条发现；有明确业务关联的发现整理到同一事项卡。'
            '账簿核对、银行余额调节及期末反查还各自提供专项结果，供回查和选择后续程序；不要把每个页面当成一套独立审计。</p>'
            '<p class="note">这些页面是同一次计算的不同视图。切换页面不会触发新的业务计算，也不会自动完成待办、确认调整或保存正式判断。</p>'
            '<h2>五种不同关系</h2>'
            '<dl class="relationship-list">'
            '<dt>资料前提：项目范围、总体与覆盖</dt><dd>说明检查谁、哪个期间、提供了哪些记录以及检查范围。资料不完整时，不应把后面的数字相符解释为总体完整。</dd>'
            '<dt>并行核对：账簿核对、银行余额调节、期末反查</dt><dd>分别看账与账、账与银行、期末记录是否遗漏或归属错期。三者不是前一步通过才准看下一步；按事项需要选择。专项页面另有各自的待核程序。</dd>'
            '<dt>同一发现的不同视图：发现明细、业务事项</dt><dd>发现明细逐条列机器发现；业务事项按已有明确关联整理同一业务的证据。同一张应付单可能对应超额付款、缺回单、银行未清等多条发现。没有明确关联的不强行归并。</dd>'
            '<dt>工作记录：审计跟进、拟调整、执行与复核</dt><dd>审计跟进写“还要做什么”；拟调整写“可能涉及怎样的会计影响”，不代表已入账；执行与复核写“本人实际做了什么、取得何种证据、作何判断”。三者不能互相替代，也不要求每项发现都拟调整。</dd>'
            '<dt>随时查询：全量台账、口径与对账指引</dt><dd>全量台账用来回查原记录；指引用来理解金额含义与核对方法。它们是辅助入口，不是必须依次完成的阶段。</dd></dl>']
    if ENGAGEMENT_PRESENT:
        body.append('<h2>用应付单 AP01 串起来</h2><ol class="example-route">'
                    '<li>先确认项目及所提供资料范围。</li><li>进入业务事项，找到 AP01，看应付、台账净付与银行实际收付为什么不同。</li>'
                    '<li>展开该事项的发现明细，分别查看超额线索和未取得回单。</li>'
                    '<li>按需要查银行余额调节，了解尚未清算的付款与退款；再查账簿或期末资料。</li>'
                    '<li>查看应补哪些资料。只有本人实际完成核查后，才填写执行与复核；拟调整仍须另行判断，不自动过账。</li></ol>')
    body.append('<p class="banner">各视图的条数不是损失笔数；同一业务的不同金额口径不相加。页面关系与阅读顺序不改变原初判范围、真实批准或审计结论。</p>')
    return page("功能关系与阅读路线", "".join(body), back="index.html")


def page(title, body, *, breadcrumb="", back=None, filter_bar=False,
         review_version="", filter_bar_inline=False):
    parts = ["<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n"]
    parts.append("<title>%s</title>\n" % esc(title))
    parts.append("<style>\n")
    parts.append("""
@page { size: A4; margin: 12mm; }
body { font-family: "Microsoft YaHei", "PingFang SC", "SimSun", serif; color: #1f2328;
       font-size: 10.5pt; line-height: 1.55; margin: 0; padding: 0; background: #ffffff; }
h1 { font-size: 16pt; margin: 0 0 3mm 0; }
h2 { font-size: 12pt; margin: 5mm 0 2mm 0; border-left: 4px solid #8a6d3b; padding-left: 2.5mm; }
h3 { font-size: 11pt; margin: 3mm 0 1.5mm 0; }
.banner { border: 2px solid #b71c1c; background: #fff3cd; padding: 2.5mm 3.5mm; margin: 0 0 3mm 0; font-weight: 600; }
.crumbs { color: #57606a; font-size: 9.5pt; margin: 0 0 3mm 0; }
.crumbs a { color: #1f6feb; text-decoration: none; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 3mm 0; font-size: 9.5pt; }
th, td { border: 1px solid #d0d7de; padding: 1.6mm 2mm; text-align: left; vertical-align: top; }
th { background: #f6f8fa; font-weight: 600; }
tr.red td { background: #fde8e8; }
tr.yellow td { background: #fff8d6; }
tr.green td { background: #e6ffec; }
.bank-table { overflow-x: auto; }
.bank-table td { overflow-wrap: anywhere; }
.bank-total td { border-top: 2px solid #57606a; font-weight: 600; }
.badge { display: inline-block; padding: 0.4mm 2mm; border-radius: 2mm; font-size: 9pt; font-weight: 600; }
.badge.red { background: #fde8e8; color: #b71c1c; border: 1px solid #b71c1c; }
.badge.yellow { background: #fff8d6; color: #7a5b00; border: 1px solid #b58a00; }
.badge.green { background: #e6ffec; color: #1a7f37; border: 1px solid #1a7f37; }
.note { color: #57606a; font-size: 9.5pt; }
.placeholder { border: 2px dashed #8b949e; background: #f6f8fa; padding: 6mm 4mm; text-align: center; color: #57606a; margin: 2mm 0 3mm 0; }
.confirm { border: 1px solid #d0d7de; background: #fffdf3; padding: 3mm; margin: 3mm 0; }
details { margin: 2mm 0; }
summary { cursor: default; font-weight: 600; }
a { color: #1f6feb; }
.foot { margin-top: 6mm; border-top: 1px solid #d0d7de; padding-top: 2.5mm; font-size: 9pt; color: #57606a; }
.filter-bar { margin: 0 0 3mm 0; padding: 2mm 3mm; background: #f6f8fa; border: 1px solid #d0d7de; font-size: 9.5pt; }
.filter-bar select { margin-right: 4mm; }
.filter-bar input { width: 40mm; }
body.filter-abnormal tr.row:not(.abnormal) { display: none; }
body.filter-ok tr.row:not(.ok) { display: none; }
body.filter-neutral tr.row:not(.neutral) { display: none; }
body.filter-keyword tr.row:not(.match) { display: none; }
body.rvf-pending tr.row:not(.rv-pending) { display: none; }
body.rvf-match tr.row:not(.rv-match) { display: none; }
body.rvf-mismatch tr.row:not(.rv-mismatch) { display: none; }
body.rvf-needmore tr.row:not(.rv-needmore) { display: none; }
.badge.rv-match { background: #e6ffec; color: #1a7f37; border: 1px solid #1a7f37; }
.badge.rv-mismatch { background: #fde8e8; color: #b71c1c; border: 1px solid #b71c1c; }
.badge.rv-needmore { background: #fff8d6; color: #7a5b00; border: 1px solid #b58a00; }
.badge.rv-pending { background: #f6f8fa; color: #57606a; border: 1px solid #8b949e; }
.review { border: 1px solid #d0d7de; background: #fbfcfd; padding: 2.5mm 3mm; margin: 2mm 0; font-size: 9.5pt; }
.review-head { font-weight: 600; margin-bottom: 1.5mm; }
.review label { display: block; margin: 1mm 0; }
.review select, .review input { margin-left: 2mm; }
.review textarea { width: 95%; vertical-align: top; }
@media print {
  .filter-bar { display: none; }
  body.filter-abnormal tr.row, body.filter-ok tr.row, body.filter-neutral tr.row,
  body.filter-keyword tr.row,
  body.rvf-pending tr.row, body.rvf-match tr.row, body.rvf-mismatch tr.row,
  body.rvf-needmore tr.row { display: table-row !important; }
}
""")
    parts.append("""
body { padding: 18px; max-width: 1440px; margin: auto; font-size: 15px; }
table { font-size: 14px; } td { overflow-wrap: anywhere; white-space: pre-line; }
.audit-term { position: relative; text-decoration: underline dotted #64748b; text-underline-offset: 4px; cursor: help; }
.audit-term:focus { outline: 2px solid #2563eb; outline-offset: 3px; }
.audit-term:hover::after, .audit-term:focus::after { content: attr(title); position: absolute; left: 0; top: 1.7em;
 z-index: 30; width: min(320px, 70vw); padding: 10px 12px; background: #15324b; color: white;
 font-size: 14px; font-weight: normal; line-height: 1.6; white-space: normal; border-radius: 5px; box-shadow: 0 3px 10px #0003; }
.beginner-note { padding: 10px 14px; background: #eef6ff; border-left: 4px solid #397bb5; }
.audit-navigation { margin: 14px 0 20px; border: 1px solid #d8e2ec; border-radius: 8px; padding: 14px; background: #f8fafc; }
.nav-heading { display: flex; justify-content: space-between; gap: 14px; font-weight: 600; flex-wrap: wrap; }
.nav-caption { font-size: 13px; color: #526276; margin: 8px 0; }
.route-steps { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 10px; padding: 0; margin: 10px 0; list-style: none; }
.route-step { border-top: 3px solid #b8c9da; padding: 10px; background: white; border-radius: 4px; }
.route-step.current-group { border-color: #1665a7; background: #eaf3fc; }
.route-step strong { display: block; font-size: 15px; }.route-step p { font-size: 12px; color: #536477; margin: 6px 0; }
.route-step a { display: block; margin: 5px 0; } .audit-navigation a[aria-current="page"] { font-weight: 700; color: #173a59; text-decoration: none; }
.support-navigation { font-size: 13px; margin: 6px 0 0; } .support-navigation summary { cursor: pointer; }
.support-navigation div { padding: 6px 0; } .support-navigation a { display: inline-block; margin-right: 16px; }
.workbench-counts { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 12px; }
.workbench-counts a { border: 1px solid #ccdcec; border-radius: 6px; padding: 12px; background: #f2f7fc; text-decoration: none; }
.workbench-counts strong { display: block; font-size: 20px; margin-bottom: 5px; } .workbench-counts span { display: block; color: #405469; font-size: 13px; }
.relationship-flow { display: flex; gap: 10px; align-items: stretch; margin: 12px 0; } .relationship-flow div { flex: 1; padding: 14px; background: #edf5fc; border-radius: 5px; }
.relationship-flow > span { align-self: center; color: #61758a; }.relationship-flow p { font-size: 13px; margin: 5px 0; }
.relationship-list dt { font-weight: 700; margin: 16px 0 5px; } .relationship-list dd { margin-left: 0; color: #415364; }
#findings { scroll-margin-top: 20px; }.business-example summary { cursor: pointer; color: #235c89; }
@media (max-width: 900px) { .route-steps { grid-template-columns: repeat(2,minmax(0,1fr)); } .relationship-flow { flex-direction: column; } .relationship-flow > span { transform: rotate(90deg); } }
@media (max-width: 560px) { .route-steps, .workbench-counts { grid-template-columns: 1fr; } }
@media print { .audit-navigation, .beginner-note { display: none; } }

@media print { body { padding: 0; } .audit-term::after { display: none !important; } }
""")
    parts.append("</style>\n</head>\n<body data-review-version=\"%s\">\n"
                 % esc(review_version))
    parts.append("<div class=\"banner\">%s</div>\n" % esc(BANNER))
    parts.append('<p class="beginner-note">带虚线的用语可悬停查看解释，也可用键盘选中。<a href="glossary.html">打开会计与审计用语小词典</a></p>')
    parts.append(NAV_MARKER)
    if breadcrumb:
        parts.append("<div class=\"crumbs\">%s</div>\n" % breadcrumb)
    if back:
        parts.append("<p><a href=\"%s\">返回上一层</a></p>\n" % esc(back))
    if filter_bar and not filter_bar_inline:
        parts.append(FILTER_BAR + "\n")
    parts.append(body)
    if filter_bar:
        parts.append("\n<p class=\"note\">打印为全量视图，筛选仅屏幕生效。</p>\n")
    if filter_bar or review_version:
        parts.append(FILTER_SCRIPT)
    return audit_ui_zh.localize_html("".join(parts)).encode("utf-8")


def load_index(path: Path) -> dict:
    if not path.is_file():
        raise SiteError("usage", "索引不存在：%s" % path)
    try:
        index = read_json(path)
    except ValueError as exc:
        raise SiteError("content", "索引不是合法内容：%s" % exc, field="trace_index.json")
    for key in ("cases", "ledger", "vouchers", "source_rows", "meta"):
        if key not in index:
            raise SiteError("content", "索引缺少必需部分：%s" % key, field="trace_index.%s" % key)
    return index


def validate(index):
    ledger = {(row.get("ledger_type"), row.get("ledger_id")): row for row in index["ledger"]}
    vouchers = {row.get("voucher_id"): row for row in index["vouchers"]}
    sources = {(row.get("sheet"), row.get("excel_row")): row for row in index["source_rows"]}
    for case in index["cases"]:
        case_id = case.get("case_id")
        for ref in case.get("ledger_refs") or []:
            if (ref.get("ledger_type"), ref.get("ledger_id")) not in ledger:
                raise SiteError("content", "事项的账务引用无法展开：%s %s=%s"
                                % (case_id, ref.get("ledger_type"), ref.get("ledger_id")),
                                field="%s.ledger_refs.ledger_id=%s"
                                      % (case_id, ref.get("ledger_id")))
        for ref in case.get("voucher_refs") or []:
            if ref.get("voucher_id") and ref["voucher_id"] not in vouchers:
                raise SiteError("content", "事项的凭证引用无法展开：%s %s"
                                % (case_id, ref["voucher_id"]),
                                field="%s.voucher_refs.voucher_id=%s"
                                      % (case_id, ref["voucher_id"]))
        for ref in case.get("source_refs") or []:
            if (ref.get("sheet"), ref.get("excel_row")) not in sources:
                raise SiteError("content", "事项的原始表行无法展开：%s %s!%s"
                                % (case_id, ref.get("sheet"), ref.get("excel_row")),
                                field="%s.source_refs.sheet=%s"
                                      % (case_id, ref.get("sheet")))
    return ledger, vouchers, sources


def case_ledger_links(case):
    return "、".join("<a href=\"ledger-%s-%s.html\">%s %s</a>"
                    % (esc(item["ledger_type"]), esc(item["ledger_id"]),
                       esc(LEDGER_TYPE_LABEL.get(item["ledger_type"], "账务")),
                       esc(item["ledger_id"]))
                    for item in case.get("ledger_refs") or []) or "—"


def case_voucher_links(case):
    items = []
    for ref in case.get("voucher_refs") or []:
        if ref.get("voucher_id"):
            items.append("<a href=\"voucher-%s.html\">%s %s</a>"
                         % (esc(ref["voucher_id"]),
                            esc(VOUCHER_TYPE_LABEL.get(ref.get("voucher_type"), "凭证")),
                            esc(ref["voucher_id"])))
        else:
            items.append("<span class=\"badge red\">未取得</span> %s"
                         % esc(VOUCHER_TYPE_LABEL.get(ref.get("voucher_type"), "凭证")))
    return "、".join(items) or "—"


def list_status_class(status):
    if status in ("存在差异", "未取得", "未取得凭证"):
        return "abnormal"
    if status == "已核对一致":
        return "ok"
    return "neutral"


def render_list_page(title, headers, rows, page_index, total_pages, base_name, note,
                     review_version=""):
    chunk = rows[page_index * CASES_PER_PAGE:(page_index + 1) * CASES_PER_PAGE]
    name = base_name + ".html" if page_index == 0 else base_name + "-%d.html" % (page_index + 1)
    body = ["<h1>%s</h1>\n" % esc(title)]
    body.append("<p class=\"note\">%s；共 %d 行，本页 %d 行。</p>\n"
                % (esc(note), len(rows), len(chunk)))
    body.append(legend_html())
    all_headers = list(headers) + [HUMAN_REVIEW, HUMAN_ENTRY]
    body.append("<table><thead><tr>%s</tr></thead><tbody>\n"
                % "".join("<th>%s</th>" % esc(item) for item in all_headers))
    for row in chunk:
        cells = row.get("cells") or []
        classes = "row " + row.get("class", "")
        review = row.get("review") or {}
        token = REVIEW_TOKEN.get(review.get("status") or "待审阅", "pending")
        classes = classes + " rv-" + token
        query = row.get("text", "")
        detail = ("<details><summary>人工审阅录入</summary>%s</details>"
                  % review_block(row.get("record_id", ""),
                                 row.get("record_type", "case"), review))
        body.append("<tr class=\"%s\" data-text=\"%s\">%s%s%s</tr>\n"
                    % (classes, esc(query),
                       "".join("<td>%s</td>" % cell for cell in cells),
                       "<td>%s</td>" % review_badge(review),
                       "<td>%s</td>" % detail))
    body.append("</tbody></table>\n")
    nav = []
    if page_index > 0:
        nav.append("<a href=\"%s\">上一页</a>"
                   % (base_name + ".html" if page_index == 1
                      else base_name + "-%d.html" % page_index))
    for number in range(1, total_pages + 1):
        label = base_name + ".html" if number == 1 else base_name + "-%d.html" % number
        nav.append("<a href=\"%s\">%d</a>" % (label, number))
    if page_index + 1 < total_pages:
        nav.append("<a href=\"%s-%d.html\">下一页</a>" % (base_name, page_index + 2))
    nav.append("<a href=\"index.html\">问题清单</a>")
    body.append("<p class=\"foot\">%s</p>\n" % " · ".join(nav))
    return name, page(title, "".join(body),
                      breadcrumb="<a href=\"index.html\">问题清单</a> › %s" % esc(title),
                      back="index.html", filter_bar=True,
                      review_version=review_version)


def render_index_pages(index):
    cases = index["cases"]
    pages = []
    total_pages = max(1, (len(cases) + CASES_PER_PAGE - 1) // CASES_PER_PAGE)
    for page_index in range(total_pages):
        chunk = cases[page_index * CASES_PER_PAGE:(page_index + 1) * CASES_PER_PAGE]
        name = "index.html" if page_index == 0 else "index-%d.html" % (page_index + 1)
        rows = []
        for case in chunk:
            case_id = case["case_id"]
            severity = case.get("severity", "yellow")
            amounts = case.get("amounts") or []
            primary = amounts[-1] if amounts else None
            if case.get("rule_id") == "R02":
                primary = next((item for item in amounts if item.get("label") == "净付款超额"), primary)
            amount_html = "<a href=\"case-%s.html\">%s</a>" % (
                esc(case_id), esc(money(primary.get("cents")))) if primary else "—"
            filter_class = "ok" if severity == "green" else "abnormal"
            rv_status = (case.get("review") or {}).get("status") or "待审阅"
            rv_class = "rv-" + REVIEW_TOKEN.get(rv_status, "pending")
            rows.append(
                "<tr class=\"row %s %s %s\" data-text=\"%s\"><td>%s</td>"
                "<td><a href=\"case-%s.html\">%s</a></td>"
                "<td><span class=\"badge %s\">%s</span></td><td>%s</td>"
                "<td>%s</td><td><a href=\"compare-%s.html\">逐格比对</a></td></tr>\n" % (
                    esc(severity), filter_class, rv_class,
                    esc("%s %s" % (case_id, case.get("title", ""))),
                    esc(case_id), esc(case_id), esc(case.get("title")),
                    esc(severity), esc(SEVERITY_LABEL.get(severity, "差异")),
                    amount_html, review_badge(case.get("review")), esc(case_id)))
        body = ["<h1>审计工作台</h1>\n"]
        if type(index.get("engagement")) is dict:
            body.append(engagement_home(index))
        body.append('<section id="findings"><h2>发现明细（逐条查看原问题清单）</h2>'+FILTER_BAR)
        body.append("<p class=\"note\">共 %d 条事项，本页 %d 条；红=差异/未取得，黄=待核查线索，绿=已核对一致。</p>\n"
                    % (len(cases), len(chunk)))
        body.append(legend_html())
        body.append("<table><thead><tr><th>编号</th><th>事项</th><th>%s</th>"
                    "<th>本条涉及金额</th><th>%s</th><th>查看</th></tr></thead><tbody>\n"
                    % (esc(MACHINE_RESULT), esc(HUMAN_REVIEW)))
        body.extend(rows)
        body.append("</tbody></table></section>\n")
        nav = []
        if page_index > 0:
            nav.append("<a href=\"%s\">上一页</a>"
                       % ("index.html" if page_index == 1 else "index-%d.html" % page_index))
        for number in range(1, total_pages + 1):
            label = "index.html" if number == 1 else "index-%d.html" % number
            nav.append("<a href=\"%s\">%d</a>" % (label, number))
        if page_index + 1 < total_pages:
            nav.append("<a href=\"index-%d.html\">下一页</a>" % (page_index + 2))
        body.append("<p class=\"foot\">%s</p>\n" % " · ".join(nav))
        pages.append((name, page("审计工作台", "".join(body), back=None,
                                 filter_bar=True, filter_bar_inline=True,
                                 review_version=(index["meta"].get("source_identity") or {})
                                 .get("sha256", "")[:12])))
    return pages, total_pages


def render_case_page(case, prev_case, next_case, review_version=""):
    case_id = case["case_id"]
    severity = case.get("severity", "yellow")
    body = ["<h1>%s</h1>\n" % esc(case.get("title"))]
    body.append("<p>标记：<span class=\"badge %s\">%s</span></p>\n"
                % (esc(severity), esc(SEVERITY_LABEL.get(severity, "差异"))))
    if case.get("amounts"):
        body.append("<h2>金额</h2>\n<table><thead><tr><th>项目</th><th>金额</th></tr></thead><tbody>\n")
        for item in case["amounts"]:
            body.append("<tr><td>%s</td><td>%s</td></tr>\n"
                        % (esc(item.get("label")), esc(money(item.get("cents")))))
        body.append("</tbody></table>\n")
    if case.get("evidence_blocks"):
        body.append("<h2>差异原因</h2>\n<ul>\n")
        for block in case["evidence_blocks"]:
            detail = []
            for key in ("field", "actual", "expected", "classification"):
                if key in block:
                    detail.append("%s：%s" % (audit_ui_zh.label(key), audit_ui_zh.text(block[key], key)))
            body.append("<li>%s：%s</li>\n" % (esc(block.get("source")),
                                               esc("；".join(detail)) if detail else "—"))
        body.append("</ul>\n")
    body.append("<h2>涉及账务</h2>\n<p>%s</p>\n" % case_ledger_links(case))
    body.append("<h2>凭证清单</h2>\n<p>%s</p>\n" % case_voucher_links(case))
    if case.get("source_refs"):
        items = []
        for ref in case["source_refs"]:
            items.append("<a href=\"source-%s-%s.html\">%s!%s</a>"
                         % (esc(ref.get("sheet")), esc(ref.get("excel_row")),
                            esc(SHEET_LABEL.get(ref.get("sheet"), "原表")),
                            esc(ref.get("excel_row"))))
        body.append("<h2>原始表行</h2>\n<p>%s</p>\n" % "、".join(items))
    if case.get("image_placeholders"):
        body.append("<h2>凭证影像</h2>\n")
        for placeholder in case["image_placeholders"]:
            body.append("<div class=\"placeholder\">%s<br>预留：单号 / 日期 / 金额<br>%s</div>\n"
                        % (esc(IMAGE_TEXT), esc(placeholder.get("label"))))
    body.append("<h2>下一步</h2>\n<p>请审计人员核对差异原因、取得或补正相关凭证，并填写核对结论。</p>\n")
    body.append("<div class=\"confirm\"><strong>核对结论：%s</strong></div>\n" % esc(CONFIRM_TEXT))
    body.append(review_block(case["case_id"], "case", case.get("review")))
    nav = []
    if prev_case:
        nav.append("<a href=\"case-%s.html\">上一事项</a>" % esc(prev_case["case_id"]))
    nav.append("<a href=\"index.html\">问题清单</a>")
    if next_case:
        nav.append("<a href=\"case-%s.html\">下一事项</a>" % esc(next_case["case_id"]))
    body.append("<p class=\"foot\">%s · <a href=\"compare-%s.html\">逐格比对版</a></p>\n"
                % (" · ".join(nav), esc(case_id)))
    breadcrumb = "<a href=\"index.html\">问题清单</a> › 事项 %s" % esc(case_id)
    return page(case.get("title", "事项"), "".join(body), breadcrumb=breadcrumb,
                back="index.html", review_version=review_version)


def render_compare_page(case, ledger, vouchers, sources):
    case_id = case["case_id"]
    body = ["<h1>逐格比对：%s</h1>\n" % esc(case.get("title"))]
    body.append("<div><strong>核对结论：%s</strong></div>\n" % esc(CONFIRM_TEXT))
    body.append("<h2>线索</h2>\n<details open><summary>金额与差异原因</summary>\n")
    if case.get("amounts"):
        body.append("<table><thead><tr><th>项目</th><th>金额</th></tr></thead><tbody>\n")
        for item in case["amounts"]:
            body.append("<tr><td>%s</td><td>%s</td></tr>\n"
                        % (esc(item.get("label")), esc(money(item.get("cents")))))
        body.append("</tbody></table>\n")
    body.append("<p>%s</p>\n</details>\n" % esc(case.get("title")))
    body.append("<h2>账务行</h2>\n")
    for ref in case.get("ledger_refs") or []:
        row = ledger.get((ref.get("ledger_type"), ref.get("ledger_id")))
        if row is None:
            continue
        body.append("<details open><summary>%s %s</summary>\n"
                    % (esc(LEDGER_TYPE_LABEL.get(ref.get("ledger_type"), "账务")),
                       esc(ref.get("ledger_id"))))
        body.append(ledger_fields_table(row))
        body.append("</details>\n")
    body.append("<h2>凭证字段</h2>\n")
    for ref in case.get("voucher_refs") or []:
        if ref.get("voucher_id") and ref["voucher_id"] in vouchers:
            entry = vouchers[ref["voucher_id"]]
            body.append("<details open><summary>%s %s</summary>\n"
                        % (esc(VOUCHER_TYPE_LABEL.get(ref.get("voucher_type"), "凭证")),
                           esc(ref["voucher_id"])))
            body.append(voucher_fields_table(entry))
            body.append("</details>\n")
        else:
            body.append("<details open><summary>未取得 %s</summary>\n"
                        "<div class=\"placeholder\">%s<br>预留：单号 / 日期 / 金额</div>\n</details>\n"
                        % (esc(ref.get("voucher_type")), esc(IMAGE_TEXT)))
    body.append("<h2>原始表行</h2>\n")
    for ref in case.get("source_refs") or []:
        row = sources.get((ref.get("sheet"), ref.get("excel_row")))
        if row is None:
            continue
        body.append("<details open><summary>%s 第 %s 行</summary>\n"
                    % (esc(SHEET_LABEL.get(ref.get("sheet"), "原表")),
                       esc(ref.get("excel_row"))))
        body.append(source_cells_table(row))
        body.append("</details>\n")
    body.append("<p class=\"foot\"><a href=\"case-%s.html\">返回事项</a> · "
                "<a href=\"index.html\">问题清单</a></p>\n" % esc(case_id))
    return page("逐格比对 %s" % case_id, "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 事项 %s › 逐格比对"
                           % esc(case_id), back="case-%s.html" % esc(case_id))


def ledger_fields_table(row):
    parts = ["<table><thead><tr><th>项目</th><th>值</th></tr></thead><tbody>\n"]
    for field, value in row.get("fields", {}).items():
        parts.append("<tr><td>%s</td><td>%s</td></tr>\n"
                     % (esc(field_label(field, LEDGER_FIELD_LABEL)),
                        esc(value_text(field, value))))
    parts.append("</tbody></table>\n")
    source = row.get("source") or {}
    parts.append("<p class=\"note\">来源工作表：%s</p>\n"
                 % esc(SHEET_LABEL.get(source.get("sheet"), "原表")))
    return "".join(parts)


def voucher_fields_table(entry):
    parts = ["<table><thead><tr><th>项目</th><th>值</th></tr></thead><tbody>\n"]
    for field, value in entry.get("fields", {}).items():
        parts.append("<tr><td>%s</td><td>%s</td></tr>\n"
                     % (esc(field_label(field, VOUCHER_FIELD_LABEL)),
                        esc(value_text(field, value))))
    parts.append("</tbody></table>\n")
    parts.append("<div class=\"placeholder\">%s<br>预留：单号 / 日期 / 金额</div>\n"
                 % esc(IMAGE_TEXT))
    parts.append("<p class=\"note\">来源：<a href=\"records.html\">资料接收记录</a></p>\n")
    return "".join(parts)


def source_cells_table(row):
    columns = sorted((row.get("cells") or {}).keys())
    parts = ["<table><thead><tr><th>列</th><th>原值</th><th>整理值</th></tr></thead><tbody>\n"]
    for column in columns:
        cell = row["cells"][column]
        parts.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>\n"
                     % (esc(column), esc(cell.get("raw_value")),
                        esc(cell.get("standard_value"))))
    parts.append("</tbody></table>\n")
    return "".join(parts)


def find_source_row(row, sources):
    sheet = (row.get("source") or {}).get("sheet")
    ledger_type = row.get("ledger_type")
    target = row.get("ledger_id")
    id_column = {"AP": "A", "PAYMENT": "A", "REFUND": "A",
                 "ALLOCATION": "A"}.get(ledger_type)
    primary, fallback = [], []
    for key in sorted(sources):
        if key[0] != sheet or key[1] is None:
            continue
        cells = sources[key].get("cells") or {}
        if id_column and id_column in cells:
            value = cells[id_column].get("standard_value")
            if value is None:
                value = cells[id_column].get("raw_value")
            if str(value) == str(target):
                primary.append(sources[key])
                continue
        for cell in cells.values():
            if str(cell.get("standard_value")) == str(target) \
                    or str(cell.get("raw_value")) == str(target):
                fallback.append(sources[key])
                break
    if len(primary) == 1:
        return primary[0]
    if not primary and len(fallback) == 1:
        return fallback[0]
    return None


def render_ledger_page(row, sources, review_version="", business_id=None):
    body = ["<h1>账务行 %s</h1>\n" % esc(row.get("ledger_id"))]
    body.append("<p>类型：%s；机器核对结果（程序）：%s</p>\n"
                % (esc(LEDGER_TYPE_LABEL.get(row.get("ledger_type"), "账务")),
                   esc(display_status(row.get("status")))))
    body.append(legend_html())
    body.append(review_block(row.get("ledger_id"), "ledger", row.get("review")))
    if business_id:
        body.append("<p><a href=\"business-%s.html\">业务勾稽底稿（管理口径）</a></p>\n"
                    % esc(business_id))
    body.append(ledger_fields_table(row))
    source_row = find_source_row(row, sources)
    if source_row is not None:
        body.append("<h2>来源</h2>\n")
        body.append(source_cells_table(source_row))
        body.append("<p><a href=\"source-%s-%s.html\">查看原始表行（%s 第 %s 行）</a></p>\n"
                    % (esc(source_row.get("sheet")), esc(source_row.get("excel_row")),
                       esc(SHEET_LABEL.get(source_row.get("sheet"), "原表")),
                       esc(source_row.get("excel_row"))))
    else:
        source = row.get("source") or {}
        body.append("<p class=\"note\">来源工作表：%s；逐行逐列原值见原始表行页。</p>\n"
                    % esc(SHEET_LABEL.get(source.get("sheet"), "原表")))
    body.append("<p class=\"foot\"><a href=\"index.html\">问题清单</a></p>\n")
    return page("账务行 %s" % row.get("ledger_id"), "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 账务行 %s"
                           % esc(row.get("ledger_id")), back="index.html",
                review_version=review_version)


def render_voucher_page(entry, review_version=""):
    body = ["<h1>凭证 %s</h1>\n" % esc(entry.get("voucher_id"))]
    body.append("<p>类型：%s；机器核对结果（程序）：%s</p>\n"
                % (esc(VOUCHER_TYPE_LABEL.get(entry.get("voucher_type"), "凭证")),
                   esc(entry.get("status", "已取得"))))
    body.append(legend_html())
    body.append(review_block(entry.get("voucher_id"), "voucher", entry.get("review")))
    body.append(voucher_fields_table(entry))
    body.append("<p class=\"foot\"><a href=\"records.html\">资料接收记录</a> · "
                "<a href=\"index.html\">问题清单</a></p>\n")
    return page("凭证 %s" % entry.get("voucher_id"), "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 凭证 %s"
                           % esc(entry.get("voucher_id")), back="index.html",
                review_version=review_version)


def render_source_page(row, involved=False, review_version=""):
    body = ["<h1>原始表行 %s 第 %s 行</h1>\n"
            % (esc(SHEET_LABEL.get(row.get("sheet"), "原表")), esc(row.get("excel_row")))]
    body.append("<p>机器核对结果（程序）：%s</p>\n"
                % esc("已涉及（已纳入逐项核对）" if involved else NOT_INCLUDED))
    record_id = "%s!%s" % (row.get("sheet"), row.get("excel_row"))
    body.append(review_block(record_id, "source", row.get("review")))
    body.append(source_cells_table(row))
    body.append("<p><a href=\"records.html\">打开原始 Excel 文件（见资料接收记录）</a></p>\n")
    body.append("<p class=\"foot\"><a href=\"index.html\">问题清单</a></p>\n")
    return page("原始表行 %s!%s" % (row.get("sheet"), row.get("excel_row")), "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 原始表行 %s 第 %s 行"
                           % (esc(SHEET_LABEL.get(row.get("sheet"), "原表")),
                              esc(row.get("excel_row"))), back="index.html",
                review_version=review_version)


def render_records_page(index):
    meta = index.get("meta") or {}
    body = ["<h1>资料接收记录</h1>\n"]
    body.append("<table><thead><tr><th>项目</th><th>内容</th></tr></thead><tbody>\n")
    body.append("<tr><td>批次</td><td>%s</td></tr>\n" % esc(meta.get("batch_id")))
    entity = meta.get("entity") or {}
    period = entity.get("period") or {}
    body.append("<tr><td>实体</td><td>%s</td></tr>\n" % esc(entity.get("company")))
    body.append("<tr><td>期间</td><td>%s 至 %s</td></tr>\n"
                % (esc(period.get("period_start")), esc(period.get("period_end"))))
    body.append("<tr><td>截止日</td><td>%s</td></tr>\n" % esc(entity.get("cutoff_date")))
    body.append("<tr><td>资料名称</td><td>合成采购付款数据（应付、付款/退款、分摊及凭证）</td></tr>\n")
    body.append("<tr><td>份数</td><td>账务四类、凭证五类（发票、合同、银行回单、审批单、入库单）</td></tr>\n")
    body.append("<tr><td>事项总数</td><td>%s</td></tr>\n" % esc(meta.get("cases_total")))
    body.append("<tr><td>接收日期</td><td>见资料接收记录</td></tr>\n")
    body.append("</tbody></table>\n")
    body.append("<p class=\"note\">资料版本以资料接收记录为准；本页只作演示说明，不替代原始资料。</p>\n")
    body.append("<p class=\"foot\"><a href=\"index.html\">问题清单</a></p>\n")
    return page("资料接收记录", "".join(body), breadcrumb="<a href=\"index.html\">问题清单</a> › 资料接收记录",
                back="index.html")




MANAGEMENT_DECL = ("本页为管理口径的业务勾稽，不是会计分录；借贷方向仅用于说明余额方向，"
                   "未做试算平衡。")
GAP_DECL = ("本样本没有记账凭证的借贷分录、总账/明细账（三栏式发生额与余额）、科目余额表，"
            "因此不做“有借必有贷、借贷必相等”、试算平衡、总账↔明细账、科目余额表↔报表等"
            "账账/账表核对；这些需要新增输入后另卡实施。")


def gap_declaration():
    if GL_PRESENT:
        return ("业务勾稽底稿属于管理口径。合成记账凭证、总账、明细账、科目余额表与报表"
                "的机器核对另见“借贷核对”。资料之间相符不证明交易真实、完整或会计处理恰当；"
                "银行调节后的相等也不替代逐项取证和人工审阅。")
    return GAP_DECL


def supplier_name(supplier_id, sources):
    for key in sorted(sources):
        if key[0] != "suppliers":
            continue
        cells = sources[key].get("cells") or {}
        first = cells.get("A") or {}
        value = first.get("standard_value")
        if value is None:
            value = first.get("raw_value")
        if str(value) == str(supplier_id):
            second = cells.get("B") or {}
            name = second.get("standard_value")
            if name is None:
                name = second.get("raw_value")
            return str(name) if name else ""
    return ""


def pick_voucher(vouchers, voucher_type, amount, used=None):
    used = used if used is not None else set()
    for voucher_id in sorted(vouchers):
        if voucher_id in used:
            continue
        entry = vouchers[voucher_id]
        if entry.get("voucher_type") != voucher_type:
            continue
        fields = entry.get("fields") or {}
        value = fields.get("total_cents")
        if value is None:
            value = fields.get("amount_cents")
        if amount is None or value == amount:
            return entry
    return None


def voucher_row(label, entry, expected, link=True):
    if entry is None:
        return ("<tr class=\"abnormal\"><td>%s</td><td>未取得</td>"
                "<td>未取得凭证</td><td>—</td><td>—</td></tr>\n" % esc(label))
    fields = entry.get("fields") or {}
    value = fields.get("total_cents")
    if value is None:
        value = fields.get("amount_cents")
    match = "一致" if value == expected else "不一致"
    voucher_id = entry.get("voucher_id")
    link_html = ("<a href=\"voucher-%s.html\">%s</a>" % (esc(voucher_id), esc(voucher_id))
                 if link else esc(voucher_id))
    return ("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>\n"
            % (esc(label), link_html, esc(entry.get("status", "已取得")), esc(match),
               "<a href=\"voucher-%s.html\">查看</a>" % esc(voucher_id)))


def render_guide_page():
    body = ["<h1>口径与对账指引</h1>\n"]
    body.append("<p class=\"note\">本页说明本样本对什么、怎么对，以及哪些没有做。"
                "页面只读展示既有合成证据，不构成审计结论。</p>\n")
    body.append("<h2>业务链条</h2>\n<ol>\n")
    for step in ("供应商", "应付单", "发票 / 合同 / 入库单（凭证）", "付款", "分摊（核销到应付单）",
                 "退款", "银行流水"):
        body.append("<li>%s</li>\n" % esc(step))
    body.append("</ol>\n")
    body.append("<h2>对账路径</h2>\n")
    body.append("<table><thead><tr><th>对账关系</th><th>对应资料</th><th>本样本状态</th></tr></thead><tbody>\n")
    for relation, materials, status in (
            ("应付 ↔ 发票 / 合同 / 入库单", "应付单、发票、合同、入库单", "已做逐项核对"),
            ("付款 ↔ 审批单 / 回单", "付款主表、审批单、银行回单", "已做逐项核对"),
            ("退款 ↔ 回单", "退款主表、银行回单", "已做逐项核对"),
            ("付款 / 退款 ↔ 银行流水", "付款/退款主表、银行回单", "已做账实核对"),
            ("分摊 = 付款与应付之间的核销桥", "分摊明细", "仅金额勾稽（未纳入逐项核对）")):
        body.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>\n"
                    % (esc(relation), esc(materials), esc(status)))
    body.append("</tbody></table>\n")
    if GL_PRESENT:
        body.append("<h2>银行未达账项怎么处理</h2>\n"
                    "<p>打开<a href=\"gl-bank.html\">银行余额调节表</a>，先核实双方期末余额与期间连续性，"
                    "再分别列示银行已收、银行已付、企业已收、企业已付四类未达。"
                    "银行侧未入账事项应取得回单、费用或利息依据并核实是否需入账；"
                    "企业侧时间差应追查期后流水、长期未清和截止。调后相等仅是金额关系，"
                    "不能代替逐项解释、取证或审计结论。</p>\n")
    body.append("<h2>三步走</h2>\n<ol>\n")
    for step in ("先看问题清单，确认待核查事项与金额。",
                 "看事实底稿（业务勾稽底稿与全量清单）的来源行，核对原始表行与凭证。",
                 "对账证（凭证是否取得、金额是否一致）与账实（付款/退款与银行流水）。"):
        body.append("<li>%s</li>\n" % esc(step))
    body.append("</ol>\n")
    body.append("<h2>“未纳入逐项核对（仅金额勾稽）”是什么意思</h2>\n")
    body.append("<p>分摊行是付款与应付之间的核销桥梁。当前账证/账实逐项核对"
                "<strong>不单独覆盖</strong>分摊行，只用它做金额勾稽；"
                "这既不是“没问题”，也不是“有问题”，需要审计人员结合业务判断。</p>\n")
    body.append("<h2>口径与限制</h2>\n<p>%s</p>\n" % esc(gap_declaration()))
    body.append("<h2>入口</h2>\n<p><a href=\"index.html\">问题清单</a> · "
                "<a href=\"all-ledger.html\">全量台账</a> · "
                "<a href=\"all-vouchers.html\">全量凭证</a> · "
                "<a href=\"all-source.html\">全量原始表行</a> · "
                "<a href=\"records.html\">资料接收记录</a></p>\n")
    body.append("<p class=\"foot\"><a href=\"index.html\">返回问题清单</a></p>\n")
    return page("口径与对账指引", "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 口径与对账指引",
                back="index.html")


def render_business_page(ap_row, ledger, vouchers, sources, review_version=""):
    fields = ap_row.get("fields") or {}
    ap_id = ap_row.get("ledger_id")
    supplier_id = fields.get("supplier_id")
    name = supplier_name(supplier_id, sources)
    supplier_text = "%s%s" % (supplier_id, "（%s）" % name if name else "")
    amount = fields.get("payable_amount_cents")
    body = ["<h1>业务勾稽底稿（管理口径）：应付单 %s</h1>\n" % esc(ap_id)]
    body.append("<p class=\"note\">%s</p>\n" % esc(MANAGEMENT_DECL))
    body.append("<h2>应付单</h2>\n")
    body.append("<table><thead><tr><th>供应商</th><th>日期</th><th>金额</th></tr></thead><tbody>\n")
    body.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>\n"
                % (esc(supplier_text), esc(fields.get("ap_date")), esc(money2(amount))))
    body.append("</tbody></table>\n")
    allocations = [row for key, row in sorted(ledger.items())
                   if row.get("ledger_type") == "ALLOCATION"
                   and (row.get("fields") or {}).get("ap_id") == ap_id]
    payment_ids = []
    for row in allocations:
        payment_id = (row.get("fields") or {}).get("payment_id")
        if payment_id and payment_id not in payment_ids:
            payment_ids.append(payment_id)
    payments = []
    for payment_id in payment_ids:
        row = ledger.get(("PAYMENT", payment_id)) or ledger.get(("REFUND", payment_id))
        if row is not None:
            payments.append(row)
    paid_rows = [row for row in payments
                 if (row.get("fields") or {}).get("transaction_type") == "PAY"]
    refund_rows = [row for row in payments
                   if (row.get("fields") or {}).get("transaction_type") == "REFUND"]
    paid_total = sum((row.get("fields") or {}).get("amount_cents") or 0 for row in paid_rows)
    refund_total = sum((row.get("fields") or {}).get("amount_cents") or 0 for row in refund_rows)
    payable_total = amount or 0
    balance = paid_total - payable_total - refund_total
    used = set()
    invoice = pick_voucher(vouchers, "INVOICE", amount)
    if invoice:
        used.add(invoice["voucher_id"])
    contract = pick_voucher(vouchers, "CONTRACT", amount)
    if contract:
        used.add(contract["voucher_id"])
    goods = pick_voucher(vouchers, "GOODS_RECEIPT", amount)
    if goods:
        used.add(goods["voucher_id"])
    approvals = []
    for row in paid_rows:
        payment_id = (row.get("fields") or {}).get("payment_id")
        for voucher_id in sorted(vouchers):
            entry = vouchers[voucher_id]
            if entry.get("voucher_type") == "APPROVAL" \
                    and (entry.get("fields") or {}).get("payment_id") == payment_id:
                approvals.append(entry)
                break
    receipts = []
    for row in payments:
        value = (row.get("fields") or {}).get("amount_cents")
        entry = pick_voucher(vouchers, "BANK_RECEIPT", value, used)
        if entry is not None:
            used.add(entry["voucher_id"])
        receipts.append((row, entry))
    body.append("<h2>关联凭证</h2>\n")
    body.append("<table><thead><tr><th>凭证类型</th><th>凭证编号</th><th>状态</th>"
                "<th>金额是否一致</th><th>查看</th></tr></thead><tbody>\n")
    body.append(voucher_row("发票（应付单 %s）" % ap_id, invoice, amount))
    body.append(voucher_row("合同（应付单 %s）" % ap_id, contract, amount))
    body.append(voucher_row("入库单（应付单 %s）" % ap_id, goods, amount))
    body.append("</tbody></table>\n")
    body.append("<h2>付款与退款</h2>\n")
    body.append("<table><thead><tr><th>类型</th><th>编号</th><th>日期</th><th>金额</th>"
                "<th>说明（这笔是什么）</th><th>查看</th></tr></thead><tbody>\n")
    for row in payments:
        row_fields = row.get("fields") or {}
        row_type = row.get("ledger_type")
        label = "付款" if row_type == "PAYMENT" else "退款"
        body.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                    "<td>%s</td><td><a href=\"ledger-%s-%s.html\">查看</a></td></tr>\n"
                    % (esc(label), esc(row.get("ledger_id")), esc(row_fields.get("payment_date")),
                       esc(money2(row_fields.get("amount_cents"))),
                       esc("%s %s 对应应付单 %s" % (label, row.get("ledger_id"), ap_id)),
                       esc(row_type), esc(row.get("ledger_id"))))
    body.append("</tbody></table>\n")
    body.append("<h2>分摊（核销）</h2>\n")
    body.append("<table><thead><tr><th>分摊编号</th><th>付款/退款</th><th>应付单</th>"
                "<th>金额</th><th>说明（这笔是什么）</th><th>查看</th></tr></thead><tbody>\n")
    for row in allocations:
        row_fields = row.get("fields") or {}
        body.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                    "<td>%s</td><td><a href=\"ledger-ALLOCATION-%s.html\">查看</a></td></tr>\n"
                    % (esc(row.get("ledger_id")), esc(row_fields.get("payment_id")),
                       esc(row_fields.get("ap_id")),
                       esc(money2(row_fields.get("allocated_amount_cents"))),
                       esc("%s %s 核销应付 %s" % ("退款" if str(row_fields.get("payment_id", "")).startswith("R") else "付款",
                                                 row_fields.get("payment_id"), ap_id)),
                       esc(row.get("ledger_id"))))
    body.append("</tbody></table>\n")
    body.append("<p class=\"note\">分摊行是付款与应付之间的核销桥梁，当前账证/账实逐项核对不单独覆盖它，只用它做金额勾稽（未纳入逐项核对，仅金额勾稽）。</p>\n")
    body.append("<h2>三栏式勾稽（管理口径，数取自索引）</h2>\n")
    body.append("<table><thead><tr><th>项目</th><th>方向</th><th>金额</th></tr></thead><tbody>\n")
    body.append("<tr><td>应付确认</td><td>贷方</td><td>%s</td></tr>\n" % esc(money2(payable_total)))
    body.append("<tr><td>付款</td><td>借方</td><td>%s</td></tr>\n" % esc(money2(paid_total)))
    body.append("<tr><td>退款</td><td>贷方</td><td>%s</td></tr>\n" % esc(money2(refund_total)))
    body.append("<tr><td>余额</td><td>%s</td><td>%s</td></tr>\n"
                % (esc("借方" if balance >= 0 else "贷方"), esc(money2(abs(balance)))))
    body.append("</tbody></table>\n")
    body.append("<p class=\"note\">%s</p>\n" % esc(MANAGEMENT_DECL))
    by_supplier = {}
    for key, row in sorted(ledger.items()):
        row_fields = row.get("fields") or {}
        row_type = row.get("ledger_type")
        if row_type == "AP":
            target = row_fields.get("supplier_id")
        elif row_type in ("PAYMENT", "REFUND"):
            target = row_fields.get("payee_supplier_id")
        else:
            continue
        bucket = by_supplier.setdefault(target, {"payable": 0, "paid": 0, "refund": 0})
        value = row_fields.get("amount_cents") or 0
        if row_type == "AP":
            value = row_fields.get("payable_amount_cents") or 0
            bucket["payable"] += value
        elif row_fields.get("transaction_type") == "REFUND":
            bucket["refund"] += value
        else:
            bucket["paid"] += value
    body.append("<h2>明细表（按供应商）</h2>\n")
    body.append("<table><thead><tr><th>供应商</th><th>应付</th><th>已付</th><th>退款</th>"
                "<th>净付</th><th>余额</th></tr></thead><tbody>\n")
    debit_hint = False
    for target in sorted(by_supplier, key=lambda item: str(item)):
        bucket = by_supplier[target]
        net = bucket["paid"] - bucket["refund"]
        residual = bucket["paid"] - bucket["payable"] - bucket["refund"]
        direction = "借方" if residual >= 0 else "贷方"
        if residual > 0:
            debit_hint = True
        label = "%s%s" % (target, "（%s）" % supplier_name(target, sources)
                          if supplier_name(target, sources) else "")
        body.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                    "<td>%s %s</td></tr>\n"
                    % (esc(label), esc(money2(bucket["payable"])), esc(money2(bucket["paid"])),
                       esc(money2(bucket["refund"])), esc(money2(net)),
                       esc(direction), esc(money2(abs(residual)))))
    body.append("</tbody></table>\n")
    if debit_hint:
        body.append("<p class=\"note\">审计提示：应付出现借方余额，通常意味着多付或预付，"
                    "需查明原因并考虑重分类（审计实务对应付账款明细表借方余额的分析）。</p>\n")
    body.append("<h2>凭证抽查（账证底稿）</h2>\n")
    body.append("<table><thead><tr><th>抽查对象</th><th>凭证编号</th><th>状态</th>"
                "<th>金额是否一致</th><th>查看</th></tr></thead><tbody>\n")
    for row in paid_rows:
        payment_id = (row.get("fields") or {}).get("payment_id")
        value = (row.get("fields") or {}).get("amount_cents")
        entry = None
        for candidate in approvals:
            if (candidate.get("fields") or {}).get("payment_id") == payment_id:
                entry = candidate
                break
        body.append(voucher_row("审批单（付款 %s）" % payment_id, entry, value))
    for row, entry in receipts:
        value = (row.get("fields") or {}).get("amount_cents")
        label = "%s（%s %s）" % ("回单", "退款" if row.get("ledger_type") == "REFUND" else "付款",
                                row.get("ledger_id"))
        body.append(voucher_row(label, entry, value))
    body.append("</tbody></table>\n")
    body.append("<h2>口径与限制</h2>\n<p>%s</p>\n" % esc(gap_declaration()))
    if GL_PRESENT:
        body.append("<p><a href=\"gl-journal.html\">查看记账凭证</a> · "
                    "<a href=\"gl-trial-balance.html\">借贷核对</a></p>\n")
    body.append("<p class=\"foot\"><a href=\"all-ledger.html\">全量台账</a> · "
                "<a href=\"all-vouchers.html\">全量凭证</a> · "
                "<a href=\"all-source.html\">全量原始表行</a> · "
                "<a href=\"index.html\">问题清单</a> · "
                "<a href=\"guide.html\">口径与对账指引</a></p>\n")
    return page("业务勾稽底稿 %s" % ap_id, "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 业务勾稽底稿 %s" % esc(ap_id),
                back="index.html", review_version=review_version)



def gl_accounts(gl):
    return {item.get("code"): item for item in
            (gl.get("chart_of_accounts") or {}).get("accounts") or []}


def gl_money(cents):
    return money2(cents)


def render_gl_trial_page(gl, version):
    accounts = gl_accounts(gl)
    trial = gl.get("trial_balance") or {}
    body = ["<h1>科目余额表</h1>\n"]
    body.append("<p class=\"note\">数字取自索引的 GL 节，不重算；借贷分列，应付借方余额高亮。</p>\n")
    body.append("<table><thead><tr><th>科目</th><th>期初借</th><th>期初贷</th>"
                "<th>本期借</th><th>本期贷</th><th>期末借</th><th>期末贷</th></tr></thead><tbody>\n")
    for row in trial.get("rows") or []:
        code = row.get("account")
        name = (accounts.get(code) or {}).get("name", "")
        highlight = ' class="yellow"' if code == "2202" and row.get("closing_debit") else ""
        body.append("<tr%s><td>%s %s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                    "<td>%s</td><td>%s</td></tr>\n"
                    % (highlight, esc(code), esc(name),
                       esc(gl_money(row.get("opening_debit"))),
                       esc(gl_money(row.get("opening_credit"))),
                       esc(gl_money(row.get("debit_cents"))),
                       esc(gl_money(row.get("credit_cents"))),
                       esc(gl_money(row.get("closing_debit"))),
                       esc(gl_money(row.get("closing_credit")))))
    totals = trial.get("totals") or {}
    body.append("<tr><td>合计</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                "<td>%s</td><td>%s</td></tr>\n"
                % (esc(gl_money(totals.get("opening_debit"))),
                   esc(gl_money(totals.get("opening_credit"))),
                   esc(gl_money(totals.get("debit_cents"))),
                   esc(gl_money(totals.get("credit_cents"))),
                   esc(gl_money(totals.get("closing_debit"))),
                   esc(gl_money(totals.get("closing_credit")))))
    body.append("</tbody></table>\n")
    body.append("<p class=\"note\">期末借方合计 %s = 期末贷方合计 %s。</p>\n"
                % (esc(gl_money(totals.get("closing_debit"))),
                   esc(gl_money(totals.get("closing_credit")))))
    body.append("<p class=\"foot\"><a href=\"gl-journal.html\">记账凭证</a> · "
                "<a href=\"gl-ledger.html\">总账与明细账</a> · "
                "<a href=\"gl-report.html\">账表核对</a> · "
                "<a href=\"gl-bank.html\">银行调节</a> · "
                "<a href=\"gl-checks.html\">核对结果</a></p>\n")
    return page("科目余额表", "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 借贷核对 › 科目余额表",
                back="index.html", review_version=version)


def gl_attachment_filename(voucher_id):
    if (type(voucher_id) is not str or not voucher_id
            or any(ord(char) < 32 or char in '\\/:<>"|?*' for char in voucher_id)):
        raise SiteError("content", "GL附件索引编号不能生成安全详情页",
                        field="gl.attachment_index.attachments.voucher_id")
    return "gl-attachment-%s.html" % voucher_id


def render_gl_attachment_page(gl, attachment, version):
    voucher_id = attachment["voucher_id"]
    body = ["<h1>GL附件索引元数据：%s</h1>\n" % esc(voucher_id)]
    body.append('<p class="note">本页仅展示GL附件索引声明，不证明已取得原凭证，'
                '不自动等同TASK043证据域中的发票、回单或其他凭证。当前无真实凭证图像，'
                '不凭编号或名称推定跨域关联。</p>\n')
    body.append('<table><thead><tr><th>索引编号</th><th>凭证类型</th><th>日期</th>'
                '<th>索引金额</th></tr></thead><tbody><tr><td>%s</td><td>%s</td>'
                '<td>%s</td><td>%s</td></tr></tbody></table>\n'
                % (esc(voucher_id), esc(attachment.get("voucher_type")),
                   esc(attachment.get("date")), esc(gl_money(attachment.get("amount_cents")))))
    related = [entry for entry in gl.get("journal_entries") or []
               if voucher_id in (entry.get("attachments") or [])]
    body.append("<h2>声明引用本索引的GL记账凭证</h2>\n")
    if related:
        body.append('<table><thead><tr><th>记账凭证号</th><th>日期</th><th>摘要</th>'
                    '</tr></thead><tbody>\n')
        for entry in related:
            body.append('<tr><td><a href="gl-journal.html">%s</a></td><td>%s</td>'
                        '<td>%s</td></tr>\n' % (esc(entry.get("entry_id")),
                                               esc(entry.get("date")), esc(entry.get("summary"))))
        body.append("</tbody></table>\n")
    else:
        body.append('<p class="note">GL记账凭证未声明引用本索引。</p>\n')
    body.append('<h2>资料来源说明</h2><p>来自本次会计账簿包的附件登记清单。这里只列清单中已有内容，'
                '不代表取得了凭据图像，也不证明凭据真实；完整保存校验记录另行保留。</p>')
    body.append("<h2>附件登记内容</h2><p>%s</p>" % esc(audit_ui_zh.text(attachment)))
    body.append('<p class="foot"><a href="gl-journal.html">返回GL记账凭证</a> · '
                '<a href="gl-checks.html">GL核对结果</a></p>\n')
    return page("GL附件索引 %s" % voucher_id, "".join(body),
                breadcrumb='<a href="index.html">问题清单</a> › '
                           '<a href="gl-journal.html">GL记账凭证</a> › 附件索引元数据',
                back="gl-journal.html", review_version=version)


def render_gl_journal_page(gl, version):
    accounts = gl_accounts(gl)
    attachment_ids = {item.get("voucher_id")
                      for item in (gl.get("attachment_index") or {}).get("attachments") or []}
    body = ["<h1>记账凭证分录</h1>\n"]
    body.append("<p class=\"note\">逐张列示借贷科目、金额、附件与对应业务单据；金额取自索引。</p>\n")
    body.append("<table><thead><tr><th>凭证号</th><th>日期</th><th>摘要</th><th>行</th>"
                "<th>科目</th><th>借方</th><th>贷方</th><th>附件</th>"
                "<th>关联账务</th><th>关联事项</th></tr></thead><tbody>\n")
    for entry in gl.get("journal_entries") or []:
        lines = entry.get("lines") or []
        for index, line in enumerate(lines, start=1):
            code = line.get("account")
            name = (accounts.get(code) or {}).get("name", "")
            attachments = "、".join(("<a href=\"%s\">%s</a>"
                                   % (esc(quote(gl_attachment_filename(item))), esc(item)))
                                   if item in attachment_ids else "%s（索引未提供）" % esc(item)
                                   for item in entry.get("attachments") or [])
            links = "、".join("<a href=\"ledger-%s-%s.html\">%s</a>"
                             % (esc(ref.get("ledger_type")), esc(ref.get("ledger_id")),
                                esc(ref.get("ledger_id")))
                             for ref in entry.get("ledger_refs") or [])
            case_links = "、".join("<a href=\"case-%s.html\">%s</a>"
                                  % (esc(item), esc(item))
                                  for item in entry.get("case_refs") or [])
            body.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%d</td>"
                        "<td>%s %s</td><td>%s</td><td>%s</td><td>%s</td>"
                        "<td>%s</td><td>%s</td></tr>\n"
                        % (esc(entry.get("entry_id")), esc(entry.get("date")),
                           esc(entry.get("summary")), index, esc(code), esc(name),
                           esc(gl_money(line.get("debit_cents"))),
                           esc(gl_money(line.get("credit_cents"))),
                           attachments or "—", links or "—", case_links or "—"))
    body.append("</tbody></table>\n")
    body.append("<p class=\"foot\"><a href=\"gl-trial-balance.html\">科目余额表</a> · "
                "<a href=\"gl-ledger.html\">总账与明细账</a> · "
                "<a href=\"business-AP01.html\">业务勾稽底稿</a></p>\n")
    return page("记账凭证分录", "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 借贷核对 › 记账凭证",
                back="index.html", review_version=version)


def render_gl_ledger_page(gl, version):
    accounts = gl_accounts(gl)
    body = ["<h1>总账与明细账</h1>\n"]
    body.append("<p class=\"note\">总账按科目；明细账按 AP01 / 基本户逐笔滚动，余额方向按借贷列示。</p>\n")
    body.append("<h2>总账</h2>\n<table><thead><tr><th>科目</th><th>本期借</th>"
                "<th>本期贷</th><th>期末借</th><th>期末贷</th></tr></thead><tbody>\n")
    for row in (gl.get("ledger_general") or {}).get("accounts") or []:
        code = row.get("account")
        body.append("<tr><td>%s %s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>\n"
                    % (esc(code), esc((accounts.get(code) or {}).get("name", "")),
                       esc(gl_money(row.get("debit_cents"))),
                       esc(gl_money(row.get("credit_cents"))),
                       esc(gl_money(row.get("closing_debit"))),
                       esc(gl_money(row.get("closing_credit")))))
    body.append("</tbody></table>\n")
    for item in (gl.get("ledger_subsidiary") or {}).get("subsidiaries") or []:
        body.append("<h2>%s（对象：%s）</h2>\n" % (esc(item.get("name")),
                                                   esc(item.get("object"))))
        body.append("<table><thead><tr><th>日期</th><th>凭证号</th><th>借方</th>"
                    "<th>贷方</th><th>余额方向</th><th>余额</th></tr></thead><tbody>\n")
        for row in item.get("entries") or []:
            direction = "借" if row.get("balance_debit") else "贷"
            amount = row.get("balance_debit") or row.get("balance_credit")
            body.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                        "<td>%s</td><td>%s</td></tr>\n"
                        % (esc(row.get("date")), esc(row.get("entry_id")),
                           esc(gl_money(row.get("debit_cents"))),
                           esc(gl_money(row.get("credit_cents"))),
                           esc(direction), esc(gl_money(amount))))
        body.append("</tbody></table>\n")
    body.append("<p class=\"foot\"><a href=\"gl-trial-balance.html\">科目余额表</a> · "
                "<a href=\"gl-journal.html\">记账凭证</a> · "
                "<a href=\"gl-report.html\">账表核对</a></p>\n")
    return page("总账与明细账", "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 借贷核对 › 总账与明细账",
                back="index.html", review_version=version)


def render_gl_report_page(gl, version):
    trial = {row.get("account"): row for row in
             (gl.get("trial_balance") or {}).get("rows") or []}
    sheet = gl.get("balance_sheet") or {}
    role_document = gl.get("account_roles") or {}
    roles = role_document.get("roles") or {}
    payables = gl.get("payables_analysis") or {}
    def signed(code):
        row = trial.get(code)
        if type(row) is not dict or type(row.get("closing_debit")) is not int \
                or type(row.get("closing_credit")) is not int:
            return None
        return row["closing_debit"] - row["closing_credit"]
    capital = signed(roles.get("capital"))
    mapping = [
        ("货币资金", roles.get("bank"), signed(roles.get("bank"))),
        ("存货", roles.get("inventory"), signed(roles.get("inventory"))),
        ("预付账款", "%s 借方候选，分类待核" % roles.get("payables", "未提供"),
         payables.get("debit_candidate_cents")),
        ("应付账款", "%s 贷方候选，不与借方互抵" % roles.get("payables", "未提供"),
         payables.get("credit_candidate_cents")),
        ("实收资本", roles.get("capital"), max(0, -capital) if type(capital) is int else None),
    ]
    actual = {}
    for group in ("assets", "liabilities", "equity"):
        for item in sheet.get(group) or []:
            actual[item.get("item")] = item.get("amount_cents")
    body = ["<h1>账表核对</h1>\n"]
    body.append('<p class="note">科目角色只采用本次报告明确登记的映射，不从编码猜科目性质。'
                '应付按结算对象分别列借贷候选，不用总账净额替代；借方是否预付、错账或其他性质仍待人类判断。</p>')
    body.append(engagement_table(["科目角色", "科目编码", "映射来源", "映射依据"], [[
        role, code, role_document.get("source"), role_document.get("mapping_basis")]
        for role, code in roles.items()]))
    body.append("<table><thead><tr><th>报表项目</th><th>科目余额表</th>"
                "<th>报表金额</th><th>差异</th></tr></thead><tbody>\n")
    for item, source, value in mapping:
        reported = actual.get(item)
        diff = (value - reported) if type(reported) is int and type(value) is int else None
        body.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>\n"
                    % (esc(item), esc(gl_money(value)), esc(gl_money(reported)),
                       esc(gl_money(diff) if diff is not None else "—")))
    assets = sum(item.get("amount_cents", 0) for item in sheet.get("assets") or [])
    other = sum(item.get("amount_cents", 0) for item in sheet.get("liabilities") or []) + \
        sum(item.get("amount_cents", 0) for item in sheet.get("equity") or [])
    body.append("<tr><td>资产合计</td><td>%s</td><td>%s</td><td>%s</td></tr>\n"
                % (esc(gl_money(sheet.get("total_assets_cents"))),
                   esc(gl_money(assets)),
                   esc(gl_money((sheet.get("total_assets_cents") or 0) - assets))))
    body.append("<tr><td>负债 + 权益合计</td><td>%s</td><td>%s</td><td>%s</td></tr>\n"
                % (esc(gl_money(sheet.get("total_liabilities_equity_cents"))),
                   esc(gl_money(other)),
                   esc(gl_money((sheet.get("total_liabilities_equity_cents") or 0) - other))))
    body.append("</tbody></table>\n")
    body.append('<h2>应付结算对象余额：仅列候选，未自动重分类</h2>')
    body.append(engagement_table(["结算对象", "来源名称", "借方余额", "贷方余额", "分类待核", "后续动作"], [[
        item.get("settlement_unit"), item.get("source_name"), gl_money(item.get("closing_debit_cents")),
        gl_money(item.get("closing_credit_cents")), item.get("classification_pending"), item.get("action")]
        for item in payables.get("settlement_units") or []]))
    body.append("<p class=\"note\">资产 %s；负债 + 权益 %s；差额 %s。%s</p>\n"
                % (esc(gl_money(assets)), esc(gl_money(other)),
                   esc(gl_money(assets - other)),
                   "金额平衡，仍需审阅列报与重分类。" if assets == other
                   else "金额不平衡，应查明差额。"))
    body.append("<p class=\"foot\"><a href=\"gl-trial-balance.html\">科目余额表</a> · "
                "<a href=\"gl-checks.html\">核对结果</a></p>\n")
    return page("账表核对", "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 借贷核对 › 账表核对",
                back="index.html", review_version=version)


def bank_evidence_text(item):
    parts = []
    if item.get("source_file"):
        parts.append("%s，交易清单第 %s 条" % (item.get("source_file"),
                                             item.get("source_row", "—")))
    if item.get("support_item_id"):
        parts.append("解释记录：%s" % item["support_item_id"])
    refs = item.get("evidence_refs") or []
    if refs:
        parts.append("凭据：%s" % "、".join(str(value) for value in refs))
    for evidence in item.get("evidence_details") or []:
        parts.append("支持凭据：%s / %s / %s / %s" % (
            evidence.get("date") or "—", evidence.get("reference") or "—",
            TXN_LABEL.get(evidence.get("direction"), evidence.get("direction") or "—"),
            gl_money(evidence.get("amount_cents"))))
    return "；".join(parts) or "未提供支持资料"


def bank_exception_text(item):
    if type(item) is not dict:
        return str(item)
    parts = [str(item.get("message") or item.get("code") or "基础资料异常")]
    if item.get("reference"):
        parts.append("参考号：%s" % item["reference"])
    if "expected" in item:
        parts.append("应为：%s" % item["expected"])
    if "actual" in item:
        parts.append("实为：%s" % item["actual"])
    return "；".join(parts)


def render_gl_bank_page(gl, version):
    bank_check = next((item for item in gl.get("checks") or []
                       if item.get("id") == "bank_reconcile"), {})
    reconciliation = bank_check.get("reconciliation")
    body = ["<h1>银行余额调节表</h1>\n"]
    body.append("<p class=\"note\">企业和银行分别从期末余额调节。仅有来源和支持资料的项目纳入调节；"
                "未解释差异不能用平衡数填补。金额均为人民币。</p>\n")
    if type(reconciliation) is not dict:
        body.append("<p class=\"banner\">未执行正式银行余额调节：此报告仅有交易勾对，"
                    "没有四类未达账项与两栏调节结果。</p>\n")
        body.append("<p>企业日记账期末 %s；银行对账单期末 %s。"
                    "需补充同账户、同币种、同截至日资料后编制调节表。</p>\n" % (
                        esc(gl_money((gl.get("bank_journal") or {}).get("closing_balance_cents"))),
                        esc(gl_money((gl.get("bank_statement") or {}).get("closing_balance_cents")))))
    else:
        report = reconciliation
        book = report.get("book_side") or {}
        bank = report.get("bank_side") or {}
        totals = report.get("category_totals") or {}
        original_difference = (book["closing_balance_cents"] - bank["closing_balance_cents"]
                               if type(book.get("closing_balance_cents")) is int
                               and type(bank.get("closing_balance_cents")) is int else None)
        body.append("<p>账户：%s；币种：%s；截至日：%s。</p>\n" % (
            esc(report.get("account") or "未提供"), esc(report.get("currency") or "未提供"),
            esc(report.get("cutoff_date") or "未提供")))
        body.append("<p class=\"banner\">%s</p>\n" % esc(
            BANK_STATUS_LABEL.get(report.get("status"), "未取得有效调节状态")))
        body.append("<table><thead><tr><th>企业银行日记账调节项目</th><th>金额</th>"
                    "<th>银行对账单调节项目</th><th>金额</th></tr></thead><tbody>\n")
        rows = [
            ("企业日记账期末余额", book.get("closing_balance_cents"),
             "银行对账单期末余额", bank.get("closing_balance_cents")),
            ("加：银行已收、企业未收", book.get("additions_cents"),
             "加：企业已收、银行未收", bank.get("additions_cents")),
            ("减：银行已付、企业未付", book.get("deductions_cents"),
             "减：企业已付、银行未付", bank.get("deductions_cents")),
            ("企业侧调节后余额", book.get("adjusted_balance_cents"),
             "银行侧调节后余额", bank.get("adjusted_balance_cents")),
        ]
        for position, (left, left_cents, right, right_cents) in enumerate(rows):
            body.append("<tr%s><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>\n" % (
                ' class="bank-total"' if position == len(rows) - 1 else "",
                esc(left), esc(gl_money(left_cents)), esc(right), esc(gl_money(right_cents))))
        body.append("</tbody></table>\n")
        body.append("<p>原始期末差额（企业 − 银行）：%s；调节后差额（企业 − 银行）：%s。</p>\n"
                    % (esc(gl_money(original_difference)), esc(gl_money(report.get("residual_cents")))))
        body.append("<p>金额是否调平：%s；差异是否完整解释：%s。"
                    "两项应分别评估，调平不等于审计通过。</p>\n" % (
                        "是" if report.get("arithmetic_balanced") is True else
                        "否" if report.get("arithmetic_balanced") is False else "未判定",
                        "是" if report.get("fully_explained") is True else
                        "否" if report.get("fully_explained") is False else "未判定"))
        if report.get("book_adjustment_required") is True:
            body.append("<p class=\"banner\">存在企业未入账事项。调节表没有修改账簿，"
                        "请核实业务性质、金额和期间，取得审批后由企业处理，并追查补记记录。</p>\n")
        body.append("<h2>四类未达账项汇总</h2>\n<table><thead><tr><th>分类</th>"
                    "<th>纳入调节金额</th><th>处理方向</th></tr></thead><tbody>\n")
        for code, label in BANK_CATEGORY_LABEL.items():
            action = ("核实并追查企业入账，不能长期只放在调节表"
                      if code.startswith("BANK_") else "追查期后银行结清及长期未清原因")
            body.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>\n" % (
                esc(label), esc(gl_money(totals.get(code))), esc(action)))
        body.append("</tbody></table>\n<h2>逐项来源、结清与待办</h2>\n")
        schedule = report.get("management_schedule") or {}
        progress = report.get("evidence_progress") or {}
        body.append('<h2>管理层列示、本次支持与未核验三层</h2><p class="note">列示状态：%s。'
                    '未核验不等于虚假；无列示声明时，不把候选金额冒称为管理层已声明。'
                    '上方有效调节仅采用本次支持的金额。</p>' % esc(schedule.get("status") or "未提供"))
        body.append(engagement_table(["分类", "管理层列示金额", "本次支持金额", "尚未核验金额", "候选金额"], [[
            label, gl_money(((schedule.get("category_totals") or {}).get(code) or {}).get("claimed_cents")),
            gl_money(((progress.get("category_totals") or {}).get(code) or {}).get("supported_cents")),
            gl_money(((progress.get("category_totals") or {}).get(code) or {}).get("unverified_cents")),
            gl_money(((progress.get("category_totals") or {}).get(code) or {}).get("candidate_cents"))]
            for code, label in BANK_CATEGORY_LABEL.items()]))
        body.append('<p class="note">%s</p>' % esc(progress.get("note")))
        body.append("<p class=\"note\">来源条次按原交易清单从 1 起编号；未取得充分支持的候选分类"
                    "不进入上方调节金额。期后记录仅来自本次提供的资料。</p>\n")
        body.append("<div class=\"bank-table\"><table><thead><tr><th>编号与分类</th><th>金额</th>"
                    "<th>原始日期与参考号</th><th>结清及账龄</th><th>来源和支持资料</th>"
                    "<th>建议处理</th></tr></thead><tbody>\n")
        for item in report.get("items") or []:
            category = BANK_CATEGORY_LABEL.get(item.get("category"), "未分类")
            if item.get("supported") is not True:
                category += "（未纳入调节）"
            age = ("%s 天" % item["age_days"] if type(item.get("age_days")) is int else "账龄未提供")
            if item.get("aging_flag"):
                age += "，长期未清需追查"
            clearing = BANK_CLEARING_LABEL.get(item.get("clearing_status"),
                                              item.get("clearing_status") or "未说明")
            body.append("<tr><td>%s<br>%s</td><td>%s</td><td>%s<br>%s</td>"
                        "<td>%s<br>期后日期：%s<br>%s</td><td>%s</td><td>%s</td></tr>\n" % (
                            esc(item.get("item_id")), esc(category), esc(gl_money(item.get("amount_cents"))),
                            esc(item.get("date")), esc(item.get("reference")), esc(clearing),
                            esc(item.get("clearing_date") or "未提供"), esc(age),
                            esc(bank_evidence_text(item)), esc(item.get("action") or "取得资料后人工核实")))
        if not report.get("items"):
            body.append("<tr><td colspan=\"6\">本次未列示未达候选事项。</td></tr>\n")
        body.append("</tbody></table></div>\n<h2>尚未解释或基础资料异常</h2>\n<ul>\n")
        for item in report.get("unresolved_items") or []:
            body.append("<li>%s / %s / %s：%s</li>\n" % (
                esc(item.get("item_id") or "未编号"), esc(item.get("reference") or "未提供参考号"),
                esc(gl_money(item.get("amount_cents"))), esc(item.get("reason") or "待补充解释")))
        for item in report.get("exceptions") or []:
            body.append("<li>%s</li>\n" % esc(bank_exception_text(item)))
        if not report.get("unresolved_items") and not report.get("exceptions"):
            body.append("<li>本次报告未列示未解释事项或基础资料异常，仍应完成审计程序与复核。</li>\n")
        body.append("</ul>\n")
        if report.get("notes"):
            body.append("<h2>编制说明</h2>\n<ul>\n")
            for note in report["notes"]:
                body.append("<li>%s</li>\n" % esc(note))
            body.append("</ul>\n")
        opening = report.get("opening_followup") or {}
        body.append('<h2>前期未达只读跟进台账</h2><p>状态：%s。</p>'
                    '<p class="banner">前期台账独立跟进，不混入本期原始银行记录或本期有效调节金额。'
                    '撤销待复核金额属于期末未清的子集，不自动扣除或关闭。</p>'
                    % esc(opening.get("status") or "NOT_PROVIDED"))
        body.append(engagement_table(["期初未达", "本期记录中清算", "撤销待复核", "期末未清"], [[
            gl_money(opening.get("opening_cents")), gl_money(opening.get("current_cleared_cents")),
            gl_money(opening.get("cancellation_review_cents")), gl_money(opening.get("closing_outstanding_cents"))]]))
        body.append(engagement_table(["前期编号", "日期及参考号", "方向及金额", "账龄", "状态", "本期清算／撤销复核", "来源"], [[
            item.get("item_id"), [item.get("date"), item.get("reference")],
            [item.get("side"), item.get("direction"), gl_money(item.get("amount_cents"))],
            item.get("age_days"), item.get("status"),
            [item.get("clearing_date"), item.get("current_clearing"), item.get("cancellation_review")],
            [item.get("source_file"), item.get("source_row"), item.get("evidence_refs"), item.get("evidence_details")]]
            for item in opening.get("items") or []]))
        body.append('<p class="note">%s</p>' % esc(opening.get("note") or
                    "未提供前期台账时不能宣称无前期未达。"))
        for exception in opening.get("exceptions") or []:
            body.append('<p class="note">%s</p>' % esc(engagement_text(exception)))
    body.append("<p class=\"note\">本表为取证和审阅辅助，不是记账凭证，未修改任何账簿。"
                "还需按项目情况执行银行函证、对账单来源核实、受限资金和截止等程序；"
                "人工结论：由审计人员填写。</p>\n")
    body.append("<p class=\"foot\"><a href=\"gl-checks.html\">核对结果</a> · "
                "<a href=\"gl-trial-balance.html\">科目余额表</a></p>\n")
    return page("银行余额调节表", "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 借贷核对 › 银行调节",
                back="index.html", review_version=version)


def render_gl_checks_page(gl, version):
    body = ["<h1>核对结果</h1>\n"]
    body.append("<p class=\"note\">六类 + 附件核对状态、差异数与备注；数字取自核对报告。</p>\n")
    body.append("<table><thead><tr><th>检查项</th><th>状态</th><th>差异数</th></tr></thead><tbody>\n")
    for check in gl.get("checks") or []:
        body.append("<tr><td>%s</td><td>%s</td><td>%d</td></tr>\n"
                    % (esc(check.get("title")), esc(check.get("status")),
                       len(check.get("findings") or [])))
    body.append("</tbody></table>\n")
    summary = gl.get("summary") or {}
    body.append("<h2>备注</h2>\n<ul>\n")
    for note in summary.get("notes") or []:
        body.append("<li>%s</li>\n" % esc(note))
    body.append("</ul>\n")
    body.append("<h2>未执行</h2>\n<ul>\n")
    for item in gl.get("unperformed") or []:
        body.append("<li>%s</li>\n" % esc(item))
    body.append("</ul>\n")
    body.append("<p class=\"note\">核对结果只展示证据与差异，不构成审计结论。</p>\n")
    body.append("<p class=\"foot\"><a href=\"gl-trial-balance.html\">科目余额表</a> · "
                "<a href=\"gl-journal.html\">记账凭证</a> · "
                "<a href=\"gl-ledger.html\">总账与明细账</a> · "
                "<a href=\"gl-report.html\">账表核对</a> · "
                "<a href=\"gl-bank.html\">银行调节</a></p>\n")
    return page("核对结果", "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 借贷核对 › 核对结果",
                back="index.html", review_version=version)


def render_audit_worklist(index, version):
    worklist = index.get("audit_worklist") or {}
    summary = worklist.get("summary") or {}
    body = ["<h1>审计跟进清单</h1>\n"]
    body.append("<p class=\"note\">由本次事实和差异整理取证与审阅待办。"
                "程序未执行下列审计程序，也未形成审计结论；人工判断保持待填写。</p>\n")
    body.append("<p>待办 %s 项；待人工审阅 %s 项；已执行审计程序 %s 项。</p>\n" % (
        esc(summary.get("items_total", "未提供")),
        esc(summary.get("human_review_pending", "未提供")),
        esc(summary.get("completed_procedures", "未提供"))))
    if summary.get("note"):
        body.append("<p class=\"note\">%s</p>\n" % esc(summary["note"]))
    for position, item in enumerate(worklist.get("items") or [], start=1):
        body.append("<section id=\"followup-%d\"><h2>%s：%s</h2>\n" % (
            position, esc(item.get("id") or position), esc(item.get("title") or "待核实事项")))
        body.append("<p><strong>已观察事实：</strong>%s</p>\n" % esc(item.get("observed_fact")))
        amount = item.get("amount_cents")
        body.append("<p>涉及金额：%s；关注认定：%s；状态：待人工审阅。</p>\n" % (
            esc(gl_money(amount) if type(amount) is int else "未确定（不能视为零）"),
            esc("、".join(str(value) for value in item.get("assertion_focus") or []) or "待确定")))
        body.append("<h3>应取得资料</h3>\n<ul>\n")
        for evidence in item.get("evidence_requested") or []:
            body.append("<li>%s</li>\n" % esc(evidence))
        body.append("</ul>\n<h3>下一步审计程序（尚未执行）</h3>\n<ul>\n")
        for procedure in item.get("next_procedures") or []:
            body.append("<li>%s</li>\n" % esc(procedure))
        body.append("</ul>\n<h3>来源定位</h3>\n<ul>\n")
        for source in item.get("source_refs") or []:
            body.append("<li>%s / %s%s</li>\n" % (
                esc(audit_ui_zh.text(source.get("document") or "本次报告")), "该资料对应事项",
                (" / " + esc(source["reference"])) if source.get("reference") else ""))
        body.append("</ul>\n<p>人工判断：由审计人员填写。</p>\n</section>\n")
    body.append("<p class=\"foot\"><a href=\"index.html\">问题清单</a> · "
                "<a href=\"guide.html\">口径与对账指引</a>%s</p>\n" % (
                    " · <a href=\"gl-bank.html\">银行余额调节表</a>" if GL_PRESENT else ""))
    return page("审计跟进清单", "".join(body),
                breadcrumb="<a href=\"index.html\">问题清单</a> › 审计跟进清单",
                back="index.html", review_version=version)


ENGAGEMENT_AMOUNTS = (
    ("payable_cents", "应付台账金额"),
    ("payments_gross_pay_cents", "付款主表付款"),
    ("payments_refund_cents", "付款主表退款"),
    ("payments_net_cents", "付款主表净付"),
    ("allocations_pay_cents", "分摊付款"),
    ("allocations_refund_cents", "分摊退款"),
    ("allocations_net_cents", "分摊净付"),
    ("rule_overpayment_cents", "规则超额线索（不是损失）"),
    ("ap_debit_balance_cents", "应付借方待核金额"),
    ("bank_period_pay_cents", "本期银行实际付款"),
    ("bank_period_refund_cents", "本期银行实际收回"),
    ("bank_period_net_pay_cents", "本期银行实际净付"),
)
REVIEW_ASSESSMENTS = ("PENDING", "NEEDS_EVIDENCE", "EVIDENCE_RECEIVED_PENDING_REVIEW",
                      "SUPPORTED_EXPLANATION", "DIFFERENCE_PENDING", "UNABLE_TO_DETERMINE")


def engagement_text(value):
    return audit_ui_zh.text(value)


def engagement_table(headers, rows):
    body = ["<table><thead><tr>" + "".join("<th>%s</th>" % esc(item) for item in headers)
            + "</tr></thead><tbody>"]
    for row in rows:
        body.append("<tr>" + "".join("<td>%s</td>" % esc(engagement_text(value))
                                     for value in row) + "</tr>")
    body.append("</tbody></table>\n")
    return "".join(body)


def engagement_scope(scope):
    if type(scope) is not dict:
        return '<p>%s</p>' % esc(engagement_text(scope))
    return engagement_table(["被审计单位", "币种", "期间开始", "期间结束", "审计截至日"], [[
        scope.get("company"), scope.get("currency"), scope.get("period_start"),
        scope.get("period_end"), scope.get("cutoff_date")]])


def issue_filename(issue_id):
    if (type(issue_id) is not str or not issue_id
            or any(ord(char) < 32 or char in '\\/:<>"|?*' for char in issue_id)):
        raise SiteError("content", "业务事项编号不能生成安全页面", field="engagement.issues.issue_id")
    return "issue-%s.html" % issue_id


def engagement_home(index):
    engagement = index["engagement"]
    issue_count = len(engagement.get("issues") or [])
    finding_count = len(index.get("cases") or [])
    followup_count = len((index.get("audit_worklist") or {}).get("items") or [])
    body = ['<section class="workbench-overview"><h2>从业务事项开始，按需要展开</h2>'
            '<div class="workbench-counts">'
            '<a href="issues.html"><strong>%d 张事项卡</strong><span>按业务或专项问题整理，先看全貌</span></a>'
            '<a href="#findings"><strong>%d 条发现明细</strong><span>逐条查看，同一事项可能有多条发现</span></a>'
            '<a href="audit-followup.html"><strong>%d 项跟进待办</strong><span>尚待补证或核查，不等于已完成工作</span></a>'
            '</div><p class="note">这三种数量分别统计卡片、发现和待办，不能相加，也不是损失笔数。'
            '上方按顺序分组的导航用于阅读；专项核对工具按需要选看。</p></section>' % (
                issue_count, finding_count, followup_count),
            '<details class="business-example"><summary>展开一个例子：应付单 AP01 如何关联多条发现与银行未达</summary>'
            '<section class="confirm">']
    chosen = next((issue for issue in engagement.get("issues") or []
                   if any(ref.get("ledger_type") == "AP" and ref.get("ledger_id") == "AP01"
                          for ref in issue.get("ledger_refs") or [])), None)
    if chosen:
        amounts = chosen.get("amounts") or {}
        body.append('<h3><a href="%s">AP01：同一业务的三种金额口径</a></h3>'
                    % esc(quote(issue_filename(chosen["issue_id"]))))
        pending = "；".join("%s / %s / %s" % (item.get("reference") or "未提供参考号",
                            BANK_CATEGORY_LABEL.get(item.get("category"), item.get("category") or "待分类"),
                            gl_money(item.get("amount_cents")))
                            for item in amounts.get("bank_pending_items") or [])
        body.append(engagement_table(["台账净付", "本期银行收付", "截至日待清算"], [[
            gl_money(amounts.get("payments_net_cents")),
            "付%s；收回%s；净付%s" % (gl_money(amounts.get("bank_period_pay_cents")),
            gl_money(amounts.get("bank_period_refund_cents")), gl_money(amounts.get("bank_period_net_pay_cents"))),
            pending or "未提供可绑定的待清算项目，不能视为零"]]))
    count = len((index.get("audit_worklist") or {}).get("items") or [])
    body.append('<p class="note">%d条审计跟进是待办，不是%d个损失。同一业务可以有多项发现；'
                '台账、分摊、银行和总账口径分别展示，不相加。未知金额不填零，原初判不覆盖后续材料。</p>'
                '</section></details>' % (count, count))
    body.append('<p class="note">演示复核记录仅验证保存与恢复；是否已做真实核查及其结论，仍需本人据实记录。</p>')
    return "".join(body)


def render_engagement_page(index, version):
    engagement = index["engagement"]
    scope = engagement.get("judgment_scope") or {}
    body = ['<h1>项目范围与审阅路线</h1>', engagement_home(index),
            '<h2>本次提供资料的总体</h2>', engagement_scope(
                (engagement.get("population") or {}).get("scope")),
            '<h2>原独立初判的覆盖范围</h2>']
    body.append(engagement_table(["原初判覆盖", "不覆盖后续材料", "原初判保持不变"], [[
        scope.get("covered"), scope.get("not_covered"), scope.get("original_assessment_unchanged")]]))
    body.append('<p class="banner">%s 原初判只针对当时事实包；后续总账、银行调节、总体覆盖、'
                '期末反查和新增资料需独立执行与复核，不能借用原“通过”。</p>' % esc(engagement_text(scope.get("note"))))
    body.append('<p><a href="population.html">检查总体与独立控制</a> · '
                '<a href="period-end.html">期末完整性候选反查</a> · '
                '<a href="audit-adjustments.html">拟调整候选</a> · '
                '<a href="review-work.html">人类执行及复核记录</a></p>')
    return page("项目范围", "".join(body), back="index.html", review_version=version)


def render_population_page(index, version):
    population = index["engagement"].get("population") or {}
    coverage = index["engagement"].get("coverage") or {}
    body = ['<h1>总体与覆盖</h1>', '<p>状态：%s。</p>' % esc(engagement_text(population.get("status"))),
            engagement_scope(population.get("scope"))]
    body.append(engagement_table(["数据表", "来源行数", "导入行数", "拒绝行数"], [
        [audit_ui_zh.label(name), *[(str(value.get(k)) + " 笔") if type(value.get(k)) is int else "未提供" for k in ("source_rows", "imported_rows", "rejected_rows")]]
        for name, value in (population.get("counts") or {}).items()]))
    body.append('<h2>金额控制合计（人民币元；各口径不相加）</h2>')
    body.append(engagement_table(["控制项目", "金额"], [[audit_ui_zh.label(key), gl_money(value)]
        for key, value in (population.get("control_totals") or {}).items()]))
    controls = population.get("independent_controls") or {}
    body.append('<h2>独立总体控制</h2><p>状态：%s；来源：%s。</p>' % (
        esc(engagement_text(controls.get("status"))), esc(engagement_text(controls.get("source_refs")))))
    comparisons = []
    for item in controls.get("comparisons") or []:
        key = str(item.get("field") or "")
        is_money = key.endswith("_cents")
        expected = gl_money(item.get("expected")) if is_money else ((str(item.get("expected")) + " 笔") if type(item.get("expected")) is int else "未提供")
        observed = gl_money(item.get("observed")) if is_money else ((str(item.get("observed")) + " 笔") if type(item.get("observed")) is int else "未提供")
        comparisons.append([audit_ui_zh.label(key), expected, observed, item.get("matched")])
    body.append(engagement_table(["控制项目（金额为人民币元，数量为笔数）", "独立预期", "本次观察", "是否一致"], comparisons))
    body.append(engagement_table(["覆盖选择", "排除项", "限制"], [[population.get("selection"),
        population.get("exclusions"), population.get("limits")]]))
    body.append('<h2>机器处理、选样与实际程序分别列示</h2>')
    body.append(engagement_table(["已提供总体处理", "选择方法", "已实施实质性程序", "审计结论", "限制"], [[
        coverage.get("provided_population_processed"), coverage.get("selection_method"),
        coverage.get("actual_substantive_procedures_performed"), coverage.get("audit_conclusion"),
        coverage.get("limits")]]))
    body.append('<p class="banner">覆盖了已提供总体，不等于被审计单位总体完整；'
                '没有独立控制或未核验时，完整性保持未核，不用文件身份或内部合计替代。</p>')
    return page("总体与覆盖", "".join(body), back="engagement.html", review_version=version)


def render_issues_page(index, version):
    body = ['<h1>统一业务事项</h1><p class="note">按同一业务汇集多条发现和待办。'
            '发现数不是损失项数，金额不跨口径求和。</p>']
    for issue in index["engagement"].get("issues") or []:
        body.append('<section class="confirm"><h2><a href="%s">%s：%s</a></h2>'
                    '<p>业务：%s；发现引用%d项；跟进待办%d项；状态：%s。</p></section>' % (
            esc(quote(issue_filename(issue["issue_id"]))), esc(issue["issue_id"]), esc(issue.get("title")),
            esc(engagement_text(issue.get("ledger_refs"))), len(issue.get("finding_refs") or []),
            len(issue.get("followup_ids") or []), esc(engagement_text(issue.get("review_status")))))
    return page("业务事项", "".join(body), back="engagement.html", review_version=version)


def render_issue_page(index, issue, version):
    body = ['<h1>%s：%s</h1>' % (esc(issue["issue_id"]), esc(issue.get("title"))),
            '<p class="banner">这是同一业务的一张事项卡，不是合并认定损失。'
            '主表、分摊、总账借方、银行期内流量与待清算分别解释，不能相加。</p>']
    amounts = issue.get("amounts") or {}
    body.append(engagement_table(["金额口径", "金额"], [[label, gl_money(amounts.get(key))]
        for key, label in ENGAGEMENT_AMOUNTS]))
    body.append('<h2>待清算明细（不与上述金额重复汇总）</h2>')
    body.append(engagement_table(["参考号", "分类", "金额", "方向"], [[item.get("reference"),
        BANK_CATEGORY_LABEL.get(item.get("category"), item.get("category")),
        gl_money(item.get("amount_cents")), audit_ui_zh.text(item.get("side"), key="side")]
        for item in amounts.get("bank_pending_items") or []]))
    body.append('<h2>业务时间线</h2>')
    body.append(engagement_table(["日期", "事件", "参考号", "金额", "来源"], [[item.get("date"),
        item.get("event"), item.get("reference"), gl_money(item.get("amount_cents")), item.get("source_ref")]
        for item in issue.get("timeline") or []]))
    known = {item.get("case_id") for item in index.get("cases") or []}
    links = []
    for ref in issue.get("finding_refs") or []:
        case_id = ref.get("case_id") if type(ref) is dict else ref
        if case_id in known:
            links.append('<a href="case-%s.html">%s</a>' % (esc(quote(str(case_id))), esc(case_id)))
        else:
            links.append(esc(engagement_text(ref)))
    body.append('<h2>发现及证据下钻</h2><p>%s</p>' % (' · '.join(links) or "没有关联的原发现记录"))
    body.append(engagement_table(["证据来源", "跟进编号", "下一步程序（尚未执行）"], [[
        issue.get("evidence_refs"), issue.get("followup_ids"), issue.get("pending_actions")]]))
    body.append('<p><a href="review-work.html">由人类登记本事项的执行与复核</a> · '
                '<a href="audit-adjustments.html">查看拟调整候选</a> · '
                '<a href="period-end.html">查看期末反查候选</a></p>')
    return page("业务事项 %s" % issue["issue_id"], "".join(body), back="issues.html",
                review_version=version)


def render_period_end_page(index, version):
    section = index["engagement"].get("period_end") or {}
    body = ['<h1>期末完整性候选反查</h1><p>截至日：%s；状态：%s。</p>' % (
        esc(section.get("cutoff_date")), esc(engagement_text(section.get("status")))),
        '<p class="banner">从期后付款和收货等资料反查的候选，不是已经证明漏记负债。'
        '需查合同、验收、发票、入账日期和履约事实，再由人类判断完整性与截止。</p>']
    body.append(engagement_table(["候选编号", "分类及业务", "观察事实", "金额", "来源", "待执行程序", "人工判断"], [
        [item.get("item_id"), [audit_ui_zh.text(item.get("classification")), item.get("ap_id")], item.get("observed_fact"),
         gl_money(item.get("amount_cents")), {key: item.get(key) for key in
         ("receipt_refs", "payment_refs", "evidence_refs")}, item.get("procedures_pending"), item.get("human_assessment")]
        for item in section.get("items") or []]))
    body.append('<p class="note">%s</p>' % esc(engagement_text(section.get("limits"))))
    return page("期末反查", "".join(body), back="engagement.html", review_version=version)


def render_adjustments_page(index, version):
    section = index["engagement"].get("adjustments") or {}
    body = ['<h1>拟调整候选与会计影响</h1><p>状态：%s；已入账数量：%s。</p>' % (
        esc(engagement_text(section.get("status"))), esc(section.get("posted_count"))),
        '<p class="banner">仅列候选，不自动判断对方科目、所属期间或是否调整，不自动入账。'
        '应付借方余额须按结算对象查明性质；不得直接认定为预付或损失。</p>']
    body.append(engagement_table(["候选编号", "业务事项", "来源", "金额", "对方科目", "人工判断", "入账证据", "状态"], [
        [item.get("adjustment_id"), item.get("issue_id"), item.get("source_refs"), gl_money(item.get("amount_cents")),
         item.get("counter_account"), item.get("human_assessment"), item.get("posting_evidence"), item.get("status")]
        for item in section.get("items") or []]))
    return page("拟调整候选", "".join(body), back="engagement.html", review_version=version)


def review_template(engagement):
    return {"version": "audit-review-1.0", "materials_fingerprint": engagement.get("materials_fingerprint"),
            "issue_id": None, "reviewer_id": None, "reviewed_at_raw": None,
            "procedures_performed": None, "evidence_refs": None, "explanation": None,
            "assessment": None, "reason": None}


def render_review_work_page(index, version):
    engagement = index["engagement"]
    section = engagement.get("reviews") or {}
    body = ['<h1>人类程序执行与复核</h1><p>登记状态：%s；已登记复核记录数：%d。</p>' % (
            esc(engagement_text(section.get("status"))), len(section.get("records") or [])),
            '<p class="banner">浏览器仅导出人手填写的提交文件，不保存签字或批准。'
            '人类身份、决定日期、实际执行程序和结论由本人输入；程序不会自动生成人名、时间或判断。'
            '独立保存时另列系统登记时间，不改变本人决定日期、原初判或真实批次批准。</p>',
            '<p class="banner">演示复核记录仅验证保存恢复，不能记为已执行真实审计程序；'
            '即使演示记录填写了程序描述，也不自动计入真实审计程序完成数。</p>',
            '<p><a href="review-template.json" download="review-template.json">下载空白复核提交文件</a>'
            '；空白模板不是已完成复核。提交内容将与本次资料版本及所选事项关联。</p>']
    if section.get("synthetic_fixture_count") is not None:
        body.append('<p>其中明确标记的合成演示记录：%s条。该数量不是已执行真实审计程序数量。</p>'
                    % esc(section.get("synthetic_fixture_count")))
    body.append('<h2>已登记记录</h2>')
    for ordinal, record in enumerate(section.get("records") or [], start=1):
        submission = record.get("submission") or record.get("record") or record
        body.append('<section class="confirm"><h3>复核记录%s</h3>' % ordinal)
        provenance = audit_ui_zh.text(record.get("provenance"), key="provenance")
        body.append('<p>记录来源：%s；系统登记时间：%s。</p>' % (
            esc(provenance), esc(record.get("registered_at_utc") or record.get("registered_at") or "未单列")))
        body.append('<table><thead><tr><th>项目</th><th>本人提交的原文</th></tr></thead><tbody>')
        for field, title in (("issue_id", "关联事项"), ("reviewer_id", "本人声明身份"),
                             ("reviewed_at_raw", "本人决定日期原文"),
                             ("procedures_performed", "本人声明已实施的程序"),
                             ("evidence_refs", "本人引用的证据"), ("explanation", "本人取得并评价的解释"),
                             ("assessment", "本人判断"), ("reason", "本人判断原因")):
            value = submission.get(field)
            if field == "assessment":
                displayed = audit_ui_zh.text(value)
            elif type(value) is list:
                displayed = "；".join(str(item) for item in value) if value else "本人声明未列项目"
            else:
                displayed = "未填写" if value is None else str(value)
            body.append('<tr><td>%s</td><td data-human-original="true">%s</td></tr>' % (esc(title), esc(displayed)))
        body.append('</tbody></table></section>')
    if not section.get("records"):
        body.append('<p>本次尚无已保存且通过资料关联核验的复核记录。</p>')
    if section.get("rejected"):
        body.append('<h2>未获登记的提交</h2><p>以下提交未成为有效复核；请核对事项及资料版本后重新提交。详细拒绝原因保留在技术记录中。</p>')
        body.append(engagement_table(["事项", "处理结果"], [[item.get("issue_id"), "未通过本次资料及事项核验，未登记"]
                    for item in section.get("rejected") or []]))
    body.append('<p class="note">%s</p><h2>本地手工录入</h2><div id="engagement-review" class="confirm">'
                '<label>事项 <select id="er-issue_id"><option value="">请选择，不能留空保存</option>'
                % esc(engagement_text(section.get("note"))))
    for issue in engagement.get("issues") or []:
        body.append('<option value="%s">%s：%s</option>' % (esc(issue["issue_id"]),
                    esc(issue["issue_id"]), esc(issue.get("title"))))
    body.append('</select></label>')
    labels = (("reviewer_id", "本人声明身份（按原文填写）"), ("reviewed_at_raw", "本人决定日期原文，例如2026-10-16；如填具体时间，须包含时区"),
              ("procedures_performed", "实际执行程序：每行一项；尚未执行时留空并勾选下方本人声明，不得把建议写成已执行"),
              ("evidence_refs", "本人已核查证据：每行填写一个文件或记录编号；没有引用时留空并勾选下方本人声明"),
              ("explanation", "本人取得并评价的解释"), ("reason", "本人判断原因"))
    for field, label in labels:
        body.append('<p><label>%s<br><textarea id="er-%s" rows="2" style="width:95%%"></textarea></label></p>'
                    % (esc(label), esc(field)))
        if field in ("procedures_performed", "evidence_refs"):
            statement = "本人声明目前未实施程序" if field == "procedures_performed" else "本人声明目前没有证据引用"
            body.append('<p><label><input type="checkbox" id="er-empty-%s">%s</label></p>' % (esc(field), esc(statement)))
    body.append('<label>本人判断 <select id="er-assessment"><option value="">未填写</option>')
    for assessment in REVIEW_ASSESSMENTS:
        body.append('<option value="%s">%s</option>' % (esc(assessment), esc(audit_ui_zh.text(assessment))))
    body.append('</select></label><p><button id="er-export" type="button">导出本人填写的提交文件</button></p></div>')
    body.append('<h2>如何完成保存</h2><ol><li>选择本次事项，由本人填写身份、日期、实际程序、证据及判断。'
                '未执行的工作不得写成已执行。</li><li>导出提交文件后逐项核对本人原文。导出只保存下载文件，尚未登记到审阅记录。</li>'
                '<li>请项目维护人员将提交文件登记到一个全新的记录位置，完成资料版本及事项核验；不要覆盖旧记录。</li>'
                '<li>在同一次原始计算上更新展示后，返回本页核对已登记内容。资料改变时需重新复核，不能直接沿用旧判断。</li></ol>')
    payload = json.dumps(review_template(engagement), ensure_ascii=False).replace("<", "\\u003c")
    body.append('<script type="application/json" id="er-template">%s</script>' % payload)
    body.append('''<script>(function () {
  var button = document.getElementById('er-export');
  button.addEventListener('click', function () {
    var data = JSON.parse(document.getElementById('er-template').textContent);
    var fields = ['issue_id', 'reviewer_id', 'reviewed_at_raw', 'explanation', 'assessment', 'reason'];
    fields.forEach(function (field) { data[field] = document.getElementById('er-' + field).value || null; });
    try {
      ['procedures_performed', 'evidence_refs'].forEach(function (field) {
        var text = document.getElementById('er-' + field).value;
        var declaredEmpty = document.getElementById('er-empty-' + field).checked;
        if (declaredEmpty && text.trim()) { throw new Error('填写内容与无项目声明不能同时存在。'); }
        if (!text.trim() && !declaredEmpty) { throw new Error('请填写项目或由本人勾选无项目声明。'); }
        data[field] = declaredEmpty ? [] : (text.trim().charAt(0) === '[' ? JSON.parse(text) : text.split(/\\r?\\n/).filter(function (line) { return line.trim().length > 0; }));
        if (data[field] !== null && (!Array.isArray(data[field]) || data[field].some(function (item) { return typeof item !== 'string' || !item.trim(); }))) {
          throw new Error('每项必须填写非空文字。');
        }
      });
    } catch (error) { window.alert('请将实际程序和证据引用每行填写一项；没有项目时由本人勾选声明，不能同时填写内容。'); return; }
    var blob = new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'});
    var url = URL.createObjectURL(blob); var anchor = document.createElement('a');
    anchor.href = url; anchor.download = 'review-submission.json';
    document.body.appendChild(anchor); anchor.click(); document.body.removeChild(anchor); URL.revokeObjectURL(url);
  });
})();</script>''')
    return page("执行与复核", "".join(body), back="issues.html", review_version=version)


def build(index_path: Path, out_dir: Path) -> int:
    index = load_index(index_path)
    ledger, vouchers, sources = validate(index)
    global GL_PRESENT, WORKLIST_PRESENT, ENGAGEMENT_PRESENT
    GL_PRESENT = "gl" in index
    WORKLIST_PRESENT = type(index.get("audit_worklist")) is dict
    ENGAGEMENT_PRESENT = type(index.get("engagement")) is dict
    pages = {"glossary.html": page("会计与审计用语小词典", audit_ui_zh.glossary_html(), back="index.html"),
             "workflow.html": render_workflow_page()}
    index_pages, total_pages = render_index_pages(index)
    for name, payload in index_pages:
        pages[name] = payload
    version = ((index.get("meta") or {}).get("source_identity") or {}).get("sha256") or ""
    version = version[:12]
    cases = index["cases"]
    for position, case in enumerate(cases):
        prev_case = cases[position - 1] if position > 0 else None
        next_case = cases[position + 1] if position + 1 < len(cases) else None
        pages["case-%s.html" % case["case_id"]] = render_case_page(
            case, prev_case, next_case, version)
        pages["compare-%s.html" % case["case_id"]] = render_compare_page(
            case, ledger, vouchers, sources)
    for key in sorted(ledger, key=lambda item: (item[0] or "", item[1] or "")):
        row = ledger[key]
        pages["ledger-%s-%s.html" % (key[0], key[1])] = render_ledger_page(
            row, sources, version, key[1] if key[0] == "AP" else None)
    for voucher_id in sorted(vouchers):
        pages["voucher-%s.html" % voucher_id] = render_voucher_page(
            vouchers[voucher_id], version)
    involved_sources = {(ref.get("sheet"), ref.get("excel_row"))
                        for case in cases for ref in case.get("source_refs") or []}
    for key in sorted(ledger, key=lambda item: (item[0] or "", item[1] or "")):
        found = find_source_row(ledger[key], sources)
        if found is not None:
            involved_sources.add((found.get("sheet"), found.get("excel_row")))
    for key in sorted(sources, key=lambda item: (item[0] or "", item[1] or 0)):
        row = sources[key]
        pages["source-%s-%s.html" % (key[0], key[1])] = render_source_page(
            row, key in involved_sources, version)
    # 全量清单页（50 行/页）
    def add_list(title, headers, rows, base_name, note):
        count = max(1, (len(rows) + CASES_PER_PAGE - 1) // CASES_PER_PAGE)
        for page_index in range(count):
            name, payload = render_list_page(title, headers, rows, page_index, count,
                                             base_name, note, version)
            pages[name] = payload

    ledger_list = []
    for key in sorted(ledger, key=lambda item: (item[0] or "", item[1] or "")):
        row = ledger[key]
        fields = row.get("fields") or {}
        cents = fields.get("payable_amount_cents")
        if cents is None:
            cents = fields.get("amount_cents")
        if cents is None:
            cents = fields.get("allocated_amount_cents")
        source = row.get("source") or {}
        source_link = ("<a href=\"source-%s-%s.html\">查看</a>"
                       % (esc(source.get("sheet")), esc(source.get("excel_row")))
                       if source.get("excel_row") is not None else "—")
        status = display_status(row.get("status"))
        cells = [esc(LEDGER_TYPE_LABEL.get(row.get("ledger_type"), "账务")),
                 "<a href=\"ledger-%s-%s.html\">%s</a>"
                 % (esc(key[0]), esc(key[1]), esc(key[1])),
                 esc(status), esc(cents if cents is not None else "—"),
                 esc(SHEET_LABEL.get(source.get("sheet"), "原表")), source_link]
        ledger_list.append({"cells": cells,
                            "class": list_status_class(status),
                            "review": row.get("review"),
                            "record_id": key[1], "record_type": "ledger",
                            "text": "%s %s %s" % (key[0], key[1], status)})
    add_list("全量台账", ["账务类型", "编号", MACHINE_RESULT, "金额（分）", "来源工作表", "查看"],
             ledger_list, "all-ledger", "全量账务行（含机器核对结果与来源）")
    voucher_list = []
    for voucher_id in sorted(vouchers):
        entry = vouchers[voucher_id]
        status = entry.get("status", "已取得")
        cells = [esc(VOUCHER_TYPE_LABEL.get(entry.get("voucher_type"), "凭证")),
                 "<a href=\"voucher-%s.html\">%s</a>" % (esc(voucher_id), esc(voucher_id)),
                 esc(status),
                 "<a href=\"voucher-%s.html\">查看</a>" % esc(voucher_id)]
        voucher_list.append({"cells": cells, "class": "ok" if status == "已取得" else "neutral",
                             "review": entry.get("review"),
                             "record_id": voucher_id, "record_type": "voucher",
                             "text": "%s %s" % (voucher_id, status)})
    add_list("全量凭证", ["凭证类型", "凭证编号", "机器核对结果（程序）", "查看"], voucher_list,
             "all-vouchers", "全量凭证（含机器核对结果）")
    source_list = []
    for key in sorted(sources, key=lambda item: (item[0] or "", item[1] or 0)):
        row = sources[key]
        status = "已涉及" if key in involved_sources else NOT_INCLUDED
        cells = [esc(SHEET_LABEL.get(row.get("sheet"), "原表")),
                 esc(row.get("excel_row")), esc(status),
                 "<a href=\"source-%s-%s.html\">查看</a>" % (esc(key[0]), esc(key[1]))]
        source_list.append({"cells": cells,
                            "class": "ok" if key in involved_sources else "neutral",
                            "review": row.get("review"),
                            "record_id": "%s!%s" % (row.get("sheet"), row.get("excel_row")),
                            "record_type": "source",
                            "text": "%s %s %s" % (row.get("sheet"), row.get("excel_row"), status)})
    add_list("全量原始表行", ["工作表", "行号", "机器核对结果（程序）", "查看"], source_list,
             "all-source", "四张表全部数据行（含机器核对结果）")
    pages["records.html"] = render_records_page(index)
    pages["guide.html"] = render_guide_page()
    if WORKLIST_PRESENT:
        pages["audit-followup.html"] = render_audit_worklist(index, version)
    if ENGAGEMENT_PRESENT:
        pages["engagement.html"] = render_engagement_page(index, version)
        pages["population.html"] = render_population_page(index, version)
        pages["issues.html"] = render_issues_page(index, version)
        pages["period-end.html"] = render_period_end_page(index, version)
        pages["audit-adjustments.html"] = render_adjustments_page(index, version)
        pages["review-work.html"] = render_review_work_page(index, version)
        for issue in index["engagement"].get("issues") or []:
            filename = issue_filename(issue.get("issue_id"))
            if filename in pages:
                raise SiteError("content", "业务事项编号重复", field="engagement.issues.issue_id")
            pages[filename] = render_issue_page(index, issue, version)
    if GL_PRESENT:
        pages["gl-trial-balance.html"] = render_gl_trial_page(index["gl"], version)
        pages["gl-journal.html"] = render_gl_journal_page(index["gl"], version)
        pages["gl-ledger.html"] = render_gl_ledger_page(index["gl"], version)
        pages["gl-report.html"] = render_gl_report_page(index["gl"], version)
        pages["gl-bank.html"] = render_gl_bank_page(index["gl"], version)
        pages["gl-checks.html"] = render_gl_checks_page(index["gl"], version)
        for attachment in (index["gl"].get("attachment_index") or {}).get("attachments") or []:
            name = gl_attachment_filename(attachment.get("voucher_id"))
            if name in pages:
                raise SiteError("content", "GL附件索引编号重复",
                                field="gl.attachment_index.attachments.voucher_id")
            pages[name] = render_gl_attachment_page(index["gl"], attachment, version)
    for key in sorted(ledger, key=lambda item: (item[0] or "", item[1] or "")):
        if key[0] == "AP":
            pages["business-%s.html" % key[1]] = render_business_page(
                ledger[key], ledger, vouchers, sources, version)
    out_dir.mkdir(parents=True, exist_ok=True)
    if ENGAGEMENT_PRESENT:
        with (out_dir / "review-template.json").open("xb") as handle:
            handle.write(json.dumps(review_template(index["engagement"]), ensure_ascii=False,
                                    indent=2).encode("utf-8") + b"\n")
    total_bytes = 0
    for name in sorted(pages):
        payload = pages[name].replace(NAV_MARKER.encode("utf-8"), grouped_navigation(name))
        payload = payload.replace('<a href="index.html">问题清单</a>'.encode("utf-8"), '<a href="index.html#findings">发现明细</a>'.encode("utf-8"))
        (out_dir / name).write_bytes(payload)
        total_bytes += len(payload)
    for name in ("trace_index.json",):
        if (out_dir / name).exists():
            raise SiteError("usage", "输出目录已含同名文件：%s" % name)
    print(json.dumps({"status": "PASS", "cases": len(cases), "pages": len(pages),
                      "index_pages": total_pages, "bytes": total_bytes,
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="TASK-049 证据链下钻 HTML")
    parser.add_argument("--index", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    index_path = Path(args.index)
    out_dir = Path(args.out_dir)
    try:
        if not index_path.is_file():
            raise SiteError("usage", "索引不存在：%s" % index_path)
        try:
            out_dir.resolve().relative_to(TEST_ROOT.resolve())
        except ValueError:
            raise SiteError("usage", "--out-dir 必须位于 %s 之下" % TEST_ROOT)
        if out_dir.exists():
            raise SiteError("usage", "--out-dir 必须从未存在：%s" % out_dir)
        if not out_dir.name.startswith(("task049_", "task051_", "task052_", "task053_", "task054_", "task057_")):
            raise SiteError("usage", "--out-dir 目录名必须以 task049_、task051_、task052_、task053_、task054_ 或 task057_ 开头")
        return build(index_path, out_dir)
    except SiteError as exc:
        print(json.dumps({"status": "ERROR", "kind": exc.kind, "error": str(exc),
                          "field": exc.field}, ensure_ascii=False))
        return 1 if exc.kind == "content" else 2


if __name__ == "__main__":
    raise SystemExit(main())
