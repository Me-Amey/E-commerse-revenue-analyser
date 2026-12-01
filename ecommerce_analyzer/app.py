import sqlite3
import csv
import os
import tkinter as tk
from tkinter import ttk, messagebox
import matplotlib.pyplot as plt
import matplotlib.backends.backend_tkagg as tkagg

DB_FILE = "ecommerce.db"
OUTPUT_DIR = "output"
os.makedirs(OUTPUT_DIR, exist_ok=True)


# ─────────────────────────────────────────────
#  Helpers — read CSV into list of dicts
# ─────────────────────────────────────────────

def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ─────────────────────────────────────────────
#  STEP 1 — Load and clean the three CSV files
# ─────────────────────────────────────────────

def load_and_clean():
    orders  = read_csv("data/orders.csv")
    items   = read_csv("data/order_items.csv")
    refunds = read_csv("data/refunds.csv")

    issues = []

    # --- orders: remove duplicates, fill missing fields ---
    seen = set()
    unique_orders = []
    dupes = 0
    for row in orders:
        if row["order_id"] in seen:
            dupes += 1
        else:
            seen.add(row["order_id"])
            if not row.get("status", "").strip():
                row["status"] = "unknown"
                issues.append(f"Order {row['order_id']} had no status — set to 'unknown'.")
            if not row.get("campaign", "").strip():
                row["campaign"] = "NONE"
            unique_orders.append(row)
    if dupes:
        issues.append(f"Removed {dupes} duplicate order(s).")
    orders = unique_orders

    # --- items: fill missing quantity ---
    for row in items:
        if not row.get("quantity", "").strip():
            issues.append(f"Item {row['item_id']} had no quantity — set to 1.")
            row["quantity"] = "1"
        if not row.get("discount_pct", "").strip():
            row["discount_pct"] = "0"

    # --- refunds: remove zero/negative amounts ---
    valid_refunds = []
    for row in refunds:
        try:
            amt = float(row["refund_amount"])
        except ValueError:
            amt = 0
        if amt <= 0:
            issues.append(f"Refund {row['refund_id']} had invalid amount — removed.")
        else:
            valid_refunds.append(row)
    refunds = valid_refunds

    with open(f"{OUTPUT_DIR}/data_quality_report.txt", "w", encoding="utf-8") as f:
        f.write("DATA QUALITY EXCEPTION REPORT\n")
        f.write("=" * 40 + "\n")
        if issues:
            for line in issues:
                f.write(f"  - {line}\n")
        else:
            f.write("  No issues found.\n")

    return orders, items, refunds, issues


# ─────────────────────────────────────────────
#  STEP 2 — Reconcile orders into flat records
# ─────────────────────────────────────────────

