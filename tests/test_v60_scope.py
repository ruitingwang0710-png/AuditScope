"""V6.0: whom a file concerns, what has to be done after a leak, and the drafts of the letters.
What is done about an incident, step by step, is in test_v60_incidents.py."""
import datetime as dt
import io
import itertools
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from engines import docx
from engines import duties as D
from engines import exposure as E
from engines import notices as N
from engines import people as P
from engines import sensitive_scan as S

ROOT = Path(__file__).resolve().parent.parent
ID = "110101199003070820"                                 # made up, with a check digit that fits


def luhn(digits: str) -> str:
    """The digits with the last one that makes them a card number."""
    return next(digits + str(i) for i in range(10) if S.luhn(digits + str(i)))


CARD = luhn("622202020000000000")


# ----------------------------------------------------------------- names in summaries
@pytest.mark.parametrize("text, name", [
    ("报销差旅费 赵磊 BX2026001", "赵磊"), ("付王芳备用金", "王芳"), ("收到李建国归还借款", "李建国"),
    ("3月工资 孙婷", "孙婷"), ("工伤赔偿 欧阳明", "欧阳明"), ("王芳报销差旅费", "王芳"),
    ("付个体户诸葛小明运费", "诸葛小明"), ("支付买买提·艾力工资", "买买提·艾力"),
    ("退员工陈静保证金", "陈静")])
def test_a_person_named_in_a_summary(text, name):
    assert P.named_in([text]) == {name: text}


@pytest.mark.parametrize("text", [
    "安装费", "支付金额调整", "付安徽设备款", "采购高温润滑油", "收到货款", "计提折旧", "付华为服务费",
    "收江苏恒瑞医药股份有限公司货款", "支付房屋租金", "结转成本", "明文", "付方正科技软件款", "领用包装材料",
    "付常州差旅费", "2026年3月管理费用", "向康师傅控股付定金", "付个体户金石材料款", ""])
def test_words_and_places_are_no_persons(text):
    assert P.named_in([text]) == {}


def test_who_stands_where_the_others_stand():
    """Among names with a common surname a rare one is a name as well. Goods in one place are not:
    only half of them begin with a surname by chance."""
    say, known = "付{}装卸费第二批".format, ["王芳", "李建国", "赵敏", "陈静"]
    assert set(P.named_in([say(x) for x in [*known, "逯琪"]])) == {*known, "逯琪"}
    assert "逯琪" not in P.named_in([say("逯琪")])
    goods = ["白糖", "金桔", "石榴", "柳橙", "苹果", "香蕉", "葡萄", "西瓜"]
    assert sum(map(P.is_name, goods)) == 4 and P.named_in([f"购入{x}原料一批" for x in goods]) == {}


def test_a_name_has_a_surname_and_one_or_two_more():
    for x in ("王芳", "李建国", "欧阳明", "欧阳小明"):
        assert P.is_name(x)
    for x in ("王", "王小小明", "欧阳", "差旅", "金额", "付王芳"):
        assert not P.is_name(x)


# ----------------------------------------------------------------- whom a file concerns
LEDGER = [["凭证日期", "凭证号", "摘要", "对方名称", "借方金额", "制单人", "编制人"],
          ["2026-03-02", "记-1", "报销差旅费 赵磊", "", "1204.50", "王芳", "tester"],
          ["2026-03-05", "记-2", "工伤赔偿 李强", "", "20000", "陈静", "tester"],
          ["2026-03-06", "记-3", "付货款", "南京恒岳设备有限公司", "98000.55", "王芳", "tester"],
          ["2026-03-07", "记-4", "付装修款", "周凯", "5000", "陈静", "tester"],
          ["2026-03-08", "记-5", "3月工资 孙婷", "", "9000", "陈静", "tester"]]


