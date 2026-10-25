"""Chinese presentation only. Original identifiers, records and algorithms stay untouched."""
from html.parser import HTMLParser
from pathlib import PurePosixPath
import html
import json
import re

LABELS = {
 'total_cents_sum':'多张发票价税合计（各张发票含税金额相加）',
 'amount_cents_sum':'多张收货单金额合计（各张验收单金额相加）',
 'company':'单位名称','currency':'币种','cutoff_date':'截至日期','period_start':'期间开始','period_end':'期间结束',
 'allocations':'付款分摊明细','payables':'应付账款明细','payments':'付款与退款记录','suppliers':'供应商名录',
 'allocations_net_cents':'分摊明细净付款','allocations_pay_cents':'分摊明细付款合计','allocations_refund_cents':'分摊明细退款合计',
 'payables_cents':'应付账款合计','payments_gross_pay_cents':'付款记录付款合计','payments_net_cents':'付款记录净付款','payments_refund_cents':'付款记录退款合计',
 'payable_cents':'本项应付金额','rule_overpayment_cents':'超额付款待核查金额','ap_debit_balance_cents':'应付账款借方待核金额',
 'bank_period_pay_cents':'本期银行实际付款','bank_period_refund_cents':'本期银行实际收回','bank_period_net_pay_cents':'本期银行实际净付',
 'document':'来源资料','reference':'资料编号','source_kind':'资料来源性质','source_ref':'来源资料','source_refs':'来源资料',
 'method':'检查方式','note':'说明','limits':'使用限制','sample_count':'选取检查笔数','count':'笔数','kind':'类别','status':'处理情况',
 'field':'核对项目','actual':'本次记录','expected':'对照数值','observed':'本次记录','matched':'是否一致','classification':'待核查类别',
 'ledger_type':'业务类型','ledger_id':'业务编号','voucher_type':'凭据类别','voucher_id':'凭据编号','finding_id':'线索编号',
 'amount_cents':'金额','date':'日期','description':'事项说明','direction':'收付方向','side':'记录来源',
 'actor_id':'本人声明身份','reviewer_id':'复核人员声明身份','decided_at_raw':'本人决定日期','reviewed_at_raw':'本人填写日期',
 'reason':'判断理由','requested':'是否提出撤销','evidence_id':'凭据编号','evidence_refs':'支持资料编号','evidence_details':'支持资料内容',
 'receipt_refs':'收货资料编号','payment_refs':'期后付款编号','contract_ref':'合同编号','supplier_id':'供应商编号','ap_id':'应付单编号',
 'item_id':'事项编号','issue_id':'业务事项编号','source_file':'来源资料','source_row':'资料所在行','column_letter':'原表列',
 'excel_row':'原表行','raw_value':'原表填写内容','standard_value':'识别的原表值','sheet':'工作表','record_index':'资料序号',
 'clearing_date':'清算日期','current_clearing':'本期清算记录','cancellation_review':'撤销复核','age_days':'未清天数',
 'source_name':'账簿名称','settlement_unit':'结算对象','business_refs':'明确关联的业务','payable_ids':'应付单编号','supplier_ids':'供应商编号',
 'closing_debit_cents':'期末借方余额','closing_credit_cents':'期末贷方余额','debit_candidate_cents':'借方待核金额','credit_candidate_cents':'贷方待核金额',
 'net_balance_cents':'账面净余额','classification_pending':'是否仍待核实款项性质','action':'后续工作','mapping_basis':'科目对应依据',
 'bank':'银行存款','capital':'实收资本','inventory':'存货','source':'资料出处','covered':'已覆盖资料','not_covered':'尚未覆盖资料',
 'original_assessment_unchanged':'原初判是否保持不变','registration':'保存登记','registered_at_utc':'系统保存时间（世界标准时间）',
 'submission':'本人提交内容','procedures_performed':'已做的核查工作','explanation':'取得的解释','assessment':'本人判断',
 'provenance':'记录来源说明','fixture_source':'合成示例的来源','real_procedure_performed':'是否实施真实审计程序',
 'paid_total':'付款合计','refund_total':'退款合计','net_total':'净付款合计','overpayment':'超额付款待核查金额','payable_amount':'应付金额',
 'detail':'具体情况','match':'核对情况','summary':'汇总说明','checks':'核对项目','findings':'发现的线索','cases':'待核查事项',
 'bank_pending_items':'截至日尚待清算事项','period_end_candidate_cents':'期末待核查金额',
}
STATES = {
 'MATCHED_DECLARED_CONTROLS_ONLY':'与所提供的合成对照资料一致（资料真实性仍待核实）',
 'MATCHED':'数字核对一致','ALL_MATCHED':'所列数字均核对一致','DIFFERENCES':'存在差异，待核实','DIFFERENCE':'存在差异，待核实',
 'DIFFERENCES_FOUND':'发现待核实差异','FINDINGS_REMAIN':'仍有差异或待补记事项','NO_RECONCILIATION_DIFFERENCES':'未发现已执行核对项目的数字差异',
 'COMPLETED':'报告已生成','COMPLETED_WITH_FINDINGS':'报告已生成，仍有待处理事项','FAILED':'报告未完成','NOT_COMPLETED':'尚未完成核对',
 'REQUIRES_ADJUSTMENT':'企业有待核实补记事项','RECONCILING_ITEMS':'存在需核实的未达账项','NOT_PROVIDED':'未提供，不能视为没有',
 'PROVIDED':'已提供资料，仍需核实','PENDING':'待处理','PENDING_HUMAN_REVIEW':'待人工核查','SETTLED':'账面已结算',
 'APPROVED':'样本审批记录标记已批准','PAY':'付款','REFUND':'退款','OUT':'付款','IN':'收款','BOOK':'企业账簿','BANK':'银行对账单',
 'PAYMENT':'付款','ALLOCATION':'付款分摊','INVOICE':'发票','CONTRACT':'合同','BANK_RECEIPT':'银行回单','APPROVAL':'审批单','GOODS_RECEIPT':'收货验收单',
 'FULL_PROVIDED_POPULATION':'对已提供记录逐笔运行规则','FULL_PROVIDED_POPULATION_MACHINE_SCREENING':'对已提供记录逐笔运行规则',
 'NON_SETTLED_PAYMENTS_EXCLUDED_FROM_SETTLED_TOTALS':'未结算记录未计入已结算收付合计',
 'CANDIDATES_ONLY':'仅列待核查候选，尚未确认调整','PROPOSED_PENDING_HUMAN':'待人工判断是否调整，尚未入账',
 'NO_HUMAN_REVIEW_SAVED':'尚未保存人工复核记录','APPLIED_VERIFIED_SIDECARS':'已读取对应资料的独立复核记录',
 'NEEDS_EVIDENCE':'需补充证据','EVIDENCE_RECEIVED_PENDING_REVIEW':'已取得资料，待审阅','SUPPORTED_EXPLANATION':'解释已有资料支持（仍以本人核查为准）',
 'DIFFERENCE_PENDING':'差异尚待处理','UNABLE_TO_DETERMINE':'目前资料不足，暂不能判断',
 'RUNTIME_FACT_PACKET_ONLY':'当时的采购付款事实底稿','BANK_RECONCILIATION':'银行余额调节资料','POPULATION_COVERAGE':'资料总体与检查范围','PERIOD_END':'期末与期后资料',
 'UNRECORDED_LIABILITY_CANDIDATE':'可能存在未入账负债，待查','RECORDED_PAYABLE_LINKED':'已关联应付记录，仍需核实期间',
 'CUTOFF_CANDIDATE':'可能记入了错误期间，待查','POST_CUTOFF_RECEIPT_REVIEW':'截至日之后的收货，需判断所属期间',
 'PAYABLE_RELATION_CONFLICT':'供应商与应付关联不符，待查','SUBSEQUENT_PAYMENT_REQUIRES_PERIOD_ATTRIBUTION':'期后付款尚需核实属于哪个期间',
 'CROSS_PERIOD_REVIEW_REQUIRED':'前期未清项目仍需跨期核查','OPEN':'尚未清结','INVALID':'资料不一致，不能依赖此核对结果','INCOMPLETE':'资料未齐，无法完成核对',
 'BANK_RECONCILIATION_CANDIDATE':'银行未达账项候选','CLEARED_BY_SUPPLIED_SUBSEQUENT_RECORD':'已与提供的期后清算记录对应',
 'POSTED_BY_SUPPLIED_SUBSEQUENT_RECORD':'已与提供的期后补记记录对应','OPEN_REQUIRES_POSTING':'企业尚未记账，需核实后补记',
 'CLEARED_AFTER_CUTOFF':'按所提供资料，期后已清结','NOT_SUPPORTED':'尚缺支持资料','UNSUPPORTED':'尚缺支持资料','UNRESOLVED':'仍有未解释事项',
 'RECONCILED':'调节后金额相等，仍需审阅证据','RECONCILED_WITH_BOOK_ADJUSTMENTS':'调节后金额相等，企业仍需核实补记',
 'EXPLICIT_ACCOUNT_ROLES':'采用本次明确提供的科目对应关系','LEGACY_SAMPLE_ROLE_MAP':'沿用旧合成样本的科目对应关系','LEGACY_SYNTHETIC_COMPATIBILITY':'旧合成样本兼容说明',
 'SYNTHETIC_DESIGN_FIXTURE_NOT_AUTHENTICATED':'合成对照资料，未经原件真实性核实',
 'USER_AUTHORIZED_AGENT_DRAFTED_SYNTHETIC_FIXTURE':'经用户授权由程序助手拟定的合成演示记录，未实施真实审计程序',
 'SUBMITTED_HUMAN_DECLARATION_NOT_AUTHENTICATED':'本人提交的声明，未作身份认证',
 'PAYMENT_INSTRUCTION':'付款指令','BANK_ADVICE':'银行通知或回单','DEPOSIT_SLIP':'存入凭据','DEBIT':'借方','CREDIT':'贷方',
 'MISSING_VOUCHER':'未取得对应凭据','LEDGER_UNMATCHED':'企业账簿有记录，未找到银行对应记录','BANK_UNMATCHED':'银行有记录，未找到企业对应记录',
 'MISSING_VOUCHERS':'未取得的凭据','SOURCE_AUTHENTICITY':'资料来源真实性','CUTOFF':'记录是否归属本期','COMPLETENESS':'记录是否完整',
 'batch_normal':'本次采购付款合成演示批次','CNY':'人民币','GL':'会计账簿','AI':'人工智能建议','Excel':'电子表格',
 'Agent':'程序助手','CLI':'独立保存工具','JSON':'提交文件','sidecar':'独立复核记录','null':'尚未记录','None':'未提供','false':'否','true':'是',
 'fact_packet':'采购付款事实底稿','normalized.tables':'本次导入账务资料','bank_reconcile':'银行核对','voucher_match':'凭据核对','reclass_prepaid':'预付款项列报待核实',
}
FILES = {
 'source_control_report.json':'合成总体对照报告','population_controls.json':'总体控制说明','period_end.json':'收货及期后付款资料',
 'bank_business_links.json':'银行记录与业务对应说明','authorized_review_fixture.json':'经授权拟定的合成复核示例',
 'account_roles.json':'科目对应说明','bank_journal.json':'企业银行存款日记账','bank_statement.json':'银行对账单',
 'bank_reconciliation_support.json':'未达账项支持资料','bank_outstanding_opening.json':'前期未达账项清单',
 'attachment_index.json':'附件登记清单','fact_packet.json':'采购付款事实底稿','bank_reconcile_report.json':'银行核对报告',
 'voucher_match_report.json':'凭据核对报告','gl_reconcile_report.json':'会计账簿核对报告','trace_index.json':'证据关联登记',
 'input_manifest.json':'资料接收清单','supplementary_manifest.json':'补充资料清单','gl_manifest.json':'会计账簿资料清单',
 'review-template.json':'空白复核填写表','journal_entries.json':'记账凭证分录','ledger_general.json':'总账','ledger_subsidiary.json':'明细账',
 'trial_balance.json':'科目余额表','balance_sheet.json':'资产负债表','chart_of_accounts.json':'会计科目表',
}
GLOSSARY = {
 '总体':'本次准备检查的全部相关记录。例如本月提供的所有付款记录；资料是否齐全仍需另外核实。',
 '覆盖':'本次实际处理或检查了哪些记录。程序处理全部已提供记录，不等于审计师逐笔核查了原件。',
 '独立对照':'另行提供的笔数或金额汇总，用来与本次导入结果比较；不能用同一份导入结果自己对自己证明完整。',
 '控制合计':'先把笔数或金额加总，再与另一份汇总比较，帮助发现少导、多导或金额差错。',
 '勾稽':'把相互关联的数字对照，看是否能对应得上；数字对上并不代表交易一定真实。',
 '净付款':'付款金额减去有效退款后的金额。例如付出1万元、收到退款1000元，净付款为9000元。',
 '净付':'付款金额减去有效退款后的金额。',
 '付款分摊':'说明一笔付款用来结算哪张应付单；分摊记录与付款记录是同一资金的不同视角，不能重复相加。',
 '未达账项':'企业账簿与银行对账单因记账或清算时间不同，暂时只在一方出现的收付款；先查原因，不能见差额就当未达。',
 '余额调节表':'从企业账面余额和银行对账单余额分别加减已核实的差异，说明两边为何不同；调平不等于已经补做分录。',
 '银行已收、企业未收':'银行已经记录收款，企业账簿尚未记录；需核实款项性质和期间，再决定如何补记。',
 '银行已付、企业未付':'银行已经记录付款，企业账簿尚未记录；需取得凭据并判断是否应补记。',
 '企业已收、银行未收':'企业账簿已记收款，但截至日银行尚未记收款；需追查存入凭据和期后到账。',
 '企业已付、银行未付':'企业账簿已记付款，但截至日银行尚未清算；需追查付款指令和期后扣款。',
 '期后':'本次截至日期之后。例如截至9月30日，10月发生的收付款就是期后记录。',
 '期末反查':'从期末收货、期后付款往回查，寻找本来可能应在本期入账却未找到的负债。',
 '截止':'检查交易是否记入正确的会计期间。例如9月已形成的负债是否误记到10月；不能只看付款日期。',
 '完整性':'应该记入的交易或负债有没有漏记。',
 '未入账负债':'可能已经发生、按会计确认条件应记录，但账上尚未找到的负债；本系统只提出候选，须继续核实。',
 '拟调整':'发现问题后待考虑的账务处理建议；尚未由人确认、也没有实际记入账簿。',
 '应付账款借方余额':'通常表示对某结算对象的付款等借方记录多于已记应付及其他贷方记录；可能涉及预付、漏记或差错，不能直接定性。',
 '借方余额':'账户按借贷记账后的借方净余额；含义要结合科目性质判断，不表示一定亏损。',
 '贷方余额':'账户按借贷记账后的贷方净余额；含义要结合科目性质判断。',
 '重分类':'核实款项性质后，把金额放到更合适的报表项目，通常不改变总金额；不能未经核实自动改列。',
 '列报':'金额及说明在财务报表中放在哪里、怎样展示。',
 '实质性程序':'为判断金额或披露是否存在重大错报而实施的核查，例如检查原件、函证、重新计算。规则筛查不等于这些工作已做完。',
 '函证':'由审计人员控制询问过程，请银行或往来单位直接回复信息，帮助取得外部证据。',
 '认定':'财务报表隐含的具体说法，例如交易发生过、金额正确、没有漏记；审计程序要针对这些说法取证。',
 '统计抽样':'按抽样规则选取部分记录并评价总体的方法；只挑异常项目检查，不能直接当统计抽样。',
 '重要性':'结合金额、性质和使用者决策判断问题是否重要，需要审计师确定；不是程序自动给定。',
 '初判':'审计人员基于当时已列明资料作出的初步判断；不自动覆盖后来新增资料，也不是最终审计结论。',
 '复核':'再次检查已做工作、证据和判断，关注是否有遗漏或依据不足。',
 '结算对象':'这笔应收、应付或资金往来对应的具体单位、个人或业务对象。',
 '滚动':'从期初余额，加上本期增加、减去本期减少，推算期末余额。',
}
GLOSSARY.update({
 '分摊':'在本项目中，说明一笔付款分别用于结算哪些应付单；它与付款主表是同一笔资金的不同记录，不能重复相加。',
 '核销':'核对相关记录后确认对应关系或结清情况；本系统只跟踪所提供的清算记录，不自动注销或改写账簿。',
 '审计认定':'财务报表隐含的具体说法，例如交易真实发生、金额正确、没有漏记；需用相应程序取得证据。',
 '截止测试':'检查交易是否记入正确期间，例如9月形成的负债有没有漏到10月；须结合合同及验收事实。',
 '预付账款':'通常是按合同预先支付、尚待对方提供货物或服务的款项；应付借方余额需先查明性质，不能自动当预付。',
 '货币资金':'企业持有的现金、银行存款及其他符合项目定义的货币性资金；不同资金性质须核实。',
 '试算平衡':'把借方和贷方发生额或余额相加比较是否平衡；借贷相等仍可能存在漏记、重复或科目用错。',
 '受限资金':'因冻结、质押或其他限制而不能自由使用的资金，需核实限制及财务报表说明。',
 '透支':'银行账户支出超过可用存款而形成的欠款情形，需结合协议判断金额及列报。',
 '抵销':'把两个金额相互冲减；是否允许按净额列示要核实条件，不能为了调平自行相抵。',
 '履约':'合同约定的交货、验收或服务等义务已经完成到什么程度；会影响款项性质和所属期间。',
 '账龄':'从某笔事项发生或入账至截至日期已经经过的时间，用于关注长期未结清项目。',
})
STATES.update({'gl.bank_reconcile.reconciliation':'银行余额调节资料','gl':'会计账簿','unmatched':'未找到对应记录的事项','ledger_unmatched':'企业账簿未对应项目','bank_unmatched':'银行未对应项目','reconciliation':'余额调节资料'})