def reconcile(orders, items, refunds):
    order_map = {o["order_id"]: o for o in orders}

    refund_totals = {}
    for r in refunds:
        oid = r["order_id"]
        refund_totals[oid] = refund_totals.get(oid, 0) + float(r["refund_amount"])

    # count lines per order so refund is split evenly
    lines_per_order = {}
    for item in items:
        oid = item["order_id"]
        lines_per_order[oid] = lines_per_order.get(oid, 0) + 1

    records = []
    for item in items:
        oid   = item["order_id"]
        order = order_map.get(oid, {})
        status = order.get("status", "unknown")

        qty      = int(item["quantity"])
        price    = float(item["unit_price"])
        cost     = float(item["unit_cost"])
        disc     = float(item["discount_pct"])

        line_revenue = price * qty * (1 - disc / 100)
        line_cost    = cost * qty
        line_profit  = line_revenue - line_cost

        if status == "cancelled":
            line_revenue = 0.0
            line_profit  = 0.0

        refund_share = refund_totals.get(oid, 0) / lines_per_order.get(oid, 1)
        net_revenue  = line_revenue - refund_share
        net_profit   = line_profit  - refund_share

        records.append({
            "item_id":      item["item_id"],
            "order_id":     oid,
            "product_id":   item["product_id"],
            "product_name": item["product_name"],
            "category":     item["category"],
            "quantity":     qty,
            "unit_price":   price,
            "unit_cost":    cost,
            "discount_pct": disc,
            "line_revenue": round(line_revenue, 2),
            "line_cost":    round(line_cost, 2),
            "line_profit":  round(line_profit, 2),
            "refund_share": round(refund_share, 2),
            "net_revenue":  round(net_revenue, 2),
            "net_profit":   round(net_profit, 2),
            "status":       status,
            "customer_id":  order.get("customer_id", ""),
            "customer_name":order.get("customer_name", ""),
            "segment":      order.get("segment", ""),
            "campaign":     order.get("campaign", "NONE"),
            "order_date":   order.get("order_date", ""),
        })

    # save reconciled CSV
    if records:
        keys = list(records[0].keys())
        with open(f"{OUTPUT_DIR}/reconciled_orders.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            writer.writerows(records)

    return records


# ─────────────────────────────────────────────
#  STEP 3 — SQLite database
# ─────────────────────────────────────────────

def init_db(records):
    conn = sqlite3.connect(DB_FILE)
    conn.execute("DROP TABLE IF EXISTS order_lines")
    conn.execute("""
        CREATE TABLE order_lines (
            item_id TEXT, order_id TEXT, product_id TEXT, product_name TEXT,
            category TEXT, quantity INTEGER, unit_price REAL, unit_cost REAL,
            discount_pct REAL, line_revenue REAL, line_cost REAL, line_profit REAL,
            refund_share REAL, net_revenue REAL, net_profit REAL,
            status TEXT, customer_id TEXT, customer_name TEXT,
            segment TEXT, campaign TEXT, order_date TEXT
        )
    """)
    for r in records:
        conn.execute("""
            INSERT INTO order_lines VALUES (
                :item_id,:order_id,:product_id,:product_name,:category,
                :quantity,:unit_price,:unit_cost,:discount_pct,
                :line_revenue,:line_cost,:line_profit,:refund_share,
                :net_revenue,:net_profit,:status,:customer_id,
                :customer_name,:segment,:campaign,:order_date
            )
        """, r)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS manual_adjustments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT, note TEXT, adjustment_amount REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def get_conn():
    return sqlite3.connect(DB_FILE)


# ─────────────────────────────────────────────
#  STEP 4 — Summary queries
# ─────────────────────────────────────────────

def query(sql):
    conn = get_conn()
    cur = conn.execute(sql)
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    conn.close()
    return cols, rows


def summary_by_product():
    return query("""
        SELECT product_name, category,
               ROUND(SUM(net_revenue),2) AS total_net_revenue,
               ROUND(SUM(net_profit),2)  AS total_profit,
               SUM(quantity)             AS units_sold
        FROM order_lines WHERE status != 'cancelled'
        GROUP BY product_name ORDER BY total_net_revenue DESC
    """)


def summary_by_segment():
    return query("""
        SELECT segment,
               COUNT(DISTINCT order_id)   AS orders,
               ROUND(SUM(net_revenue),2)  AS total_net_revenue,
               ROUND(SUM(net_profit),2)   AS total_profit
        FROM order_lines WHERE status != 'cancelled'
        GROUP BY segment ORDER BY total_net_revenue DESC
    """)


def summary_by_campaign():
    return query("""
        SELECT campaign,
               COUNT(DISTINCT order_id)   AS orders,
               ROUND(SUM(net_revenue),2)  AS total_net_revenue,
               ROUND(SUM(net_profit),2)   AS total_profit
        FROM order_lines
        GROUP BY campaign ORDER BY total_net_revenue DESC
    """)


# ─────────────────────────────────────────────
#  STEP 5 — Chart
# ─────────────────────────────────────────────

def build_chart(parent_frame):
    cols, rows = summary_by_product()
    names    = [r[0] for r in rows]
    revenues = [r[2] for r in rows]
    profits  = [r[3] for r in rows]

    colors = ["#4C72B0","#DD8452","#55A868","#C44E52",
              "#8172B2","#937860","#DA8BC3","#8C8C8C","#CCB974"]

    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    fig.suptitle("Revenue Dashboard", fontsize=13, fontweight="bold")

    axes[0].barh(names, revenues, color=colors[:len(names)])
    axes[0].set_xlabel("Net Revenue (₹)")
    axes[0].set_title("Net Revenue by Product")
    axes[0].invert_yaxis()

    axes[1].barh(names, profits, color=colors[:len(names)])
    axes[1].set_xlabel("Net Profit (₹)")
    axes[1].set_title("Net Profit by Product")
    axes[1].invert_yaxis()

    fig.tight_layout()
    fig.savefig(f"{OUTPUT_DIR}/revenue_dashboard.png", dpi=120, bbox_inches="tight")

    canvas = tkagg.FigureCanvasTkAgg(fig, master=parent_frame)
    canvas.draw()
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)


