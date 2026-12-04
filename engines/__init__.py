"""AuditScope calculation engines (pure functions, unit-testable, no UI/DB deps)."""
from .materiality import compute_materiality
from .component_scoping import score_components
from .account_scoping import score_accounts
from .hashing import generate_transaction_hash, add_hashes, duplicate_hash_groups
from .sampling import select_samples
from .alert_review import (STATUSES as REVIEW_STATUSES, merge_reviews,
                           alerts_for_sampling, review_summary)
from .fuzzy_match import (DEFAULT_FUZZY, find_candidates, link_groups,
                          expand_tests_with_links)
from .sampling_history import compare_runs
from .mus import plan_sample, select_mus, evaluate_mus, RELIABILITY_FACTORS
from .rescope import (apply_adjustments, benchmark_delta, compare_scopes,
                      revised_materiality_inputs)
from .anomaly import DEFAULT_ANOMALY, score_anomalies, anomaly_alerts
from .dashboard import build_dashboard, snapshot
from .materiality_compare import compare_versions, pm_drivers, version_impact
from .red_flags import (detect_red_flags, transaction_risk_scores, alert_summary,
                        DEFAULT_RULES)
from .evidence_reuse import (DEFAULT_ASSERTION_REQUIREMENTS, ASSERTIONS,
                             normalize_assertion, required_assertions,
                             requirements_from_rows, assess_reuse, own_testing_status,
                             assess_samples, reuse_summary)

__all__ = [
    "compute_materiality", "score_components", "score_accounts",
    "generate_transaction_hash", "add_hashes", "duplicate_hash_groups",
    "select_samples",
    "DEFAULT_ASSERTION_REQUIREMENTS", "ASSERTIONS", "normalize_assertion",
    "required_assertions", "requirements_from_rows", "assess_reuse",
    "own_testing_status", "assess_samples", "reuse_summary",
    "detect_red_flags", "transaction_risk_scores", "alert_summary", "DEFAULT_RULES",
    "REVIEW_STATUSES", "merge_reviews", "alerts_for_sampling", "review_summary",
    "DEFAULT_FUZZY", "find_candidates", "link_groups", "expand_tests_with_links",
    "compare_runs", "apply_adjustments", "benchmark_delta", "compare_scopes",
    "revised_materiality_inputs", "plan_sample", "select_mus", "evaluate_mus",
    "RELIABILITY_FACTORS", "DEFAULT_ANOMALY", "score_anomalies", "anomaly_alerts",
    "build_dashboard", "snapshot", "compare_versions", "pm_drivers", "version_impact",
]