HIDDEN_KEYS = {'sha256','file_sha256','record_file_sha256','record_fingerprint','materials_fingerprint','byte_size','version','registration_version','record_byte_size','file_identity','engine_files'}

def label(key):
    key = str(key)
    if key.startswith('counts.'):
        return LABELS.get(key.split('.')[-1], '资料记录') + '笔数'
    return LABELS.get(key, LABELS.get(key.split('.')[-1], '补充资料'))

def amount(value):
    if type(value) is not int:return '未提供，不能视为零'
    whole, fraction = divmod(abs(value),100)
    return ('-' if value < 0 else '') + f'{whole:,}.{fraction:02d} 元'

def text(value, key=None):
    if value is None:return '未提供／尚未判断'
    if type(value) is bool:return '是' if value else '否'
    if type(value) is int:
        return amount(value) if key and (str(key).endswith('_cents') or key in ('paid_total','net_total','overpayment','refund_total','payable_amount')) else str(value)
    if type(value) is dict:
        pairs=[label(k)+'：'+text(v,k) for k,v in value.items() if k not in HIDDEN_KEYS]
        return '；'.join(pairs) or '保存校验信息已另行保留'
    if type(value) in (list,tuple):return '；'.join(text(v,key) for v in value) if value else '未列示项目'
    return visible(str(value))

