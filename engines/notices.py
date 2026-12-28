"""
notices.py - Drafts of the letters and the report on a leak (V6.0)
===================================================================
Pure functions from the facts of an incident (incidents.facts) to the blocks of a Word file
(engines/docx.py):

  client     what happened, what it concerns, what was done, what the client is asked for; with
             the list of the people concerned if it is at hand
  authority  what 个人信息保护法 第五十七条 asks for; if the incident may have to be reported as a
             network security incident, also the other items of 第七条 of those rules
  person     to one of the people concerned: what of theirs, what it may lead to, what to do
  internal   all of it with who did what and when, for the file and for closing the case

In Chinese, as they go to Chinese readers. What the program does not know stands in 【】 and is
yellow in the file. A letter that leaves the firm names nobody of the team. They are drafts: what
is sent is for the firm's data security officer and its lawyer to decide.
"""
from __future__ import annotations

from .duties import DUTIES, QUESTIONS

LETTERS = {   # kind: (name, name_en, purpose of the export, file name)
    "client": ("致客户告知函", "Letter to the client", "client", "告知函_客户"),
    "authority": ("向主管部门的报告", "Report to the authority", "authority", "事件报告_主管部门"),
    "person": ("致个人告知书", "Letter to the individuals", "other", "告知书_个人"),
    "internal": ("内部处置报告", "Internal report", "review", "处置报告_内部")}
KINDS = {   # of exposure.counts: (what it is called, what may come of it, what one can do about it)
    "people": ("姓名", "", "对能说出这些细节的来电、来信提高警惕，先用自己原有的联系方式核实对方身份"),
    "money": ("报销、收款、付款的金额和日期",
              "有人可能利用这些细节，冒充同事、客户、银行或审计人员行骗", ""),
    "pay": ("工资、奖金、劳务报酬等收入", "收入情况被他人知道", ""),
    "health": ("与医疗、工伤、产假等有关的款项", "健康状况等隐私被他人知道", ""),
    "cn_id": ("身份证号码", "证件号码被人冒用", "留意有没有人用自己的名义办理业务"),
    "certificate": ("其他证件号码", "证件号码被人冒用", "留意有没有人用自己的名义办理业务"),
    "bank_card": ("银行卡号", "有人利用账户信息行骗", "留意账户变动，不向任何人透露密码和验证码"),
    "bank_account": ("银行账号", "有人利用账户信息行骗", "留意账户变动，不向任何人透露密码和验证码"),
    "mobile": ("手机号码", "收到诈骗或骚扰电话、短信", "不点击陌生短信和邮件中的链接"),
    "email": ("电子邮箱", "收到诈骗邮件", "不点击陌生短信和邮件中的链接"),
    "masked": ("只显示后四位的账号或证件号码", "", "")}
SENSITIVE = ["health", "cn_id", "certificate", "bank_card", "bank_account"]
STATE = {"done": "已完成", "skipped": "决定不办理，已经另一人同意", "waits": "拟不办理，待另一人同意",
         "open": "待办理", "ask": "待判断", "no": "不适用"}
CHECK = ("p", "【草稿：由系统按登记的事实生成。发出前请核对内容、补齐黄色部分，并由本所数据安全负责人和律师审阅，"
         "然后删除这一段。】")


def _each(kinds: list[str], i: int) -> list[str]:
    return list(dict.fromkeys(KINDS[k][i] for k in kinds if KINDS[k][i]))


def _names(kinds: list[str]) -> str:
    return "；".join(_each(kinds, 0))


def _li(items: list[str], none: str) -> list[tuple]:
    return [("li", x) for x in items] or [("p", none)]


def _people(f: dict) -> str:
    if f["most"] is None:
        return "涉及人数：【待填写：人数】。"
    least = f"目前发现的部分至少涉及 {f['least']:,} 人" if f["least"] is not None else ""
    most = f"整份文件约涉及 {f['most']:,} 人" if f["most"] != f["least"] else ""
    return "；".join(x for x in (least, most) if x) + (
        f"（含本所人员 {f['team']:,} 人）" if f["team"] else "") + "。"


def _concerned(f: dict, lead: str = "") -> str:
    """Which personal information the file has, and of how many people."""
    if f["personal"] is None:
        return "【待核对：有没有个人信息、涉及多少人】"
    if f["kinds"]:
        return f"{lead}{_names(f['kinds'])}。{_people(f)}"
    return f"除本所人员（{f['team']:,} 人）的姓名外，没有发现个人信息。" if f["team"] else "没有发现个人信息。"


