import pytest
from pydantic import ValidationError

from app.policies.model import Context, Evaluator, PolicyDoc, Rule, Thresholds, starter_policy
from app.risk import engine as risk
from app.tokenization.engine import generalize


def ev(*rules, ctx=None, **kw):
    return Evaluator(PolicyDoc(rules=list(rules), **kw), ctx or Context("Retail", {"ANALYST"}, "MONTHLY_REPORT", "builtin"))


def test_weights_total_100():
    assert sum(risk.WEIGHTS.values()) == pytest.approx(1)


@pytest.mark.parametrize("score,external,decision,status", [
    (0, False, "ALLOW", "APPROVED"), (19.9, False, "ALLOW", "APPROVED"), (20, False, "ALLOW_WITH_CONTROLS", "APPROVED"), (40, False, "REVIEW", "REVIEW"),
    (60, True, "BLOCK", "BLOCKED"), (60, False, "REVIEW", "REVIEW"), (80, False, "CRITICAL_BLOCK", "BLOCKED")])
def test_decision_matrix(score, external, decision, status):
    assert risk.matrix(score, Thresholds(), external) == (decision, status)


def test_reduction():
    assert risk.reduction(92, 28) == 69.6 and risk.reduction(0, 0) is None


def test_mandatory_rule_beats_a_more_specific_one():
    e = ev(Rule(id="1", entity_type="PERSON", action="TOKENIZE", mandatory=True), Rule(id="2", field="customer_name", action="RETAIN"))
    assert e.decide("customer_name", "PERSON").action == "TOKENIZE"


def test_credentials_can_never_be_kept():
    assert ev(Rule(id="1", field="note", action="RETAIN")).decide("note", "PASSWORD").action == "BLOCK"
    with pytest.raises(ValidationError):
        Rule(id="x", entity_type="PASSWORD", action="RETAIN")
    with pytest.raises(ValidationError):
        PolicyDoc(default_actions=["RETAIN"] * 5)


def test_keeping_a_field_does_not_keep_what_is_written_in_it():
    e = ev(Rule(id="1", field="notes", action="RETAIN"))
    assert e.decide("notes", None).action == "RETAIN" and e.decide("notes", "ACCOUNT_NUMBER", embedded=True).action == "TOKENIZE"


def test_rule_conditions():
    r = Rule(id="1", entity_type="AMOUNT", action="REDACT", departments=["Corporate"])
    assert ev(r).decide("balance", "AMOUNT").action == "TOKENIZE"
    assert ev(r, ctx=Context("Corporate", set(), "x", "builtin")).decide("balance", "AMOUNT").action == "REDACT"


def test_starter_policy_matches_the_specification():
    e = Evaluator(starter_policy(), Context("", {"ANALYST"}, "MONTHLY_REPORT", "builtin"))
    want = {"PERSON": "TOKENIZE", "ACCOUNT_NUMBER": "TOKENIZE", "AMOUNT": "RETAIN", "LOCATION": "RETAIN", "NATIONAL_ID": "REDACT", "PASSWORD": "BLOCK", "DATE": "GENERALIZE"}
    assert {k: e.decide(None, k).action for k in want} == want


@pytest.mark.parametrize("v,how,etype,out", [("2026-03-14", "month", "DATE", "2026-03"), ("14/03/2026", "month", "DATE", "2026-03"), ("03/04/2026", "month", "DATE", "2026"),
                                             ("1988-04-12", "decade", "DATE_OF_BIRTH", "1980s"), (4523, "range", "AMOUNT", "4000-4999"), (37, "range", "AGE", "30-39"), ("soon", "month", "DATE", "[generalised]")])
def test_generalize(v, how, etype, out):
    assert generalize(v, how, etype) == out


def test_linkability_sees_unique_combinations():
    rows = [{"city": "A", "age": i // 2} for i in range(10)]
    assert risk.linkability([rows], {"*.city"}) == 0 and risk.linkability([rows], {"*.city", "*.age"}) == 0
    rows[0]["age"] = 99
    assert risk.linkability([rows], {"*.city", "*.age"}) == pytest.approx(.2)
