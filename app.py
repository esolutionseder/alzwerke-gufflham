import io
from datetime import timedelta

import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="Alzwerke – 24h Prognose (Traun & Alz)",
    page_icon="💧",
    layout="wide",
)

st.title("💧 24-Stunden-Prognose: Hochberg (Traun) & Seebruck (Chiemsee / Alz)")
st.caption("Richtwert: 59 m³/s ≈ 31,62 MW | Inkl. Wetter & Vorhersage Traunstein")

# --- EINSTELLUNGEN IN DER SEITENLEISTE ---
st.sidebar.header("⚙️ Prognose-Einstellungen")

# Richtwert: 59 m³/s = 31,62 MW -> 0,535932 MW pro m³/s
default_faktor = 31.62 / 59.0
mw_pro_m3s = st.sidebar.number_input(
    "Leistungsfaktor (MW je m³/s)",
    min_value=0.05,
    max_value=5.0,
    value=round(default_faktor, 6),
    step=0.01,
    format="%.4f",
    help="Standard: 31,62 MW / 59 m³/s ≈ 0,5359 MW pro m³/s",
)

lag_hochberg_h = st.sidebar.slider(
    "Laufzeit Hochberg / Traun (Stunden)",
    min_value=1,
    max_value=16,
    value=7,
    step=1,
)

lag_seebruck_h = st.sidebar.slider(
    "Laufzeit Seebruck / Alz (Stunden)",
    min_value=1,
    max_value=18,
    value=8,
    step=1,
)

summen_faktor = st.sidebar.slider(
    "Faktor auf Summe (Traun + Alz)",
    min_value=0.50,
    max_value=1.50,
    value=1.00,
    step=0.02,
)

# --- HND-PEGEL ABRUFEN ---
PEGEL = {
    "hochberg": {"name": "Hochberg / Traun", "slug": "hochberg-18481006"},
    "seebruck": {"name": "Seebruck / Chiemsee-Alz", "slug": "seebruck-18403002"},
}


@st.cache_data(ttl=600)
def lade_hnd_abfluss(slug: str) -> pd.DataFrame:
    """Lädt Abflusswerte (m³/s) vom HND Bayern."""
    urls = [
        f"https://www.hnd.bayern.de/pegel/inn/{slug}/tabelle?methode=abfluss&",
        f"https://www.hnd.bayern.de/pegel/inn/{slug}/abfluss",
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
    }
    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            resp.raise_for_status()
            tables = pd.read_html(io.StringIO(resp.text), decimal=",", thousands=".")
            for df in tables:
                cols = [str(c).lower() for c in df.columns]
                if any("datum" in c or "zeit" in c for c in cols) and any(
                    "abfluss" in c or "m³/s" in c for c in cols
                ):
                    clean = df.iloc[:, :2].copy()
                    clean.columns = ["Zeit", "Abfluss"]
                    clean["Zeit"] = pd.to_datetime(
                        clean["Zeit"].astype(str).str.strip(),
                        format="%d.%m.%Y %H:%M",
                        errors="coerce",
                    )
                    clean["Abfluss"] = (
                        clean["Abfluss"]
                        .astype(str)
                        .str.replace("\xa0", "", regex=False)
                        .str.replace(" ", "", regex=False)
                        .str.replace(",", ".", regex=False)
                    )
                    clean["Abfluss"] = pd.to_numeric(clean["Abfluss"], errors="coerce")
                    clean = clean.dropna().sort_values("Zeit").reset_index(drop=True)
                    if not clean.empty:
                        return clean
        except Exception:
            continue
    return pd.DataFrame(columns=["Zeit", "Abfluss"])


