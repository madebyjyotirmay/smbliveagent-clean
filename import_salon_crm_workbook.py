"""Convert a Salon CRM 'Combined Sales' workbook into the local CRM format.

The source workbook is never changed. Its closed sales rows become canonical CSV
files, which are then passed to the autonomous agent as one complete CRM run.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pandas as pd

from agent_runtime import DATA_DIR, run_agent


def customer_key(name: object) -> str:
    return "guest:" + re.sub(r"\s+", " ", str(name).strip().lower())


def import_workbook(path: Path, run: bool = True) -> dict[str, object]:
    sales = pd.read_excel(path, sheet_name="Combined Sales")
    required = {"Guest", "ServiceName", "Sale Date", "Sale Value", "Invoice No", "Status"}
    missing = required.difference(sales.columns)
    if missing:
        raise ValueError(f"Combined Sales is missing: {', '.join(sorted(missing))}")

    sales = sales.loc[sales["Status"].astype(str).str.strip().str.casefold().eq("closed")].copy()
    sales["visit_date"] = pd.to_datetime(sales["Sale Date"], dayfirst=True, errors="coerce")
    sales["amount"] = pd.to_numeric(sales["Sale Value"], errors="coerce")
    sales["guest_name"] = sales["Guest"].astype(str).str.strip()
    sales = sales.loc[sales["visit_date"].notna() & sales["amount"].notna() & sales["guest_name"].ne("")].copy()
    sales["customer_id"] = sales["guest_name"].map(customer_key)

    inbox = DATA_DIR / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    customers = sales[["customer_id", "guest_name"]].drop_duplicates().rename(columns={"guest_name": "name"})
    if "GuestCode" in sales.columns:
        guest_codes = sales[["customer_id", "GuestCode"]].dropna().drop_duplicates("customer_id").rename(columns={"GuestCode": "external_guest_code"})
        customers = customers.merge(guest_codes, on="customer_id", how="left")
    # An invoice can contain repeated service lines; preserve every ledger row.
    # The source row is stable for a given exported workbook and makes the CRM
    # event identity unique even when invoice/service/value are the same.
    receipt = sales["Receipt No"].astype(str) if "Receipt No" in sales.columns else ""
    appointments = pd.DataFrame({
        "transaction_id": sales["Invoice No"].astype(str) + "|" + receipt + "|row:" + sales.index.astype(str),
        "customer_id": sales["customer_id"],
        "appointment_date": sales["visit_date"].dt.date.astype(str),
        "service": sales["ServiceName"].astype(str).str.strip(),
        "amount": sales["amount"],
    })
    customers_path, appointments_path = inbox / "customers.csv", inbox / "appointments.csv"
    customers.to_csv(customers_path, index=False)
    appointments.to_csv(appointments_path, index=False)

    result: dict[str, object] = {
        "source": str(path), "closed_sales_imported": len(appointments), "customers_imported": len(customers),
        "data_through": appointments["appointment_date"].max(), "customers_csv": str(customers_path), "appointments_csv": str(appointments_path),
    }
    if run:
        result["agent_run"] = run_agent(customers_path.read_text(), appointments_path.read_text())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import a Salon CRM Combined Sales workbook into the local CRM.")
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--import-only", action="store_true", help="Write canonical CSVs but do not run the agent.")
    args = parser.parse_args()
    result = import_workbook(args.workbook, run=not args.import_only)
    print({key: value for key, value in result.items() if key != "agent_run"})
    if "agent_run" in result:
        run_result = result["agent_run"]
        print({"run_id": run_result["run_id"], "status": run_result["run_status"], "campaign": run_result["recommended_campaign"]})
