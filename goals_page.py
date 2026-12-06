"""🎯 Goals tab — family money goals, each funded by named assets, SIPs or future lump sums.

Progress is worked out from the latest month in asset_months, so it moves every time the
Assets tab is updated. The plan itself (goals, sources, return rates) lives in one JSON row of
table goal_config and can be edited on the page.

Seeded from the goal study in "Money Compounding Plan (India)" (29 Nov 2026), which in turn
took goal costs and years from Financial Planner_Banhimay_July26.xlsx.
"""
import json
from datetime import date

import pandas as pd
import streamlit as st

import assets_page as ap
import ui

KIND_LABEL = {"target": "One-time goal", "yearly": "Every year", "income": "Monthly income"}
SRC_LABEL = {"asset": "Asset you hold", "sip": "Monthly SIP / saving", "yearly": "Yearly deposit",
             "lump": "Lump sum in a future year"}

DEFAULT = {
    "reserve": {"name": "GPF (backup for gaps)", "match": "GPF", "monthly": 9000, "rate": 7.1, "year": 2038},
    "goals": [
        {"id": "mithai_edu", "name": "Mithai's education (doctor)", "kind": "target", "year": 2034,
         "cost": 3000000, "infl": 6.0, "gap_plan": "Partial GPF withdrawal",
         "sources": [{"type": "asset", "asset": "cat:mf", "share": 100, "rate": 10.0},
                     {"type": "sip", "amount": 5000, "start": "2027-01", "rate": 10.0, "note": "Nifty 50 index fund"}]},
        {"id": "mithi_edu", "name": "Mithi's education (administrator)", "kind": "target", "year": 2044,
         "cost": 2500000, "infl": 6.0, "gap_plan": "",
         "sources": [{"type": "asset", "asset": "cat:demat", "share": 100, "rate": 11.0},
                     {"type": "sip", "amount": 5000, "start": "2027-01", "rate": 11.0,
                      "note": "Parag Parikh Flexi Cap (direct)"}]},
        {"id": "mithai_mar", "name": "Mithai's marriage", "kind": "target", "year": 2042,
         "cost": 2000000, "infl": 6.0, "gap_plan": "GPF after retirement",
         "sources": [{"type": "asset", "asset": "cat:gold", "share": 25, "rate": 7.0,
                      "note": "Half of the sellable half of the gold"},
                     {"type": "asset", "asset": "item:PPF – SBI", "share": 100, "rate": 7.1},
                     {"type": "yearly", "amount": 20000, "rate": 7.1, "note": "PPF deposit"}]},
        {"id": "mithi_mar", "name": "Mithi's marriage", "kind": "target", "year": 2047,
         "cost": 2000000, "infl": 6.0, "gap_plan": "GPF after retirement",
         "sources": [{"type": "asset", "asset": "cat:gold", "share": 25, "rate": 7.0,
                      "note": "Other half of the sellable gold"},
                     {"type": "lump", "amount": 1500000, "year": 2038, "rate": 7.5, "note": "Gratuity at 60"}]},
        {"id": "car", "name": "Car", "kind": "target", "year": 2032, "cost": 800000, "infl": 6.0,
         "gap_plan": "",
         "sources": [{"type": "sip", "amount": 38000, "start": "2030-07", "rate": 6.0,
                      "note": "EMIs + extra freed when the loans end (mid-2030)"}]},
        {"id": "tour", "name": "Family tour", "kind": "yearly", "year": 0, "cost": 150000, "infl": 6.0,
         "gap_plan": "Trim the tour to ₹1 lakh until the loans end",
         "sources": [{"type": "yearly", "amount": 60000, "rate": 0, "note": "Year-end income"},
                     {"type": "sip", "amount": 4000, "start": "2027-01", "rate": 0,
                      "note": "Recurring deposit / liquid fund"}]},
        {"id": "retire", "name": "Retirement at 60", "kind": "income", "year": 2038, "cost": 63000, "infl": 6.0,
         "gap_plan": "Small; covered from GPF / savings",
         "sources": [{"type": "sip", "amount": 60000, "start": "2038-10", "rate": 0,
                      "note": "Pension (today's value)"}]},
    ],
}


