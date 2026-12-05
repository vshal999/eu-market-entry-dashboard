"""Turn the raw files in raw/ into data/eu_markets.csv and dashboard.html.

Question: which EU market should a UK brand enter next?

Since 2021 a UK seller is a non-EU seller to EU shoppers, so demand is measured as
the share of people (16-74) who bought online from sellers outside the EU in the
last 3 months (Eurostat I_BPG_WRLD). Multiplying by population 16-74 gives the
number of people a UK brand could plausibly reach. VAT is the standard rate the
brand would charge (IOSS / OSS charge the buyer's local rate).

Run:  python build_dashboard.py      (after python fetch_data.py)
"""
import csv
import html
import itertools
import json
from pathlib import Path

ROOT = Path(__file__).parent
RAW = ROOT / "raw"
OUT_CSV = ROOT / "data" / "eu_markets.csv"
OUT_HTML = ROOT / "dashboard.html"

SHOPPER_YEAR = "2023"
VAT_DATE_LABEL = "5 Dec 2026"
UK_VAT = 20.0

NAMES = {
    "AT": "Austria", "BE": "Belgium", "BG": "Bulgaria", "CY": "Cyprus", "CZ": "Czechia",
    "DE": "Germany", "DK": "Denmark", "EE": "Estonia", "EL": "Greece", "ES": "Spain",
    "FI": "Finland", "FR": "France", "HR": "Croatia", "HU": "Hungary", "IE": "Ireland",
    "IT": "Italy", "LT": "Lithuania", "LU": "Luxembourg", "LV": "Latvia", "MT": "Malta",
    "NL": "Netherlands", "PL": "Poland", "PT": "Portugal", "RO": "Romania", "SE": "Sweden",
    "SI": "Slovenia", "SK": "Slovakia",
}


# ---------------------------------------------------------------- data

def load(name):
    return json.loads((RAW / name).read_text(encoding="utf-8"))


def jsonstat_cells(d):
    """Expand a Eurostat JSON-stat response into {(dim values...): value}."""
    dims = d["id"]
    cats = [sorted(d["dimension"][k]["category"]["index"],
                   key=d["dimension"][k]["category"]["index"].get) for k in dims]
    return dims, {combo: d["value"][str(n)]
                  for n, combo in enumerate(itertools.product(*cats)) if str(n) in d["value"]}


def build_table():
    dims, cells = jsonstat_cells(load(f"eurostat_isoc_ec_ibos_{SHOPPER_YEAR}.json"))
    gi, ii = dims.index("geo"), dims.index("indic_is")
    shop = {}
    for k, v in cells.items():
        shop.setdefault(k[gi], {})[k[ii]] = v

    dims, cells = jsonstat_cells(load(f"eurostat_demo_pjan_{SHOPPER_YEAR}_age16-74.json"))
    gi = dims.index("geo")
    pop = {}
    for k, v in cells.items():
        pop[k[gi]] = pop.get(k[gi], 0) + v

    vat = {}
    for row in load("tedb_vat_standard_rates.json")["result"]:
        # Rows commented "VAT - <region/import> -" are territorial variants
        # (e.g. Canary Islands 7%); the uncommented/legal-reference row is the mainland rate.
        mainland = {r["value"] for r in row["rates"] if not (r["comments"] or "").startswith("VAT - ")}
        assert len(mainland) == 1, (row["isoCode"], mainland)
        vat[row["isoCode"]] = mainland.pop()

    eu_avg = shop["EU27_2020"]["I_BPG_WRLD"]
    rows = []
    for geo, name in NAMES.items():
        pct = shop[geo]["I_BPG_WRLD"]
        buyers = pct / 100 * pop[geo] / 1e6
        rows.append({"geo": geo, "country": name, "non_eu_buyers_pct": pct,
                     "other_eu_buyers_pct": shop[geo]["I_BPG_EU"], "vat_standard": vat[geo],
                     "pop_16_74_m": pop[geo] / 1e6, "non_eu_buyers_m": buyers})
    total = sum(r["non_eu_buyers_m"] for r in rows)
    for r in rows:
        r["share_of_eu_buyers_pct"] = 100 * r["non_eu_buyers_m"] / total
        r["sweet_spot"] = r["non_eu_buyers_pct"] > eu_avg and r["vat_standard"] <= UK_VAT
    return rows, eu_avg, total


