"""Shared look-and-feel: colours, CSS, charts (Altair), small settings store and helpers."""
import json

import altair as alt
import pandas as pd
import streamlit as st

TEAL, TEAL_D = "#0F766E", "#115E59"
GAIN, LOSS, WARN = "#15803D", "#B91C1C", "#D97706"
PALETTE = ["#0F766E", "#2563EB", "#D97706", "#7C3AED", "#DB2777", "#0891B2", "#65A30D",
           "#EA580C", "#4F46E5", "#059669", "#9333EA", "#CA8A04", "#64748B", "#DC2626"]

HEAD_ICON = {"edu": "🎓", "emi": "🏦", "instax": "🛡️", "home": "🏠", "help": "🧹", "wife": "👩", "med": "💊",
             "asset": "📦", "travel": "🚆", "office": "🏢", "fest": "🎁", "food": "🍛", "shop": "🛍️",
             "subs": "📱", "other": "•", "card": "💳", "lent": "🤝"}

CSS = """<style>
:root{--card-b:rgba(128,128,128,.22);--muted:rgba(128,128,128,.95)}
.block-container{padding-top:1.6rem;max-width:1250px}
h1{font-size:1.9rem!important;letter-spacing:-.01em}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:4px 0 14px}
.kpi{border:1px solid var(--card-b);border-radius:14px;padding:12px 14px;background:rgba(15,118,110,.035)}
.kpi .l{font-size:.7rem;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);font-weight:600}
.kpi .v{font-size:1.35rem;font-weight:650;font-variant-numeric:tabular-nums;margin-top:2px}
.kpi .s{font-size:.8rem;color:var(--muted)}
.kpi .s .up{color:#B91C1C}.kpi .s .dn{color:#15803D}
.kpi.good{border-left:4px solid #15803D}.kpi.warn{border-left:4px solid #D97706}.kpi.bad{border-left:4px solid #B91C1C}
.kx{display:none}
label.kpi{cursor:pointer;display:block;margin:0;transition:border-color .15s}
label.kpi:hover{border-color:rgba(15,118,110,.6)}
label.kpi .l::after{content:" ▾";opacity:.6}
.kpanel{display:none;border:1px solid var(--card-b);border-radius:12px;padding:10px 14px;margin:-4px 0 12px}
.kpanel .kh{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;font-weight:600;margin-bottom:6px}
.kpanel .kh small{font-weight:400;opacity:.7}
.kpanel table{width:100%;border-collapse:collapse;font-size:.88rem}
.kpanel td{padding:5px 6px;border-top:1px solid var(--card-b);vertical-align:top}
.kpanel td.a{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.kpanel td.d{white-space:nowrap;opacity:.75}
.kpanel td.h{opacity:.7;font-size:.8rem}
.dayhead{display:flex;justify-content:space-between;font-weight:600;font-size:.85rem;opacity:.85;border-bottom:1px solid var(--card-b);margin-top:12px}
.bud{display:flex;flex-direction:column;gap:9px;font-size:.9rem;margin:4px 0 12px}
.bud .br{display:grid;grid-template-columns:minmax(190px,1.5fr) 2.4fr auto;grid-template-areas:"l b a";gap:4px 12px;align-items:center}
.bud .br>div:first-child{grid-area:l}.bud .bar{grid-area:b}.bud .amt{grid-area:a}
.bud .bar{height:9px;border-radius:6px;background:rgba(128,128,128,.18);overflow:hidden}
.bud .bar i{display:block;height:100%;border-radius:6px}
.bud .amt{font-variant-numeric:tabular-nums;white-space:nowrap;text-align:right;color:var(--muted)}
.rings{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:10px;margin:6px 0 14px}
.ring{text-align:center;border:1px solid var(--card-b);border-radius:14px;padding:10px 6px}
.ring .c{width:84px;height:84px;border-radius:50%;margin:0 auto 6px;display:grid;place-items:center}
.ring .c span{width:64px;height:64px;border-radius:50%;display:grid;place-items:center;font-weight:650;font-size:1rem;background:var(--ringbg,#fff)}
.ring .n{font-size:.78rem;line-height:1.2}
.ring .g{font-size:.72rem;color:var(--muted)}
.pay{display:flex;justify-content:space-between;gap:10px;border-bottom:1px solid var(--card-b);padding:7px 2px;font-size:.92rem}
.pay .w{color:var(--muted);font-size:.8rem}
.pay .a{font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap}
.pay.soon .a{color:#B91C1C}
.sec{font-weight:650;font-size:1.02rem;margin:14px 0 4px}
div[data-testid="stPills"] button{border-radius:999px}
@media (prefers-color-scheme: dark){.ring .c span{--ringbg:#0e1117}}
@media (max-width: 640px){
  .block-container{padding:1rem .7rem 3rem}
  h1{font-size:1.35rem!important}
  .kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  .kpi{padding:9px 10px}.kpi .v{font-size:1.1rem}
  div[data-testid="stButtonGroup"] button{min-height:38px;padding:0 10px}
  .stButton button,.stFormSubmitButton button,.stDownloadButton button{min-height:46px}
  .bud .br{grid-template-columns:1fr auto;grid-template-areas:"l a" "b b"}
  .rings{grid-template-columns:repeat(2,1fr)}
}
</style>"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


# ---------------- settings store ----------------
def settings_init(run):
    run("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, data TEXT NOT NULL)")


def get_setting(run, key, default):
    r = run("SELECT data FROM app_settings WHERE key = %s", (key,), fetch=True)
    if r:
        return json.loads(r[0][0])
    set_setting(run, key, default)
    return json.loads(json.dumps(default))


def set_setting(run, key, val):
    data = json.dumps(val, ensure_ascii=False, default=str)
    if run("SELECT 1 FROM app_settings WHERE key = %s", (key,), fetch=True):
        run("UPDATE app_settings SET data = %s WHERE key = %s", (data, key))
    else:
        run("INSERT INTO app_settings (key, data) VALUES (%s, %s)", (key, data))


# ---------------- formatting ----------------
def short(n):
    a = abs(n); s = "−" if n < 0 else ""
    if a >= 1e7: return f"{s}₹{a / 1e7:.2f} Cr"
    if a >= 1e5: return f"{s}₹{a / 1e5:.2f} L"
    if a >= 1e3: return f"{s}₹{a / 1e3:.1f}k"
    return f"{s}₹{a:,.0f}"


def mshort(m):
    """'2026-12' -> "Dec ’26"."""
    import calendar
    return f"{calendar.month_abbr[int(m[5:7])]} ’{m[2:4]}"


def kpi_cards(items):
    """items: (label, value, sub, state) with state in '', 'good', 'warn', 'bad'."""
    html = "".join(f'<div class="kpi {s4}"><div class="l">{l}</div><div class="v">{v}</div><div class="s">{s}</div></div>'
                   for l, v, s, s4 in items)
    st.markdown(f'<div class="kpi-grid">{html}</div>', unsafe_allow_html=True)


def budget_bars(rows):
    """rows: (label, spent, budget). Coloured bars: green < 80%, amber 80–100%, red over."""
    out = []
    for label, spent, bud in rows:
        p = spent / bud if bud else 0
        col = GAIN if p < .8 else WARN if p <= 1 else LOSS
        out.append(f'<div class="br"><div>{label}</div><div class="bar"><i style="width:{min(p, 1) * 100:.0f}%;background:{col}"></i></div>'
                   f'<div class="amt">{short(spent)} / {short(bud)} · <b style="color:{col}">{p * 100:.0f}%</b></div></div>')
    st.markdown(f'<div class="bud">{"".join(out)}</div>', unsafe_allow_html=True)


def goal_rings(items):
    """items: (name, pct 0-100+, sub)."""
    out = []
    for name, pct, sub in items:
        p = max(0, min(pct, 100))
        col = GAIN if pct >= 100 else WARN if pct >= 75 else LOSS
        out.append(f'<div class="ring"><div class="c" style="background:conic-gradient({col} {p * 3.6:.0f}deg,rgba(128,128,128,.18) 0)">'
                   f'<span>{pct:.0f}%</span></div><div class="n">{name}</div><div class="g">{sub}</div></div>')
    st.markdown(f'<div class="rings">{"".join(out)}</div>', unsafe_allow_html=True)


# ---------------- charts ----------------
LEGEND_COLS = 3

LAKH = ("abs(datum.value)>=10000000 ? format(datum.value/10000000,'.1f')+' Cr' : "
        "abs(datum.value)>=100000 ? format(datum.value/100000,'.1~f')+' L' : "
        "abs(datum.value)>=1000 ? format(datum.value/1000,'.0f')+'k' : format(datum.value,'d')")


def _ax(fmt="~s"):
    return alt.Axis(labelExpr=LAKH) if fmt == "~s" else alt.Axis(format=fmt)

def _cfg(ch, height, cols=None):
    return (ch.properties(height=height)
            .configure_view(strokeWidth=0)
            .configure_axis(labelFontSize=11, titleFontSize=11, grid=True, gridOpacity=.25, domain=False)
            .configure_legend(labelFontSize=11, titleFontSize=11, orient="bottom", columns=cols or LEGEND_COLS, labelLimit=170))


def donut(df, label, value, height=260, title=None):
    d = df[[label, value]].copy()
    d = d[d[value] > 0].sort_values(value, ascending=False)
    tot = d[value].sum()
    d["share"] = (d[value] / tot * 100).round(1) if tot else 0
    d["amt"] = d[value].map(short)
    base = alt.Chart(d).encode(
        theta=alt.Theta(f"{value}:Q", stack=True),
        color=alt.Color(f"{label}:N", sort=list(d[label]), scale=alt.Scale(range=PALETTE), legend=alt.Legend(title=None)),
        order=alt.Order(f"{value}:Q", sort="descending"),
        tooltip=[alt.Tooltip(f"{label}:N", title=""), alt.Tooltip("amt:N", title="Amount"),
                 alt.Tooltip("share:Q", title="Share %")])
    arc = base.mark_arc(innerRadius=62, outerRadius=105, cornerRadius=3, padAngle=.012)
    centre = alt.Chart(pd.DataFrame({"t": [short(tot)]})).mark_text(fontSize=18, fontWeight="bold", color=TEAL).encode(text="t:N")
    st.altair_chart(_cfg(alt.layer(arc, centre), height), width="stretch")


def stacked_months(df, month_col, cat_col, value_col, height=320, sort_cats=None):
    """df long: month 'YYYY-MM', category, value. Months in order, labelled Dec ’26."""
    d = df.copy()
    d["Month"] = d[month_col].map(mshort)
    order = [mshort(m) for m in sorted(d[month_col].unique())]
    d["amt"] = d[value_col].map(short)
    ch = alt.Chart(d).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
        x=alt.X("Month:N", sort=order, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(f"{value_col}:Q", title=None, axis=_ax()),
        color=alt.Color(f"{cat_col}:N", sort=sort_cats, scale=alt.Scale(range=PALETTE), legend=alt.Legend(title=None)),
        tooltip=["Month:N", alt.Tooltip(f"{cat_col}:N", title="Head"), alt.Tooltip("amt:N", title="Amount")])
    st.altair_chart(_cfg(ch, height), width="stretch")


def assets_loans_chart(h, height=340):
    """h columns: month, assets, loans, net. Bars up for assets, down for loans, line for net worth."""
    d = h.copy()
    d["Month"] = d["month"].map(mshort)
    order = list(d["Month"])
    bars = pd.concat([d.assign(kind="Assets", v=d["assets"]), d.assign(kind="Loans", v=-d["loans"])])
    bars["amt"] = bars["v"].abs().map(short)
    b = alt.Chart(bars).mark_bar(size=22, cornerRadius=2).encode(
        x=alt.X("Month:N", sort=order, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("v:Q", title=None, axis=_ax()),
        color=alt.Color("kind:N", scale=alt.Scale(domain=["Assets", "Loans", "Net worth"], range=["#99D5CF", "#F3B4B4", TEAL]),
                        legend=alt.Legend(title=None)),
        tooltip=["Month:N", alt.Tooltip("kind:N", title=""), alt.Tooltip("amt:N", title="Amount")])
    d["kind"] = "Net worth"; d["amt"] = d["net"].map(short)
    ln = alt.Chart(d).mark_line(point=alt.OverlayMarkDef(size=60, filled=True), strokeWidth=3).encode(
        x=alt.X("Month:N", sort=order), y="net:Q", color=alt.Color("kind:N"),
        tooltip=["Month:N", alt.Tooltip("amt:N", title="Net worth")])
    st.altair_chart(_cfg(alt.layer(b, ln), height), width="stretch")


def line_months(df, month_col, value_col, series_col=None, height=260, fmt="~s", y_title=None, color=TEAL):
    d = df.copy()
    d["Month"] = d[month_col].map(mshort)
    order = [mshort(m) for m in sorted(d[month_col].unique())]
    enc = dict(x=alt.X("Month:N", sort=order, title=None, axis=alt.Axis(labelAngle=0)),
               y=alt.Y(f"{value_col}:Q", title=y_title, axis=_ax(fmt), scale=alt.Scale(zero=False)),
               tooltip=["Month:N"] + ([f"{series_col}:N"] if series_col else []) + [alt.Tooltip(f"{value_col}:Q", format=",.0f")])
    if series_col:
        enc["color"] = alt.Color(f"{series_col}:N", scale=alt.Scale(range=PALETTE), legend=alt.Legend(title=None))
        mark = alt.Chart(d).mark_line(point=True, strokeWidth=2.5)
    else:
        mark = alt.Chart(d).mark_area(line={"color": color, "strokeWidth": 3}, color=alt.Gradient(
            gradient="linear", stops=[alt.GradientStop(color="rgba(15,118,110,0.28)", offset=0),
                                      alt.GradientStop(color="rgba(15,118,110,0.02)", offset=1)], x1=1, x2=1, y1=0, y2=1),
            point=alt.OverlayMarkDef(color=color, size=50, filled=True))
    st.altair_chart(_cfg(mark.encode(**enc), height), width="stretch")


def gain_bars(df, label_col, value_col, height=280, order=None):
    d = df.copy()
    d["sign"] = d[value_col].map(lambda v: "Gain" if v >= 0 else "Loss")
    d["amt"] = d[value_col].map(lambda v: ("+" if v >= 0 else "") + short(v))
    ch = alt.Chart(d).mark_bar(cornerRadius=2).encode(
        x=alt.X(f"{label_col}:N", sort=order or list(d[label_col]), title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(f"{value_col}:Q", title=None, axis=_ax()),
        color=alt.Color("sign:N", scale=alt.Scale(domain=["Gain", "Loss"], range=[GAIN, LOSS]), legend=None),
        tooltip=[f"{label_col}:N", alt.Tooltip("amt:N", title="Gain / loss")])
    st.altair_chart(_cfg(ch, height), width="stretch")
