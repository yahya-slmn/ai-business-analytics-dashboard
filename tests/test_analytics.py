"""Tests for the anomaly, formatting, insight and download rules in analytics.py.

Run from the repository root:  python -m pytest
"""
import csv
import io
import math

import pandas as pd
import pytest

import analytics

# Sorted: 10 12 14 16 18 20 22 24 100 (9 values).
# With pandas' default linear quantiles: Q1 = 14, Q3 = 22, IQR = 8.
KNOWN_SERIES = pd.Series([10, 12, 14, 16, 18, 20, 22, 24, 100], dtype=float)


# --- Anomaly limits and flagged rows ---------------------------------------


def test_fences_are_1_5_iqr_beyond_the_quartiles_on_a_known_series():
    """Low fence = Q1 - 1.5 * IQR = 14 - 12 = 2; high fence = Q3 + 1.5 * IQR = 22 + 12 = 34.

    Fails on the old rule because that rule used mean +/- 1.5 standard deviations
    (about -15.8 and 68.3 on this series), not the IQR fences.
    """
    low, high = analytics.anomaly_fences(KNOWN_SERIES)

    assert low == pytest.approx(2.0)
    assert high == pytest.approx(34.0)

    result = analytics.find_anomalies(pd.DataFrame({"Sales": KNOWN_SERIES}), "Sales")
    assert result.rows["Sales"].tolist() == [100.0]


def test_flat_data_has_no_anomalies():
    """Every value is the same, so IQR = 0 and no value lies outside the fences."""
    flat = pd.DataFrame({"Sales": [500.0] * 30})

    assert analytics.find_anomalies(flat, "Sales").rows.empty


def test_rows_flagged_differ_between_the_iqr_and_the_old_sd_rule():
    """1..20: IQR limits are -8.5 and 29.5, so nothing is flagged.

    The old rule (mean 10.5 +/- 1.5 * SD 5.92, about 1.63 and 19.37) flags 1 and 20,
    so this test fails if the flagged rows ever go back to the SD rule.
    """
    data = pd.DataFrame({"Sales": pd.Series(range(1, 21), dtype=float)})

    result = analytics.find_anomalies(data, "Sales")

    assert result.rows["Sales"].tolist() == []
    assert (result.low, result.high) == (pytest.approx(-8.5), pytest.approx(29.5))


def test_a_value_exactly_on_a_limit_is_not_flagged():
    """2 and 34 sit exactly on the limits (Q1 = 14, Q3 = 22, IQR = 8): only values strictly outside count."""
    data = pd.DataFrame({"Sales": [2.0, 12, 14, 16, 18, 20, 22, 24, 34]})

    result = analytics.find_anomalies(data, "Sales")

    assert (result.low, result.high) == (pytest.approx(2.0), pytest.approx(34.0))
    assert result.rows.empty


def test_find_anomalies_returns_the_limits_it_flagged_with():
    """The caption and the table must use the same numbers, so find_anomalies returns its limits.

    Known series: Q1 = 14, Q3 = 22, IQR = 8, so the limits are exactly 2 and 34 and only 100 is outside.
    """
    result = analytics.find_anomalies(pd.DataFrame({"Sales": KNOWN_SERIES}), "Sales")

    assert result.low == pytest.approx(2.0)
    assert result.high == pytest.approx(34.0)
    assert result.rows["Sales"].tolist() == [100.0]


def test_one_infinite_value_outside_finite_limits_is_flagged():
    """One inf among 1..9 does not reach the quartiles: the limits stay finite and only the inf row is flagged.

    Q1 = 3.25, Q3 = 7.75, IQR = 4.5, so the limits are -3.5 and 14.5.
    """
    data = pd.DataFrame({"Sales": [1.0, 2, 3, 4, 5, 6, 7, 8, 9, math.inf]})

    result = analytics.find_anomalies(data, "Sales")

    assert result.low == pytest.approx(-3.5)
    assert result.high == pytest.approx(14.5)
    assert result.rows.index.tolist() == [9]
    assert result.rows["Sales"].tolist() == [math.inf]


# --- Anomaly caption --------------------------------------------------------


def test_caption_shows_plain_limits_with_two_decimals_and_no_dollar():
    """2.4 must not be rounded to "$2": a row of 2.2 is below it and gets flagged."""
    caption = analytics.anomaly_caption("Sales", -8140.456, 2.4)

    assert caption.endswith(
        "For sales in the current selection that means below -8,140.46 or above 2.40."
    )
    assert "$" not in caption


