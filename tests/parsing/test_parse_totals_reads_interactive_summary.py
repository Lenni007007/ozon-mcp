"""The current checkout states its figure only in the total widget's summary row."""

from __future__ import annotations

from ozon_mcp.parsing.checkout import parse_totals


def test_parse_totals_reads_interactive_summary() -> None:
    """A live checkout page carries no `summary` block at all.

    Ozon renders the whole-order figure once, as an `interactiveSummary` row
    inside the total widget. Without reading it the totals come back null, and
    place_order — which refuses to submit without a figure to confirm against —
    cannot order anything.
    """
    totals = parse_totals({
        "interactiveActions": {
            "interactiveSummary": [
                {
                    "info": {
                        "text": "2\u202f373\u202f₽",
                        "textColor": "textPrimary",
                    },
                    "common": {"action": {"link": "/modal/totalExpanded"}},
                }
            ]
        },
        "progressBar": {"title": {"text": "Создаем заказ"}},
    })
    assert totals.total == "2 373 ₽"
    assert totals.order_total == "2 373 ₽"


def test_parse_totals_prefers_the_rendered_summary_over_nothing() -> None:
    """With both shapes present, `summary` still wins: it also carries the rows."""
    totals = parse_totals({
        "summary": {
            "footer": {"title": "Итого", "price": "1 000 ₽ сегодня"},
            "prices": [
                {"left": {"title": "Товары (1)"}, "right": {"price": "1 000 ₽"}},
            ],
        },
        "interactiveActions": {
            "interactiveSummary": [{"info": {"text": "9 999 ₽"}}],
        },
    })
    assert totals.total == "1 000 ₽ сегодня"
    assert totals.rows[0].value == "1 000 ₽"
