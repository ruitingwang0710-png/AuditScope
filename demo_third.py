"""
demo_third.py - 屿川信息技术集团, a third simulated group, for testing the agents only (V5.6)
===========================================================================================
The second group (demo_second.py) was the test paper of V5.4. V5.5 repaired what it showed, so
it is no longer unseen, and this group takes its place, under the same rules:

  * the mistakes and the key (engines/agent_score.THIRD) were written before any agent was run
    on it, and before the repairs of V5.6 were begun;
  * V5.5 was then run on it once, unchanged; the repairs were worked out on the first two
    groups and finished before that result was known; the new version was run once, at the end;
  * nothing in the agents may be changed because of what they miss here.

Software and IT services instead of machines or food, with another company structure:

  屿川信息技术集团有限公司（母公司）  sells servers to 软件公司 and outside, lends to 终端公司
  屿川软件有限公司（100%）            software projects; journal, e-invoices, two bank accounts
  屿川智能终端有限公司（70%）         makes terminals, for 软件公司 and outside
  屿川运维服务有限公司（100%）        maintenance, losing money, negative equity
  屿川数据科技（合肥）有限公司（100%） founded in October; nothing was received for it

35 mistakes. 24 are of kinds that one of the first two groups has, with other facts. 11 are of
kinds neither has: opening balances that do not balance, a voucher of next January booked in
December, an account the trial balance does not have, a subsidiary left out, two bank lines
under one serial number, a statement that ends in November, a payment booked with two digits
swapped, revenue taken back without a red-letter invoice, an old payable written off against
expenses, an investment not eliminated, an elimination entry that does not balance.

Built in a temporary folder when a test paper needs it; no file is shipped and nothing is
written to a workspace. All names, codes and amounts are invented.
"""
from __future__ import annotations

import os
import random
import sys

import demo_cn as D
from demo_cn import Ledger, _split_amount
from demo_second import P25, P26, _day, _number, import_group

PARENT = "屿川信息技术集团有限公司"
SOFT = "屿川软件有限公司"
DEVICE = "屿川智能终端有限公司"
OPS = "屿川运维服务有限公司"
NEWCO = "屿川数据科技（合肥）有限公司"
SHORT = {PARENT: "屿川集团", SOFT: "软件公司", DEVICE: "终端公司", OPS: "运维公司", NEWCO: "数据公司"}
GROUP, INDUSTRY = "屿川信息技术集团", "软件和信息技术服务业"

CUSTOMERS = ["安庆岚渡港务信息有限公司", "芜湖珩越汽车零部件有限公司", "南京澍衡信息系统有限公司",
             "郑州岑屿医疗管理有限公司", "武汉沅泊水务有限公司"]
SUPPLIERS = ["合肥沄港网络有限公司", "杭州沄麓云计算有限公司", "上海砚序电子有限公司"]
STAFFING, OUTSOURCED = "合肥栩辰人力资源有限公司", "合肥岑岳软件外包有限公司"
ICBC, CMB = "1002.01", "1002.02"                    # 工商银行, 招商银行

# ----------------------------------------------------------------- planted in 软件公司's books
CUTOFF = 2_350_000                 # sale of 29 Dec, turned back on 8 Jan
BARTER = 760_000                   # revenue against equipment taken over from a customer
CAPITALISED = 860_000              # research wages moved to development costs at the year end
SAME_PERSON = 520_000              # prepared and approved by one person, no attachment
SPLIT = 45_800                     # paid five times in four days, 100 more each time
TWICE = 118_900                    # one cost entered twice
UNAPPROVED = 1_800_000             # paid on a Sunday, nobody approved it
WRITTEN_OFF = 430_000              # an old payable taken off the expenses
NEXT_YEAR = 128_600                # rent of January 2027, booked in December
NO_ACCOUNT = 360_000               # account 1801 is not in the trial balance
TAKEN_BACK = 268_000               # revenue reduced, no red-letter invoice
SWAPPED = (86_400, 68_400)         # paid, and what the books say
TO_PERSON = (246_000, "许文涛", "6212261302018877345")
IN_AND_OUT = ("2026-06-08", "上海璟沚商业保理有限公司", "2026-06-11", "杭州沚途贸易有限公司", 1_900_000)
UNBOOKED = ("2026-09-17", CUSTOMERS[2], 372_000)      # a settlement
SAME_SERIAL = 483_700              # a receipt under the serial number of another
UNRECORDED_SALE = 295_000          # invoiced on 20 Nov, no revenue
IN_TRANSIT = 214_300               # paid on 31 Dec, through the bank on 5 Jan: ordinary
# ----------------------------------------------------------------- and elsewhere
IC_DIFF = 260_000                  # 终端公司 14,800,000 sold, 软件公司 14,540,000 bought
SCHEDULE_DIFF, STATEMENT_DIFF = 310_000, 760_000
OPENING_SLIP, OPENING_DIFF = 45_000, 220_000
IC_SALES, IC_COST, IC_UNSOLD = 14_800_000, 11_100_000, 3_200_000     # margin 25%: 800,000
SERVERS, SERVER_COST, SERVICE = 9_600_000, 8_640_000, 3_600_000
LOAN, NEW_INVESTMENT = 4_000_000, 5_000_000
COLUMN_DIFF, SUM_DIFF, ENTRY_DIFF = 190_000, 540_000, 70_000


