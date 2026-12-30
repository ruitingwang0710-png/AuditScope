"""
people.py - The people named in bookkeeping summaries (V6.0)
============================================================
Pure functions. How many people does a file that got out concern? Preparers and individual
payees have columns of their own; whoever claimed travel costs stands in the summary only:
"报销差旅费 赵磊 BX2026001", "付王芳备用金".

A name is a surname and one or two more characters, and so are many ordinary words (安装 金额
高温 are 安, 金 and 高 with one more). So the place decides: the words before it and after it,
or the end of the text, have to be such as stand beside a person, and what is no name is on a
list of words and places. Where three or more different names stand in one place of a summary and
hardly anything else does (付…差旅费), whoever else stands in it is a person as well, also with a
rare surname.

It proposes; a person decides. A brand looks like a name (麦德龙), and a name in an unusual place
is missed: about one in ten in summaries made up for this test, written after the rules were done.
"""
from __future__ import annotations

import re
from collections import defaultdict

SURNAMES = set(
    "王李张刘陈杨黄赵吴周徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭曾肖田董袁潘于蒋蔡余杜叶程"
    "苏魏吕丁任沈姚卢姜崔钟谭陆汪范金石廖贾夏韦付方白邹孟熊秦邱江尹薛闫段雷侯龙史陶黎贺顾"
    "毛郝龚邵万钱严覃武戴莫孔向汤常温康施文牛樊葛邢安齐易乔伍庞颜倪庄聂章鲁岳翟殷詹申欧耿"
    "关兰焦俞左柳甘祝包宁尚符舒阮柯纪梅童凌毕单季裴霍涂成苗谷盛曲翁冉骆蓝路游辛靳管柴蒙鲍"
    "华喻祁蒲房滕屈饶解牟艾尤阳时穆农司卓古吉缪简车项连芦麦褚娄窦戚岑景党宫费卜冷晏席卫米"
    "柏宗瞿桂全佟应臧闵苟邬边卞姬师和仇栾隋商刁沙荣巫寇桑郎甄丛仲虞敖巩明佘池查麻苑迟邝"
    "傅洪赖阎萧谈储芮匡荀贝闻蔺胥郁燕楚鄢宛封占冼揭邸谌茅狄湛冀濮屠荆鞠")
COMPOUND = {"欧阳", "司马", "上官", "诸葛", "东方", "皇甫", "尉迟", "公孙", "慕容", "长孙",
            "宇文", "司徒", "夏侯", "令狐", "端木", "南宫", "独孤", "呼延", "钟离", "申屠", "濮阳"}
COMMON = set("王李张刘陈杨黄赵吴周徐孙马朱胡郭何林罗郑梁谢宋唐许韩冯邓曹彭曾肖董袁潘蒋蔡杜叶魏"
             "吕沈姚卢姜崔谭陆汪廖贾邹孟薛闫雷侯龚邵贺傅洪赖")
VERBS = set("付向和于应")                     # rather the word before a name than its surname,
NEXT = set("退付收转卡报借还领补扣缴代垫搬款费税等的之和及与号年月日交")  # or the one after it than its end
_BEFORE = (
    "支付 付 收到 收回 收 退还 退 归还 还 冲销 冲减 冲 调整 转给 转账 汇款 转 给 报销 报账 报 发放 补发 发 补 预付 预支 "
    "预借 代付 代垫 代收 代扣 代缴 代 扣 欠 借给 借支 借 奖励 慰问 员工 职工 业务员 销售员 经办人 经办 领款人 领用人 "
    "报销人 借款人 收款人 收款方 司机 师傅 技术员 工程师 讲师 老师 医生 律师 顾问 保洁 保安 客户 农户 个体户 房东 个人 "
    "法人 股东 经理 主管 主任 总监 会计 出纳 部 科 组 队 店 室 处 厂 仓库 月份 月 年度 年 由 经 与 和 及 向 "
    "费 工资 薪酬 奖金 提成 补贴 补助 借款 货款 还款 欠款 垫款 付款 收款 汇款 报销款 备用金 押金 定金 保证金 罚金")
_AFTER = (
    "报 借 还 归还 交 预借 预支 支取 领 签收 出差 差旅 差费 赴 工资 薪 奖金 年终奖 提成 佣金 绩效 分红 补贴 补助 津贴 "
    "补偿 赔 罚 个税 个人 社保 公积金 备用金 欠款 欠 垫付 垫 代垫 代付 代缴 代 劳务费 劳务 施工 工程款 材料款 稿费 课酬 讲课 培训 学习 考察 体检 医药 "
    "医疗 住院 餐 伙食 招待 业务招待 市内交通 交通 通讯 电话 话费 停车 过路 油费 车补 油补 话补 房补 加班 押金 保证金 "
    "定金 房租 房屋租金 住宿 机票 车票 火车票 运费 装卸 搬运 装修 诉讼 货款 咨询 顾问费 服务费 律师 转让 股权 投资 实缴 "
    "出资 往来 往返 年假 产假 生日 过节 丧葬 抚恤 慰问 高温 工伤 多付 多计 卡 等 入职 离职 辞退 退 转 收 付 之 的 "
    "女士 先生 经理 师傅 老师 医生 主任 总")
