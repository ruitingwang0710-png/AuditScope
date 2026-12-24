"""
demo_cn.py - 华辰科技集团 simulated client files (P0, P1, P2, V4.3, V4.4)
==========================================================================
A fictitious Chinese group whose companies send their trial balances the way
real clients do - from different finance systems, with different charts of
accounts, units, header layouts and mistakes:

  华辰科技集团有限公司（母公司）  用友 U8 style, two-row header with merged cells,
                                 auxiliary customer/supplier rows, P&L not
                                 yet closed, a total row and signatures
  华辰智能制造有限公司            金蝶 K3 style December TB: opening / period /
                                 本年累计 / closing, P&L closed monthly, old
                                 account names (产品销售收入, 营业费用), formula
                                 total row, a hidden column
  华辰销售有限公司                金蝶云星空 style in 万元, one balance column
                                 relative to the account's normal side
  华辰研发科技有限公司            the client's own CSV in GBK, text amounts with
                                 thousands separators and brackets, new in
                                 2026 (no prior year), closing does NOT balance
  华辰数字服务有限公司            用友 NC style, dotted codes, header without
                                 merged cells, a sub-account missing from the
                                 export, prior-year closing != opening
  华辰科技（香港）有限公司         SAP style in English, HKD, signed balances,
                                 six-digit codes

P1 adds the sales company's journal, example FX rates and three
misstatements; P2 adds what the client's consolidation team sends: the
consolidation workpaper (the parent's column still on its first TB, the R&D
company's imbalance carried in), nine adjustment and elimination entries (an
intercompany balance and the unrealised profit not eliminated, NCI on share
capital only, no NCI share of profit) and the intercompany transaction and
balance details. V4.3 adds the sales company's expense claims to its journal
(19 claims just under a 50,000 approval limit, for JE-14; closing balances
unchanged) and its output e-invoices as 数电票 XML in a ZIP (38 simulated
invoices, marked as demo data, with fictional tax IDs; an invoice without
revenue, revenue without an invoice, a cut-off, an amount and a buyer that
differ, a red-letter invoice with the revenue not reversed, split invoicing).
V4.4 adds its two bank statements, one as an online-banking Excel export and
one as CICPA bank data (XML, T/CICPA 0104—2023), derived from the journal's
bank lines as they went through the bank (fictional account numbers):
receipts booked to the wrong account, a row deleted from the export, a
third-party receipt, a supplier paid to a person's account, an unbooked
receipt, money in and out within two days, and a year-end reconciling item.

Every figure is generated from double-entry postings, so the books balance
unless a mistake is planted on purpose. Workbooks carry a fixed timestamp
(BUILT), so rebuilding gives the same bytes. `EXPECTED` lists each planted issue
and the result the system must report (tests/test_demo_cn.py).
All names, codes and amounts are invented.
"""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import io
import os
import random
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_DIR = os.path.join(HERE, "data", "demo_cn")

PARENT = "华辰科技集团有限公司"
MFG = "华辰智能制造有限公司"
SALES = "华辰销售有限公司"
RND = "华辰研发科技有限公司"
SVC = "华辰数字服务有限公司"
HK = "华辰科技（香港）有限公司"
ASSOC = "江苏辰远新材料有限公司"


# ----------------------------------------------------------------- ledger
class Ledger:
    """Leaf accounts keyed 'code' or 'code|auxiliary'; parents are summed."""

    def __init__(self, names: dict[str, str], opening: dict[str, float],
                 balance_to: str | None = None):
        self.names = names
        self.open = defaultdict(float, opening)
        if balance_to:
            self.open[balance_to] -= round(sum(self.open.values()), 2)
        self.dr = defaultdict(float)
        self.cr = defaultdict(float)

    def post(self, txns):
        for d, c, amt in txns:
            self.dr[d] += amt
            self.cr[c] += amt

    def bal(self, k) -> float:
        return round(self.open[k] + self.dr[k] - self.cr[k], 2)

    def close_pl(self, target: str, pl_prefix: str = "6"):
        for k in list(set(self.open) | set(self.dr) | set(self.cr)):
            if k.split("|")[0].startswith(pl_prefix):
                b = self.bal(k)
                if b > 0:
                    self.post([(target, k, b)])
                elif b < 0:
                    self.post([(k, target, -b)])

    def leaves(self):
        return sorted(set(self.open) | set(self.dr) | set(self.cr))

    def rows(self, ytd: "Ledger | None" = None) -> list[dict]:
        """Every account in `names` order with summed leaves."""
        leaves = self.leaves()
        out = []
        for key, name in self.names.items():
            code, _, aux = key.partition("|")
            if aux:
                members = [key]
            else:
                members = [k for k in leaves if k.split("|")[0].replace(".", "").startswith(
                    code.replace(".", ""))]
            if not members:
                continue
            o = round(sum(self.open[k] for k in members), 2)
            d = round(sum(self.dr[k] for k in members), 2)
            c = round(sum(self.cr[k] for k in members), 2)
            row = {"code": code, "name": name, "aux": aux, "open": o, "dr": d, "cr": c,
                   "close": round(o + d - c, 2)}
            if ytd is not None:
                row["ytd_dr"] = round(sum(ytd.dr[k] for k in members) + d, 2)
                row["ytd_cr"] = round(sum(ytd.cr[k] for k in members) + c, 2)
            out.append(row)
        return out


def _split(net: float) -> tuple[float, float]:
    return (net, 0.0) if net >= 0 else (0.0, -net)


# ----------------------------------------------------------------- companies
def parent_ledger(updated: bool = False) -> Ledger:
    names = {
        "1001": "库存现金", "1002": "银行存款", "100201": "工商银行上海分行",
        "100202": "招商银行上海分行", "1122": "应收账款",
        "1122|上海云启科技有限公司": "应收账款", "1122|北京星衡信息技术有限公司": "应收账款",
        "1122|深圳拓维电子有限公司": "应收账款", f"1122|{SALES}": "应收账款",
        "1123": "预付账款", "1221": "其他应收款", f"1221|{RND}": "其他应收款",
        "1221|员工备用金": "其他应收款", "1231": "坏账准备", "1405": "库存商品",
        "1511": "长期股权投资", "151101": MFG, "151102": SALES, "151103": RND,
        "151104": SVC, "151105": HK, "151106": ASSOC, "1601": "固定资产",
        "1602": "累计折旧", "1701": "无形资产", "1702": "累计摊销", "1811": "递延所得税资产",
        "2001": "短期借款", "2202": "应付账款", "2202|苏州精工机械有限公司": "应付账款",
        "2202|宁波华瑞电子有限公司": "应付账款", "2205": "合同负债", "2211": "应付职工薪酬",
        "221101": "工资", "221102": "社会保险费", "2221": "应交税费", "222101": "应交增值税",
        "222102": "应交企业所得税", "2241": "其他应付款", "2501": "长期借款",
        "4001": "实收资本", "4002": "资本公积", "4101": "盈余公积", "4104": "利润分配",
        "410401": "未分配利润", "6001": "主营业务收入", "6051": "其他业务收入",
        "6111": "投资收益", "6301": "营业外收入", "6401": "主营业务成本",
        "6403": "税金及附加", "6601": "销售费用", "6602": "管理费用", "660201": "职工薪酬",
        "660202": "折旧及摊销", "660203": "研发费用", "660204": "办公费", "6603": "财务费用",
        "6702": "信用减值损失", "6801": "所得税费用"}
    L = Ledger(names, {
        "1001": 52_300, "100201": 18_650_000, "100202": 6_420_000,
        "1122|上海云启科技有限公司": 8_300_000, "1122|北京星衡信息技术有限公司": 5_150_000,
        "1122|深圳拓维电子有限公司": 1_200_000, f"1122|{SALES}": 3_600_000,
        "1123": 950_000, "1221|员工备用金": 86_000, "1231": -820_000, "1405": 7_450_000,
        "151101": 60_000_000, "151102": 20_000_000, "151104": 4_900_000,
        "151105": 15_600_000, "151106": 9_000_000, "1601": 42_800_000,
        "1602": -13_600_000, "1701": 9_800_000, "1702": -2_450_000, "1811": 610_000,
        "2001": -15_000_000, "2202|苏州精工机械有限公司": -4_200_000,
        "2202|宁波华瑞电子有限公司": -2_950_000, "2205": -1_860_000, "221101": -1_320_000,
        "221102": -280_000, "222101": -460_000, "222102": -1_150_000, "2241": -1_380_000,
        "2501": -30_000_000, "4001": -100_000_000, "4002": -12_500_000,
        "4101": -6_200_000}, balance_to="410401")
    L.post([
        ("1122|上海云启科技有限公司", "6001", 30_000_000),
        ("1122|北京星衡信息技术有限公司", "6001", 22_000_000),
        ("1122|深圳拓维电子有限公司", "6001", 9_000_000), (f"1122|{SALES}", "6001", 25_000_000),
        ("100201", "6051", 1_200_000),
        ("100201", "1122|上海云启科技有限公司", 28_500_000),
        ("100201", "1122|北京星衡信息技术有限公司", 20_900_000),
        ("100202", "1122|深圳拓维电子有限公司", 11_000_000),
        ("100201", f"1122|{SALES}", 24_100_000),
        ("1405", "2202|苏州精工机械有限公司", 38_000_000),
        ("1405", "2202|宁波华瑞电子有限公司", 21_000_000), ("6401", "1405", 58_600_000),
        ("2202|苏州精工机械有限公司", "100201", 37_200_000),
        ("2202|宁波华瑞电子有限公司", "100201", 24_500_000), ("6403", "100201", 620_000),
        ("6601", "100201", 4_300_000), ("660201", "221101", 6_800_000),
        ("660202", "1602", 2_100_000), ("660202", "1702", 980_000),
        ("660203", "100202", 3_600_000), ("660204", "100201", 1_450_000),
        ("221101", "100201", 6_650_000), ("660201", "221102", 1_200_000),
        ("221102", "100201", 1_180_000), ("6603", "100201", 1_450_000),
        ("100201", "6111", 6_000_000), ("222101", "100201", 900_000),
        ("1601", "100202", 3_200_000), ("100201", "2001", 5_000_000),
        ("151103", "100201", 10_000_000), (f"1221|{RND}", "100202", 2_000_000),
        ("6702", "1231", 310_000), ("6801", "222102", 2_350_000),
        ("222102", "100201", 2_600_000)])
    if updated:   # the client's own year-end adjustments, sent as a new version
        L.post([("6001", "1122|深圳拓维电子有限公司", 1_500_000),   # cut-off: Jan 2027 sale
                ("100201", "6301", 250_000)])                     # grant received
    return L


def parent_prior_ledger() -> Ledger:
    """2025: closing balances equal the 2026 opening (P&L closed to 利润分配)."""
    cur = parent_ledger()
    names = {k: v for k, v in cur.names.items() if not k.startswith("6")}
    L = Ledger(names, {k: v for k, v in cur.open.items()})
    return L