def _file(f: dict) -> str:
    return (f"流出的文件来自本所审计系统的一次导出：“{f['content']}”"
            + (f"，共 {f['rows']:,} 行" if f["rows"] else "") + f"，导出时间 {f['made']}。"
            + (f"目前发现的部分有 {f['found_rows']:,} 行。"
               if f["rows"] and f["found_rows"] and f["found_rows"] < f["rows"] else ""))


def _where(f: dict) -> str:
    return f"发现时间：{f['found']}。发现经过：【请核对：{f['where']}】"


def _cause(f: dict) -> str:
    """It was written for the firm itself, and may name somebody of the team."""
    return f["cause"] if f["cause"].startswith("【") else f"【请核对：{f['cause']}】"


def _measures(f: dict) -> list[tuple]:
    return _li(f["measures"], "【待填写：已采取的补救措施和效果】")


def _title(f: dict, text: str) -> tuple:
    return "title", "【演练】" * f["drill"] + text


def client(f: dict) -> list[tuple]:
    names, theirs = f["names"], f["personal"] and f["kinds"]
    ask = [] if not theirs else [
        "这些个人信息由贵公司委托本所处理：是否通知主管部门和有关个人，由贵公司决定和办理，我们会提供所需材料"
        if f["answers"].get("role") == "entrusted" else
        "协助核对附件中的人员，并提供他们的联系方式，或协助我们告知他们"]
    return [
        _title(f, "关于审计资料流出的告知函"), CHECK, ("p", "【待填写：客户名称】："),
        ("p", "本所在为贵公司提供审计服务期间，发现一份含有贵公司资料的文件流到了审计项目组以外。现将情况告知如下。"),
        ("h", "一、发生了什么"), ("p", _where(f)), ("p", _file(f)),
        ("p", f"可能看到过这份文件的人：{f['reach']}。"), ("p", "原因：" + _cause(f)),
        ("h", "二、涉及哪些信息"),
        ("p", _concerned(f, "其中的个人信息包括：")),
        ("p", "文件中还有贵公司的经营资料，例如【待核对：往来单位、交易金额、账户余额】。"),
        ("h", "三、可能造成的影响"), *_li(_each(f["kinds"], 1), "【待填写：可能造成的影响】"),
        ("li", "贵公司的经营资料被他人知悉"),
        ("h", "四、我们已经采取的措施"), *_measures(f),
        ("h", "五、请贵公司协助"), *_li(
            [*ask, "如果收到与此有关的可疑来电、来信，或发现文件在其他地方出现，请立即告诉我们"], ""),
        ("h", "六、联系方式"), ("p", "【待填写：本所联系人、电话、邮箱】"),
        ("p", "【待填写：本所名称（盖章）】\n【待填写：日期】"),
        *([("h", f"附件：涉及的人员（{len(names)} 人）"), ("table", [
            ["姓名", "涉及的信息"], *([n, _names(k)] for n, k in names.items())])]
          if names else [("p", "【附件：涉及的人员名单】")] if theirs else [])]


def authority(f: dict) -> list[tuple]:
    network = next(d for d in f["duties"] if d["key"] == "network")["status"] != "no"
    sensitive = _names([k for k in f["kinds"] if k in SENSITIVE])
    out = [
        _title(f, "个人信息泄露事件报告" if f["personal"] else "数据泄露事件报告"), CHECK,
        ("p", "【待填写：接收报告的部门】："),
        ("h", "一、报告单位"),
        ("p", "单位：【待填写：本所名称、统一社会信用代码、地址】\n联系人：【待填写：姓名、职务、电话、邮箱】\n"
              "涉及的系统：本所的审计辅助系统。" + ("本所是这些个人信息的处理者。"
                                   if f["answers"].get("role") == "processor" and f["personal"]
                                   else "")),
        ("h", "二、事件情况"), ("p", _where(f)), ("p", _file(f)),
        ("p", f"类型：数据泄露。可能看到过的人：{f['reach']}。")]
    if network:
        out.append(("p", "级别：【待填写：按《网络安全事件分级指南》判断，100 万人以上个人信息、严重威胁国家安全和社会稳定的"
                         "重要数据、500 万元以上直接经济损失，为较大以上】"))
    out += [
        ("h", "三、涉及的信息和人数"),
        ("p", _concerned(f, "个人信息种类：")),
        *([("p", f"其中属于或可能属于敏感个人信息的有：{sensitive}。")] if sensitive else []),
        ("h", "四、原因"), ("p", _cause(f)),
        ("h", "五、可能造成的危害"), *_li(_each(f["kinds"], 1), "【待填写：可能造成的危害】"),
        ("h", "六、已采取的补救措施"), *_measures(f),
        ("h", "七、个人可以采取的措施"), *_li(_each(f["kinds"], 2), "【待填写】")]
    if network:
        out += [("h", "八、其他情况"), ("li", "事态发展趋势和可能进一步造成的危害：【待填写】"),
                ("li", f"追查线索：已查明来自本所的一次导出（编号 {f['export']}），有签名的操作日志可查；"
                       "【待填写：其他线索】"),
                ("li", "拟进一步采取的措施，以及请求支援的事项：【待填写】"),
                ("li", "现场保护：发现的文件原样保存" + (f"，SHA-256 为 {f['hash']}" if f["hash"] else "")
                 + "；操作日志完整保留。【请核对】"),
                ("p", "【规定时限内查不清的，先报第一、二、三、五、六部分，其余及时补报；处置结束后 30 日内另交总结报告。】")]
    return [*out, ("p", "【待填写：本所名称（盖章）】\n【待填写：日期】")]


