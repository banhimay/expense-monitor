"""Budgets, upcoming payments, quick-add buttons, Home dashboard and the full backup."""
import json
from calendar import monthrange
from datetime import date, datetime, timedelta
from io import BytesIO

import pandas as pd
import streamlit as st

import ui

FREQ = {"Monthly": 1, "Every 2 months": 2, "Quarterly": 3, "Half-yearly": 6, "Yearly": 12}
NOT_LOGGED = "(reminder only)"
LUMPY = {"emi", "instax", "asset", "card", "lent"}   # no monthly budget by default; not part of living spend

DEFAULT_PAYMENTS = [
    {"name": "HBL EMI", "amount": 19571, "freq": "Monthly", "next": "2027-01-07", "cat": "emi"},
    {"name": "HBL top-up EMI", "amount": 4570, "freq": "Monthly", "next": "2027-01-08", "cat": "emi"},
    {"name": "Cable", "amount": 300, "freq": "Monthly", "next": "2026-12-09", "cat": "subs"},
    {"name": "Claude subscription", "amount": 2400, "freq": "Monthly", "next": "2026-12-27", "cat": "subs"},
    {"name": "Train ticket – monthly", "amount": 355, "freq": "Monthly", "next": "2026-12-30", "cat": "travel"},
    {"name": "Mithi school fees (2 months)", "amount": 1000, "freq": "Every 2 months", "next": "2027-01-01", "cat": "edu"},
    {"name": "WBSEDCL electricity (3 months)", "amount": 8700, "freq": "Quarterly", "next": "2027-02-01", "cat": "home"},
    {"name": "Mithai school fees (3 months)", "amount": 6000, "freq": "Quarterly", "next": "2027-03-01", "cat": "edu"},
    {"name": "PPF deposit", "amount": 20000, "freq": "Yearly", "next": "2027-03-15", "cat": NOT_LOGGED},
    {"name": "Max Online Term premium", "amount": 21600, "freq": "Yearly", "next": "2027-07-01", "cat": "instax"},
    {"name": "HDFC Life Sanchay premium", "amount": 60000, "freq": "Yearly", "next": "2027-07-01", "cat": "instax"},
    {"name": "Max Fast Track Super premium", "amount": 60000, "freq": "Yearly", "next": "2027-09-01", "cat": "instax"},
    {"name": "Max Flexi Wealth premium", "amount": 105000, "freq": "Yearly", "next": "2027-11-01", "cat": "instax"},
]
DEFAULT_QUICK = [
    {"label": "Weekly market", "amount": 3000, "cat": "home"},
    {"label": "Weekly office tea", "amount": 300, "cat": "office"},
    {"label": "Snacks", "amount": 150, "cat": "food"},
    {"label": "Misti", "amount": 200, "cat": "food"},
    {"label": "Office lunch", "amount": 200, "cat": "office"},
    {"label": "Metro recharge", "amount": 100, "cat": "travel"},
    {"label": "Amazon purchase", "amount": 0, "cat": "shop"},
    {"label": "Doctor", "amount": 500, "cat": "med"},
]


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, monthrange(y, m)[1]))