def mfg_ledgers() -> tuple[Ledger, Ledger]:
    """(January-November, December) - the December TB shows both."""
    names = {"1002": "银行存款", "1122": "应收账款", "1231": "坏账准备", "1403": "原材料",
             "1405": "产成品", "1471": "存货跌价准备", "5001": "生产成本", "5101": "制造费用",
             "1601": "固定资产", "1602": "累计折旧", "1604": "在建工程", "2202": "应付账款",
             "2211": "应付职工薪酬", "2221": "应交税费", "2501": "长期借款", "4001": "实收资本",
             "4103": "本年利润", "4104": "利润分配", "6001": "产品销售收入",
             "6401": "产品销售成本", "6601": "营业费用", "6602": "管理费用", "6603": "财务费用",
             "6701": "资产减值损失", "6801": "所得税费用"}
    opening = {"1002": 9_800_000, "1122": 21_400_000, "1231": -1_070_000,
               "1403": 8_600_000, "1405": 12_300_000, "1471": -620_000, "5001": 2_900_000,
               "1601": 68_000_000, "1602": -24_500_000, "1604": 3_100_000,
               "2202": -14_800_000, "2211": -2_150_000, "2221": -1_640_000,
               "2501": -18_000_000, "4001": -60_000_000}
    year = [("1122", "6001", 128_000_000), ("1002", "1122", 124_600_000),
            ("1403", "2202", 71_000_000), ("2202", "1002", 69_800_000),
            ("5001", "1403", 70_200_000), ("5001", "2211", 18_600_000),
            ("6602", "2211", 5_200_000), ("6601", "2211", 3_100_000),
            ("2211", "1002", 26_700_000), ("5101", "1602", 6_300_000),
            ("5101", "1002", 4_100_000), ("5001", "5101", 10_400_000),
            ("1405", "5001", 98_500_000), ("6401", "1405", 96_900_000),
            ("6601", "1002", 2_400_000), ("6602", "1002", 3_300_000),
            ("6602", "1602", 700_000), ("6603", "1002", 980_000), ("6701", "1471", 410_000),
            ("1604", "1002", 2_600_000), ("2221", "1002", 2_100_000),
            ("6801", "2221", 2_050_000)]
    dec_share = {"6001", "6401"}                       # December carries 1/10 of these
    jan_nov, dec = [], []
    for d, c, a in year:
        if {d, c} & dec_share:
            jan_nov.append((d, c, a * 9 // 10))
            dec.append((d, c, a - a * 9 // 10))
        else:
            jan_nov.append((d, c, a))
    a = Ledger(names, opening, balance_to="4104")
    a.post(jan_nov)
    a.close_pl("4103")
    b = Ledger(names, {k: a.bal(k) for k in a.leaves()})
    b.post(dec)
    b.close_pl("4103")
    b.post([("4103", "4104", b.bal("4103"))])          # year-end: 本年利润 -> 利润分配
    return a, b


def sales_ledger() -> Ledger:
    names = {"1002": "银行存款", "100201": "中国银行", "100202": "建设银行",
             "1122": "应收账款", "1123": "预付账款", "1405": "库存商品", "1601": "固定资产",
             "1602": "累计折旧", "2202": "应付账款", "220201": PARENT,
             "220202": "其他供应商", "2203": "预收账款", "2211": "应付职工薪酬",
             "2221": "应交税费", "4001": "实收资本", "4104": "利润分配",
             "6001": "主营业务收入", "6401": "主营业务成本", "6601": "销售费用",
             "6602": "管理费用", "6603": "财务费用", "6801": "所得税费用"}
    L = Ledger(names, {"100201": 5_632_400, "100202": 1_208_800, "1122": 9_876_500,
                       "1123": 420_000, "1405": 6_315_700, "1601": 3_800_000,
                       "1602": -1_120_000, "220201": -3_600_000, "220202": -2_204_600,
                       "2203": -980_000, "2211": -415_300, "2221": -362_100,
                       "4001": -20_000_000}, balance_to="4104")
    L.post(SALES_POSTINGS)
    return L


SALES_STAFF = ["赵磊", "孙婷", "周凯", "吴敏", "郑浩", "冯雪", "陈晨", "褚亮", "卫琳", "蒋涛",
               "沈悦", "韩冰"]
CLAIM_TYPES = ["差旅费", "业务招待费", "市内交通费", "办公费", "通讯费", "会议费", "展会费"]
CLAIM_LIMIT = 50_000                    # a claim above this needs the general manager
NEAR_LIMIT = {"赵磊": 12, "孙婷": 7}     # planted: claims just under the limit (JE-14)


def expense_claims() -> list[dict]:
    """
    The sales company's 2026 expense claims (费用报销单), one 6601 line each in
    a monthly voucher paid from the Bank of China account. Natural amounts are
    log-normal and wide enough to follow Benford's law; 19 claims by two people
    sit between 49,000 and 49,999, just under the limit above which the general
    manager approves (planted, JE-14). Its own seed keeps every other demo
    amount unchanged.
    """
    rng = random.Random(6601)
    rows = []
    while len(rows) < 1040:
        a = round(10 ** rng.gauss(2.45, 0.75), 2)
        if a < 10 or CLAIM_LIMIT - 1_000 <= a < CLAIM_LIMIT + 1_000:
            continue
        rows.append({"month": rng.randint(1, 12), "staff": rng.choice(SALES_STAFF),
                     "type": rng.choice(CLAIM_TYPES), "amount": a})
    for who, k in NEAR_LIMIT.items():
        for i in range(k):
            rows.append({"month": 2 + (i * 7 + len(who)) % 11, "staff": who,
                         "type": "业务招待费", "amount": round(rng.uniform(49_050, 49_980), 2)})
    rows.sort(key=lambda r: r["month"])
    seq: dict[int, int] = defaultdict(int)
    for r in rows:
        seq[r["month"]] += 1
        r["no"] = f"BX2026{r['month']:02d}{seq[r['month']]:03d}"
    return rows


CLAIMS = expense_claims()
CLAIMS_TOTAL = round(sum(r["amount"] for r in CLAIMS), 2)
# the claims came out of what was the sales salary accrual and the payroll payments,
# so every closing balance of the sales company is what it was before V4.3
SALES_SALARY = round(3_456_700 - CLAIMS_TOTAL, 2)
SALES_PAYROLL = round(4_690_100 - CLAIMS_TOTAL, 2)

# The sales company's year: every posting is also in its journal (销售子公司序时账).
# P1 planted items: it paid the parent 24,300,000 (the parent recorded 24,100,000 - the
# last 200,000 left on 31 Dec and reached the parent in January: X-04), and on 28 Dec
# it booked revenue of 300,000 against a supplier payable (JE-08).
SALES_POSTINGS = [
    ("1122", "6001", 41_268_300), ("100201", "1122", 39_905_100),
    ("1405", "220201", 25_000_000), ("1405", "220202", 6_420_500),
    ("220201", "100201", 24_300_000), ("220202", "100202", 5_986_400),
    ("6401", "1405", 30_854_200), ("6601", "2211", SALES_SALARY),
    ("6602", "2211", 1_287_600), ("2211", "100201", SALES_PAYROLL),
    ("6601", "100201", CLAIMS_TOTAL),
    ("6601", "1602", 380_000), ("6603", "100202", 45_300),
    ("6801", "2221", 1_311_200), ("2221", "100201", 1_256_900),
    ("100202", "2203", 312_000), ("220202", "6001", 300_000)]


SALES_CUSTOMERS = ["杭州明拓自动化有限公司", "南京恒岳设备有限公司", "成都蓝川科技有限公司",
                   "武汉中瑞智能装备有限公司", "广州启航机电有限公司"]
SALES_SUPPLIERS = ["嘉兴锐丰包装材料有限公司", "常州远达配件有限公司", "温州恒信物流有限公司"]
SALES_NAMES_J = {"100201": "银行存款-中国银行", "100202": "银行存款-建设银行", "1122": "应收账款",
                 "1405": "库存商品", "1602": "累计折旧", "220201": "应付账款-华辰科技集团有限公司",
                 "220202": "应付账款-其他供应商", "2203": "预收账款", "2211": "应付职工薪酬",
                 "2221": "应交税费", "6001": "主营业务收入", "6401": "主营业务成本",
                 "6601": "销售费用", "6602": "管理费用", "6603": "财务费用", "6801": "所得税费用"}
JOURNAL_MISSING = 186_000          # one October sales voucher left out of the export (X-02)
CUTOFF_SALE = 2_800_000            # 27 Dec (a Sunday) sale reversed on 8 Jan 2027
CUTOFF_COST = 2_080_000            # its cost of sales (in the December cost transfer)


def _split_amount(total: int, n: int, rng: random.Random, unit: int = 100) -> list[int]:
    """n positive parts of total in multiples of `unit` (deterministic for a seeded rng)."""
    w = [rng.uniform(0.6, 1.4) for _ in range(n)]
    parts = [int(total * x / sum(w) / unit) * unit for x in w]
    parts[-1] = round(total - sum(parts[:-1]), 2)
    return parts


def sales_journal() -> tuple[list[dict], list[dict], list[dict]]:
    """
    (2026 vouchers exported, 2027-01 vouchers, vouchers left out of the export).
    Every SALES_POSTINGS amount is split into vouchers; planted items are carved
    out of the same totals, so the full journal agrees with the trial balance.
    """
    rng = random.Random(2026)
    vs: list[dict] = []

    def v(date, desc, lines, preparer="王芳", reviewer="陈静", attach=1, export=True,
          keep_date=False):
        if not keep_date:                     # routine entries are posted on working days
            wd = dt.date.fromisoformat(date).weekday()
            if wd >= 5:
                date = (dt.date.fromisoformat(date) - dt.timedelta(days=wd - 4)).isoformat()
        vs.append({"date": date, "desc": desc, "lines": lines, "preparer": preparer,
                   "reviewer": reviewer, "attach": attach, "export": export})

    def d(m, day):
        return f"2026-{m:02d}-{min(day, 28):02d}"

    # 1 sales (36 slots: 34 regular + the missing October one; the December cut-off sale)
    regular = _split_amount(41_268_300 - CUTOFF_SALE - JOURNAL_MISSING, 34, rng)
    k = 0
    for m in range(1, 13):
        for j, day in enumerate((6, 15, 24)):
            cust = SALES_CUSTOMERS[(m + j) % len(SALES_CUSTOMERS)]
            if m == 10 and j == 2:
                v(d(m, day), f"销售设备 {cust}", [("1122", JOURNAL_MISSING, 0, cust),
                                                 ("6001", 0, JOURNAL_MISSING, cust)],
                  export=False)
                continue
            if m == 12 and j == 2:
                continue
            a = regular[k]
            k += 1
            v(d(m, day), f"销售设备 {cust}", [("1122", a, 0, cust), ("6001", 0, a, cust)],
              attach=2)
    v("2026-12-27", "销售设备 南京恒岳设备有限公司（12月发货）",
      [("1122", CUTOFF_SALE, 0, SALES_CUSTOMERS[1]), ("6001", 0, CUTOFF_SALE, SALES_CUSTOMERS[1])],
      attach=1, keep_date=True)
    # 2 collections
    for i, a in enumerate(_split_amount(39_905_100, 24, rng)):
        cust = SALES_CUSTOMERS[i % len(SALES_CUSTOMERS)]
        v(d(i // 2 + 1, 10 if i % 2 == 0 else 26), f"收到货款 {cust}",
          [("100201", a, 0, None), ("1122", 0, a, cust)])
    # 3 purchases from the parent; July voucher has no reviewer (JE-06)
    for m, a in zip([x for x in range(1, 13) if x != 7], _split_amount(21_800_000, 11, rng)):
        v(d(m, 3), "向母公司采购商品", [("1405", a, 0, None), ("220201", 0, a, PARENT)], attach=2)
    v("2026-07-03", "向母公司采购商品", [("1405", 3_200_000, 0, None),
                                     ("220201", 0, 3_200_000, PARENT)], reviewer=None, attach=2)
    # 4 other purchases; the 12 Aug one entered twice (JE-13)
    for i, a in enumerate(_split_amount(6_420_500 - 2 * 128_600, 10, rng)):
        sup = SALES_SUPPLIERS[i % 2]
        v(d(i + 2, 12), f"采购包装及配件 {sup}", [("1405", a, 0, None), ("220202", 0, a, sup)])
    for _ in range(2):
        v("2026-08-12", f"采购包装及配件 {SALES_SUPPLIERS[0]}",
          [("1405", 128_600, 0, None), ("220202", 0, 128_600, SALES_SUPPLIERS[0])])
    # 5 payments to the parent: 24,100,000 received by the parent + 200,000 on 31 Dec
    for m, a in zip(range(1, 12), _split_amount(24_100_000, 11, rng)):
        v(d(m, 20), "支付母公司货款", [("220201", a, 0, PARENT), ("100201", 0, a, None)])
    v("2026-12-31", "支付母公司货款", [("220201", 200_000, 0, PARENT), ("100201", 0, 200_000, None)])
    # 6 payments to suppliers: three of 45,000 on consecutive days (JE-10)
    for i, a in enumerate(_split_amount(5_986_400 - 3 * 45_000, 9, rng)):
        sup = SALES_SUPPLIERS[i % 2]
        v(d(i + 2, 22), f"支付货款 {sup}", [("220202", a, 0, sup), ("100202", 0, a, None)])
    for day in (23, 24, 25):
        v(f"2026-11-{day}", f"支付货款 {SALES_SUPPLIERS[0]}",
          [("220202", 45_000, 0, SALES_SUPPLIERS[0]), ("100202", 0, 45_000, None)])
    # 7-12 monthly routine entries
    monthly = [("6401", "1405", 30_854_200, "结转销售成本"),
               ("6601", "2211", SALES_SALARY, "计提销售人员工资"),
               ("6602", "2211", 1_287_600, "计提管理人员工资"),
               ("2211", "100201", SALES_PAYROLL, "发放工资"),
               ("6601", "1602", 380_000, "计提折旧"),
               ("6603", "100202", 45_300, "银行手续费")]
    for dr, cr, total, desc in monthly:
        for m, a in zip(range(1, 13), _split_amount(total, 12, rng)):
            v(d(m, 28), desc, [(dr, a, 0, None), (cr, 0, a, None)], attach=0 if "结转" in desc
              else 1)
    for (m, a) in zip((3, 6, 9, 12), _split_amount(1_311_200, 4, rng)):
        v(f"2026-{m:02d}-{30 if m in (6, 9) else 31}", "计提企业所得税",
          [("6801", a, 0, None), ("2221", 0, a, None)])
    for (m, a) in zip((1, 4, 7, 10), _split_amount(1_256_900, 4, rng)):
        v(d(m, 15), "缴纳企业所得税", [("2221", a, 0, None), ("100201", 0, a, None)])
    for i, a in enumerate(_split_amount(312_000, 3, rng)):
        cust = SALES_CUSTOMERS[2 + i]
        v(d(4 * i + 3, 9), f"收到预收货款 {cust}", [("100202", a, 0, None), ("2203", 0, a, cust)])
    # revenue booked against a supplier payable, prepared and approved by one person
    v("2026-12-28", f"供应商货款抵减 {SALES_SUPPLIERS[2]}",
      [("220202", 300_000, 0, SALES_SUPPLIERS[2]), ("6001", 0, 300_000, SALES_SUPPLIERS[2])],
      preparer="刘洋", reviewer="刘洋", attach=0)
    # expense claims: one voucher a month on its last working day (after every other
    # voucher of the month, so earlier voucher numbers are unchanged), a line per claim
    for m in range(1, 13):
        cl = [r for r in CLAIMS if r["month"] == m]
        total = round(sum(r["amount"] for r in cl), 2)
        v(f"2026-{m:02d}-{calendar.monthrange(2026, m)[1]:02d}", f"支付{m}月费用报销款",
          [("6601", r["amount"], 0, None, f"报销{r['type']} {r['staff']} {r['no']}") for r in cl]
          + [("100201", 0, total, None)], attach=len(cl))

    def number(vouchers):
        vouchers.sort(key=lambda x: x["date"])
        per: dict[str, int] = defaultdict(int)
        for x in vouchers:
            per[x["date"][:7]] += 1
            x["no"] = per[x["date"][:7]]
        return vouchers

    number(vs)
    sub = [{"date": "2027-01-08", "desc": "冲回南京恒岳设备有限公司12月发货收入（客户尚未验收）",
            "lines": [("6001", CUTOFF_SALE, 0, SALES_CUSTOMERS[1]),
                      ("1122", 0, CUTOFF_SALE, SALES_CUSTOMERS[1])],
            "preparer": "王芳", "reviewer": "陈静", "attach": 1, "export": True},
           {"date": "2027-01-12", "desc": f"销售设备 {SALES_CUSTOMERS[0]}",
            "lines": [("1122", 1_236_500, 0, SALES_CUSTOMERS[0]),
                      ("6001", 0, 1_236_500, SALES_CUSTOMERS[0])],
            "preparer": "王芳", "reviewer": "陈静", "attach": 2, "export": True},
           {"date": "2027-01-20", "desc": f"收到货款 {SALES_CUSTOMERS[3]}",
            "lines": [("100201", 980_000, 0, None), ("1122", 0, 980_000, SALES_CUSTOMERS[3])],
            "preparer": "王芳", "reviewer": "陈静", "attach": 1, "export": True}]
    number(sub)
    return ([x for x in vs if x["export"]], sub, [x for x in vs if not x["export"]])


def _journal_sheet(vouchers: list[dict], entity: str, period: str,
                   names: dict[str, str] = SALES_NAMES_J):
    """金蝶云星空 凭证查询 export: date and voucher printed on a voucher's first line only."""
    def fill(ws):
        ws.append(["凭证查询"])
        ws.append([f"账簿：{entity}"])
        ws.append([f"会计期间：{period}"])
        ws.append(["日期", "会计期间", "凭证字号", "分录号", "摘要", "科目编码", "科目名称",
                   "往来单位", "币别", "借方金额", "贷方金额", "制单", "审核", "过账", "附件数"])
        for x in vouchers:
            y, m = map(int, x.get("period", x["date"])[:7].split("-"))
            for i, (code, dr, cr, cp, *desc) in enumerate(x["lines"]):
                ws.append([x["date"] if i == 0 else None, f"{y}年{m}期",
                           f"记-{x['no']}" if i == 0 else None, i + 1,
                           desc[0] if desc else x["desc"], code,
                           names[code], cp, "人民币", dr or None, cr or None,
                           x["preparer"], x["reviewer"], x["reviewer"] or None,
                           x["attach"] if i == 0 else None])
        ws.append([None, None, None, None, "合计", None, None, None, None,
                   round(sum(ln[1] for x in vouchers for ln in x["lines"]), 2),
                   round(sum(ln[2] for x in vouchers for ln in x["lines"]), 2)])
        ws.append(["制表：王芳", None, None, None, None, "审核：陈静"])
    return fill


def rnd_ledger() -> Ledger:
    names = {"1002": "银行存款", "1122": "应收账款", "1601": "固定资产", "1602": "累计折旧",
             "5301": "研发支出", "530101": "资本化支出", "530102": "费用化支出",
             "2211": "应付职工薪酬", "2241": "其他应付款", "4001": "实收资本",
             "6001": "主营业务收入", "6602": "管理费用", "660201": "研发费用",
             "660202": "办公及行政费用", "6603": "财务费用"}
    L = Ledger(names, {})
    L.post([("1002", "4001", 10_000_000), ("1002", "2241", 2_000_000),
            ("1601", "1002", 2_450_000), ("530101", "2211", 1_860_000),
            ("530102", "2211", 3_240_000), ("530101", "1002", 640_000),
            ("530102", "1002", 1_120_000), ("660201", "530102", 4_360_000),
            ("2211", "1002", 4_710_000), ("660201", "1602", 286_000),
            ("1122", "6001", 3_600_000), ("1002", "1122", 2_400_000),
            ("660202", "1002", 538_000), ("1002", "6603", 32_000)])
    return L


SVC_NAMES = {"1002": "银行存款", "1122": "应收账款", "1122.01": "应收客户款",
             "1122.02": "应收关联方款", "2211": "应付职工薪酬", "2221": "应交税费",
             "2241": "其他应付款", "4001": "实收资本", "4104": "利润分配",
             "4104.01": "未分配利润", "6001": "主营业务收入", "6401": "主营业务成本",
             "6602": "管理费用", "6602.01": "职工薪酬", "6602.02": "房租",
             "6602.03": "差旅费", "6602.04": "其他", "6801": "所得税费用"}
SVC_OPENING = {"1002": 3_861_200, "1122.01": 2_745_600, "1122.02": 1_180_000,
               "2211": -628_400, "2221": -214_900, "2241": -1_000_000,
               "4001": -10_000_000}


def svc_ledger() -> Ledger:
    L = Ledger(dict(SVC_NAMES), dict(SVC_OPENING), balance_to="4104.01")
    L.post([("1122.01", "6001", 15_382_000), ("1122.02", "6001", 2_640_000),
            ("1002", "1122.01", 14_906_300), ("1002", "1122.02", 2_100_000),
            ("6401", "2211", 9_870_400), ("6602.01", "2211", 2_315_000),
            ("6602.02", "1002", 960_000), ("6602.03", "1002", 412_600),
            ("6602.04", "1002", 186_300), ("2211", "1002", 12_011_700),
            ("6801", "2221", 1_069_400), ("2221", "1002", 984_100)])
    return L


def svc_prior_ledger() -> Ledger:
    """2025 closing - one difference planted in 2241 against the 2026 opening."""
    names = {k: v for k, v in SVC_NAMES.items() if not k.startswith("6")}
    op = dict(SVC_OPENING)
    op["2241"] = op["2241"] - 18_000
    return Ledger(names, op, balance_to="4104.01")


HK_NAMES = {"113100": "Cash at bank", "121000": "Trade receivables", "140000": "Inventory",
            "160000": "Property and equipment", "160900": "Accumulated depreciation",
            "211000": "Trade payables", "219000": "Accrued liabilities",
            "300000": "Share capital", "310000": "Retained earnings", "400000": "Revenue",
            "500000": "Cost of sales", "610000": "Administrative expenses",
            "690000": "Income tax expense"}


def hk_ledger() -> Ledger:
    L = Ledger(HK_NAMES, {"113100": 6_215_430, "121000": 4_802_160, "140000": 3_116_900,
                          "160000": 1_920_000, "160900": -684_000, "211000": -2_975_330,
                          "219000": -486_200, "300000": -12_000_000}, balance_to="310000")
    L.post([("121000", "400000", 21_604_800), ("113100", "121000", 20_931_250),
            ("140000", "211000", 15_208_400), ("211000", "113100", 14_874_120),
            ("500000", "140000", 15_011_300), ("610000", "113100", 3_216_480),
            ("610000", "160900", 192_000), ("610000", "219000", 418_650),
            ("219000", "113100", 386_200), ("690000", "113100", 456_100)])
    return L


# ----------------------------------------------------------------- e-invoices (V4.3)
# Simulated 数电票 XML for the sales company's 2026 sales. Element names follow the
# published 数电票 XML samples; every invoice says it is demo data. Planted (X-11):
#   - no invoice for the 27 Dec cut-off sale (reversed in January) or for the 28 Dec
#     revenue booked against a supplier payable;
#   - an invoice for the October sale missing from the journal export (X-02);
#   - the 12 Jan 2027 sale invoiced on 30 Dec 2026 (cut-off);
#   - June: invoiced 24,000 below the revenue booked (discount on the invoice only);
#   - April: invoice made out to another company of a similar name;
#   - September: invoice fully reversed by a red-letter invoice, revenue kept;
#   - August: one sale invoiced in two parts (agrees).
SALES_USCC = "91310115MA1K8N5R2C"
EINV_BUYERS = {"杭州明拓自动化有限公司": "91330106MA27XK3L2P",
               "南京恒岳设备有限公司": "91320115MA1N8T4H6Q",
               "成都蓝川科技有限公司": "91510100MA6C2R9W1M",
               "武汉中瑞智能装备有限公司": "91420100MA4K7P2D8N",
               "广州启航机电有限公司": "91440101MA5D3J6F9K",
               "南京恒岳贸易有限公司": "91320106MA1R2W5X7T"}
EINV_ITEMS = ["*专用设备*智能分拣设备", "*专用设备*自动化输送线", "*专用设备*工业视觉检测单元"]
EINV_REMARK = "演示数据，非真实发票"
EINV_DISCOUNT = 24_000
EINV_OTHER_BUYER = "南京恒岳贸易有限公司"


def _einv_items(ex: float, k: int) -> list[dict]:
    parts = [ex] if ex < 1_000_000 else [round(ex * 0.7, -2), round(ex - round(ex * 0.7, -2), 2)]
    out = []
    for j, a in enumerate(parts):
        q = next((q for q in (4, 3, 2) if round(a * 100) % q == 0), 1)
        out.append({"name": EINV_ITEMS[(k + j) % len(EINV_ITEMS)], "spec": f"HC-{200 + 50 * j}",
                    "unit": "台", "quantity": q, "price": round(a / q, 2), "amount": a,
                    "rate": 0.13, "tax": round(a * 0.13, 2)})
    return out


def sales_invoices() -> list[dict]:
    """Output invoices of the sales company (blue and red), in issue order."""
    j26, j27, missing = sales_journal()

    def sales(vs):
        return [x for x in vs if x["desc"].startswith("销售设备") and "12月发货" not in x["desc"]]

    by_month: dict[int, list[dict]] = defaultdict(list)
    for x in sorted(sales(j26) + sales(missing), key=lambda x: x["date"]):
        by_month[int(x["date"][5:7])].append(x)
    plan = []                                   # (date, buyer, ex, remark, tag)
    for m, vs in sorted(by_month.items()):
        for j, x in enumerate(vs):
            cust, amt = x["lines"][0][3], x["lines"][0][1]
            if (m, j) == (6, 1):
                plan.append((x["date"], cust, amt - EINV_DISCOUNT,
                             f"合同约定折让 {EINV_DISCOUNT:,} 元", None))
            elif (m, j) == (4, 2):
                plan.append((x["date"], EINV_OTHER_BUYER, amt, None, None))
            elif (m, j) == (8, 1):
                a1 = round(amt * 0.6, -2)
                d2 = (dt.date.fromisoformat(x["date"]) + dt.timedelta(days=5)).isoformat()
                plan += [(x["date"], cust, a1, "第一次开票", None),
                         (d2, cust, amt - a1, "第二次开票", None)]
            elif (m, j) == (9, 0):
                plan += [(x["date"], cust, amt, None, "blue"),
                         ("2026-10-15", cust, -amt, "销售退回，开具红字发票", "red")]
            else:
                plan.append((x["date"], cust, amt, None, None))
    nxt = next(x for x in j27 if x["desc"].startswith("销售设备"))
    plan.append(("2026-12-30", nxt["lines"][0][3], nxt["lines"][0][1], None, None))
    plan.sort(key=lambda p: p[0])
    out, blue = [], None
    for k, (date, buyer, ex, remark, tag) in enumerate(plan, 1):
        num = f"26312{k:015d}"
        items = _einv_items(abs(ex), k)
        sign = -1 if ex < 0 else 1
        for it in items:
            for f in ("amount", "tax"):
                it[f] = sign * it[f]
            it["quantity"] = sign * it["quantity"]
        tax = round(sum(it["tax"] for it in items), 2)
        inv = {"invoice_number": num, "issue_time": f"{date} {9 + k % 8:02d}:{k * 7 % 60:02d}:"
               f"{k * 13 % 60:02d}", "buyer_name": buyer, "buyer_tax_id": EINV_BUYERS[buyer],
               "amount_ex_tax": ex, "tax": tax, "amount_inc_tax": round(ex + tax, 2),
               "items": items, "remark": "；".join(x for x in (remark, EINV_REMARK) if x),
               "original_number": blue["invoice_number"] if tag == "red" else None}
        if tag == "blue":
            blue = inv
        out.append(inv)
    return out


def _einvoice_xml(inv: dict, seller: tuple[str, str] = (SALES_USCC, SALES)) -> bytes:
    import xml.etree.ElementTree as ET

    def sub(parent, tag, text=None):
        el = ET.SubElement(parent, tag)
        if text is not None:
            el.text = text if isinstance(text, str) else (
                f"{text:.2f}" if isinstance(text, float) else str(text))
        return el

    root = ET.Element("EInvoice")
    h = sub(root, "Header")
    sub(h, "EIid", inv["invoice_number"])
    lab = sub(sub(h, "InherentLabel"), "GeneralOrSpecialVAT")
    sub(lab, "LabelCode", "01")
    sub(lab, "LabelName", "增值税专用发票")
    d = sub(root, "EInvoiceData")
    s = sub(d, "SellerInformation")
    sub(s, "SellerIdNum", seller[0])
    sub(s, "SellerName", seller[1])
    b = sub(d, "BuyerInformation")
    sub(b, "BuyerIdNum", inv["buyer_tax_id"])
    sub(b, "BuyerName", inv["buyer_name"])
    bi = sub(d, "BasicInformation")
    sub(bi, "TotalAmWithoutTax", float(inv["amount_ex_tax"]))
    sub(bi, "TotalTaxAm", float(inv["tax"]))
    sub(bi, "TotalTax-includedAmount", float(inv["amount_inc_tax"]))
    sub(bi, "Drawer", "王芳")
    sub(bi, "RequestTime", inv["issue_time"])
    for it in inv["items"]:
        e = sub(d, "IssuItemInformation")
        sub(e, "ItemName", it["name"])
        sub(e, "SpecMod", it["spec"])
        sub(e, "MeaUnits", it["unit"])
        sub(e, "Quantity", str(it["quantity"]))
        sub(e, "UnPrice", float(it["price"]))
        sub(e, "Amount", float(it["amount"]))
        sub(e, "TaxRate", "0.13")
        sub(e, "ComTaxAm", float(it["tax"]))
    ad = sub(d, "AdditionalInformation")
    if inv["original_number"]:
        sub(ad, "OriginalInvoiceNumber", inv["original_number"])
    sub(ad, "Remark", inv["remark"])
    t = sub(root, "TaxSupervisionInfo")
    sub(t, "InvoiceNumber", inv["invoice_number"])
    sub(t, "IssueTime", inv["issue_time"])
    ET.indent(root)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def _einvoice_zip(invoices: list[dict],
                  seller: tuple[str, str] = (SALES_USCC, SALES)) -> bytes:
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name, data):
            info = zipfile.ZipInfo(name, date_time=BUILT.timetuple()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
        put("说明.txt", ("本压缩包为演示用的模拟数电票 XML（元素名参考公开资料中的数电票 XML 样例），"
                       "非真实发票。\n").encode("utf-8"))
        for inv in invoices:
            put(f"数电票_{inv['invoice_number']}.xml", _einvoice_xml(inv, seller))
    return out.getvalue()


# ----------------------------------------------------------------- V4.4 bank statements
# The sales company's two bank accounts as the banks print them, 2026-01-01 to
# 2027-01-31: every bank line of its journal, as it actually went through the
# bank. Fictional account numbers. Planted (B-01, X-12, BF-01..03):
#   武汉中瑞 pays into the 建设银行 account, but all five of its 2026 receipts were
#   booked to 中国银行 - which is why 100202 closes with a credit balance
#   南京恒岳设备's April receipt was paid by 南京恒岳贸易 (third-party receipt)
#   常州远达's September payment went to a person's account
#   an unbooked receipt, and 1,500,000 in and out within two days, unbooked
#   a 380,000 payment booked nowhere and deleted from the 建设银行 export
#   (the balances printed after it are the bank's own: B-01 shows the gap)
#   the 200,000 booked on 31 Dec left the bank on 4 Jan 2027 (with X-04)
SALES_BANKS = {
    "100201": {"bank": "中国银行上海张江支行", "account": "456370128890", "short": "中国银行"},
    "100202": {"bank": "中国建设银行上海浦东分行", "account": "31050161373600002468",
               "short": "建设银行"},
}
BANK_TO_CCB = SALES_CUSTOMERS[3]                         # 武汉中瑞智能装备有限公司
BANK_THIRD_PARTY = ("2026-04-10", SALES_CUSTOMERS[1], EINV_OTHER_BUYER)
BANK_PERSON = ("2026-09-22", "李建国", "6217002910051234567")
BANK_UNBOOKED = ("2026-09-18", "深圳前海瑞诚商务咨询有限公司", 386_000)
BANK_QUICK = (("2026-06-15", "宁波鼎晟贸易有限公司"), ("2026-06-17", "宁波鼎晟供应链管理有限公司"),
              1_500_000)
BANK_HIDDEN = ("2026-08-18", "上海弘毅投资管理有限公司", 380_000)
BANK_YEAR_END = "2027-01-04"
BANK_PAYROLL = "中国银行上海张江支行代发户"
BANK_TAX = "国家金库上海市浦东新区支库"
_CP_BANKS = {"杭州明拓自动化有限公司": "招商银行杭州分行", "南京恒岳设备有限公司": "南京银行城南支行",
             "成都蓝川科技有限公司": "中国工商银行成都高新支行", BANK_TO_CCB: "中国建设银行武汉光谷支行",
             "广州启航机电有限公司": "广发银行广州天河支行", "嘉兴锐丰包装材料有限公司": "嘉兴银行秀洲支行",
             "常州远达配件有限公司": "江苏银行常州分行", PARENT: "中国银行上海浦东分行",
             EINV_OTHER_BUYER: "南京银行河西支行", BANK_PAYROLL: "中国银行上海张江支行",
             BANK_TAX: "国家金库上海市浦东新区支库", BANK_PERSON[1]: "中国建设银行常州武进支行",
             BANK_UNBOOKED[1]: "平安银行深圳前海支行", BANK_QUICK[0][1]: "宁波银行鄞州支行",
             BANK_QUICK[1][1]: "宁波银行江北支行", BANK_HIDDEN[1]: "上海农商银行闵行支行"}


def sales_bank_txns() -> dict[str, list[dict]]:
    """Each account's transactions with the balance after each, rows deleted from the export marked."""
    rng = random.Random(4404)
    j26, j27, _missing = sales_journal()
    accts: dict[str, list[dict]] = {"100201": [], "100202": []}
    cp_acct: dict[str, str] = {BANK_PERSON[1]: BANK_PERSON[2]}

    def add(code, date, amt, cp, summary, kind, **kw):
        if cp and cp not in cp_acct:
            cp_acct[cp] = "".join(str(rng.randint(0, 9)) for _ in range(rng.choice((12, 16, 19))))
        accts[code].append({"date": date, "amount": round(amt, 2), "counterparty": cp,
                            "summary": summary, "txn_type": kind, **kw})

    for x in j26 + j27:
        for code, dr, cr, cp, *_ in x["lines"]:
            if code not in accts:
                continue
            other = next((ln[3] for ln in x["lines"] if ln[0] != code and ln[3]), None)
            desc, date, acct = x["desc"], x["date"], code
            if desc.startswith("收到货款"):
                cp, summary = other, "货款"
                if other == BANK_TO_CCB:
                    acct = "100202"
                if (date, other) == BANK_THIRD_PARTY[:2]:
                    cp = BANK_THIRD_PARTY[2]
            elif desc.startswith("收到预收货款"):
                cp, summary = other, "预付货款"
            elif desc == "支付母公司货款":
                cp, summary = PARENT, "货款"
                if date == "2026-12-31":
                    date = BANK_YEAR_END
            elif desc.startswith("支付货款"):
                cp, summary = other, "货款"
                if date == BANK_PERSON[0]:
                    cp = BANK_PERSON[1]
            elif desc == "发放工资":
                cp, summary = BANK_PAYROLL, "代发工资"
            elif desc.startswith("支付") and "报销" in desc:
                cp, summary = BANK_PAYROLL, "代发报销款"
            elif desc == "缴纳企业所得税":
                cp, summary = BANK_TAX, "企业所得税"
            elif desc == "银行手续费":
                cp, summary = None, "手续费"
            else:
                raise ValueError(f"unexpected bank entry: {desc}")
            add(acct, date, dr - cr, cp, summary, "收费" if cp is None else "转账")
    add("100201", BANK_UNBOOKED[0], BANK_UNBOOKED[2], BANK_UNBOOKED[1], "往来款", "转账")
    add("100201", BANK_QUICK[0][0], BANK_QUICK[2], BANK_QUICK[0][1], "往来款", "转账")
    add("100201", BANK_QUICK[1][0], -BANK_QUICK[2], BANK_QUICK[1][1], "往来款", "转账")
    add("100202", BANK_HIDDEN[0], -BANK_HIDDEN[2], BANK_HIDDEN[1], "往来款", "转账", hidden=True)
    opening = {"100201": 5_632_400, "100202": 1_208_800}
    for code, ts in accts.items():
        for t in ts:
            t["time"] = f"{rng.randint(9, 16):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}"
        ts.sort(key=lambda t: (t["date"], t["time"]))
        bal = opening[code]
        for i, t in enumerate(ts, 1):
            bal = round(bal + t["amount"], 2)
            t["balance"] = bal
            t["serial"] = f"{t['date'].replace('-', '')}{SALES_BANKS[code]['account'][-4:]}{i:04d}"
            t["counterparty_account"] = cp_acct.get(t["counterparty"])
            t["counterparty_bank"] = _CP_BANKS.get(t["counterparty"])
        if min(t["balance"] for t in ts) < 0:
            raise ValueError(f"{code} would be overdrawn")
    return accts


def _boc_sheet(ws):
    """中国银行-style online-banking export: account printed above the header."""
    b = SALES_BANKS["100201"]
    ts = [t for t in sales_bank_txns()["100201"] if not t.get("hidden")]
    a = b["account"]
    ws.append(["中国银行 对公账户交易明细查询"])
    ws.append([f"账号：{a[:4]} {a[4:8]} {a[8:]}", None, None, f"户名：{SALES}"])
    ws.append([f"开户行：{b['bank']}", None, None, "币种：人民币"])
    ws.append(["起止日期：2026-01-01 至 2027-01-31"])
    ws.append(["交易日期", "交易时间", "交易类型", "对方户名", "对方账号", "对方开户行", "借方发生额",
               "贷方发生额", "余额", "摘要", "交易流水号", "备注"])
    for t in ts:
        ws.append([t["date"], t["time"], t["txn_type"], t["counterparty"],
                   t["counterparty_account"], t["counterparty_bank"],
                   -t["amount"] if t["amount"] < 0 else None,
                   t["amount"] if t["amount"] > 0 else None, t["balance"], t["summary"],
                   t["serial"], None])
    ws.append(["合计", None, None, None, None, None,
               round(-sum(t["amount"] for t in ts if t["amount"] < 0), 2),
               round(sum(t["amount"] for t in ts if t["amount"] > 0), 2)])
    ws.append(["本流水为演示用模拟数据，非真实银行流水。"])


def _ccb_xml() -> bytes:
    """建设银行 statement as CICPA bank data (T/CICPA 0104—2023, Bank_Transaction)."""
    import xml.etree.ElementTree as ET
    b = SALES_BANKS["100202"]
    root = ET.Element("BANK", {"xmlns": "https://www.cicpa.org.cn/2023/audit_data/XMLSchema/BANK"})
    for t in sales_bank_txns()["100202"]:
        if t.get("hidden"):
            continue
        el = ET.SubElement(root, "Bank_Transaction")
        for tag, val in (("Date", t["date"]), ("Time", t["time"]), ("Account_Name", SALES),
                         ("Account_Number", b["account"]), ("Bank_Name", b["bank"]),
                         ("Counterparty_Name", t["counterparty"]),
                         ("Counterparty_Account_Number", t["counterparty_account"]),
                         ("Counterparty_Bank_Name", t["counterparty_bank"]),
                         ("Transaction_Type", t["txn_type"]), ("Summary", t["summary"]),
                         ("Currency", "CNY"),
                         ("Credit", f"{max(t['amount'], 0):.2f}"),
                         ("Debit", f"{max(-t['amount'], 0):.2f}"),
                         ("Balance", f"{t['balance']:.2f}"),
                         ("Transaction_Serial_Number", t["serial"]),
                         ("Remark", "演示数据，非真实银行流水")):
            ET.SubElement(el, tag).text = val or ""
    ET.indent(root)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


# ----------------------------------------------------------------- writers
BUILT = dt.datetime(2026, 12, 1, 9, 0, 0)


def _xlsx(sheets: list[tuple[str, callable]]) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for title, fill in sheets:
        fill(wb.create_sheet(title))
    wb.properties.created = wb.properties.modified = BUILT
    buf = io.BytesIO()
    wb.save(buf)
    return _fixed_zip(buf.getvalue())


def _fixed_zip(content: bytes) -> bytes:
    """
    The same workbook bytes on every build: openpyxl stamps the save time on the
    zip entries and on docProps/core.xml, so both are set to BUILT.
    """
    import re
    import zipfile
    stamp = BUILT.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
    src = zipfile.ZipFile(io.BytesIO(content))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                data = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*", rb"\g<1>" + stamp,
                              data)
            fixed = zipfile.ZipInfo(info.filename, date_time=BUILT.timetuple()[:6])
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = info.external_attr
            z.writestr(fixed, data)
    return out.getvalue()


def _u8_sheet(rows, entity, period, unit="元"):
    def fill(ws):
        ws.append(["科目余额表"])
        ws.merge_cells("A1:I1")
        ws.append([f"编制单位：{entity}", None, None, None, f"期间：{period}", None, None,
                   f"单位：{unit}"])
        ws.append(["科目编码", "科目名称", "辅助核算", "期初余额", None, "本期发生", None,
                   "期末余额", None])
        ws.append([None, None, None, "方向", "金额", "借方", "贷方", "方向", "金额"])
        for rng in ("A3:A4", "B3:B4", "C3:C4", "D3:E3", "F3:G3", "H3:I3"):
            ws.merge_cells(rng)
        tot = [0.0, 0.0]
        for r in rows:
            def dr(x):
                return "借" if x > 0 else "贷" if x < 0 else "平"
            ws.append([r["code"], r["name"], r["aux"] or None, dr(r["open"]), abs(r["open"]),
                       r["dr"], r["cr"], dr(r["close"]), abs(r["close"])])
            if len(r["code"]) == 4 and not r["aux"]:
                tot[0] += r["dr"]
                tot[1] += r["cr"]
        ws.append([None, "合计", None, None, None, tot[0], tot[1], None, None])
        ws.append([])
        ws.append(["制表人：张敏", None, None, None, "审核人：李强"])
    return fill


def _k3_sheet(rows, entity, period):
    def fill(ws):
        ws.append(["科目余额表"])
        ws.append([f"核算单位：{entity}   期间：{period}   币别：人民币"])
        ws.append(["科目代码", "科目名称", "期初余额", None, "本期发生额", None, "本年累计",
                   None, "期末余额", None, "备注"])
        ws.append([None, None, "借方", "贷方", "借方", "贷方", "借方", "贷方", "借方", "贷方",
                   None])
        for rng in ("A3:A4", "B3:B4", "C3:D3", "E3:F3", "G3:H3", "I3:J3", "K3:K4"):
            ws.merge_cells(rng)
        for r in rows:
            od, oc = _split(r["open"])
            cd, cc = _split(r["close"])
            ws.append([r["code"], r["name"], od, oc, r["dr"], r["cr"], r["ytd_dr"],
                       r["ytd_cr"], cd, cc, None])
        n = len(rows) + 4
        ws.append(["合计", None] + [f"=SUM({col}5:{col}{n})" for col in "CDEFGHIJ"])
        ws.column_dimensions["K"].hidden = True
    return fill


def _kingdee_cloud_sheet(rows, entity, period, nature):
    def fill(ws):
        ws.append(["科目余额表"])
        ws.append([f"账簿：{entity}"])
        ws.append([f"会计期间：{period}"])
        ws.append(["金额单位：万元"])
        ws.append(["科目编码", "科目名称", "余额方向", "期初余额", "本期借方", "本期贷方",
                   "期末余额"])
        for r in rows:
            side = nature(r["code"])
            s = 1 if side == "借" else -1
            ws.append([r["code"], r["name"], side, round(s * r["open"] / 10_000, 2),
                       round(r["dr"] / 10_000, 2), round(r["cr"] / 10_000, 2),
                       round(s * r["close"] / 10_000, 2)])
    return fill


def _nc_sheet(rows, entity, period, drop: set[str] = frozenset()):
    def fill(ws):
        ws.append(["科目余额表"])
        ws.append([f"公司：{entity}"])
        ws.append([f"期间：{period}"])
        ws.append(["科目编码", "科目名称", "期初余额", None, "借方发生额", "贷方发生额",
                   "期末余额", None])
        ws.append([None, None, "方向", "金额", None, None, "方向", "金额"])
        for r in rows:
            if r["code"] in drop:
                continue

            def d(x):
                return "借" if x > 0 else "贷" if x < 0 else "平"
            ws.append([r["code"], r["name"], d(r["open"]), abs(r["open"]), r["dr"], r["cr"],
                       d(r["close"]), abs(r["close"])])
    return fill


def _sap_sheet(rows, entity):
    def fill(ws):
        ws.append([f"Company: {entity}"])
        ws.append(["Fiscal Year 2026 Period 1-12 Currency HKD"])
        ws.append([])
        ws.append(["G/L Account", "G/L Acct Long Text", "Crcy", "Balance Carryforward",
                   "Debit rept.period", "Credit report per.", "Accumulated balance"])
        for r in rows:
            ws.append([r["code"], r["name"], "HKD", r["open"], r["dr"], r["cr"], r["close"]])
    return fill


def _money(x: float) -> str:
    return f"({abs(x):,.2f})" if x < 0 else f"{x:,.2f}"


def _rnd_csv(rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["科目代码", "科目名称", "期初借方", "期初贷方", "本期借方", "本期贷方",
                "期末借方", "期末贷方"])
    for r in rows:
        od, oc = _split(r["open"])
        cd, cc = _split(r["close"])
        dr, cr = r["dr"], r["cr"]
        if r["code"] == "6603":                       # interest income shown as a
            dr, cr = -cr, 0.0                         # negative debit, in brackets
        if r["code"] == "1601":
            cd += 5_000                               # planted typo: does not balance
        w.writerow([r["code"], r["name"], _money(od) if od else "", _money(oc) if oc else "",
                    _money(dr) if dr else "-", _money(cr) if cr else "-",
                    _money(cd) if cd else "", _money(cc) if cc else ""])
    return buf.getvalue().encode("gb18030")


def _fs_sheet(L: Ledger, title: str, prior: bool = False):
    def fill(ws):
        ws.append([title])
        ws.append([f"编制单位：{PARENT}", None, "单位：元"])
        ws.append(["项目", "期末余额" if not prior else "2025年12月31日"])
        rows = {r["code"]: r for r in L.rows() if not r["aux"]}   # account rows, not detail

        def g(*codes, sign=1):
            return round(sign * sum(rows[c]["close"] for c in codes if c in rows), 2)
        for label, val in [("货币资金", g("1001", "1002")), ("应收账款", g("1122", "1231")),
                           ("存货", g("1405")), ("长期股权投资", g("1511")),
                           ("固定资产", g("1601", "1602")), ("无形资产", g("1701", "1702")),
                           ("短期借款", g("2001", sign=-1)), ("应付账款", g("2202", sign=-1)),
                           ("长期借款", g("2501", sign=-1)), ("实收资本", g("4001", sign=-1))]:
            ws.append([label, val])
    return fill


def _schedule_sheet(L: Ledger):
    def fill(ws):
        ws.append(["应收账款明细表"])
        ws.append([f"编制单位：{PARENT}", None, "单位：元"])
        ws.append(["客户名称", "期末余额", "1年以内", "1-2年", "2年以上"])
        for r in L.rows():
            if r["code"] == "1122" and r["aux"]:
                amt = r["close"] + (200_000 if "星衡" in r["aux"] else 0)   # P1 check
                ws.append([r["aux"], amt, amt, 0, 0])
    return fill


def _structure_sheet(ws):
    ws.append(["华辰科技集团 集团架构及子公司清单（截至 2026 年 12 月 31 日）"])
    ws.append(["序号", "公司名称", "简称", "统一社会信用代码", "注册地", "母公司", "直接持股比例",
               "间接持股比例", "表决权比例", "主要业务", "业务板块", "记账本位币", "财务系统",
               "是否纳入合并范围", "本期变动", "变动日期", "变动原因", "控制依据"])
    rows = [
        [1, PARENT, "华辰集团", "91310115MA1K4C2X3B", "上海", None, None, None, None,
         "智能装备研发、销售及投资管理", "集团总部", "人民币", "用友U8", "是", None, None, None,
         None],
        [2, MFG, "智能制造", "91320500MA1P3D7Q8E", "江苏苏州", PARENT, "100%", "0%", "100%",
         "智能装备制造", "制造板块", "人民币", "金蝶K3", "是", None, None, None, None],
        [3, SALES, "销售公司", "91310115MA1K8N5R2C", "上海", PARENT, "100%", "0%", "100%",
         "国内销售", "销售板块", "人民币", "金蝶云星空", "是", None, None, None, None],
        [4, RND, "研发科技", "91330100MA2H6W1T4D", "浙江杭州", PARENT, "100%", "0%", "100%",
         "研发及技术服务", "研发板块", "人民币", "Excel", "是", "新设", "2026-03-15",
         "新设立全资子公司", None],
        [5, SVC, "数字服务", "91440300MA5G2L9U6F", "广东深圳", PARENT, "49%", "0%", "49%",
         "IT 运维服务", "服务板块", "人民币", "用友NC", "是", None, None, None,
         "根据投资协议委派董事会 5 席中的 3 席，主导相关活动"],
        [6, HK, "香港公司", None, "中国香港", PARENT, "100%", "0%", "100%", "海外销售",
         "海外板块", "港币", "SAP", "是", None, None, None, None],
        [7, ASSOC, "辰远新材料", "91320200MA1X5Y7B9G", "江苏无锡", PARENT, "30%", "0%",
         "30%", "新材料", None, "人民币", None, "否", None, None, None, "联营企业，具有重大影响"],
    ]
    for r in rows:
        ws.append(r)


CAS_NATURE = {"1": "借", "2": "贷", "4": "贷", "5": "借"}


def _nature(code: str) -> str:
    if code.startswith("6"):
        return "贷" if code in ("6001", "6051", "6111", "6301") else "借"
    if code in ("1231", "1602", "1702", "1471"):
        return "贷"
    return CAS_NATURE.get(code[0], "借")


# ----------------------------------------------------------------- P2: consolidation
# What the client's consolidation team prepared, from the trial balances it had.
# Planted (EXPECTED, P2):
#   X-07  the parent's column was taken from its first trial balance (v1): 营业收入,
#         合同负债, 货币资金, 营业外收入 and 未分配利润 differ from the current v2
#   X-08  研发科技's trial balance is out by 5,000; its column and the consolidated
#         balance sheet carry the difference
#   X-10  the 2,000,000 parent ↔ 研发科技 balance is not eliminated; the unrealised
#         profit in the sales company's stock (4,000,000 at the parent's 25% margin =
#         1,000,000) is not eliminated; 数字服务's non-controlling interest is booked
#         on share capital only (51% × 10,000,000 = 5,100,000 instead of 51% × equity
#         9,151,800 = 4,667,418) and no 少数股东损益 (51% × 3,208,300 = 1,636,233)
#   right the 200,000 the sales company paid on 31 Dec (received in January) is
#         adjusted (TZ-01) before the 4,300,000 balance is eliminated (DX-06)
IC_SALE, IC_COST, IC_UNSOLD = 25_000_000, 18_750_000, 4_000_000     # parent's margin 25%
SVC_SERVICE = 1_200_000
WP_COLUMNS = [(PARENT, "母公司"), (MFG, "智能制造"), (SALES, "销售公司"), (RND, "研发科技"),
              (SVC, "数字服务"), (HK, "香港公司（折算后）")]
CONSOL_ENTRIES = [  # (no., type, 摘要, companies, [(line, debit, credit)])
    ("TZ-01", "合并调整", "销售公司12月31日支付母公司货款，母公司2027年1月收到（在途款）",
     "华辰集团、销售公司", [("货币资金", 200_000, 0), ("应收账款", 0, 200_000)]),
    ("DX-01", "合并抵销", "长期股权投资与子公司所有者权益抵销", "华辰集团、智能制造",
     [("实收资本", 60_000_000, 0), ("长期股权投资", 0, 60_000_000)]),
    ("DX-02", "合并抵销", "长期股权投资与子公司所有者权益抵销", "华辰集团、销售公司",
     [("实收资本", 20_000_000, 0), ("长期股权投资", 0, 20_000_000)]),
    ("DX-03", "合并抵销", "长期股权投资与子公司所有者权益抵销", "华辰集团、研发科技",
     [("实收资本", 10_000_000, 0), ("长期股权投资", 0, 10_000_000)]),
    ("DX-04", "合并抵销", "长期股权投资与子公司所有者权益抵销，确认少数股东权益（持股49%）",
     "华辰集团、数字服务", [("实收资本", 10_000_000, 0), ("长期股权投资", 0, 4_900_000),
                      ("少数股东权益", 0, 5_100_000)]),
    ("DX-05", "合并抵销", "长期股权投资与子公司所有者权益抵销，确认商誉", "华辰集团、香港公司",
     [("实收资本", 10_380_000, 0), ("商誉", 5_220_000, 0), ("长期股权投资", 0, 15_600_000)]),
    ("DX-06", "合并抵销", "内部往来抵销：母公司应收销售公司货款", "华辰集团、销售公司",
     [("应付账款", 4_300_000, 0), ("应收账款", 0, 4_300_000)]),
    ("DX-07", "合并抵销", "内部交易抵销：母公司向销售公司销售智能装备", "华辰集团、销售公司",
     [("营业收入", IC_SALE, 0), ("营业成本", 0, IC_SALE)]),
    ("DX-08", "合并抵销", "内部交易抵销：数字服务向母公司提供运维服务", "数字服务、华辰集团",
     [("营业收入", SVC_SERVICE, 0), ("管理费用", 0, SVC_SERVICE)]),
]
_P2_CACHE: dict[str, bytes] = {}


def _group_figures(files: dict[str, str]) -> dict[str, dict[str, float]]:
    """
    Each consolidated company's statement lines (net, RMB) as the system reads the
    demo trial balances - 香港公司 at the example rates - with the parent's first
    version, which the client's consolidation team used.
    """
    import tempfile

    import consol
    import db
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "build.db")
        db.init_db(path)
        c = db.connect(path)
        try:
            eid = import_demo(c, "demo", files, with_p1=False, with_p2=False)["engagement_id"]
            fig = consol.company_figures(c, eid)
        finally:
            c.close()
    nets = {k: dict(v["nets"]) for k, v in fig["current"].items()}
    nets[PARENT] = dict(dict(fig["older"][PARENT])["本期科目余额表 v1"])
    return nets


def _wp_sheets(nets: dict[str, dict[str, float]], parent: str = PARENT,
               columns: list[tuple[str, str]] = WP_COLUMNS, entries: list[tuple] = CONSOL_ENTRIES):
    """The consolidation workpaper: balance sheet and income statement sheets."""
    import consol
    from engines import consolidation as cons
    m = consol.meta()
    gross: dict[tuple[str, str], float] = defaultdict(float)    # (line, adj_dr ...) -> sum
    for _no, typ, _desc, _who, ls in entries:
        k = "adj" if typ == "合并调整" else "elim"
        link = 0.0
        for label, dr, cr in ls:
            line = cons.match_line(label, m)
            gross[(line, f"{k}_dr")] += dr
            gross[(line, f"{k}_cr")] += cr
            if m[line]["statement"] == "IS":
                link += dr - cr
        gross[(cons.RE_LINE, f"{k}_dr" if link > 0 else f"{k}_cr")] += abs(link)
    cols = [n for n, _ in columns]
    lines = {k for n in cols for k, v in nets[n].items() if abs(v) > 0.005}
    lines |= {ln for ln, _ in gross} | {cons.NCI_LINE, cons.NCI_PL_LINE}

    def net(col, line):
        if col in cols:
            return nets[col].get(line, 0.0)
        agg = sum(nets[n].get(line, 0.0) for n in cols)
        if col == "aggregate":
            return agg
        return agg + sum(gross[(line, f"{k}_dr")] - gross[(line, f"{k}_cr")]
                         for k in ("adj", "elim"))

    amount_cols = cols + ["aggregate", "consolidated"]

    def amounts(line):
        return {col: round(cons.to_amount(line, net(col, line), m), 2) for col in amount_cols}

    def row(label, vals, dr_cr=None):
        out = [label] + [vals.get(n) for n in cols] + [vals.get("aggregate")]
        out += [dr_cr.get(k) or None for k in ("adj_dr", "adj_cr", "elim_dr", "elim_cr")] \
            if dr_cr else [None] * 4
        return out + [vals.get("consolidated")]

    def line_row(line, label=None):
        a = amounts(line)
        if line == cons.NCI_LINE or line == cons.NCI_PL_LINE:     # no company figure
            a = {k: (v if k == "consolidated" else None) for k, v in a.items()}
        return row(label or line, a, {k: gross[(line, k)] for k in
                                      ("adj_dr", "adj_cr", "elim_dr", "elim_cr")})

    def total(label, members, sign=1):
        return row(label, {col: round(sign * sum(amounts(x)[col] or 0 for x in members), 2)
                           for col in amount_cols})

    def ordered(pred):
        return sorted((x for x in lines if pred(m.get(x) or {})), key=lambda x: m[x]["order"])

    def header(ws, title):
        ws.append([title])
        ws.append([f"编制单位：{parent}", None, None, None, "2026年12月31日", None, None, None,
                   None, None, None, None, "单位：元"])
        ws.append(["项目"] + [h for _, h in columns] + ["汇总数", "合并调整", None, "合并抵销",
                                                          None, "合并数"])
        ws.append([None] * (len(cols) + 2) + ["借方", "贷方", "借方", "贷方", None])

    def bs(ws):
        header(ws, "合并资产负债表工作底稿")
        groups = {}
        for sec in ("流动资产", "非流动资产", "流动负债", "非流动负债"):
            ls = ordered(lambda x, s=sec: x.get("section") == s)
            groups[sec] = ls
            ws.append([f"{sec}："])
            for x in ls:
                ws.append(line_row(x))
            ws.append(total(f"{sec}合计", ls))
            if sec == "非流动资产":
                ws.append(total("资产总计", groups["流动资产"] + ls))
            if sec == "非流动负债":
                ws.append(total("负债合计", groups["流动负债"] + ls))
        eq = ordered(lambda x: x.get("section") == "所有者权益" and x.get("line") != cons.NCI_LINE)
        ws.append(["所有者权益："])
        for x in eq:
            ws.append(line_row(x))
        ws.append(total("归属于母公司所有者权益合计", eq))
        ws.append(line_row(cons.NCI_LINE))
        ws.append(total("所有者权益合计", eq + [cons.NCI_LINE]))
        ws.append(total("负债和所有者权益总计",
                        groups["流动负债"] + groups["非流动负债"] + eq + [cons.NCI_LINE]))
        ws.append([])
        ws.append(["编制人：刘洋（集团合并组）", None, None, None, "复核人：周倩（财务经理）"])

    def is_(ws):
        header(ws, "合并利润表工作底稿")
        pl = ordered(lambda x: x.get("statement") == "IS" and x.get("line") != cons.NCI_PL_LINE)

        def sec(*names):
            return [x for x in pl if m[x]["section"] in names]
        prefix = {"营业收入": "一、", "营业成本": "减：", "营业外收入": "加：", "营业外支出": "减：",
                  "所得税费用": "减："}
        first_other = next(iter(sec("其他收益及损失")), None)
        for x in sec("营业收入", "营业成本及费用", "其他收益及损失"):
            ws.append(line_row(x, (prefix.get(x) or ("加：" if x == first_other else "  ")) + x))
        op = sec("营业收入", "营业成本及费用", "其他收益及损失")
        ws.append(_pl_total("二、营业利润", op, net, amount_cols, m, row))
        for x in sec("营业外收支"):
            ws.append(line_row(x, prefix.get(x, "  ") + x))
        pbt = op + sec("营业外收支")
        ws.append(_pl_total("三、利润总额", pbt, net, amount_cols, m, row))
        for x in sec("所得税"):
            ws.append(line_row(x, prefix.get(x, "  ") + x))
        ws.append(_pl_total("四、净利润", pl, net, amount_cols, m, row))
        nci = line_row(cons.NCI_PL_LINE, "其中：少数股东损益")
        ws.append(_pl_total("其中：归属于母公司所有者的净利润", pl + [cons.NCI_PL_LINE], net,
                            amount_cols, m, row))
        ws.append(nci)
        ws.append([])
        ws.append(["编制人：刘洋（集团合并组）", None, None, None, "复核人：周倩（财务经理）"])

    return [("合并资产负债表", bs), ("合并利润表", is_)]


def _pl_total(label, members, net, amount_cols, m, row):
    """Profit to that point: minus the net of the income-statement lines above it."""
    return row(label, {col: round(-sum(net(col, x) for x in members), 2) for col in amount_cols})


def _entries_sheet(ws, parent: str = PARENT, entries: list[tuple] = CONSOL_ENTRIES):
    ws.append(["2026年度合并调整及抵销分录"])
    ws.append([f"编制单位：{parent}", None, None, None, None, "单位：元"])
    ws.append(["分录编号", "分录类型", "摘要", "报表项目", "借方金额", "贷方金额", "涉及公司"])
    tdr = tcr = 0
    for no, typ, desc, who, ls in entries:
        for i, (label, dr, cr) in enumerate(ls):     # number, type, 摘要: first row only
            ws.append([no if i == 0 else None, typ if i == 0 else None,
                       desc if i == 0 else None, label, dr or None, cr or None,
                       who if i == 0 else None])
            tdr, tcr = tdr + dr, tcr + cr
    ws.append(["合计", None, None, None, tdr, tcr])
    ws.append([])
    ws.append(["编制人：刘洋（集团合并组）", None, None, "复核人：周倩（财务经理）"])


def _ic_txn_sheet(ws):
    ws.append(["2026年度集团内部交易明细"])
    ws.append([f"编制单位：{PARENT}", None, None, None, None, "单位：元"])
    ws.append(["销售方", "购买方", "交易内容", "交易金额（不含税）", "销售方成本",
               "期末购买方结存（未对外销售）", "备注"])
    ws.append(["华辰集团", "销售公司", "智能装备整机", IC_SALE, IC_COST, IC_UNSOLD,
               "销售公司期末库存中尚有 4,000,000 未对外销售"])
    ws.append(["数字服务", "华辰集团", "信息系统运维服务", SVC_SERVICE, None, None,
               "服务已于当年耗用"])


def _ic_bal_sheet(ws):
    ws.append(["2026年12月31日集团内部往来明细"])
    ws.append([f"编制单位：{PARENT}", None, None, "单位：元"])
    ws.append(["本公司", "往来单位", "报表项目", "期末余额", "备注"])
    ws.append(["华辰集团", "销售公司", "应收账款", 4_500_000, None])
    ws.append(["销售公司", "华辰集团", "应付账款", 4_300_000,
               "12月31日支付 200,000，母公司2027年1月收到"])
    ws.append(["华辰集团", "研发科技", "其他应收款", 2_000_000, "借给研发科技的开办资金"])
    ws.append(["研发科技", "华辰集团", "其他应付款", 2_000_000, "研发科技账上未按往来单位核算"])


def _p2_files(files: dict[str, str]) -> dict[str, bytes]:
    """The four consolidation files; the workpaper needs the companies' figures."""
    if not _P2_CACHE:
        nets = _group_figures(files)
        _P2_CACHE["consol_wp"] = _xlsx(_wp_sheets(nets))
        _P2_CACHE["consol_entries"] = _xlsx([("抵销分录", _entries_sheet)])
        _P2_CACHE["ic_txn"] = _xlsx([("内部交易", _ic_txn_sheet)])
        _P2_CACHE["ic_bal"] = _xlsx([("内部往来", _ic_bal_sheet)])
    return dict(_P2_CACHE)


FILES = {
    "parent": "母公司2026年科目余额表.xlsx",
    "parent_v2": "母公司2026年科目余额表（更新版）.xlsx",
    "mfg": "制造子公司2026年科目余额表.xlsx",
    "sales": "销售子公司2026年科目余额表.xlsx",
    "rnd": "研发子公司2026年科目余额表.csv",
    "svc": "服务子公司2026年科目余额表.xlsx",
    "hk": "境外子公司2026年科目余额表.xlsx",
    "prior": "2025年科目余额表.xlsx",
    "structure": "集团架构及子公司清单.xlsx",
    "fs_prior": "2025年财务报表.xlsx",
    "fs_draft": "2026年初步财务报表.xlsx",
    "schedules": "部分科目组成.xlsx",
    "journal": "销售子公司序时账.xlsx",
    "einvoices": "销售子公司2026年销项数电票.zip",
    # V4.4: the sales company's bank statements
    "bank_boc": "销售子公司中国银行流水.xlsx",
    "bank_ccb": "销售子公司建设银行流水（中注协格式）.xml",
    # P2: what the client's consolidation team prepared
    "consol_wp": "2026年合并报表工作底稿.xlsx",
    "consol_entries": "2026年合并调整及抵销分录.xlsx",
    "ic_txn": "2026年集团内部交易明细.xlsx",
    "ic_bal": "2026年集团内部往来明细.xlsx",
}

# file key -> (doc type, entity, tb kind, stage, sheet)
MANIFEST = {
    "structure": ("集团架构及子公司清单", None, None, None, None),
    "parent": ("科目余额表", PARENT, "本期", "初步", None),
    "mfg": ("科目余额表", MFG, "本期", "初步", None),
    "sales": ("科目余额表", SALES, "本期", "初步", None),
    "rnd": ("科目余额表", RND, "本期", "初步", None),
    "svc": ("科目余额表", SVC, "本期", "初步", None),
    "hk": ("科目余额表", HK, "本期", "初步", None),
    "prior": ("科目余额表", None, "上期", "最终", None),
    "fs_prior": ("财务报表", PARENT, None, "最终报表", None),
    "fs_draft": ("财务报表", PARENT, None, "客户原始报表", None),
    "schedules": ("科目组成及明细", PARENT, None, None, None),
    "parent_v2": ("科目余额表", PARENT, "本期", "客户调整后", None),
    "journal": ("序时账", SALES, None, None, None),
    "einvoices": ("电子发票（数电票）", SALES, None, None, None),
    "bank_boc": ("银行流水", SALES, None, None, None),
    "bank_ccb": ("银行流水", SALES, None, None, None),
    "consol_wp": ("合并报表底稿", None, None, None, None),
    "consol_entries": ("合并调整及抵销分录", None, None, None, None),
    "ic_txn": ("集团内部交易明细", None, None, None, None),
    "ic_bal": ("集团内部往来明细", None, None, None, None),
}

EXPECTED = [
    ("多行中文表头及合并单元格", "mfg", "表头识别为 期初/本期/本年累计/期末 × 借/贷，共 8 个金额字段"),
    ("表头无合并单元格（分组标题需向右延续）", "svc", "识别 期初方向/期初金额/期末方向/期末金额"),
    ("科目编码不一致（SAP 六位编码、NC 带点编码）", "hk", "按英文名称同义词映射到参考科目"),
    ("科目名称不一致（产品销售收入、营业费用、产成品）", "mfg", "同义词映射到 主营业务收入/销售费用/库存商品"),
    ("父级与子级科目同时存在", "parent", "汇总只取一级科目，不重复计算"),
    ("金额单位为万元", "sales", "识别“金额单位：万元”并换算为元"),
    ("单列余额 + 科目余额方向", "sales", "按余额方向确定借贷"),
    ("单列带符号余额（贷方为负）", "hk", "借正贷负"),
    ("缺失比较期间（新设公司）", "rnd", "TB-05 Insufficient Data"),
    ("科目余额表不平衡", "rnd", "TB-02 Warning/Failed：期末借贷差 5,000"),
    ("上期期末与本期期初不一致", "svc", "TB-05 Failed：2241 及未分配利润各差 18,000"),
    ("导出遗漏下级科目", "svc", "TB-06 Failed：6602 与下级合计差 186,300"),
    ("GBK 编码 CSV、千分位、括号负数", "rnd", "正确解析"),
    ("合计行、表尾签字", "parent", "排除，不作为科目导入"),
    ("公式无缓存结果、隐藏列", "mfg", "提示公式未计算；隐藏列不影响导入"),
    ("明细客户贷方余额", "parent", "深圳拓维贷方余额重分类至合同负债（v1 800,000；更新版 2,300,000）"),
    ("明细供应商借方余额", "parent", "宁波华瑞借方余额 550,000 重分类至预付款项"),
    ("研发费用记在管理费用下", "rnd", "660201 研发费用 单独映射至“研发费用”，未单独映射时提示"),
    ("应交增值税借方余额", "parent", "重分类至其他流动资产"),
    ("外币报表（港币）", "hk", "未录入汇率时标识为尚未折算、集团汇总不完整；录入汇率后按折算金额汇总"),
    ("持股 49% 但纳入合并范围", "structure", "不按 50% 规则判断；记录控制依据"),
    ("更新版科目余额表", "parent_v2", "生成 v2，旧版保留；收入、利润总额变化并提示影响"),
    # P1
    ("序时账只在凭证第一行打印日期和凭证号", "journal", "按凭证延续日期及凭证号，每行保留原始行号"),
    ("序时账导出遗漏一张凭证", "journal", "J-02 2026-10 凭证号不连续；J-06（X-02）应收账款借方、"
                                     "主营业务收入贷方各差 186,000"),
    ("期末大额收入期后冲回（收入跨期）", "journal", "JE-01/JE-03/JE-04：12月27日（周日）2,800,000；"
                                             "JE-02：2027年1月8日冲回"),
    ("收入的异常对方科目", "journal", "JE-08：借记应付账款、贷记主营业务收入 300,000；"
                                 "JE-07 制单人与审核人相同"),
    ("缺失审批记录", "journal", "JE-06：7月向母公司采购 3,200,000 的凭证无审核人"),
    ("重复交易", "journal", "JE-13：8月12日两张内容完全相同的采购凭证"),
    ("疑似拆分付款", "journal", "JE-10：11月23–25日向嘉兴锐丰付款三笔各 45,000"),
    ("集团内部往来差异", "sales", "X-04 未通过：母公司应收华辰销售 4,500,000，华辰销售应付母公司 "
                              "4,300,000，差额 200,000（12月31日在途款）"),
    ("内部往来只有一方注明单位", "rnd", "X-04 警告：母公司其他应收款-研发科技 2,000,000，研发子公司"
                                  "其他应付款未注明单位，需人工核对（导入往来明细后见 P2）"),
    ("科目组成与余额表不一致", "schedules", "X-03：北京星衡明细多 200,000；明细表按 v1 编制，"
                                      "深圳拓维与 v2 相差 1,500,000"),
    ("初步报表与更新版余额表不一致", "fs_draft", "X-01 未通过：初步报表按 v1 编制且未重分类明细"
                                          "反向余额（应收账款、应付账款、货币资金）"),
    ("外币报表折算", "hk", "按示例汇率折算后计入集团汇总；未提供期初未分配利润人民币金额，"
                       "X-05 警告"),
    ("与母公司的大额采购往来", "journal", "JE-11：按往来单位及科目汇总为一条提示（23 笔），"
                                   "与 X-04 对照"),
    ("已更正及未更正错报", "journal", "AJE-002 已更正；AJE-001 及 DIS-001 未更正，汇总评价并提示"
                                  "性质上可能重大的事项"),
    # P2
    ("合并底稿母公司列按旧版余额表编制", "consol_wp", "X-07 未通过：母公司 货币资金、合同负债、未分配利润、"
                                          "营业收入、营业外收入与 v2 不一致，提示该列与 v1 一致"),
    ("单体报表不平衡带入合并报表", "consol_wp", "X-08 未通过：合并资产负债表差 5,000，来自研发科技列"),
    ("分录编号、类型、摘要只在分录第一行", "consol_entries", "按分录延续编号、类型、摘要及涉及公司；"
                                               "X-09 通过（9 笔分录，与底稿调整及抵销列一致）"),
    ("内部往来未抵销", "consol_entries", "X-10 未通过：母公司其他应收款—研发科技 2,000,000 及研发科技"
                                    "其他应付款 2,000,000 缺少抵销分录"),
    ("内部交易未实现利润未抵销", "ic_txn", "X-10 未通过：期末结存 4,000,000 × 毛利率 25% = 1,000,000"),
    ("少数股东权益按实收资本计算", "consol_entries", "X-10 未通过：少数股东权益应为 51% × 9,151,800 = "
                                          "4,667,418，客户 5,100,000；少数股东损益 1,636,233 未确认"),
    ("在途款先调整再抵销", "consol_entries", "TZ-01 调整 200,000 后与 DX-06 合计：母公司应收 4,500,000、"
                                       "销售公司应付 4,300,000 均已抵销"),
    ("往来明细补足未注明单位的一方", "ic_bal", "X-04：研发科技其他应付款按往来明细识别为应付母公司 "
                                       "2,000,000，该组往来核对一致"),
    ("客户合并数与重算的合并数", "consol_wp", "六层数据：按现行余额表（母公司 v2）及已更正的 AJE-002 "
                                     "重算的合并数与客户合并数的差异逐项列示"),
    # V4.3
    ("报销金额集中在审批限额以下", "journal", "JE-14：6601 销售费用借方 1,083 行，前两位 49 共 27 行"
                                   "（预期约 10 行，z = 5.5）；其中 19 笔在 49,000–49,999.99"
                                   "（赵磊 12 笔、孙婷 7 笔），总经理审批线 50,000"),
    ("收入无对应发票", "einvoices", "X-11：12月27日 2,800,000（期后冲回）及12月28日 300,000"
                             "（以供应商货款抵减）没有销项发票"),
    ("发票无对应收入", "einvoices", "X-11：10月23日开给成都蓝川的 186,000 发票，序时账没有收入"
                             "（即导出时遗漏的凭证，X-02）"),
    ("跨期开票", "einvoices", "X-11：2027年1月12日入账的 1,236,500 收入，发票于 2026年12月30日开具"),
    ("发票金额与收入不一致", "einvoices", "X-11：6月成都蓝川收入 749,400，发票不含税 725,400"
                                  "（发票按折让后金额开具），差 24,000"),
    ("发票购买方与客户不一致", "einvoices", "X-11：4月南京恒岳设备的收入 1,321,700，发票开给"
                                   "南京恒岳贸易有限公司"),
    ("发票已红冲、收入未冲减", "einvoices", "X-11：9月广州启航 1,506,200 的发票于10月15日全额红冲，"
                                   "收入未冲减"),
    ("分次开票", "einvoices", "X-11：8月一笔收入分两张发票开具，合计一致，不作为差异"),
    # V4.4
    ("网银流水表头上方注明账号及期间", "bank_boc", "识别表头，账号、户名、开户行及起止日期取自表头上方；"
                                         "借方发生额为付出、贷方发生额为收到"),
    ("中注协银行流水数据格式（XML）", "bank_ccb", "按 T/CICPA 0104—2023 的 Bank_Transaction 元素读取"),
    ("回款记错银行账户（串户）", "bank_ccb", "X-12：武汉中瑞的 5 笔回款 8,132,100 实际存入建设银行，"
                                     "账面记入中国银行；建设银行明细科目因此为贷方余额 4,510,900"),
    ("流水被删除一行", "bank_ccb", "B-01 未通过：8月18日前后余额不连续，差 380,000；账面也没有这笔付款，"
                            "调节后仍差 380,000"),
    ("第三方回款", "bank_boc", "X-12：4月10日南京恒岳设备的回款由南京恒岳贸易有限公司支付"
                          "（与 X-11 发票购买方一致）"),
    ("货款付至个人账户", "bank_ccb", "X-12 收款方与账面不一致、BF-01：9月22日支付常州远达的货款付给个人"),
    ("银行已收、账面未记录", "bank_boc", "X-12：9月18日收到深圳前海瑞诚 386,000，序时账没有；"
                                "BF-03 对方不是账面往来单位"),
    ("快进快出", "bank_boc", "BF-02：6月15日收到 1,500,000，6月17日同额付出，均未入账"),
    ("期末未达账项", "bank_boc", "X-12：12月31日记账支付母公司 200,000，银行 2027年1月4日付出"
                           "（与 X-04 的在途款一致）"),
]


def build_files(out_dir: str = DEMO_DIR) -> dict[str, str]:
    """Write every demo client file; returns {key: path}."""
    os.makedirs(out_dir, exist_ok=True)
    data: dict[str, bytes] = {}
    p = parent_ledger()
    data["parent"] = _xlsx([("科目余额表", _u8_sheet(p.rows(), PARENT,
                                                    "2026年1月-2026年12月"))])
    data["parent_v2"] = _xlsx([("科目余额表", _u8_sheet(parent_ledger(True).rows(), PARENT,
                                                       "2026年1月-2026年12月"))])
    a, b = mfg_ledgers()
    data["mfg"] = _xlsx([("科目余额表", _k3_sheet(b.rows(ytd=a), MFG, "2026年12月"))])
    data["sales"] = _xlsx([("Sheet1", _kingdee_cloud_sheet(
        sales_ledger().rows(), SALES, "2026年1月 至 2026年12月", _nature))])
    data["rnd"] = _rnd_csv(rnd_ledger().rows())
    data["svc"] = _xlsx([("科目余额表", _nc_sheet(svc_ledger().rows(), SVC,
                                                 "2026-01 至 2026-12", {"6602.04"}))])
    data["hk"] = _xlsx([("FBL3N", _sap_sheet(hk_ledger().rows(), HK))])
    data["prior"] = _xlsx([
        ("母公司", _u8_sheet(parent_prior_ledger().rows(), PARENT, "2025年1月-2025年12月")),
        ("数字服务", _nc_sheet(svc_prior_ledger().rows(), SVC, "2025-01 至 2025-12"))])
    data["structure"] = _xlsx([("子公司清单", _structure_sheet)])
    data["fs_prior"] = _xlsx([("资产负债表", _fs_sheet(parent_prior_ledger(),
                                                      "资产负债表（摘要）", True))])
    data["fs_draft"] = _xlsx([("资产负债表", _fs_sheet(p, "资产负债表（摘要，初步）"))])
    data["schedules"] = _xlsx([("应收账款", _schedule_sheet(p))])
    j26, j27, _missing = sales_journal()
    data["journal"] = _xlsx([("2026年", _journal_sheet(j26, SALES, "2026年第1期 至 2026年第12期")),
                             ("2027年1月", _journal_sheet(j27, SALES, "2027年第1期"))])
    data["einvoices"] = _einvoice_zip(sales_invoices())
    data["bank_boc"] = _xlsx([("交易明细", _boc_sheet)])
    data["bank_ccb"] = _ccb_xml()
    out = {}
    for k, content in data.items():
        path = os.path.join(out_dir, FILES[k])
        with open(path, "wb") as f:
            f.write(content)
        out[k] = path
    for k, content in _p2_files(out).items():
        path = os.path.join(out_dir, FILES[k])
        with open(path, "wb") as f:
            f.write(content)
        out[k] = path
    return out


# ----------------------------------------------------------------- import
HK_RATES = {"closing": 0.9120, "average": 0.9165, "historical": 0.8650, "opening_rate": 0.9230,
            "source": "演示用示例汇率（非中国人民银行公布数；实际业务请录入公布的人民币汇率中间价及取数日期）"}


def import_demo(c, by: str, files: dict[str, str] | None = None,
                with_update: bool = True, with_p1: bool = True, with_p2: bool = True) -> dict:
    """
    Run the intake on the demo files with the system's own recognition:
    engagement, group structure, components, trial balances, prior year,
    high-score mapping suggestions confirmed in bulk (as a user would with
    the bulk button), example FX rates for the Hong Kong company, scoping
    inputs, materiality from the group PBT, and the client's updated parent
    trial balance as version 2. with_p1 then imports the sales journal and
    runs the P1 checks (see demo_p1); with_p2 imports the client's
    consolidation workpaper, entries and intercompany detail (see demo_p2).
    """
    import intake
    import pipeline
    import planning
    from ingest import reader

    files = files or build_files()
    eid = intake.save_profile(c, {
        "client_name": PARENT, "group_name": "华辰科技集团", "project_name":
        "华辰科技集团 2026 年度财务报表审计", "period_start": "2026-01-01",
        "period_end": "2026-12-31", "currency": "CNY", "presentation_currency": "CNY",
        "entity_type": "普通非上市企业", "listing_status": "非上市", "industry": "智能装备制造",
        "engagement_type": "年度财务报表审计", "accounting_framework": "企业会计准则",
        "auditing_framework": "中国注册会计师审计准则", "first_or_recurring": "连续审计",
        "audit_scope_type": "集团审计", "partner": "王合伙人", "team_members": "张敏、李强",
        "reviewed_by": "陈经理", "prepared_by": "张敏", "status": "执行中",
        "acceptance_status": "已完成", "independence_status": "已确认",
        "engagement_letter_ref": "HC-2026-EL-01"}, by)

    stored: dict[str, tuple[int, bytes]] = {}

    def store(key):
        if key in stored:                      # one upload, several sheets
            return stored[key]
        doc, ent, kind, stage, _ = MANIFEST[key]
        with open(files[key], "rb") as f:
            content = f.read()
        fid, _dup = intake.store_file(c, eid, content, FILES[key], doc, by,
                                      doc_stage=stage if doc == "财务报表" else None)
        stored[key] = (fid, content)
        return stored[key]

    fid, content = store("structure")
    wb = reader.read_workbook(content, FILES["structure"])
    rows, _ = intake.entities_from_sheet(wb.sheets[0])
    for r in rows:
        r["functional_currency"] = {"人民币": "CNY", "港币": "HKD"}.get(
            r.get("functional_currency"), r.get("functional_currency"))
    intake.save_entities(c, eid, rows, by, source=FILES["structure"])
    ids = {e["entity_name"]: e["entity_id"] for e in intake.entities(c, eid)}
    intake.suggest_components(c, eid, by)
    for comp in intake.components(c, eid):
        intake.save_component(c, eid, comp["component_name"], comp["entities"], by,
                              basis=comp["basis"], status="已确认",
                              reason="演示：集团项目组按法律实体确定组成部分",
                              component_id=int(comp["component_id"]))

    def tb(key, entity, sheet=None, kind="本期", stage="初步", unit=None, complete="是"):
        fid, content = store(key)
        wb = reader.read_workbook(content, FILES[key])
        sh = wb.sheet(sheet) if sheet else wb.sheets[0]
        p = intake.parse_sheet(sh, FILES[key])
        mapping = {f: v["col"] for f, v in p["fields"].items()}
        u = unit or p["meta"]["unit"] or "元"
        res = intake.standardise(sh, p["header"], mapping, u)
        ent = intake.entity(c, ids[entity])
        return intake.confirm_tb(
            c, eid, ids[entity], fid, sh.name, res, kind=kind, stage=stage,
            period_start=p["meta"]["period_start"], period_end=p["meta"]["period_end"],
            unit=u, by=by, currency=p["meta"]["currency"] or ent.get("functional_currency"),
            unit_in_file=p["meta"]["unit"], entity_in_file=p["meta"]["entity_name"],
            complete=complete, mapping=mapping)

    tb("prior", PARENT, "母公司", kind="上期", stage="最终")
    tb("prior", SVC, "数字服务", kind="上期", stage="最终")
    for key, ent in (("parent", PARENT), ("mfg", MFG), ("sales", SALES), ("rnd", RND),
                     ("svc", SVC), ("hk", HK)):
        tb(key, ent)
    for key in ("fs_prior", "fs_draft", "schedules"):
        store(key)
    n_conf = 0
    for name, i in ids.items():
        df = intake.mapping_table(c, eid, i)
        if len(df):
            codes = df[(df["status"] == "Suggested") & (df["score"] >= 95)]["client_code"]
            n_conf += intake.confirm_suggestions(c, eid, i, list(codes), by)
        ds = intake.current_dataset_id(c, eid, i)
        if ds:
            intake.run_validation(c, eid, ds)     # re-run now P&L accounts are mapped
    r = HK_RATES
    planning.save_fx(c, eid, ids[HK], closing=r["closing"], average=r["average"],
                     historical=r["historical"], opening_rate=r["opening_rate"],
                     opening_re_cny=None, source=r["source"], by=by)
    prep = intake.prepare_scoping(c, eid, by)
    group_pbt = next(x for x in intake.benchmark_candidates(c, eid)
                     if x["level"].startswith("集团") and x["benchmark_type"] == "PBT")
    pipeline.save_materiality(c, eid, {
        "benchmark_type": "PBT", "benchmark_amount": group_pbt["amount"],
        "percentage": 0.05, "adjustment_factor": 1.0, "te_percentage": 0.6,
        "sad_percentage": 0.05, "benchmark_source": group_pbt["source"],
        "reason_for_revision": "演示：以抵销前汇总利润总额为基准（百分比为示例参数，非准则规定）"},
        by=by, rescope=False)
    m = c.execute("SELECT te, sad FROM materiality_versions WHERE is_active=1").fetchone()
    pipeline.run_scoping(c, m[0], m[1], by=by, note="演示：基于科目余额表生成的范围确定数据")
    if with_update:
        tb("parent_v2", PARENT, stage="客户调整后")
        intake.suggest_mappings(c, eid, ids[PARENT])
    out = {"engagement_id": eid, "entities": len(ids), "confirmed": n_conf, "scoping": prep}
    if with_p1:
        out["p1"] = demo_p1(c, eid, by, files, ids, store)
    if with_p2:
        out["p2"] = demo_p2(c, eid, by, store)
    return out


def demo_p1(c, eid: int, by: str, files: dict[str, str], ids: dict[str, int], store) -> dict:
    """
    P1 steps on the demo: the sales company's journal (period + January 2027),
    cross-document checks, journal-entry testing, preliminary analytics, the two
    CSA 1141 matters recorded for assessment, and three example misstatements
    (one corrected, two not). Judgements stay with the user: risks are left
    unassessed and no scope decision is made.
    """
    import fieldwork
    import planning
    from ingest import reader

    fid, content = store("journal")
    wb = reader.read_workbook(content, FILES["journal"])
    jds = {}
    for sheet, kind, period in (("2026年", "本期序时账", ("2026-01-01", "2026-12-31")),
                                ("2027年1月", "期后序时账", ("2027-01-01", "2027-01-31"))):
        sh = wb.sheet(sheet)
        p = fieldwork.parse_journal(sh, FILES["journal"])
        mapping = {f: v["col"] for f, v in p["fields"].items()}
        res = fieldwork.standardise_journal(sh, p["header"], mapping, "元", period)
        jds[kind] = fieldwork.confirm_journal(c, eid, ids[SALES], fid, sh.name, res, kind=kind,
                                              period_start=period[0], period_end=period[1],
                                              unit="元", by=by, mapping=mapping)
    import einvoice
    fid, content = store("einvoices")
    ev = einvoice.import_invoices(c, eid, ids[SALES], fid,
                                  einvoice.read(content, FILES["einvoices"]), by)
    import bank                         # V4.4: one online-banking export, one CICPA XML
    fid, content = store("bank_boc")
    sh = reader.read_workbook(content, FILES["bank_boc"]).sheets[0]
    p = bank.parse_sheet(sh)
    mapping = {f: v["col"] for f, v in p["fields"].items()}
    bank.import_statement(c, eid, ids[SALES], fid,
                          bank.standardise(sh, p["header"]["end"], mapping, p["meta"]),
                          "excel", by, sh.name, p["meta"], mapping)
    fid, content = store("bank_ccb")
    bank.import_statement(c, eid, ids[SALES], fid, bank.read_xml(content), "xml", by)
    cross = planning.run_cross_checks(c, eid, by)
    je = fieldwork.run_je_flags(c, eid, ids[SALES], by)
    planning.run_analytics(c, eid, by)
    planning.add_presumed_risks(c, eid, by)
    mis = []
    mis.append(fieldwork.save_misstatement(c, eid, {
        "entity_id": ids[SALES], "type": "事实错报", "kind": "审计调整分录",
        "description": "演示：12月27日向南京恒岳发货即确认收入，客户于2027年1月尚未验收，期后已冲回（收入截止）",
        "found_by": "分录测试 JE-02 期后冲回、截止测试", "mgmt_response": "管理层认为金额不重大，未调整",
        "status": "未更正"}, [{"account_code": "6001", "debit": CUTOFF_SALE},
                            {"account_code": "1122", "credit": CUTOFF_SALE},
                            {"account_code": "1405", "debit": CUTOFF_COST},
                            {"account_code": "6401", "credit": CUTOFF_COST}], by))
    mis.append(fieldwork.save_misstatement(c, eid, {
        "entity_id": ids[SALES], "type": "事实错报", "kind": "审计调整分录",
        "description": "演示：以供应商货款抵减确认收入 300,000，无相关销售交易",
        "found_by": "分录测试 JE-08 收入的异常对方科目", "mgmt_response": "同意调整，已于审定前账套更正",
        "status": "已更正"}, [{"account_code": "6001", "debit": 300_000},
                            {"account_code": "220202", "credit": 300_000}], by))
    mis.append(fieldwork.save_misstatement(c, eid, {
        "entity_id": ids[PARENT], "type": "事实错报", "kind": "列报及披露错报",
        "description": "演示：母公司财务报表附注未披露对华辰销售的关联方销售",
        "amount": 25_000_000, "disclosure_effect": "关联方交易附注（第1323号）",
        "qualitative": 1, "qualitative_reason": "关联方交易披露，金额以外的性质因素",
        "status": "未更正", "found_by": "关联方识别程序"}, [], by))
    return {"journals": jds, "cross_checks": len(cross), "je_flags": len(je["flags"]),
            "einvoices": ev["added"], "bank_accounts": len(bank.accounts(c, eid, ids[SALES])),
            "misstatements": mis}


def demo_p2(c, eid: int, by: str, store) -> dict:
    """
    P2 on the demo: the client's intercompany balances and transactions, its
    consolidation workpaper and its adjustment and elimination entries, each
    imported with the columns the system recognised (as a user who accepts
    them would). Every import re-runs X-07 to X-10; the balances also re-run
    X-04. Nothing is concluded: the differences are questions for the client.
    """
    import consol

    out = {}
    for key, kind in (("ic_bal", "ic_balance"), ("ic_txn", "ic_transaction"),
                      ("consol_wp", "workpaper"), ("consol_entries", "entries")):
        fid, _content = store(key)
        cfg = "columns" if kind == "workpaper" else "fields"
        sheets = [{"sheet": x["sheet"], "parsed": x["parsed"], cfg: x["parsed"][cfg]}
                  for x in consol.parse_file(c, eid, fid, kind) if x["parsed"]["found"]]
        out[kind] = consol.confirm(c, eid, kind, fid, sheets, by,
                                   note="演示：按系统识别的列导入，未作修改")
    return out


if __name__ == "__main__":
    for k, path in build_files().items():
        print(f"{k:10s} {path}")
