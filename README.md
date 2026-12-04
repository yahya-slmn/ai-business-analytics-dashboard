<div align="center">

# Business Analytics Dashboard

Interactive business analytics application for KPI tracking, sales & profit analysis, anomaly detection, and executive dashboard reporting using Python technologies.

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen?style=for-the-badge&logo=streamlit)](https://ai-business-analytics-dashboard-fsvu2gr6odbjshe5bdvsgu.streamlit.app/)

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-3F4F75?style=for-the-badge&logo=plotly&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-150458?style=for-the-badge&logo=pandas&logoColor=white)

</div>

---

![Dashboard Cover](assets/cover_image.jpg)

---

# Project Overview

The Business Analytics Dashboard is an interactive analytics application built using Python, Streamlit, Plotly, and Pandas.

It uses no AI or machine learning: the anomaly detection and the business insights are fixed, rule-based calculations. The repository is still called `ai-business-analytics-dashboard` only because the live demo's URL is tied to that name.

This project was designed to simulate a modern executive business intelligence dashboard focused on sales and profit analytics, helping users monitor KPIs, identify trends, detect anomalies, and generate actionable business insights through an interactive user experience.

The dashboard combines business analytics, data storytelling, and modern dashboard UI/UX principles into a responsive analytics platform.

---

# Features

- Executive KPI dashboard
- Dynamic Sales & Profit analysis
- Interactive dashboard filtering
- Monthly trend analysis
- Category performance analysis
- Donut contribution analysis
- Business insights (rule-based)
- Anomaly detection (1.5 × IQR rule)
- Download filtered dataset functionality
- Responsive dark-theme dashboard UI
- Interactive Plotly visualizations
- Dynamic KPI number formatting (K/M/B)

---

# Tech Stack

## Core Technologies
- Python
- Streamlit
- Plotly Express
- Pandas

## Development Tools
- VS Code
- GitHub

---

# Project Structure

```txt
ai-business-analytics-dashboard/
│
├── assets/
│   └── cover_image.jpg
│
├── sample_data/
│   └── business_sales_dataset.csv
│
├── screenshots/
│   ├── 01_dashboard_overview.png
│   ├── 02_kpi_section.png
│   ├── 03_trend_analysis.png
│   ├── 04_category_analysis.png
│   ├── 05_anomaly_detection.png
│   └── 06_business_insights.png
│
├── tests/
│   ├── test_analytics.py
│   └── test_app_smoke.py
│
├── .github/
│   ├── dependabot.yml
│   └── workflows/
│       └── tests.yml
│
├── .streamlit/
│   └── config.toml
│
├── app.py
├── analytics.py
├── pytest.ini
├── requirements.txt
├── requirements-dev.txt
├── .gitignore
└── README.md
```

---

# Dashboard Screenshots

## Dashboard Overview
![Dashboard Overview](screenshots/01_dashboard_overview.png)

---

## Executive KPI Overview
![KPI Section](screenshots/02_kpi_section.png)

---

## Monthly Trend Analysis
![Trend Analysis](screenshots/03_trend_analysis.png)

---

## Category Performance Analysis
![Category Analysis](screenshots/04_category_analysis.png)

---

## Anomaly Detection
![Anomaly Detection](screenshots/05_anomaly_detection.png)

---

## Business Insights (rule-based)
![Business Insights](screenshots/06_business_insights.png)

---

# How Anomalies Are Flagged

For the selected KPI, over the rows that pass the current filters, the app computes the 25th percentile (Q1), the 75th percentile (Q3) and the interquartile range IQR = Q3 − Q1.

A row is flagged as an anomaly when its value is **below Q1 − 1.5 × IQR** or **above Q3 + 1.5 × IQR**. The app shows the rule and the two limits for the current selection, or says that no limits can be computed when the KPI has no values or too many infinite ones.

This replaces an earlier rule (mean ± 1.5 standard deviations) that flagged about 13% of rows even in normally distributed data. On flat data, where every value is the same, nothing is flagged.

---

# Key Analytics Capabilities

- Executive KPI Monitoring
- Sales & Profit Tracking
- Trend Analysis & Performance Monitoring
- Category Contribution Analysis
- Interactive Dashboard Filtering
- Automated Anomaly Detection
- Data Storytelling & Insight Generation
- Business Performance Visualization

---

# Skills Demonstrated

- Business Intelligence Dashboard Development
- Data Analytics Workflow Design
- KPI Design & Reporting
- Dashboard UI/UX Design
- Data Visualization
- Python Analytics Development
- Interactive Dashboard Development
- Business Performance Analysis
- Dashboard Storytelling
- Streamlit Application Development

---

# Dashboard Design

The dashboard follows a modern executive analytics design approach using:

- Dark-theme business dashboard styling
- Interactive Plotly visualizations
- Responsive KPI cards
- Smooth trend visualizations
- Consistent portfolio branding
- Modern analytics storytelling principles
- Executive-level dashboard layout design

---

# How to Run the Project

## 1. Clone Repository

```bash
git clone https://github.com/yahya-slmn/ai-business-analytics-dashboard.git
```

---

## 2. Navigate to Project

```bash
cd ai-business-analytics-dashboard
```

---

## 3. Install Requirements

Needs CPython 3.11 on Linux x86_64, or on macOS 14 or newer on Apple silicon (arm64). Every package in `requirements.txt` carries a sha256 hash, so pip installs only the exact files listed; on any other Python version or system, including Windows and Intel Macs, the install stops with a hash error. On Streamlit Cloud, choose Python 3.11 in the app's settings.

```bash
pip install -r requirements.txt
```

---

## 4. Run Streamlit Application

```bash
streamlit run app.py
```

Application will run on:

```txt
http://localhost:8501
```

Uploaded files are limited to 10 MB (set in `.streamlit/config.toml`) and 200,000 rows.

---

## 5. Run the Tests

The anomaly, formatting, insight and download rules live in `analytics.py` and are tested in `tests/`, together with a smoke test that runs `app.py` headless on the sample dataset.

```bash
pip install -r requirements-dev.txt
python -m pytest
```

---

# Future Improvements

- Predictive analytics & forecasting
- Real-time API integration
- AI-powered recommendations
- Advanced anomaly detection models
- Export dashboard reports
- User authentication system
- Database integration
- Multi-dashboard navigation system

---

# Connect With Me

- LinkedIn: https://www.linkedin.com/in/yahya-sleiman-6b742a356
- GitHub: https://github.com/yahya-slmn
- portfolio: https://yahya-datafolio.netlify.app/
---

# Author

## Yahya Sleiman

Data Analyst | BI Developer | Python Analytics Enthusiast

---

# Repository Notes

This repository is intended for educational, portfolio, and learning purposes.

The sample dataset included in this repository is used for demonstration and dashboard visualization purposes.
