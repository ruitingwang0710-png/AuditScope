"""Client account -> reference account suggestions. Never auto-confirmed."""
import intake
from engines import coa_mapping
from engines.coa_mapping import SCORES


def _idx():
    return intake.reference()[1]


def _best(code, name, **kw):
    c = coa_mapping.suggest({"account_code": code, "account_name": name}, _idx(), **kw)
    return c[0] if c else None


def test_code_and_name_agree():
    b = _best("1002", "银行存款")
    assert (b["std_id"], b["method"], b["score"]) == ("1002", "code+name", SCORES["code+name"])
    assert b["fs_line"] == "货币资金"


def test_old_or_industry_names_map_by_synonym():
    for code, name, std in [("6001", "产品销售收入", "6001"), ("6401", "产品销售成本", "6401"),
                            ("6601", "营业费用", "6601"), ("1405", "产成品", "1405")]:
        b = _best(code, name)
        assert b["std_id"] == std, name
        assert b["score"] >= SCORES["synonym"]


def test_english_names_from_foreign_systems():
    assert _best("121000", "Trade receivables")["std_id"] == "1122"
    assert _best("219000", "Accrued liabilities")["std_id"] == "2241"
    assert _best("610000", "Administrative expenses")["std_id"] == "6602"


def test_current_standard_accounts_without_a_code():
    b = _best("2205", "合同负债")
    assert b["std_id"] == "N-合同负债" and b["fs_line"] == "合同负债"
    assert _best("660203", "研发费用")["fs_line"] == "研发费用"


def test_code_only_match_needs_confirmation_and_scores_lower():
    b = _best("1002", "资金账户XYZ")
    assert b["std_id"] == "1002" and b["method"] == "code only"
    assert b["score"] == SCORES["code only"] < SCORES["synonym"]


def test_history_and_peer_mappings_rank_first():
    nn = coa_mapping.norm_name("往来款-集团")
    assert _best("9999", "往来款-集团", history={("9999", nn): "2241"})["method"] == "history"
    assert _best("9999", "往来款-集团", peers={nn: "1221"})["std_id"] == "1221"


def test_unknown_account_returns_fuzzy_or_nothing():
    c = coa_mapping.suggest({"account_code": "ZZ", "account_name": "完全无关的名称"}, _idx())
    assert all(x["method"] == "fuzzy" and x["score"] < SCORES["synonym"] for x in c)


def test_children_inherit_and_own_mapping_wins():
    lines = [{"account_code": "6602"}, {"account_code": "660201", "parent_code": "6602"},
             {"account_code": "660202", "parent_code": "6602"},
             {"account_code": "1122"}, {"account_code": "1122", "auxiliary": "客户A",
                                        "parent_code": "1122"}]
    mapped = {"6602": {"std_id": "6602", "status": "Confirmed"},
              "660201": {"std_id": "N-研发费用", "status": "Suggested"},
              "1122": {"std_id": "1122", "status": "Confirmed"}}
    eff = coa_mapping.effective_mappings(lines, mapped)
    assert eff["660202"]["std_id"] == "6602"
    assert eff["660202"]["effective_status"] == coa_mapping.INHERITED
    assert eff["660201"]["std_id"] == "N-研发费用"
    assert eff["1122"]["std_id"] == "1122"


def test_unmapped_parent_leaves_children_unmapped():
    lines = [{"account_code": "9001"}, {"account_code": "900101", "parent_code": "9001"}]
    eff = coa_mapping.effective_mappings(lines, {"9001": {"std_id": None,
                                                          "status": "Unmapped"}})
    assert eff["900101"]["effective_status"] == coa_mapping.UNMAPPED
