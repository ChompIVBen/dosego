#!/usr/bin/env python3
"""
updater.py - merge a fresh SAMHSA OTP export into clinics.csv (no API keys, no network)

  1) python updater.py --old clinics.csv --new samhsa.csv --out clinics_updated.csv
       -> writes needs_geocode.csv (rows with no coordinates) + report_*.csv
  2) upload needs_geocode.csv at geocod.io/upload (free, no signup, 2,500/day), download the result
  3) python updater.py --import-geocodio result.csv --out clinics_updated.csv
       -> copies the Geocodio columns back in. Repeat over several days as needed.
"""
import argparse, csv, difflib, os, re

OLD_COLS = ["Program Name","DBA","Street","City","State","Zipcode","Phone","Certification","FullCertification",
 "Geocodio Latitude","Geocodio Longitude","Geocodio Accuracy Score","Geocodio Accuracy Type",
 "Geocodio Address Line 1","Geocodio Address Line 2","Geocodio Address Line 3","Geocodio House Number",
 "Geocodio Street","Geocodio Unit Type","Geocodio Unit Number","Geocodio City","Geocodio State",
 "Geocodio County","Geocodio Postal Code","Geocodio Country","Geocodio Source",
 "promoted","Services","Hours","Languages","DirectInquiry","Notes"]
GEO_COLS = [c for c in OLD_COLS if c.startswith("Geocodio")]
NEW_MAP = {"Program Name":"Program Name","Street":"Street","City":"City","State":"State","Zip Code":"Zipcode",
 "Phone":"Phone","Certification":"Certification","First Full Certification Date/CMS Use":"FullCertification"}
ABBR = {"road":"rd","street":"st","avenue":"ave","boulevard":"blvd","drive":"dr","lane":"ln","court":"ct",
 "parkway":"pkwy","highway":"hwy","north":"n","south":"s","east":"e","west":"w","suite":"ste","place":"pl",
 "northeast":"ne","northwest":"nw","southeast":"se","southwest":"sw","circle":"cir","square":"sq","trail":"trl"}
DBA_RE = re.compile(r"\b(?:d\s*/\s*b\s*/\s*a|dba)\b\.?\s*(.+)$", re.I)

def norm_text(s):
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    return " ".join(ABBR.get(w, w) for w in s.split())
def norm_street(s):
    return re.sub(r"\b(ste|unit|apt|fl|floor|room|rm|bldg|building)\b.*$", "", norm_text(s)).strip()
def norm_name(s):
    return " ".join(re.sub(r"\b(llc|inc|lp|llp|corp|co|pc|pllc|the)\b", "", norm_text(s)).split())
def digits(s): return re.sub(r"\D", "", s or "")
def zip5(s):
    d = digits(s)[:5]
    return d.zfill(5) if d else ""
def fmt_phone(s):
    d = digits(s)
    if len(d) == 11 and d[0] == "1": d = d[1:]
    return f"+1-{d[:3]}-{d[3:6]}-{d[6:]}" if len(d) == 10 else (s or "").strip()
def phone10(s):
    d = digits(s); return d[-10:] if len(d) >= 10 else ""
def split_dba(name):
    m = DBA_RE.search(name or "")
    return m.group(1).strip(" ,.") if m else ""

def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f: return list(csv.DictReader(f))
def write_csv(path, rows, cols):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows: w.writerow({c: r.get(c, "") for c in cols})

def clean_new(r):
    out = {ours: (r.get(theirs) or "").strip() for theirs, ours in NEW_MAP.items()}
    out["State"] = out["State"].upper(); out["Zipcode"] = zip5(out["Zipcode"]); out["Phone"] = fmt_phone(out["Phone"])
    return out

def has_geo(r):
    try:
        la, lo = float(r.get("Geocodio Latitude")), float(r.get("Geocodio Longitude"))
        return not (la == 0 and lo == 0)
    except (TypeError, ValueError): return False

class Index:
    def __init__(self, rows):
        self.rows = rows
        self.by_full, self.by_addr, self.by_phone, self.by_loc = {}, {}, {}, {}
        for i, r in enumerate(rows):
            self.by_full.setdefault(self.full(r), []).append(i)
            self.by_addr.setdefault(self.addr(r), []).append(i)
            if phone10(r.get("Phone")): self.by_phone.setdefault(phone10(r["Phone"]), []).append(i)
            self.by_loc.setdefault((r.get("City","").lower(), r.get("State","").upper()), []).append(i)
    @staticmethod
    def addr(r): return (norm_street(r.get("Street")), zip5(r.get("Zipcode")))
    @staticmethod
    def full(r): return (norm_name(r.get("Program Name")),) + Index.addr(r)

def match(new, idx, used):
    free = lambda c: [i for i in c if i not in used]
    c = free(idx.by_full.get(idx.full(new), []))
    if c: return c[0], "exact name+address"
    if idx.addr(new)[0]:
        c = free(idx.by_addr.get(idx.addr(new), []))
        if c: return c[0], "same address"
    for i in free(idx.by_phone.get(phone10(new["Phone"]), [])):
        o = idx.rows[i]
        if o["City"].lower() == new["City"].lower() and o["State"].upper() == new["State"]:
            return i, "same phone+city"
    nm = norm_name(new["Program Name"])
    for i in free(idx.by_loc.get((new["City"].lower(), new["State"]), [])):
        if nm and norm_name(idx.rows[i].get("Program Name")) == nm: return i, "same name+city (address changed)"
    return None, None

