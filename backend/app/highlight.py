from typing import Optional
from app.models import BoundingRect, Finding, HighlightPosition, Severity, COLOR_BY_SEVERITY
from app.llm_service import FindingDraft
from app.pdf_service import search_rects
from app.redaction_map import RedactionSpan, restore

def color_for(severity: str) -> str:
    try:
        return COLOR_BY_SEVERITY[Severity(severity)]
    except ValueError:
        return "yellow"

def union_rect(rects: list[BoundingRect]) -> BoundingRect:
    """Bounding box enclosing every rect (a multi-line quote spans several rects).
    Using the union rather than rects[0] means the highlight covers all lines, not
    just the first. width/height carry the page dimensions (the scaling basis)."""
    page = rects[0]
    return BoundingRect(
        x1=min(r.x1 for r in rects), y1=min(r.y1 for r in rects),
        x2=max(r.x2 for r in rects), y2=max(r.y2 for r in rects),
        width=page.width, height=page.height, pageNumber=page.pageNumber,
    )

def build_highlight(draft: FindingDraft, pdf_path: str, index: int,
                    spans: Optional[list[RedactionSpan]] = None) -> Finding:
    # The model quotes REDACTED text ([PERSON_1] …) but the PDF holds the original,
    # so restore the quote to original wording before searching. The Finding keeps
    # the redacted quoted_text for display — the restored text is used only to locate.
    search_text = restore(draft.quoted_text, spans) if spans else draft.quoted_text
    rects = search_rects(pdf_path, draft.page, search_text) if search_text else []
    position = None
    if rects:
        bounding = union_rect(rects)
        position = HighlightPosition(
            boundingRect=bounding, rects=rects,
            pageWidth=bounding.width, pageHeight=bounding.height,
        )
    return Finding(
        id=f"f{index}",
        page=draft.page,
        quoted_text=draft.quoted_text,
        category=draft.category,
        severity=Severity(draft.severity) if draft.severity in Severity._value2member_map_ else Severity.medium,
        color=color_for(draft.severity),
        statute_citation=draft.statute_citation,
        statute_id=draft.statute_id,
        explanation=draft.explanation,
        damages_estimate=draft.damages_estimate,
        position=position,
        legal_reasoning=draft.legal_reasoning,
        severity_rationale=draft.severity_rationale,
        recommended_action=draft.recommended_action,
        confidence=draft.confidence,
        statute_quote=draft.statute_quote,
        damages_basis=draft.damages_basis,
    )
