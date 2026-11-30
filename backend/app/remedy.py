"""Deterministic statutory damages.

Where Massachusetts law fixes a remedy (treble the security deposit, up to three
months' rent for quiet-enjoyment or reprisal), we compute it in code from figures
extracted into the document metadata rather than trusting the model's arithmetic.
Statutes without a fixed formula (e.g. c.93A actual damages) return no amount and
the model's estimate stands.
"""
import re
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class Damages:
    amount: Optional[float]
    basis: str


def money(value: Optional[str]) -> Optional[float]:
    """Parse a currency-ish string like '$1,500' or '1500.00' into a float, or None."""
    if not value:
        return None
    cleaned = re.sub(r"[^0-9.]", "", value)
    if not cleaned or cleaned == ".":
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _treble_deposit(inp: dict) -> Optional[Damages]:
    dep = inp.get("security_deposit")
    if not dep:
        return None
    return Damages(3 * dep, "Treble the security deposit under M.G.L. c.186 §15B(6)(e).")


def _three_months_rent(reason: str, cite: str) -> Callable[[dict], Optional[Damages]]:
    def rule(inp: dict) -> Optional[Damages]:
        rent = inp.get("monthly_rent")
        if not rent:
            return None
        return Damages(3 * rent, f"Up to three months' rent for {reason} under {cite}.")
    return rule


# Keyed by statute id (matches Statute.id / the corpus).
_RULES: dict[str, Callable[[dict], Optional[Damages]]] = {
    "186-15B": _treble_deposit,
    "186-14": _three_months_rent("breach of quiet enjoyment", "M.G.L. c.186 §14"),
    "186-18": _three_months_rent("unlawful reprisal", "M.G.L. c.186 §18"),
}


def compute_damages(statute_id: str, inputs: dict) -> Damages:
    """Return the statutory damages for `statute_id` given extracted `inputs`
    (`security_deposit`, `monthly_rent` as floats). Amount is None when no fixed
    remedy applies or the needed input is missing."""
    rule = _RULES.get((statute_id or "").strip())
    if rule is None:
        return Damages(None, "")
    result = rule(inputs)
    return result if result is not None else Damages(None, "")


def is_fixed_remedy(statute_id: str) -> bool:
    """True when `statute_id` has a code-computed (fixed) statutory remedy."""
    return (statute_id or "").strip() in _RULES


def damages_rows(findings: list[dict]) -> list[tuple[str, str, float]]:
    """Rows for the damages table: (issue, citation, amount).

    A fixed statutory remedy (e.g. treble the deposit under c.186 §15B) is awarded
    once per statute, not once per offending clause — two §15B findings in the same
    lease must not double-count 3x the deposit. So findings that share a fixed-remedy
    statute collapse into one row carrying the largest amount; every other finding
    (model-estimated, non-stackable rules don't apply) keeps its own row.

    Accepts plain dicts (persisted results) so older rows without `statute_id` still
    work: those fall back to grouping by citation when a code-computed basis is set."""
    grouped: dict[str, tuple[list[str], str, float]] = {}
    rows: list[tuple[str, str, float]] = []
    for f in findings:
        amount = f.get("damages_estimate") or 0
        if amount <= 0:
            continue
        category = f.get("category") or "Issue"
        citation = f.get("statute_citation") or ""
        sid = (f.get("statute_id") or "").strip()
        key = sid if is_fixed_remedy(sid) else (
            f"cite:{citation}" if not sid and f.get("damages_basis") and citation else "")
        if not key:
            rows.append((category, citation, float(amount)))
            continue
        cats, cite, best = grouped.get(key, ([], citation, 0.0))
        if category not in cats:
            cats.append(category)
        grouped[key] = (cats, cite, max(best, float(amount)))
    for cats, cite, amount in grouped.values():
        rows.append((" / ".join(cats), cite, amount))
    return rows


def total_damages(findings: list[dict]) -> float:
    return sum(amount for _, _, amount in damages_rows(findings))
