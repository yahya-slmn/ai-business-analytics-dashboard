"""Tests for the anomaly, formatting, insight and download rules in analytics.py.

Run from the repository root:  python -m pytest
"""
import csv
import io
import math
import tomllib
from pathlib import Path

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


def test_caption_shows_plain_limits_with_two_decimals_no_dollar_and_a_true_minus_sign():
    """2.4 must not be rounded to "$2": a row of 2.2 is below it and gets flagged.

    A negative limit uses the minus sign (−), as the rule text does, not a hyphen.
    """
    caption = analytics.anomaly_caption("Sales", -8140.456, 2.4)

    assert caption.endswith(
        "For sales in the current selection that means below −8,140.46 or above 2.40."
    )
    assert "$" not in caption


def test_caption_notes_when_no_value_can_be_below_a_negative_low_limit():
    """The sample's low limit is negative while every sale is positive: say only high values can be flagged."""
    caption = analytics.anomaly_caption("Sales", -8144.0, 36880.0, lowest=120.0)

    assert caption.endswith(
        "For sales in the current selection that means below −8,144.00 or above 36,880.00. "
        "No sales value in the current selection is that low, so only high values can be flagged."
    )


@pytest.mark.parametrize(
    "low, high, lowest",
    [(-10.0, 50.0, -20.0), (2.0, 34.0, 10.0), (-10.0, 50.0, None)],
    ids=["a value is below the low limit", "low limit is not negative", "lowest not given"],
)
def test_caption_has_no_low_limit_note_when_it_would_not_hold(low, high, lowest):
    caption = analytics.anomaly_caption("Sales", low, high, lowest=lowest)

    assert caption.endswith(f"above {high:,.2f}.")
    assert "only high values" not in caption


@pytest.mark.parametrize(
    "low, high",
    [(-math.inf, math.inf), (250.0, math.inf), (math.nan, math.inf), (math.nan, math.nan)],
    ids=["both infinite", "high infinite", "nan and infinite", "no values"],
)
def test_caption_says_the_check_did_not_run_when_limits_are_not_finite(low, high):
    """No "inf" or "nan" as a number: the caption gives the reason and says the check did not run."""
    caption = analytics.anomaly_caption("Sales", low, high)

    assert caption == (
        f"{analytics.ANOMALY_RULE} No limits can be computed for sales in the current selection "
        "because it has no values or too many infinite values (inf), so the anomaly check did not run."
    )


@pytest.mark.parametrize(
    "count, message",
    [(1, "1 potential anomaly detected."), (2, "2 potential anomalies detected."), (85, "85 potential anomalies detected.")],
)
def test_anomaly_count_message_uses_singular_for_one(count, message):
    assert analytics.anomaly_count_message(count) == message


# --- All-empty KPI column ---------------------------------------------------


EMPTY_KPI = pd.Series([math.nan] * 5, name="Sales")


def test_all_empty_kpi_column_shows_n_a_not_dollar_nan():
    """A KPI column with no values has no total, average or maximum; the cards read "n/a", not "$nan" or "$0"."""
    assert analytics.format_number(EMPTY_KPI.sum(min_count=1)) == "n/a"
    assert analytics.format_number(EMPTY_KPI.mean()) == "n/a"
    assert analytics.format_number(EMPTY_KPI.max()) == "n/a"


NOT_STATED = (
    "Some sales values in the current selection are infinite or missing, "
    "so totals and averages can't be stated."
)


def test_insights_leave_out_sentences_without_a_finite_number():
    """No "reached n/a" or "generating n/a": those sentences go, and one sentence says why."""
    summary = pd.DataFrame({"Region": ["South", "East", "North"], "Sales": [math.inf, 400.0, 200.0]})

    insights = analytics.build_insights(
        metric="Sales",
        total=math.inf,
        average=math.nan,
        category_summary=summary,
        category_col="Region",
        anomaly_count=0,
        anomaly_check_ran=False,
    )

    assert insights == [
        "The lowest-performing region is North, generating $200.",
        NOT_STATED,
        "Anomalies could not be checked for sales in the current selection.",
    ]


