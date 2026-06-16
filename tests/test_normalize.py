from unittest.mock import MagicMock, patch

from hermione.ingest.normalize import (
    NormalizedDocument,
    _clean_text,
    _disable_model_progress_bars,
    normalize,
    normalize_email_html,
)


def test_normalize_plain_text():
    raw = b"Hello, this is plain text content."
    result = normalize(raw, "text/plain")
    assert isinstance(result, NormalizedDocument)
    assert "Hello" in result.markdown


def test_normalize_markdown():
    raw = b"# Heading\n\nSome **bold** text."
    result = normalize(raw, "text/markdown")
    assert isinstance(result, NormalizedDocument)
    assert "Heading" in result.markdown
    assert "bold" in result.markdown


def test_normalize_note():
    result = normalize(b"", "text/x-note", note_text="My short note")
    assert isinstance(result, NormalizedDocument)
    assert result.markdown == "My short note"
    assert result.canonical_json is None


def test_normalize_note_without_text():
    result = normalize(b"", "text/x-note")
    assert isinstance(result, NormalizedDocument)
    assert result.markdown == ""
    assert result.canonical_json is None


def test_normalize_unknown_type_falls_back_to_text():
    raw = b"Some content as unknown type"
    result = normalize(raw, "application/octet-stream")
    assert isinstance(result, NormalizedDocument)
    assert "Some content" in result.markdown


def test_normalize_html_returns_no_canonical_json():
    raw = b"<html><body><p>Hello world</p></body></html>"
    result = normalize(raw, "text/html")
    assert isinstance(result, NormalizedDocument)
    assert result.canonical_json is None


def test_normalize_email_html_preserves_message_structure():
    raw = (
        b"<html><body><h1>Project Update</h1><p>Hello <strong>Ada</strong>,</p>"
        b"<p>The review is <em>Friday</em>.</p>"
        b"<ul><li>Bring the proposal</li><li>Confirm owners</li></ul>"
        b"<p><a href='https://example.com/path?utm_source=newsletter'>Read more</a></p>"
        b"</body></html>"
    )

    result = normalize_email_html(raw)

    assert result.markdown.startswith("# Project Update")
    assert "Hello **Ada**," in result.markdown
    assert "The review is _Friday_." in result.markdown
    assert "- Bring the proposal" in result.markdown
    assert "- Confirm owners" in result.markdown
    assert "[Read more](https://example.com/path)" in result.markdown
    assert result.canonical_json is None


def test_normalize_email_html_strips_outlook_conditional_comments():
    raw = (
        b"<html><body>"
        b"<!--[if mso | IE]><table role='presentation'>"
        b"<tr><td>Template</td></tr></table><![endif]-->"
        b"<h1>Thanks for your order</h1>"
        b"<p>Arriving overnight 4 AM - 8 AM</p>"
        b"</body></html>"
    )

    result = normalize_email_html(raw)

    assert "[if mso" not in result.markdown
    assert "role='presentation'" not in result.markdown
    assert "Template" not in result.markdown
    assert "# Thanks for your order" in result.markdown
    assert "Arriving overnight 4 AM - 8 AM" in result.markdown


def test_normalize_email_html_strips_hidden_preheader_noise():
    raw = (
        b"<html><body>"
        b"<div style='display:none;max-height:0;overflow:hidden'>"
        b"Hidden preview text"
        b"</div>"
        b"<p>Ordered: 1 item\xe2\x80\x8b \xe2\x80\x8c \xc2\xad</p>"
        b"<p>Order # 114-1286668-7228249</p>"
        b"</body></html>"
    )

    result = normalize_email_html(raw)

    assert "Hidden preview text" not in result.markdown
    assert "\u200b" not in result.markdown
    assert "\u200c" not in result.markdown
    assert "\u00ad" not in result.markdown
    assert "Ordered: 1 item" in result.markdown
    assert "Order # 114-1286668-7228249" in result.markdown


def test_normalize_email_html_unwraps_tracking_redirect_links():
    raw = (
        b"<html><body>"
        b"<p><a href='https://www.amazon.com/gp/r.html?C=abc&R=track&T=C"
        b"&U=%2Fgp%2Fcss%2Forder-details%3ForderID%3D114-1286668-7228249"
        b"%26ref_%3Dnoise&H=hash'>View or edit order</a></p>"
        b"</body></html>"
    )

    result = normalize_email_html(raw)

    assert (
        "[View or edit order](https://www.amazon.com/gp/css/order-details"
        "?orderID=114-1286668-7228249)"
    ) in result.markdown
    assert "C=abc" not in result.markdown
    assert "ref_" not in result.markdown


def test_normalize_email_html_removes_retail_footer_sections():
    raw = (
        b"<html><body>"
        b"<h2>Thanks for your order</h2>"
        b"<p>Order # 114-1286668-7228249</p>"
        b"<h2>Buy it again</h2>"
        b"<p>Suggested product</p>"
        b"<p>\xc2\xa92025 Amazon.com, Inc.</p>"
        b"<p>By placing your order, you agree to conditions of use.</p>"
        b"</body></html>"
    )

    result = normalize_email_html(raw)

    assert "Order # 114-1286668-7228249" in result.markdown
    assert "Buy it again" not in result.markdown
    assert "Suggested product" not in result.markdown
    assert "Amazon.com, Inc." not in result.markdown
    assert "conditions of use" not in result.markdown


def test_normalize_email_html_repairs_split_currency_text():
    raw = (
        b"<html><body>"
        b"<p><span>$72</span><span>21</span></p>"
        b"<p><span>Total</span><span>$79.68</span></p>"
        b"</body></html>"
    )

    result = normalize_email_html(raw)

    assert "$72.21" in result.markdown
    assert "$7221" not in result.markdown
    assert "Total $79.68" in result.markdown
    assert "Total$79.68" not in result.markdown


def test_clean_text_strips_citation_markers():
    text = "Knowledge graphs [1] are used [22] widely [[2]](#cite_note-2)."
    result = _clean_text(text)
    assert "[1]" not in result
    assert "[22]" not in result
    assert "cite_note" not in result
    assert "Knowledge graphs" in result
    assert "widely" in result


def test_clean_text_strips_edit_links():
    text = "History [edit] of knowledge graphs"
    result = _clean_text(text)
    assert "[edit]" not in result
    assert "History" in result


def test_clean_text_collapses_excess_newlines():
    text = "Paragraph one.\n\n\n\n\nParagraph two."
    result = _clean_text(text)
    assert result == "Paragraph one.\n\nParagraph two."


def test_disable_model_progress_bars_sets_env_and_transformers_hook(monkeypatch):
    monkeypatch.delenv("TQDM_DISABLE", raising=False)
    monkeypatch.delenv("HF_HUB_DISABLE_PROGRESS_BARS", raising=False)
    disable = MagicMock()

    with patch("transformers.utils.logging.disable_progress_bar", disable):
        _disable_model_progress_bars()

    assert disable.call_count == 1
    assert __import__("os").environ["TQDM_DISABLE"] == "1"
    assert __import__("os").environ["HF_HUB_DISABLE_PROGRESS_BARS"] == "1"
