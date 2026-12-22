#!/usr/bin/env python3
"""Daily UWR Proposed Water Index from official FBIL and IEX observations.

Formula:
F_t = 0.2 * ((0.25 * 1.67 * USDINR_t-1) +
              (0.75 * 0.4 * (IEX_DAM_weighted_MCP_t-1 / 1000)))

FBIL's public JSON endpoint is used for the 1:00 PM INR / 1 USD
reference-rate observation only. Other USD/INR observations (including
the separate 4:00 PM table) are deliberately excluded.
"""
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import json
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

FBIL_URL = "https://www.fbil.org.in/"
FBIL_API_URL = "https://www.fbil.org.in/wasdm/refrates/fetchfiltered"
IEX_URL = "https://www.iexindia.com/market-data/day-ahead-market/market-snapshot?dp=LAST_8_DAYS&interval=DAILY"
GLOBAL_TARIFF_USD_M3 = 1.67
GLOBAL_WEIGHT = 0.25
WERI_WEIGHT = 0.75
ENERGY_KWH_M3 = 0.4
DISCOUNT_FACTOR = 0.2
IST = ZoneInfo("Asia/Kolkata")


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.rows.append(self.row)
            self.row = None


def request_bytes(url, accept):
    req = urllib.request.Request(url, headers={
        "User-Agent": "UWR-Proposed-Water-Index/1.1 (https://uwaterregistry.github.io/)",
        "Accept": accept
    })
    with urllib.request.urlopen(req, timeout=35) as response:
        return response.read().decode("utf-8", "replace")


def fetch(url):
    return request_bytes(url, "text/html,application/xhtml+xml")


def fetch_json(url):
    return json.loads(request_bytes(url, "application/json"))


def parse_date(value):
    value = value.strip()
    for fmt in ("%d-%m-%Y", "%d-%b-%Y", "%d %b %Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None


def number(value):
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", value.replace(",", ""))
    return float(m.group(0)) if m else None


def parse_iex(html):
    rows = TableParser()
    rows.feed(html)
    observations = {}
    header_seen = False
    for row in rows.rows:
        norm = [re.sub(r"\s+", " ", c).strip().lower() for c in row]
        if any("weighted mcp" in c and "rs/mwh" in c for c in norm):
            header_seen = True
            continue
        if not header_seen or not row:
            continue
        d = parse_date(row[0])
        if not d or len(row) < 2:
            continue
        price = number(row[-1])
        if price is not None and price > 0:
            observations[d.isoformat()] = price
    if not observations:
        raise ValueError("Could not identify IEX daily Weighted MCP (Rs/MWh) table")
    return observations


def parse_fbil(payload):
    """Parse FBIL's public JSON feed; retain only the 1 PM USD/INR reference rate."""
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, list):
        raise ValueError("FBIL reference-rate endpoint did not return a JSON array")

    observations = {}
    for item in payload:
        if not isinstance(item, dict):
            continue
        pair = re.sub(r"\s+", " ", str(item.get("subProdName", ""))).strip().upper()
        # The official reference rate is the 1 PM INR / 1 USD observation.
        # Exclude the separate 4 PM USD/INR table and all other currency pairs.
        display_time = str(item.get("displayTime", "")).strip()
        if pair != "INR / 1 USD" or not display_time.endswith("13:00:00"):
            continue
        raw_date = str(item.get("processRunDate", "")).strip()[:10]
        try:
            d = date.fromisoformat(raw_date)
            rate = float(item.get("rate"))
        except (TypeError, ValueError):
            continue
        if rate > 0:
            observations[d.isoformat()] = rate

    if not observations:
        raise ValueError("FBIL JSON feed contained no 1 PM INR / 1 USD reference-rate observations")
    return observations