def test_one_empty_category_does_not_hide_the_lowest_or_contradict_the_total():
    """Total 600 is real and West has no values: South is still named lowest, and nothing says
    the total "can't be stated" right after stating it."""
    summary = pd.DataFrame({"Region": ["North", "South", "West"], "Sales": [400.0, 200.0, math.nan]})

    insights = analytics.build_insights(
        metric="Sales", total=600.0, average=200.0, category_summary=summary, category_col="Region"
    )

    assert insights == [
        "Total sales reached $600 across the selected dataset.",
        "The average sales per record is $200.",
        "The top-performing region is North, generating $400.",
        "The lowest-performing region is South, generating $200.",
        "No major anomalies were detected, suggesting stable performance across the selected data.",
    ]


def test_insights_for_an_all_empty_column_state_nothing_as_zero():
    """sum(min_count=1) of no values is NaN, so no sentence claims sales "reached $0"."""
    insights = analytics.build_insights(
        metric="Sales",
        total=EMPTY_KPI.sum(min_count=1),
        average=EMPTY_KPI.mean(),
        anomaly_check_ran=False,
    )

    assert insights == [
        NOT_STATED,
        "Anomalies could not be checked for sales in the current selection.",
    ]
    assert all("nan" not in s.lower() and "n/a" not in s and "$0" not in s for s in insights)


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


@pytest.mark.parametrize(
    "value, expected",
    [
        (1_500_000_000_000, "$1.50T"),
        (999_999_999_999, "$1.00T"),
        (-2_000_000_000_000, "-$2.00T"),
        (1_500_000_000_000_000, "$1,500.00T"),
    ],
)
def test_trillions_use_a_t_unit(value, expected):
    """Above $999.99B the value reads $1.50T, not $1500.00B."""
    assert analytics.format_number(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        (0.15, "0.15"),
        (250, "250.00"),
        (999.996, "1.00K"),
        (1_234, "1.23K"),
        (-2_500_000, "-2.50M"),
        (-0.001, "0.00"),
        (math.nan, "n/a"),
    ],
)
def test_non_money_values_have_no_dollar_sign(value, expected):
    """A KPI such as quantity is not money: no "$", and small values keep two decimals (0.15, not "$0")."""
    assert analytics.format_number(value, money=False) == expected


@pytest.mark.parametrize(
    "column, expected",
    [("Sales", True), ("profit", True), ("PROFIT", True), ("Quantity", False), ("sales_count", False)],
)
def test_only_sales_and_profit_are_money(column, expected):
    assert analytics.is_money_column(column) is expected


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
    "values, expected",
    [
        ([-100.0, 100.0], "Profit increased by 200.00% during the selected period."),
        ([-100.0, -200.0], "Profit decreased by 100.00% during the selected period."),
    ],
    ids=["negative to positive", "more negative"],
)
def test_trend_direction_is_right_when_the_first_month_is_negative(values, expected):
    """-100 to 100 is a rise; dividing by the negative first month used to report a decrease."""
    assert analytics.trend_insight(pd.Series(values), "profit") == expected


@pytest.mark.parametrize(
    "values",
    [[], [100.0], [0.0, 50.0]],
    ids=["no months", "one month", "first month is zero"],
)
def test_no_trend_sentence_without_two_months_or_with_a_zero_start(values):
    """A change in percent needs two months and a non-zero first month."""
    assert analytics.trend_insight(pd.Series(values, dtype=float), "sales") is None


def test_no_trend_sentence_when_the_first_month_has_no_value():
    """A month with no values sums to NaN (min_count=1); no sentence instead of "increased by nan%"."""
    assert analytics.trend_insight(pd.Series([math.nan, 100.0]), "sales") is None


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


def test_build_insights_for_a_non_money_kpi_have_no_dollar_sign():
    insights = analytics.build_insights(metric="Quantity", total=1_500.0, average=500.0)

    assert insights[:2] == [
        "Total quantity reached 1.50K across the selected dataset.",
        "The average quantity per record is 500.00.",
    ]


# --- CSV download -------------------------------------------------------------


def read_back(csv_bytes, delimiter=","):
    """Parse CSV bytes the way a spreadsheet import would see the cells (quoted CR/tab kept)."""
    return list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"), newline=""), delimiter=delimiter))