BEFORE = re.compile(f"(?:^|{'|'.join(_BEFORE.split())})$")
AFTER = re.compile(f"^(?:$|{'|'.join(sorted(_AFTER.split(), key=len, reverse=True))})")
PLACES = set("""安庆 安阳 安康 安顺 安徽 安丘 安吉 安溪 常州 常德 常熟 常山 楚雄 成都 成华 单县 邓州 房山 方城
高邮 高密 高州 高安 桂林 桂平 韩城 和田 和平 贺州 洪湖 华东 华南 华北 华中 华西 华阴 黄冈 黄山 黄石 黄骅 黄浦 黄岛
霍州 吉林 吉安 吉首 江苏 江西 江门 江阴 江油 江山 江宁 江北 江东 江南 江津 江都 金华 金昌 金坛 金山 金牛 荆门 荆州
景德镇 景洪 兰州 黎平 连云港 连州 连江 林芝 林州 柳州 龙岩 龙口 龙港 龙岗 龙华 娄底 鲁山 吕梁 马鞍山 麻城 梅州 梅河口
孟州 蒙自 牟平 穆棱 宁波 宁德 宁夏 宁乡 宁海 农安 齐河 齐齐哈尔 祁县 祁阳 曲靖 曲阜 荣成 荣昌 沙市 沙坪坝 商丘 商洛
尚志 邵阳 邵武 沈阳 石家庄 石嘴山 石狮 石河子 石景山 舒城 苏州 滕州 唐山 唐河 万宁 万州 万载 温州 温岭 文山 文昌 武汉
武威 武夷山 武安 武进 武穴 武昌 武侯 项城 辛集 徐州 徐汇 徐家汇 许昌 燕郊 阳江 阳泉 阳春 阳朔 应城 余姚 余杭 余干 岳阳
张家口 张家界 张家港 张江 张掖 章丘 郑州 钟祥 周口 朱家角 庄河 邹城 左云""".split())
WORDS = set("""安全 安装 安排 安检 安保 安置 安防 白酒 白班 白银 白板 包装 包车 包厢 包月 包年 包材 边角 常规 常用
常年 常温 柴油 车间 车辆 车位 车票 车费 车险 车贷 成本 成品 成套 成立 成交 成员 成果 程序 程控 储存 储值 储备 单位 单价
单据 单独 单证 单个 单项 党建 党费 党员 董事 段位 方案 方向 方法 方正 方形 方管 房租 房屋 房产 房贷 房间 房顶 费用 费率
封装 封口 封箱 付款 付出 付现 付清 付讫 付费 高速 高铁 高温 高新 高端 高压 高管 高级 高层 高低 顾问 顾客 顾家 关税 关于
关联 关闭 管理 管道 管线 管材 管控 和解 贺卡 贺礼 贺岁 华为 黄金 黄豆 黄油 黄酒 季度 季节 季末 纪念 纪检 简易 简装 江鲜
焦炭 焦煤 焦点 焦化 金额 金属 金融 金税 金蝶 金刚 经费 景观 景区 康复 康师 雷达 雷克 冷冻 冷链 冷却 冷库 冷气 冷藏 李宁
连锁 连接 连续 林业 林木 凌晨 龙门 龙头 龙虾 陆运 陆续 路桥 路灯 路费 路程 路由 路牌 马达 马路 马桶 麦当 毛利 毛重 毛巾
毛坯 毛料 梅林 米面 米线 苗木 苗圃 明细 明年 明文 明确 明示 明码 明显 明天 明日 牛奶 牛肉 牛皮 农民 农村 农业 农药 农机 农产 农副 欧元 欧洲 齐全 钱款 钱柜
全年 全部 全额 全勤 全套 全国 全新 全程 全自 任务 任何 任意 沙发 沙石 沙子 商品 商务 商业 商标 商贸 商场 商旅 尚未 申请
申报 申购 施工 施肥 石油 石材 石料 石膏 石灰 石化 时间 时装 师傅 舒适 司机 司法 汤料 陶瓷 陶土 童装 童鞋 涂料 涂装 万元
万达 万科 万能 王老 卫生 卫浴 卫星 温控 温度 温湿 温室 文具 文件 文化 文印 文档 文创 文员 席位 席梦 夏季 夏装 向下 向银
项目 项下 许可 严重 严格 严控 颜料 颜色 阳光 阳台 易耗 易拉 易碎 应收 应付 应交 应急 应税 应计 应缴 游戏 游泳 于是 余额
余款 余料 余数 余热 查验 查询 查账 占用 占比 章程 钟点 钟表 仲裁 周转 周期 周年 周边 周末 周报 周黑 祝寿 祝贺 宗地 左右 本月 上月 当月 下月 本年
上年 去年 今年 年终 本期 上期 其他 海外 国内 国外 出国 临时 客户 员工 职工 个人 公司 总部 行政 财务 人事 采购 销售 生产 技术 工程 市场
计提 结转 摊销 缴纳 领用 确认 发放 支付 收到 购买 报销 差旅 工资 奖金 补贴 预付 预提 冲销 调整 归还 设备 材料 运输 维修 快递
商誉 范围""".split())
TAIL = re.compile("(?:公司|集团|股份|银行|支行|大学|学院|医院|超市|商行|科技|物流|[费款金税品料票单账厂店部局"
                  "处所院站场区市县省路街镇村机器件车险证书表类型号用者性量额率价利润本收入出存货支汇调工人计])$")