def test_the_people_in_a_ledger():
    f = E.concerns([LEDGER])
    assert f["people"] == {"王芳": "", "陈静": "", "周凯": "", "赵磊": "报销差旅费 赵磊",
                           "李强": "工伤赔偿 李强", "孙婷": "3月工资 孙婷"}
    assert (f["team"], f["parties"], f["rows"]) == ({"tester"}, {"南京恒岳设备有限公司"}, 5)
    assert (f["health"], f["pay"]) == ({"李强"}, {"孙婷"})
    assert f["money"] == {"赵磊", "李强", "孙婷", "周凯"}      # not the clerks: they only wrote it
    n = E.counts(f)
    assert {k: v for k, v in n.items() if v} == {
        "rows": 5, "people": 6, "unsure": 3, "team": 1, "parties": 1, "health": 1, "pay": 1,
        "money": 4}
    assert E.everybody(n) == 7 and E.everybody({}) == 0


def test_amounts_and_wages():
    f = E.concerns([[["日期", "摘要"], ["2026-03-02", "报销差旅费 赵磊"]],
                    [["员工姓名", "应发工资"], ["周凯", 9000], ["王芳、李强", 18000]]])
    assert set(f["people"]) == {"赵磊", "周凯", "王芳", "李强"} and f["money"] == set()
    assert f["pay"] == {"周凯", "王芳", "李强"}


def test_a_name_that_is_struck_counts_nowhere():
    f = E.concerns([LEDGER])
    n = E.counts(f, struck=["李强", "孙婷"], more=2)
    assert (n["people"], n["unsure"], n["health"], n["pay"], n["money"]) == (6, 1, 0, 0, 2)
    assert set(f["people"]) >= {"李强", "孙婷"}                # the list itself stays


def test_only_figures_are_kept():
    """The registry can be read by everybody who has the workspace folder."""
    rows = [["姓名", "证件号码", "手机号", "银行卡号", "备注"],
            ["王芳", ID, "13800138000", CARD, f"邮箱 a.b@example.com，{ID}"]]
    n = E.counts(E.concerns([rows]))
    assert all(isinstance(v, int) for v in n.values())
    assert (n["people"], n["cn_id"], n["mobile"], n["bank_card"], n["email"]) == (1,) * 5
    kept = json.dumps(n, ensure_ascii=False)
    assert not any(x in kept for x in ("王芳", ID, "13800138000", CARD, "example"))


def test_as_many_people_as_identity_cards():
    """A list of card numbers alone names nobody, and concerns somebody for each."""
    ids = [ID, "11010119900307125X", "110101199003074514"]
    ids = [x for x in ids if S.valid_cn_id(x)]
    assert len(ids) >= 2
    assert E.counts(E.concerns([[["证件号码", "金额"], *([x, 5] for x in ids)]]))["people"] == len(ids)


def test_numbers_in_full_and_masked_ones():
    f = E.concerns([[["对方账号", "金额"], ["****1234", 5], ["6222 **** **** 5678", 7],
                     ["1001200309200012345", 9]]])
    assert f["masked"] == {"1234", "5678"} and len(f["numbers"]["bank_account"]) == 1
    # Serial numbers of a bank are as long as a card number, and one in ten fits by chance
    serials = [str(4_000_000_000_000_000 + 7_919 * i) for i in range(60)]
    assert any(map(S.luhn, serials))
    cards = [luhn(str(622_202_020_000_000 + i)) for i in range(6)]
    for heading, those, found in (("流水号", serials, 0), ("卡号", cards, 6)):
        f = E.concerns([[[heading, "金额"], *([x, 5] for x in those)]])
        assert len(f["numbers"]["bank_card"]) == found


def test_a_name_in_latin_letters():
    """One person, however it is written, and as it is written: the client gets the list."""
    f = E.concerns([[["联系人", "金额"], ["John Smith", 5], ["system", 7], ["JOHN SMITH", 9]],
                    [["摘要", "金额"], ["3月工资 John Smith", 8000]]])
    assert set(f["people"]) == {"JOHN SMITH"} and E.counts(f)["people"] == 1 == E.counts(f)["pay"]