# ─────────────────────────────────────────────
#  STEP 6 — GUI
# ─────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self, issues):
        super().__init__()
        self.title("E-Commerce Revenue Analyzer")
        self.geometry("1100x680")
        self.issues = issues
        self._build_ui()

    def _build_ui(self):
        nb = ttk.Notebook(self)
        nb.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        tabs = {}
        for name in ("Dashboard", "By Product", "By Segment", "By Campaign",
                     "Adjustments", "Data Quality"):
            f = ttk.Frame(nb)
            nb.add(f, text=f"  {name}  ")
            tabs[name] = f

        build_chart(tabs["Dashboard"])
        self._build_table(tabs["By Product"],  *summary_by_product())
        self._build_table(tabs["By Segment"],  *summary_by_segment())
        self._build_table(tabs["By Campaign"], *summary_by_campaign())
        self._build_adjustments(tabs["Adjustments"])
        self._build_quality(tabs["Data Quality"])

    def _build_table(self, parent, cols, rows):
        frame = ttk.Frame(parent)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        tree = ttk.Treeview(frame, columns=cols, show="headings", height=15)
        for col in cols:
            tree.heading(col, text=col.replace("_", " ").title())
            tree.column(col, width=160, anchor="center")
        for row in rows:
            tree.insert("", tk.END, values=row)

        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscroll=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_adjustments(self, parent):
        top = ttk.LabelFrame(parent, text="Add Manual Adjustment", padding=10)
        top.pack(fill=tk.X, padx=10, pady=10)

        ttk.Label(top, text="Order ID:").grid(row=0, column=0, padx=5, sticky="w")
        self.adj_order = ttk.Entry(top, width=15)
        self.adj_order.grid(row=0, column=1, padx=5)

        ttk.Label(top, text="Note:").grid(row=0, column=2, padx=5, sticky="w")
        self.adj_note = ttk.Entry(top, width=30)
        self.adj_note.grid(row=0, column=3, padx=5)

        ttk.Label(top, text="Amount (₹):").grid(row=0, column=4, padx=5, sticky="w")
        self.adj_amount = ttk.Entry(top, width=12)
        self.adj_amount.grid(row=0, column=5, padx=5)

        ttk.Button(top, text="Add", command=self._add_adj).grid(row=0, column=6, padx=10)

        bottom = ttk.LabelFrame(parent, text="Existing Adjustments", padding=10)
        bottom.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        cols = ("id", "order_id", "note", "adjustment_amount", "created_at")
        self.adj_tree = ttk.Treeview(bottom, columns=cols, show="headings", height=12)
        for col in cols:
            self.adj_tree.heading(col, text=col.replace("_", " ").title())
            self.adj_tree.column(col, width=160, anchor="center")
        self.adj_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        ttk.Button(parent, text="Delete Selected",
                   command=self._delete_adj).pack(pady=5)
        self._refresh_adj()

    def _add_adj(self):
        oid    = self.adj_order.get().strip()
        note   = self.adj_note.get().strip()
        amount = self.adj_amount.get().strip()
        if not oid or not amount:
            messagebox.showwarning("Missing fields", "Order ID and Amount are required.")
            return
        try:
            amount = float(amount)
        except ValueError:
            messagebox.showerror("Invalid", "Amount must be a number.")
            return
        conn = get_conn()
        conn.execute(
            "INSERT INTO manual_adjustments (order_id,note,adjustment_amount) VALUES (?,?,?)",
            (oid, note, amount)
        )
        conn.commit()
        conn.close()
        self.adj_order.delete(0, tk.END)
        self.adj_note.delete(0, tk.END)
        self.adj_amount.delete(0, tk.END)
        self._refresh_adj()

    def _delete_adj(self):
        sel = self.adj_tree.selection()
        if not sel:
            messagebox.showinfo("Select a row", "Click a row first.")
            return
        row_id = self.adj_tree.item(sel[0])["values"][0]
        conn = get_conn()
        conn.execute("DELETE FROM manual_adjustments WHERE id=?", (row_id,))
        conn.commit()
        conn.close()
        self._refresh_adj()

    def _refresh_adj(self):
        for row in self.adj_tree.get_children():
            self.adj_tree.delete(row)
        conn = get_conn()
        for row in conn.execute("SELECT * FROM manual_adjustments").fetchall():
            self.adj_tree.insert("", tk.END, values=row)
        conn.close()

    def _build_quality(self, parent):
        frame = ttk.LabelFrame(parent, text="Data Quality Issues Found", padding=15)
        frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)

        text = tk.Text(frame, font=("Consolas", 11), wrap=tk.WORD, bg="#fafafa")
        text.pack(fill=tk.BOTH, expand=True)
        if self.issues:
            for issue in self.issues:
                text.insert(tk.END, f"  ⚠  {issue}\n\n")
        else:
            text.insert(tk.END, "  ✓  All checks passed. No issues found.")
        text.config(state=tk.DISABLED)


# ─────────────────────────────────────────────
#  Entry point
# ─────────────────────────────────────────────

if __name__ == "__main__":
    print("Loading and cleaning data...")
    orders, items, refunds, issues = load_and_clean()

    print("Reconciling orders...")
    records = reconcile(orders, items, refunds)

    print("Building database...")
    init_db(records)

    print("Launching dashboard...")
    App(issues).mainloop()