def visible(value):
    # Structured input is formatted as business entries, never exposed as a dump.
    stripped=value.strip()
    if stripped.startswith(('{','[')):
        try:return text(json.loads(stripped))
        except (ValueError,TypeError):pass
    # Some old explanations embed a technical object inside a Chinese sentence.
    opening=value.find('{')
    if opening >= 0:
        try:
            obj,end=json.JSONDecoder().raw_decode(value[opening:])
            value=value[:opening]+text(obj)+value[opening+end:]
        except (ValueError,TypeError):pass
    value=re.sub(r"\['([^'\]]*)'\]",r'“\1”',value)
    followup_kinds={'AP-DEBIT':'应付借方','BANK-BANK_UNMATCHED':'银行未对应记录','BANK-LEDGER_UNMATCHED':'企业账簿未对应记录',
        'BANK-BANK':'银行事项','BANK-LEDGER':'账簿事项','CUTOFF-COMPLETENESS':'期末完整性','SOURCE-AUTHENTICITY':'资料来源真实性',
        'VOUCHER-MISSING_VOUCHERS':'凭据缺失','VOUCHER-MISSING':'凭据缺失','GL-bank_reconcile':'银行余额调节','RULE-R02':'超额付款线索'}
    def followup_name(match):
        code=match.group()[len('FOLLOWUP-'):]
        for original,chinese in sorted(followup_kinds.items(),key=lambda v:-len(v[0])):
            if code.startswith(original):return chinese+'跟进'+code[len(original):].replace('-',' ')
        return '跟进事项'+code
    value=re.sub(r'FOLLOWUP-[A-Za-z0-9_:-]+',followup_name,value)
    value=value.replace('ADJ-','拟调整：').replace('SYNTHETIC-POPULATION-CONTROL-061','合成总体对照061')
    value=value.replace('SYNTHETIC-','合成凭据：').replace('EXPLICIT-LINK','明确关联说明')
    # File locations are replaced by their business document names, links stay unchanged.
    value=re.sub(r'(?:[A-Za-z]:[/\\])?(?:[A-Za-z0-9_.-]+[/\\])+[A-Za-z0-9_.-]+(?:\.json|\.py|\.xlsx)?', lambda m: FILES.get(PurePosixPath(m.group().replace('\\','/')).name,'本次已登记的来源资料'),value)
    value=re.sub(r'\b[0-9a-fA-F]{32,64}\b','资料保存校验已另行记录',value)
    for word,replacement in sorted(FILES.items(),key=lambda kv:-len(kv[0])):
        value=value.replace(word,replacement)
    replacements={**LABELS,**STATES,'control_totals':'金额对照','counts':'记录笔数','AP':'应付单','ID':'编号','SHA-256':'资料保存校验','SHA':'资料保存校验','GL':'会计账簿','JSON':'提交文件'}
    pattern=r'(?<![A-Za-z0-9_-])(?:'+ '|'.join(re.escape(k) for k in sorted(replacements,key=len,reverse=True))+r')(?![A-Za-z0-9_-])'
    value=re.sub(pattern,lambda m: replacements[m.group()],value)
    value=value.replace('（整数分；各口径不相加）','（人民币元；不同口径不重复相加）')
    value=re.sub(r'\bISSUE-(\d+)\b',r'事项\1',value)
    value=re.sub(r'\bCASE-(\d+)\b',r'线索\1',value)
    value=re.sub(r'\bISSUE-BANK-BANK-(\d+)\b',r'银行事项\1',value)
    value=value.replace('ISSUE-PERIOD-END-GR061-UNLINKED','期末事项（未关联应付）')
    value=value.replace('PERIOD-END-GR061-UNLINKED','期末记录（未关联应付）').replace('PERIOD-END-GR061-RECORDED','期末记录（已关联应付）')
    value=value.replace('GR061-UNLINKED','收货记录061（未关联应付）').replace('GR061-RECORDED','收货记录061（已关联应付）')
    value=value.replace('SP061-UNLINKED','期后付款061（未关联应付）').replace('SP061-RECORDED','期后付款061（已关联应付）')
    value=value.replace('元数据','登记说明').replace('sidecar','独立复核记录')
    return value