def test_a_number_that_begins_with_a_date_is_no_card():
    dated = luhn("202603261234567")
    assert S.identifiers(dated) == set() and S.identifiers(f"流水 {dated}", None, True) == set()
    assert S.identifiers(CARD) == {("bank_card", CARD)} == S.identifiers(f"卡号 {CARD}", None, True)


def test_more_than_one_table_and_none():
    """A working paper has several on a sheet; lines that somebody has pasted have no heading."""
    sheet = [["审计底稿"], ["科目名称", "金额"], ["应收账款", 5], [],
             ["经办人", "金额"], ["王芳", 7], ["逯琪", 8]]
    assert set(E.concerns([sheet])["people"]) == {"王芳", "逯琪"}    # a rare one, by its heading
    assert set(E.concerns([LEDGER[1:2]])["people"]) == {"赵磊", "王芳"}
    assert E.concerns([[]])["people"] == {} == E.concerns([])["people"]


def test_sentences_are_not_searched():
    """Half the words of the auditors' own texts would look like names."""
    rows = [["说明", "备注"], ["x", "经与管理层沟通，王芳报销差旅费一事已经核实，未发现异常。"]]
    assert E.concerns([rows])["people"] == {}


def test_a_column_is_known_by_its_heading():
    for h, what in (("制单人", "staff"), ("Prepared by", "team"), ("username", "team"),
                    ("用户", "staff"), ("对方户名", "party"), ("counterparty_name", "party"),
                    ("摘要", "summary"), ("借方金额", "amount"), ("对方账号", "number"),
                    ("凭证号", None), ("用户协议", None)):
        assert E.column(h) == what, h


# ----------------------------------------------------------------- the rules
DAY = dt.date(2026, 12, 27)
KNOWN = {"reach": "public", "role": "processor", "important": "no", "loss": "no", "crime": "no"}


def rules() -> list[dict]:
    return json.loads((ROOT / "data/incident_rules.json").read_text(encoding="utf-8"))["articles"]


def test_every_rule_can_be_looked_up():
    used = set(re.findall(r'"((?:pipl|small|network|report|firm|cpa)\.\w+)"',
                          (ROOT / "engines/duties.py").read_text(encoding="utf-8")))
    assert {a["key"] for a in rules()} == used             # none is missing, none stands idle
    for a in rules():
        assert re.match(r"https://(www\.cac|www|policy\.mofcom)\.gov\.cn/", a["url"])
        assert a["number"] and a["says"] and a["says_en"].isascii(), a["key"]
        assert dt.date.fromisoformat(a["from"]) <= dt.date.fromisoformat(a["to"] or "9999-12-31")
    for key, group in itertools.groupby(sorted(rules(), key=lambda a: (a["key"], a["from"])),
                                        lambda a: a["key"]):
        group = list(group)                                # one version after the other, no gap
        for a, b in zip(group, group[1:]):
            assert dt.date.fromisoformat(b["from"]) - dt.date.fromisoformat(a["to"]) == \
                dt.timedelta(1)


def test_the_version_in_force_when_it_was_found():
    """The new 注册会计师法 begins with 2027: its article on secrecy has another number."""
    assert D.cite("cpa.secrecy", dt.date(2026, 12, 31))["article"] == "第十九条"
    assert D.cite("cpa.secrecy", dt.date(2027, 1, 1))["article"] == "第二十一条"
    assert D.cite("report.4", dt.date(2025, 10, 31)) is None
    assert D.cite("report.4", dt.date(2025, 11, 1))["law"] == "国家网络安全事件报告管理办法"
    ds = {d["key"]: d for d in D.duties(dt.date(2025, 10, 31), 2_000_000, True, KNOWN)}
    assert ds["network"]["state"] == "no" and "还没有施行" in ds["network"]["why"]
    assert ds["authority"]["state"] == "must"


def states(people=5, personal=True, day=DAY, reported=None, **answers) -> dict:
    ds = D.duties(day, people, personal, {k: v for k, v in {**KNOWN, **answers}.items() if v},
                  reported)
    assert [d["key"] for d in ds] == list(D.DUTIES)
    return {d["key"]: d["state"] for d in ds}