@st.cache_data(ttl=1800)
def lade_wetter_traunstein() -> pd.DataFrame:
    """Lädt aktuelle Wetterdaten & 48h-Vorhersage für Traunstein (Open-Meteo)."""
    url = (
        "https://api.open-meteo.com/v1/forecast"
        "?latitude=47.8683&longitude=12.6425"
        "&current=temperature_2m,precipitation,rain,snowfall,weather_code,wind_speed_10m"
        "&hourly=temperature_2m,precipitation,rain,snowfall,precipitation_probability"
        "&timezone=Europe%2FBerlin&forecast_days=2"
    )
    try:
        data = requests.get(url, timeout=20).json()
        hourly = data["hourly"]
        df_w = pd.DataFrame(
            {
                "Zeit": pd.to_datetime(hourly["time"]),
                "Temperatur (°C)": hourly["temperature_2m"],
                "Niederschlag (mm)": hourly["precipitation"],
                "Regen (mm)": hourly["rain"],
                "Schnee (cm)": hourly["snowfall"],
                "Regenwahrscheinlichkeit (%)": hourly["precipitation_probability"],
            }
        )
        return df_w
    except Exception:
        return pd.DataFrame()


if st.button("🔄 Jetzt aktualisieren"):
    st.cache_data.clear()

df_hb = lade_hnd_abfluss(PEGEL["hochberg"]["slug"])
df_sb = lade_hnd_abfluss(PEGEL["seebruck"]["slug"])
df_wetter = lade_wetter_traunstein()

# --- AKTUELLE WERTE OBEN ---
letzter_hb = float(df_hb["Abfluss"].iloc[-1]) if not df_hb.empty else None
letzter_sb = float(df_sb["Abfluss"].iloc[-1]) if not df_sb.empty else None

k1, k2, k3 = st.columns(3)
k1.metric(
    "Hochberg / Traun",
    f"{letzter_hb:.1f} m³/s" if letzter_hb is not None else "Keine Daten",
    f"Laufzeit: {lag_hochberg_h} h",
)
k2.metric(
    "Seebruck / Chiemsee-Alz",
    f"{letzter_sb:.1f} m³/s" if letzter_sb is not None else "Keine Daten",
    f"Laufzeit: {lag_seebruck_h} h",
)

if letzter_hb is not None and letzter_sb is not None:
    q_aktuell = (letzter_hb + letzter_sb) * summen_faktor
    p_aktuell = q_aktuell * mw_pro_m3s
    k3.metric(
        "Resultierende Leistung (Basis)",
        f"{p_aktuell:.2f} MW",
        f"Summe: {q_aktuell:.1f} m³/s",
    )
elif letzter_hb is not None or letzter_sb is not None:
    q_teil = ((letzter_hb or 0.0) + (letzter_sb or 0.0)) * summen_faktor
    k3.metric(
        "Resultierende Leistung (Teilwerte)",
        f"{q_teil * mw_pro_m3s:.2f} MW",
        f"Summe: {q_teil:.1f} m³/s",
    )
else:
    k3.metric("Resultierende Leistung", "–")

st.divider()

# --- 24-STUNDEN-PROGNOSE BERECHNEN ---
def zu_stundentakt(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=float)
    return df.set_index("Zeit")["Abfluss"].resample("1h").mean().interpolate(method="time")


s_hb = zu_stundentakt(df_hb)
s_sb = zu_stundentakt(df_sb)

now_h = pd.Timestamp.now(tz="Europe/Berlin").tz_localize(None).floor("h")
stunden_24 = pd.date_range(start=now_h, periods=24, freq="h")

basis_hb = float(s_hb.iloc[-1]) if not s_hb.empty else 0.0
basis_sb = float(s_sb.iloc[-1]) if not s_sb.empty else 0.0

# Optionaler leichter Regen-Einfluss aus Traunstein (ab > 1 °C, ca. 8h verzögert)
regen_zusatz = {}
if not df_wetter.empty:
    w_idx = df_wetter.set_index("Zeit")
    for t in stunden_24:
        fenster = w_idx.loc[t - timedelta(hours=11) : t - timedelta(hours=7)]
        if not fenster.empty:
            regen_plusgrad = fenster[fenster["Temperatur (°C)"] > 1.0]["Regen (mm)"].sum()
            regen_zusatz[t] = float(regen_plusgrad) * 0.8
        else:
            regen_zusatz[t] = 0.0

