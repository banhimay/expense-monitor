"""📈 MF Today — mutual fund holdings valued every day at AMFI's latest NAV.

Units come from your CAS (CAMS + KFintech Consolidated Account Summary): upload the PDF here and the
folios, ISINs, units and cost are read from it. Each time the page opens, AMFI's NAVAll.txt (published
every evening) is fetched, each holding is matched by ISIN, and value = units × latest NAV.
One snapshot per NAV date is saved so a daily history builds up. Nothing here changes the Assets tab.

Tables: mf_holdings (folio, isin, scheme, units, cost, cas_nav, cas_nav_date, registrar, source, updated)
        mf_nav (isin, d, nav)              — every NAV seen, for day-on-day change
        mf_daily (d, value, cost, funds)   — portfolio value per NAV date
"""
import io
import os
import re
import urllib.request
from datetime import date, datetime

import pandas as pd
import streamlit as st

import ui

AMFI_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
CAS_PAT = re.compile(r"(\d[\d/]*/\d+)\s+([\d,]+\.\d{2})(.*?)\n([\d,]+\.\d+)\s+(\d{2}-[A-Za-z]{3}-\d{4})\s+([\d,]+\.\d+)\s+"
                     r"(CAMS|KFINTECH)\s*(IN[A-Z0-9]{10})\s+([\d,]+\.\d+)", re.S)


def _n(s):
    return float(str(s).replace(",", ""))


def init(run):
    run("CREATE TABLE IF NOT EXISTS mf_holdings (folio TEXT NOT NULL, isin TEXT NOT NULL, scheme TEXT, units DOUBLE PRECISION, cost DOUBLE PRECISION, "
        "cas_nav DOUBLE PRECISION, cas_nav_date TEXT, registrar TEXT, source TEXT, updated TEXT, PRIMARY KEY (folio, isin))")
    run("CREATE TABLE IF NOT EXISTS mf_nav (isin TEXT NOT NULL, d TEXT NOT NULL, nav DOUBLE PRECISION, PRIMARY KEY (isin, d))")
    run("CREATE TABLE IF NOT EXISTS mf_daily (d TEXT PRIMARY KEY, value DOUBLE PRECISION, cost DOUBLE PRECISION, funds INTEGER)")


def parse_cas(data: bytes, password: str = ""):
    import pypdf
    r = pypdf.PdfReader(io.BytesIO(data))
    if r.is_encrypted:
        r.decrypt(password or "")
    txt = "\n".join(p.extract_text() or "" for p in r.pages)
    m = re.search(r"As on (\d{2}-[A-Za-z]{3}-\d{4})", txt)
    asof = datetime.strptime(m.group(1), "%d-%b-%Y").date().isoformat() if m else date.today().isoformat()
    rows = []
    for x in CAS_PAT.finditer(txt):
        name = re.sub(r"\s+", " ", x.group(3)).strip()
        name = re.sub(r"^\S+\s+-\s+", "", name)                       # drop the scheme code, e.g. "P3131 - "
        name = re.sub(r"\s*\((Non[- ]Demat)\)\s*", " ", name, flags=re.I).strip()
        rows.append({"folio": x.group(1), "isin": x.group(8), "scheme": name, "units": _n(x.group(4)),
                     "cost": _n(x.group(9)), "cas_nav": _n(x.group(6)),
                     "cas_nav_date": datetime.strptime(x.group(5), "%d-%b-%Y").date().isoformat(),
                     "registrar": x.group(7)})
    return asof, rows


@st.cache_data(ttl=3 * 3600, show_spinner="Fetching today's NAVs from AMFI…")
def fetch_navs():
    """{isin: (nav, 'YYYY-MM-DD', scheme name)} from AMFI's daily file. MF_NAV_FILE env var = local test file."""
    try:
        if os.environ.get("MF_NAV_FILE"):
            text = open(os.environ["MF_NAV_FILE"], encoding="utf-8", errors="ignore").read()
        else:
            req = urllib.request.Request(AMFI_URL, headers={"User-Agent": "Mozilla/5.0"})
            text = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
    except Exception as e:
        return {"_error": str(e)}
    out = {}
    for line in text.splitlines():
        p = line.split(";")
        if len(p) < 6 or not p[0].strip().isdigit():
            continue
        try:
            nav = float(p[4]); d = datetime.strptime(p[5].strip(), "%d-%b-%Y").date().isoformat()
        except ValueError:
            continue
        for isin in (p[1].strip(), p[2].strip()):
            if isin.startswith("IN"):
                out[isin] = (nav, d, p[3].strip())
    return out


