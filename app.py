import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import timedelta
import io

# --- SEITENKONFIGURATION ---
st.set_page_config(
    page_title="Alzwerke Gufflham – 24h Stromprognose",
    page_icon="⚡",
    layout="wide"
)

st.title("⚡ Alzwerke Burghausen (Stufe 4 – Gufflham) | 24h-Erzeugungsprognose")
st.caption("5 Turbinen (max. 10,5 MW / Maschine) | Kennlinie & Kanal-/Restwasserlogik Gufflham")

# --- KENNKURVE PRO MASCHINE (Durchfluss m³/s -> Leistung MW) ---
CURVE_Q_M3S = np.array([0.0, 5.0, 8.0, 10.0, 12.0, 15.0, 18.0, 20.0, 23.0])
CURVE_P_MW  = np.array([0.0, 2.15, 3.80, 4.90, 5.95, 7.50, 9.00, 10.00, 11.20])

# --- SIDEBAR: KRAFTWERKSPARAMETER GUFFLHAM ---
st.sidebar.header("⚙️ Maschinen (max. 10,5 MW / Stück)")
anzahl_maschinen = st.sidebar.slider("Anzahl Maschinen gesamt", min_value=1, max_value=5, value=5, step=1)
p_max_maschine_mw = st.sidebar.number_input(
    "Max. Leistung pro Maschine (MW)",
    min_value=1.0, max_value=20.0, value=10.5, step=0.5
)
q_max_maschine = st.sidebar.number_input("Max. Durchfluss / Maschine (m³/s)", min_value=5.0, max_value=30.0, value=23.0, step=0.5)
q_min_maschine = st.sidebar.number_input("Min. Durchfluss / Maschine (m³/s)", min_value=0.0, max_value=15.0, value=5.0, step=0.5)
kennlinie_faktor = st.sidebar.slider(
    "Feinjustierung Kennlinie (%)",
    min_value=80, max_value=115, value=100, step=1,
    help="Passt die Leistungskurve bei Bedarf an aktuelle Betriebsdaten an."
) / 100.0

st.sidebar.header("🌊 Kanal & Restwasser Gufflham")
q_kanal_stufe1 = st.sidebar.number_input("Kanal-Füllstufe 1 (m³/s)", min_value=10.0, max_value=150.0, value=77.0, step=1.0)
restwasser_min = st.sidebar.number_input("Restwasser Basis (m³/s)", min_value=0.0, max_value=50.0, value=3.0, step=0.5)
restwasser_max = st.sidebar.number_input("Restwasser angehoben (m³/s)", min_value=0.0, max_value=80.0, value=10.0, step=0.5)
q_gesamt_max = st.sidebar.number_input(
    "Max. Gesamtdurchfluss / Kanal-Obergrenze (m³/s)",
    min_value=20.0, max_value=200.0, value=89.0, step=1.0
)

st.sidebar.header("⏱️ Laufzeiten & Hydrologie")
vorlauf_gufflham_min = st.sidebar.number_input("Kanal Gufflham -> Maschinen (Min.)", min_value=0, max_value=180, value=40, step=5)
lag_hochberg = st.sidebar.slider("Laufzeit Hochberg (Traun) -> Gufflham (h)", 4.0, 12.0, 7.0, 0.5)
lag_seebruck = st.sidebar.slider("Laufzeit Seebruck (Alz) -> Gufflham (h)", 4.0, 14.0, 8.0, 0.5)
zwischenzufluss_faktor = st.sidebar.slider(
    "Korrekturfaktor Zwischengebiet",
    min_value=0.70, max_value=1.30, value=1.00, step=0.02
)

# --- STATIONEN ---
STATIONS = {
    "hochberg": {"id": "18481006", "name": "Hochberg / Traun", "slug": "hochberg-18481006"},
    "seebruck": {"id": "18403002", "name": "Seebruck / Alz", "slug": "seebruck-18403002"},
    "gufflham": {"id": "18409508", "name": "Gufflham / Kanalmessung", "slug": "gufflham-18409508"},
}

@st.cache_data(ttl=600)
@st.cache_data(ttl=600)
def fetch_hnd_abfluss(slug: str) -> pd.DataFrame:
    """Lädt die aktuelle Abfluss-Tabelle vom HND Bayern."""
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
                if any("datum" in c or "zeit" in c for c in cols) and any("abfluss" in c or "m³/s" in c for c in cols):
                    clean = df.iloc[:, :2].copy()
                    clean.columns = ["Zeit", "Abfluss"]
                    clean["Zeit"] = clean["Zeit"].astype(str).str.strip()
                    clean["Zeit"] = pd.to_datetime(clean["Zeit"], format="%d.%m.%Y %H:%M", errors="coerce")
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
def fetch_weather_traunstein() -> pd.DataFrame:
    """Holt 48h-Wetterprognose für Traunstein über Open-Meteo."""
    url = (
        "https://api.open-meteo.com/v1/forecast"
        "?latitude=47.8683&longitude=12.6425"
        "&hourly=temperature_2m,precipitation,rain,snowfall"
        "&timezone=Europe%2FBerlin&forecast_days=2"
    )
    try:
        r = requests.get(url, timeout=15).json()
        hourly = r["hourly"]
        return pd.DataFrame({
            "Zeit": pd.to_datetime(hourly["time"]),
            "Temp_C": hourly["temperature_2m"],
            "Niederschlag_mm": hourly["precipitation"],
            "Regen_mm": hourly["rain"],
            "Schnee_cm": hourly["snowfall"],
        })
    except Exception as e:
        st.warning(f"Wetterdaten Traunstein konnten nicht geladen werden: {e}")
        return pd.DataFrame()

