"""📋 Planner — the Financial Planner sheet (Saintwords 3F layout) as a page.

Same formulas as Financial Planner_Banhimay_July26.xlsx:
  goal future cost      = cost today × (1 + inflation) ^ years left
  each investment       = value today grown at its return + its monthly/annual SIP with yearly step-up
  retirement corpus     = residual monthly gap inflated to retirement, then a growing annuity over the lifespan
  result                = total future value − future cost  → Excess / Short
"Value today" is either typed or linked to a live item in 💰 Assets, so linked rows move every month.
Stored as one JSON value under key "planner" in app_settings.
"""
import json
from datetime import date

import pandas as pd
import streamlit as st

import assets_page as ap
import ui

SEED = {
    "name": "Banhimay Mandal", "age": 48, "reviewed": "2026-07-01",
    "budget": {"income_m": 120000, "income_a": 0, "lump_m": 0, "lump_a": 60000, "ess_m": 70000, "ess_a": 50000},
    "goals": [
        {"letter": "A", "name": "Retirement planning", "kind": "retirement", "year": 2038,
         "exp": 63000, "pension": 60000, "infl": 6.0, "roi": 8.0, "life": 30,
         "inv": [{"name": "Gratuity", "fixed_fv": 1500000, "note": "Paid at retirement"}]},
        {"letter": "B", "name": "Education 1st kid: Mithai (doctor)", "kind": "goal", "year": 2034, "pv": 3000000, "infl": 6.0,
         "inv": [{"name": "SOP1 (from mutual funds)", "rate": 15, "pv": 1000000, "note": "Out of MF portfolio use ₹10,00,000"},
                 {"name": "GPF (partial withdrawal)", "rate": 7.1, "pv": 1200000, "link": "prefix:GPF", "m": 8000}]},
        {"letter": "C", "name": "Education 2nd kid: Mithi (administrator)", "kind": "goal", "year": 2044, "pv": 2500000, "infl": 6.0,
         "inv": [{"name": "NPS", "rate": 10, "pv": 185000, "link": "cat:nps", "a": 1000},
                 {"name": "SOP2", "rate": 15, "pv": 0, "m": 4000, "note": "Out of SIP ₹16,000 use ₹4,000"},
                 {"name": "GPF (rest)", "rate": 7.1, "pv": 0, "note": "After 2038 put GPF amount in same kind of fund"}]},
        {"letter": "D", "name": "Car (4-wheeler)", "kind": "goal", "year": 2030, "pv": 800000, "infl": 6.0,
         "inv": [{"name": "Equity investment", "rate": 20, "pv": 500000}]},
        {"letter": "E", "name": "Marriage of Mithai", "kind": "goal", "year": 2042, "pv": 2000000, "infl": 6.0,
         "inv": [{"name": "PPF", "rate": 7.1, "pv": 350000, "link": "item:PPF – SBI", "a": 20000},
                 {"name": "Jewellery", "rate": 6, "pv": 1500000}]},
        {"letter": "F", "name": "Marriage of Mithi", "kind": "goal", "year": 2047, "pv": 2000000, "infl": 6.0,
         "inv": [{"name": "SOP3", "rate": 15, "pv": 0, "m": 2000, "note": "Out of SIP ₹16,000 use ₹2,000"},
                 {"name": "Jewellery", "rate": 6, "pv": 1000000}]},
        {"letter": "G", "name": "Family tour every year", "kind": "goal", "year": 2027, "pv": 150000, "infl": 8.0,
         "inv": [{"name": "Equity investment", "rate": 20, "pv": 200000}]},
        {"letter": "H", "name": "Get rid of home loan by 2030", "kind": "goal", "year": 2030, "pv": 2200000, "infl": 8.5,
         "pv_link": "cat:loan",
         "inv": [{"name": "Excess pay over EMI", "rate": 0, "pv": 0, "m": 30000},
                 {"name": "Mutual fund", "rate": 15, "pv": 500000}]},
    ],
}


# ---------------- maths (mirrors the sheet's Excel formulas) ----------------
def _r(x):
    return (x or 0) / 100 or 1e-9          # the sheet's IF(rate=0, 0.0000001%, rate)


def annual_equiv(c, m, a):
    """G column: FV(c/12, 12, -m, 0, 1)/(1+c) + a — monthly SIP turned into one yearly amount."""
    i = c / 12
    return m * ((1 + i) ** 12 - 1) / i * (1 + i) / (1 + c) + a