@pytest.mark.parametrize("facts, expected", [
    # nothing is known: what depends on an answer waits for it, the rest does not
    (dict.fromkeys(KNOWN), "must must ask ask ask ask ask ask ask"),
    ({}, "must must must must must no no no no"),
    ({"reach": "one"}, "must must judge must must no no no no"),
    ({"role": "entrusted"}, "must must must judge judge no no no no"),
    ({"role": "entrusted", "reach": None}, "must must must judge judge no no no no"),
    ({"personal": False}, "must must must no no no no no no"),
    ({"personal": False, "role": None}, "must must must no no no no no no"),
    ({"personal": None}, "must must must ask ask no no no no"),
    ({"important": "yes"}, "must must must must must judge must no judge"),
    ({"loss": "yes"}, "must must must must must must no no must"),
    ({"crime": "yes"}, "must must must must must no no must no"),
    ({"people": 1_000_000}, "must must must must must must no no must"),
    ({"people": 999_999}, "must must must must must no no no no"),
    ({"people": None}, "must must must must must ask no no ask"),
    ({"people": None, "loss": "yes"}, "must must must must must must no no must"),
    ({"important": None}, "must must must must must ask ask no ask"),
    ({"important": "yes", "reported": False}, "must must must must must judge must no no")])
def test_what_has_to_be_done(facts, expected):
    assert " ".join(states(**facts).values()) == expected


def test_each_duty_says_why_and_by_which_rule():
    seen = set()
    for reach, role, important, loss, crime in itertools.product(
            (None, *D.QUESTIONS["reach"][2]), (None, *D.QUESTIONS["role"][2]),
            *[(None, "yes", "no")] * 3):
        answers = {k: v for k, v in zip(D.QUESTIONS, (reach, role, important, loss, crime)) if v}
        for people, personal in ((None, None), (0, False), (5, True), (D.MANY, True)):
            for d in D.duties(DAY, people, personal, answers, None, personal is True):
                assert d["why"] and d["why_en"].isascii() and re.search("[一-鿿]", d["why"])
                assert d["basis"] or d["state"] == "no", d
                assert len({a["key"] for a in d["basis"]}) == len(d["basis"])
                assert (d["hours"] is None) == (d["key"] != "network" or d["state"] == "no")
                assert (d["days"] is None) == (d["key"] != "summary" or d["state"] == "no")
                seen.add((d["key"], d["state"]))
    assert {k for k, s in seen if s == "must"} == set(D.DUTIES)       # each one can come up
    assert {k for k, s in seen if s == "judge"} == {"client", "authority", "persons", "network",
                                                     "summary"}


def test_sensitive_information_speaks_against_leaving_it_out():
    with_, without = ({d["key"]: d for d in D.duties(DAY, 5, True, KNOWN, None, s)}["persons"]
                      for s in (True, False))
    assert "敏感个人信息" in with_["why"] and "敏感" not in without["why"]
    assert {a["key"] for a in with_["basis"]} - {a["key"] for a in without["basis"]} == {"pipl.28"}


def test_until_when():
    """Hours only where the rule has them; for the rest the firm's own target, marked as one."""
    found = dt.datetime(2026, 12, 27, 10, 6)
    ds = {d["key"]: d for d in D.duties(DAY, D.MANY, True, KNOWN)}
    assert D.deadline(ds["network"], found, 24, None) == (dt.datetime(2026, 12, 27, 14, 6), True)
    for k in ("contain", "officer", "client", "authority", "persons"):
        assert D.deadline(ds[k], found, 24, None) == (dt.datetime(2026, 12, 28, 10, 6), False)
        assert D.deadline(ds[k], found, 2, None)[0] == dt.datetime(2026, 12, 27, 12, 6)
    assert D.deadline(ds["summary"], found, 24, None) == (None, True)     # the clock starts later
    ended = dt.datetime(2027, 1, 5, 9, 0)
    assert D.deadline(ds["summary"], found, 24, ended) == (dt.datetime(2027, 2, 4, 9, 0), True)
    assert D.deadline(ds["police"], found, 24, None) == (None, False)     # it does not apply


