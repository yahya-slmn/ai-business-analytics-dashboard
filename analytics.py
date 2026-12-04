"""Anomaly and insight rules for the dashboard, as plain functions.

Nothing here imports Streamlit, so the rules can be tested on their own (see tests/).
"""
from __future__ import annotations

import csv
import math
from typing import NamedTuple

import pandas as pd


def format_number(value: float) -> str:
    """Format a money value as $1.23B, $4.56M, $7.89K or $123; negatives as -$7.89K.

    No value (NaN) and infinity both read n/a. The unit is chosen after rounding,
    so 999.6 reads $1.00K (not $1,000) and 999,999 reads $1.00M (not $1000.00K).
    """
    if pd.isna(value) or not math.isfinite(value):
        return "n/a"

    magnitude = abs(value)

    if round(magnitude) < 1_000:
        text = f"${magnitude:,.0f}"
    elif round(magnitude / 1_000, 2) < 1_000:
        text = f"${magnitude / 1_000:.2f}K"
    elif round(magnitude / 1_000_000, 2) < 1_000:
        text = f"${magnitude / 1_000_000:.2f}M"
    else:
        text = f"${magnitude / 1_000_000_000:.2f}B"

    # No sign when the value rounds to $0 (for example -0.4).
    if value < 0 and text != "$0":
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


def anomaly_caption(metric: str, low: float, high: float) -> str:
    """The rule plus this selection's limits, as plain numbers with two decimals (no currency sign)."""
    if not limits_are_finite(low, high):
        return (
            f"{ANOMALY_RULE} No limits can be computed for {metric.lower()} in the current selection "
            "because it has no values or too many infinite values (inf), so the anomaly check did not run."
        )
    return (
        f"{ANOMALY_RULE} For {metric.lower()} in the current selection that means "
        f"below {low:,.2f} or above {high:,.2f}."
    )


def anomaly_count_message(count: int) -> str:
    """"1 potential anomaly detected." / "3 potential anomalies detected."."""
    noun = "anomaly" if count == 1 else "anomalies"
    return f"{count} potential {noun} detected."


# Characters that can make a spreadsheet treat a cell as a formula: = + - @, tab,
# carriage return, and the full-width ＝ ＋ － ＠.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "＝", "＋", "－", "＠")


def neutralise_formula(value):
    """Prefix a text value that starts like a formula with an apostrophe; leave anything else as it is."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def to_safe_csv(df: pd.DataFrame) -> bytes:
    """CSV bytes in which text cells and headers that start like a formula get a leading apostrophe.

    Spreadsheets would otherwise run such a cell as a formula. Every text cell and
    header is quoted, so a spreadsheet that splits on ";" cannot cut x;=1+1 into
    a formula cell. Numbers stay unquoted, so -5 stays a number.
    """
    safe = df.copy()
    for column in safe.select_dtypes(include=["object", "string"]).columns:
        safe[column] = safe[column].map(neutralise_formula)
    safe.columns = [neutralise_formula(column) for column in safe.columns]
    return safe.to_csv(index=False, quoting=csv.QUOTE_NONNUMERIC).encode("utf-8")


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

    A sentence whose number is missing or infinite is left out, and one sentence
    says why, so no insight reads "reached n/a". When the anomaly check could not
    run (no finite limits), the last sentence says so instead of claiming none.
    """
    insights = []
    left_out = False

    def add(value: float, sentence: str) -> None:
        nonlocal left_out
        if is_finite_number(value):
            insights.append(sentence)
        else:
            left_out = True

    add(total, f"Total {metric.lower()} reached {format_number(total)} across the selected dataset.")
    add(average, f"The average {metric.lower()} per record is {format_number(average)}.")

    if category_summary is not None and not category_summary.empty:
        top_category = category_summary.iloc[0][category_col]
        top_value = category_summary.iloc[0][metric]

        bottom_category = category_summary.iloc[-1][category_col]
        bottom_value = category_summary.iloc[-1][metric]

        add(
            top_value,
            f"The top-performing {category_col.lower()} is {top_category}, generating {format_number(top_value)}.",
        )
        add(
            bottom_value,
            f"The lowest-performing {category_col.lower()} is {bottom_category}, generating {format_number(bottom_value)}.",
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
