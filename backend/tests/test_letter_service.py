import pytest
from app.letter_service import (build_letter_html, build_report_html, render_letter_pdf,
                                _blocking_url_fetcher)

def test_render_letter_returns_pdf_bytes():
    pdf = render_letter_pdf("<p>Dear Landlord, please return my deposit.</p>",
                            title="Demand Letter")
    assert pdf[:4] == b"%PDF"
    assert len(pdf) > 500

def test_damages_table_renders_rows_and_total():
    html = build_letter_html(
        "<p>body</p>", title="Demand Letter",
        damages_rows=[("Security deposit", "M.G.L. c.186 § 15B", 4500.0),
                      ("Quiet enjoyment", "M.G.L. c.186 § 14", 6000.0)])
    assert "Statutory damages" in html
    assert "$4,500" in html and "$6,000" in html
    assert "Total demanded" in html and "$10,500" in html

def test_no_damages_table_when_no_rows():
    html = build_letter_html("<p>body</p>", damages_rows=[])
    assert "Statutory damages" not in html

def test_damages_table_escapes_cell_values():
    html = build_letter_html("<p>b</p>", damages_rows=[("<script>", "cite", 100.0)])
    assert "<script>" not in html and "&lt;script&gt;" in html

def test_report_html_renders_findings_and_escapes():
    html = build_report_html([
        {"category": "Deposit", "severity": "illegal", "statute_citation": "M.G.L. c.186 § 15B",
         "explanation": "forfeiture clause", "legal_reasoning": "violates 15B",
         "recommended_action": "demand return"},
    ], damages_rows=[("Deposit", "M.G.L. c.186 § 15B", 4500.0)])
    assert "Deposit" in html and "forfeiture clause" in html
    assert "demand return" in html and "$4,500" in html

def test_report_html_escapes_model_values():
    html = build_report_html([{"category": "<script>", "severity": "x", "explanation": "e"}])
    assert "<script>" not in html and "&lt;script&gt;" in html

def test_report_html_empty_findings():
    html = build_report_html([])
    assert "No issues were flagged" in html

def test_url_fetcher_blocks_file_and_http():
    with pytest.raises(ValueError):
        _blocking_url_fetcher("file:///etc/passwd")
    with pytest.raises(ValueError):
        _blocking_url_fetcher("http://169.254.169.254/latest/meta-data/")

def test_render_letter_strips_dangerous_tags_and_survives_braces():
    # Untrusted body with a script tag, a local-file image, and literal braces.
    body = '<p>hi {not_a_placeholder}</p><script>alert(1)</script>' \
           '<img src="file:///etc/passwd">'
    pdf = render_letter_pdf(body, title="<b>x</b>")
    assert pdf[:4] == b"%PDF"


def test_letter_sanitizer_is_an_allowlist():
    from app.letter_service import sanitize_letter_html
    out = sanitize_letter_html('<p onclick="x()">Hi <a href="http://evil">link</a>'
                               '<img src="file:///etc/passwd"><svg><script>alert(1)</script></svg>'
                               '<style>body{}</style><strong>firm</strong></p>')
    assert "<p>" in out and "<strong>firm</strong>" in out
    for bad in ("onclick", "href", "<img", "<svg", "<script", "alert", "<style", "<a"):
        assert bad not in out
