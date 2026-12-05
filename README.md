# eu-market-entry-dashboard
Which EU markets should a UK Based company enter next?

**[View the live dashboard](https://<your-username>.github.io/<repo-name>/dashboard.html)**

![Dashboard preview](EU_Markets.png)

A one-screen dashboard built from public EU data to answer one question: where should a UK brand sell cross-border next?

**Takeaway:** France. 10.0m people there already buy online from non-EU sellers (1 in 4 of the EU total), and its 20% VAT matches the UK's.

## Data
- Eurostat `isoc_ec_ibos`: % of people buying online from non-EU sellers, 2023 (since Brexit, UK sellers count as non-EU)
- Eurostat `demo_pjan`: population aged 16 to 74, 2023
- European Commission TEDB: standard VAT rates, Dec 2026

Full links and method in `data_sources.txt`.

## Rebuild
    python fetch_data.py
    python build_dashboard.py
