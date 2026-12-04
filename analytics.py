"""Anomaly and insight rules for the dashboard, as plain functions.

Nothing here imports Streamlit, so the rules can be tested on their own (see tests/).
"""
from __future__ import annotations

import csv
import math
import re
from typing import NamedTuple

import pandas as pd


MONEY_COLUMNS = ("sales", "profit")


def is_money_column(column: str) -> bool:
    """Only the sales and profit columns are money and get a $ sign."""
    return column.lower() in MONEY_COLUMNS


def format_number(value: float, money: bool = True) -> str:
    """Format a value as $1.23T, $1.23B, $4.56M, $7.89K or $123; negatives as -$7.89K.

    With money=False there is no $ sign and values below 1,000 keep two decimals
    (0.15, not 0). No value (NaN) and infinity both read n/a. The unit is chosen
    after rounding, so 999.6 reads $1.00K (not $1,000) and 999,999 reads $1.00M.
    """
    if not is_finite_number(value):
        return "n/a"

    sign = "$" if money else ""
    magnitude = abs(value)
    small = round(magnitude) if money else round(magnitude, 2)

    if small < 1_000:
        text = f"{sign}{magnitude:,.0f}" if money else f"{magnitude:,.2f}"
    elif round(magnitude / 1_000, 2) < 1_000:
        text = f"{sign}{magnitude / 1_000:.2f}K"
    elif round(magnitude / 1_000_000, 2) < 1_000:
        text = f"{sign}{magnitude / 1_000_000:.2f}M"
    elif round(magnitude / 1_000_000_000, 2) < 1_000:
        text = f"{sign}{magnitude / 1_000_000_000:.2f}B"
    else:
        text = f"{sign}{magnitude / 1_000_000_000_000:,.2f}T"

    # No minus sign when the value rounds to zero (for example -0.4 reads $0).
    if value < 0 and any(digit in text for digit in "123456789"):
        return f"-{text}"
    return text


ANOMALY_RULE = (
    "A row is flagged when its value is below Q1 − 1.5 × IQR or above Q3 + 1.5 × IQR, "
    "where Q1 and Q3 are the 25th and 75th percentiles of the filtered data and IQR = Q3 − Q1."
)


def anomaly_fences(values: pd.Series) -> tuple[float, float]:
    """Return the (low, high) IQR fences: Q1 - 1.5 * IQR and Q3 + 1.5 * IQR.

    Empty values are ignored. A value strictly outside the fences is an anomaly.
    """
    q1 = values.quantile(0.25)
    q3 = values.quantile(0.75)
    iqr = q3 - q1
    return q1 - 1.5 * iqr, q3 + 1.5 * iqr


class AnomalyResult(NamedTuple):
    """The flagged rows and the limits they were flagged with."""

    rows: pd.DataFrame
    low: float
    high: float


def find_anomalies(df: pd.DataFrame, column: str) -> AnomalyResult:
    """Return the rows of df whose value in column lies strictly outside anomaly_fences, and the fences.

    When a limit is not a finite number (no values, or when infinite values reach
    the quartiles), no limits apply and no row is flagged. A single infinite value
    that does not reach the quartiles leaves the limits finite and is flagged.
    """
    low, high = anomaly_fences(df[column])
    if not limits_are_finite(low, high):
        return AnomalyResult(rows=df.iloc[0:0], low=low, high=high)
    rows = df[(df[column] > high) | (df[column] < low)]
    return AnomalyResult(rows=rows, low=low, high=high)


def is_finite_number(value: float) -> bool:
    """True for a real number (not NaN, not infinite)."""
    return not pd.isna(value) and math.isfinite(value)


def limits_are_finite(low: float, high: float) -> bool:
    """True when both limits are real numbers (not NaN, not infinite)."""
    return is_finite_number(low) and is_finite_number(high)


def plain_number(value: float) -> str:
    """Two decimals with thousands separators and a true minus sign (−), as in the rule text."""
    return f"{value:,.2f}".replace("-", "−")


def anomaly_caption(metric: str, low: float, high: float, lowest: float | None = None) -> str:
    """The rule plus this selection's limits, as plain numbers with two decimals (no currency sign).

    When the low limit is negative and the lowest value in the selection (lowest)
    lies above it, the caption adds that only high values can be flagged.
    """
    if not limits_are_finite(low, high):
        return (
            f"{ANOMALY_RULE} No limits can be computed for {metric.lower()} in the current selection "
            "because it has no values or too many infinite values (inf), so the anomaly check did not run."
        )
    caption = (
        f"{ANOMALY_RULE} For {metric.lower()} in the current selection that means "
        f"below {plain_number(low)} or above {plain_number(high)}."
    )
    if low < 0 and lowest is not None and is_finite_number(lowest) and lowest > low:
        caption += (
            f" No {metric.lower()} value in the current selection is that low, "
            "so only high values can be flagged."
        )
    return caption


def anomaly_count_message(count: int) -> str:
    """"1 potential anomaly detected." / "3 potential anomalies detected."."""
    noun = "anomaly" if count == 1 else "anomalies"
    return f"{count} potential {noun} detected."


# Characters that can make a spreadsheet treat a cell as a formula: = + - @, tab,
# carriage return, and the full-width ＝ ＋ － ＠.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "＝", "＋", "－", "＠")


# A ;, tab or line break followed by a formula character: a spreadsheet that splits
# columns on ; or tab would start a new cell (or row) there, so the text after it
# needs an apostrophe too.
FORMULA_AFTER_SEPARATOR = re.compile("([;\t\r\n])(?=[" + re.escape("".join(FORMULA_PREFIXES)) + "])")