def split_gufflham_flow(q_zufluss: float) -> tuple[float, float, float]:
    """Teilt den Zufluss nach Gufflham-Logik in Kanal, Restwasser und Überschuss."""
    q = max(0.0, q_zufluss)
    rw_hub = max(0.0, restwasser_max - restwasser_min)
    schwelle_rw_voll = q_kanal_stufe1 + rw_hub
    q_kanal_cap = max(q_kanal_stufe1, q_gesamt_max - restwasser_max)

    if q <= q_kanal_stufe1:
        q_kanal = q
        q_rw = min(restwasser_min, q)
        q_ueb = 0.0
    elif q <= schwelle_rw_voll:
        q_kanal = q_kanal_stufe1
        q_rw = restwasser_min + (q - q_kanal_stufe1)
        q_ueb = 0.0
    else:
        q_rw = restwasser_max
        rest_nach_rw = max(0.0, q - restwasser_max)
        q_kanal = min(rest_nach_rw, q_kanal_cap)
        q_ueb = max(0.0, rest_nach_rw - q_kanal_cap)

    return q_kanal, q_rw, q_ueb

def single_machine_mw(q_per_machine: float) -> float:
    """Interpoliert die Leistung (MW) einer Maschine und deckelt auf p_max_maschine_mw."""
    if q_per_machine < q_min_maschine:
        return 0.0
    q_clamped = min(q_per_machine, q_max_maschine)
    p_interp = float(np.interp(q_clamped, CURVE_Q_M3S, CURVE_P_MW)) * kennlinie_faktor
    return min(p_interp, p_max_maschine_mw)

def calc_plant_power_mw(q_kanal: float) -> tuple[float, int]:
    """
    Wählt die passende Anzahl laufender Maschinen (1..anzahl_maschinen),
    verteilt q_kanal gleichmäßig und summiert die Maschinenleistungen.
    """
    if q_kanal < q_min_maschine or anzahl_maschinen < 1:
        return 0.0, 0

    best_p = 0.0
    best_n = 0
    for n in range(1, anzahl_maschinen + 1):
        q_each = q_kanal / n
        if q_each >= q_min_maschine:
            p_total = n * single_machine_mw(q_each)
            if p_total >= best_p:
                best_p = p_total
                best_n = n

    if best_n == 0 and q_kanal >= q_min_maschine:
        best_n = 1
        best_p = single_machine_mw(q_kanal)

    return best_p, best_n

# --- DATEN LADEN ---
if st.button("🔄 Daten jetzt aktualisieren"):
    st.cache_data.clear()

df_hb = fetch_hnd_abfluss(STATIONS["hochberg"]["slug"])
df_sb = fetch_hnd_abfluss(STATIONS["seebruck"]["slug"])
df_gf = fetch_hnd_abfluss(STATIONS["gufflham"]["slug"])
df_weather = fetch_weather_traunstein()

latest_hb = df_hb["Abfluss"].iloc[-1] if not df_hb.empty else None
latest_sb = df_sb["Abfluss"].iloc[-1] if not df_sb.empty else None
latest_gf = df_gf["Abfluss"].iloc[-1] if not df_gf.empty else None

c1, c2, c3, c4 = st.columns(4)
c1.metric("Hochberg (Traun)", f"{latest_hb:.1f} m³/s" if latest_hb is not None else "Keine Daten")
c2.metric("Seebruck (Chiemsee/Alz)", f"{latest_sb:.1f} m³/s" if latest_sb is not None else "Keine Daten")
c3.metric("Gufflham (Kanal)", f"{latest_gf:.1f} m³/s" if latest_gf is not None else "Keine Daten", f"+{vorlauf_gufflham_min} min zur Maschine")

if latest_gf is not None:
    qk_now, qrw_now, _ = split_gufflham_flow(latest_gf)
    p_now_mw, n_now = calc_plant_power_mw(qk_now)
    c4.metric("Leistung aktuell", f"{p_now_mw:.2f} MW", f"{n_now} Masch. | Kanal: {qk_now:.1f} m³/s")
else:
    c4.metric("Leistung aktuell", "–")

st.divider()

# --- 24h PROGNOSE ---
st.subheader("📈 24-Stunden Prognose Gufflham")

now = pd.Timestamp.now().floor("h")
forecast_hours = pd.date_range(start=now, periods=25, freq="h")

def hourly_series(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=float)
    return df.set_index("Zeit")["Abfluss"].resample("1h").mean().interpolate(method="time")