def write_csv(rows):
    OUT_CSV.parent.mkdir(exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in sorted(rows, key=lambda r: -r["non_eu_buyers_m"]):
            w.writerow({k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()})


# ---------------------------------------------------------------- page

def esc(s):
    return html.escape(str(s), quote=True)


def fmt_pct(v):
    return f"{v:.0f}%" if v == int(v) else f"{v:.1f}%"


def build_html(rows, eu_avg, total):
    by_buyers = sorted(rows, key=lambda r: -r["non_eu_buyers_m"])
    lead = max((r for r in rows if r["sweet_spot"]), key=lambda r: r["non_eu_buyers_m"])
    de = next(r for r in rows if r["geo"] == "DE")
    one_in = round(100 / lead["share_of_eu_buyers_pct"])
    same_as_uk = lead["vat_standard"] == UK_VAT

    headline = (f'Enter {lead["country"]} first: {lead["non_eu_buyers_m"]:.1f}m people there already buy '
                f'from non-EU sellers, 1 in {one_in} of the EU total, at '
                + ("the same 20% VAT a UK brand charges at home." if same_as_uk
                   else f'{fmt_pct(lead["vat_standard"])} VAT.'))
    de_note = (f'Germany is the largest market, but only {de["non_eu_buyers_pct"]:.1f}% of its shoppers '
               f'buy outside the EU.')

    top5 = "".join(
        f'<tr><td class="rank">{i}</td><td><span class="key {"hi" if r["sweet_spot"] else "lo"}"></span>'
        f'{esc(r["country"])}</td><td class="num">{r["non_eu_buyers_m"]:.1f}m</td>'
        f'<td class="num">{r["share_of_eu_buyers_pct"]:.0f}%</td>'
        f'<td class="num">{fmt_pct(r["vat_standard"])}</td></tr>'
        for i, r in enumerate(by_buyers[:5], 1))

    chart_data = {
        "euAvg": round(eu_avg, 2), "ukVat": UK_VAT,
        "rows": [{"geo": r["geo"], "name": r["country"], "pct": r["non_eu_buyers_pct"],
                  "vat": r["vat_standard"], "buyers": round(r["non_eu_buyers_m"], 3),
                  "hi": r["sweet_spot"]} for r in rows],
    }

    fill = {
        "HEADLINE": esc(headline), "DE_NOTE": esc(de_note), "TOP5": top5,
        "TOP5_SHARE": f'{sum(r["share_of_eu_buyers_pct"] for r in by_buyers[:5]):.0f}',
        "TOTAL": f"{total:.1f}", "YEAR": SHOPPER_YEAR, "VAT_DATE": VAT_DATE_LABEL,
        "EU_AVG": f"{eu_avg:.1f}", "DATA": json.dumps(chart_data, separators=(",", ":")),
    }
    page = TEMPLATE
    for k, v in fill.items():
        page = page.replace("%%" + k + "%%", v)
    assert "%%" not in page
    return page


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EU Market Entry for UK Brands</title>
<link rel="icon" href="data:,">
<style>
:root {
  color-scheme: light;
  --page: #f9f9f7; --surface: #fcfcfb; --ink: #0b0b0b; --ink-2: #52514e; --muted: #898781;
  --grid: #e1e0d9; --axis: #c3c2b7; --border: rgba(11,11,11,0.10);
  --hi: #2a78d6; --lo: #c9c8c0; --zone: rgba(42,120,214,0.08); --ref: #52514e;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --page: #0d0d0d; --surface: #1a1a19; --ink: #ffffff; --ink-2: #c3c2b7; --muted: #898781;
    --grid: #2c2c2a; --axis: #383835; --border: rgba(255,255,255,0.10);
    --hi: #3987e5; --lo: #4a4a46; --zone: rgba(57,135,229,0.12); --ref: #c3c2b7;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --page: #0d0d0d; --surface: #1a1a19; --ink: #ffffff; --ink-2: #c3c2b7; --muted: #898781;
  --grid: #2c2c2a; --axis: #383835; --border: rgba(255,255,255,0.10);
  --hi: #3987e5; --lo: #4a4a46; --zone: rgba(57,135,229,0.12); --ref: #c3c2b7;
}
* { box-sizing: border-box; margin: 0; }
html, body { height: 100%; }
body {
  background: var(--page); color: var(--ink);
  font: 13px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif;
  display: flex; flex-direction: column; height: 100vh; min-height: 620px;
  padding: 22px 32px 14px; gap: 16px;
}
header h1 { font-size: 24px; font-weight: 650; line-height: 1.2; letter-spacing: -0.01em; }
header .insight { font-size: 15px; font-weight: 600; margin-top: 6px; max-width: 1000px; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 20px; margin-top: 10px; color: var(--muted); font-size: 12px; }
.key { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; }
.key.hi { background: var(--hi); } .key.lo { background: var(--lo); }
main {
  flex: 1; min-height: 0; display: grid; gap: 16px;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr) minmax(0, 1.15fr);
}
.card {
  background: var(--surface); border: 1px solid var(--border); border-radius: 8px;
  padding: 14px 18px 10px; display: flex; flex-direction: column; min-height: 0; overflow: hidden;
}
.card.wide { grid-column: 1 / -1; }
.card h2 { font-size: 13px; font-weight: 600; }
.card .note { color: var(--muted); font-size: 12px; margin-top: 2px; }
.chart { flex: 1; min-height: 0; position: relative; margin-top: 8px; }
.chart svg { position: absolute; inset: 0; overflow: visible; }
.split { flex: 1; display: grid; grid-template-columns: minmax(0, 1.75fr) minmax(0, 1fr); gap: 36px; min-height: 0; }
.split > div { display: flex; flex-direction: column; min-height: 0; }
table { border-collapse: collapse; width: 100%; margin-top: clamp(6px, 1.4vh, 14px); font-variant-numeric: tabular-nums; }
th { text-align: left; font-weight: 500; color: var(--muted); font-size: 12px; padding: 4px 6px; border-bottom: 1px solid var(--axis); }
td { padding: clamp(3px, 0.9vh, 8px) 6px; border-bottom: 1px solid var(--grid); }
th.num, td.num { text-align: right; }
td.rank { color: var(--muted); width: 18px; }
footer { color: var(--muted); font-size: 11px; line-height: 1.45; flex: none; }
svg text { font-family: inherit; }
.grid { stroke: var(--grid); stroke-width: 1; }
.axis { stroke: var(--axis); stroke-width: 1; }
.ref { stroke: var(--ref); stroke-width: 1; stroke-dasharray: 3 3; }
.tick { fill: var(--muted); font-size: 11px; }
.tick.hi { fill: var(--ink-2); font-weight: 600; }
.ref-label { fill: var(--ink-2); font-size: 11px; }
.axis-title { fill: var(--muted); font-size: 11.5px; }
.mark.hi, .dot.hi { fill: var(--hi); }
.mark.lo, .dot.lo { fill: var(--lo); }
.dot { stroke: var(--surface); stroke-width: 2; }
.dot-label { fill: var(--ink-2); font-size: 12px; }
.zone { fill: var(--zone); }
.zone-label { fill: var(--ink-2); font-size: 11.5px; font-weight: 500; }
.hit:hover .mark, .hit:hover .dot { opacity: 0.8; }
#tip {
  position: fixed; pointer-events: none; background: var(--ink); color: var(--surface);
  font-size: 12px; padding: 5px 8px; border-radius: 4px; opacity: 0; transition: opacity .08s; max-width: 280px;
}
</style>
</head>
<body>
<header>
  <h1>Which EU markets should a UK company enter next?</h1>
  <p class="insight">%%HEADLINE%%</p>
  <div class="legend">
    <span><span class="key hi"></span>Sweet spot: demand above EU average (%%EU_AVG%%%), VAT at or below UK 20%</span>
    <span><span class="key lo"></span>Other EU markets</span>
  </div>
