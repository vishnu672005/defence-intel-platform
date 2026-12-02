import os, requests
import pandas as pd
import plotly.express as px
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000")
st.set_page_config(page_title="Defence Intelligence Platform", layout="wide")


@st.cache_data(ttl=300)
def fetch(path, **params):
    r = requests.get(API + path, params=params, timeout=120)
    r.raise_for_status()
    return r.json()


def frame(path, **params):
    return pd.DataFrame(fetch(path, **params))


st.title("Defence Intelligence & Strategic Analytics")
st.caption("Sources: SIPRI Arms Transfers Database, SIPRI military expenditure (via World Bank), GDELT. "
           "TIV is SIPRI's trend-indicator value, not a dollar price.")

latest = frame("/expenditure/latest")
names = dict(zip(latest.country_code, latest.country))

with st.sidebar:
    st.header("Filters")
    picked = st.multiselect("Countries", options=list(names), default=["IND", "CHN", "PAK"],
                            format_func=lambda c: names[c])
    years = st.slider("Years", 1990, 2025, (2000, 2025))
    metric = st.radio("Expenditure metric", ["USD (billions)", "% of GDP"])

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["Expenditure", "Arms imports", "Procurement", "Events map", "Report"])

with tab1:
    ind = latest[latest.country_code == "IND"].iloc[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("India spend " + str(int(ind.year)), "$" + format(ind.milex_usd / 1e9, ".1f") + "B")
    c2.metric("Rank (of 13)", int(ind.rank_in_year))
    c3.metric("Share of group", format(ind.share_of_group_pct, ".1f") + "%")
    c4.metric("5-year CAGR", format(ind.milex_cagr_5y_pct, ".1f") + "%")

    if picked:
        df = frame("/expenditure/compare", countries=",".join(picked), start=years[0], end=years[1])
        if metric.startswith("USD"):
            df["value"] = df.milex_usd / 1e9
        else:
            df["value"] = df.milex_pct_gdp
        fig = px.line(df, x="year", y="value", color="country", markers=True,
                      labels={"value": metric, "year": "Year", "country": ""})
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Pick at least one country in the sidebar.")

    bar = latest.sort_values("milex_usd")
    bar["usd_b"] = bar.milex_usd / 1e9
    fig2 = px.bar(bar, x="usd_b", y="country", orientation="h",
                  labels={"usd_b": "USD billions", "country": ""},
                  title="All tracked countries, " + str(int(ind.year)))
    st.plotly_chart(fig2, use_container_width=True)

with tab2:
    imp = frame("/arms/imports/yearly")
    st.plotly_chart(px.bar(imp, x="year", y="india_tiv",
                           labels={"india_tiv": "TIV (millions)", "year": "Year"},
                           title="India: arms imports (SIPRI TIV)"), use_container_width=True)
    st.plotly_chart(px.line(imp, x="year", y="india_share_pct", markers=True,
                            labels={"india_share_pct": "% of world imports", "year": "Year"},
                            title="India's share of world arms imports"), use_container_width=True)

    sup = frame("/arms/suppliers")
    top = sup.groupby("supplier_group").tiv_millions.sum().nlargest(6).index
    sup["supplier"] = sup.supplier_group.where(sup.supplier_group.isin(top), "Other")
    sup = sup.groupby(["decade", "supplier"], as_index=False).tiv_millions.sum()
    sup["share_pct"] = 100 * sup.tiv_millions / sup.groupby("decade").tiv_millions.transform("sum")
    sup["decade"] = sup.decade.astype(int).astype(str) + "s"
    st.plotly_chart(px.bar(sup, x="decade", y="share_pct", color="supplier",
                           labels={"share_pct": "% of India's arms imports", "decade": "Decade", "supplier": ""},
                           title="Who supplies India's arms (Soviet Union and Russia combined)"),
                    use_container_width=True)
    st.caption("Supplier splits come from the SIPRI Trade Register. Each deal's TIV is spread evenly across "
               "its delivery years, so yearly register-based figures are approximate; decade totals are reliable.")

with tab3:
    n = st.slider("Weapon types to show", 5, 20, 10)
    w = frame("/arms/weapons", top=n).sort_values("tiv_millions")
    st.plotly_chart(px.bar(w, x="tiv_millions", y="weapon_type", orientation="h",
                           labels={"tiv_millions": "TIV (millions), 1990-2025", "weapon_type": ""},
                           title="Largest categories of delivered weapons"), use_container_width=True)
    o = frame("/arms/orders/yearly")
    o = o[o.order_year >= 1990]
    st.plotly_chart(px.bar(o, x="order_year", y="ordered_tiv",
                           labels={"ordered_tiv": "TIV of orders (millions)", "order_year": "Year of order"},
                           title="Procurement orders by year of order"), use_container_width=True)

with tab4:
    armed = st.toggle("Armed incidents only", value=True)
    ev = frame("/events", armed_only=str(armed).lower(), limit=500)
    if ev.empty:
        st.info("No events for this filter.")
    else:
        ev["num_mentions"] = ev.num_mentions.fillna(1)
        kw = dict(lat="lat", lon="lon", color="event_type", size="num_mentions", size_max=18,
                  hover_name="location",
                  hover_data={"date": True, "actor1_name": True, "actor2_name": True,
                              "num_mentions": True, "lat": False, "lon": False},
                  zoom=3, height=550)
        try:
            fig = px.scatter_map(ev, map_style="open-street-map", **kw)
        except AttributeError:
            fig = px.scatter_mapbox(ev, mapbox_style="open-street-map", **kw)
        fig.update_layout(margin=dict(l=0, r=0, t=0, b=0))
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(ev[["date", "event_type", "actor1_name", "actor2_name", "location",
                         "num_mentions", "source_url"]],
                     column_config={"source_url": st.column_config.LinkColumn("Source")},
                     hide_index=True)
    st.warning("Reported events from GDELT, coded automatically from news articles. Events may be "
               "misclassified or mislocated. Always check the source link.")

with tab5:
    rep = fetch("/report/india")
    st.subheader("India defence summary (data to " + str(rep["as_of_year"]) + ")")
    for line in rep["summary"]:
        st.text("- " + line.replace("$", "USD "))
    st.download_button("Download summary (.txt)", chr(10).join(rep["summary"]),
                       file_name="india_defence_summary.txt")