def test_csv_download_starts_with_a_utf8_byte_order_mark():
    """Spreadsheet programs may read a UTF-8 file without a BOM in the local code page and garble ＝, accents, Arabic."""
    data = pd.DataFrame({"note": ["＝1+1", "café"], "sales": [1, 2]})

    csv_bytes = analytics.to_safe_csv(data)

    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    assert read_back(csv_bytes)[1:] == [["'＝1+1", "1"], ["café", "2"]]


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
    "cell, expected",
    [
        # The tab also separates: split on tab, '\t=1+1 would leave =1+1 as its own cell.
        ("\t=1+1", "'\t'=1+1"),
        # The carriage return also ends a row: '\r=1+1 would start the next row with =1+1.
        ("\r=1+1", "'\r'=1+1"),
        ("＝1+1", "'＝1+1"),
        ("＋cmd", "'＋cmd"),
        ("－2", "'－2"),
        ("＠SUM(A1)", "'＠SUM(A1)"),
    ],
    ids=["tab", "carriage return", "full-width =", "full-width +", "full-width -", "full-width @"],
)
def test_csv_download_also_neutralises_tab_cr_and_full_width_starts(cell, expected):
    """Tab, carriage return and the full-width ＝ ＋ － ＠ can also start a formula in some spreadsheets."""
    data = pd.DataFrame({"note": [cell], "sales": [1]})

    assert read_back(analytics.to_safe_csv(data))[1] == [expected, "1"]


def test_csv_download_neutralises_formula_like_column_headers():
    """Headers come from the uploaded file too, so they get the same treatment as cells."""
    data = pd.DataFrame({"=1+1": ["a"], "＠cmd": ["b"], "\tx": ["c"], "sales": [1]})

    assert read_back(analytics.to_safe_csv(data))[0] == ["'=1+1", "'＠cmd", "'\tx", "sales"]


def test_csv_download_quotes_every_text_cell_and_leaves_numbers_bare():
    """Every text cell and header is quoted; numbers stay unquoted so they open as numbers."""
    data = pd.DataFrame({"region": ["x;=1+1", "plain"], "sales": [1, -2], "profit": [0.5, -1.25]})

    assert analytics.to_safe_csv(data).decode("utf-8-sig").splitlines() == [
        '"region","sales","profit"',
        '"x;\'=1+1",1,0.5',
        '"plain",-2,-1.25',
    ]


def test_csv_download_neutralises_formula_text_after_a_semicolon_or_tab_in_any_column():
    """Quoting only helps a cell at the start of a line: in 1,"x;=1+1" a spreadsheet splitting on ";"
    sees the field =1+1". Text after ;, tab or a line break that starts like a formula gets an
    apostrophe too (a line break ends the row there, so the next row would start with =1+1")."""
    data = pd.DataFrame({"sales": [1, 2, 3, 4], "note": ["x;=1+1", "y\t+cmd", "x\n=1+1", "x\r=1+1"]})
    csv_bytes = analytics.to_safe_csv(data)

    for delimiter in [";", "\t"]:
        fields = [field for row in read_back(csv_bytes, delimiter) for field in row]
        assert not any(field.startswith(analytics.FORMULA_PREFIXES) for field in fields), delimiter

    assert read_back(csv_bytes)[1:] == [
        ["1", "x;'=1+1"],
        ["2", "y\t'+cmd"],
        ["3", "x\n'=1+1"],
        ["4", "x\r'=1+1"],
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


# --- Upload limits ------------------------------------------------------------


THREE_ROWS = b"region,sales\nNorth,1\nSouth,2\nEast,3\n"


def test_uploaded_csv_within_the_row_limit_is_read_whole():
    data = analytics.read_uploaded_csv(io.BytesIO(THREE_ROWS), max_rows=3)

    assert data["sales"].tolist() == [1, 2, 3]


def test_uploaded_csv_past_the_row_limit_is_refused_with_a_clear_message():
    with pytest.raises(analytics.TooManyRowsError) as refused:
        analytics.read_uploaded_csv(io.BytesIO(THREE_ROWS), max_rows=2)

    assert str(refused.value) == (
        "This file has more than 2 rows, which is the most this dashboard reads. "
        "Upload a smaller file or a filtered extract."
    )


def test_default_row_limit_is_200_000():
    assert analytics.MAX_UPLOAD_ROWS == 200_000


def test_streamlit_config_limits_uploads_to_10_mb():
    """Streamlit's default is 200 MB; the committed config caps uploads at 10 MB."""
    config_path = Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml"

    with config_path.open("rb") as config_file:
        config = tomllib.load(config_file)

    assert config["server"]["maxUploadSize"] == 10