def neutralise_formula(value):
    """Put an apostrophe before text that a spreadsheet could run as a formula.

    That is text at the start of the value, and text right after a ;, tab or line
    break (x;=1+1 becomes x;'=1+1). Anything that is not text is left as it is.
    """
    if not isinstance(value, str):
        return value
    value = FORMULA_AFTER_SEPARATOR.sub(r"\1'", value)
    if value.startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def to_safe_csv(df: pd.DataFrame) -> bytes:
    """UTF-8 CSV bytes (with a byte-order mark) that spreadsheets open without running formulas.

    Text cells and headers that start like a formula, or that have such text right
    after a ;, tab or line break, get an apostrophe there (see neutralise_formula). Every text
    cell and header is quoted, so commas, quotes and line breaks stay inside their
    cell when the file is read as comma-separated. Numbers stay unquoted, so -5
    stays a number. The byte-order mark makes spreadsheet programs read the file as UTF-8.
    """
    safe = df.copy()
    for column in safe.select_dtypes(include=["object", "string"]).columns:
        safe[column] = safe[column].map(neutralise_formula)
    safe.columns = [neutralise_formula(column) for column in safe.columns]
    return safe.to_csv(index=False, quoting=csv.QUOTE_NONNUMERIC).encode("utf-8-sig")


MAX_UPLOAD_ROWS = 200_000


class TooManyRowsError(ValueError):
    """An uploaded CSV has more rows than the dashboard reads."""


def read_uploaded_csv(source, max_rows: int | None = None) -> pd.DataFrame:
    """Read an uploaded CSV, refusing a file with more than max_rows rows (default MAX_UPLOAD_ROWS).

    Only max_rows + 1 rows are read, so a long file is refused without loading it whole.
    """
    limit = MAX_UPLOAD_ROWS if max_rows is None else max_rows
    data = pd.read_csv(source, nrows=limit + 1)
    if len(data) > limit:
        raise TooManyRowsError(
            f"This file has more than {limit:,} rows, which is the most this dashboard reads. "
            "Upload a smaller file or a filtered extract."
        )
    return data


def trend_insight(values: pd.Series, metric: str) -> str | None:
    """Describe the change from the first to the last value of a series.

    Returns None when there are fewer than two values, the first value is 0, or the
    first or last value is not a finite number (no percentage change can be stated).
    """
    if len(values) < 2:
        return None

    first_value = values.iloc[0]
    last_value = values.iloc[-1]

    if not (math.isfinite(first_value) and math.isfinite(last_value)) or first_value == 0:
        return None

    # Divide by the size of the first month, so -100 -> 100 reads as a rise, not a fall.
    change_pct = ((last_value - first_value) / abs(first_value)) * 100

    if change_pct > 0:
        return f"{metric.title()} increased by {change_pct:.2f}% during the selected period."
    elif change_pct < 0:
        return f"{metric.title()} decreased by {abs(change_pct):.2f}% during the selected period."
    else:
        return f"{metric.title()} remained stable during the selected period."


def build_insights(
    metric: str,
    total: float,
    average: float,
    category_summary: pd.DataFrame | None = None,
    category_col: str | None = None,
    trend_values: pd.Series | None = None,
    anomaly_count: int = 0,
    anomaly_check_ran: bool = True,
) -> list[str]:
    """Build the list of rule-based insight sentences shown in the dashboard.

    A sentence whose number is missing or infinite is left out, so no insight reads
    "reached n/a"; when that is the total or average, one sentence says why.
    Categories without values are left out before the top and lowest are chosen.
    When the anomaly check could not run (no finite limits), the last sentence
    says so instead of claiming none.
    """
    insights = []
    money = is_money_column(metric)

    def format_value(value: float) -> str:
        return format_number(value, money=money)

    def add(value: float, sentence: str) -> bool:
        if is_finite_number(value):
            insights.append(sentence)
            return True
        return False

    # Only a left-out total or average gets the "can't be stated" sentence.
    left_out = not add(total, f"Total {metric.lower()} reached {format_value(total)} across the selected dataset.")
    left_out |= not add(average, f"The average {metric.lower()} per record is {format_value(average)}.")

    if category_summary is not None:
        # A category with no values sums to NaN; leave it out so the lowest category with values is named.
        category_summary = category_summary.dropna(subset=[metric])

    if category_summary is not None and not category_summary.empty:
        top_category = category_summary.iloc[0][category_col]
        top_value = category_summary.iloc[0][metric]

        bottom_category = category_summary.iloc[-1][category_col]
        bottom_value = category_summary.iloc[-1][metric]

        add(
            top_value,
            f"The top-performing {category_col.lower()} is {top_category}, generating {format_value(top_value)}.",
        )
        add(
            bottom_value,
            f"The lowest-performing {category_col.lower()} is {bottom_category}, generating {format_value(bottom_value)}.",
        )

    if left_out:
        insights.append(
            f"Some {metric.lower()} values in the current selection are infinite or missing, "
            "so totals and averages can't be stated."
        )

    if trend_values is not None:
        trend_sentence = trend_insight(trend_values, metric)
        if trend_sentence is not None:
            insights.append(trend_sentence)

    if not anomaly_check_ran:
        insights.append(f"Anomalies could not be checked for {metric.lower()} in the current selection.")
    elif anomaly_count > 0:
        insights.append(
            "Anomaly records were detected and may require additional business review."
        )
    else:
        insights.append(
            "No major anomalies were detected, suggesting stable performance across the selected data."
        )

    return insights