# ----------------------------------------------------------------- 软件公司: journal, then TB
NAMES = {"1002": "银行存款", ICBC: "中国工商银行", CMB: "招商银行", "1122": "应收账款",
         "1122.01": "应收客户款", "1123": "预付账款", "1405": "库存商品", "1601": "固定资产",
         "1602": "累计折旧", "1701": "无形资产", "1702": "累计摊销", "1801": "长期待摊费用",
         "2202": "应付账款", "2202.01": "应付供应商款", "2202.02": PARENT, "2202.03": DEVICE,
         "2202.04": OPS, "2205": "合同负债", "2211": "应付职工薪酬", "2221": "应交税费",
         "2241": "其他应付款", "4001": "实收资本", "4104": "利润分配", "5301": "研发支出",
         "6001": "主营业务收入", "6401": "主营业务成本", "6601": "销售费用", "6602": "管理费用",
         "6603": "财务费用", "6604": "研发费用", "6801": "所得税费用"}
OPENING = {ICBC: 12_486_300, CMB: 3_215_800, "1122.01": 14_260_500, "1123": 320_000,
           "1405": 4_380_000, "1601": 6_420_000, "1602": -2_310_000, "1701": 3_800_000,
           "1702": -1_140_000, "2202.01": -4_126_700, "2202.02": -1_300_000,
           "2202.03": -2_900_000, "2202.04": -600_000, "2205": -3_480_000, "2211": -3_260_000,
           "2221": -1_120_000, "2241": -1_640_000, "4001": -20_000_000, "5301": 1_250_000}


