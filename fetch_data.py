"""Download the raw public data behind the dashboard into raw/.

Sources
  1. Eurostat isoc_ec_ibos  - online purchases by origin of seller, % of individuals 16-74
  2. Eurostat demo_pjan     - population on 1 January by single year of age (summed 16-74)
  3. EC DG TAXUD TEDB       - standard VAT rate per member state, in force on VAT_DATE

Run:  python fetch_data.py
"""
import json
from pathlib import Path

import requests

RAW = Path(__file__).parent / "raw"
RAW.mkdir(exist_ok=True)

EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
TEDB = "https://ec.europa.eu/taxation_customs/tedb/rest-api/"

SHOPPER_YEAR = "2023"     # last year Eurostat published the seller-origin breakdown
VAT_DATE = "2026/12/05"   # rates a brand entering today would charge


def save(name, payload):
    path = RAW / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"saved {path.name}")


def eurostat(dataset, params):
    r = requests.get(EUROSTAT + dataset, params=[("format", "JSON"), ("lang", "EN")] + params, timeout=120)
    r.raise_for_status()
    return r.json()


def main():
    save(f"eurostat_isoc_ec_ibos_{SHOPPER_YEAR}.json", eurostat("isoc_ec_ibos", [
        ("ind_type", "IND_TOTAL"), ("unit", "PC_IND"), ("time", SHOPPER_YEAR)]))

    ages = [("age", f"Y{a}") for a in range(16, 75)]
    save(f"eurostat_demo_pjan_{SHOPPER_YEAR}_age16-74.json", eurostat("demo_pjan", [
        ("sex", "T"), ("unit", "NR"), ("time", SHOPPER_YEAR)] + ages))

    config = requests.get(TEDB + "configurations", timeout=60).json()
    body = {"searchForm": {"selectedMemberStates": [c["id"] for c in config["countries"]],
                           "dateFrom": None, "dateTo": VAT_DATE, "selectedCategories": [],
                           "selectedCnCodes": [], "selectedCpaCodes": []},
            "availableFacets": None, "selectedFacets": None}
    r = requests.post(TEDB + "vatSearch", json=body, timeout=180)
    r.raise_for_status()
    result = r.json()
    # Keep only the standard-rate rows; the full response is ~5 MB of reduced-rate detail.
    save("tedb_vat_standard_rates.json", {
        "query": body, "tedb_last_update": config.get("updateDate"),
        "result": [x for x in result["result"] if x["type"] == "STANDARD"]})


if __name__ == "__main__":
    main()