def default_budgets(df, ck, today):
    """Average of the last 6 full months for each everyday head, rounded up to ₹500."""
    if df.empty:
        return {"living_cap": 65000, "heads": {}}
    first = add_months(today.replace(day=1), -6).strftime("%Y-%m")
    last = add_months(today.replace(day=1), -1).strftime("%Y-%m")
    x = df[(df.month >= first) & (df.month <= last) & df.cat.isin(ck) & ~df.cat.isin(LUMPY)]
    n = max(1, x.month.nunique())
    avg = x.groupby("cat").amount.sum() / n
    return {"living_cap": 65000, "heads": {k: int(-(-v // 500) * 500) for k, v in avg.items() if v >= 300}}


def load_all(run, df, ck, today):
    ui.settings_init(run)
    return (ui.get_setting(run, "budgets", default_budgets(df, ck, today)),
            ui.get_setting(run, "payments", DEFAULT_PAYMENTS),
            ui.get_setting(run, "quick", DEFAULT_QUICK))


def living_spend(mdf, ck):
    return int(mdf[mdf.cat.isin(ck) & ~mdf.cat.isin(LUMPY)].amount.sum()) if not mdf.empty else 0


def budget_rows(mdf, budgets, LAB):
    rows = []
    for k, b in budgets["heads"].items():
        if not b:
            continue
        s = int(mdf[mdf.cat == k].amount.sum()) if not mdf.empty else 0
        rows.append((f"{ui.HEAD_ICON.get(k, '•')} {LAB.get(k, k)}", s, b))
    return sorted(rows, key=lambda r: -r[1] / r[2] if r[2] else 0)


def budget_warning(mdf, budgets, cat, LAB):
    b = budgets["heads"].get(cat)
    if not b:
        return None
    s = int(mdf[mdf.cat == cat].amount.sum())
    p = s / b
    if p >= 1:
        return f"🔴 {LAB.get(cat, cat)} is over budget: {ui.short(s)} of {ui.short(b)} ({p * 100:.0f}%)."
    if p >= .8:
        return f"🟠 {LAB.get(cat, cat)} is at {p * 100:.0f}% of its {ui.short(b)} budget."
    return None


def upcoming(payments, today, days=45):
    out = []
    for i, p in enumerate(payments):
        try:
            nd = date.fromisoformat(str(p["next"])[:10])
        except Exception:
            continue
        if nd <= today + timedelta(days=days):
            out.append((nd, i, p))
    return sorted(out, key=lambda x: x[0])


def payments_panel(run, payments, today, LAB, inr, add_expense, key, days=45, limit=None):
    up = upcoming(payments, today, days)
    if not up:
        st.caption(f"Nothing due in the next {days} days.")
        return
    for nd, i, p in up[:limit] if limit else up:
        late = nd < today
        when = ("overdue · " if late else "") + ("today" if nd == today else f"{nd:%d %b}")
        c1, c2 = st.columns([5, 2], vertical_alignment="center")
        c1.markdown(f'<div class="pay {"soon" if (nd - today).days <= 7 else ""}"><div>{p["name"]}<div class="w">'
                    f'{when} · {p["freq"].lower()}{"" if p["cat"] == NOT_LOGGED else " · " + LAB.get(p["cat"], p["cat"])}'
                    f'</div></div><div class="a">{inr(p["amount"])}</div></div>', unsafe_allow_html=True)
        if c2.button("✓ Paid", key=f"{key}_paid_{i}", width="stretch",
                     help="Logs it as an expense dated today (unless it's a reminder only) and moves it to its next date"):
            if p["cat"] != NOT_LOGGED:
                add_expense(today, p["amount"], p["cat"], p["name"], False)
            payments[i]["next"] = add_months(nd, FREQ.get(p["freq"], 1)).isoformat()
            ui.set_setting(run, "payments", payments)
            st.toast(f"{p['name']} marked paid · next due {payments[i]['next']}")
            st.rerun()


# ---------------- Home ----------------
def render_home(run, df, cats, CK, LAB, inr, mlabel, add_expense, today, IS_MOBILE):
    import assets_page as ap
    import goals_page as gp
    budgets, payments, _ = load_all(run, df, CK, today)
    this_m = today.strftime("%Y-%m")
    prev_m = add_months(today.replace(day=1), -1).strftime("%Y-%m")
    mdf = df[df.month == this_m] if not df.empty else df
    pdf = df[df.month == prev_m] if not df.empty else df
    spent = int(mdf[mdf.cat.isin(CK)].amount.sum()) if not mdf.empty else 0
    live, cap = living_spend(mdf, CK), budgets.get("living_cap") or 0
    day_frac = today.day / monthrange(today.year, today.month)[1]
    pace = live / cap if cap else 0
    lstate = "bad" if pace > 1 else "warn" if pace > .9 else "good"

    adata = ap.load(run)
    am = sorted(adata)
    net_card = ("Net worth", "–", "add a month in Assets", "")
    if am:
        t = ap.totals(adata[am[-1]]["items"])
        ch = t["net"] - ap.totals(adata[am[-2]]["items"])["net"] if len(am) > 1 else 0
        net_card = ("Net worth", ui.short(t["net"]),
                    f"{'▲' if ch >= 0 else '▼'} {ui.short(abs(ch))} since {ui.mshort(am[-2])}" if len(am) > 1 else
                    f"as on {adata[am[-1]]['asOn']:%d %b}", "good" if ch >= 0 else "bad")
    gsum = gp.summary(run, adata)
    up = upcoming(payments, today, 400)
    nxt = up[0] if up else None

    st.markdown(f"#### {['Good morning', 'Good afternoon', 'Good evening'][min(2, max(0, (datetime.now().hour - 5) // 7))]} · "
                f"{today:%A, %d %B %Y}")
    ui.kpi_cards([
        (f"Living spend · {today:%B}", ui.short(live),
         f"of {ui.short(cap)} cap · {pace * 100:.0f}% used, {day_frac * 100:.0f}% of month gone" if cap else "", lstate if cap else ""),
        (f"All spending · {today:%B}", ui.short(spent),
         f"{ui.mshort(prev_m)}: {ui.short(int(pdf[pdf.cat.isin(CK)].amount.sum()))}" if not pdf.empty else "", ""),
        net_card,
        ("Goals on track", f"{gsum['pct']:.0f}%" if gsum else "–",
         f"gap {ui.short(gsum['gap'])}, GPF covers it" if gsum and gsum['gap'] else "", "good" if gsum and gsum["pct"] >= 85 else "warn"),
        ("Next payment", (ui.short(nxt[2]["amount"]) if nxt else "–"),
         (f"{nxt[2]['name']} · {nxt[0]:%d %b}" if nxt else "none set"), "warn" if nxt and (nxt[0] - today).days <= 7 else ""),
    ])

    left, right = (st.container(), st.container()) if IS_MOBILE else st.columns([1.05, 1])
    with left:
        st.markdown(f'<div class="sec">Where {today:%B}\'s money went</div>', unsafe_allow_html=True)
        g = mdf[mdf.cat.isin(CK)].groupby("cat").amount.sum() if not mdf.empty else pd.Series(dtype=int)
        if g.empty:
            st.caption("No spending logged this month yet.")
        else:
            ui.donut(pd.DataFrame({"Head": [f"{ui.HEAD_ICON.get(k, '')} {LAB.get(k, k)}" for k in g.index], "Amount": g.values}),
                     "Head", "Amount", height=300)
    with right:
        st.markdown('<div class="sec">Budgets this month</div>', unsafe_allow_html=True)
        rows = budget_rows(mdf, budgets, LAB)
        if cap:
            ui.budget_bars([("🧾 Living spend (all everyday heads)", live, cap)])
        ui.budget_bars(rows[:8]) if rows else st.caption("Set budgets in ⚙️ Settings.")
        st.markdown('<div class="sec">Due in the next 45 days</div>', unsafe_allow_html=True)
        payments_panel(run, payments, today, LAB, inr, add_expense, "home", 45, limit=4 if IS_MOBILE else 6)

    if gsum:
        st.markdown('<div class="sec">Goals</div>', unsafe_allow_html=True)
        ui.goal_rings(gsum["rings"])

    c1, c2 = (st.container(), st.container()) if IS_MOBILE else st.columns(2)
    with c1:
        st.markdown('<div class="sec">Net worth</div>', unsafe_allow_html=True)
        if am:
            ui.line_months(pd.DataFrame({"m": am, "Net worth": [ap.totals(adata[m]["items"])["net"] for m in am]}),
                           "m", "Net worth", height=230)
    with c2:
        st.markdown('<div class="sec">Spending, last 12 months</div>', unsafe_allow_html=True)
        if not df.empty:
            last12 = sorted(df.month.unique())[-12:]
            x = df[df.month.isin(last12) & df.cat.isin(CK)].copy()
            x["Kind"] = x.cat.map(lambda k: "Loans, insurance & big buys" if k in LUMPY else "Living")
            agg = x.groupby(["month", "Kind"]).amount.sum().reset_index()
            ui.stacked_months(agg, "month", "Kind", "amount", height=230, sort_cats=["Living", "Loans, insurance & big buys"])


# ---------------- Settings sections ----------------
def settings_budgets(run, df, CK, LAB, today):
    budgets, payments, quick = load_all(run, df, CK, today)
    st.subheader("Monthly budgets")
    st.caption("Tiles and bars turn amber at 80% and red over 100%. Leave a head blank for no budget. "
               "Living spend = all counted heads except loans, insurance and big purchases.")
    cap = st.number_input("Living spend cap per month ₹", value=int(budgets.get("living_cap") or 0), step=1000)
    bdf = pd.DataFrame([{"cat": k, "Head": f"{ui.HEAD_ICON.get(k, '•')} {LAB[k]}",
                         "Budget ₹": budgets["heads"].get(k)} for k in LAB if k in CK])
    be = st.data_editor(bdf, hide_index=True, width="stretch", key="bud_ed", height=(len(bdf) + 1) * 35 + 3, disabled=["Head"],
                        column_config={"cat": None, "Budget ₹": st.column_config.NumberColumn(step=500, format="%d")})
    if st.button("Save budgets", type="primary"):
        heads = {r.cat: int(r._3) for r in be.itertuples() if not pd.isna(r._3) and r._3 > 0}
        ui.set_setting(run, "budgets", {"living_cap": int(cap), "heads": heads})
        st.toast("Budgets saved"); st.rerun()

    st.divider()
    st.subheader("Upcoming payments")
    st.caption("Yearly, quarterly and monthly bills. They show on 🏠 Home 45 days ahead; ✓ Paid logs the expense and moves "
               f"the date on. Pick head ‘{NOT_LOGGED}’ for things like PPF that aren't expenses.")
    pdf = pd.DataFrame(payments)
    pdf["next"] = pd.to_datetime(pdf["next"]).dt.date
    pe = st.data_editor(pdf, hide_index=True, num_rows="dynamic", width="stretch", key="pay_ed", height=(len(pdf) + 2) * 35 + 3,
                        column_config={"name": st.column_config.TextColumn("Payment", required=True, width="large"),
                                       "amount": st.column_config.NumberColumn("Amount ₹", step=100, format="%d", required=True),
                                       "freq": st.column_config.SelectboxColumn("How often", options=list(FREQ), required=True),
                                       "next": st.column_config.DateColumn("Next due", format="DD/MM/YYYY", required=True),
                                       "cat": st.column_config.SelectboxColumn("Head", options=list(LAB) + [NOT_LOGGED], required=True)})
    st.caption("Head codes: " + " · ".join(f"**{k}** {v}" for k, v in LAB.items()))
    if st.button("Save payments", type="primary"):
        rows = [{"name": r.name, "amount": int(r.amount), "freq": r.freq, "next": pd.Timestamp(r.next).date().isoformat(),
                 "cat": r.cat} for r in pe.dropna(subset=["name", "amount", "next"]).itertuples()]
        ui.set_setting(run, "payments", rows)
        st.toast("Payments saved"); st.rerun()

    st.divider()
    st.subheader("Quick-add buttons")
    st.caption("One-tap buttons on ➕ Add. Amount 0 means you type the amount each time.")
    qe = st.data_editor(pd.DataFrame(quick), hide_index=True, num_rows="dynamic", width="stretch", key="q_ed", height=(len(quick) + 2) * 35 + 3,
                        column_config={"label": st.column_config.TextColumn("Button", required=True),
                                       "amount": st.column_config.NumberColumn("Amount ₹", step=10, format="%d"),
                                       "cat": st.column_config.SelectboxColumn("Head", options=list(LAB), required=True)})
    if st.button("Save quick-add buttons", type="primary"):
        ui.set_setting(run, "quick", [{"label": r.label, "amount": int(r.amount or 0), "cat": r.cat}
                                      for r in qe.dropna(subset=["label", "cat"]).itertuples()])
        st.toast("Buttons saved"); st.rerun()


# ---------------- full backup ----------------
def build_full_backup(run, df, cats, mlabel):
    import assets_page as ap
    LAB = dict(zip(cats.key, cats.label))
    ck = set(cats.loc[cats.counted, "key"])
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        if not df.empty:
            x = df[["d", "amount", "cat", "note", "fixed"]].copy()
            x["d"] = x.d.dt.date
            x.insert(3, "head", x.cat.map(lambda k: LAB.get(k, k)))
            x.columns = ["Date", "Amount", "Head code", "Head", "What for", "Fixed monthly"]
            x.to_excel(xw, sheet_name="Expenses (all)", index=False)
            piv = df.pivot_table(index="cat", columns="month", values="amount", aggfunc="sum", fill_value=0)
            piv = piv.reindex([k for k in cats.key if k in piv.index])
            piv.index = [LAB.get(k, k) for k in piv.index]
            piv.loc["Total spent (counted heads)"] = df[df.cat.isin(ck)].groupby("month").amount.sum()
            piv.columns = [mlabel(c) for c in piv.columns]
            piv.to_excel(xw, sheet_name="Expenses by month")
        cats.to_excel(xw, sheet_name="Heads", index=False)
        data = ap.load(run)
        if data:
            ms = sorted(data)
            pd.DataFrame([{"Month": mlabel(m), "As on": data[m]["asOn"], **{k: ap.totals(data[m]["items"])[k] for k in ("assets", "loans", "net")}}
                          for m in ms]).to_excel(xw, sheet_name="Net worth by month", index=False)
            for m in ms[::-1]:
                pd.DataFrame([{"Category": ap.CAT.get(i["cat"], (i["cat"],))[0], **{k: v for k, v in i.items() if k != "cat"}}
                              for i in data[m]["items"]]).to_excel(xw, sheet_name=f"Assets {ui.mshort(m)}"[:31], index=False)
        try:
            rows = run("SELECT key, data FROM app_settings", fetch=True)
        except Exception:
            rows = []
        try:
            g = run("SELECT data FROM goal_config WHERE id = 1", fetch=True)
            if g:
                cfg = json.loads(g[0][0])
                pd.DataFrame([{k: v for k, v in gg.items() if k != "sources"} for gg in cfg["goals"]]).to_excel(xw, sheet_name="Goals", index=False)
                pd.DataFrame([{"goal": gg["name"], **s} for gg in cfg["goals"] for s in gg["sources"]]).to_excel(xw, sheet_name="Goal sources", index=False)
        except Exception:
            pass
        for k, v in rows:
            v = json.loads(v)
            if k == "budgets":
                pd.DataFrame([{"Head": LAB.get(h, h), "Budget": b} for h, b in v["heads"].items()] +
                             [{"Head": "Living spend cap", "Budget": v.get("living_cap")}]).to_excel(xw, sheet_name="Budgets", index=False)
            elif k == "planner":
                pd.DataFrame([{"Goal": f"{g['letter']} · {g['name']}", "Investment": r["name"], **{x: y for x, y in r.items() if x != "name"}}
                              for g in v["goals"] for r in g["inv"]]).to_excel(xw, sheet_name="Planner investments", index=False)
                pd.DataFrame([{x: y for x, y in g.items() if x != "inv"} for g in v["goals"]]).to_excel(xw, sheet_name="Planner goals", index=False)
            elif isinstance(v, list) and v:
                pd.DataFrame(v).to_excel(xw, sheet_name=k.capitalize()[:31], index=False)
    return buf.getvalue()