def merge(args):
    old_rows = read_csv(args.old)
    new_rows = [clean_new(r) for r in read_csv(args.new)]
    idx = Index(old_rows)
    used, out, seen = set(), [], set()
    rep = {"changed": [], "added": [], "missing": [], "dupes": []}
    for n in new_rows:
        k = Index.full(n)
        if k in seen: rep["dupes"].append(n); continue
        seen.add(k)
        i, how = match(n, idx, used)
        if i is None:
            r = {c: "" for c in OLD_COLS}; r.update(n); r["DBA"] = split_dba(n["Program Name"])
            r["_status"] = "added"; rep["added"].append(r); out.append(r); continue
        used.add(i)
        o = dict(idx.rows[i]); diffs = {}
        for c in NEW_MAP.values():
            nv, ov = n[c], (o.get(c) or "").strip()
            if c == "Phone": same = phone10(nv) == phone10(ov)
            elif c == "Street": same = norm_street(nv) == norm_street(ov)
            else: same = nv.lower() == ov.lower()
            if not same and nv:
                diffs[c] = (ov, nv); o[c] = nv
        if not (o.get("DBA") or "").strip(): o["DBA"] = split_dba(n["Program Name"])
        if {"Street", "City", "Zipcode"} & set(diffs):
            for g in GEO_COLS: o[g] = ""
        o["_status"] = "changed" if diffs else "unchanged"
        if diffs: rep["changed"].append({"Program Name": o["Program Name"], "match": how,
            **{f"{c} (old -> new)": f"{a} -> {b}" for c, (a, b) in diffs.items()}})
        out.append(o)
    for i, o in enumerate(old_rows):
        if i in used: continue
        city_only = not (o.get("Program Name") or o.get("DBA") or o.get("Street"))
        curated = city_only or any((o.get(c) or "").strip() for c in ["promoted","Services","Hours","Languages","DirectInquiry"])
        o["_status"] = "kept-missing" if (curated or args.keep_missing) else "deleted"
        rep["missing"].append(o)
        if o["_status"] != "deleted": out.append(o)

    need = [r for r in out if r.get("Street") and not has_geo(r)]
    out.sort(key=lambda r: (r.get("State",""), r.get("City",""), r.get("Program Name","")))
    write_csv(args.out, out, OLD_COLS)
    d = os.path.dirname(os.path.abspath(args.out))
    write_csv(os.path.join(d, "needs_geocode.csv"), need, ["Program Name","Street","City","State","Zipcode","Phone"])
    write_csv(os.path.join(d, "report_added.csv"), rep["added"], OLD_COLS)
    write_csv(os.path.join(d, "report_missing_from_samhsa.csv"), rep["missing"], OLD_COLS + ["_status"])
    cols = sorted({k for r in rep["changed"] for k in r}, key=lambda k: (k != "Program Name", k != "match", k))
    write_csv(os.path.join(d, "report_changed.csv"), rep["changed"], cols or ["Program Name"])
    write_csv(os.path.join(d, "report_duplicates_in_new.csv"), rep["dupes"], list(NEW_MAP.values()))
    s = lambda k: sum(1 for r in out if r.get("_status") == k)
    print(f"old {len(old_rows)} | new {len(new_rows)} | output {len(out)}")
    print(f"unchanged {s('unchanged')} | changed {s('changed')} | added {s('added')} | "
          f"kept-missing {s('kept-missing')} | deleted {sum(1 for r in rep['missing'] if r['_status']=='deleted')}")
    print(f"duplicates in new {len(rep['dupes'])} | need coordinates {len(need)} -> needs_geocode.csv")

def import_geocodio(args):
    rows = read_csv(args.out)
    PLAIN_OK = {"Geocodio Latitude", "Geocodio Longitude", "Geocodio Accuracy Score", "Geocodio Accuracy Type"}
    def col(r, c):
        v = r.get(c) or (r.get(c.replace("Geocodio ", "")) if c in PLAIN_OK else "")
        return (v or "").strip()
    fixed = {(r["Program Name"].strip(), r["Street"].strip(), zip5(r.get("Zipcode"))): r
             for r in read_csv(args.import_geocodio) if col(r, "Geocodio Latitude") and col(r, "Geocodio Longitude")}
    n = 0
    for r in rows:
        f = fixed.get((r["Program Name"].strip(), r["Street"].strip(), zip5(r["Zipcode"])))
        if f and not has_geo(r):
            for c in GEO_COLS: r[c] = col(f, c)
            n += 1
    write_csv(args.out, rows, OLD_COLS)
    print(f"imported coordinates for {n} rows; {sum(1 for r in rows if r.get('Street') and not has_geo(r))} still have none")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--old", default="clinics.csv"); p.add_argument("--new", default="samhsa.csv")
    p.add_argument("--out", default="clinics_updated.csv")
    p.add_argument("--keep-missing", action="store_true", help="keep old rows SAMHSA no longer lists")
    p.add_argument("--import-geocodio", help="Geocodio result file to merge into --out")
    a = p.parse_args()
    import_geocodio(a) if a.import_geocodio else merge(a)
