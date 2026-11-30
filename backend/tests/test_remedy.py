from app.remedy import compute_damages, money


def test_treble_deposit_under_15b():
    d = compute_damages("186-15B", {"security_deposit": 1500.0, "monthly_rent": 2000.0})
    assert d.amount == 4500.0
    assert "treble" in d.basis.lower()


def test_quiet_enjoyment_three_months_rent_under_186_14():
    d = compute_damages("186-14", {"security_deposit": 1500.0, "monthly_rent": 2000.0})
    assert d.amount == 6000.0
    assert "quiet enjoyment" in d.basis.lower()


def test_reprisal_three_months_rent_under_186_18():
    d = compute_damages("186-18", {"monthly_rent": 2000.0})
    assert d.amount == 6000.0


def test_unknown_statute_returns_none():
    assert compute_damages("93A-9", {"monthly_rent": 2000.0}).amount is None
    assert compute_damages("999", {}).amount is None


def test_missing_input_returns_none():
    assert compute_damages("186-15B", {}).amount is None
    assert compute_damages("186-14", {"security_deposit": 1500.0}).amount is None


def test_money_parses_currency_strings():
    assert money("$1,500") == 1500.0
    assert money("2000.50") == 2000.50
    assert money("") is None
    assert money(None) is None
    assert money("no digits") is None


def test_fixed_statutory_remedy_counted_once_per_statute():
    """Two c.186 §15B findings must not double-count treble the deposit."""
    from app.remedy import damages_rows, total_damages
    findings = [
        {"category": "Deposit forfeiture", "statute_id": "186-15B",
         "statute_citation": "M.G.L. c.186 § 15B", "damages_estimate": 4500.0},
        {"category": "Deposit not escrowed", "statute_id": "186-15B",
         "statute_citation": "M.G.L. c.186 § 15B", "damages_estimate": 4500.0},
        {"category": "Unfair fee", "statute_id": "93A-2",
         "statute_citation": "M.G.L. c.93A § 2", "damages_estimate": 200.0},
        {"category": "Retaliation", "statute_id": "186-18",
         "statute_citation": "M.G.L. c.186 § 18", "damages_estimate": 6000.0},
        {"category": "No remedy", "statute_id": "186-15B", "damages_estimate": None},
    ]
    rows = damages_rows(findings)
    assert total_damages(findings) == 4500 + 200 + 6000
    deposit = [r for r in rows if "15B" in r[1]]
    assert len(deposit) == 1
    assert deposit[0][0] == "Deposit forfeiture / Deposit not escrowed"


def test_legacy_findings_without_statute_id_group_by_citation():
    from app.remedy import total_damages
    legacy = [{"category": "A", "statute_citation": "M.G.L. c.186 § 15B",
               "damages_estimate": 4500.0, "damages_basis": "Treble the deposit"}] * 2
    assert total_damages(legacy) == 4500
