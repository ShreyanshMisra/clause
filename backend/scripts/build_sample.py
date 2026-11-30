"""Build the instant "Try a sample lease" demo served statically by the frontend.

Writes `frontend/public/sample/lease.pdf` (a FICTIONAL Massachusetts residential
lease with deliberately problematic clauses) and `frontend/public/sample/result.json`
(the analysis the results page renders), so visitors can explore the split-screen
highlight view with no cold start, login, or API spend.

    python -m scripts.build_sample            # curated findings (no API key needed)
    python -m scripts.build_sample --live     # run the real pipeline (needs GEMINI_API_KEY)

Either way the result goes through the production code paths: on-server PII
redaction of the generated PDF, corpus-grounded citations and statute quotes,
deterministic statutory damages from the extracted metadata, and PDF coordinate
resolution for every highlight.
"""
import argparse
import json
import sys
from pathlib import Path

import fitz  # PyMuPDF

from app.analysis import _apply_statutory_damages, build_result
from app.highlight import build_highlight
from app.llm_service import FindingDraft
from app.models import DeidentificationSummary, Metadata, Parties
from app.pii_service import redact
from app.seed_statutes import load_corpus

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend" / "public" / "sample"

# All parties, addresses and contact details below are invented.
TITLE = "RESIDENTIAL LEASE AGREEMENT (FICTIONAL SAMPLE)"
PAGES = [
    [
        ("1. PARTIES", "This Lease is made between Harborview Rental Group LLC (\"Landlord\"), "
         "c/o property manager Dana Whitfield, 410 Atlantic Avenue, Boston, MA 02110, phone "
         "(617) 555-0142, and Jordan Ellery (\"Tenant\"), email jordan.ellery@example.com."),
        ("2. PREMISES", "Landlord leases to Tenant the apartment at 27 Larchmont Street, Apt 3, "
         "Somerville, MA 02143 (the \"Premises\")."),
        ("3. TERM", "The term of this Lease is twelve (12) months, beginning September 1, 2026 "
         "and ending August 31, 2027."),
        ("4. RENT", "Tenant shall pay monthly rent of $2,400, due on the first day of each month."),
        ("5. SECURITY DEPOSIT", "At signing, Tenant shall pay first month's rent, last month's "
         "rent, and a security deposit of $4,800, equal to two months' rent. The security "
         "deposit is non-refundable if Tenant vacates the Premises before the end of the term."),
        ("6. BROKER FEE", "Tenant shall pay the broker fee of the leasing agent engaged by "
         "Landlord, equal to one month's rent, before receiving keys."),
    ],
    [
        ("7. CONDITION AND REPAIRS", "Tenant accepts the Premises AS IS. Tenant waives the "
         "warranty of habitability and is solely responsible for all repairs to the Premises, "
         "including plumbing, hot water, and the heating system, regardless of cause."),
        ("8. HEAT", "From September 15 through May 31, Landlord shall supply heat sufficient to "
         "keep every habitable room at not less than 68 degrees Fahrenheit during the day."),
        ("9. DEFAULT", "Tenant waives any notice to quit. If rent is more than ten (10) days "
         "late, Landlord may change the locks and remove Tenant's belongings from the Premises "
         "without further notice or court order."),
        ("10. LIABILITY", "Landlord shall not be liable for any injury, loss or damage to Tenant "
         "or Tenant's property, even if caused by the negligence of Landlord or its agents."),
        ("11. ENTIRE AGREEMENT", "This Lease is the entire agreement of the parties and is "
         "governed by the laws of the Commonwealth of Massachusetts."),
    ],
]

METADATA = Metadata(
    parties=Parties(landlord="Harborview Rental Group LLC", tenant="Jordan Ellery",
                    property="27 Larchmont Street, Apt 3, Somerville, MA 02143"),
    monthlyRent="$2,400", leaseTerm="12 months (Sep 1, 2026 – Aug 31, 2027)",
    securityDeposit="$4,800")

