"""md_safe: dollar signs must not switch Streamlit markdown into math mode."""

from careerpilot.ui_text import md_safe


def test_dollars_are_escaped():
    assert md_safe("$80,000–$100,000") == "\\$80,000–\\$100,000"


def test_already_escaped_text_is_not_double_escaped():
    assert md_safe("\\$5") == "\\$5"


def test_text_without_dollars_is_unchanged():
    assert md_safe("Remote · Mid-level") == "Remote · Mid-level"
