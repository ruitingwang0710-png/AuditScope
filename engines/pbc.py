"""
engines/pbc.py - Client request list (PBC) suggestions (P1, module 8)
====================================================================
A catalogue of documents commonly requested from the client, organised by
business cycle, and a function that suggests requests from what the
engagement already knows: statement lines with balances, risks, missing core
documents, failed data checks and group facts. Each suggestion says why it
was made; the auditor decides what is actually sent. Pure functions.
"""
from __future__ import annotations

CATALOG: dict[str, list[tuple[str, str]]] = {
    "货币资金及融资循环": [
        ("银行账户清单", "核对账户完整性，确定函证范围"), ("银行对账单", "核对期末余额"),
        ("银行存款余额调节表", "检查未达账项"), ("已注销银行账户资料", "确认账户完整性"),
        ("借款合同", "核对借款条款、担保及一年内到期部分"), ("利息计算明细", "重新计算利息费用"),
        ("函证相关资料", "银行及往来函证")],
    "销售与收款循环": [
        ("收入明细", "收入总体及抽样"), ("销售合同", "履约义务及收入确认时点"),
        ("销售订单", "交易发生"), ("发货单", "发生及截止"), ("验收单", "控制权转移时点"),
        ("销售发票", "准确性"), ("收款记录", "存在及回款"), ("应收账款账龄分析", "坏账准备计提"),
        ("期后回款", "应收账款存在及可收回性"), ("坏账准备计算资料", "会计估计")],
    "采购与付款循环": [
        ("采购明细", "采购总体"), ("供应商清单", "关联方及异常供应商"), ("采购合同", "条款核对"),
        ("采购订单", "交易发生"), ("入库单", "存货及成本截止"), ("采购发票", "准确性"),
        ("付款记录", "付款真实性"), ("应付账款明细", "完整性"), ("期后付款", "未入账负债")],
    "生产与存货循环": [
        ("存货收发存明细", "存货数量及金额勾稽"), ("库存台账", "存货存在"),
        ("盘点表", "监盘及存在"), ("生产成本计算表", "成本准确性"),
        ("制造费用分配表", "成本分配"), ("存货库龄", "跌价迹象"),
        ("存货跌价准备计算资料", "会计估计")],
    "固定资产及投资循环": [
        ("固定资产卡片", "存在及权属"), ("固定资产新增及处置明细", "资本化及处置损益"),
        ("折旧计算表", "重新计算折旧"), ("在建工程明细", "转固时点"), ("工程合同", "资本化依据"),
        ("长期股权投资明细", "投资核算方法"), ("投资协议", "控制、共同控制或重大影响判断")],
    "薪酬及费用循环": [
        ("员工清单", "人数及薪酬合理性"), ("工资明细", "薪酬准确性"), ("奖金计算表", "计提依据"),
        ("社保及公积金资料", "完整性"), ("销售费用明细", "费用发生及截止"),
        ("管理费用明细", "费用发生及截止"), ("研发费用明细", "费用归集"), ("财务费用明细", "利息及汇兑")],
    "研发支出": [
        ("研发项目清单", "项目归集"), ("立项资料", "研发活动认定"), ("项目预算", "费用合理性"),
        ("研发人员清单", "人工归集"), ("工时记录", "人工分摊"), ("研发人工成本", "费用准确性"),
        ("材料领用记录", "材料归集"), ("委外研发合同", "委外费用"),
        ("研发支出费用化及资本化明细", "资本化条件（会计确认，与税务加计扣除、高新技术企业认定分别判断）"),
        ("分摊计算资料", "共用费用分摊"), ("研发项目进度资料", "资本化时点")],
    "集团及其他事项": [
        ("合并底稿", "合并过程"), ("合并抵销分录", "抵销完整性"), ("内部往来余额", "往来核对"),
        ("内部交易明细", "内部交易抵销"), ("关联方清单", "关联方识别（第1323号）"),
        ("关联交易明细", "关联交易披露"), ("重大合同", "承诺及或有事项"), ("诉讼事项", "预计负债"),
        ("期后事项", "期后调整或披露（第1332号）"), ("持续经营相关资料", "持续经营评估（第1324号）"),
        ("重要会计估计相关资料", "会计估计（第1321号）")],
}
CYCLE_OF_LINE = {
    "货币资金及融资循环": ["货币资金", "短期借款", "长期借款", "应付债券", "一年内到期的非流动负债",
                    "租赁负债", "财务费用"],
    "销售与收款循环": ["营业收入", "应收账款", "应收票据", "应收款项融资", "合同资产", "合同负债",
                "预收款项"],
    "采购与付款循环": ["应付账款", "应付票据", "预付款项"],
    "生产与存货循环": ["存货", "营业成本"],
    "固定资产及投资循环": ["固定资产", "在建工程", "无形资产", "使用权资产", "长期股权投资",
                   "投资收益", "开发支出"],
    "薪酬及费用循环": ["应付职工薪酬", "销售费用", "管理费用"],
    "研发支出": ["研发费用", "开发支出"],
}
# items that support a statement line with a balance (the cycle's other items stay
# available to add by hand)
LINE_ITEMS = {
    "货币资金": ["银行账户清单", "银行对账单", "银行存款余额调节表"],
    "应收账款": ["应收账款账龄分析", "期后回款", "坏账准备计算资料"],
    "合同资产": ["销售合同", "验收单"], "合同负债": ["销售合同"], "预收款项": ["销售合同"],
    "营业收入": ["收入明细", "销售合同", "发货单", "验收单"],
    "预付款项": ["采购合同", "付款记录"],
    "应付账款": ["应付账款明细", "期后付款", "供应商清单"],
    "存货": ["存货收发存明细", "盘点表", "存货库龄"],
    "营业成本": ["存货收发存明细", "生产成本计算表"],
    "固定资产": ["固定资产卡片", "固定资产新增及处置明细", "折旧计算表"],
    "在建工程": ["在建工程明细", "工程合同"],
    "长期股权投资": ["长期股权投资明细", "投资协议"], "投资收益": ["长期股权投资明细"],
    "短期借款": ["借款合同", "利息计算明细"], "长期借款": ["借款合同", "利息计算明细"],
    "应付职工薪酬": ["工资明细", "社保及公积金资料"],
    "销售费用": ["销售费用明细"], "管理费用": ["管理费用明细"], "财务费用": ["财务费用明细"],
    "研发费用": ["研发项目清单", "研发支出费用化及资本化明细", "工时记录"],
    "开发支出": ["研发支出费用化及资本化明细", "研发项目进度资料"],
}
# items worth asking for first when a line carries a (significant) risk
RISK_ITEMS = {"营业收入": ["销售合同", "发货单", "验收单", "期后回款"],
              "应收账款": ["应收账款账龄分析", "期后回款", "坏账准备计算资料"],
              "存货": ["盘点表", "存货库龄", "存货跌价准备计算资料"],
              "研发费用": ["研发项目清单", "工时记录", "研发支出费用化及资本化明细"],
              "其他应收款": ["关联方清单", "关联交易明细"]}