# Curated findings, written the way the adjudication prompt asks for them. Quotes
# are verbatim from the generated PDF; citations and statute text come from the
# corpus at build time (never hand-typed), exactly as in production.
CURATED = [
    dict(page=1, statute_id="186-15B", severity="illegal", category="Excessive security deposit",
         quoted_text="a security deposit of $4,800, equal to two months' rent",
         explanation="Massachusetts caps a security deposit at one month's rent. This lease "
                     "asks for two.",
         legal_reasoning="c.186 §15B(1)(b) limits upfront charges to first and last month's "
                         "rent, a deposit of no more than one month's rent, and a lock fee. A "
                         "$4,800 deposit on $2,400 rent exceeds that cap.",
         severity_rationale="Collecting more than the statutory maximum is unlawful outright.",
         recommended_action="Ask for the excess $2,400 back in writing; keep proof of payment.",
         confidence=0.95),
    dict(page=1, statute_id="186-15B", severity="illegal", category="Deposit forfeiture clause",
         quoted_text="The security deposit is non-refundable if Tenant vacates the Premises "
                     "before the end of the term.",
         explanation="A clause forfeiting the deposit is void, and using one exposes the "
                     "landlord to treble damages.",
         legal_reasoning="§15B(7) makes a lease provision forfeiting the deposit unenforceable "
                         "and §15B(6)(e) imposes liability for three times the deposit.",
         severity_rationale="An express forfeiture clause triggers the statute's penalty.",
         recommended_action="Do not rely on this clause; demand the deposit be held in a "
                            "separate interest-bearing account with a bank receipt.",
         confidence=0.9),
    dict(page=1, statute_id="broker-fee-2025", severity="illegal", category="Landlord's broker fee",
         quoted_text="Tenant shall pay the broker fee of the leasing agent engaged by Landlord",
         explanation="Since August 1, 2025, a tenant can't be charged a broker fee for a "
                     "broker the landlord hired.",
         legal_reasoning="The 2025 broker-fee law lets a landlord pass a broker fee to a tenant "
                         "only when the tenant hired the broker; here the landlord engaged the agent.",
         severity_rationale="Shifting a landlord-hired broker's fee is prohibited and actionable "
                            "under c.93A.",
         recommended_action="Refuse to pay, or request a refund if already paid.",
         confidence=0.9, damages_estimate=2400.0),
    dict(page=2, statute_id="case-hemingway", severity="illegal",
         category="Waiver of habitability",
         quoted_text="Tenant waives the warranty of habitability and is solely responsible for "
                     "all repairs to the Premises",
         explanation="Every Massachusetts lease includes a warranty of habitability that can't "
                     "be waived; the landlord must keep the unit fit to live in.",
         legal_reasoning="Under Boston Housing Authority v. Hemingway, an 'as is' clause or a "
                         "waiver of habitability is void, so repair duties for heat, hot water "
                         "and plumbing remain with the landlord.",
         severity_rationale="It purports to strip a non-waivable protection.",
         recommended_action="Report serious conditions to the local board of health; you may "
                            "withhold rent or repair-and-deduct only after following the rules.",
         confidence=0.9),
    dict(page=2, statute_id="105CMR-410.180", severity="favorable", category="Heat requirement",
         quoted_text="Landlord shall supply heat sufficient to keep every habitable room at not "
                     "less than 68 degrees Fahrenheit",
         explanation="This tracks the State Sanitary Code's heating-season minimum. Good for you.",
         legal_reasoning="105 CMR 410.180 requires at least 68°F by day from Sept 15 to May 31; "
                         "the clause restates that duty.",
         severity_rationale="It confirms an existing legal protection.",
         recommended_action="Keep a temperature log if the heat ever falls short.",
         confidence=0.85),
    dict(page=2, statute_id="186-15A", severity="illegal", category="Waiver of notice to quit",
         quoted_text="Tenant waives any notice to quit.",
         explanation="You can't sign away the 14-day notice to quit required before an "
                     "eviction for nonpayment.",
         legal_reasoning="c.186 §15A voids any lease term waiving the §11 or §12 notices, by "
                         "any words whatsoever.",
         severity_rationale="Void statutory-notice waiver.",
         recommended_action="Know that the landlord still must serve a proper notice and go to court.",
         confidence=0.95),
    dict(page=2, statute_id="184-18", severity="illegal", category="Self-help eviction",
         quoted_text="Landlord may change the locks and remove Tenant's belongings from the "
                     "Premises without further notice or court order.",
         explanation="Lockouts are illegal in Massachusetts; only a court can remove a tenant.",
         legal_reasoning="c.184 §18 bars recovering possession except through court process; a "
                         "lease clause authorizing re-entry without process is void.",
         severity_rationale="Authorizes conduct the statute expressly forbids.",
         recommended_action="If locked out, call the police and seek an emergency court order.",
         confidence=0.95),
    dict(page=2, statute_id="186-15", severity="high", category="Negligence liability waiver",
         quoted_text="Landlord shall not be liable for any injury, loss or damage to Tenant or "
                     "Tenant's property, even if caused by the negligence of Landlord",
         explanation="A landlord can't contract out of liability for its own negligence in a "
                     "residential lease.",
         legal_reasoning="c.186 §15 voids provisions by which a tenant waives legal rights and "
                         "remedies, including claims for the landlord's negligence.",
         severity_rationale="Unenforceable, but signals a landlord who may resist claims.",
         recommended_action="Keep renter's insurance and document any damage promptly.",
         confidence=0.85),
]