# ----------------------------------------------------------------- the Word file
def parts(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        return {n: z.read(n).decode("utf-8") for n in z.namelist()}


def test_a_word_file():
    said = 'a < b & "c" > d　王芳\x07\x0b'
    data = docx.build([("title", "报告"), ("h", "一、概况"), ("p", said), ("p", "第一行\n第二行"),
                       ("li", "【待填写：单位】和【日期】"), ("p", ""),
                       ("table", [["姓名", "行数"], ["王芳", 3], ["李强"], [None, 0]])])
    files = parts(data)
    for name, xml in files.items():
        ElementTree.fromstring(xml)                        # each part is well-formed
    rels = re.findall(r'Target="([^"]+)"', files["word/_rels/document.xml.rels"])
    assert all(f"word/{x}" in files for x in rels)
    assert set(re.findall(r'PartName="/([^"]+)"', files["[Content_Types].xml"])) <= set(files)
    assert [t for t in docx.texts(data) if t] == [
        "报告", "一、概况", 'a < b & "c" > d　王芳', "第一行第二行", "· 【待填写：单位】和【日期】",
        "姓名", "行数", "王芳", "3", "李强", "0"]
    body = files[docx.BODY]
    assert body.count("<w:highlight") == 2 == len(re.findall("<w:t[^>]*>【", body))
    assert body.count("<w:br/>") == 1 and body.count("<w:tblHeader/>") == 1
    assert {row.count("<w:tc>") for row in re.findall("<w:tr>.*?</w:tr>", body)} == {2}


def test_the_foot_of_its_pages():
    data = docx.build([("p", "x")])
    out = docx.with_foot(data, "EX-1111-2222  <2026-12-27>")
    before, after = parts(data), parts(out)
    assert "EX-1111-2222  &lt;2026-12-27&gt;" in after[docx.FOOT]
    assert "@@" in before[docx.FOOT] and "@@" not in after[docx.FOOT]
    ElementTree.fromstring(after[docx.FOOT])
    assert {k: v for k, v in before.items() if k != docx.FOOT} == {
        k: v for k, v in after.items() if k != docx.FOOT}


# ----------------------------------------------------------------- the letters
def case(**kw) -> dict:
    """The facts of an incident as incidents.facts gives them."""
    answers = {k: v for k, v in {**KNOWN, **kw.pop("answers", {})}.items() if v}
    f = {"number": "IN-AB12", "drill": False, "export": "EX-1111-2222", "exporter": "secretname",
         "handler": "handlername", "answers": answers, "least": 3, "most": 15, "team": 0,
         "personal": True, "content": "序时账明细", "rows": 1459, "engagement": "华辰集团",
         "found_rows": 14, "made": "2026-12-20 09:00", "purpose": "项目组内复核：给secretnote看",
         "found": "2026-12-27 10:06", "where": "客户在网盘上看到", "hash": "ab" * 32,
         "finds": [{"found": "2026-12-27 10:06", "where": "客户在网盘上看到"}],
         "reach": "任何人（公开的网络）", "kinds": ["people", "money", "health"],
         "names": {"王芳": ["people"], "李强": ["people", "money", "health"]},
         "measures": ["【请核对：链接已删除】"], "steps": [["2026-12-27 10:07", "handlername", "登记发现",
                                                        "EX-1111-2222：客户在网盘上看到"]],
         "cause": "【待填写：原因】", "lessons": "【待填写：教训和改进】", **kw}
    f["duties"] = [{**d, "status": {"must": "open"}.get(d["state"], d["state"]), "legal": False,
                    "until": "2026-12-28 10:06", "late": False, "said": None}
                   for d in D.duties(DAY, f["most"], f["personal"], answers)]
    return f


def letter(kind: str, **kw) -> str:
    return "\n".join(docx.texts(docx.build(N.DRAFT[kind](case(**kw)))))


def test_a_letter_that_leaves_the_firm_names_nobody_of_the_team():
    assert N.DRAFT.keys() == N.LETTERS.keys()
    for kind in ("client", "authority", "person"):
        text = letter(kind, cause="secretcause")           # as it was written on closing the case
        assert not re.search("secretname|handlername|secretnote", text), kind
        assert "【请核对：secretcause】" in text and "【待填写：原因】" in letter(kind)
        assert N.CHECK[1] in text and "【待填写：本所名称" in text
    text = letter("internal")
    assert "secretname" in text and "handlername" in text and "secretnote" in text
    assert "原因：secretcause" in letter("internal", cause="secretcause")


def test_the_letter_to_the_client():
    text = letter("client")
    assert "姓名；报销、收款、付款的金额和日期；与医疗、工伤、产假等有关的款项" in text
    assert "目前发现的部分至少涉及 3 人；整份文件约涉及 15 人。" in text and "有 14 行" in text
    assert "附件：涉及的人员（2 人）" in text and "李强" in text and "协助核对附件中的人员" in text
    text = letter("client", answers={"role": "entrusted"})
    assert "由贵公司委托本所处理" in text and "协助核对附件" not in text
    assert "【附件：涉及的人员名单】" in letter("client", names=None)


@pytest.mark.parametrize("facts, says", [
    ({"personal": None, "kinds": [], "least": 0, "most": 0}, "【待核对：有没有个人信息、涉及多少人】"),
    ({"personal": None, "kinds": ["bank_account"], "least": 0, "most": 0}, "【待核对：有没有个人信息"),
    ({"personal": False, "kinds": [], "least": 0, "most": 0}, "没有发现个人信息。"),
    ({"personal": True, "kinds": [], "least": 2, "most": 2, "team": 2},
     "除本所人员（2 人）的姓名外，没有发现个人信息。"),
    ({"team": 2}, "整份文件约涉及 15 人（含本所人员 2 人）。"),
    ({"least": None, "most": None}, "涉及人数：【待填写：人数】。"),
    ({"least": 15}, "目前发现的部分至少涉及 15 人。")])
def test_how_many_people_the_letters_speak_of(facts, says):
    """What nobody has looked at is not said to be nothing."""
    for kind in ("client", "authority", "internal"):
        text = letter(kind, names=None, **facts)
        assert says in text and "None" not in text, kind
        if not facts.get("kinds", True) or facts.get("personal", True) is None:
            assert "协助核对附件" not in text and "附件：" not in text


def test_the_report_to_the_authority():
    """第七条 asks for eight items, only if it is a network security incident."""
    items = ("级别：", "事态发展趋势", "追查线索", "请求支援", "现场保护", "先报第一、二、三、五、六部分")
    text = letter("authority", answers={"important": "yes"})
    assert all(x in text for x in items) and f"SHA-256 为 {'ab' * 32}" in text
    text = letter("authority")
    assert not any(x in text for x in items)
    assert "敏感个人信息的有：与医疗、工伤、产假等有关的款项" in text
    assert "本所是这些个人信息的处理者" in text
    assert "敏感个人信息" not in letter("authority", kinds=["people"])


def test_a_drill_is_marked_as_one():
    for kind in N.DRAFT:
        assert docx.texts(docx.build(N.DRAFT[kind](case(drill=True))))[0].startswith("【演练】")
        assert "演练" not in letter(kind)


def test_the_internal_report_has_everything():
    text = letter("internal", answers={"crime": None})
    for d in D.DUTIES.values():
        assert d[0] in text
    for q in D.QUESTIONS.values():
        assert q[0] in text
    assert "《个人信息保护法》第五十七条" in text and "登记发现" in text


def test_every_kind_that_is_counted_has_words():
    kinds = E.counts(E.concerns([LEDGER])).keys() - {"rows", "unsure", "team", "parties"}
    assert kinds == N.KINDS.keys() and set(N.SENSITIVE) <= kinds
