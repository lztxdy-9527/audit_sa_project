#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Explicit semantic account roles; original account identifiers remain intact."""
from __future__ import annotations

ROLE_VERSION = "audit-account-roles-1.0"
LEGACY_ROLES = {"inventory": "1001", "bank": "1002", "payables": "2202", "capital": "3001"}
ROLE_TYPES = {"inventory": "ASSET", "bank": "ASSET", "payables": "LIABILITY", "capital": "EQUITY"}


class AccountRoleError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def resolve_account_roles(chart, document=None, source=None):
    if type(chart) is not dict or type(chart.get("accounts")) is not list:
        raise AccountRoleError("chart_of_accounts.accounts", "科目表必须为对象数组")
    accounts = {}
    for row in chart["accounts"]:
        if type(row) is not dict or type(row.get("code")) is not str or not row["code"]:
            raise AccountRoleError("chart_of_accounts.accounts", "科目编码必须为非空原字符串")
        if row["code"] in accounts:
            raise AccountRoleError("chart_of_accounts.accounts", "科目编码不得重复")
        accounts[row["code"]] = row
    legacy = document is None
    if legacy:
        roles = dict(LEGACY_ROLES)
    else:
        if (type(document) is not dict or set(document) != {"version", "roles"}
                or document.get("version") != ROLE_VERSION):
            raise AccountRoleError("account_roles", "角色文件必须使用audit-account-roles-1.0及闭合字段version/roles")
        roles = document.get("roles")
        if type(roles) is not dict or set(roles) != set(LEGACY_ROLES):
            raise AccountRoleError("account_roles.roles", "必须精确提供inventory/bank/payables/capital四角色")
        if any(type(value) is not str or not value.strip() for value in roles.values()):
            raise AccountRoleError("account_roles.roles", "角色目标必须为非空原科目编码字符串")
        if len(set(roles.values())) != len(roles):
            raise AccountRoleError("account_roles.roles", "不同角色不能重用同一科目")
        roles = dict(roles)
    for role, code in roles.items():
        if code not in accounts:
            raise AccountRoleError("account_roles.roles." + role, "角色引用不存在的科目：" + code)
        if accounts[code].get("type") != ROLE_TYPES[role]:
            raise AccountRoleError("account_roles.roles." + role, "角色科目类型不一致：" + code)
    return {"version": ROLE_VERSION, "roles": roles,
            "source": "LEGACY_SYNTHETIC_COMPATIBILITY" if legacy else (source or "account_roles.json"),
            "mapping_basis": "LEGACY_SAMPLE_ROLE_MAP" if legacy else "EXPLICIT_ACCOUNT_ROLES",
            "classification_pending": True,
            "note": ("旧合成包兼容：1001曾用于存货、3001用于资本，仅保留原样本映射，不代表通用会计科目表。"
                     if legacy else "角色定义语义，不重写来源ID；列报与款项实质仍需人工判断。")}


def analyze_payables(subsidiary, roles=None):
    roles = roles or LEGACY_ROLES
    account = roles["payables"]
    if type(subsidiary) is not dict or type(subsidiary.get("subsidiaries")) is not list:
        raise AccountRoleError("ledger_subsidiary.subsidiaries", "明细账必须提供结算单元对象数组")
    grouped = {}
    for index, row in enumerate(subsidiary["subsidiaries"]):
        if type(row) is not dict:
            raise AccountRoleError("ledger_subsidiary.subsidiaries[%d]" % index, "结算单元必须为对象")
        if row.get("account") != account:
            continue
        # An explicitly supplied malformed business ID must not silently become a
        # display name: that would change the grouping basis and hide bad input.
        if "object" in row:
            identifier = row["object"]
        else:
            identifier = row.get("name")
        if type(identifier) is not str or not identifier.strip():
            raise AccountRoleError("ledger_subsidiary.subsidiaries", "应付明细必须有明确结算单元object或name")
        debit, credit = row.get("closing_debit"), row.get("closing_credit")
        if type(debit) is not int or type(credit) is not int or debit < 0 or credit < 0:
            raise AccountRoleError("ledger_subsidiary.subsidiaries." + identifier, "结算单元期末借贷须为非负整数分")
        bucket = grouped.setdefault(identifier, {"settlement_unit": identifier, "source_name": row.get("name"),
                                                "closing_debit_cents": 0, "closing_credit_cents": 0,
                                                "business_refs": {}})
        references = row.get("business_refs", {})
        if type(references) is not dict or set(references) - {"payable_ids", "supplier_ids"}:
            raise AccountRoleError("ledger_subsidiary.subsidiaries.business_refs", "只接受明确payable_ids/supplier_ids关联")
        for key, values in references.items():
            if (type(values) is not list or any(type(value) is not str or not value for value in values)
                    or len(set(values)) != len(values)):
                raise AccountRoleError("ledger_subsidiary.subsidiaries.business_refs." + key, "业务关联必须为唯一原ID字符串数组")
            merged = bucket["business_refs"].setdefault(key, [])
            merged.extend(value for value in values if value not in merged)
        bucket["closing_debit_cents"] += debit
        bucket["closing_credit_cents"] += credit
    units = []
    for identifier in sorted(grouped):
        unit = grouped[identifier]
        net = unit["closing_debit_cents"] - unit["closing_credit_cents"]
        unit.update({"net_balance_cents": net, "classification_pending": True,
                     "debit_candidate_cents": max(net, 0), "credit_candidate_cents": max(-net, 0),
                     "action": "按本结算单元核对合同、收货/结算、退款及款项性质；借方不自动定性为预付，不跨单元抵销。"})
        units.append(unit)
    return {"account": account, "settlement_units": units,
            "debit_candidate_cents": sum(unit["debit_candidate_cents"] for unit in units),
            "credit_candidate_cents": sum(unit["credit_candidate_cents"] for unit in units),
            "classification_pending": True, "mapping_basis": "SETTLEMENT_UNIT_BALANCES_NO_NETTING",
            "note": "按提供的object/name识别结算单元；未判断合同净额结算权，不把借方自动认定预付。"}