def write_pdf(path: Path) -> None:
    doc = fitz.open()
    for i, sections in enumerate(PAGES):
        page = doc.new_page(width=612, height=792)
        y = 72.0
        if i == 0:
            page.insert_text((72, y), TITLE, fontname="hebo", fontsize=13)
            y += 30
        for heading, body in sections:
            page.insert_text((72, y), heading, fontname="hebo", fontsize=10.5)
            y += 6
            rect = fitz.Rect(72, y, 540, y + 120)
            spare = page.insert_textbox(rect, body, fontname="helv", fontsize=10.5, lineheight=1.35)
            y = rect.y1 - spare + 16
        page.insert_text((72, 760), f"Page {i + 1} of {len(PAGES)}  ·  Fictional sample for "
                         "demonstration only", fontname="helv", fontsize=8, color=(0.45, 0.45, 0.45))
    doc.save(path)
    doc.close()


def curated_drafts() -> list[FindingDraft]:
    corpus = {c["id"]: c for c in load_corpus()}
    drafts = []
    for f in CURATED:
        st = corpus[f["statute_id"]]
        drafts.append(FindingDraft(
            quoted_text=f["quoted_text"], page=f["page"], category=f["category"],
            severity=f["severity"],
            statute_citation=st.get("citation") or f"M.G.L. c.{st['chapter']} § {st['section']}",
            explanation=f["explanation"], damages_estimate=f.get("damages_estimate"),
            statute_id=st["id"], legal_reasoning=f["legal_reasoning"],
            severity_rationale=f["severity_rationale"],
            recommended_action=f["recommended_action"], confidence=f["confidence"],
            statute_quote=st["text"],
            damages_basis=("Up to treble damages under M.G.L. c.93A for an improperly charged "
                           "broker fee; shown at the fee amount." if f["statute_id"] == "broker-fee-2025" else "")))
    _apply_statutory_damages(drafts, METADATA)
    return drafts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="run the real Gemini pipeline")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    pdf = OUT / "lease.pdf"
    write_pdf(pdf)

    doc = fitz.open(pdf)
    texts = [p.get_text("text") for p in doc]
    doc.close()
    shared: dict = {}
    reds = [redact(t, shared) for t in texts]
    spans = [r.spans for r in reds]
    summary: dict[str, int] = {}
    for r in reds:
        for k, v in r.summary.items():
            summary[k] = summary.get(k, 0) + v

    if args.live:
        from dotenv import load_dotenv
        load_dotenv(ROOT / "backend" / ".env")
        from app.bootstrap import seed_local_if_needed
        from app.analysis import analyze_document
        from app.jobs import JobRegistry
        from app.main import _build_services
        from app.vector_store import LocalVectorStore
        llm, embedder = _build_services()
        store = LocalVectorStore()
        seed_local_if_needed(store, embedder)
        md = llm.extract_metadata("\n".join(r.redacted_text for r in reds))
        reg = JobRegistry(); reg.create("sample")
        result = analyze_document("sample", str(pdf), [r.redacted_text for r in reds], llm,
                                  embedder, store, reg, metadata=md, redaction_spans=spans)
        metadata = METADATA  # display the known-good parties for the fictional lease
    else:
        drafts = curated_drafts()
        highlights = [build_highlight(d, str(pdf), i, spans[d.page - 1])
                      for i, d in enumerate(drafts)]
        result = build_result("sample", highlights)
        metadata = METADATA

    result.documentMetadata = metadata
    result.deidentificationSummary = DeidentificationSummary(
        redactedEntities=summary, totalRedacted=sum(summary.values()))
    missing = [h.category for h in result.highlights if h.position is None]
    if missing and not args.live:
        sys.exit(f"Could not locate highlight text in the PDF for: {missing}")
    (OUT / "result.json").write_text(json.dumps(result.model_dump(), indent=1) + "\n")
    s = result.analysisSummary
    print(f"Wrote {pdf.relative_to(ROOT)} and result.json: {s.issuesFound} issues, "
          f"risk {s.overallRisk}, recovery {s.estimatedRecovery}, PII redacted {summary}")


if __name__ == "__main__":
    main()