# ---------------- storage ----------------
def load_cfg(run):
    run("CREATE TABLE IF NOT EXISTS goal_config (id INTEGER PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT)")
    r = run("SELECT data FROM goal_config WHERE id = 1", fetch=True)
    if r:
        return json.loads(r[0][0])
    save_cfg(run, DEFAULT)
    return json.loads(json.dumps(DEFAULT))


def save_cfg(run, cfg):
    from datetime import datetime
    data = json.dumps(cfg, ensure_ascii=False)
    if run("SELECT 1 FROM goal_config WHERE id = 1", fetch=True):
        run("UPDATE goal_config SET data = %s, updated_at = %s WHERE id = 1",
            (data, datetime.now().isoformat(timespec="seconds")))
    else:
        run("INSERT INTO goal_config (id, data, updated_at) VALUES (1, %s, %s)",
            (data, datetime.now().isoformat(timespec="seconds")))


# ---------------- maths ----------------
def months_between(a: date, y: int, m: int = 12):
    return max(0, (y - a.year) * 12 + (m - a.month))


def asset_value(items, sel):
    kind, _, key = sel.partition(":")
    if kind == "cat":
        return sum(float(i.get("value") or 0) for i in items if i["cat"] == key)
    return sum(float(i.get("value") or 0) for i in items if i["name"] == key)


def asset_label(sel):
    kind, _, key = sel.partition(":")
    return f"All {ap.CAT.get(key, (key,))[0].lower()}" if kind == "cat" else key


def fv_lump(v, rate, months):
    return v * (1 + rate / 100) ** (months / 12)


def fv_sip(amt, rate, months):
    if months <= 0:
        return 0.0
    i = rate / 1200
    return amt * months if i == 0 else amt * ((1 + i) ** months - 1) / i * (1 + i)


def fv_yearly(amt, rate, years):
    if years <= 0:
        return 0.0
    r = rate / 100
    return amt * years if r == 0 else amt * ((1 + r) ** years - 1) / r * (1 + r)


