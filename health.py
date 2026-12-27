"""Health tags: valuation and earnings (NSE index file), money flows (AMFI monthly report)."""
import csv, re, subprocess, sys, urllib.request
from datetime import timedelta

def raw(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=60).read()

def nse(day):
    """Index file for this day or the last trading day before it."""
    for i in range(7):
        d = day - timedelta(i)
        try:
            text = raw(f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{d:%d%m%Y}.csv").decode("utf-8-sig")
        except Exception:
            continue
        out = {}
        for r in csv.DictReader(text.splitlines()):
            try:
                pe, close = float(r["P/E"]), float(r["Closing Index Value"])
            except (ValueError, KeyError):
                continue
            if pe > 0: out[r["Index Name"].strip().lower()] = (pe, close)
        if out: return out
    return {}

def key(s):
    return re.sub(r"[^a-z]|funds?\b|schemes?\b", "", s.lower().split(" - ")[-1].replace("funds", "").replace("fund", ""))

def flows(latest):
    try:
        import xlrd
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "xlrd==2.0.1"])
        import xlrd
    month = latest.replace(day=1)
    for _ in range(4):
        month = (month - timedelta(1)).replace(day=1)
        try:
            name = f"am{month:%b}".lower() + f"{month.year}repo.xls"
            book = xlrd.open_workbook(file_contents=raw("https://portal.amfiindia.com/spages/" + name))
        except Exception:
            continue
        sheet, col, out = book.sheet_by_index(0), None, {}
        for i in range(sheet.nrows):
            row = sheet.row_values(i)
            for j, v in enumerate(row):
                if col is None and "net inflow" in str(v).lower(): col = j
            if col is None: continue
            label = next((v for v in row[:3] if isinstance(v, str) and "fund" in v.lower()), None)
            if label and isinstance(row[col], float): out[key(label)] = row[col]
        print("flow categories read:", len(out), name)
        return out, f"{month:%b %Y}"
    return {}, ""

SECTORS = [(r"pharma", "nifty pharma"), (r"health", "nifty healthcare index"),
    (r"technology|digital|\bit\b", "nifty it"), (r"bank", "nifty bank"), (r"financial", "nifty financial services"),
    (r"auto|transport", "nifty auto"), (r"consum", "nifty india consumption"), (r"fmcg", "nifty fmcg"),
    (r"infra", "nifty infrastructure"), (r"energy", "nifty energy"), (r"metal", "nifty metal"), (r"\bpsu\b", "nifty pse")]
BROAD = [("large & mid", "nifty largemidcap 250"), ("large cap", "nifty 100"), ("mid cap", "nifty midcap 150"),
    ("small cap", "nifty smallcap 250"), ("flexi", "nifty 500"), ("multi cap", "nifty 500"), ("elss", "nifty 500"),
    ("focused", "nifty 500"), ("value", "nifty 500"), ("contra", "nifty 500")]

def index_for(name, cat):
    c, n = cat.lower(), name.lower()
    if "sectoral" in c or "thematic" in c:
        return next((ix for pat, ix in SECTORS if re.search(pat, n)), None)
    if "equity" in c or "elss" in c:
        return next((ix for word, ix in BROAD if word in c), None)
    return None

def health(funds, latest):
    now, year = nse(latest), nse(latest - timedelta(365))
    past = [nse(latest - timedelta(30 * m)) for m in range(1, 37)]
    try:
        flow, month = flows(latest)
    except Exception as e:
        print("flows failed:", e); flow, month = {}, ""
    print("indices read:", len(now), "months of P/E:", sum(bool(p) for p in past))
    out = {}
    for k, f in funds.items():
        ix = index_for(f[0], f[3])
        value = earn = money = None
        if ix in now:
            pe, close = now[ix]
            hist = [p[ix][0] for p in past if ix in p]
            if len(hist) >= 24:
                ratio = pe / (sum(hist) / len(hist))
                value = "Expensive" if ratio > 1.15 else "Cheap" if ratio < 0.85 else "Fair"
            if ix in year:
                g = (close / pe) / (year[ix][1] / year[ix][0]) - 1
                earn = "Growing" if g > 0.05 else "Falling" if g < 0 else "Flat"
        c = key(f[3])
        if c in flow: money = "Coming in" if flow[c] > 0 else "Going out"
        out[k] = [value, earn, money, ix, month]
    return out
