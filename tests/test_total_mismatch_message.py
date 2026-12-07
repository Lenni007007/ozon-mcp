"""A refused confirmation must say how much the figure moved, not just the two numbers."""

from __future__ import annotations

from ozon_mcp.errors import TotalMismatchError, _difference


def test_mismatch_message_states_the_difference() -> None:
    """«Дороже на 159 ₽» is what a person acts on; two bare figures are arithmetic homework."""
    error = TotalMismatchError("2 373 ₽", "2 532 ₽")
    message = str(error)
    assert "дороже на 159 ₽" in message
    assert "Nothing was ordered" in message


def test_mismatch_message_says_cheaper() -> None:
    assert "дешевле на 1\u202f000 ₽" in str(TotalMismatchError("3 783 ₽", "2 783 ₽"))


def test_difference_survives_a_reformatted_figure() -> None:
    """Ozon prints the same money with non-breaking spaces or a "сегодня" suffix."""
    assert _difference("2373 ₽", "2\u202f373 ₽ сегодня") == "same figure, different wording"


def test_difference_without_a_figure_admits_it_does_not_know() -> None:
    assert _difference("2 373 ₽", None) == "the composition changed"
