# E-Commerce Revenue Leakage Analyzer

A beginner-friendly desktop application that consolidates order, item, and refund data to calculate net revenue and profitability — by product, customer segment, and campaign.

## What it does

1. Loads three CSV files from the `data/` folder
2. Cleans the data (removes duplicates, fills missing values, flags bad entries)
3. Reconciles orders — cancelled orders and refunds reduce revenue automatically
4. Saves a cleaned dataset to `output/reconciled_orders.csv`
5. Stores everything in a local SQLite database (`ecommerce.db`)
6. Opens a dashboard with charts, summary tables, and a manual adjustments screen

## Project structure

```
ecommerce_analyzer/
├── data/
│   ├── orders.csv          # Order headers (status, customer, campaign)
│   ├── order_items.csv     # Line items (product, price, cost, discount)
│   └── refunds.csv         # Refund records
├── output/                 # Generated after first run
│   ├── reconciled_orders.csv
│   ├── revenue_dashboard.png
│   └── data_quality_report.txt
├── app.py                  # Main application (no pandas — uses built-in csv + sqlite3)
└── README.md
```

## Requirements

Python 3.8+ with one external package:

```
matplotlib
```

`csv`, `sqlite3`, and `tkinter` are built into Python and need no installation.

## Run

```bash
pip install matplotlib
cd "c:\Amey\Devl mini project\ecommerce_analyzer"
python app.py
```

If `pip` and `python` are not recognized, use the full path:

```bash
C:\Users\ameyp\AppData\Local\Python\pythoncore-3.15-64\python.exe -m pip install matplotlib
cd "c:\Amey\Devl mini project\ecommerce_analyzer"
C:\Users\ameyp\AppData\Local\Python\pythoncore-3.15-64\python.exe app.py
```