@pytest.mark.parametrize(
    "low, high",
    [(-math.inf, math.inf), (250.0, math.inf), (math.nan, math.inf)],
    ids=["both infinite", "high infinite", "nan and infinite"],
)
def test_caption_never_shows_infinite_or_nan_limits(low, high):
    """Infinite values in the data can make a limit infinite; the caption must not read "inf" or "nan"."""
    caption = analytics.anomaly_caption("Sales", low, high).lower()

    assert "inf" not in caption.replace("infinite", "")
    assert "nan" not in caption


# --- All-empty KPI column ---------------------------------------------------


EMPTY_KPI = pd.Series([math.nan] * 5, name="Sales")


def test_all_empty_kpi_column_shows_n_a_not_dollar_nan():
    """A KPI column with no values has no average or maximum; the cards and insights read "n/a", not "$nan"."""
    insights = analytics.build_insights(
        metric="Sales", total=EMPTY_KPI.sum(), average=EMPTY_KPI.mean()
    )

    assert analytics.format_number(EMPTY_KPI.mean()) == "n/a"
    assert analytics.format_number(EMPTY_KPI.max()) == "n/a"
    assert all("nan" not in sentence.lower() for sentence in insights)


def test_all_empty_kpi_column_has_no_anomalies_and_no_nan_in_the_caption():
    """With no values there are no limits: nothing is flagged and the caption says so instead of "nan"."""
    result = analytics.find_anomalies(EMPTY_KPI.to_frame(), "Sales")
    caption = analytics.anomaly_caption("Sales", result.low, result.high)

    assert result.rows.empty
    assert "nan" not in caption.lower()


# --- format_number ------------------------------------------------------------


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


@pytest.mark.parametrize(
    "value, expected",
    [
        (999.4, "$999"),
        (999.6, "$1.00K"),
        (-999.6, "-$1.00K"),
        (999_994, "$999.99K"),
        (999_999, "$1.00M"),
        (999_999_999, "$1.00B"),
    ],
)
def test_rounding_up_to_1000_moves_to_the_next_unit(value, expected):
    """999.6 must read "$1.00K", not "$1,000"; 999,999 must read "$1.00M", not "$1000.00K"."""
    assert analytics.format_number(value) == expected


@pytest.mark.parametrize("value", [math.inf, -math.inf], ids=["inf", "-inf"])
def test_infinity_shows_n_a_instead_of_crashing(value):
    """An uploaded "inf" makes totals infinite; round(inf) raised OverflowError and stopped the app."""
    assert analytics.format_number(value) == "n/a"


# --- Trend sentence -----------------------------------------------------------


def test_insight_sentence_for_a_rising_series():
    """First month 100, last month 200: a 100% increase."""
    sentence = analytics.trend_insight(pd.Series([100.0, 150.0, 200.0]), "sales")

    assert sentence == "Sales increased by 100.00% during the selected period."


def test_insight_sentence_for_a_falling_series():
    """First month 200, last month 100: a 50% decrease."""
    sentence = analytics.trend_insight(pd.Series([200.0, 150.0, 100.0]), "sales")

    assert sentence == "Sales decreased by 50.00% during the selected period."


def test_insight_sentence_for_a_flat_start_and_end():
    """First and last month are both 100: no change."""
    sentence = analytics.trend_insight(pd.Series([100.0, 150.0, 100.0]), "sales")

    assert sentence == "Sales remained stable during the selected period."


@pytest.mark.parametrize(
    "values",
    [[], [100.0], [0.0, 50.0]],
    ids=["no months", "one month", "first month is zero"],
)
def test_no_trend_sentence_without_two_months_or_with_a_zero_start(values):
    """A change in percent needs two months and a non-zero first month."""
    assert analytics.trend_insight(pd.Series(values, dtype=float), "sales") is None


@pytest.mark.parametrize(
    "values",
    [[100.0, math.inf], [math.inf, 100.0], [100.0, -math.inf]],
    ids=["infinite last month", "infinite first month", "minus infinite last month"],
)
def test_no_trend_sentence_when_a_month_is_infinite(values):
    """An infinite month gives no meaningful change; the sentence must not read "increased by inf%"."""
    assert analytics.trend_insight(pd.Series(values), "sales") is None


