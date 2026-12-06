"""📋 Planner — goals A–H that move with your expenses and your Assets every month.

How each number is found
  • Set aside today  = assets you tag to the goal (whole item, a % of it, or a fixed ₹ part), at their latest value.
  • Monthly amount   = typed by you, or automatic: average of the last N full months of expense entries whose
                       note matches the goal's keywords + the SIPs of mutual funds tagged to the goal, plus any extra.
  • Ordinary goal    = cost today × (1+inflation)^years  vs  set-aside grown at each tag's return + monthly/yearly
                       contributions (same step-up annuity formula as the Financial Planner sheet) + future lump sums.
  • Retirement       = residual monthly gap → corpus (sheet formula) vs set-aside + lump sums (gratuity).
  • Loan goal        = live loan balance repaid month by month with your actual repayment at the loan interest
                       → loan-free month; anything still owed at the target date is the target, tagged money pays it.
Stored as JSON under key "planner2" in app_settings.
"""
from datetime import date

import pandas as pd
import streamlit as st

import assets_page as ap
import ui

TYPES = {"goal": "Goal", "retirement": "Retirement", "loan": "Loan payoff"}
DEFAULT_RET = {"cash": 6, "bank": 3, "fd": 7, "demat": 15, "mf": 15, "ins": 6, "nps": 10, "pf": 7.1, "gold": 7, "coop": 7, "apy": 8}

SEED = {
    "name": "Banhimay Mandal", "age": 48, "reviewed": "2026-07-01", "avg_months": 3,
    "income": {"monthly": 120000, "yearly": 60000},
    "retirement": {"exp": 63000, "pension": 60000, "roi": 8.0, "life": 30},
    "goals": [
        {"letter": "A", "name": "Retirement", "type": "retirement", "year": 2038, "cost": 0, "infl": 6.0,
         "lump": 1500000, "lump_year": 2038, "lump_note": "Gratuity"},
        {"letter": "B", "name": "Mithai's education (doctor)", "type": "goal", "year": 2034, "cost": 3000000, "infl": 6.0,
         "monthly": 8000, "sip_ret": 7.1, "note": "₹8,000 a month = GPF contribution"},
        {"letter": "C", "name": "Mithi's education (administrator)", "type": "goal", "year": 2044, "cost": 2500000, "infl": 6.0,
         "monthly": 4000, "sip_ret": 15, "yearly": 1000, "yearly_ret": 10, "note": "SOP2 ₹4,000 + NPS ₹1,000 a year"},
        {"letter": "D", "name": "Car (4-wheeler)", "type": "goal", "year": 2030, "cost": 800000, "infl": 6.0},
        {"letter": "E", "name": "Mithai's marriage", "type": "goal", "year": 2042, "cost": 2000000, "infl": 6.0,
         "yearly": 20000, "yearly_ret": 7.1, "note": "PPF ₹20,000 a year"},
        {"letter": "F", "name": "Mithi's marriage", "type": "goal", "year": 2047, "cost": 2000000, "infl": 6.0,
         "monthly": 2000, "sip_ret": 15, "note": "SOP3 ₹2,000"},
        {"letter": "G", "name": "Family tour (yearly)", "type": "goal", "year": 2027, "cost": 150000, "infl": 8.0},
        {"letter": "H", "name": "Become loan-free", "type": "loan", "year": 2030, "cost": 0, "infl": 8.55,
         "loan_link": "cat:loan", "kw": "HBL repay, HBL EMI, HBL top-up", "extra": 8250,
         "note": "+ ₹8,250 Co-op instalment cut from salary"},
    ],
    "tags": [
        {"asset": "cat:mf", "goal": "B", "pct": None, "fixed": 1000000, "ret": 15, "note": "SOP1: ₹10 L of the MF portfolio"},
        {"asset": "prefix:GPF", "goal": "B", "pct": 100, "fixed": None, "ret": 7.1, "note": "GPF partial withdrawal"},
        {"asset": "cat:nps", "goal": "C", "pct": 100, "fixed": None, "ret": 10, "note": ""},
        {"asset": "cat:demat", "goal": "D", "pct": None, "fixed": 500000, "ret": 15, "note": "Equity investment"},
        {"asset": "item:PPF – SBI", "goal": "E", "pct": 100, "fixed": None, "ret": 7.1, "note": ""},
        {"asset": "cat:gold", "goal": "E", "pct": None, "fixed": 1500000, "ret": 6, "note": "Jewellery"},
        {"asset": "cat:gold", "goal": "F", "pct": None, "fixed": 1000000, "ret": 6, "note": "Jewellery"},
        {"asset": "cat:demat", "goal": "G", "pct": None, "fixed": 200000, "ret": 15, "note": "Equity investment"},
        {"asset": "cat:mf", "goal": "H", "pct": None, "fixed": 500000, "ret": 15, "note": "Mutual fund kept for loan closure"},
    ],
}