def inv_fv(row, n, pv):
    """J column for one investment row."""
    if row.get("fixed_fv"):
        return float(row["fixed_fv"])
    c, h = _r(row.get("rate")), (row.get("step") or 0) / 100
    g = annual_equiv(c, row.get("m") or 0, row.get("a") or 0)
    if n <= 0:
        return pv
    growth = (1 + c) ** n
    if abs(c - h) < 1e-12:
        sip = g * (1 + c) * n * (1 + c) ** (n - 1)
    else:
        sip = (g * (1 + c)) / ((c - h) / ((1 + c) ** n - (1 + h) ** n))
    return sip + pv * growth


def retirement_target(g, n):
    infl, roi = g["infl"] / 100, g["roi"] / 100
    gap = g["exp"] - g["pension"]
    at_ret = gap * (1 + infl) ** n                                     # B25 = FV(infl, n, 0, -gap)
    i = roi / 12
    first = at_ret * (1 - (1 + i) ** -12) / i * (1 + i)               # B26 = PV(roi/12, 12, -B25, 0, 1)
    corpus = (first * (1 + infl) / (roi - infl)) * (1 - ((1 + infl) / (1 + roi)) ** (g["life"] - 1)) + first
    return gap, at_ret, first, corpus


def link_value(items, sel):
    if not sel:
        return None
    kind, _, key = sel.partition(":")
    if kind == "cat":
        return sum(float(i.get("value") or 0) for i in items if i["cat"] == key)
    if kind == "prefix":
        return sum(float(i.get("value") or 0) for i in items if i["name"].startswith(key))
    return sum(float(i.get("value") or 0) for i in items if i["name"] == key)


def link_label(sel):
    kind, _, key = (sel or "").partition(":")
    if kind == "cat":
        return f"All {ap.CAT.get(key, (key,))[0].lower()}"
    if kind == "prefix":
        return f"All items starting ‘{key}’"
    return key


def evaluate(plan, items, this_year):
    out = []
    for g in plan["goals"]:
        n = max(0, int(g["year"]) - this_year)
        if g["kind"] == "retirement":
            gap, at_ret, first, target = retirement_target(g, n)
            extra = {"gap": gap, "at_ret": at_ret, "first": first}
        else:
            lv = link_value(items, g.get("pv_link"))
            cost = lv if lv is not None else float(g["pv"] or 0)
            target = cost * (1 + g["infl"] / 100) ** n
            extra = {"cost": cost, "cost_linked": lv is not None}
        rows = []
        for r in g["inv"]:
            lv = link_value(items, r.get("link"))
            pv = lv if lv is not None else float(r.get("pv") or 0)
            rows.append({**r, "pv_used": pv, "fv": inv_fv(r, n, pv), "linked": lv is not None})
        tot = sum(x["fv"] for x in rows)
        out.append({"g": g, "n": n, "target": target, "rows": rows, "total": tot, "diff": tot - target, **extra})
    return out


# ---------------- storage ----------------
def load_plan(run):
    ui.settings_init(run)
    return ui.get_setting(run, "planner", SEED)


def save_plan(run, plan):
    ui.set_setting(run, "planner", plan)