STATUSES = ["待发送", "已发送", "部分收到", "已收到", "逾期", "不适用"]
STATUSES_EN = {"待发送": "To send", "已发送": "Sent", "部分收到": "Partly received",
               "已收到": "Received", "逾期": "Overdue", "不适用": "Not applicable"}
ITEMS_EN = {}   # bilingual export uses the Chinese names; English left to the user


def purpose_of(cycle: str, item: str) -> str:
    return next((p for i, p in CATALOG.get(cycle, []) if i == item), "")


def cycle_of(line: str | None) -> str | None:
    return next((c for c, ls in CYCLE_OF_LINE.items() if line in ls), None)


def suggest(lines_in_scope: list[dict], risks: list[dict], missing_docs: list[str],
            failed_checks: list[dict], is_group: bool, has_ic: bool,
            existing: set[tuple[str | None, str]]) -> list[dict]:
    """
    lines_in_scope: [{"entity", "line", "amount", "basis"}] - lines with
    balances in detailed scope (basis says which threshold was used); risks:
    register rows; missing_docs: core documents not yet received; failed_checks:
    TB / X checks that failed; existing: {(entity, item)}
    already requested. Returns suggestions with a reason each.
    """
    out: list[dict] = []
    seen = set(existing)

    def add(cycle, item, entity, line, reason, risk_id=None):
        k = (entity, item)
        if k in seen:
            return
        seen.add(k)
        out.append({"cycle": cycle, "item": item, "purpose": purpose_of(cycle, item),
                    "entity": entity, "fs_line": line, "risk_id": risk_id, "reason": reason})

    for r in risks:
        for item in RISK_ITEMS.get(r.get("fs_line") or "", []):
            add(cycle_of(r.get("fs_line")) or "集团及其他事项", item, r.get("entity"), r.get("fs_line"),
                f"风险：{r.get('title')}", r.get("risk_id"))
        if r.get("kind") and "收入" in r["kind"] and not r.get("rebutted"):
            for item in ("销售合同", "验收单", "期后回款"):
                add("销售与收款循环", item, r.get("entity"), "营业收入", "收入确认舞弊风险假定",
                    r.get("risk_id"))
    for ln in lines_in_scope:
        cyc = cycle_of(ln["line"])
        for item in LINE_ITEMS.get(ln["line"], []):
            add(cyc or "集团及其他事项", item, ln.get("entity"), ln["line"],
                f"{ln['line']} 金额 {ln['amount']:,.0f}" + (f"（≥ {ln['basis']}）"
                                                          if ln.get("basis") else ""))
    for d in missing_docs:
        add("集团及其他事项" if "集团" in d else "其他", d, None, None, "核心资料尚未取得")
    for ch in failed_checks:
        cid = ch.get("check_id")
        if cid == "TB-05":
            add("集团及其他事项", "上年度审计报告及审计调整", ch.get("entity"), None,
                "上期期末与本期期初不一致")
        elif cid == "X-04":
            add("集团及其他事项", "内部往来余额", None, None, "集团内部往来余额不一致")
        elif cid == "X-03":
            add("销售与收款循环", "应收账款账龄分析", ch.get("entity"), "应收账款",
                "科目组成明细与余额表不一致")
        elif cid in ("J-06", "J-02"):
            add("集团及其他事项", "完整序时账（含全部凭证）", ch.get("entity"), None,
                "序时账与余额表发生额不一致或凭证号不连续")
    if is_group:
        for item in ("合并底稿", "合并抵销分录", "关联方清单"):
            add("集团及其他事项", item, None, None, "集团审计")
        if has_ic:
            add("集团及其他事项", "内部交易明细", None, None, "存在集团内部往来")
    for item in ("期后事项", "诉讼事项"):
        add("集团及其他事项", item, None, None, "每项审计业务均需考虑")
    return out


def next_id(existing_ids: list[str]) -> str:
    n = max((int(x.split("-")[1]) for x in existing_ids if x and x.startswith("PBC-")
             and x.split("-")[1].isdigit()), default=0)
    return f"PBC-{n + 1:03d}"