CHUNK = re.compile(r"[\u4e00-\u9fff]+")
DOTTED = re.compile(r"(?<![\u4e00-\u9fff])([\u4e00-\u9fff]{2,})((?:[·•‧・][\u4e00-\u9fff]{2,})+)")
SEVERAL, NEARLY = 3, 0.8
NEAR = max(map(len, f"{_BEFORE} {_AFTER}".split()))      # as far as a word beside a name goes
SUMMARY = 60                                             # letters in a row that may be compared


def _word(x: str) -> bool:
    """An ordinary word, a place or the beginning of one."""
    return any(x[a:b] in WORDS or x[a:b] in PLACES for a, b in ((0, 2), (0, 3), (1, 3))) or bool(
        TAIL.search(x)) or any(p.startswith(x) for p in PLACES if len(p) > len(x))


def is_name(x: str) -> bool:
    """May this be a whole name, by its form?"""
    n = 2 if x[:2] in COMPOUND else 1 if x[:1] in SURNAMES else 0
    if not n or not 1 <= len(x) - n <= 2 or n == 1 and _word(x):
        return False
    return not (len(x) - n == 2 and x[-1] in NEXT or x[0] in VERBS and is_name(x[1:]))


def _by_words(chunk: str) -> str | None:
    """The name in it that stands between such words as go with a person."""
    best = None
    for i in range(len(chunk) - 1):
        for n in (2, 3, 4):
            x, left, right = (chunk[i:i + n], chunk[max(i - NEAR, 0):i],
                              chunk[i + n:i + n + NEAR])
            if (len(x) < n or not is_name(x) or x[0] == "付" and not left      # nearly always "pay"
                    or x[-1] + right[:1] in WORDS or left[-1:] + x[0] in WORDS | PLACES):
                continue
            b, a = BEFORE.search(left), AFTER.match(right)
            if b and a:
                score = ((not left) + (not right) + len(b[0]) + len(a[0]),
                         x[0] in COMMON or x[:2] in COMPOUND, n)
                best = max(best or (score, x), (score, x))
    return best and best[1]


def _by_place(chunks) -> dict[str, str]:
    """{chunk: name}. The same words with different ones in one place, nearly all of which begin
    with a surname: 付…装卸费 with 王芳, 李建国 and 赵敏. Goods and places do so half the time.
    Whoever else stands there is a person as well, also with a rare surname."""
    stand = defaultdict(set)
    chunks = [c for c in chunks if len(c) <= SUMMARY]
    for c in chunks:
        for i in range(len(c) - 1):
            for n in (2, 3):
                if i + n <= len(c) and len(c) > n:
                    stand[c[:i], c[i + n:]].add(c[i:i + n])
    places = {}
    for place, those in stand.items():
        if len(those) < SEVERAL:
            continue
        names = {x for x in those if is_name(x) and (place[0] or x[0] != "付")}
        # 王芳咨 and 李强咨 before 询费, or 师王芳 and 师李强 after 讲, are cut in the wrong place
        if (len(names) >= max(SEVERAL, NEARLY * len(those))
                and len({x[0] for x in names}) > 1 < len({x[-1] for x in names})):
            places[place] = names | {x for x in those if x[-1] not in NEXT and not _word(x)
                                     and x[0] not in VERBS}
    out = {}
    for c in chunks:
        cuts = [(len(names), n, c[i:i + n]) for i in range(len(c) - 1) for n in (2, 3)
                if c[i:i + n] in (names := places.get((c[:i], c[i + n:]), ()))]
        if cuts:
            out[c] = max(cuts)[2]
    return out


def _dotted(m: re.Match) -> str:
    """买买提·艾力, without the words that are written before it and after it."""
    first, rest = m[1], m[2]
    while i := next((i for i in range(min(len(first) - 2, NEAR), 0, -1)
                     if BEFORE.fullmatch(first[:i])), 0):
        first = first[i:]
    at = rest.rindex(rest[0]) + 1
    last = rest[at:]
    n = next((i for i in range(2, len(last)) if AFTER.match(last[i:i + NEAR])), len(last))
    return first + rest[:at] + last[:n]


def named_in(texts) -> dict[str, str]:
    """{name: the first text it stands in} for what looks like a person."""
    found: dict[str, str] = {}
    chunks: dict[str, str] = {}
    for t in texts:
        for m in DOTTED.finditer(t):
            found.setdefault(_dotted(m), t)
        for c in CHUNK.findall(DOTTED.sub(" ", t)):
            chunks.setdefault(c, t)
    names = _by_place(chunks)
    for c, t in chunks.items():
        if name := names.get(c) or _by_words(c):
            found.setdefault(name, t)
    return found