</header>
<main>
  <section class="card">
    <h2>Demand: % who bought online from non-EU sellers</h2>
    <div class="note">Ages 16 to 74, last 3 months, %%YEAR%%. UK sellers count as non-EU since Brexit.</div>
    <div class="chart" id="demand"></div>
  </section>
  <section class="card">
    <h2>Cost: standard VAT rate charged to the buyer</h2>
    <div class="note">Collected by a UK seller under IOSS/OSS, %%VAT_DATE%%.</div>
    <div class="chart" id="vat"></div>
  </section>
  <section class="card wide">
    <div class="split">
      <div>
        <h2>Demand vs VAT</h2>
        <div class="note">Dot size = people buying from non-EU sellers. %%DE_NOTE%%</div>
        <div class="chart" id="scatter"></div>
      </div>
      <div>
        <h2>Top 5 markets by reachable shoppers</h2>
        <div class="note">These five hold %%TOP5_SHARE%%% of the EU's %%TOTAL%%m non-EU online shoppers.</div>
        <table>
          <thead><tr><th></th><th>Market</th><th class="num">Shoppers</th><th class="num">Share of EU</th><th class="num">VAT</th></tr></thead>
          <tbody>%%TOP5%%</tbody>
        </table>
      </div>
    </div>
  </section>