s_hb = hourly_series(df_hb)
s_sb = hourly_series(df_sb)
s_gf = hourly_series(df_gf)

weather_map = {}
if not df_weather.empty:
    df_w_idx = df_weather.set_index("Zeit")
    for t in forecast_hours:
        sub = df_w_idx.loc[t - timedelta(hours=12):t - timedelta(hours=7)]
        if not sub.empty:
            eff_rain = sub[sub["Temp_C"] > 1.0]["Regen_mm"].sum()
            weather_map[t] = eff_rain * 1.5
        else:
            weather_map[t] = 0.0

last_hb_val = s_hb.iloc[-1] if not s_hb.empty else 0.0
last_sb_val = s_sb.iloc[-1] if not s_sb.empty else 0.0
last_gf_val = s_gf.iloc[-1] if not s_gf.empty else (last_hb_val + last_sb_val)

t_hb_ref = now - timedelta(hours=round(lag_hochberg))
t_sb_ref = now - timedelta(hours=round(lag_seebruck))
q_hb_ref = s_hb.get(t_hb_ref, last_hb_val)
q_sb_ref = s_sb.get(t_sb_ref, last_sb_val)
auto_offset = last_gf_val - (q_hb_ref + q_sb_ref) * zwischenzufluss_faktor

rows = []
for idx, t in enumerate(forecast_hours):
    t_maschine = t - timedelta(minutes=vorlauf_gufflham_min)

    if idx == 0 and not s_gf.empty:
        q_zufluss = last_gf_val
        quelle = f"Kanal Gufflham ({vorlauf_gufflham_min} min Vorlauf)"
    else:
        t_hb = t_maschine - timedelta(hours=round(lag_hochberg))
        t_sb = t_maschine - timedelta(hours=round(lag_seebruck))
        q_hb = s_hb.get(t_hb, last_hb_val)
        q_sb = s_sb.get(t_sb, last_sb_val)
        rain_boost = weather_map.get(t_maschine, 0.0) if t_hb > now else 0.0
        q_zufluss = max(0.0, (q_hb + q_sb) * zwischenzufluss_faktor + auto_offset + rain_boost)
        quelle = "Pegelwelle Oberlieger" if t_hb <= now else "Persistenz + Wetter Traunstein"

    q_kanal, q_rw, q_ueb = split_gufflham_flow(q_zufluss)
    p_mw, n_active = calc_plant_power_mw(q_kanal)

    rows.append({
        "Zeitpunkt": t,
        "Zufluss (m³/s)": round(q_zufluss, 1),
        "Kanal (m³/s)": round(q_kanal, 1),
        "Restwasser (m³/s)": round(q_rw, 1),
        "Überschuss (m³/s)": round(q_ueb, 1),
        "Maschinen": n_active,
        "Leistung (MW)": round(p_mw, 2),
        "Arbeit / h (MWh)": round(p_mw, 2),
        "Basis": quelle
    })

df_forecast = pd.DataFrame(rows)

total_mwh_24h = df_forecast.iloc[:24]["Arbeit / h (MWh)"].sum()
avg_q_24h = df_forecast.iloc[:24]["Zufluss (m³/s)"].mean()
max_p_24h = df_forecast.iloc[:24]["Leistung (MW)"].max()

m1, m2, m3 = st.columns(3)
m1.metric("⚡ Prognostizierte 24h-Arbeit", f"{total_mwh_24h:.1f} MWh")
m2.metric("💧 Mittlerer Zufluss (24h)", f"{avg_q_24h:.1f} m³/s")
m3.metric("🔋 Spitzenleistung (24h)", f"{max_p_24h:.2f} MW", f"Max/Masch.: {p_max_maschine_mw:.1f} MW")

tab1, tab2, tab3, tab4 = st.tabs([
    "📊 Leistung & Zufluss (24h)",
    "📈 Maschinen-Kennlinie",
    "🌦️ Wetter Traunstein (48h)",
    "📋 Stundentabelle"
])

with tab1:
    st.line_chart(df_forecast.set_index("Zeitpunkt")[["Leistung (MW)"]])
    st.area_chart(df_forecast.set_index("Zeitpunkt")[["Zufluss (m³/s)", "Kanal (m³/s)", "Restwasser (m³/s)"]])

with tab2:
    curve_preview = pd.DataFrame({
        "Durchfluss / Maschine (m³/s)": CURVE_Q_M3S,
        "Leistung / Maschine (MW)": np.minimum(np.round(CURVE_P_MW * kennlinie_faktor, 2), p_max_maschine_mw)
    }).set_index("Durchfluss / Maschine (m³/s)")
    st.line_chart(curve_preview)

with tab3:
    if not df_weather.empty:
        st.bar_chart(df_weather.set_index("Zeit")[["Niederschlag_mm"]])
        st.line_chart(df_weather.set_index("Zeit")[["Temp_C"]])
    else:
        st.info("Keine Wetterdaten verfügbar.")

with tab4:
    st.dataframe(df_forecast, use_container_width=True)