# ---------------- helpers ----------------
def nz(v, d=0.0):
    try:
        return d if v is None or pd.isna(v) else float(v)
    except Exception:
        return d


def sel_items(items, sel):
    kind, _, key = (sel or "").partition(":")
    if kind == "cat":
        return [i for i in items if i["cat"] == key]
    if kind == "prefix":
        return [i for i in items if i["name"].startswith(key)]
    return [i for i in items if i["name"] == key]


def sel_label(sel):
    kind, _, key = (sel or "").partition(":")
    if kind == "cat":
        return f"All {ap.CAT.get(key, (key,))[0].lower()}"
    if kind == "prefix":
        return f"All {key} items"
    return key


def annual_equiv(c, m, a):
    i = c / 12
    return m * ((1 + i) ** 12 - 1) / i * (1 + i) / (1 + c) + a


def stream_fv(m, a, rate, step, n):
    """Monthly m and yearly a contributions for n years (sheet's step-up annuity formula)."""
    if n <= 0 or (not m and not a):
        return 0.0
    c, h = (rate or 0) / 100 or 1e-9, (step or 0) / 100
    g = annual_equiv(c, m, 0) + 0
    out = 0.0
    if m:
        out += (g * (1 + c) * n * (1 + c) ** (n - 1)) if abs(c - h) < 1e-12 else (g * (1 + c)) / ((c - h) / ((1 + c) ** n - (1 + h) ** n))
    if a:
        out += a * (((1 + c) ** n - 1) / c) * (1 + c)
    return out


def retirement_target(rt, infl, n):
    infl, roi = infl / 100, rt["roi"] / 100
    gap = rt["exp"] - rt["pension"]
    at_ret = gap * (1 + infl) ** n
    i = roi / 12
    first = at_ret * (1 - (1 + i) ** -12) / i * (1 + i)
    corpus = (first * (1 + infl) / (roi - infl)) * (1 - ((1 + infl) / (1 + roi)) ** (rt["life"] - 1)) + first
    return gap, at_ret, first, corpus


def months_avg(df, kw, n_months, today):
    """Average per month of expense entries whose note contains any keyword, over the last n full months."""
    words = [w.strip().lower() for w in (kw or "").split(",") if w.strip()]
    if not words or df is None or df.empty:
        return 0.0, []
    end = today.replace(day=1)
    ms = []
    y, m = end.year, end.month
    for _ in range(n_months):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        ms.append(f"{y}-{m:02d}")
    x = df[df.month.isin(ms)]
    x = x[x.note.str.lower().apply(lambda s: any(w in s for w in words))]
    return float(x.amount.sum()) / n_months, ms


def tag_values(plan, items):
    """Live ₹ value of each tag; fixed parts are capped at what's left of the asset."""
    out, used = [], {}
    for t in plan["tags"]:
        its = sel_items(items, t["asset"])
        val = sum(nz(i.get("value")) for i in its)
        left = val - used.get(t["asset"], 0)
        v = min(nz(t.get("fixed")), max(left, 0)) if nz(t.get("fixed")) else val * nz(t.get("pct"), 100) / 100
        used[t["asset"]] = used.get(t["asset"], 0) + v
        sip = sum(nz(i.get("sip")) for i in its) * (nz(t.get("pct")) / 100 if not nz(t.get("fixed")) else 0)
        out.append({**t, "value": v, "asset_total": val, "sip": sip})
    return out