</main>
<footer>
  Sources: Eurostat isoc_ec_ibos (I_BPG_WRLD) and demo_pjan, %%YEAR%%, latest published; European Commission TEDB standard VAT rates, %%VAT_DATE%% (mainland).
  Shoppers = % buying from non-EU sellers &times; population aged 16 to 74.
</footer>
<div id="tip" role="tooltip"></div>
<script>
const DATA = %%DATA%%;
const NS = "http://www.w3.org/2000/svg";
const fmtPct = v => (Number.isInteger(v) ? v : v.toFixed(1)) + "%";

function add(parent, tag, attrs, text) {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (text != null) n.textContent = text;
  parent.appendChild(n);
  return n;
}

function canvas(host) {
  host.replaceChildren();
  const W = host.clientWidth, H = host.clientHeight;
  return [add(host, "svg", {width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img"}), W, H];
}

// Sorted single-measure column chart; bars <= 18px with a 4px rounded data-end.
function columns(host, rows, key, ref, refLabel, yMax, tip) {
  const [svg, W, H] = canvas(host);
  const L = 34, R = 4, T = 10, B = 20, pw = W - L - R, ph = H - T - B;
  const slot = pw / rows.length, bw = Math.max(4, Math.min(18, slot - 5));
  const y = v => T + ph - v / yMax * ph;
  for (let t = 0; t <= yMax; t += 10) {
    add(svg, "line", {class: "grid", x1: L, x2: W - R, y1: y(t), y2: y(t)});
    add(svg, "text", {class: "tick", x: L - 6, y: y(t) + 4, "text-anchor": "end"}, t + "%");
  }
  rows.forEach((r, i) => {
    const x = L + i * slot + (slot - bw) / 2, top = y(r[key]), base = y(0), rad = Math.min(4, (base - top) / 2);
    const g = add(svg, "g", {class: "hit", "data-tip": tip(r)});
    add(g, "rect", {x: L + i * slot, y: T, width: slot, height: ph, fill: "transparent"});
    add(g, "path", {class: "mark " + (r.hi ? "hi" : "lo"),
      d: `M${x},${base}V${top + rad}Q${x},${top} ${x + rad},${top}H${x + bw - rad}Q${x + bw},${top} ${x + bw},${top + rad}V${base}Z`});
    add(svg, "text", {class: "tick" + (r.hi ? " hi" : ""), x: L + i * slot + slot / 2, y: H - 4, "text-anchor": "middle"}, r.geo);
  });
  add(svg, "line", {class: "axis", x1: L, x2: W - R, y1: y(0), y2: y(0)});
  add(svg, "line", {class: "ref", x1: L, x2: W - R, y1: y(ref), y2: y(ref)});
  add(svg, "text", {class: "ref-label", x: W - R, y: y(ref) - 6, "text-anchor": "end"}, refLabel);
}

// Demand (%) vs VAT; dot area proportional to reachable shoppers.
function scatter(host) {
  const [svg, W, H] = canvas(host);
  const L = 38, R = 12, T = 8, B = 34, pw = W - L - R, ph = H - T - B;
  const [x0, x1, y0, y1] = [16, 28, 0, 35];
  const x = v => L + (v - x0) / (x1 - x0) * pw, y = v => T + ph - (v - y0) / (y1 - y0) * ph;
  add(svg, "rect", {class: "zone", x: x(x0), y: y(y1), width: x(DATA.ukVat + 0.5) - x(x0), height: y(DATA.euAvg) - y(y1)});
  add(svg, "text", {class: "zone-label", x: x(x0) + 8, y: y(DATA.euAvg) - 8}, "High demand, VAT at or below UK 20%");
  for (let t = 0; t <= 30; t += 10) {
    add(svg, "line", {class: "grid", x1: L, x2: W - R, y1: y(t), y2: y(t)});
    add(svg, "text", {class: "tick", x: L - 6, y: y(t) + 4, "text-anchor": "end"}, t + "%");
  }
  const step = pw < 420 ? 4 : 2;
  for (let t = x0; t <= x1; t += step)
    add(svg, "text", {class: "tick", x: x(t), y: T + ph + 16, "text-anchor": "middle"}, t + "%");
  add(svg, "line", {class: "axis", x1: L, x2: W - R, y1: y(0), y2: y(0)});
  add(svg, "text", {class: "axis-title", x: L + pw / 2, y: H - 2, "text-anchor": "middle"}, "Standard VAT rate a UK brand must charge");
  const labels = {FR: [1, 4], ES: [1, 4], DE: [-1, 4], IT: [1, 4], NL: [1, -4], IE: [1, 4], MT: [1, 4],
                  AT: [1, 4], HU: [-1, -8], PL: [1, 4], CY: [1, 4], LU: [1, 4]};
  const k = Math.max(3, Math.min(4.5, ph / 55));
  [...DATA.rows].sort((a, b) => b.buyers - a.buyers).forEach(r => {   // big dots first, small on top
    const cx = x(r.vat), cy = y(r.pct), rad = Math.max(4.5, k * Math.sqrt(r.buyers));
    const g = add(svg, "g", {class: "hit",
      "data-tip": `${r.name}: ${r.pct.toFixed(1)}% buy from non-EU sellers, ${r.buyers.toFixed(1)}m people, VAT ${fmtPct(r.vat)}`});
    add(g, "circle", {class: "dot " + (r.hi ? "hi" : "lo"), cx, cy, r: rad});
    const lb = labels[r.geo];
    if (lb) add(svg, "text", {class: "dot-label", x: cx + lb[0] * (rad + 6), y: cy + lb[1],
                              "text-anchor": lb[0] > 0 ? "start" : "end"}, r.name);
  });
}

function draw() {
  columns(document.getElementById("demand"), [...DATA.rows].sort((a, b) => b.pct - a.pct), "pct",
          DATA.euAvg, `EU average ${DATA.euAvg.toFixed(1)}%`, 35,
          r => `${r.name}: ${r.pct.toFixed(1)}% (${r.buyers.toFixed(1)}m people)`);
  columns(document.getElementById("vat"), [...DATA.rows].sort((a, b) => a.vat - b.vat || a.geo.localeCompare(b.geo)), "vat",
          DATA.ukVat, "UK rate 20%", 30, r => `${r.name}: standard VAT ${fmtPct(r.vat)}`);
  scatter(document.getElementById("scatter"));
}

draw();
let pending;
new ResizeObserver(() => { cancelAnimationFrame(pending); pending = requestAnimationFrame(draw); })
  .observe(document.querySelector("main"));

const tip = document.getElementById("tip");
document.addEventListener("mousemove", e => {
  const g = e.target.closest && e.target.closest(".hit");
  if (!g) { tip.style.opacity = 0; return; }
  tip.textContent = g.dataset.tip;
  tip.style.opacity = 1;
  tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
  tip.style.top = (e.clientY + 14) + "px";
});
</script>
</body>
</html>
"""


def main():
    rows, eu_avg, total = build_table()
    write_csv(rows)
    OUT_HTML.write_text(build_html(rows, eu_avg, total), encoding="utf-8")
    print(f"wrote {OUT_CSV.relative_to(ROOT)} and {OUT_HTML.name}")


if __name__ == "__main__":
    main()