prognose_zeilen = []
for t in stunden_24:
    t_hb = t - timedelta(hours=lag_hochberg_h)
    t_sb = t - timedelta(hours=lag_seebruck_h)

    q_hb = float(s_hb.get(t_hb, basis_hb))
    q_sb = float(s_sb.get(t_sb, basis_sb))
    extra_regen = regen_zusatz.get(t, 0.0) if t_hb > now_h else 0.0

    q_gesamt = max(0.0, (q_hb + q_sb) * summen_faktor + extra_regen)
    leistung_mw = q_gesamt * mw_pro_m3s
    arbeit_mwh = leistung_mw  # 1 Stunde Dauer -> MW * 1 h = MWh

    prognose_zeilen.append(
        {
            "Zeitpunkt": t,
            "Hochberg Traun (m³/s)": round(q_hb, 1),
            "Seebruck Alz (m³/s)": round(q_sb, 1),
            "Gesamt (m³/s)": round(q_gesamt, 1),
            "Leistung (MW)": round(leistung_mw, 2),
            "Energie / h (MWh)": round(arbeit_mwh, 2),
        }
    )

df_prog = pd.DataFrame(prognose_zeilen)
energie_24h_mwh = df_prog["Energie / h (MWh)"].sum()
mittel_q_24h = df_prog["Gesamt (m³/s)"].mean()
mittel_p_24h = df_prog["Leistung (MW)"].mean()

# --- REITER (TABS) ---
tab_prog, tab_wetter, tab_daten = st.tabs(
    ["📈 24h-Prognose", "🌦️ Wetter & Vorhersage Traunstein", "📋 Tabellen & Pegelhistorie"]
)

with tab_prog:
    m1, m2, m3 = st.columns(3)
    m1.metric("⚡ 24h-Energieprognose", f"{energie_24h_mwh:.1f} MWh")
    m2.metric("💧 Mittlerer Abfluss (24h)", f"{mittel_q_24h:.1f} m³/s")
    m3.metric("🔋 Mittlere Leistung (24h)", f"{mittel_p_24h:.2f} MW")

    st.subheader("Leistungsverlauf (MW)")
    st.line_chart(df_prog.set_index("Zeitpunkt")[["Leistung (MW)"]])

    st.subheader("Abflussverlauf Hochberg & Seebruck (m³/s)")
    st.area_chart(
        df_prog.set_index("Zeitpunkt")[
            ["Hochberg Traun (m³/s)", "Seebruck Alz (m³/s)", "Gesamt (m³/s)"]
        ]
    )

with tab_wetter:
    st.subheader("Wetter & Vorhersage – Traunstein")
    if not df_wetter.empty:
        aktuell_w = df_wetter.iloc[0]
        w1, w2, w3 = st.columns(3)
        w1.metric("Aktuelle Temp. Traunstein", f"{aktuell_w['Temperatur (°C)']:.1f} °C")
        w2.metric("Aktueller Niederschlag", f"{aktuell_w['Niederschlag (mm)']:.1f} mm")
        w3.metric("Nächste 24h Regen", f"{df_wetter.iloc[:24]['Regen (mm)'].sum():.1f} mm")

        st.markdown("**Temperaturvorhersage (°C)**")
        st.line_chart(df_wetter.set_index("Zeit")[["Temperatur (°C)"]])

        st.markdown("**Niederschlag & Regenwahrscheinlichkeit**")
        st.bar_chart(
            df_wetter.set_index("Zeit")[["Niederschlag (mm)", "Regen (mm)"]]
        )
        st.dataframe(df_wetter, use_container_width=True)
    else:
        st.info("Wetterdaten für Traunstein konnten aktuell nicht geladen werden.")

with tab_daten:
    st.subheader("24-Stunden-Prognosetabelle")
    st.dataframe(df_prog, use_container_width=True)

    c_a, c_b = st.columns(2)
    with c_a:
        st.markdown("**Letzte Werte Hochberg / Traun**")
        st.dataframe(df_hb.tail(15), use_container_width=True)
    with c_b:
        st.markdown("**Letzte Werte Seebruck / Chiemsee-Alz**")
        st.dataframe(df_sb.tail(15), use_container_width=True)