def loan_payoff(balance, rate, pay, months_to_target):
    """Month-by-month: returns (months to loan-free or None, balance left at target)."""
    b, r = balance, rate / 1200
    left_at_target, free = None, None
    for k in range(1, 12 * 40):
        b = b * (1 + r) - pay
        if k == months_to_target:
            left_at_target = max(b, 0)
        if b <= 0 and free is None:
            free = k
        if free is not None and left_at_target is not None:
            break
        if pay <= balance * r and k > months_to_target:
            break
    return free, (left_at_target if left_at_target is not None else 0)


def add_months(d, k):
    y, m = divmod(d.month - 1 + k, 12)
    return date(d.year + y, m + 1, 1)


def evaluate(plan, items, df, today):
    tags = tag_values(plan, items)
    out = []
    for g in plan["goals"]:
        n = max(0, int(g["year"]) - today.year)
        gt = [t for t in tags if t["goal"] == g["letter"]]
        aside = sum(t["value"] for t in gt)
        auto, ms = months_avg(df, g.get("kw"), plan.get("avg_months", 3), today)
        auto += sum(t["sip"] for t in gt)
        typed = g.get("monthly")
        monthly = (nz(typed) if typed is not None and not pd.isna(typed) else auto) + nz(g.get("extra"))
        src = ("typed" if typed is not None and not pd.isna(typed) else
               f"avg {', '.join(ui.mshort(m) for m in reversed(ms))}" if g.get("kw") else
               "SIPs of tagged funds" if auto else "–")
        e = {"g": g, "n": n, "tags": gt, "aside": aside, "monthly": monthly, "auto": auto, "src": src}
        lump = nz(g.get("lump"))
        if g["type"] == "loan":
            bal = sum(nz(i.get("value")) for i in sel_items(items, g.get("loan_link", "cat:loan")))
            mt = max(0, (int(g["year"]) - today.year) * 12 + 12 - today.month)
            free, left = loan_payoff(bal, g["infl"], monthly, mt)
            have = sum(t["value"] * (1 + nz(t["ret"]) / 100) ** (mt / 12) for t in gt) + lump
            e.update(cost=bal, target=left, have=have, diff=have - left, free=add_months(today, free) if free else None)
        else:
            have = sum(t["value"] * (1 + nz(t["ret"]) / 100) ** n for t in gt)
            have += stream_fv(monthly, 0, nz(g.get("sip_ret"), 15), nz(g.get("step")), n)
            have += stream_fv(0, nz(g.get("yearly")), nz(g.get("yearly_ret"), 7.1), 0, n)
            ly = int(nz(g.get("lump_year"), g["year"]))
            have += lump * (1 + nz(g.get("lump_ret")) / 100) ** max(0, int(g["year"]) - ly) if ly <= int(g["year"]) else 0
            if g["type"] == "retirement":
                gap, at_ret, first, target = retirement_target(plan["retirement"], g["infl"], n)
                e.update(cost=gap, gap=gap, at_ret=at_ret, first=first)
            else:
                target = nz(g["cost"]) * (1 + g["infl"] / 100) ** n
                e.update(cost=nz(g["cost"]))
            e.update(target=target, have=have, diff=have - target)
        out.append(e)
    return out, tags


def load_plan(run):
    ui.settings_init(run)
    return ui.get_setting(run, "planner2", SEED)


def save_plan(run, plan):
    ui.set_setting(run, "planner2", plan)