def load_holdings(run):
    r = run("SELECT folio, isin, scheme, units, cost, cas_nav, cas_nav_date, registrar, source, updated FROM mf_holdings", fetch=True)
    return pd.DataFrame(r, columns=["folio", "isin", "scheme", "units", "cost", "cas_nav", "cas_nav_date", "registrar", "source", "updated"])


def save_holdings(run, rows, source):
    now = datetime.now().isoformat(timespec="seconds")
    for h in rows:
        run("DELETE FROM mf_holdings WHERE folio = %s AND isin = %s", (h["folio"], h["isin"]))
        run("INSERT INTO mf_holdings (folio, isin, scheme, units, cost, cas_nav, cas_nav_date, registrar, source, updated) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (h["folio"], h["isin"], h["scheme"], float(h["units"]), float(h["cost"]), float(h.get("cas_nav") or 0),
             h.get("cas_nav_date") or "", h.get("registrar") or "", source, now))


def record(run, hold, navs):
    """Save today's NAVs and the portfolio total for the latest NAV date (once per date)."""
    dates = set()
    for h in hold.itertuples():
        if h.isin in navs:
            nav, d, _ = navs[h.isin]
            dates.add(d)
            run("DELETE FROM mf_nav WHERE isin = %s AND d = %s", (h.isin, d))
            run("INSERT INTO mf_nav (isin, d, nav) VALUES (%s, %s, %s)", (h.isin, d, nav))
    if not dates:
        return
    d = max(dates)
    val = sum(h.units * (navs[h.isin][0] if h.isin in navs else h.cas_nav) for h in hold.itertuples())
    run("DELETE FROM mf_daily WHERE d = %s", (d,))
    run("INSERT INTO mf_daily (d, value, cost, funds) VALUES (%s, %s, %s, %s)", (d, val, float(hold.cost.sum()), len(hold)))


def prev_nav(run, isin, before):
    r = run("SELECT nav, d FROM mf_nav WHERE isin = %s AND d < %s ORDER BY d DESC LIMIT 1", (isin, before), fetch=True)
    return (r[0][0], r[0][1]) if r else (None, None)