def evaluate(goal, items, asof: date):
    """Returns dict: future cost, today's earmarked value, projected value, rows per source."""
    rows, now_total, proj = [], 0.0, 0.0
    if goal["kind"] == "target":
        n_m = months_between(asof, goal["year"])
        cost_fut = goal["cost"] * (1 + goal["infl"] / 100) ** (n_m / 12)
        for s in goal["sources"]:
            t = s["type"]
            if t == "asset":
                now = asset_value(items, s["asset"]) * s.get("share", 100) / 100
                f = fv_lump(now, s["rate"], n_m)
                what = asset_label(s["asset"]) + (f" × {s['share']:g}%" if s.get("share", 100) != 100 else "")
            elif t == "sip":
                sy, sm = map(int, s.get("start", f"{asof.year}-{asof.month:02d}").split("-"))
                start = max(date(sy, sm, 1), asof)
                now, f = 0, fv_sip(s["amount"], s["rate"], months_between(start, goal["year"]))
                what = f"₹{s['amount']:,.0f} a month from {date(sy, sm, 1):%b %Y}"
            elif t == "yearly":
                now, f = 0, fv_yearly(s["amount"], s["rate"], n_m // 12)
                what = f"₹{s['amount']:,.0f} a year"
            else:  # lump
                now = 0
                f = fv_lump(s["amount"], s["rate"], max(0, goal["year"] - s["year"]) * 12) if s["year"] <= goal["year"] else 0
                what = f"₹{s['amount']:,.0f} in {s['year']}"
            rows.append({"Source": what, "Note": s.get("note", ""), "Return %": s.get("rate", 0),
                         "Today ₹": now, "At target ₹": f})
            now_total += now; proj += f
        return {"cost_fut": cost_fut, "now": now_total, "proj": proj, "rows": rows, "years": n_m / 12}
    # yearly / income goals: compare one year's (or one month's) money against the cost, in today's value
    per = 0.0
    for s in goal["sources"]:
        amt = s.get("amount", 0)
        v = amt * 12 if (s["type"] == "sip" and goal["kind"] == "yearly") else amt
        per += v
        rows.append({"Source": f"₹{amt:,.0f} " + ("a month" if s["type"] == "sip" else "a year" if s["type"] == "yearly" else ""),
                     "Note": s.get("note", ""), "Return %": s.get("rate", 0), "Today ₹": 0, "At target ₹": v})
    return {"cost_fut": goal["cost"], "now": 0, "proj": per, "rows": rows,
            "years": max(0, goal["year"] - asof.year) if goal["kind"] == "income" else 0}


def reserve_at(cfg, items, asof):
    r = cfg["reserve"]
    now = sum(float(i.get("value") or 0) for i in items if i["name"].startswith(r["match"]))
    n = months_between(asof, r["year"], 9)
    return now, fv_lump(now, r["rate"], n) + fv_sip(r["monthly"], r["rate"], n)


def summary(run, data=None):
    """For the Home page: overall funded %, gap and one ring per goal."""
    data = data if data is not None else ap.load(run)
    if not data:
        return None
    cfg = load_cfg(run)
    latest = data[sorted(data)[-1]]
    rings, cost, proj, gap = [], 0, 0, 0
    for g in cfg["goals"]:
        e = evaluate(g, latest["items"], latest["asOn"])
        pct = e["proj"] / e["cost_fut"] * 100 if e["cost_fut"] else 0
        if g["kind"] == "target":
            cost += e["cost_fut"]; proj += min(e["proj"], e["cost_fut"]); gap += max(0, e["cost_fut"] - e["proj"])
            sub = str(g["year"])
        else:
            sub = "every year" if g["kind"] == "yearly" else f"from {g['year']}"
        rings.append((g["name"].replace(" (doctor)", "").replace(" (administrator)", ""), pct, sub))
    return {"pct": proj / cost * 100 if cost else 0, "gap": gap, "rings": rings}


# ---------------- page ----------------
def render(run, inr, kpis, IS_MOBILE):
    data = ap.load(run)
    if not data:
        st.info("Add a month in 💰 Assets first; goal progress is worked out from it.")
        return
    cfg = load_cfg(run)
    months = sorted(data)
    latest = data[months[-1]]
    items, asof = latest["items"], latest["asOn"]
    short = ap.short

    res = {g["id"]: evaluate(g, items, asof) for g in cfg["goals"]}
    tg = [g for g in cfg["goals"] if g["kind"] == "target"]
    cost = sum(res[g["id"]]["cost_fut"] for g in tg)
    proj = sum(min(res[g["id"]]["proj"], res[g["id"]]["cost_fut"]) for g in tg)
    gap = sum(max(0, res[g["id"]]["cost_fut"] - res[g["id"]]["proj"]) for g in tg)
    earmarked = sum(res[g["id"]]["now"] for g in tg)
    gpf_now, gpf_fut = reserve_at(cfg, items, asof)
    gpf_gaps = sum(max(0, res[g["id"]]["cost_fut"] - res[g["id"]]["proj"]) for g in tg if "GPF" in g.get("gap_plan", ""))

    st.caption(f"Based on assets as on {asof:%d %b %Y}. Goal costs grow with inflation; holdings grow at the return "
               f"shown for each source. Update a month in 💰 Assets and this page moves with it.")
    kpis([("Goals cost (future ₹)", short(cost), f"{len(tg)} one-time goals"),
          ("Set aside today", short(earmarked), "assets tagged to goals"),
          ("On track to reach", short(proj), f"{proj / cost * 100:.0f}% of the total" if cost else ""),
          ("Gap to fill", short(gap), f"GPF covers {short(gpf_gaps)} of it" if gpf_gaps else "")])

    ui.goal_rings([(g["name"].replace(" (doctor)", "").replace(" (administrator)", ""),
                    res[g["id"]]["proj"] / res[g["id"]]["cost_fut"] * 100 if res[g["id"]]["cost_fut"] else 0,
                    str(g["year"]) if g["kind"] == "target" else ("every year" if g["kind"] == "yearly" else f"from {g['year']}"))
                   for g in cfg["goals"]])

    tab1, tab2, tab3 = st.tabs(["Goals", "Progress by month", "Edit plan"])

    with tab1:
        tbl = []
        for g in cfg["goals"]:
            r = res[g["id"]]
            pct = r["proj"] / r["cost_fut"] if r["cost_fut"] else 0
            if g["kind"] == "target":
                when = f"{g['year']} ({r['years']:.0f} yrs)"
                need = r["cost_fut"]
            elif g["kind"] == "yearly":
                when, need = "Every year", g["cost"]
            else:
                when, need = str(g["year"]), g["cost"]
            short_by = need - r["proj"]
            status = ("On track" if short_by <= 0 else
                      f"Gap → {g['gap_plan']}" if g.get("gap_plan") else "Gap")
            tbl.append({"Goal": g["name"], "When": when,
                        "Cost today": inr(g["cost"]) + (" /month" if g["kind"] == "income" else ""),
                        "Needed then": inr(need) + (" /month" if g["kind"] == "income" else " /year" if g["kind"] == "yearly" else ""),
                        "Will have": inr(r["proj"]) + (" /month" if g["kind"] == "income" else " /year" if g["kind"] == "yearly" else ""),
                        "Funded": min(pct, 1.0) * 100,
                        "Gap / spare": ("Spare " + inr(-short_by)) if short_by <= 0 else inr(short_by),
                        "Status": status})
        st.dataframe(pd.DataFrame(tbl), hide_index=True, width="stretch",
                     column_config={"Funded": st.column_config.ProgressColumn("Funded", format="%.0f%%",
                                                                              min_value=0, max_value=100)})
        st.caption("Yearly and monthly goals are compared in today's rupees: money available each year (or month) against the cost.")

        st.markdown(f"**{cfg['reserve']['name']}:** {inr(gpf_now)} today → about **{inr(gpf_fut)}** at "
                    f"retirement ({cfg['reserve']['year']}), adding ₹{cfg['reserve']['monthly']:,} a month at "
                    f"{cfg['reserve']['rate']}%. Gaps planned from GPF: **{inr(gpf_gaps)}**"
                    + (f" — leaves about {inr(gpf_fut - gpf_gaps)} spare." if gpf_fut >= gpf_gaps else
                       f" — short by {inr(gpf_gaps - gpf_fut)}."))

        st.markdown("##### What funds each goal")
        for g in cfg["goals"]:
            r = res[g["id"]]
            with st.expander(f"{g['name']} — {KIND_LABEL[g['kind']].lower()}"):
                df = pd.DataFrame(r["rows"])
                if df.empty:
                    st.write("No sources yet. Add them under Edit plan.")
                    continue
                if g["kind"] == "target":
                    show = df.assign(**{"Today ₹": df["Today ₹"].map(lambda v: inr(v) if v else "–"),
                                        "At target ₹": df["At target ₹"].map(inr)})
                    st.dataframe(show, hide_index=True, width="stretch")
                    st.caption(f"Cost {inr(g['cost'])} today → {inr(r['cost_fut'])} in {g['year']} at {g['infl']}% inflation.")
                else:
                    st.dataframe(df[["Source", "Note"]], hide_index=True, width="stretch")

    with tab2:
        hist = []
        for m in months:
            d = data[m]
            for g in tg:
                e = evaluate(g, d["items"], d["asOn"])
                hist.append({"m": m, "Goal": g["name"],
                             "Funded %": round(min(e["proj"] / e["cost_fut"], 1.5) * 100, 1) if e["cost_fut"] else 0})
        hl = pd.DataFrame(hist)
        st.markdown("**Funded % of each goal, month by month** (100% = fully on track)")
        ui.line_months(hl, "m", "Funded %", series_col="Goal", height=330, fmt="d", y_title="% funded")
        tshow = hl.pivot(index="m", columns="Goal", values="Funded %")[[g["name"] for g in tg]]
        tshow.index = [ui.mshort(x) for x in tshow.index]
        st.dataframe(tshow.iloc[::-1].map(lambda v: f"{v:.0f}%"), width="stretch")
        st.caption("Uses each month's asset values with the same plan, so the movement comes only from your holdings.")

    with tab3:
        st.caption("Change costs, years or rates here and press Save. Asset sources follow the live value of a whole "
                   "category (All …) or one item; Share % takes part of it.")
        gdf = pd.DataFrame([{"id": g["id"], "Goal": g["name"], "Type": KIND_LABEL[g["kind"]], "Year": g["year"],
                             "Cost today ₹": g["cost"], "Inflation %": g["infl"], "Gap plan": g.get("gap_plan", "")}
                            for g in cfg["goals"]])
        ge = st.data_editor(gdf, hide_index=True, num_rows="dynamic", width="stretch", key="g_goals",
                            column_config={"id": None,
                                           "Type": st.column_config.SelectboxColumn(options=list(KIND_LABEL.values()), required=True),
                                           "Year": st.column_config.NumberColumn(format="%d"),
                                           "Cost today ₹": st.column_config.NumberColumn(format="%d")})
        opts = [f"cat:{k}" for k, _, _ in ap.CATS if k != "loan"] + sorted({f"item:{i['name']}" for i in items if i["cat"] != "loan"})
        names = list(ge["Goal"].dropna())
        sdf = pd.DataFrame([{"Goal": g["name"], "Kind": SRC_LABEL[s["type"]], "Asset": s.get("asset"),
                             "Share %": s.get("share"), "Amount ₹": s.get("amount"),
                             "Start (YYYY-MM) / year": s.get("start") or (str(s["year"]) if s["type"] == "lump" else None),
                             "Return %": s.get("rate"), "Note": s.get("note", "")}
                            for g in cfg["goals"] for s in g["sources"]])
        se = st.data_editor(sdf, hide_index=True, num_rows="dynamic", width="stretch", key="g_src",
                            column_config={"Goal": st.column_config.SelectboxColumn(options=names, required=True),
                                           "Kind": st.column_config.SelectboxColumn(options=list(SRC_LABEL.values()), required=True),
                                           "Asset": st.column_config.SelectboxColumn(options=opts, help="Only for ‘Asset you hold’"),
                                           "Amount ₹": st.column_config.NumberColumn(format="%d")})
        c1, c2 = st.columns(2)
        rs = cfg["reserve"]
        rs_m = c1.number_input("GPF added per month ₹", value=int(rs["monthly"]), step=500)
        rs_r = c2.number_input("GPF interest %", value=float(rs["rate"]), step=0.1)
        b1, b2 = st.columns(2)
        if b1.button("Save plan", type="primary"):
            inv_k = {v: k for k, v in KIND_LABEL.items()}
            inv_s = {v: k for k, v in SRC_LABEL.items()}
            goals = []
            for i, row in ge.dropna(subset=["Goal"]).reset_index(drop=True).iterrows():
                gid = row["id"] if isinstance(row.get("id"), str) and row["id"] else f"g{i}_{abs(hash(row['Goal'])) % 9999}"
                goals.append({"id": gid, "name": row["Goal"], "kind": inv_k.get(row["Type"], "target"),
                              "year": int(row["Year"] or 0), "cost": float(row["Cost today ₹"] or 0),
                              "infl": float(row["Inflation %"] or 0), "gap_plan": row["Gap plan"] or "",
                              "sources": []})
            by = {g["name"]: g for g in goals}
            for _, s in se.dropna(subset=["Goal", "Kind"]).iterrows():
                if s["Goal"] not in by:
                    continue
                t = inv_s[s["Kind"]]
                d = {"type": t, "rate": float(s["Return %"] or 0), "note": s["Note"] or ""}
                when = str(s["Start (YYYY-MM) / year"] or "").strip()
                if t == "asset":
                    d.update(asset=s["Asset"] or "cat:mf", share=float(s["Share %"] or 100))
                elif t == "sip":
                    d.update(amount=float(s["Amount ₹"] or 0), start=when or f"{asof.year}-{asof.month:02d}")
                elif t == "yearly":
                    d.update(amount=float(s["Amount ₹"] or 0))
                else:
                    d.update(amount=float(s["Amount ₹"] or 0), year=int(when[:4]) if when[:4].isdigit() else asof.year)
                by[s["Goal"]]["sources"].append(d)
            cfg = {"reserve": {**rs, "monthly": int(rs_m), "rate": float(rs_r)}, "goals": goals}
            save_cfg(run, cfg)
            st.success("Plan saved.")
            st.rerun()
        with b2.popover("Reset to the original study"):
            st.write("Puts back the goals and sources from the Money Compounding Plan (29 Nov 2026).")
            if st.button("Reset plan"):
                save_cfg(run, DEFAULT)
                st.rerun()
