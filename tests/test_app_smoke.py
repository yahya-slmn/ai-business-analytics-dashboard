"""Smoke test: run app.py headless with Streamlit's AppTest on the sample dataset (no server, no port)."""
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CSV = REPO_ROOT / "sample_data" / "business_sales_dataset.csv"


def expected_sales_limits():
    """The IQR limits for sales over the sample rows the app keeps (rows with a valid date)."""
    data = pd.read_csv(SAMPLE_CSV)
    data = data[pd.to_datetime(data["date"], errors="coerce").notna()]
    q1, q3 = data["sales"].quantile(0.25), data["sales"].quantile(0.75)
    return q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)


def test_app_runs_on_the_sample_dataset_and_states_its_anomaly_limits(monkeypatch):
    """The app loads the sample data without errors and shows the limits as plain numbers, no "$"."""
    monkeypatch.chdir(REPO_ROOT)  # app.py opens sample_data/... relative to the working folder

    app = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
    app.run()
    app.button[0].click().run()  # "Use Sample Business Dataset"

    assert not app.exception
    assert [t.value for t in app.title] == ["Business Analytics Dashboard"]
    assert "Business Insights (rule-based)" in [s.value for s in app.subheader]

    low, high = expected_sales_limits()
    captions = [c.value for c in app.caption]
    assert len(captions) == 1
    assert f"below {low:,.2f} or above {high:,.2f}." in captions[0]
    assert "$" not in captions[0]