def render(run, inr, kpis, IS_MOBILE):
    init(run)
    hold = load_holdings(run)
    r0 = lambda v: inr(v)[1:] if v >= 0 else "−" + inr(-v)[1:]

    if hold.empty:
        st.info("No holdings yet. Upload your CAS (Consolidated Account Summary from CAMS/KFintech) below.")
    else:
        navs = fetch_navs()
        err = navs.get("_error") if isinstance(navs, dict) else None
        if err:
            st.warning("Couldn't reach AMFI just now, so the NAVs from your CAS are shown. Try again in a while.")
            navs = {}
        else:
            record(run, hold, navs)

        rows = []
        for h in hold.itertuples():
            if h.isin in navs:
                nav, d, _ = navs[h.isin]; live = True
            else:
                nav, d, live = h.cas_nav, h.cas_nav_date, False
            val = h.units * nav
            pn, pd_ = prev_nav(run, h.isin, d) if live else (None, None)
            if pn is None and h.cas_nav_date and h.cas_nav_date < d:
                pn, pd_ = h.cas_nav, h.cas_nav_date
            day = h.units * (nav - pn) if pn else None
            rows.append({"Fund": h.scheme, "Folio": h.folio, "Units": h.units, "NAV": nav, "NAV date": d, "live": live,
                         "Invested": h.cost, "Value": val, "Gain": val - h.cost,
                         "Gain %": (val - h.cost) / h.cost * 100 if h.cost else None,
                         "Day change": day, "Day %": (nav - pn) / pn * 100 if pn else None, "since": pd_})
        df = pd.DataFrame(rows).sort_values("Value", ascending=False)
        tv, tc = df.Value.sum(), df.Invested.sum()
        dc = df["Day change"].dropna().sum()
        prev_val = tv - dc
        nav_d = max(df["NAV date"])
        n_live = int(df.live.sum())

        src = hold.source.dropna().max() or ""
        st.caption(f"Units from your CAS{(' of ' + datetime.fromisoformat(src[4:]).strftime('%d %b %Y')) if src.startswith('CAS ') else ''} · "
                   f"NAV from AMFI, latest {datetime.fromisoformat(nav_d):%d %b %Y} · {n_live} of {len(df)} funds priced live. "
                   "Your 💰 Assets tab is not changed by this page.")
        kpis_cards = [("Value today", ui.short(tv), f"{len(df)} funds", ""),
                      ("Invested", ui.short(tc), "cost from CAS", ""),
                      ("Gain", ui.short(tv - tc), f"{(tv - tc) / tc * 100:.1f}% on cost" if tc else "", "good" if tv >= tc else "bad"),
                      ("Change since last NAV", ("+" if dc >= 0 else "") + ui.short(dc) if df["Day change"].notna().any() else "–",
                       f"{dc / prev_val * 100:+.2f}%" if df["Day change"].notna().any() and prev_val else "builds up from tomorrow",
                       "good" if dc >= 0 else "bad")]
        ui.kpi_cards(kpis_cards)

        show = pd.DataFrame({
            "Fund": df.Fund + df.live.map(lambda x: "" if x else " ⏸"),
            "Units": df.Units.map(lambda v: f"{v:,.3f}"),
            "NAV ₹": df.NAV.map(lambda v: f"{v:,.4f}".rstrip("0").rstrip(".")),
            "NAV date": df["NAV date"].map(lambda s: f"{datetime.fromisoformat(s):%d %b}"),
            "Invested ₹": df.Invested.map(r0), "Value ₹": df.Value.map(r0),
            "Gain ₹": df.Gain.map(r0), "Gain %": df["Gain %"].map(lambda v: f"{v:+.1f}%" if v is not None else "–"),
            "Day ₹": df["Day change"].map(lambda v: ("+" if v >= 0 else "") + r0(v) if v is not None and not pd.isna(v) else "–"),
            "Day %": df["Day %"].map(lambda v: f"{v:+.2f}%" if v is not None and not pd.isna(v) else "–"),
            "Folio": df.Folio})
        tot = pd.DataFrame([{"Fund": "Total", "Units": "", "NAV ₹": "", "NAV date": "", "Invested ₹": r0(tc), "Value ₹": r0(tv),
                             "Gain ₹": r0(tv - tc), "Gain %": f"{(tv - tc) / tc * 100:+.1f}%" if tc else "–",
                             "Day ₹": (("+" if dc >= 0 else "") + r0(dc)) if df["Day change"].notna().any() else "–",
                             "Day %": f"{dc / prev_val * 100:+.2f}%" if df["Day change"].notna().any() and prev_val else "–", "Folio": ""}])
        st.dataframe(pd.concat([tot, show], ignore_index=True).style.apply(
            lambda r: ["font-weight:700"] * len(r) if r["Fund"] == "Total" else [""] * len(r), axis=1),
            hide_index=True, width="stretch", height=(len(show) + 2) * 35 + 3)
        if (~df.live).any():
            st.caption("⏸ = not found in AMFI's list today, so the NAV from your CAS is used.")

        c1, c2 = (st.container(), st.container()) if IS_MOBILE else st.columns([1, 1.2])
        with c1:
            st.markdown('<div class="sec">Where the money sits</div>', unsafe_allow_html=True)
            ui.donut(pd.DataFrame({"Fund": df.Fund.str.replace(r" - .*| Fund.*", "", regex=True), "Value": df.Value}), "Fund", "Value", height=300)
        with c2:
            st.markdown('<div class="sec">Value day by day</div>', unsafe_allow_html=True)
            h = pd.DataFrame(run("SELECT d, value, cost FROM mf_daily ORDER BY d", fetch=True), columns=["d", "value", "cost"])
            if len(h) < 2:
                st.caption("The daily chart starts filling in from the next NAV day — one point is saved each day the page is opened.")
            if not h.empty:
                import altair as alt
                h["Date"] = pd.to_datetime(h.d)
                long = pd.concat([h.assign(kind="Value", v=h.value), h.assign(kind="Invested", v=h.cost)])
                long["amt"] = long.v.map(ui.short)
                ch = alt.Chart(long).mark_line(point=True, strokeWidth=2.5).encode(
                    x=alt.X("Date:T", title=None, axis=alt.Axis(format="%d %b")),
                    y=alt.Y("v:Q", title=None, scale=alt.Scale(zero=False), axis=alt.Axis(labelExpr=ui.LAKH)),
                    color=alt.Color("kind:N", scale=alt.Scale(domain=["Value", "Invested"], range=[ui.TEAL, "#94A3B8"]),
                                    legend=alt.Legend(title=None, orient="bottom")),
                    tooltip=[alt.Tooltip("Date:T", format="%d %b %Y"), "kind:N", alt.Tooltip("amt:N", title="₹")])
                st.altair_chart(ch.properties(height=280), width="stretch")

    st.divider()
    with st.expander("⬆ Upload a CAS to add or update holdings", expanded=hold.empty):
        st.caption("Use the Consolidated Account Summary PDF from CAMS/KFintech (camsonline.com → Statements → CAS). "
                   "Each folio + fund is added or updated; funds from other statements stay as they are.")
        up = st.file_uploader("CAS PDF", type=["pdf"], key="cas_up")
        pw = st.text_input("PDF password (only if the file asks for one)", type="password", key="cas_pw")
        if up is not None:
            try:
                asof, parsed = parse_cas(up.getvalue(), pw)
            except Exception as e:
                parsed, asof = [], None
                st.error(f"Couldn't read this PDF: {e}")
            if parsed:
                p = pd.DataFrame(parsed)
                st.success(f"Found {len(p)} funds, as on {datetime.fromisoformat(asof):%d %b %Y} · value "
                           f"{inr((p.units * p.cas_nav).sum())} · cost {inr(p.cost.sum())}")
                st.dataframe(p[["scheme", "folio", "units", "cost", "cas_nav", "isin"]].rename(columns={
                    "scheme": "Fund", "folio": "Folio", "units": "Units", "cost": "Cost ₹", "cas_nav": "NAV ₹", "isin": "ISIN"}),
                    hide_index=True, width="stretch")
                if st.button("💾 Save these holdings", type="primary", key="cas_save"):
                    save_holdings(run, parsed, f"CAS {asof}")
                    st.toast(f"Saved {len(parsed)} funds"); st.rerun()
            elif asof:
                st.warning("No fund rows found in this PDF. Is it a CAMS/KFintech Consolidated Account Summary?")

    if not hold.empty:
        with st.expander("✏️ Edit holdings (units, cost, delete a fund)"):
            st.caption("Change units after a SIP instalment, fix a figure, or select a row and press 🗑 to remove a fund you've sold.")
            ed = st.data_editor(hold[["scheme", "folio", "isin", "units", "cost"]].rename(columns={
                "scheme": "Fund", "folio": "Folio", "isin": "ISIN", "units": "Units", "cost": "Cost ₹"}),
                hide_index=True, num_rows="dynamic", width="stretch", key="mf_ed", height=(len(hold) + 2) * 35 + 3,
                column_config={"Units": st.column_config.NumberColumn(format="%.3f"),
                               "Cost ₹": st.column_config.NumberColumn(format="%.2f")})
            if st.button("💾 Save changes", key="mf_ed_save"):
                keep = ed.dropna(subset=["Folio", "ISIN"])
                old = {(r.folio, r.isin): r for r in hold.itertuples()}
                run("DELETE FROM mf_holdings")
                save_holdings(run, [{"folio": r.Folio, "isin": r.ISIN, "scheme": r.Fund or r.ISIN, "units": r.Units or 0,
                                     "cost": r._5 or 0,
                                     "cas_nav": getattr(old.get((r.Folio, r.ISIN)), "cas_nav", 0),
                                     "cas_nav_date": getattr(old.get((r.Folio, r.ISIN)), "cas_nav_date", ""),
                                     "registrar": getattr(old.get((r.Folio, r.ISIN)), "registrar", "")}
                                    for r in keep.itertuples()], "edited")
                st.toast("Holdings saved"); st.rerun()