# ---------------- page ----------------
def render(run, inr, kpis, IS_MOBILE, df=None, CK=None):
    plan = load_plan(run)
    data = ap.load(run)
    items = data[sorted(data)[-1]]["items"] if data else []
    asof = data[sorted(data)[-1]]["asOn"] if data else date.today()
    today = date.today()
    res, tags = evaluate(plan, items, df, today)
    N = plan.get("avg_months", 3)
    r0 = lambda v: inr(v)[1:] if v >= 0 else "−" + inr(-v)[1:]

    # actual spending, last N full months
    import features
    spend = {"living": 0, "loans": 0, "ins": 0}
    if df is not None and not df.empty:
        _, ms = months_avg(df, "x", N, today)
        x = df[df.month.isin(ms) & df.cat.isin(CK)]
        spend["loans"] = x[x.cat == "emi"].amount.sum() / N
        y12 = df[(df.d >= pd.Timestamp(add_months(today, -12))) & (df.cat == "instax")]
        spend["ins"] = y12.amount.sum() / 12
        spend["living"] = x[~x.cat.isin(features.LUMPY)].amount.sum() / N
    sips = sum(e["monthly"] for e in res if e["g"]["type"] != "loan")
    inc = plan["income"]["monthly"] + plan["income"]["yearly"] / 12
    left = inc - spend["living"] - spend["loans"] - spend["ins"] - sips

    st.caption(f"{plan['name']} · age {plan['age']} · assets as on {asof:%d %b %Y} · spending = average of the last {N} full months. "
               "Everything here moves when you add expenses or update a month in 💰 Assets.")
    ui.kpi_cards([
        ("Income per month", ui.short(inc), "salary + year-end ÷ 12", ""),
        ("Actual spend per month", ui.short(spend["living"] + spend["loans"] + spend["ins"]),
         f"living {ui.short(spend['living'])} · loans {ui.short(spend['loans'])} · insurance {ui.short(spend['ins'])}", ""),
        ("Goal SIPs per month", ui.short(sips), "loan repayment counted in spend", ""),
        ("Left each month", ui.short(left), "income − spend − SIPs", "good" if left >= 0 else "bad")])

    t1, t2, t3 = st.tabs(["Goals A–H", "Goal details", "Assets tagged"])

    # ---------- main editable table ----------
    with t1:
        st.caption("Results come first; scroll right to edit Type, Target year, Cost today, Inflation and Monthly ₹ (type). "
                   "Add a row at the bottom for a new goal, select a row and press 🗑 to delete it, then press Save. "
                   "Leave ‘Monthly ₹ (type)’ blank to use the automatic amount.")
        rows = []
        for e in res:
            g = e["g"]
            if g["type"] == "loan":
                result = (f"✅ Loan-free {e['free']:%b %Y}" if e["free"] and e["target"] <= 0 else
                          f"🔻 {r0(e['target'])} still owed" + (f" · free {e['free']:%b %Y}" if e["free"] else " · not clearing"))
                if e["target"] <= 0 and e["have"]:
                    result += f" · {ui.short(e['have'])} spare"
            else:
                result = ("✅ Excess " if e["diff"] >= 0 else "🔻 Short ") + r0(abs(e["diff"]))
            rows.append({"id": g["letter"], "SL": len(rows) + 1, "Goal": g["name"],
                         "Cost today ₹": nz(g["cost"]) if g["type"] == "goal" else None, "Result": result,
                         "Target ₹": r0(e["target"]),
                         "Will have ₹": r0(e["have"]), "Set aside today ₹": r0(e["aside"]),
                         "Monthly used ₹": r0(e["monthly"]), "From": (f"loan now {ui.short(e['cost'])} · " if g["type"] == "loan" else "") + e["src"] + (" + extra" if nz(g.get("extra")) else ""),
                         "Type": TYPES[g["type"]], "Target year": int(g["year"]),
                         "Inflation / interest %": g["infl"],
                         "Monthly ₹ (type)": g.get("monthly")})
        tbl = pd.DataFrame(rows)
        calc = ["SL", "Monthly used ₹", "From", "Set aside today ₹", "Target ₹", "Will have ₹", "Result"]
        ed = st.data_editor(tbl, hide_index=True, num_rows="dynamic", width="stretch", key="p2_main", disabled=calc,
                            height=(len(tbl) + 2) * 35 + 3,
                            column_config={"id": None, "SL": st.column_config.NumberColumn(width="small", pinned=True, format="%d"),
                                           "Goal": st.column_config.TextColumn(width="medium", required=True, pinned=True),
                                           "Result": st.column_config.TextColumn(width="large"),
                                           "Type": st.column_config.SelectboxColumn(options=list(TYPES.values()), required=True),
                                           "Target year": st.column_config.NumberColumn(format="%d", step=1, required=True),
                                           "Cost today ₹": st.column_config.NumberColumn(format="%d", step=10000,
                                               help="Ordinary goals only. Retirement uses the retirement settings; loans use the live balance."),
                                           "Inflation / interest %": st.column_config.NumberColumn(step=0.5, help="Loan goals: loan interest rate"),
                                           "Monthly ₹ (type)": st.column_config.NumberColumn(format="%d", step=500,
                                               help="Blank = automatic (expenses matching the goal's keywords + SIPs of tagged funds)")})
        tot_ex = sum(e["diff"] for e in res if e["g"]["type"] != "loan" and e["diff"] > 0)
        tot_sh = -sum(e["diff"] for e in res if e["g"]["type"] != "loan" and e["diff"] < 0)
        st.markdown(f"Goals other than the loan: excess **{inr(tot_ex)}** · short **{inr(tot_sh)}** → "
                    + (f"**net excess {inr(tot_ex - tot_sh)}**" if tot_ex >= tot_sh else f"**net short {inr(tot_sh - tot_ex)}**"))

        with st.expander("Goal settings — automatic monthly amount, yearly deposits, lump sums, returns"):
            st.caption("Keywords: expense notes to average (comma-separated, e.g. ‘HBL repay, HBL EMI’). Extra: added every month "
                       "(e.g. a salary deduction not logged as an expense). Lump sum: money arriving in a year (e.g. gratuity).")
            sdf = pd.DataFrame([{"Letter": g["letter"], "SL": k + 1, "Goal": g["name"], "Expense keywords": g.get("kw", ""), "Extra monthly ₹": g.get("extra"),
                                 "SIP return %": g.get("sip_ret", 15), "Step-up %": g.get("step", 0),
                                 "Yearly deposit ₹": g.get("yearly"), "Yearly return %": g.get("yearly_ret", 7.1),
                                 "Lump sum ₹": g.get("lump"), "Lump-sum year": g.get("lump_year"),
                                 "Loan balance from": g.get("loan_link", "") if g["type"] == "loan" else "",
                                 "Note": g.get("note", "")} for k, g in enumerate(plan["goals"])])
            loan_opts = ["", "cat:loan"] + sorted({f"item:{i['name']}" for i in items if i["cat"] == "loan"})
            se = st.data_editor(sdf, hide_index=True, width="stretch", key="p2_set", disabled=["SL", "Goal"],
                                height=(len(sdf) + 1) * 35 + 3,
                                column_config={"Letter": None, "Extra monthly ₹": st.column_config.NumberColumn(format="%d"),
                                               "Yearly deposit ₹": st.column_config.NumberColumn(format="%d"),
                                               "Lump sum ₹": st.column_config.NumberColumn(format="%d"),
                                               "Lump-sum year": st.column_config.NumberColumn(format="%d"),
                                               "Loan balance from": st.column_config.SelectboxColumn(options=loan_opts)})
            c1, c2, c3 = st.columns(3)
            inc_m = c1.number_input("Income in hand / month ₹", value=int(plan["income"]["monthly"]), step=1000)
            inc_y = c1.number_input("Year-end lump-sum income ₹", value=int(plan["income"]["yearly"]), step=1000)
            rt = plan["retirement"]
            r_exp = c2.number_input("Retirement: monthly expense (today) ₹", value=int(rt["exp"]), step=1000)
            r_pen = c2.number_input("Retirement: pension (today) ₹", value=int(rt["pension"]), step=1000)
            r_roi = c3.number_input("Return after retirement %", value=float(rt["roi"]), step=0.5)
            r_life = c3.number_input("Years after retirement", value=int(rt["life"]), step=1)
            avg_m = st.select_slider("Average expenses over the last", options=[1, 2, 3, 6, 12], value=N,
                                     format_func=lambda k: f"{k} month" + ("s" if k > 1 else ""))

        b1, b2 = st.columns([1, 1])
        if b1.button("💾 Save goals", type="primary", key="p2_save"):
            inv_t = {v: k for k, v in TYPES.items()}
            old = {g["letter"]: g for g in plan["goals"]}
            sset = {r["Letter"]: r for r in se.to_dict("records")}
            goals = []
            used = {str(x) for x in ed["id"].dropna()}
            spare = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in used]
            for r in ed.dropna(subset=["Goal"]).to_dict("records"):
                L = str(r["id"]) if isinstance(r.get("id"), str) and r["id"] else spare.pop(0)
                mt = r["Monthly ₹ (type)"]
                g = {**old.get(L, {}), "letter": L, "name": r["Goal"], "type": inv_t.get(r["Type"], "goal"),
                     "year": int(nz(r["Target year"], today.year)), "cost": nz(r["Cost today ₹"]),
                     "infl": nz(r["Inflation / interest %"], 6),
                     "monthly": None if mt is None or pd.isna(mt) else float(mt)}
                s = sset.get(L)
                if s is not None:
                    ly = s["Lump-sum year"]
                    g.update({"kw": s["Expense keywords"] or "", "extra": nz(s["Extra monthly ₹"]),
                              "sip_ret": nz(s["SIP return %"], 15), "step": nz(s["Step-up %"]),
                              "yearly": nz(s["Yearly deposit ₹"]), "yearly_ret": nz(s["Yearly return %"], 7.1),
                              "lump": nz(s["Lump sum ₹"]), "lump_year": None if ly is None or pd.isna(ly) else int(ly),
                              "note": s["Note"] or ""})
                    if g["type"] == "loan":
                        g["loan_link"] = s["Loan balance from"] or "cat:loan"
                goals.append(g)
            plan.update(goals=goals, avg_months=avg_m, income={"monthly": int(inc_m), "yearly": int(inc_y)},
                        retirement={"exp": int(r_exp), "pension": int(r_pen), "roi": float(r_roi), "life": int(r_life)})
            save_plan(run, plan)
            st.toast("Goals saved"); st.rerun()
        with b2.popover("Reset to my July 2026 sheet"):
            st.write("Puts back goals A–H and asset tags from Financial Planner_Banhimay_July26.")
            if st.button("Reset", key="p2_reset"):
                save_plan(run, SEED); st.rerun()

    # ---------- details ----------
    with t2:
        for e in res:
            g = e["g"]
            head = f"{res.index(e) + 1} · {g['name']}"
            with st.expander(head, expanded=False):
                if g["type"] == "loan":
                    st.markdown(f"Loans outstanding now **{inr(e['cost'])}** ({sel_label(g.get('loan_link'))}) at **{g['infl']}%**. "
                                f"Repaying **{inr(e['monthly'])} a month** ({e['src']}"
                                + (f" + extra {inr(nz(g.get('extra')))}" if nz(g.get('extra')) else "") + ").")
                    st.markdown((f"At this pace you're **loan-free by {e['free']:%B %Y}**." if e["free"] else
                                 "At this pace the loan does **not** clear — the monthly amount doesn't cover the interest.")
                                + f" Owed at the end of {g['year']}: **{inr(e['target'])}**; money tagged to this goal then: **{inr(e['have'])}**.")
                elif g["type"] == "retirement":
                    rt = plan["retirement"]
                    st.markdown(f"Expense {inr(rt['exp'])} − pension {inr(rt['pension'])} = **{inr(e['gap'])} a month** today → "
                                f"{inr(e['at_ret'])} in {g['year']} → corpus needed **{inr(e['target'])}** "
                                f"({rt['life']} yrs at {rt['roi']}%).")
                else:
                    st.markdown(f"Cost today **{inr(e['cost'])}** at {g['infl']}% for {e['n']} yrs → needed **{inr(e['target'])}**.")
                parts = [{"Source": f"🏷️ {sel_label(t['asset'])}" + (f" · {t['note']}" if t.get("note") else ""),
                          "Today ₹": r0(t["value"]), "Return %": f"{nz(t['ret']):g}",
                          "Then ₹": r0(t["value"] * (1 + nz(t["ret"]) / 100) ** e["n"])} for t in e["tags"]]
                if g["type"] != "loan" and e["monthly"]:
                    parts.append({"Source": f"💸 {inr(e['monthly'])} a month ({e['src']})", "Today ₹": "–",
                                  "Return %": f"{nz(g.get('sip_ret'), 15):g}",
                                  "Then ₹": r0(stream_fv(e['monthly'], 0, nz(g.get('sip_ret'), 15), nz(g.get('step')), e['n']))})
                if nz(g.get("yearly")):
                    parts.append({"Source": f"📅 {inr(nz(g['yearly']))} a year", "Today ₹": "–", "Return %": f"{nz(g.get('yearly_ret'), 7.1):g}",
                                  "Then ₹": r0(stream_fv(0, nz(g['yearly']), nz(g.get('yearly_ret'), 7.1), 0, e['n']))})
                if nz(g.get("lump")):
                    parts.append({"Source": f"🎁 {g.get('lump_note') or 'Lump sum'} in {g.get('lump_year') or g['year']}",
                                  "Today ₹": "–", "Return %": "–", "Then ₹": r0(nz(g['lump']))})
                if parts:
                    st.dataframe(pd.DataFrame(parts), hide_index=True, width="stretch")
                if g.get("note"):
                    st.caption(g["note"])
        st.caption("Returns are the ones in your sheet (15–20% for equity is optimistic). Change them under Assets tagged.")

    # ---------- tagging ----------
    with t3:
        st.caption("Tag what you hold to a goal: a whole item, a % of it, or a fixed ₹ part. Values follow the latest month in "
                   "💰 Assets. A fixed part can't be more than what's left of that asset after the rows above it.")
        letters = [g["letter"] for g in plan["goals"]]
        gname = {g["letter"]: f"{k + 1} · {g['name']}" for k, g in enumerate(plan["goals"])}
        gback = {v: k for k, v in gname.items()}
        opts = ["prefix:GPF"] + [f"cat:{k}" for k, _, _ in ap.CATS if k != "loan"] + \
               sorted({f"item:{i['name']}" for i in items if i["cat"] != "loan"})
        tv = {id(t): t for t in tags}
        tdf = pd.DataFrame([{"Asset": t["asset"], "Goal": gname.get(t["goal"], t["goal"]), "Share %": t.get("pct"), "Fixed ₹": t.get("fixed"),
                             "Return %": t.get("ret"), "Note": t.get("note", ""), "Value now ₹": r0(t["value"])} for t in tags])
        te = st.data_editor(tdf, hide_index=True, num_rows="dynamic", width="stretch", key="p2_tags", disabled=["Value now ₹"],
                            height=(len(tdf) + 2) * 35 + 3,
                            column_config={"Asset": st.column_config.SelectboxColumn(options=opts, required=True, width="medium"),
                                           "Goal": st.column_config.SelectboxColumn(options=list(gname.values()), required=True, width="medium"),
                                           "Share %": st.column_config.NumberColumn(min_value=0, max_value=100, help="Use either Share % or Fixed ₹"),
                                           "Fixed ₹": st.column_config.NumberColumn(format="%d", step=10000),
                                           "Return %": st.column_config.NumberColumn(step=0.5)})
        if st.button("💾 Save tags", type="primary", key="p2_tsave"):
            new = []
            for r in te.dropna(subset=["Asset", "Goal"]).itertuples():
                cat = r.Asset.partition(":")[2] if r.Asset.startswith("cat:") else None
                new.append({"asset": r.Asset, "goal": gback.get(r.Goal, r.Goal), "pct": None if pd.isna(r._3) else float(r._3),
                            "fixed": None if pd.isna(r._4) else float(r._4),
                            "ret": nz(r._5, DEFAULT_RET.get(cat, 8)), "note": r.Note if isinstance(r.Note, str) else ""})
            plan["tags"] = new
            save_plan(run, plan)
            st.toast("Tags saved"); st.rerun()

        st.markdown('<div class="sec">Not yet tagged to any goal</div>', unsafe_allow_html=True)
        free = []
        for k, label, _ in ap.CATS:
            if k == "loan":
                continue
            tot = sum(nz(i.get("value")) for i in items if i["cat"] == k)
            if not tot:
                continue
            tagged = 0.0
            for t in tags:
                its = sel_items(items, t["asset"])
                share = sum(nz(i.get("value")) for i in its if i["cat"] == k)
                whole = sum(nz(i.get("value")) for i in its)
                tagged += t["value"] * (share / whole) if whole else 0
            free.append({"Asset": label, "Total ₹": r0(tot), "Tagged ₹": r0(tagged), "Free ₹": r0(max(tot - tagged, 0))})
        st.dataframe(pd.DataFrame(free), hide_index=True, width="stretch", height=(len(free) + 1) * 35 + 3)