# --- build_insights -----------------------------------------------------------


def test_build_insights_with_categories_trend_and_anomalies():
    summary = pd.DataFrame({"Region": ["South", "East", "North"], "Sales": [900.0, 400.0, 200.0]})

    insights = analytics.build_insights(
        metric="Sales",
        total=1_500.0,
        average=500.0,
        category_summary=summary,
        category_col="Region",
        trend_values=pd.Series([100.0, 200.0]),
        anomaly_count=2,
    )

    assert insights == [
        "Total sales reached $1.50K across the selected dataset.",
        "The average sales per record is $500.",
        "The top-performing region is South, generating $900.",
        "The lowest-performing region is North, generating $200.",
        "Sales increased by 100.00% during the selected period.",
        "Anomaly records were detected and may require additional business review.",
    ]


def test_build_insights_without_categories_trend_or_anomalies():
    insights = analytics.build_insights(metric="Sales", total=1_500.0, average=500.0)

    assert insights == [
        "Total sales reached $1.50K across the selected dataset.",
        "The average sales per record is $500.",
        "No major anomalies were detected, suggesting stable performance across the selected data.",
    ]


# --- CSV download -------------------------------------------------------------


def read_back(csv_bytes):
    """Parse CSV bytes the way a spreadsheet import would see the cells (quoted CR/tab kept)."""
    return list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"), newline="")))


def test_csv_download_neutralises_cells_that_spreadsheets_would_run_as_formulas():
    """Text cells starting with =, +, - or @ get a leading apostrophe; numbers are left alone."""
    data = pd.DataFrame(
        {
            "note": ["=1+1", "+cmd", "-2", "@SUM(A1)", "plain", "a=b"],
            "sales": [-5, 1, 2, 3, 4, 5],
        }
    )

    assert read_back(analytics.to_safe_csv(data)) == [
        ["note", "sales"],
        ["'=1+1", "-5"],
        ["'+cmd", "1"],
        ["'-2", "2"],
        ["'@SUM(A1)", "3"],
        ["plain", "4"],
        ["a=b", "5"],
    ]


@pytest.mark.parametrize(
    "cell",
    ["\t=1+1", "\r=1+1", "＝1+1", "＋cmd", "－2", "＠SUM(A1)"],
    ids=["tab", "carriage return", "full-width =", "full-width +", "full-width -", "full-width @"],
)
def test_csv_download_also_neutralises_tab_cr_and_full_width_starts(cell):
    """Tab, carriage return and the full-width ＝ ＋ － ＠ can also start a formula in some spreadsheets."""
    data = pd.DataFrame({"note": [cell], "sales": [1]})

    assert read_back(analytics.to_safe_csv(data))[1] == ["'" + cell, "1"]


def test_csv_download_neutralises_formula_like_column_headers():
    """Headers come from the uploaded file too, so they get the same treatment as cells."""
    data = pd.DataFrame({"=1+1": ["a"], "＠cmd": ["b"], "\tx": ["c"], "sales": [1]})

    assert read_back(analytics.to_safe_csv(data))[0] == ["'=1+1", "'＠cmd", "'\tx", "sales"]


def test_csv_download_quotes_every_text_cell_and_leaves_numbers_bare():
    """A spreadsheet that splits on ";" would read x;=1+1 unquoted as two cells, the second a formula.

    Every text cell and header is quoted; numbers stay unquoted so they open as numbers.
    """
    data = pd.DataFrame({"region": ["x;=1+1", "plain"], "sales": [1, -2], "profit": [0.5, -1.25]})

    assert analytics.to_safe_csv(data).decode("utf-8").splitlines() == [
        '"region","sales","profit"',
        '"x;=1+1",1,0.5',
        '"plain",-2,-1.25',
    ]


def test_csv_download_leaves_date_and_number_columns_unchanged():
    """Only text is touched: negative numbers stay numbers and dates keep their ISO form."""
    data = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-05", "2024-02-05"]),
            "sales": [-5, 12],
            "profit": [-1.5, 2.25],
        }
    )

    assert read_back(analytics.to_safe_csv(data)) == [
        ["date", "sales", "profit"],
        ["2024-01-05", "-5", "-1.5"],
        ["2024-02-05", "12", "2.25"],
    ]
