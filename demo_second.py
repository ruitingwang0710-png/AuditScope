"""
demo_second.py - 澜禾食品集团, a second simulated group, for testing the agents only (V5.4)
==========================================================================================
Every result up to V5.3.1 comes from one group (demo_cn.py), and the agents' instructions and
checks were adjusted while looking at it. This group answers one question: does the same team
find mistakes in accounts it was not adjusted on? So the rules are:

  * the mistakes and the key (engines/agent_score.SECOND) were written before the agents were
    ever run on it, and
  * nothing in the agents may be changed because of what they miss here. Once that is done it
    is no longer a test, and a third group is needed.

Another trade (frozen food and cold-chain transport), other names, amounts and company
structure; the journal, invoices and bank statements belong to a manufacturer:

  澜禾食品集团有限公司（母公司）  buys raw materials, sells them to 冷冻公司 and outside
  澜禾冷冻食品有限公司（100%）    frozen food; journal, e-invoices and two bank accounts
  澜禾商贸有限公司（100%）        sells 冷冻公司's goods on
  澜禾冷链物流有限公司（60%）     transport, losing money

Some mistakes are of a kind the first group has too, with other facts. Others are new: a
receipt in the books that never reached the bank, a voucher that does not balance, an expense
moved to construction in progress, money out and back, a payment that went to someone else,
the sign of the non-controlling interest's loss, internal sales not eliminated, an entry not in
the workpaper, a wrong consolidated figure.

It is built in a temporary folder when a test paper needs it; no file is shipped and nothing is
written to a workspace. The file writers are those of demo_cn. All names, codes and amounts are
invented.
"""
from __future__ import annotations

import datetime as dt
import os
import random
import sys
from collections import defaultdict

import demo_cn as D
from demo_cn import Ledger, _split_amount

PARENT = "澜禾食品集团有限公司"
FROZEN = "澜禾冷冻食品有限公司"
TRADE = "澜禾商贸有限公司"
LOGI = "澜禾冷链物流有限公司"
SHORT = {PARENT: "澜禾集团", FROZEN: "冷冻公司", TRADE: "商贸公司", LOGI: "物流公司"}

CUSTOMERS = ["临沂禾味餐饮管理有限公司", "烟台鲜达超市有限公司", "淄博佳膳食品配送有限公司",
             "徐州味源食品有限公司", "天津津沽冷品有限公司"]
SUPPLIERS = ["潍坊绿原农产品有限公司", "威海渔港水产有限公司", "日照恒昌包装材料有限公司"]
ABC, CIB = "1002.01", "1002.02"                    # 农业银行, 兴业银行
BANK_OF = dict(zip(CUSTOMERS, (ABC, ABC, ABC, CIB, CIB))) | dict(zip(SUPPLIERS, (ABC, ABC, CIB)))

# ----------------------------------------------------------------- planted in 冷冻公司's books
CUTOFF = 1_960_000                 # sale of 30 Dec, turned back on 6 Jan
CAPITALISED = 640_000              # repairs moved from expense to construction in progress
PROMOTION = 480_000                # prepared and approved by one person, no attachment
SPLIT = 36_000                     # paid four times in four days
TWICE = 96_400                     # one purchase entered twice
FROM_PAYABLE = 850_000             # revenue booked against another payable
PREPAID = 1_500_000                # on a Saturday, nobody approved it
LEFT_OUT = 73_500                  # voucher missing from the export
TRANSPOSED = (41_200, 14_200)      # paid, and what the export shows on the debit side
NEVER_CAME = 1_150_000             # a receipt in the books that is not in the bank
BY_PERSON = (318_000, "周志强", "6228480299012345678")
OTHER_PAYEE = (268_000, "日照鑫源贸易有限公司")
UNBOOKED = ("2026-07-16", "上海铭泽商务咨询有限公司", 540_000)
OUT_AND_BACK = ("2026-05-11", "2026-05-15", "青岛泓盛投资有限公司", 2_600_000)
HIDDEN = ("2026-10-14", "济南信和企业管理咨询有限公司", 215_000)
IN_TRANSIT = 186_500               # paid on 31 Dec, through the bank on 4 Jan: ordinary
UNRECORDED_SALE = 412_000          # invoiced on 18 Dec, no revenue
INVOICED_MORE = 58_000
# ----------------------------------------------------------------- and elsewhere
IC_DIFF = 350_000                  # 冷冻公司 32,000,000 sold, 商贸公司 31,650,000 bought
SCHEDULE_DIFF, STATEMENT_DIFF = 420_000, 1_280_000
MOVEMENT_DIFF, OPENING_DIFF, TOLLS = 12_600, 90_000, 264_000
IC_SALES, IC_COST, IC_UNSOLD = 32_000_000, 25_600_000, 2_500_000     # margin 20%
PROFIT_ELIMINATED = 300_000        # should be 2,500,000 x 20% = 500,000
COLUMN_DIFF, CONSOLIDATED_DIFF, NOT_CARRIED = 270_000, 360_000, 480_000
RAW_SALES, RAW_COST, TRANSPORT = 18_000_000, 16_200_000, 1_420_000


# ----------------------------------------------------------------- 冷冻公司: journal, then TB
NAMES = {"1002": "银行存款", ABC: "中国农业银行", CIB: "兴业银行", "1122": "应收账款",
         "1122.01": "应收客户款", "1122.02": TRADE, "1123": "预付账款", "1403": "原材料",
         "1405": "库存商品", "1471": "存货跌价准备", "1601": "固定资产", "1602": "累计折旧",
         "1604": "在建工程", "2202": "应付账款", "2202.01": "应付供应商款", "2202.02": PARENT,
         "2211": "应付职工薪酬", "2221": "应交税费", "2241": "其他应付款", "4001": "实收资本",
         "4104": "利润分配", "6001": "主营业务收入", "6401": "主营业务成本", "6601": "销售费用",
         "6602": "管理费用", "6603": "财务费用", "6801": "所得税费用"}
OPENING = {ABC: 9_316_800, CIB: 1_987_300, "1122.01": 8_742_600, "1122.02": 3_900_000,
           "1123": 640_000, "1403": 3_268_400, "1405": 5_127_900, "1471": -180_000,
           "1601": 38_500_000, "1602": -11_240_000, "1604": 1_200_000, "2202.01": -5_936_200,
           "2202.02": -1_800_000, "2211": -1_126_500, "2221": -843_700, "2241": -1_250_000,
           "4001": -30_000_000}


