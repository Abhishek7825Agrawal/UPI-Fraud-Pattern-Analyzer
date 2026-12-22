# UPI / Online Financial Fraud Pattern Analyzer

A production-ready cyber forensic tool designed to analyze financial transactions and identify suspicious or fraudulent patterns using both rule-based heuristics and machine learning (Isolation Forest & NetworkX graph analysis).

## Features

* **Data Simulation:** Automatically generates realistic synthetic datasets containing normal behavior and injected fraud scenarios (velocity fraud, high-value anomalies, mule account rings).
* **Rule-Based Detection:** Flags rapid transactions, huge deviation in transfer amounts, and first-time suspicious receivers.
* **Machine Learning:** Uses `Isolation Forest` for multi-dimensional anomaly detection.
* **Link Analysis:** Uses `NetworkX` to construct transaction graphs and detect Mule accounts (high in-degree centrality).
* **Investigation Dashboard:** A premium, dark-themed HTML/JS dashboard that provides real-time alerts, risk scoring, and interactive 3D graph visualization of money flow.

## Tech Stack

* **Backend:** Python, FastAPI, Pandas, Scikit-learn, NetworkX
* **Frontend:** HTML5, CSS3 (Premium Dark Theme), Vanilla JS, Force-Graph
* **Data:** Synthetic CSV Generation (Simulation Mode)

## How to Run

### 1. Start the Backend API

1. Open a terminal and navigate to the project directory:
   ```bash
   cd "c:\Users\abhi7\OneDrive\Documents\Projects\UPI Fraud Pattern Analyzer\backend"
   ```
2. Install the required dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Start the FastAPI server:
   ```bash
   python -m uvicorn main:app --port 8000 --reload
   ```

### 2. Open the Investigation Dashboard

1. Locate the `frontend/index.html` file in your project folder (or go to `http://127.0.0.1:8000/login.html`).
2. Login using the default credentials:

| Role | Username | Password |
|------|----------|----------|
| **Admin** | `admin` | `admin123` |
| **Officer** | `officer` | `officer123` |

*(You can also register a new account on the register page).*

3. **Usage:**
   - Click **"Simulate Traffic"** in the sidebar. Wait for the success message (this generates the synthetic data).
   - Click **"Run Analysis"**. The backend will process the rules, ML, and Graph models. The dashboard will populate with KPIs, a list of critical alerts, and an interactive graph.

## System Architecture

1. **Data Simulator** -> Generates `synthetic_transactions.csv`
2. **Feature Engineering** -> Computes rolling averages, frequency, and device/location novelty.
3. **Detection Pipeline** -> Runs Rule Engine + ML Anomaly Model + Graph Link Analysis.
4. **Scoring Engine** -> Fuses scores to assign `CRITICAL`, `HIGH`, `MEDIUM`, `LOW` risk levels with human-readable explanations.
5. **Dashboard** -> Fetches data via REST API and visualizes the investigation vectors.
