"""Run app.py headless with Streamlit's AppTest (no server, no port)."""
import json
from pathlib import Path

import streamlit
from streamlit.testing.v1 import AppTest

import analytics

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_SAMPLE_CAPTION = (
    "A row is flagged when its value is below Q1 − 1.5 × IQR or above Q3 + 1.5 × IQR, "
    "where Q1 and Q3 are the 25th and 75th percentiles of the filtered data and IQR = Q3 − Q1. "
    "For sales in the current selection that means below −8,144.00 or above 36,880.00. "
    "No sales value in the current selection is that low, so only high values can be flagged."
)

DOWNLOAD_NOTE = (
    "In the download, text that a spreadsheet could run as a formula (a cell starting with "
    "=, +, -, @ or a tab, or such text right after a ; or a tab) gets a ' in front."
)

NA_HELP = "No value: the column is empty or contains infinite values (inf) in this selection."
MARGIN_HELP = (
    "Can't be computed: total sales is 0, or total sales or profit is empty or infinite "
    "in this selection."
)

# An uploaded file in which one sales cell is "inf"; pandas reads it as float infinity.
CSV_WITH_INF = (
    b"date,region,category,sales,profit\n"
    b"2024-01-05,North,Tech,100,10\n"
    b"2024-02-05,South,Office,inf,20\n"
    b"2024-03-05,East,Tech,300,30\n"
    b"2024-04-05,West,Office,400,40\n"
)

# An uploaded file with a text cell that a spreadsheet would run as a formula.
CSV_WITH_FORMULA = (
    b"date,region,sales\n"
    b"2024-01-05,=1+1,100\n"
    b"2024-02-05,South,200\n"
)

# Sales has values, the profit column is empty.
CSV_EMPTY_PROFIT = (
    b"date,region,sales,profit\n"
    b"2024-01-05,North,100,\n"
    b"2024-02-05,South,200,\n"
)

# North sums to 2,500 and South to 250.
CSV_TWO_REGIONS = (
    b"date,region,sales,profit\n"
    b"2024-01-05,North,1500,100\n"
    b"2024-02-05,South,250,20\n"
    b"2024-02-06,North,1000,50\n"
)

# No sales or profit column: the KPI is a count, not money.
CSV_QUANTITY = (
    b"date,region,quantity\n"
    b"2024-01-05,North,1500\n"
    b"2024-02-05,South,250\n"
)

# Sales 10, 12, ..., 24 and 100: limits 2 and 34, exactly one row (100) flagged.
CSV_ONE_ANOMALY = b"region,sales\n" + b"".join(
    f"R{i},{value}\n".encode() for i, value in enumerate([10, 12, 14, 16, 18, 20, 22, 24, 100])
)


def start_app(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)  # app.py opens sample_data/... relative to the working folder
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.run()
    return app


def upload(monkeypatch, content, name="data.csv"):
    app = start_app(monkeypatch)
    app.file_uploader[0].upload(name, content, "text/csv").run()
    assert not app.exception
    return app


def shown_text(app):
    """Every metric value, caption and info sentence on the page, lower-cased."""
    texts = [str(m.value) for m in app.metric]
    texts += [c.value for c in app.caption] + [i.value for i in app.info]
    return " | ".join(texts).lower()


def cards(app):
    return [(m.label, m.value) for m in app.metric]


def test_app_runs_on_the_sample_dataset_and_states_its_anomaly_limits(monkeypatch):
    """The sample data loads without errors and the caption states the rule and the exact limits."""
    app = start_app(monkeypatch)
    app.button[0].click().run()  # "Use Sample Business Dataset"

    assert not app.exception
    assert [t.value for t in app.title] == ["Business Analytics Dashboard"]
    assert "Business Insights (rule-based)" in [s.value for s in app.subheader]
    assert EXPECTED_SAMPLE_CAPTION in [c.value for c in app.caption]
    assert DOWNLOAD_NOTE in [c.value for c in app.caption]
    assert [m.label for m in app.metric][3] == "Profit Margin"


