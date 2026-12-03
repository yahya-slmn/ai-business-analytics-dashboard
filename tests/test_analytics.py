"""Tests for the anomaly and insight rules in analytics.py.

Run from the repository root:  python -m pytest
"""
import pandas as pd
import pytest

import analytics

# Sorted: 10 12 14 16 18 20 22 24 100 (9 values).
# With pandas' default linear quantiles: Q1 = 14, Q3 = 22, IQR = 8.
KNOWN_SERIES = pd.Series([10, 12, 14, 16, 18, 20, 22, 24, 100], dtype=float)


def test_fences_are_1_5_iqr_beyond_the_quartiles_on_a_known_series():
    """Low fence = Q1 - 1.5 * IQR = 14 - 12 = 2; high fence = Q3 + 1.5 * IQR = 22 + 12 = 34.

    Fails on the old rule because that rule used mean +/- 1.5 standard deviations
    (about -15.8 and 68.3 on this series), not the IQR fences.
    """
    low, high = analytics.anomaly_fences(KNOWN_SERIES)

    assert low == pytest.approx(2.0)
    assert high == pytest.approx(34.0)

    flagged = analytics.find_anomalies(pd.DataFrame({"Sales": KNOWN_SERIES}), "Sales")
    assert flagged["Sales"].tolist() == [100.0]


def test_flat_data_has_no_anomalies():
    """Every value is the same, so IQR = 0 and no value lies outside the fences."""
    flat = pd.DataFrame({"Sales": [500.0] * 30})

    assert analytics.find_anomalies(flat, "Sales").empty


@pytest.mark.parametrize(
    "value, expected",
    [
        (-8_140, "-$8.14K"),
        (-1_500_000, "-$1.50M"),
        (-2_000_000_000, "-$2.00B"),
        (-250, "-$250"),
        (-0.4, "$0"),
        (8_140, "$8.14K"),
        (250, "$250"),
    ],
)
def test_negative_amounts_put_the_minus_sign_before_the_dollar(value, expected):
    """A negative limit reads "-$8.14K", not "$-8.14K"; a value that rounds to $0 has no sign."""
    assert analytics.format_number(value) == expected


def test_insight_sentence_for_a_rising_series():
    """First month 100, last month 200: a 100% increase."""
    sentence = analytics.trend_insight(pd.Series([100.0, 150.0, 200.0]), "sales")

    assert sentence == "Sales increased by 100.00% during the selected period."


def test_insight_sentence_for_a_falling_series():
    """First month 200, last month 100: a 50% decrease."""
    sentence = analytics.trend_insight(pd.Series([200.0, 150.0, 100.0]), "sales")

    assert sentence == "Sales decreased by 50.00% during the selected period."