# ---------------- page ----------------
def render(run, inr, kpis, IS_MOBILE):
    plan = load_plan(run)
    data = ap.load(run)
    items = data[sorted(data)[-1]]["items"] if data else []
    asof = data[sorted(data)[-1]]["asOn"] if data else date.today()
    this_year = date.today().year
    res = evaluate(plan, items, this_year)

    b = plan["budget"]
    inc_y = b["income_m"] * 12 + b["income_a"] + b["lump_m"] * 12 + b["lump_a"]
    ess_y = b["ess_m"] * 12 + b["ess_a"]
    inv_m = sum((r.get("m") or 0) for e in res for r in e["rows"])
    inv_a = sum((r.get("a") or 0) for e in res for r in e["rows"])
    sav_m = b["income_m"] + b["lump_m"] - b["ess_m"]
    sav_a = b["income_a"] + b["lump_a"] - b["ess_a"]
    tot_assets = ap.totals(items)["assets"] if items else 0

    st.caption(f"{plan['name']} · age {plan['age']} · plan reviewed {date.fromisoformat(plan['reviewed']):%d %b %Y} · "
               f"linked values as on {asof:%d %b %Y}. Same formulas as your Financial Planner sheet.")
    ui.kpi_cards([("Income (year)", ui.short(inc_y), "salary + year-end", ""),
                  ("Essential expenses (year)", ui.short(ess_y), f"{ui.short(b['ess_m'])} a month + {ui.short(b['ess_a'])}", ""),
                  ("Investment planned (year)", ui.short(inv_m * 12 + inv_a), f"{inr(inv_m)} a month + {inr(inv_a)} a year", ""),
                  ("Assets today", ui.short(tot_assets), "live from 💰 Assets", "")])

    t1, t2, t3 = st.tabs(["Plan", "Goal details", "Edit plan"])

    with t1:
        c1, c2 = (st.container(), st.container()) if IS_MOBILE else st.columns([1.15, 1])
        with c1:
            st.markdown('<div class="sec">Comprehensive family budget</div>', unsafe_allow_html=True)
            disc_m, disc_a = sav_m - inv_m, sav_a - inv_a
            bt = pd.DataFrame([
                ["Income (in hand)", b["income_m"], b["income_a"]],
                ["Lump-sum year-end income", b["lump_m"], b["lump_a"]],
                ["Non-discretionary expenses", b["ess_m"], b["ess_a"]],
                ["Savings", sav_m, sav_a],
                ["Investment planned (from goals)", inv_m, inv_a],
                ["Left for discretionary", disc_m, disc_a]], columns=["Item", "Monthly ₹", "Annual items ₹"])
            bt["Annual total ₹"] = bt["Monthly ₹"] * 12 + bt["Annual items ₹"]
            for c in ["Monthly ₹", "Annual items ₹", "Annual total ₹"]:
                bt[c] = bt[c].map(lambda v: inr(v)[1:] if v >= 0 else "−" + inr(-v)[1:])
            st.dataframe(bt, hide_index=True, width="stretch")
            if disc_m < 0 or disc_a < 0:
                st.caption("A minus in ‘Left for discretionary’ means the plan's SIPs take more than you save.")
        with c2:
            st.markdown('<div class="sec">Current assets in brief (live)</div>', unsafe_allow_html=True)
            grp = [("Cash + bank", ["cash", "bank"]), ("FD", ["fd"]), ("Demat equity", ["demat"]), ("Mutual funds", ["mf"]),
                   ("NPS, GPF, PPF", ["nps", "pf"]), ("Jewellery", ["gold"]), ("Others (insurance, co-op, APY)", ["ins", "coop", "apy"])]
            ab = pd.DataFrame([[n, sum(float(i.get("value") or 0) for i in items if i["cat"] in ks)] for n, ks in grp],
                              columns=["Asset", "Value ₹"])
            ab.loc[len(ab)] = ["Total", ab["Value ₹"].sum()]
            ab["Value ₹"] = ab["Value ₹"].map(lambda v: inr(v)[1:])
            st.dataframe(ab, hide_index=True, width="stretch")

        st.markdown('<div class="sec">Goals A–H</div>', unsafe_allow_html=True)
        summ = []
        for e in res:
            g = e["g"]
            summ.append({"Goal": f"{g['letter']} · {g['name']}" + (" 🔗" if e.get("cost_linked") else ""),
                         "Target year": str(g["year"]), "Years left": e["n"],
                         "Target (future ₹)": inr(e["target"])[1:],
                         "Set aside today ₹": inr(sum(r["pv_used"] for r in e["rows"] if not r.get("fixed_fv")))[1:],
                         "SIP / month ₹": inr(sum(r.get("m") or 0 for r in e["rows"]))[1:],
                         "Will have ₹": inr(e["total"])[1:],
                         "Result": ("✅ Excess " if e["diff"] >= 0 else "🔻 Short ") + inr(abs(e["diff"]))[1:]})
        st.dataframe(pd.DataFrame(summ), hide_index=True, width="stretch", height=(len(summ) + 1) * 35 + 3)
        ex = sum(e["diff"] for e in res if e["diff"] > 0); sh = -sum(e["diff"] for e in res if e["diff"] < 0)
        st.markdown(f"Total excess **{inr(ex)}** · total short **{inr(sh)}** · "
                    + (f"**net excess {inr(ex - sh)}**" if ex >= sh else f"**net short {inr(sh - ex)}**")
                    + " — your sheet plans to use Goal B's excess for Goal C.")

    with t2:
        for e in res:
            g = e["g"]
            tag = ("Excess " if e["diff"] >= 0 else "Short ") + inr(abs(e["diff"]))
            with st.expander(f"{g['letter']} · {g['name']} — {tag}", expanded=False):
                if g["kind"] == "retirement":
                    rt = pd.DataFrame([
                        ["Post-retirement monthly expense (today's price)", inr(g["exp"])],
                        ["− Pension / other income (today's price)", inr(g["pension"])],
                        ["= Monthly amount to plan", inr(e["gap"])],
                        [f"Same amount in {g['year']} at {g['infl']}% inflation", inr(e["at_ret"])],
                        ["Corpus for the first year", inr(e["first"])],
                        [f"Corpus needed ({g['life']} yrs at {g['roi']}%)", inr(e["target"])]], columns=["", "₹"])
                    st.dataframe(rt, hide_index=True, width="stretch")
                else:
                    st.markdown(f"Cost today **{inr(e['cost'])}**"
                                + (f" 🔗 ({link_label(g['pv_link'])} in 💰 Assets)" if e["cost_linked"] else "")
                                + f" · {'interest' if g.get('pv_link') == 'cat:loan' else 'inflation'} **{g['infl']}%** · target **{g['year']}** "
                                f"({e['n']} yrs) → needed **{inr(e['target'])}**")
                it = pd.DataFrame([{
                    "Investment": r["name"],
                    "Return %": "–" if r.get("fixed_fv") else f"{r.get('rate') or 0:g}",
                    "Value today ₹": "–" if r.get("fixed_fv") else inr(r["pv_used"])[1:] + (" 🔗" if r["linked"] else ""),
                    "Monthly ₹": inr(r.get("m") or 0)[1:], "Annual ₹": inr(r.get("a") or 0)[1:],
                    "Step-up %": f"{r.get('step') or 0:g}",
                    "Future value ₹": inr(r["fv"])[1:],
                    "Note": (f"Linked: {link_label(r['link'])}. " if r["linked"] else "") + (r.get("note") or "")}
                    for r in e["rows"]])
                if not it.empty:
                    st.dataframe(it, hide_index=True, width="stretch")
                st.markdown(f"Total future value **{inr(e['total'])}** against **{inr(e['target'])}** → "
                            + (f":green[**Excess {inr(e['diff'])}**]" if e["diff"] >= 0 else f":red[**Short {inr(-e['diff'])}**]"))
        st.caption("🔗 = value follows the live item in 💰 Assets (latest month). Returns are your sheet's; "
                   "15–20% for equity is optimistic, so check the result at 10–12% too under Edit plan.")

    with t3:
        st.caption("Change anything and press Save. ‘Linked asset’ makes Value today follow 💰 Assets; leave it blank to type the value.")
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Name", plan["name"])
        age = c2.number_input("Age", value=int(plan["age"]), step=1)
        reviewed = c3.date_input("Plan review date", value=date.fromisoformat(plan["reviewed"]), format="DD/MM/YYYY")
        st.markdown("**Family budget**")
        b1, b2, b3 = st.columns(3)
        nb = {"income_m": b1.number_input("Income in hand / month ₹", value=int(b["income_m"]), step=1000),
              "income_a": b1.number_input("Income – annual items ₹", value=int(b["income_a"]), step=1000),
              "lump_m": b2.number_input("Year-end lump sum / month ₹", value=int(b["lump_m"]), step=1000),
              "lump_a": b2.number_input("Year-end lump sum / year ₹", value=int(b["lump_a"]), step=1000),
              "ess_m": b3.number_input("Non-discretionary / month ₹", value=int(b["ess_m"]), step=1000),
              "ess_a": b3.number_input("Non-discretionary – annual items ₹", value=int(b["ess_a"]), step=1000)}
        ret = next(g for g in plan["goals"] if g["kind"] == "retirement")
        st.markdown("**Retirement (Goal A)**")
        r1, r2, r3 = st.columns(3)
        nr = {"exp": r1.number_input("Monthly expense after retirement (today) ₹", value=int(ret["exp"]), step=1000),
              "pension": r1.number_input("Pension / other income (today) ₹", value=int(ret["pension"]), step=1000),
              "year": r2.number_input("Retirement year", value=int(ret["year"]), step=1),
              "infl": r2.number_input("Inflation %", value=float(ret["infl"]), step=0.5),
              "roi": r3.number_input("Return after retirement %", value=float(ret["roi"]), step=0.5),
              "life": r3.number_input("Years after retirement", value=int(ret["life"]), step=1)}
        others = [g for g in plan["goals"] if g["kind"] != "retirement"]
        st.markdown("**Goals B onwards**")
        gdf = pd.DataFrame([{"Letter": g["letter"], "Goal": g["name"], "Cost today ₹": g["pv"], "Inflation %": g["infl"],
                             "Target year": g["year"], "Cost linked to": g.get("pv_link", "")} for g in others])
        opts = [""] + ["prefix:GPF"] + [f"cat:{k}" for k, _, _ in ap.CATS] + \
               sorted({f"item:{i['name']}" for i in items})
        ge = st.data_editor(gdf, hide_index=True, num_rows="dynamic", width="stretch", key="pl_goals",
                            height=(len(gdf) + 2) * 35 + 3,
                            column_config={"Cost linked to": st.column_config.SelectboxColumn(
                                               options=opts, help="Follow a live figure from 💰 Assets, e.g. cat:loan = all loans outstanding"),"Cost today ₹": st.column_config.NumberColumn(format="%d", step=10000),
                                           "Target year": st.column_config.NumberColumn(format="%d", step=1)})
        st.markdown("**Investments for each goal**")
        letters = ["A"] + [str(x) for x in ge["Letter"].dropna()]
        idf = pd.DataFrame([{"Goal": g["letter"], "Investment": r["name"], "Return %": r.get("rate"),
                             "Value today ₹": r.get("pv"), "Linked asset": r.get("link", ""),
                             "Monthly ₹": r.get("m"), "Annual ₹": r.get("a"), "Step-up %": r.get("step"),
                             "Fixed future value ₹": r.get("fixed_fv"), "Note": r.get("note", "")}
                            for g in plan["goals"] for r in g["inv"]])
        ie = st.data_editor(idf, hide_index=True, num_rows="dynamic", width="stretch", key="pl_inv",
                            height=(len(idf) + 2) * 35 + 3,
                            column_config={"Goal": st.column_config.SelectboxColumn(options=letters, required=True, width="small"),
                                           "Linked asset": st.column_config.SelectboxColumn(options=opts,
                                               help="cat: whole category · item: one item · prefix:GPF = all GPF items"),
                                           "Value today ₹": st.column_config.NumberColumn(format="%d", step=10000),
                                           "Monthly ₹": st.column_config.NumberColumn(format="%d", step=500),
                                           "Annual ₹": st.column_config.NumberColumn(format="%d", step=1000),
                                           "Fixed future value ₹": st.column_config.NumberColumn(
                                               format="%d", help="For lump sums like gratuity: the amount you'll get, no growth")})
        s1, s2 = st.columns(2)
        if s1.button("Save plan", type="primary", key="pl_save"):
            num = lambda v: None if v is None or pd.isna(v) else float(v)
            goals = [{**ret, **nr, "inv": []}]
            for r in ge.dropna(subset=["Letter", "Goal"]).itertuples():
                g = {"letter": str(r.Letter), "name": r.Goal, "kind": "goal", "year": int(r._5 or this_year),
                     "pv": float(r._3 or 0), "infl": float(r._4 or 0), "inv": []}
                if isinstance(r._6, str) and r._6:
                    g["pv_link"] = r._6
                goals.append(g)
            by = {g["letter"]: g for g in goals}
            for r in ie.dropna(subset=["Goal", "Investment"]).itertuples():
                if r.Goal not in by:
                    continue
                row = {"name": r.Investment, "rate": num(r._3), "pv": num(r._4) or 0, "m": num(r._6) or 0,
                       "a": num(r._7) or 0, "step": num(r._8) or 0, "note": r.Note if isinstance(r.Note, str) else ""}
                if isinstance(r._5, str) and r._5:
                    row["link"] = r._5
                if num(r._9):
                    row["fixed_fv"] = num(r._9)
                by[r.Goal]["inv"].append(row)
            save_plan(run, {"name": name, "age": int(age), "reviewed": reviewed.isoformat(), "budget": nb, "goals": goals})
            st.toast("Plan saved"); st.rerun()
        with s2.popover("Reset to my July 2026 sheet"):
            st.write("Puts back the goals and investments from Financial Planner_Banhimay_July26 (with GPF, NPS and PPF linked).")
            if st.button("Reset", key="pl_reset"):
                save_plan(run, SEED); st.rerun()