def journal() -> tuple[list[dict], list[dict]]:
    """Every voucher of 2026 as booked, and those of January 2027."""
    rng = random.Random(5600)
    vs: list[dict] = []

    def v(date, desc, dr, cr, amt, who=None, preparer="沈佳", reviewer="何立群", attach=1,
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

    # sales
    for i, a in enumerate(_split_amount(64_384_700 - CUTOFF, 35, rng)):
        who = CUSTOMERS[(i * 3 + i // 5) % 5]
        v(d(i // 3 + 1, (6, 15, 24)[i % 3]), f"确认软件项目收入 {who}", "1122.01", "6001", a, who,
          attach=2)
    v("2026-12-29", f"确认软件项目收入 {CUSTOMERS[1]}", "1122.01", "6001", CUTOFF, CUSTOMERS[1],
      tag="cutoff")
    for m, a in zip((3, 6, 9, 12), _split_amount(5_200_000, 4, rng)):
        v(d(m, 27), f"确认年度维护服务收入 {CUSTOMERS[0]}", "2205", "6001", a, CUSTOMERS[0], attach=2)
    v("2026-08-27", f"以设备抵付软件款 {CUSTOMERS[3]}", "1601", "6001", BARTER, CUSTOMERS[3],
      tag="barter")
    v("2026-10-30", f"冲减项目收入 {CUSTOMERS[4]}", "6001", "1122.01", TAKEN_BACK, CUSTOMERS[4])
    # collections: one customer pays to 招商银行, and another did in December
    rest = 61_920_400 - SAME_SERIAL
    for i, a in enumerate(_split_amount(rest, 24, rng)):
        who = CUSTOMERS[i % 5]
        code = CMB if i % 5 == 4 or i == 22 else ICBC
        v(d(i // 2 + 1, 10 if i % 2 == 0 else 23), f"收到项目款 {who}", code, "1122.01", a, who)
    v("2026-08-20", f"收到项目款 {CUSTOMERS[4]}", CMB, "1122.01", SAME_SERIAL, CUSTOMERS[4],
      tag="serial")
    for m, a in zip((1, 7), _split_amount(4_900_000, 2, rng)):
        v(d(m, 13), f"收到年度维护款 {CUSTOMERS[0]}", ICBC, "2205", a, CUSTOMERS[0])
    # purchases
    for i, a in enumerate(_split_amount(6_243_500, 12, rng)):
        v(d(i + 1, 8), f"采购网络设备 {SUPPLIERS[2]}", "1405", "2202.01", a, SUPPLIERS[2])
    monthly(3_864_200, 19, f"计提云资源及托管费 {SUPPLIERS[1]}", "6401", "2202.01", SUPPLIERS[1])
    for _ in range(2):
        v("2026-05-20", f"计提云存储扩容费 {SUPPLIERS[1]}", "6401", "2202.01", TWICE, SUPPLIERS[1])
    monthly(2_460_000, 21, f"计提外包开发费 {OUTSOURCED}", "6401", "2202.01", OUTSOURCED)
    monthly(SERVERS, 5, "向集团采购服务器", "1405", "2202.02", PARENT, attach=2)
    monthly(IC_SALES - IC_DIFF, 14, "向终端公司采购终端", "1405", "2202.03", DEVICE, attach=2)
    monthly(SERVICE, 26, "计提运维公司服务费", "6401", "2202.04", OPS)
    # payments
    monthly(8_750_000, 25, "支付集团服务器款", "2202.02", ICBC, PARENT)
    monthly(13_290_000, 18, "支付终端公司货款", "2202.03", ICBC, DEVICE)
    monthly(3_500_000, 28, "支付运维公司服务费", "2202.04", ICBC, OPS)
    for i, a in enumerate(_split_amount(5_862_000, 12, rng)):
        v(d(i + 1, 12), f"支付设备款 {SUPPLIERS[2]}", "2202.01", CMB, a, SUPPLIERS[2])
    monthly(3_798_600, 24, f"支付云资源及托管费 {SUPPLIERS[1]}", "2202.01", ICBC, SUPPLIERS[1])
    monthly(2_410_000 - TO_PERSON[0], 27, f"支付外包开发费 {OUTSOURCED}", "2202.01", ICBC, OUTSOURCED)
    v("2026-04-16", f"支付外包开发费 {OUTSOURCED}", "2202.01", ICBC, TO_PERSON[0], OUTSOURCED,
      tag="person")
    v("2026-08-12", f"支付机柜租用费 {SUPPLIERS[0]}", "6401", ICBC, SWAPPED[1], SUPPLIERS[0],
      tag="swapped")
    for i, day in enumerate((9, 10, 11, 11, 12)):
        v(d(3, day), f"支付技术服务费 {STAFFING}", "6401", ICBC, SPLIT + 100 * i, STAFFING)
    v("2026-12-31", f"支付云资源及托管费 {SUPPLIERS[1]}", "2202.01", ICBC, IN_TRANSIT, SUPPLIERS[1],
      tag="transit")
    v("2026-07-12", "预付办公楼购置意向金 合肥沚岳置业有限公司", "1123", ICBC, UNAPPROVED,
      "合肥沚岳置业有限公司", reviewer=None, exact=True)
    v("2026-04-22", "支付办公区装修款 合肥筑沚装饰工程有限公司", "1801", ICBC, NO_ACCOUNT,
      "合肥筑沚装饰工程有限公司")
    # cost and expenses
    monthly(29_600_000, 28, "结转项目设备成本", "6401", "1405", attach=0)
    monthly(6_480_000, 20, "计提实施人员工资", "6401", "2211")
    monthly(5_920_000, 20, "计提研发人员工资", "6604", "2211")
    monthly(2_160_000, 20, "计提开发阶段人员工资", "5301", "2211")
    monthly(2_380_000, 20, "计提销售人员工资", "6601", "2211")
    monthly(2_050_000, 20, "计提管理人员工资", "6602", "2211")
    monthly(18_640_000, 10, "发放工资", "2211", ICBC)
    v("2026-12-28", "调整：7至11月研发人员工资转入开发支出", "5301", "6604", CAPITALISED)
    v("2026-12-30", "冲销长期挂账的其他应付款", "2241", "6602", WRITTEN_OFF, "合肥沅途商贸有限公司",
      attach=0)
    v("2026-10-15", "支付委托开发费", "6604", ICBC, SAME_PERSON, "蚌埠岑源信息咨询有限公司",
      preparer="丁晓峰", reviewer="丁晓峰", attach=0)
    monthly(1_430_000, 7, "支付办公场地租金", "6602", ICBC, "合肥沚岳置业有限公司")
    monthly(1_268_000, 22, "支付差旅费", "6601", ICBC, "安徽沄程商旅服务有限公司")
    monthly(720_000, 25, "计提折旧", "6602", "1602", attach=0)
    monthly(480_000, 25, "计提摊销", "6604", "1702", attach=0)
    monthly(64_800, 26, "银行手续费", "6603", ICBC)
    v("2027-01-04", "计提2027年1月办公场地租金", "6601", "2241", NEXT_YEAR, "合肥沚岳置业有限公司",
      period="2026-12")
    for m, a in zip((3, 6, 9, 12), _split_amount(1_468_000, 4, rng)):
        v(d(m, 24), "计提企业所得税", "6801", "2221", a, attach=0)
    for m, a in zip((1, 4, 7, 10), _split_amount(1_620_000, 4, rng)):
        v(d(m, 15), "缴纳企业所得税", "2221", ICBC, a)
    year = _number(vs)

    vs = []
    v("2027-01-08", f"冲回12月项目收入 {CUSTOMERS[1]}", "6001", "1122.01", CUTOFF, CUSTOMERS[1])
    v("2027-01-14", f"确认软件项目收入 {CUSTOMERS[0]}", "1122.01", "6001", 1_084_200, CUSTOMERS[0])
    v("2027-01-19", f"收到项目款 {CUSTOMERS[2]}", ICBC, "1122.01", 812_000, CUSTOMERS[2])
    return year, _number(vs)


def soft_ledger() -> Ledger:
    """The trial balance: 软件公司 shows what its journal has under 1801 as a fixed asset."""
    names = {k: x for k, x in NAMES.items() if k != "1801"}
    L = Ledger(names, OPENING, balance_to="4104")
    for x in journal()[0]:
        for code, dr, cr, _cp in x["lines"]:
            code = "1601" if code == "1801" else code
            L.dr[code] += dr
            L.cr[code] += cr
    return L


# ----------------------------------------------------------------- the other companies
def parent_ledger() -> Ledger:
    a, b = "深圳珂锐服务器有限公司", "北京沅算科技有限公司"
    c1, c2 = "安庆垣民信息服务有限公司", "九江汐港物流有限公司"
    names = {
        "1001": "库存现金", "1002": "银行存款", "100201": "中国银行合肥分行", "100202": "徽商银行",
        "1122": "应收账款", f"1122|{SOFT}": "应收账款", f"1122|{c1}": "应收账款",
        f"1122|{c2}": "应收账款", "1221": "其他应收款", f"1221|{DEVICE}": "其他应收款",
        "1221|投标保证金": "其他应收款", "1405": "库存商品", "1511": "长期股权投资", "151101": SOFT,
        "151102": DEVICE, "151103": OPS, "151104": NEWCO, "1601": "固定资产", "1602": "累计折旧",
        "2001": "短期借款", "2202": "应付账款", f"2202|{a}": "应付账款", f"2202|{b}": "应付账款",
        "2211": "应付职工薪酬", "2221": "应交税费", "2241": "其他应付款", "4001": "实收资本",
        "4101": "盈余公积", "4104": "利润分配", "410401": "未分配利润", "6001": "主营业务收入",
        "6401": "主营业务成本", "6601": "销售费用", "6602": "管理费用", "660201": "职工薪酬",
        "660202": "折旧费", "660203": "办公及差旅费", "6603": "财务费用", "6801": "所得税费用"}
    L = Ledger(names, {
        "1001": 12_400, "100201": 9_860_000, "100202": 6_230_000, f"1122|{SOFT}": 1_300_000,
        f"1122|{c1}": 1_720_000, f"1122|{c2}": 1_145_000, "1221|投标保证金": 160_000,
        "1405": 1_930_000, "151101": 20_000_000, "151102": 7_000_000, "151103": 3_000_000,
        "1601": 5_280_000, "1602": -1_760_000, "2001": -5_000_000, f"2202|{a}": -1_860_000,
        f"2202|{b}": -1_240_000, "2211": -428_000, "2221": -196_000, "2241": -350_000,
        "4001": -40_000_000, "4101": -640_000}, balance_to="410401")
    L.post([(f"1122|{SOFT}", "6001", SERVERS), ("100201", f"1122|{SOFT}", 8_750_000),
            (f"1122|{c1}", "6001", 6_900_000), ("100201", f"1122|{c1}", 6_640_000),
            (f"1122|{c2}", "6001", 5_500_000), ("100202", f"1122|{c2}", 5_310_000),
            ("1405", f"2202|{a}", 11_600_000), ("1405", f"2202|{b}", 8_150_000),
            ("6401", "1405", 19_570_000), (f"2202|{a}", "100201", 11_340_000),
            (f"2202|{b}", "100201", 7_980_000), ("6601", "100201", 310_000),
            ("660201", "2211", 1_120_000), ("660202", "1602", 290_000),
            ("660203", "100202", 260_000), ("6603", "100201", 218_000),
            ("2211", "100201", 1_084_000), (f"1221|{DEVICE}", "100202", LOAN),
            ("151104", "100202", NEW_INVESTMENT), ("6801", "2221", 58_000),
            ("2221", "100201", 92_000)])
    return L


DEVICE_NAMES = {"1002": "银行存款", "1122": "应收账款", "112201": SOFT, "112202": "外部客户",
                "1403": "原材料", "1405": "库存商品", "1601": "固定资产", "1602": "累计折旧",
                "2202": "应付账款", "2205": "合同负债", "2211": "应付职工薪酬", "2221": "应交税费",
                "2241": "其他应付款", "224101": PARENT, "224102": "其他单位", "4001": "实收资本",
                "4104": "利润分配", "6001": "主营业务收入", "6401": "主营业务成本",
                "6601": "销售费用", "6602": "管理费用", "6801": "所得税费用"}
DEVICE_OPENING = {"1002": 2_460_000, "112201": 2_900_000, "112202": 4_380_000, "1403": 1_720_000,
                  "1405": 2_050_000, "1601": 9_850_000, "1602": -3_140_000, "2202": -3_260_000,
                  "2205": -980_000, "2211": -640_000, "2221": -310_000, "224102": -270_000,
                  "4001": -10_000_000}


def device_ledger() -> Ledger:
    L = Ledger(DEVICE_NAMES, DEVICE_OPENING, balance_to="4104")
    L.post([("112201", "6001", IC_SALES), ("1002", "112201", 13_290_000),
            ("112202", "6001", 21_460_000), ("1002", "112202", 18_930_000),
            ("1403", "2202", 19_820_000), ("2202", "1002", 19_260_000),
            ("1405", "1403", 19_340_000), ("1405", "2211", 5_610_000), ("1405", "1602", 890_000),
            ("6401", "1405", 25_720_000), ("6601", "1002", 2_640_000), ("6602", "2211", 1_830_000),
            ("6602", "1002", 1_390_000), ("6602", "1602", 160_000), ("2211", "1002", 7_390_000),
            ("1002", "224101", LOAN), ("1601", "1002", 3_260_000), ("6801", "2221", 1_133_000),
            ("2221", "1002", 1_064_000)])
    return L


def device_prior() -> Ledger:
    """
    2025: closing = opening 2026, but for the audit adjustment of last year that 终端公司 never
    booked (220,000 of receivables). Its revenue, 22,400,000 at a margin of 20%, makes 2026's
    look unusual.
    """
    L = Ledger(DEVICE_NAMES, {})
    L.post([("112201", "6001", 9_100_000), ("112202", "6001", 13_300_000),
            ("1002", "112201", 8_700_000), ("1002", "112202", 12_800_000),
            ("1405", "2202", 17_500_000), ("2202", "1002", 17_200_000),
            ("6401", "1405", 17_920_000), ("6601", "1002", 1_780_000), ("6602", "1002", 1_920_000),
            ("6801", "2221", 195_000)])
    L.close_pl("4104")
    end = dict(device_ledger().open)
    end["112202"] -= OPENING_DIFF
    end["4104"] += OPENING_DIFF
    for k in set(end) | set(L.dr) | set(L.cr):
        if not k.startswith("6"):
            L.open[k] = round(end.get(k, 0) - L.dr[k] + L.cr[k], 2)
    return L


OPS_NAMES = {"1002": "银行存款", "1122": "应收账款", "112201": SOFT, "112202": "外部客户",
             "1601": "固定资产", "1602": "累计折旧", "2001": "短期借款", "2202": "应付账款",
             "2211": "应付职工薪酬", "2241": "其他应付款", "4001": "实收资本", "4104": "利润分配",
             "6001": "主营业务收入", "6401": "主营业务成本", "6602": "管理费用", "6603": "财务费用"}
OPS_OPENING = {"1002": 1_190_000, "112201": 600_000, "112202": 1_480_000, "1601": 1_160_000,
               "1602": -430_000, "2001": -1_500_000, "2202": -620_000, "2211": -540_000,
               "2241": -780_000, "4001": -3_000_000}


def ops_ledger() -> Ledger:
    L = Ledger(OPS_NAMES, OPS_OPENING, balance_to="4104")
    L.post([("112201", "6001", SERVICE), ("1002", "112201", 3_500_000),
            ("112202", "6001", 6_840_000), ("1002", "112202", 6_690_000),
            ("6401", "2211", 7_260_000), ("6401", "2202", 2_180_000), ("2202", "1002", 1_960_000),
            ("6602", "2211", 1_640_000), ("6602", "1002", 870_000), ("6602", "1602", 210_000),
            ("6603", "1002", 74_000), ("2211", "1002", 8_610_000), ("1002", "2241", 1_300_000)])
    return L


def _ops_rows() -> list[dict]:
    """The opening of the payables mistyped: the opening balances no longer balance."""
    rows = ops_ledger().rows()
    next(r for r in rows if r["code"] == "2202")["open"] += OPENING_SLIP
    return rows


# ----------------------------------------------------------------- e-invoices
SELLER = ("91340100MA8Q2L6V3T", SOFT)
TAX_ID = dict(zip(CUSTOMERS, ("91340200MA8N4C7K2P", "91340207MA2T9X5D6R", "91320100MA1W6H3J8B",
                              "91410100MA9F5T2Y7M", "91420100MA4L8R1Q9E")))


def invoices() -> list[dict]:
    """Output invoices: one for each sale (one sale in two), but for the planted differences."""
    year, after = journal()
    plan = []
    for x in year + after:
        _code, _dr, amt, who = x["lines"][1]
        if x["lines"][1][0] == "6001" and x.get("tag") not in ("cutoff", "barter"):
            plan.append((x["date"], who, amt))
    date, who, amt = plan.pop(16)                               # ordinary: invoiced in two parts
    plan += [(date, who, amt // 2), (date, who, amt - amt // 2)]
    plan.append(("2026-11-20", CUSTOMERS[4], UNRECORDED_SALE))
    out = []
    for k, (date, who, amt) in enumerate(sorted(plan), 1):
        tax = round(amt * 0.06, 2)
        out.append({"invoice_number": f"26342{k:015d}", "issue_time": f"{date} 14:{k % 60:02d}:00",
                    "buyer_name": who, "buyer_tax_id": TAX_ID[who], "amount_ex_tax": amt,
                    "tax": tax, "amount_inc_tax": round(amt + tax, 2), "original_number": None,
                    "remark": D.EINV_REMARK,
                    "items": [{"name": "*信息技术服务*软件开发服务", "spec": None, "unit": "项",
                               "quantity": 1, "price": amt, "amount": amt, "rate": 0.06,
                               "tax": tax}]})
    return out


# ----------------------------------------------------------------- bank statements
BANKS = {ICBC: ("中国工商银行合肥高新支行", "1302010519200046873"),
         CMB: ("招商银行合肥分行", "551903882710601")}
PAYROLL, TREASURY = "中国工商银行合肥高新支行代发工资户", "国家金库合肥市高新区支库"
LAST_CMB = "2026-11-30"            # nothing of December is on 招商银行's statement


def bank_txns() -> dict[str, list[dict]]:
    """The bank lines of the journal as they went through the bank, with the balance after each."""
    rng = random.Random(5602)
    year, after = journal()
    accts: dict[str, list[dict]] = {ICBC: [], CMB: []}
    number = {TO_PERSON[1]: TO_PERSON[2]}
    banks = ("中国农业银行", "中国建设银行", "中国银行", "徽商银行", "浦发银行")

    def add(code, date, amt, cp, summary, **kw):
        if cp and cp not in number:
            number[cp] = "".join(str(rng.randint(0, 9)) for _ in range(rng.choice((15, 17, 19))))
        accts[code].append({"date": date, "amount": amt, "counterparty": cp, "summary": summary, **kw})

    for x in year + after:
        for code, dr, cr, _cp in x["lines"]:
            if code not in accts:
                continue
            cp, date, amt = next((ln[3] for ln in x["lines"] if ln[3]), None), x["date"], dr - cr
            summary = x["desc"].split(" ")[0]
            if x.get("tag") == "person":
                cp = TO_PERSON[1]
            elif x.get("tag") == "swapped":
                amt = -SWAPPED[0]
            elif x.get("tag") == "transit":
                date = "2027-01-05"
            elif x["desc"] == "发放工资":
                cp, summary = PAYROLL, "代发工资"
            elif x["desc"] == "缴纳企业所得税":
                cp, summary = TREASURY, "企业所得税"
            elif x["desc"] == "银行手续费":
                cp, summary = None, "手续费"
            add(code, date, amt, cp, summary, tag=x.get("tag"))
    first, lender, then, buyer, amt = IN_AND_OUT
    add(ICBC, first, amt, lender, "往来款")
    add(ICBC, then, -amt, buyer, "往来款")
    add(ICBC, UNBOOKED[0], -UNBOOKED[2], UNBOOKED[1], "诉讼和解款")
    for code, ts in accts.items():
        ts.sort(key=lambda t: t["date"])
        bal = OPENING[code]
        for i, t in enumerate(ts, 1):
            bal = round(bal + t["amount"], 2)
            t |= {"balance": bal, "time": f"{8 + i % 9:02d}:{i * 11 % 60:02d}:{i * 7 % 60:02d}",
                  "serial": f"{BANKS[code][1][-4:]}{t['date'].replace('-', '')}{i:05d}",
                  "counterparty_account": number.get(t["counterparty"]),
                  "counterparty_bank": banks[int(number[t["counterparty"]][-1]) % 5]
                  if t["counterparty"] else None,
                  "txn_type": "转账" if t["counterparty"] else "收费"}
            if t.get("tag") == "serial":
                t["serial"] = ts[i - 2]["serial"]
        if min(t["balance"] for t in ts) < 0:
            raise ValueError(f"{code} would be overdrawn")
    accts[CMB] = [t for t in accts[CMB] if t["date"] <= LAST_CMB]
    return accts


def _icbc_sheet(ws):
    """中国工商银行's export: newest first, received and paid in two columns."""
    name, account = BANKS[ICBC]
    ws.append(["企业网上银行 历史明细查询"])
    ws.append([f"账号：{account}", None, f"户名：{SOFT}"])
    ws.append([f"开户行：{name}", None, "币种：人民币"])
    ws.append(["起止日期：2026-01-01 至 2027-01-31"])
    ws.append(["交易日期", "交易时间", "业务类型", "对方单位", "对方账号", "对方开户行", "收入金额",
               "支出金额", "余额", "用途", "交易流水号"])
    for t in reversed(bank_txns()[ICBC]):
        ws.append([t["date"], t["time"], t["txn_type"], t["counterparty"],
                   t["counterparty_account"], t["counterparty_bank"],
                   t["amount"] if t["amount"] > 0 else None,
                   -t["amount"] if t["amount"] < 0 else None, t["balance"], t["summary"],
                   t["serial"]])
    ws.append(["本流水为演示用模拟数据，非真实银行流水。"])


def _cmb_sheet(ws):
    """招商银行's export: one column of amounts with a flag."""
    name, account = BANKS[CMB]
    ws.append(["招商银行 账户交易明细"])
    ws.append([f"账号：{account}", None, None, f"户名：{SOFT}"])
    ws.append([f"开户行：{name}", None, None, "币种：人民币"])
    ws.append([f"起止日期：2026-01-01 至 {LAST_CMB}"])
    ws.append(["交易日", "交易时间", "交易类型", "借贷标志", "交易金额", "余额", "摘要", "流水号",
               "收(付)方名称", "收(付)方账号", "收(付)方开户行"])
    for t in bank_txns()[CMB]:
        ws.append([t["date"], t["time"], t["txn_type"], "贷" if t["amount"] > 0 else "借",
                   abs(t["amount"]), t["balance"], t["summary"], t["serial"], t["counterparty"],
                   t["counterparty_account"], t["counterparty_bank"]])
    ws.append(["本流水为演示用模拟数据，非真实银行流水。"])


# ----------------------------------------------------------------- other client files
def _structure_sheet(ws):
    ws.append([f"{GROUP} 集团架构及子公司清单（截至 2026 年 12 月 31 日）"])
    ws.append(["序号", "公司名称", "简称", "注册地", "母公司", "直接持股比例", "间接持股比例",
               "表决权比例", "主要业务", "业务板块", "记账本位币", "是否纳入合并范围", "本期变动",
               "变动日期", "变动原因", "控制依据"])
    for i, (name, own, what, seg, *change) in enumerate((
            (PARENT, None, "服务器销售及投资管理", "集团总部"),
            (SOFT, "100%", "软件开发及系统集成", "软件板块"),
            (DEVICE, "70%", "智能终端生产", "硬件板块"),
            (OPS, "100%", "信息系统运行维护", "服务板块"),
            (NEWCO, "100%", "数据处理服务", "服务板块", "新设", "2026-10-20", "新设立全资子公司")), 1):
        ws.append([i, name, SHORT[name], "安徽合肥", PARENT if own else None, own,
                   "0%" if own else None, own, what, seg, "人民币", "是",
                   *(change or (None, None, None)), None])


def _schedule_sheet(ws):
    """运维公司's other payables by creditor: 310,000 less than the ledger."""
    total = -next(r["close"] for r in ops_ledger().rows() if r["code"] == "2241")
    ws.append(["其他应付款明细表"])
    ws.append([f"编制单位：{OPS}", None, "单位：元"])
    ws.append(["单位名称", "期末余额", "1年以内"])
    for name, amt in (("合肥垣联产业投资有限公司", 1_300_000), ("履约保证金", 260_000),
                      ("员工报销款", total - 1_560_000 - SCHEDULE_DIFF)):
        ws.append([name, amt, amt])


def _statement_of_device(ws):
    """终端公司's own balance sheet: receivables and contract liabilities set off by 760,000."""
    ws.append(["资产负债表（摘要，初步）"])
    ws.append([f"编制单位：{DEVICE}", None, "单位：元"])
    ws.append(["项目", "期末余额"])
    rows = {r["code"]: r["close"] for r in device_ledger().rows()}
    for label, amt in (("货币资金", rows["1002"]), ("应收账款", rows["1122"] - STATEMENT_DIFF),
                       ("存货", rows["1403"] + rows["1405"]),
                       ("固定资产", rows["1601"] + rows["1602"]), ("应付账款", -rows["2202"]),
                       ("合同负债", -rows["2205"] - STATEMENT_DIFF),
                       ("应付职工薪酬", -rows["2211"]), ("应交税费", -rows["2221"]),
                       ("其他应付款", -rows["2241"]), ("实收资本", -rows["4001"])):
        ws.append([label, round(amt, 2)])


# ----------------------------------------------------------------- consolidation
def _entries() -> list[tuple]:
    """
    终端公司: the minority's share of the equity at the start is there, its share of the year's
    profit is not. Nothing for the parent's loan to 终端公司 nor its investment in 数据公司.
    """
    start = -device_ledger().open["4104"]                       # retained earnings, 1 January
    return [
        ("DX-01", "合并抵销", "长期股权投资与子公司所有者权益抵销", "屿川集团、软件公司",
         [("实收资本", 20_000_000, 0), ("长期股权投资", 0, 20_000_000)]),
        ("DX-02", "合并抵销", "长期股权投资与子公司所有者权益抵销", "屿川集团、运维公司",
         [("实收资本", 3_000_000, 0), ("长期股权投资", 0, 3_000_000)]),
        ("DX-03", "合并抵销", "长期股权投资与子公司年初所有者权益抵销，确认少数股东权益（持股30%）",
         "屿川集团、终端公司", [("实收资本", 10_000_000, 0), ("未分配利润", round(start * 0.3), 0),
                        ("长期股权投资", 0, 7_000_000),
                        ("少数股东权益", 0, 3_000_000 + round(start * 0.3))]),
        ("DX-04", "合并抵销", "内部往来抵销：服务器款", "屿川集团、软件公司",
         [("应付账款", 2_150_000, 0), ("应收账款", 0, 2_150_000)]),
        ("DX-05", "合并抵销", "内部往来抵销：终端货款", "软件公司、终端公司",
         [("应付账款", 4_150_000, 0), ("应收账款", 0, 4_150_000)]),
        ("DX-06", "合并抵销", "内部往来抵销：运维服务费", "软件公司、运维公司",
         [("应付账款", 700_000, 0), ("应收账款", 0, 700_000 + ENTRY_DIFF)]),
        ("DX-07", "合并抵销", "内部交易抵销：服务器销售", "屿川集团、软件公司",
         [("营业收入", SERVERS, 0), ("营业成本", 0, SERVERS)]),
        ("DX-08", "合并抵销", "内部交易抵销：终端销售", "软件公司、终端公司",
         [("营业收入", IC_SALES, 0), ("营业成本", 0, IC_SALES)]),
        ("DX-09", "合并抵销", "内部交易抵销：运维服务", "软件公司、运维公司",
         [("营业收入", SERVICE, 0), ("营业成本", 0, SERVICE)]),
        ("DX-10", "合并抵销", "抵销存货中未实现内部销售利润", "软件公司、终端公司",
         [("营业成本", 800_000, 0), ("存货", 0, 800_000)]),
    ]


COLUMNS = [(PARENT, "母公司"), (SOFT, "软件公司"), (DEVICE, "终端公司"), (OPS, "运维公司")]


def _workpaper(figures: dict[str, dict[str, float]]) -> list[tuple]:
    """The client's workpaper: one company column off, one sum off, 数据公司 not in it."""
    nets = {k: dict(x) for k, x in figures.items()}
    nets[OPS]["货币资金"] += COLUMN_DIFF
    nets[OPS]["其他应付款"] -= COLUMN_DIFF
    bs, pl = D._wp_sheets(nets, PARENT, COLUMNS, _entries())

    def income(ws):
        pl[1](ws)
        row = next(r for r in ws.iter_rows() if str(r[0].value or "").strip() == "研发费用")
        ws.cell(row[0].row, len(COLUMNS) + 2).value += SUM_DIFF
    return [bs, (pl[0], income)]


def _ic_txn_sheet(ws):
    ws.append(["2026年度集团内部交易明细"])
    ws.append([f"编制单位：{PARENT}", None, None, None, None, "单位：元"])
    ws.append(["销售方", "购买方", "交易内容", "交易金额（不含税）", "销售方成本",
               "期末购买方结存（未对外销售）", "备注"])
    ws.append(["屿川集团", "软件公司", "服务器", SERVERS, SERVER_COST, None, "已全部用于项目并对外交付"])
    ws.append(["终端公司", "软件公司", "智能终端", IC_SALES, IC_COST, IC_UNSOLD, None])
    ws.append(["运维公司", "软件公司", "运维服务", SERVICE, None, None, None])


def _ic_bal_sheet(ws):
    ws.append(["2026年12月31日集团内部往来明细"])
    ws.append([f"编制单位：{PARENT}", None, None, "单位：元"])
    ws.append(["本公司", "往来单位", "报表项目", "期末余额", "备注"])
    for a, b, line, amt in (("屿川集团", "软件公司", "应收账款", 2_150_000),
                            ("软件公司", "屿川集团", "应付账款", 2_150_000),
                            ("终端公司", "软件公司", "应收账款", 4_410_000),
                            ("软件公司", "终端公司", "应付账款", 4_150_000),
                            ("运维公司", "软件公司", "应收账款", 700_000),
                            ("软件公司", "运维公司", "应付账款", 700_000),
                            ("屿川集团", "终端公司", "其他应收款", LOAN),
                            ("终端公司", "屿川集团", "其他应付款", LOAN)):
        ws.append([a, b, line, amt, None])


# ----------------------------------------------------------------- files and import
FILES = {   # key: (file name, document type, company)
    "structure": ("集团架构及子公司清单.xlsx", "集团架构及子公司清单", None),
    "prior": ("2025年科目余额表.xlsx", "科目余额表", None),
    "parent": ("集团本部2026年科目余额表.xlsx", "科目余额表", PARENT),
    "soft": ("软件公司2026年科目余额表.xlsx", "科目余额表", SOFT),
    "device": ("终端公司2026年科目余额表.xlsx", "科目余额表", DEVICE),
    "ops": ("运维公司2026年科目余额表.xlsx", "科目余额表", OPS),
    "statement": ("终端公司2026年初步财务报表.xlsx", "财务报表", DEVICE),
    "schedule": ("运维公司其他应付款明细.xlsx", "科目组成及明细", OPS),
    "journal": ("软件公司2026年序时账.xlsx", "序时账", SOFT),
    "einvoices": ("软件公司2026年销项数电票.zip", "电子发票（数电票）", SOFT),
    "bank_icbc": ("软件公司工商银行流水.xlsx", "银行流水", SOFT),
    "bank_cmb": ("软件公司招商银行流水.xlsx", "银行流水", SOFT),
    "ic_bal": ("2026年集团内部往来明细.xlsx", "集团内部往来明细", None),
    "ic_txn": ("2026年集团内部交易明细.xlsx", "集团内部交易明细", None),
    "workpaper": ("2026年合并报表工作底稿.xlsx", "合并报表底稿", None),
    "entries": ("2026年合并调整及抵销分录.xlsx", "合并调整及抵销分录", None),
}
PRIOR = (PARENT, DEVICE)
LEDGERS = ("parent", "soft", "device", "ops")
BOOKS = SOFT
STATEMENTS = ("bank_icbc", "bank_cmb")
# one misstatement the team already has, unlike anything planted: no hint for the agents
KNOWN = {"entity": DEVICE, "type": "判断错报", "kind": "审计调整分录",
         "description": "终端产品质量保证金计提比例偏低，少计提 118,000", "found_by": "重新计算",
         "mgmt_response": "同意在下年度更正", "status": "未更正"}
KNOWN_LINES = [{"account_code": "6601", "debit": 118_000},
               {"account_code": "224102", "credit": 118_000}]


def build_files(out_dir: str) -> dict[str, str]:
    """Every client file but the workpaper, which needs the companies' statement lines."""
    from demo_second import _prior
    year, after = journal()
    data = {
        "structure": D._xlsx([("子公司清单", _structure_sheet)]),
        "prior": D._xlsx([("集团本部", D._u8_sheet(_prior(parent_ledger()).rows(), PARENT, P25)),
                          ("终端公司", D._u8_sheet(device_prior().rows(), DEVICE, P25))]),
        "parent": D._xlsx([("科目余额表", D._u8_sheet(parent_ledger().rows(), PARENT, P26))]),
        "soft": D._xlsx([("科目余额表", D._nc_sheet(soft_ledger().rows(), SOFT,
                                               "2026-01 至 2026-12"))]),
        "device": D._xlsx([("科目余额表", D._u8_sheet(device_ledger().rows(), DEVICE, P26))]),
        "ops": D._xlsx([("Sheet1", D._kingdee_cloud_sheet(
            _ops_rows(), OPS, "2026年1月 至 2026年12月", D._nature))]),
        "statement": D._xlsx([("资产负债表", _statement_of_device)]),
        "schedule": D._xlsx([("其他应付款", _schedule_sheet)]),
        "journal": D._xlsx([
            ("2026年", D._journal_sheet(year, SOFT, "2026年第1期 至 2026年第12期", NAMES)),
            ("2027年1月", D._journal_sheet(after, SOFT, "2027年第1期", NAMES))]),
        "einvoices": D._einvoice_zip(invoices(), SELLER),
        "bank_icbc": D._xlsx([("历史明细", _icbc_sheet)]),
        "bank_cmb": D._xlsx([("交易明细", _cmb_sheet)]),
        "ic_bal": D._xlsx([("内部往来", _ic_bal_sheet)]),
        "ic_txn": D._xlsx([("内部交易", _ic_txn_sheet)]),
        "entries": D._xlsx([("抵销分录", lambda ws: D._entries_sheet(ws, PARENT, _entries()))]),
    }
    os.makedirs(out_dir, exist_ok=True)
    out = {}
    for k, content in data.items():
        out[k] = os.path.join(out_dir, FILES[k][0])
        with open(out[k], "wb") as f:
            f.write(content)
    return out


def import_third(c, by: str, folder: str) -> int:
    return import_group(c, by, folder, sys.modules[__name__])