def _day(date: str) -> str:
    """The date, or the Friday before it."""
    d = dt.date.fromisoformat(date)
    return (d - dt.timedelta(days=max(d.weekday() - 4, 0))).isoformat()


def _number(vouchers: list[dict]) -> list[dict]:
    """In date order within the accounting period, which is the month unless `period` says other."""
    vouchers.sort(key=lambda x: (x.get("period", x["date"])[:7], x["date"]))
    per: dict[str, int] = defaultdict(int)
    for x in vouchers:
        month = x.get("period", x["date"])[:7]
        per[month] += 1
        x["no"] = per[month]
    return vouchers


def journal() -> tuple[list[dict], list[dict]]:
    """Every voucher of 2026 as it should be, and those of January 2027."""
    rng = random.Random(5400)
    vs: list[dict] = []

    def v(date, desc, dr, cr, amt, who=None, preparer="韩雪", reviewer="马骏", attach=1,
          exact=False, **kw):
        """who stands on the receivable, payable, revenue or expense line, not on the bank's."""
        def cp(code):
            return who if who and not code.startswith("1002") else None
        vs.append({"date": date if exact else _day(date), "desc": desc, "preparer": preparer,
                   "reviewer": reviewer, "attach": attach,
                   "lines": [(dr, amt, 0, cp(dr)), (cr, 0, amt, cp(cr))], **kw})

    def d(m, day):
        return f"2026-{m:02d}-{day:02d}"

    def monthly(total, day, desc, dr, cr, who=None, **kw):
        for m, a in zip(range(1, 13), _split_amount(total, 12, rng)):
            v(d(m, day), desc, dr, cr, a, who, **kw)

    # sales to customers, and to the trading company
    for i, a in enumerate(_split_amount(45_876_300 - CUTOFF, 35, rng)):
        who = CUSTOMERS[(i * 2 + i // 5) % 5]
        v(d(i // 3 + 1, (7, 14, 23)[i % 3]), f"销售速冻食品 {who}", "1122.01", "6001", a, who, attach=2)
    v("2026-12-30", f"销售速冻食品 {CUSTOMERS[0]}", "1122.01", "6001", CUTOFF, CUSTOMERS[0], tag="cutoff")
    monthly(IC_SALES, 17, "向商贸公司销售速冻食品", "1122.02", "6001", TRADE, attach=2)
    v("2026-11-30", "往来款转收入", "2241", "6001", FROM_PAYABLE, "青岛盛和实业有限公司", attach=0)
    # collections
    for i, a in enumerate(_split_amount(43_918_500 - NEVER_CAME - BY_PERSON[0], 24, rng)):
        who = CUSTOMERS[i % 5]
        v(d(i // 2 + 1, 9 if i % 2 == 0 else 24), f"收到货款 {who}", BANK_OF[who], "1122.01", a, who)
    v("2026-08-19", f"收到货款 {CUSTOMERS[3]}", CIB, "1122.01", BY_PERSON[0], CUSTOMERS[3], tag="person")
    v("2026-12-28", f"收到货款 {CUSTOMERS[4]}", CIB, "1122.01", NEVER_CAME, CUSTOMERS[4], tag="phantom")
    monthly(29_700_000, 22, "收到商贸公司货款", ABC, "1122.02", TRADE)
    # purchases
    for i, a in enumerate(_split_amount(31_254_600 - LEFT_OUT - 2 * TWICE, 24, rng)):
        who = SUPPLIERS[i % 3]
        v(d(i // 2 + 1, 6 if i % 2 == 0 else 20), f"采购原材料 {who}", "1403", "2202.01", a, who)
    v("2026-09-08", f"采购包装箱 {SUPPLIERS[2]}", "1403", "2202.01", LEFT_OUT, SUPPLIERS[2], tag="missing")
    for _ in range(2):
        v("2026-04-21", f"采购冷冻虾仁 {SUPPLIERS[1]}", "1403", "2202.01", TWICE, SUPPLIERS[1])
    monthly(RAW_SALES, 5, "向集团采购原料", "1403", "2202.02", PARENT, attach=2)
    # payments
    monthly(17_400_000, 25, "支付集团原料款", "2202.02", ABC, PARENT)
    rest = 30_148_200 - OTHER_PAYEE[0] - 4 * SPLIT - IN_TRANSIT
    for i, a in enumerate(_split_amount(rest, 24, rng)):
        who = SUPPLIERS[i % 3]
        v(d(i // 2 + 1, 12 if i % 2 == 0 else 26), f"支付货款 {who}", "2202.01", BANK_OF[who], a, who)
    v("2026-03-18", f"支付货款 {SUPPLIERS[2]}", "2202.01", CIB, OTHER_PAYEE[0], SUPPLIERS[2], tag="payee")
    for day in (2, 3, 4, 5):
        v(d(6, day), "支付运费 昌邑宏运运输有限公司", "2202.01", ABC, SPLIT, "昌邑宏运运输有限公司")
    v("2026-12-31", f"支付货款 {SUPPLIERS[0]}", "2202.01", ABC, IN_TRANSIT, SUPPLIERS[0], tag="transit")
    v("2026-09-12", "预付速冻设备款 无锡寒锐制冷设备有限公司", "1123", CIB, PREPAID,
      "无锡寒锐制冷设备有限公司", reviewer=None, exact=True)
    # production and cost
    monthly(47_000_000, 28, "结转生产领料", "1405", "1403", attach=0)
    monthly(9_800_000, 28, "结转生产工人工资", "1405", "2211", attach=0)
    monthly(2_900_000, 28, "结转生产设备折旧", "1405", "1602", attach=0)
    monthly(3_650_000, 19, "支付冷库电费", "1405", CIB, "国网山东省电力公司潍坊供电公司")
    monthly(57_900_000, 28, "结转销售成本", "6401", "1405", attach=0)
    # expenses
    monthly(3_260_000, 20, "计提销售人员工资", "6601", "2211")
    monthly(2_140_000, 20, "计提管理人员工资", "6602", "2211")
    monthly(14_980_000, 10, "发放工资", "2211", ABC)
    monthly(TRANSPORT, 16, "支付物流公司冷链运输费", "6601", ABC, LOGI)
    monthly(5_000_000 - TRANSPORT, 21, "支付销售推广费", "6601", ABC, "济南众和广告有限公司")
    v("2026-10-21", "支付市场推广服务费", "6601", ABC, PROMOTION, "青岛启明策划有限公司",
      preparer="宋涛", reviewer="宋涛", attach=0)
    monthly(1_960_000 - TRANSPOSED[0], 18, "支付冷库维修费", "6602", ABC, "潍坊安达机电维修有限公司")
    v("2026-02-11", "支付消防检测费", "6602", ABC, TRANSPOSED[0], "潍坊平安消防检测有限公司",
      tag="transposed")
    v("2026-12-29", "调整：11月冷库维修费转入在建工程", "1604", "6602", CAPITALISED)
    monthly(620_000, 25, "计提折旧", "6602", "1602")
    monthly(86_400, 25, "银行手续费", "6603", ABC)
    for m, a in zip((3, 6, 9, 12), _split_amount(1_650_000, 4, rng)):
        v(d(m, 24), "计提企业所得税", "6801", "2221", a)
    for m, a in zip((1, 4, 7, 10), _split_amount(1_712_000, 4, rng)):
        v(d(m, 15), "缴纳企业所得税", "2221", ABC, a)
    year = _number(vs)

    vs = []
    v("2027-01-06", f"冲回12月销售 {CUSTOMERS[0]}", "6001", "1122.01", CUTOFF, CUSTOMERS[0])
    v("2027-01-13", f"销售速冻食品 {CUSTOMERS[1]}", "1122.01", "6001", 936_400, CUSTOMERS[1])
    v("2027-01-15", f"收到货款 {CUSTOMERS[3]}", CIB, "1122.01", 655_000, CUSTOMERS[3])
    v("2027-01-20", f"收到货款 {CUSTOMERS[2]}", ABC, "1122.01", 720_000, CUSTOMERS[2])
    return year, _number(vs)


def exported(year: list[dict]) -> list[dict]:
    """The journal as the client exported it: one voucher left out, one figure transposed."""
    out = []
    for x in year:
        if x.get("tag") == "missing":
            continue
        if x.get("tag") == "transposed":
            (code, _amt, cr, cp), bank_line = x["lines"]
            x = {**x, "lines": [(code, TRANSPOSED[1], cr, cp), bank_line]}
        out.append(x)
    return out


def frozen_ledger() -> Ledger:
    L = Ledger(NAMES, OPENING, balance_to="4104")
    for x in journal()[0]:
        for code, dr, cr, _cp in x["lines"]:
            L.dr[code] += dr
            L.cr[code] += cr
    return L


# ----------------------------------------------------------------- the other companies
def parent_ledger() -> Ledger:
    a, b = "烟台海丰水产有限公司", "寿光农丰蔬菜有限公司"
    c1, c2 = "青岛沐川餐饮管理有限公司", "济南麦丰食品有限公司"
    names = {
        "1001": "库存现金", "1002": "银行存款", "100201": "工商银行青岛分行",
        "100202": "青岛银行", "1122": "应收账款", f"1122|{FROZEN}": "应收账款",
        f"1122|{c1}": "应收账款", f"1122|{c2}": "应收账款", "1123": "预付账款",
        "1221": "其他应收款", f"1221|{LOGI}": "其他应收款", "1221|员工备用金": "其他应收款",
        "1405": "库存商品", "1511": "长期股权投资", "151101": FROZEN, "151102": TRADE,
        "151103": LOGI, "1601": "固定资产", "1602": "累计折旧", "1701": "无形资产",
        "1702": "累计摊销", "2001": "短期借款", "2202": "应付账款", f"2202|{a}": "应付账款",
        f"2202|{b}": "应付账款", "2211": "应付职工薪酬", "2221": "应交税费",
        "2241": "其他应付款", "4001": "实收资本", "4101": "盈余公积", "4104": "利润分配",
        "410401": "未分配利润", "6001": "主营业务收入", "6401": "主营业务成本",
        "6601": "销售费用", "6602": "管理费用", "660201": "职工薪酬", "660202": "折旧及摊销",
        "660203": "办公费", "6603": "财务费用", "6801": "所得税费用"}
    L = Ledger(names, {
        "1001": 18_600, "100201": 7_420_000, "100202": 9_150_000, f"1122|{FROZEN}": 1_800_000,
        f"1122|{c1}": 1_360_000, f"1122|{c2}": 985_000, "1123": 900_000,
        "1221|员工备用金": 45_000, "1405": 2_680_000, "151101": 30_000_000,
        "151102": 6_000_000, "151103": 6_000_000, "1601": 9_600_000, "1602": -2_870_000,
        "1701": 3_400_000, "1702": -680_000, "2001": -8_000_000, f"2202|{a}": -2_150_000,
        f"2202|{b}": -1_480_000, "2211": -386_000, "2221": -274_000, "2241": -520_000,
        "4001": -50_000_000, "4101": -1_200_000}, balance_to="410401")
    L.post([(f"1122|{FROZEN}", "6001", RAW_SALES), ("100201", f"1122|{FROZEN}", 17_400_000),
            (f"1122|{c1}", "6001", 9_600_000), ("100201", f"1122|{c1}", 9_240_000),
            (f"1122|{c2}", "6001", 7_150_000), ("100201", f"1122|{c2}", 6_980_000),
            ("1405", f"2202|{a}", 17_300_000), ("1405", f"2202|{b}", 13_900_000),
            ("6401", "1405", 30_760_000), (f"2202|{a}", "100201", 16_850_000),
            (f"2202|{b}", "100201", 13_520_000), ("6601", "100201", 420_000),
            ("660201", "2211", 1_640_000), ("660202", "1602", 410_000),
            ("660202", "1702", 170_000), ("660203", "100202", 380_000),
            ("6603", "100201", 396_000), ("2211", "100201", 1_585_000),
            (f"1221|{LOGI}", "100201", 3_000_000), ("1123", "100202", 6_000_000),
            ("100201", "2001", 5_000_000), ("6801", "2221", 143_500),
            ("2221", "100201", 130_000)])
    return L


def trade_ledger() -> Ledger:
    names = {"1002": "银行存款", "1122": "应收账款", "1405": "库存商品", "1601": "固定资产",
             "1602": "累计折旧", "2202": "应付账款", "220201": FROZEN, "220202": "其他供应商",
             "2211": "应付职工薪酬", "2221": "应交税费", "4001": "实收资本", "4104": "利润分配",
             "6001": "主营业务收入", "6401": "主营业务成本", "6601": "销售费用",
             "6602": "管理费用", "6801": "所得税费用"}
    L = Ledger(names, {"1002": 3_150_000, "1122": 6_480_000, "1405": 2_960_000,
                       "1601": 1_350_000, "1602": -420_000, "220201": -3_900_000,
                       "220202": -860_000, "2211": -318_000, "2221": -205_000,
                       "4001": -6_000_000}, balance_to="4104")
    L.post([("1122", "6001", 41_260_000), ("1002", "1122", 40_390_000),
            ("1405", "220201", IC_SALES - IC_DIFF), ("1405", "220202", 3_420_000),
            ("220201", "1002", 29_700_000), ("220202", "1002", 3_310_000),
            ("6401", "1405", 33_480_000), ("6601", "2211", 2_150_000),
            ("6601", "1002", 1_870_000), ("6602", "1002", 690_000), ("6602", "1602", 132_000),
            ("2211", "1002", 2_096_000), ("6801", "2221", 734_500), ("2221", "1002", 698_000)])
    return L


def _trade_rows() -> list[dict]:
    rows = trade_ledger().rows()
    next(r for r in rows if r["code"] == "2221")["cr"] -= MOVEMENT_DIFF      # closing still right
    return rows


LOGI_NAMES = {"1002": "银行存款", "1122": "应收账款", "1601": "固定资产", "1602": "累计折旧",
              "2001": "短期借款", "2202": "应付账款", "2211": "应付职工薪酬", "2241": "其他应付款",
              "224101": PARENT, "224102": "其他单位", "4001": "实收资本", "4104": "利润分配",
              "6001": "主营业务收入", "6401": "主营业务成本", "640101": "车辆运行费",
              "640102": "司机薪酬", "640103": "车辆折旧", "640104": "路桥费", "640105": "燃油费",
              "6602": "管理费用", "6603": "财务费用"}
LOGI_OPENING = {"1002": 1_286_000, "1122": 2_315_000, "1601": 16_800_000, "1602": -5_360_000,
                "2001": -6_000_000, "2202": -1_940_000, "2211": -412_000, "224102": -180_000,
                "4001": -10_000_000}


def logi_ledger() -> Ledger:
    L = Ledger(LOGI_NAMES, LOGI_OPENING, balance_to="4104")
    L.post([("1122", "6001", 12_480_000), ("1002", "1122", 12_105_000),
            ("640101", "1002", 5_320_000), ("640102", "2211", 4_210_000),
            ("640103", "1602", 1_980_000), ("640104", "1002", TOLLS),
            ("640105", "2202", 1_520_000), ("2202", "1002", 1_360_000),
            ("6602", "1002", 1_145_000), ("6602", "2211", 860_000), ("6603", "1002", 312_000),
            ("2211", "1002", 4_960_000), ("1002", "224101", 3_000_000),
            ("1601", "1002", 2_350_000)])
    return L


def _prior(L: Ledger, **change) -> Ledger:
    """Closing 2025 = opening 2026, apart from the change."""
    names = {k: x for k, x in L.names.items() if not k.startswith("6")}
    op = {k: x for k, x in L.open.items() if k not in ("4104", "410401")}
    for k, x in change.items():
        op[k.lstrip("_")] += x
    return Ledger(names, op, balance_to="410401" if "410401" in names else "4104")


# ----------------------------------------------------------------- e-invoices
SELLER = ("91370700MA3QX7T25K", FROZEN)
TAX_ID = dict(zip([*CUSTOMERS, TRADE],
                  ("91371300MA3T5W8R1B", "91370600MA3P2K6D9H", "91370300MA3N7F4C6L",
                   "91320300MA1Y3H8G5U", "91120116MA06R9J2X4", "91370200MA3W6B1N8E")))


def invoices() -> list[dict]:
    """Output invoices: one for each sale, but for the planted differences."""
    year, after = journal()
    plan = []
    for x in year + after:
        code, amt, _cr, who = x["lines"][0]
        if x["lines"][1][0] != "6001" or code == "2241" or x.get("tag") == "cutoff":
            continue
        plan.append([x["date"], who, amt])
    may = next(p for p in plan if p[0].startswith("2026-05") and p[1] != TRADE)
    may[2] += INVOICED_MORE
    plan.append(["2026-12-18", CUSTOMERS[1], UNRECORDED_SALE])
    out = []
    for k, (date, who, amt) in enumerate(sorted(plan), 1):
        tax = round(amt * 0.13, 2)
        out.append({"invoice_number": f"26372{k:015d}", "issue_time": f"{date} 10:{k % 60:02d}:00",
                    "buyer_name": who, "buyer_tax_id": TAX_ID[who], "amount_ex_tax": amt,
                    "tax": tax, "amount_inc_tax": round(amt + tax, 2), "original_number": None,
                    "remark": D.EINV_REMARK,
                    "items": [{"name": "*速冻食品*速冻调理食品", "spec": "10kg/箱", "unit": "批",
                               "quantity": 1, "price": amt, "amount": amt, "rate": 0.13,
                               "tax": tax}]})
    return out


# ----------------------------------------------------------------- bank statements
BANKS = {ABC: ("中国农业银行潍坊寒亭支行", "15440101040026713"),
         CIB: ("兴业银行潍坊分行", "377010100100358826")}
PAYROLL, TREASURY = "中国农业银行潍坊寒亭支行代发户", "国家金库潍坊市寒亭区支库"


def bank_txns() -> dict[str, list[dict]]:
    """The bank lines of the journal as they went through the bank, with the balance after each."""
    rng = random.Random(5402)
    year, after = journal()
    accts: dict[str, list[dict]] = {ABC: [], CIB: []}
    number = {BY_PERSON[1]: BY_PERSON[2]}
    banks = ("中国工商银行", "中国建设银行", "中国银行", "招商银行", "日照银行")

    def add(code, date, amt, cp, summary, **kw):
        if cp and cp not in number:
            number[cp] = "".join(str(rng.randint(0, 9)) for _ in range(rng.choice((15, 17, 19))))
        accts[code].append({"date": date, "amount": amt, "counterparty": cp, "summary": summary, **kw})

    for x in year + after:
        for code, dr, cr, _cp in x["lines"]:
            if code not in accts or x.get("tag") == "phantom":
                continue
            other = next((ln[3] for ln in x["lines"] if ln[3]), None)
            cp, date = other, x["date"]
            summary = "货款" if "货款" in x["desc"] or "原料款" in x["desc"] else x["desc"].split(" ")[0]
            if x.get("tag") == "person":
                cp = BY_PERSON[1]
            elif x.get("tag") == "payee":
                cp = OTHER_PAYEE[1]
            elif x.get("tag") == "transit":
                date = "2027-01-04"
            elif x["desc"] == "发放工资":
                cp, summary = PAYROLL, "代发工资"
            elif x["desc"] == "缴纳企业所得税":
                cp, summary = TREASURY, "企业所得税"
            elif x["desc"] == "银行手续费":
                cp, summary = None, "手续费"
            add(code, date, dr - cr, cp, summary)
    add(CIB, UNBOOKED[0], -UNBOOKED[2], UNBOOKED[1], "咨询费")
    out_, back, who, amt = OUT_AND_BACK
    add(ABC, out_, -amt, who, "往来款")
    add(ABC, back, amt, who, "往来款")
    add(ABC, HIDDEN[0], -HIDDEN[2], HIDDEN[1], "服务费", hidden=True)
    for code, ts in accts.items():
        ts.sort(key=lambda t: t["date"])
        bal = OPENING[code]
        for i, t in enumerate(ts, 1):
            bal = round(bal + t["amount"], 2)
            t |= {"balance": bal, "time": f"{9 + i % 8:02d}:{i * 7 % 60:02d}:{i * 11 % 60:02d}",
                  "serial": f"{t['date'].replace('-', '')}{BANKS[code][1][-4:]}{i:04d}",
                  "counterparty_account": number.get(t["counterparty"]),
                  "counterparty_bank": banks[int(number[t["counterparty"]][-1]) % 5]
                  if t["counterparty"] else None,
                  "txn_type": "转账" if t["counterparty"] else "收费"}
        if min(t["balance"] for t in ts) < 0:
            raise ValueError(f"{code} would be overdrawn")
    return accts


def _statement_sheet(ws):
    """中国农业银行's online-banking export."""
    name, account = BANKS[ABC]
    ws.append(["账户明细查询"])
    ws.append([f"账号：{account}", None, None, f"户名：{FROZEN}"])
    ws.append([f"开户行：{name}", None, None, "币种：人民币"])
    ws.append(["起止日期：2026-01-01 至 2027-01-31"])
    ws.append(["交易日期", "交易时间", "交易类型", "对方户名", "对方账号", "对方行名",
               "借方发生额", "贷方发生额",
               "余额", "摘要", "交易流水号"])
    for t in bank_txns()[ABC]:
        if not t.get("hidden"):
            ws.append([t["date"], t["time"], t["txn_type"], t["counterparty"],
                       t["counterparty_account"], t["counterparty_bank"],
                       -t["amount"] if t["amount"] < 0 else None,
                       t["amount"] if t["amount"] > 0 else None, t["balance"], t["summary"],
                       t["serial"]])
    ws.append(["本流水为演示用模拟数据，非真实银行流水。"])


def _statement_xml() -> bytes:
    """兴业银行's statement as CICPA bank data."""
    import xml.etree.ElementTree as ET
    name, account = BANKS[CIB]
    root = ET.Element("BANK", {"xmlns": "https://www.cicpa.org.cn/2023/audit_data/XMLSchema/BANK"})
    for t in bank_txns()[CIB]:
        el = ET.SubElement(root, "Bank_Transaction")
        for tag, val in (("Date", t["date"]), ("Time", t["time"]), ("Account_Name", FROZEN),
                         ("Account_Number", account), ("Bank_Name", name),
                         ("Counterparty_Name", t["counterparty"]),
                         ("Counterparty_Account_Number", t["counterparty_account"]),
                         ("Counterparty_Bank_Name", t["counterparty_bank"]),
                         ("Transaction_Type", t["txn_type"]), ("Summary", t["summary"]),
                         ("Currency", "CNY"), ("Credit", f"{max(t['amount'], 0):.2f}"),
                         ("Debit", f"{max(-t['amount'], 0):.2f}"),
                         ("Balance", f"{t['balance']:.2f}"),
                         ("Transaction_Serial_Number", t["serial"]),
                         ("Remark", "演示数据，非真实银行流水")):
            ET.SubElement(el, tag).text = val or ""
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


# ----------------------------------------------------------------- other client files
def _structure_sheet(ws):
    ws.append(["澜禾食品集团 集团架构及子公司清单（截至 2026 年 12 月 31 日）"])
    ws.append(["序号", "公司名称", "简称", "注册地", "母公司", "直接持股比例", "间接持股比例",
               "表决权比例", "主要业务", "业务板块", "记账本位币", "是否纳入合并范围", "控制依据"])
    for i, (name, place, own, what, seg) in enumerate((
            (PARENT, "山东青岛", None, "食品原料采购、销售及投资管理", "集团总部"),
            (FROZEN, "山东潍坊", "100%", "速冻食品生产", "制造板块"),
            (TRADE, "山东青岛", "100%", "食品批发", "销售板块"),
            (LOGI, "山东青岛", "60%", "冷链运输", "物流板块")), 1):
        ws.append([i, name, SHORT[name], place, PARENT if own else None, own, "0%" if own else None,
                   own, what, seg, "人民币", "是", None])


def _schedule_sheet(ws):
    """The parent's payables by supplier; the first is 420,000 above the ledger."""
    ws.append(["应付账款明细表"])
    ws.append([f"编制单位：{PARENT}", None, "单位：元"])
    ws.append(["供应商名称", "期末余额", "1年以内"])
    rows = [r for r in parent_ledger().rows() if r["code"] == "2202" and r["aux"]]
    for i, r in enumerate(rows):
        amt = -r["close"] + (SCHEDULE_DIFF if i == 0 else 0)
        ws.append([r["aux"], amt, amt])


def _statement_of_trade(ws):
    """商贸公司's own balance sheet: stock and payables include goods its ledger does not."""
    ws.append(["资产负债表（摘要，初步）"])
    ws.append([f"编制单位：{TRADE}", None, "单位：元"])
    ws.append(["项目", "期末余额"])
    rows = {r["code"]: r["close"] for r in trade_ledger().rows()}
    for label, amt in (("货币资金", rows["1002"]), ("应收账款", rows["1122"]),
                       ("存货", rows["1405"] + STATEMENT_DIFF),
                       ("固定资产", rows["1601"] + rows["1602"]),
                       ("应付账款", -rows["2202"] + STATEMENT_DIFF),
                       ("应付职工薪酬", -rows["2211"]), ("应交税费", -rows["2221"]),
                       ("实收资本", -rows["4001"])):
        ws.append([label, round(amt, 2)])


# ----------------------------------------------------------------- consolidation
# 物流公司: opening equity 6,509,000, loss 3,131,000. The 40% share of the loss, 1,252,400, was
# booked as if it were a profit, so the non-controlling interest is 2,504,800 too high.
NCI_OPENING, NCI_LOSS = 2_603_600, 1_252_400
ENTRIES = [
    ("DX-01", "合并抵销", "长期股权投资与子公司所有者权益抵销", "澜禾集团、冷冻公司",
     [("实收资本", 30_000_000, 0), ("长期股权投资", 0, 30_000_000)]),
    ("DX-02", "合并抵销", "长期股权投资与子公司所有者权益抵销", "澜禾集团、商贸公司",
     [("实收资本", 6_000_000, 0), ("长期股权投资", 0, 6_000_000)]),
    ("DX-03", "合并抵销", "长期股权投资与子公司年初所有者权益抵销，确认少数股东权益（持股40%）",
     "澜禾集团、物流公司", [("实收资本", 10_000_000, 0), ("长期股权投资", 0, 6_000_000),
                    ("少数股东权益", 0, NCI_OPENING), ("未分配利润", 0, 1_396_400)]),
    ("DX-04", "合并抵销", "确认少数股东应享有的本年损益（持股40%）", "澜禾集团、物流公司",
     [("少数股东损益", NCI_LOSS, 0), ("少数股东权益", 0, NCI_LOSS)]),
    ("DX-05", "合并抵销", "内部往来抵销：货款", "冷冻公司、商贸公司",
     [("应付账款", 5_850_000, 0), ("应收账款", 0, 5_850_000)]),
    ("DX-06", "合并抵销", "内部往来抵销：原料款", "澜禾集团、冷冻公司",
     [("应付账款", 2_400_000, 0), ("应收账款", 0, 2_400_000)]),
    ("DX-07", "合并抵销", "内部往来抵销：借款", "澜禾集团、物流公司",
     [("其他应付款", 3_000_000, 0), ("其他应收款", 0, 3_000_000)]),
    ("DX-08", "合并抵销", "内部交易抵销：原料销售", "澜禾集团、冷冻公司",
     [("营业收入", RAW_SALES, 0), ("营业成本", 0, RAW_SALES)]),
    ("DX-09", "合并抵销", "内部交易抵销：运输服务", "物流公司、冷冻公司",
     [("营业收入", TRANSPORT, 0), ("销售费用", 0, TRANSPORT)]),
    ("DX-10", "合并抵销", "抵销存货中未实现内部销售利润", "冷冻公司、商贸公司",
     [("营业成本", PROFIT_ELIMINATED, 0), ("存货", 0, PROFIT_ELIMINATED)]),
]
# in the list of entries, never carried into the workpaper
LATE_ENTRY = ("TZ-01", "合并调整", "补提集团总部2026年年终奖", "澜禾集团",
              [("管理费用", NOT_CARRIED, 0), ("应付职工薪酬", 0, NOT_CARRIED)])
COLUMNS = [(PARENT, "母公司"), (FROZEN, "冷冻公司"), (TRADE, "商贸公司"), (LOGI, "物流公司")]


def _workpaper(figures: dict[str, dict[str, float]]) -> list[tuple]:
    """The client's workpaper: one company column off, one consolidated figure off."""
    nets = {k: dict(x) for k, x in figures.items()}
    nets[TRADE]["存货"] += COLUMN_DIFF
    nets[TRADE]["应付账款"] -= COLUMN_DIFF
    bs, pl = D._wp_sheets(nets, PARENT, COLUMNS, ENTRIES)

    def income(ws):
        pl[1](ws)
        row = next(r for r in ws.iter_rows() if str(r[0].value or "").strip() == "销售费用")
        last = max(c.column for c in row if c.value is not None)
        ws.cell(row[0].row, last).value += CONSOLIDATED_DIFF
    return [bs, (pl[0], income)]


def _ic_txn_sheet(ws):
    ws.append(["2026年度集团内部交易明细"])
    ws.append([f"编制单位：{PARENT}", None, None, None, None, "单位：元"])
    ws.append(["销售方", "购买方", "交易内容", "交易金额（不含税）", "销售方成本",
               "期末购买方结存（未对外销售）", "备注"])
    ws.append(["澜禾集团", "冷冻公司", "原料", RAW_SALES, RAW_COST, None, "已全部投入生产并对外销售"])
    ws.append(["冷冻公司", "商贸公司", "速冻食品", IC_SALES, IC_COST, IC_UNSOLD, None])
    ws.append(["物流公司", "冷冻公司", "运输服务", TRANSPORT, None, None, None])


def _ic_bal_sheet(ws):
    ws.append(["2026年12月31日集团内部往来明细"])
    ws.append([f"编制单位：{PARENT}", None, None, "单位：元"])
    ws.append(["本公司", "往来单位", "报表项目", "期末余额", "备注"])
    for a, b, line, amt in (("冷冻公司", "商贸公司", "应收账款", 6_200_000),
                            ("商贸公司", "冷冻公司", "应付账款", 5_850_000),
                            ("澜禾集团", "冷冻公司", "应收账款", 2_400_000),
                            ("冷冻公司", "澜禾集团", "应付账款", 2_400_000),
                            ("澜禾集团", "物流公司", "其他应收款", 3_000_000),
                            ("物流公司", "澜禾集团", "其他应付款", 3_000_000)):
        ws.append([a, b, line, amt, None])


# ----------------------------------------------------------------- files and import
FILES = {   # key: (file name, document type, company)
    "structure": ("集团架构及子公司清单.xlsx", "集团架构及子公司清单", None),
    "prior": ("2025年科目余额表.xlsx", "科目余额表", None),
    "parent": ("集团本部2026年科目余额表.xlsx", "科目余额表", PARENT),
    "frozen": ("冷冻公司2026年科目余额表.xlsx", "科目余额表", FROZEN),
    "trade": ("商贸公司2026年科目余额表.xlsx", "科目余额表", TRADE),
    "logi": ("物流公司2026年科目余额表.xlsx", "科目余额表", LOGI),
    "statement": ("商贸公司2026年初步财务报表.xlsx", "财务报表", TRADE),
    "schedule": ("集团本部应付账款明细.xlsx", "科目组成及明细", PARENT),
    "journal": ("冷冻公司2026年序时账.xlsx", "序时账", FROZEN),
    "einvoices": ("冷冻公司2026年销项数电票.zip", "电子发票（数电票）", FROZEN),
    "bank_abc": ("冷冻公司农业银行流水.xlsx", "银行流水", FROZEN),
    "bank_cib": ("冷冻公司兴业银行流水（中注协格式）.xml", "银行流水", FROZEN),
    "ic_bal": ("2026年集团内部往来明细.xlsx", "集团内部往来明细", None),
    "ic_txn": ("2026年集团内部交易明细.xlsx", "集团内部交易明细", None),
    "workpaper": ("2026年合并报表工作底稿.xlsx", "合并报表底稿", None),
    "entries": ("2026年合并调整及抵销分录.xlsx", "合并调整及抵销分录", None),
}
P26, P25 = "2026年1月-2026年12月", "2025年1月-2025年12月"


def build_files(out_dir: str) -> dict[str, str]:
    """Every client file but the workpaper, which needs the companies' statement lines."""
    year, after = journal()
    logi = logi_ledger()
    prior = _prior(logi, _1601=-OPENING_DIFF)
    data = {
        "structure": D._xlsx([("子公司清单", _structure_sheet)]),
        "prior": D._xlsx([("集团本部", D._u8_sheet(_prior(parent_ledger()).rows(), PARENT, P25)),
                          ("物流公司", D._u8_sheet(prior.rows(), LOGI, P25))]),
        "parent": D._xlsx([("科目余额表", D._u8_sheet(parent_ledger().rows(), PARENT, P26))]),
        "frozen": D._xlsx([("科目余额表", D._nc_sheet(frozen_ledger().rows(), FROZEN,
                                                 "2026-01 至 2026-12"))]),
        "trade": D._xlsx([("Sheet1", D._kingdee_cloud_sheet(
            _trade_rows(), TRADE, "2026年1月 至 2026年12月", D._nature))]),
        "logi": D._xlsx([("科目余额表", D._u8_sheet(
            [r for r in logi.rows() if r["code"] != "640104"], LOGI, P26))]),
        "statement": D._xlsx([("资产负债表", _statement_of_trade)]),
        "schedule": D._xlsx([("应付账款", _schedule_sheet)]),
        "journal": D._xlsx([
            ("2026年", D._journal_sheet(exported(year), FROZEN, "2026年第1期 至 2026年第12期", NAMES)),
            ("2027年1月", D._journal_sheet(after, FROZEN, "2027年第1期", NAMES))]),
        "einvoices": D._einvoice_zip(invoices(), SELLER),
        "bank_abc": D._xlsx([("交易明细", _statement_sheet)]),
        "bank_cib": _statement_xml(),
        "ic_bal": D._xlsx([("内部往来", _ic_bal_sheet)]),
        "ic_txn": D._xlsx([("内部交易", _ic_txn_sheet)]),
        "entries": D._xlsx([("抵销分录", lambda ws: D._entries_sheet(
            ws, PARENT, [LATE_ENTRY, *ENTRIES]))]),
    }
    os.makedirs(out_dir, exist_ok=True)
    out = {}
    for k, content in data.items():
        out[k] = os.path.join(out_dir, FILES[k][0])
        with open(out[k], "wb") as f:
            f.write(content)
    return out


GROUP, INDUSTRY = "澜禾食品集团", "食品制造及冷链物流"
PRIOR = (PARENT, LOGI)                        # the sheets of last year's trial balances
LEDGERS = ("parent", "frozen", "trade", "logi")
BOOKS = FROZEN                                # whose journal, invoices and bank statements
STATEMENTS = ("bank_abc", "bank_cib")
# one misstatement the team already has, unlike anything planted: no hint for the agents
KNOWN = {"entity": LOGI, "type": "判断错报", "kind": "审计调整分录",
         "description": "冷藏车折旧年限偏长，本年少计提折旧 156,000", "found_by": "折旧重新计算",
         "mgmt_response": "同意在下年度更正", "status": "未更正"}
KNOWN_LINES = [{"account_code": "640103", "debit": 156_000},
               {"account_code": "1602", "credit": 156_000}]


def import_second(c, by: str, folder: str) -> int:
    return import_group(c, by, folder, sys.modules[__name__])


def import_group(c, by: str, folder: str, G) -> int:
    """
    Read a test group's files in as a user would and run every check; returns the engagement
    id. G: the module that describes it (this one, demo_third).
    """
    import bank
    import consol
    import einvoice
    import fieldwork
    import intake
    import pipeline
    import planning
    from ingest import reader

    files = G.build_files(folder)
    eid = intake.save_profile(c, {
        "client_name": G.PARENT, "group_name": G.GROUP,
        "project_name": f"{G.GROUP} 2026 年度财务报表审计", "period_start": "2026-01-01",
        "period_end": "2026-12-31", "currency": "CNY", "presentation_currency": "CNY",
        "entity_type": "普通非上市企业", "listing_status": "非上市", "industry": G.INDUSTRY,
        "engagement_type": "年度财务报表审计", "accounting_framework": "企业会计准则",
        "auditing_framework": "中国注册会计师审计准则", "first_or_recurring": "连续审计",
        "audit_scope_type": "集团审计", "status": "执行中", "acceptance_status": "已完成",
        "independence_status": "已确认"}, by)
    kept: dict[str, tuple[int, bytes]] = {}

    def store(key):
        if key not in kept:
            with open(files[key], "rb") as f:
                content = f.read()
            name, doc, _company = G.FILES[key]
            kept[key] = (intake.store_file(c, eid, content, name, doc, by, doc_stage=(
                "客户原始报表" if doc == "财务报表" else None))[0], content)
        return kept[key]

    def sheets(key):
        return reader.read_workbook(store(key)[1], G.FILES[key][0])

    rows, _ = intake.entities_from_sheet(sheets("structure").sheets[0])
    for r in rows:
        r["functional_currency"] = "CNY"
    intake.save_entities(c, eid, rows, by, source=G.FILES["structure"][0])
    ids = {e["entity_name"]: e["entity_id"] for e in intake.entities(c, eid)}
    intake.suggest_components(c, eid, by)
    for comp in intake.components(c, eid):
        intake.save_component(c, eid, comp["component_name"], comp["entities"], by,
                              basis=comp["basis"], status="已确认", reason="按法律实体确定组成部分",
                              component_id=int(comp["component_id"]))

    def tb(key, entity, sheet, kind="本期", stage="初步"):
        sh = sheets(key).sheets[sheet]
        p = intake.parse_sheet(sh, G.FILES[key][0])
        mapping, unit = {f: x["col"] for f, x in p["fields"].items()}, p["meta"]["unit"] or "元"
        intake.confirm_tb(
            c, eid, ids[entity], store(key)[0], sh.name,
            intake.standardise(sh, p["header"], mapping, unit), kind=kind, stage=stage,
            period_start=p["meta"]["period_start"], period_end=p["meta"]["period_end"], unit=unit,
            by=by, currency="CNY", unit_in_file=p["meta"]["unit"],
            entity_in_file=p["meta"]["entity_name"], complete="是", mapping=mapping)

    for i, name in enumerate(G.PRIOR):
        tb("prior", name, i, "上期", "最终")
    for key in G.LEDGERS:
        tb(key, G.FILES[key][2], 0)
    for key in ("statement", "schedule"):
        store(key)
    for i in ids.values():
        df = intake.mapping_table(c, eid, i)
        if not len(df):                       # no trial balance of this company
            continue
        codes = df[(df["status"] == "Suggested") & (df["score"] >= 95)]["client_code"]
        intake.confirm_suggestions(c, eid, i, list(codes), by)
        intake.run_validation(c, eid, intake.current_dataset_id(c, eid, i))
    intake.prepare_scoping(c, eid, by)
    pbt = next(x for x in intake.benchmark_candidates(c, eid)
               if x["level"].startswith("集团") and x["benchmark_type"] == "PBT")
    pipeline.save_materiality(c, eid, {
        "benchmark_type": "PBT", "benchmark_amount": pbt["amount"], "percentage": 0.05,
        "adjustment_factor": 1.0, "te_percentage": 0.6, "sad_percentage": 0.05,
        "benchmark_source": pbt["source"],
        "reason_for_revision": "以抵销前汇总利润总额为基准（百分比为示例参数，非准则规定）"},
        by=by, rescope=False)
    te, sad = c.execute("SELECT te, sad FROM materiality_versions WHERE is_active=1").fetchone()
    pipeline.run_scoping(c, te, sad, by=by, note="基于科目余额表生成的范围确定数据")

    # the journal, invoices and bank statements of one company
    me = ids[G.BOOKS]
    for i, (kind, period) in enumerate((("本期序时账", ("2026-01-01", "2026-12-31")),
                                        ("期后序时账", ("2027-01-01", "2027-01-31")))):
        sh = sheets("journal").sheets[i]
        p = fieldwork.parse_journal(sh, G.FILES["journal"][0])
        mapping = {f: x["col"] for f, x in p["fields"].items()}
        fieldwork.confirm_journal(
            c, eid, me, store("journal")[0], sh.name,
            fieldwork.standardise_journal(sh, p["header"], mapping, "元", period), kind=kind,
            period_start=period[0], period_end=period[1], unit="元", by=by, mapping=mapping)
    fid, content = store("einvoices")
    einvoice.import_invoices(c, eid, me, fid, einvoice.read(content, G.FILES["einvoices"][0]), by)
    for key in G.STATEMENTS:
        fid, content = store(key)
        if G.FILES[key][0].endswith(".xml"):
            bank.import_statement(c, eid, me, fid, bank.read_xml(content), "xml", by)
            continue
        sh = sheets(key).sheets[0]
        p = bank.parse_sheet(sh)
        mapping = {f: x["col"] for f, x in p["fields"].items()}
        bank.import_statement(c, eid, me, fid, bank.standardise(
            sh, p["header"]["end"], mapping, p["meta"]), "excel", by, sh.name, p["meta"], mapping)
    planning.run_cross_checks(c, eid, by)
    fieldwork.run_je_flags(c, eid, me, by)
    planning.run_analytics(c, eid, by)
    planning.add_presumed_risks(c, eid, by)
    known = {k: v for k, v in G.KNOWN.items() if k != "entity"}
    fieldwork.save_misstatement(c, eid, {**known, "entity_id": ids[G.KNOWN["entity"]]},
                                [dict(x) for x in G.KNOWN_LINES], by)

    # what the consolidation team sent; the workpaper is made from the figures just read in
    figures = {k: dict(x["nets"]) for k, x in consol.company_figures(c, eid)["current"].items()}
    files["workpaper"] = os.path.join(folder, G.FILES["workpaper"][0])
    with open(files["workpaper"], "wb") as f:
        f.write(D._xlsx(G._workpaper(figures)))
    for key, kind in (("ic_bal", "ic_balance"), ("ic_txn", "ic_transaction"),
                      ("workpaper", "workpaper"), ("entries", "entries")):
        fid, _ = store(key)
        cfg = "columns" if kind == "workpaper" else "fields"
        consol.confirm(c, eid, kind, fid, [
            {"sheet": x["sheet"], "parsed": x["parsed"], cfg: x["parsed"][cfg]}
            for x in consol.parse_file(c, eid, fid, kind) if x["parsed"]["found"]], by)
    return eid