def fetch_fbil_observations(today):
    # Fetch a rolling window so weekends/holidays and short publication delays
    # do not prevent the workflow from finding the latest published business day.
    params = urllib.parse.urlencode({
        "authenticated": "false",
        "fromDate": (today - timedelta(days=14)).isoformat(),
        "toDate": today.isoformat()
    })
    return parse_fbil(fetch_json(FBIL_API_URL + "?" + params))


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def update(repo_root):
    data_dir = Path(repo_root) / "data"
    data_dir.mkdir(exist_ok=True)
    today = datetime.now(IST).date()
    errors = []

    try:
        fx_obs = fetch_fbil_observations(today)
    except Exception as exc:
        fx_obs = {}
        errors.append("FBIL: " + str(exc))
    try:
        power_obs = parse_iex(fetch(IEX_URL))
    except Exception as exc:
        power_obs = {}
        errors.append("IEX: " + str(exc))

    previous = load_json(data_dir / "water-index.json", {})
    history = load_json(data_dir / "water-index-history.json", [])

    fx_dates = sorted(d for d in fx_obs if date.fromisoformat(d) < today)
    power_dates = sorted(d for d in power_obs if date.fromisoformat(d) < today)

    fx_date = fx_dates[-1] if fx_dates else previous.get("fx_observation_date")
    power_date = power_dates[-1] if power_dates else previous.get("power_observation_date")
    fx = fx_obs[fx_date] if fx_dates else previous.get("global_tariff_fx_inr_per_usd")
    dam_mwh = power_obs[power_date] if power_dates else previous.get("iex_dam_weighted_mcp_inr_per_mwh")

    # A feed is fresh only when its latest published observation has advanced
    # (or a same-date published value has been revised) since the prior run.
    fx_fresh = bool(fx_dates) and (
        fx_date != previous.get("fx_observation_date") or
        fx != previous.get("global_tariff_fx_inr_per_usd")
    )
    power_fresh = bool(power_dates) and (
        power_date != previous.get("power_observation_date") or
        dam_mwh != previous.get("iex_dam_weighted_mcp_inr_per_mwh")
    )

    if fx is not None and dam_mwh is not None and fx_date and power_date:
        dam_kwh = dam_mwh / 1000.0
        water_component = GLOBAL_WEIGHT * GLOBAL_TARIFF_USD_M3 * fx
        weri_component = WERI_WEIGHT * ENERGY_KWH_M3 * dam_kwh
        value = DISCOUNT_FACTOR * (water_component + weri_component)
        all_fresh = fx_fresh and power_fresh
        record = {
            "publication_date": today.isoformat(),
            "value_inr_per_rou": round(value, 2),
            "value_unrounded": round(value, 8),
            "formula": "0.2*((0.25*1.67*FBIL_USDINR)+(0.75*0.4*(IEX_DAM_weighted_MCP_Rs_per_MWh/1000)))",
            "global_water_tariff_usd_per_m3": GLOBAL_TARIFF_USD_M3,
            "global_water_weight": GLOBAL_WEIGHT,
            "global_tariff_fx_inr_per_usd": fx,
            "global_water_component_inr": round(water_component, 8),
            "energy_kwh_per_m3": ENERGY_KWH_M3,
            "weri_weight": WERI_WEIGHT,
            "iex_dam_weighted_mcp_inr_per_mwh": dam_mwh,
            "iex_dam_price_inr_per_kwh": round(dam_kwh, 8),
            "weri_component_inr": round(weri_component, 8),
            "discount_factor": DISCOUNT_FACTOR,
            "fx_observation_date": fx_date,
            "power_observation_date": power_date,
            "observation_date": max(fx_date, power_date),
            "fx_source": FBIL_API_URL,
            "fx_source_display": FBIL_URL,
            "power_source": IEX_URL,
            "status": "current" if all_fresh else "interim_last_known_data",
            "input_freshness": {
                "fbil_usdinr": "new_observation" if fx_fresh else "last_known_published_observation",
                "iex_dam": "new_observation" if power_fresh else "last_known_published_observation"
            },
            "notes": "Formula-derived informational reference value; not an exchange-approved price or guaranteed trading floor. " +
                     ("Both inputs have advanced to newly published observations since the previous update." if all_fresh else
                      "Interim calculation: delayed or unavailable inputs use their last known published observations; each observation date is shown.")
        }
    else:
        record = {
            "publication_date": today.isoformat(),
            "status": "unavailable",
            "value_inr_per_rou": None,
            "formula": "0.2*((0.25*1.67*FBIL_USDINR)+(0.75*0.4*(IEX_DAM_weighted_MCP_Rs_per_MWh/1000)))",
            "data_warnings": errors,
            "notes": "No published or previously stored observation is available for one or more required inputs. No value has been estimated."
        }

    record["data_warnings"] = errors
    (data_dir / "water-index.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    if record.get("value_inr_per_rou") is not None:
        hist_entry = {k: record.get(k) for k in (
            "publication_date", "observation_date", "value_inr_per_rou", "value_unrounded",
            "global_tariff_fx_inr_per_usd", "fx_observation_date",
            "iex_dam_weighted_mcp_inr_per_mwh", "power_observation_date",
            "global_water_component_inr", "weri_component_inr", "status"
        )}
        history = [x for x in history if x.get("publication_date") != today.isoformat()]
        history.append(hist_entry)
        (data_dir / "water-index-history.json").write_text(
            json.dumps(history[-730:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    print("UWR Proposed Water Index:", json.dumps(record, ensure_ascii=False))
    return record
