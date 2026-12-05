"""Tests for AI Markdown output formatting normalization."""

from nova_study.ai.response_validator import (
    normalize_ai_markdown,
    validate_quiz_payload,
    validate_tutor_payload,
)


def test_normalize_ai_markdown_unescapes_prose_newlines_and_preserves_code_and_math():
    raw = (
        "**Computational Models in AI**\\n\\n"
        "- **Definition**: A computational model processes inputs.\\n"
        "- **Why they matter**: Scales learning.\\n"
        "Formula: $a \\neq b$ and $\\nabla f(x)$\\n\\n"
        "```python\n"
        'msg = "line1\\nline2"\n'
        "```"
    )
    cleaned = normalize_ai_markdown(raw)

    assert "**Computational Models in AI**\n\n- **Definition**" in cleaned
    assert "\\n- **Why they matter**" not in cleaned
    assert "\n- **Why they matter**" in cleaned
    # LaTeX commands and code string escapes must remain intact
    assert "$a \\neq b$" in cleaned
    assert "$\\nabla f(x)$" in cleaned
    assert 'msg = "line1\\nline2"' in cleaned


def test_validate_tutor_payload_normalizes_answer_and_followups():
    payload = validate_tutor_payload(
        {
            "answer": "**Topic**\\n\\n- Point one\\n- Point two",
            "suggested_followups": ["Compare A and B\\nwith an example"],
        }
    )
    assert payload.answer == "**Topic**\n\n- Point one\n- Point two"
    assert payload.suggested_followups == ["Compare A and B\nwith an example"]


def test_validate_quiz_payload_accepts_a_top_level_question_list():
    payload = validate_quiz_payload(
        [
            {
                "prompt": "What do mitochondria produce?",
                "correct_answer": "ATP",
            }
        ]
    )

    assert payload.title == "Study Quiz"
    assert payload.questions[0].prompt == "What do mitochondria produce?"