def person(f: dict) -> list[tuple]:
    return [
        _title(f, "个人信息泄露告知书"), CHECK, ("p", "【待填写：姓名】："),
        ("p", "我们是【待填写：本所名称】，为【待填写：客户名称】提供审计服务。我们发现一份含有您个人信息的文件流到了外部，"
              "现将情况告诉您，并向您致歉。"),
        ("h", "一、发生了什么"), ("p", f"我们于 {f['found']} 发现此事。原因：{_cause(f)}"),
        ("p", f"可能看到过这份文件的人：{f['reach']}。"),
        ("h", "二、涉及您的哪些信息"),
        ("p", f"【请按每个人的情况删减：{_names(f['kinds']) or '信息种类'}】"),
        ("h", "三、可能的影响"), *_li(_each(f["kinds"], 1), "【待填写：可能的影响】"),
        ("h", "四、我们已经做了什么"), *_measures(f),
        ("h", "五、您可以做什么"), *_li(_each(f["kinds"], 2), "【待填写】"),
        ("li", "如果遭受损失或发现可疑情况，请保留证据，向公安机关报案，并告诉我们"),
        ("h", "六、联系我们"), ("p", "【待填写：联系人、电话、邮箱】"),
        ("p", "【待填写：本所名称（盖章）】\n【待填写：日期】")]


def internal(f: dict) -> list[tuple]:
    asked = [(QUESTIONS[q][0], QUESTIONS[q][2][f["answers"][q]][0] if q in f["answers"] else "未回答")
             for q in QUESTIONS]
    return [
        _title(f, f"外流事件处置报告 {f['number']}"),
        ("h", "一、概况"), ("table", [
            ["项目", "内容"], ["导出", f"{f['export']}，{f['content']}，{f['rows'] or 0:,} 行"],
            ["审计项目", f["engagement"]], ["导出人和时间", f"{f['exporter']}，{f['made']}"],
            ["导出用途", f["purpose"]], ["负责人", f["handler"] or "未指定"],
            *(["发现", f"{x['found']}，{x['where']}"] for x in f["finds"]),
            *([q, a] for q, a in asked)]),
        ("h", "二、涉及的信息"),
        ("p", _concerned(f)),
        ("p", "人数由系统按姓名和证件号码统计，摘要中的姓名可能有遗漏或误认；同名的人只计一次。"),
        ("h", "三、义务和办理情况"), ("table", [
            ["事项", "依据", "时限", "状态", "办理情况"],
            *([DUTIES[d["key"]][0], "；".join(f"《{b['law']}》{b['article']}" for b in d["basis"]),
               (d["until"] + ("" if d["legal"] else "（内部目标）") if d["until"] else ""),
               STATE[d["status"]] + ("（超期）" if d["late"] else ""),
               d["said"] or d["why"]] for d in f["duties"])]),
        ("h", "四、经过"), ("table", [["时间", "用户", "步骤", "内容"], *f["steps"]]),
        ("h", "五、原因、教训和改进"), ("p", "原因：" + f["cause"]), ("p", "教训和改进：" + f["lessons"]),
        ("p", "依据为条文大意，按发现之日施行的版本列出，不是法律意见。")]


DRAFT = {"client": client, "authority": authority, "person": person, "internal": internal}
