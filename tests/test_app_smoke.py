"""Run app.py headless with Streamlit's AppTest (no server, no port)."""
from pathlib import Path

import streamlit
from streamlit.testing.v1 import AppTest

import analytics

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_SAMPLE_CAPTION = (
    "A row is flagged when its value is below Q1 − 1.5 × IQR or above Q3 + 1.5 × IQR, "
    "where Q1 and Q3 are the 25th and 75th percentiles of the filtered data and IQR = Q3 − Q1. "
    "For sales in the current selection that means below -8,144.00 or above 36,880.00."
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


def start_app(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)  # app.py opens sample_data/... relative to the working folder
    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.run()
    return app


def shown_text(app):
    """Every metric value, caption and info sentence on the page, lower-cased."""
    texts = [str(m.value) for m in app.metric]
    texts += [c.value for c in app.caption] + [i.value for i in app.info]
    return " | ".join(texts).lower()


def test_app_runs_on_the_sample_dataset_and_states_its_anomaly_limits(monkeypatch):
    """The sample data loads without errors and the caption states the rule and the exact limits."""
    app = start_app(monkeypatch)
    app.button[0].click().run()  # "Use Sample Business Dataset"

    assert not app.exception
    assert [t.value for t in app.title] == ["Business Analytics Dashboard"]
    assert "Business Insights (rule-based)" in [s.value for s in app.subheader]
    assert EXPECTED_SAMPLE_CAPTION in [c.value for c in app.caption]


def test_uploaded_csv_with_an_infinite_value_does_not_crash_or_show_inf(monkeypatch):
    """One "inf" sales cell made the total infinite; format_number(inf) raised OverflowError."""
    app = start_app(monkeypatch)
    app.file_uploader[0].upload("sales_with_inf.csv", CSV_WITH_INF, "text/csv").run()

    assert not app.exception
    labels = [m.label for m in app.metric]
    assert labels == ["Total Sales", "Average Sales", "Highest Sales", "Records"]
    assert [m.value for m in app.metric][:3] == ["n/a", "n/a", "n/a"]
    text = shown_text(app)
    assert "inf" not in text.replace("infinite", "")
    assert "nan" not in text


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

    app = start_app(monkeypatch)
    app.file_uploader[0].upload("formula.csv", CSV_WITH_FORMULA, "text/csv").run()

    assert not app.exception
    assert produced and offered
    assert offered[-1] is produced[-1]
    assert b"'=1+1" in offered[-1]