def test_uploaded_csv_with_an_infinite_value_does_not_crash_or_claim_a_clean_check(monkeypatch):
    """One "inf" sales cell: the cards read n/a with a reason, the anomaly check says it did not run,
    and no insight reads "reached n/a" or "stable performance"."""
    app = upload(monkeypatch, CSV_WITH_INF)

    assert cards(app) == [
        ("Total Sales", "n/a"),
        ("Average Sales", "n/a"),
        ("Highest Sales", "n/a"),
        ("Profit Margin", "n/a"),
    ]
    assert [m.help for m in app.metric] == [NA_HELP, NA_HELP, NA_HELP, MARGIN_HELP]

    assert [s.value for s in app.success] == []
    infos = [i.value for i in app.info]
    assert "Anomaly check not run: no limits can be computed for sales in this selection." in infos
    assert "Anomalies could not be checked for sales in the current selection." in infos
    assert not any("No major anomalies" in i or "stable performance" in i for i in infos)
    assert not any("n/a" in i for i in infos)

    text = shown_text(app).replace("(inf)", "").replace("infinite", "")
    assert "inf" not in text
    assert "nan" not in text


def test_an_empty_profit_column_gives_no_margin_and_no_zero_total(monkeypatch):
    """.sum() of no values is 0, which showed "Profit Margin 0.00%" and "Total Profit $0"."""
    app = upload(monkeypatch, CSV_EMPTY_PROFIT)

    assert cards(app)[3] == ("Profit Margin", "n/a")

    app.sidebar.selectbox[0].select("profit").run()  # "Select KPI"

    assert not app.exception
    assert cards(app)[0] == ("Total Profit", "n/a")
    assert not any("$0" in i.value for i in app.info)


def test_bar_labels_use_the_same_number_format_as_the_cards(monkeypatch):
    """Plotly's ".2s" gave "2.5k" next to cards reading "$2.50K"."""
    app = upload(monkeypatch, CSV_TWO_REGIONS)

    specs = [json.loads(chart.proto.spec) for chart in app.get("plotly_chart")]
    bars = [trace for spec in specs for trace in spec["data"] if trace.get("type") == "bar"]

    assert len(bars) == 1
    assert list(bars[0]["text"]) == ["$2.50K", "$250"]
    assert ".2s" not in str(bars[0].get("texttemplate", ""))


def test_a_non_money_kpi_has_no_dollar_sign_and_shows_records(monkeypatch):
    app = upload(monkeypatch, CSV_QUANTITY)

    assert cards(app) == [
        ("Total Quantity", "1.75K"),
        ("Average Quantity", "875.00"),
        ("Highest Quantity", "1.50K"),
        ("Records", "2"),
    ]


def test_one_flagged_row_reads_as_one_anomaly(monkeypatch):
    app = upload(monkeypatch, CSV_ONE_ANOMALY)

    assert [w.value for w in app.warning] == ["1 potential anomaly detected."]


def test_an_upload_past_the_row_limit_is_refused_with_a_clear_error(monkeypatch):
    """The app reads at most MAX_UPLOAD_ROWS rows; a longer file gets an error and no dashboard."""
    monkeypatch.setattr(analytics, "MAX_UPLOAD_ROWS", 3)

    app = upload(monkeypatch, CSV_WITH_INF)  # 4 rows

    assert [e.value for e in app.error] == [
        "This file has more than 3 rows, which is the most this dashboard reads. "
        "Upload a smaller file or a filtered extract."
    ]
    assert list(app.metric) == []


def test_download_button_offers_the_to_safe_csv_output(monkeypatch):
    """The bytes given to st.download_button are exactly what to_safe_csv returned."""
    produced, offered = [], []

    real_to_safe_csv = analytics.to_safe_csv

    def spy_to_safe_csv(df):
        produced.append(real_to_safe_csv(df))
        return produced[-1]

    real_download_button = streamlit.download_button

    def recording_download_button(*args, **kwargs):
        offered.append(kwargs["data"] if "data" in kwargs else args[1])
        return real_download_button(*args, **kwargs)

    monkeypatch.setattr(analytics, "to_safe_csv", spy_to_safe_csv)
    monkeypatch.setattr(streamlit, "download_button", recording_download_button)

    app = upload(monkeypatch, CSV_WITH_FORMULA, "formula.csv")

    assert produced and offered
    assert offered[-1] is produced[-1]
    assert b"'=1+1" in offered[-1]