_TERM=re.compile('|'.join(re.escape(k) for k in sorted(GLOSSARY,key=len,reverse=True)))
def explained(value, glossary=True):
    if not glossary:return html.escape(value)
    out=[];start=0
    for m in _TERM.finditer(value):
        out.append(html.escape(value[start:m.start()]));word=m.group()
        out.append('<abbr class="audit-term" tabindex="0" title="'+html.escape(GLOSSARY[word],quote=True)+'">'+html.escape(word)+'</abbr>');start=m.end()
    out.append(html.escape(value[start:]));return ''.join(out)

class _ChinesePage(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.out=[];self.stack=[]
    def handle_decl(self,decl):self.out.append('<!'+decl+'>')
    def handle_comment(self,data):self.out.append('<!--'+data+'-->')
    def handle_starttag(self,tag,attrs):
        self.out.append(self.get_starttag_text())
        if tag not in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):
            self.stack.append((tag,dict(attrs)))
    def handle_startendtag(self,tag,attrs):self.out.append(self.get_starttag_text())
    def handle_endtag(self,tag):
        self.out.append('</'+tag+'>')
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:self.stack=self.stack[:i];break
    def handle_data(self,data):
        if any(t in ('script','style') for t,a in self.stack):self.out.append(data);return
        preserve=any(a.get('data-human-original')=='true' or t=='textarea' for t,a in self.stack)
        plain=data if preserve else visible(data)
        self.out.append(explained(plain,not preserve and not any(t in ('title','option','abbr') for t,a in self.stack)))

def localize_html(raw):
    was_bytes=isinstance(raw,bytes);p=_ChinesePage();p.feed(raw.decode('utf-8') if was_bytes else raw);p.close();out=''.join(p.out)
    return out.encode('utf-8') if was_bytes else out

def glossary_html():
    rows=''.join('<tr><th>'+html.escape(k)+'</th><td>'+html.escape(v)+'</td></tr>' for k,v in GLOSSARY.items())
    return '<h1>会计与审计用语小词典</h1><p>页面上带点状下划线的词可以用鼠标悬停，或用键盘切换到该词查看解释。手机可直接看本页。</p><table><thead><tr><th>用语</th><th>通俗解释</th></tr></thead><tbody>'+rows+'</tbody></table>'
