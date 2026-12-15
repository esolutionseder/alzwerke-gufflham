import io
from datetime import timedelta

import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="Alzwerke – 24h Prognose (Traun & Chiemsee/Tiroler Achen)",
    page_icon="🌊",
    layout="wide",
)

st.title("🌊 24h-Tagesprognose (ab 00:00 Uhr): Traun & Chiemsee (Tiroler Achen)")
st.caption(
    "Kombinierte Auswertung mit Chiemsee-Puffer, Tiroler Achen, Mühlbach (+1,6 m³/s), Zählerabgleich & Richtwert 59 m³/s ≈ 31,62 MW"
)

# --- AUSWAHLFENSTER LINKS OBEN: MÜHLBACH ---
top_left, top_mid, top_right = st.columns([2, 1, 1])
with top_left:
    muehlbach_modus = st.selectbox(
        "🔀 Mühlbach-Schaltung",
        options=[
            "Eingeleitet in den Kanal (+1,6 m³/s)",
            "Ausgeleitet in die Alz (+0,0 m³/s)",
        ],
        index=0,
        help="Standard: Eingeleitet in den Kanal (+1,6 m³/s). Bei Ausleitung in die Alz wird 0,0 m³/s addiert.",
    )

muehlbach_zusatz_m3s = 1.6 if muehlbach_modus.startswith("Eingeleitet") else 0.0

# --- SEITENLEISTE: PARAMETER & ZÄHLERABGLEICH ---
st.sidebar.header("⚡ Leistung & Zählerabgleich")
mw_pro_m3s = st.sidebar.number_input(
    "Leistungsfaktor (MW je m³/s)",
    min_value=0.05,
    max_value=5.0,
    value=round(31.62 / 59.0, 6),
    step=0.01,
    format="%.4f",
    help="Richtwert: 59 m³/s = 31,62 MW -> ca. 0,5359 MW je m³/s",
)

zaehler_energie_seit_00_mwh = st.sidebar.number_input(
    "Zählerstand ab 00:00 Uhr (MWh)",
    min_value=0.0,
    max_value=5000.0,
    value=291.5,
    step=0.5,
    format="%.1f",
    help="Gemessene Energie ab 00:00 Uhr bis aktuell – kalibriert die restlichen kleinen Zuläufe.",
)

zaehler_abgleich_aktiv = st.sidebar.checkbox(
    "Kleine Zuläufe automatisch an Zählerstand anpassen",
    value=True,
    help="Passt die nicht separat aufgezeichneten kleinen Zuläufe so an, dass die bisherige Produktion seit 00:00 Uhr dem Zählerstand entspricht.",
)

lag_hochberg_h = st.sidebar.slider("Laufzeit Hochberg / Traun (h)", 1, 16, 7, 1)
lag_seebruck_h = st.sidebar.slider("Laufzeit Seebruck / Alz (h)", 1, 18, 8, 1)
summen_faktor = st.sidebar.slider("Faktor auf Hauptzuläufe", 0.50, 1.50, 1.00, 0.02)

st.sidebar.header("🏔️ Chiemsee-Puffer & Tiroler Achen")
achen_puffer_gewicht = st.sidebar.slider(
    "Einfluss Tiroler Achen -> Chiemsee-Puffer",
    min_value=0.0,
    max_value=1.0,
    value=0.35,
    step=0.05,
)
chiemsee_glaettung_h = st.sidebar.slider(
    "Chiemsee-Puffer-Glättung (Stunden)",
    min_value=2,
    max_value=24,
    value=8,
    step=1,
)

st.sidebar.header("🌧️ Wetter-Verhalten (Aktuell & Prognose)")
regen_empfindlichkeit = st.sidebar.slider(
    "Regen-Reaktion (m³/s je mm Regen > 1 °C)",
    min_value=0.0,
    max_value=5.0,
    value=1.2,
    step=0.1,
)
trend_gewicht = st.sidebar.slider(
    "Gewicht Pegeltrend seit 00:00 Uhr",
    min_value=0.0,
    max_value=2.0,
    value=0.8,
    step=0.1,
)

# --- HND-PEGEL ---
PEGEL = {
    "hochberg": {"name": "Hochberg / Traun", "slug": "hochberg-18481006"},
    "achen": {"name": "Staudach / Tiroler Achen", "slug": "staudach-18454003"},
    "seebruck": {"name": "Seebruck / Chiemsee-Alz", "slug": "seebruck-18403002"},
}


@st.cache_data(ttl=600)
def lade_hnd_reihe(slug: str) -> pd.DataFrame:
    """Lädt Abfluss- oder Wasserstandswerte vom HND Bayern."""
    urls = [
        f"https://www.hnd.bayern.de/pegel/inn/{slug}/tabelle?methode=abfluss&",
        f"https://www.hnd.bayern.de/pegel/inn/{slug}/abfluss",
        f"https://www.hnd.bayern.de/pegel/inn/{slug}/tabelle?methode=wasserstand&",
        f"https://www.hnd.bayern.de/pegel/inn/{slug}",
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
                    "abfluss" in c or "m³/s" in c or "wasserstand" in c or "cm" in c
                    for c in cols
                ):
                    clean = df.iloc[:, :2].copy()
                    clean.columns = ["Zeit", "Wert"]
                    clean["Zeit"] = pd.to_datetime(
                        clean["Zeit"].astype(str).str.strip(),
                        format="%d.%m.%Y %H:%M",
                        errors="coerce",
                    )
                    clean["Wert"] = (
                        clean["Wert"]
                        .astype(str)
                        .str.replace("\xa0", "", regex=False)
                        .str.replace(" ", "", regex=False)
                        .str.replace(",", ".", regex=False)
                    )
                    clean["Wert"] = pd.to_numeric(clean["Wert"], errors="coerce")
                    clean = clean.dropna().sort_values("Zeit").reset_index(drop=True)
                    if not clean.empty:
                        return clean
        except Exception:
            continue
    return pd.DataFrame(columns=["Zeit", "Wert"])


@st.cache_data(ttl=1800)
def lade_wetter_traunstein() -> pd.DataFrame:
    """Lädt aktuelles Wetter & 48h-Vorhersage für Traunstein / Chiemgau (Open-Meteo)."""
    url = (
        "https://api.open-meteo.com/v1/forecast"
        "?latitude=47.8683&longitude=12.6425"
        "&hourly=temperature_2m,precipitation,rain,snowfall,precipitation_probability"
        "&timezone=Europe%2FBerlin&forecast_days=2"
    )
    try:
        data = requests.get(url, timeout=20).json()
        hourly = data["hourly"]
        return pd.DataFrame(
            {
                "Zeit": pd.to_datetime(hourly["time"]),
                "Temperatur (°C)": hourly["temperature_2m"],
                "Niederschlag (mm)": hourly["precipitation"],
                "Regen (mm)": hourly["rain"],
                "Schnee (cm)": hourly["snowfall"],
                "Regenwahrscheinlichkeit (%)": hourly["precipitation_probability"],
            }
        )
    except Exception:
        return pd.DataFrame()


with top_right:
    st.write("")
    if st.button("🔄 Jetzt aktualisieren"):
        st.cache_data.clear()

df_hb = lade_hnd_reihe(PEGEL["hochberg"]["slug"])
df_ac = lade_hnd_reihe(PEGEL["achen"]["slug"])
df_sb = lade_hnd_reihe(PEGEL["seebruck"]["slug"])
df_wetter = lade_wetter_traunstein()

# --- AKTUELLE WERTE OBEN ---
letzter_hb = float(df_hb["Wert"].iloc[-1]) if not df_hb.empty else None
letzter_ac = float(df_ac["Wert"].iloc[-1]) if not df_ac.empty else None
letzter_sb = float(df_sb["Wert"].iloc[-1]) if not df_sb.empty else None

k1, k2, k3 = st.columns(3)
k1.metric(
    "Hochberg / Traun",
    f"{letzter_hb:.1f}" if letzter_hb is not None else "Keine Daten",
    f"Laufzeit: {lag_hochberg_h} h",
)
k2.metric(
    "Staudach / Tiroler Achen",
    f"{letzter_ac:.1f}" if letzter_ac is not None else "Keine Daten",
    "Zufluss in Chiemsee-Puffer",
)
k3.metric(
    "Seebruck / Chiemsee-Alz",
    f"{letzter_sb:.1f}" if letzter_sb is not None else "Keine Daten",
    f"Laufzeit: {lag_seebruck_h} h",
)

st.divider()

# --- ZEITFENSTER IMMER AB 00:00 UHR NACHTS (24 STUNDEN) ---
now_berlin = pd.Timestamp.now(tz="Europe/Berlin").tz_localize(None)
tag_start_00 = now_berlin.normalize()
stunden_tag_24 = pd.date_range(start=tag_start_00, periods=24, freq="h")
aktuelle_stunde = now_berlin.floor("h")


def zu_stundentakt(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=float)
    return df.set_index("Zeit")["Wert"].resample("1h").mean().interpolate(method="time")


s_hb = zu_stundentakt(df_hb)
s_ac = zu_stundentakt(df_ac)
s_sb = zu_stundentakt(df_sb)


def trend_seit_00(serie: pd.Series) -> float:
    if serie.empty:
        return 0.0
    sub = serie[serie.index >= tag_start_00]
    if len(sub) >= 2:
        delta = float(sub.iloc[-1] - sub.iloc[0])
        h_diff = max(1.0, (sub.index[-1] - sub.index[0]).total_seconds() / 3600.0)
        return max(-4.0, min(4.0, delta / h_diff))
    return 0.0


trend_hb = trend_seit_00(s_hb)
trend_ac = trend_seit_00(s_ac)
trend_sb = trend_seit_00(s_sb)

basis_hb = float(s_hb.iloc[-1]) if not s_hb.empty else 0.0
basis_ac = float(s_ac.iloc[-1]) if not s_ac.empty else 0.0
basis_sb = float(s_sb.iloc[-1]) if not s_sb.empty else 0.0

aktuelles_wetter_info = "Keine Wetterdaten"
if not df_wetter.empty:
    w_idx = df_wetter.set_index("Zeit")
    w_now = w_idx.reindex([aktuelle_stunde], method="nearest")
    if not w_now.empty:
        t_c = float(w_now["Temperatur (°C)"].iloc[0])
        rg_mm = float(w_now["Regen (mm)"].iloc[0])
        sn_cm = float(w_now["Schnee (cm)"].iloc[0])
        if t_c > 1.0 and rg_mm > 0.1:
            aktuelles_wetter_info = f"Regen ({rg_mm:.1f} mm bei {t_c:.1f} °C) -> steigender Zufluss"
        elif t_c <= 0.5 and (sn_cm > 0.1 or rg_mm > 0.1):
            aktuelles_wetter_info = f"Frost/Schnee ({t_c:.1f} °C) -> Abfluss gedämpft"
        elif t_c > 2.0 and sn_cm == 0:
            aktuelles_wetter_info = f"Mild ({t_c:.1f} °C), trocken/Schmelzanteil möglich"
        else:
            aktuelles_wetter_info = f"{t_c:.1f} °C, aktuell wenig/kein Niederschlag"


def wetter_impuls(ziel_zeit: pd.Timestamp, verzoegerung_h: int) -> float:
    if df_wetter.empty:
        return 0.0
    w_idx = df_wetter.set_index("Zeit")
    start_w = ziel_zeit - timedelta(hours=verzoegerung_h + 4)
    end_w = ziel_zeit - timedelta(hours=max(1, verzoegerung_h - 1))
    fenster = w_idx.loc[start_w:end_w]
    if fenster.empty:
        return 0.0
    regen_warm = float(fenster[fenster["Temperatur (°C)"] > 1.0]["Regen (mm)"].sum())
    frost_schnee = float(fenster[fenster["Temperatur (°C)"] <= 0.5]["Schnee (cm)"].sum())
    if regen_warm > 0.1:
        return regen_warm * regen_empfindlichkeit
    if frost_schnee > 0.1:
        return -min(2.5, frost_schnee * 0.25)
    return 0.0


# --- CHIEMSEE-PUFFER & VERLAUF AB 00:00 UHR ---
puffer_stand = 0.0
alpha_puffer = 1.0 / max(1.0, float(chiemsee_glaettung_h))

chiemsee_ausfluss_map = {}
achen_verlauf_map = {}
hochberg_verlauf_map = {}
wetter_text_map = {}

for t in stunden_tag_24:
    stunden_voraus = max(0.0, (t - aktuelle_stunde).total_seconds() / 3600.0)

    if (not s_ac.empty) and (t <= s_ac.index.max()) and (t >= s_ac.index.min()):
        q_ac = float(s_ac.asof(t))
    elif (not s_ac.empty) and (t < s_ac.index.min()):
        q_ac = float(s_ac.iloc[0])
    else:
        w_ac = wetter_impuls(t, verzoegerung_h=6)
        q_ac = max(0.0, basis_ac + trend_ac * trend_gewicht * stunden_voraus + w_ac)
    achen_verlauf_map[t] = q_ac

    w_chiemsee = wetter_impuls(t, verzoegerung_h=5)
    achen_abweichung = (q_ac - basis_ac) * achen_puffer_gewicht
    soll_puffer = achen_abweichung + w_chiemsee
    puffer_stand = puffer_stand + alpha_puffer * (soll_puffer - puffer_stand)

    if (not s_sb.empty) and (t <= s_sb.index.max()) and (t >= s_sb.index.min()):
        q_sb = float(s_sb.asof(t))
    elif (not s_sb.empty) and (t < s_sb.index.min()):
        q_sb = float(s_sb.iloc[0])
    else:
        q_sb = max(
            0.0,
            basis_sb + (trend_sb * trend_gewicht * 0.4 * stunden_voraus) + puffer_stand,
        )
    chiemsee_ausfluss_map[t] = q_sb

    if (not s_hb.empty) and (t <= s_hb.index.max()) and (t >= s_hb.index.min()):
        q_hb = float(s_hb.asof(t))
    elif (not s_hb.empty) and (t < s_hb.index.min()):
        q_hb = float(s_hb.iloc[0])
    else:
        w_hb = wetter_impuls(t, verzoegerung_h=7)
        q_hb = max(0.0, basis_hb + trend_hb * trend_gewicht * stunden_voraus + w_hb)
    hochberg_verlauf_map[t] = q_hb

    eff_w = w_chiemsee + wetter_impuls(t, 7)
    if abs(eff_w) > 0.15:
        wetter_text_map[t] = f"Wetter-Effekt: {eff_w:+.1f} m³/s"
    else:
        wetter_text_map[t] = "Neutral / gering"

# --- KLEINE ZULÄUFE (STILL IM HINTERGRUND, AN ZÄHLERSTAND KALIBRIERT) ---
basis_zeilen = []
for t in stunden_tag_24:
    t_hb_ankunft = t - timedelta(hours=lag_hochberg_h)
    t_sb_ankunft = t - timedelta(hours=lag_seebruck_h)
    q_hb_eff = hochberg_verlauf_map.get(t_hb_ankunft, basis_hb)
    q_sb_eff = chiemsee_ausfluss_map.get(t_sb_ankunft, basis_sb)
    q_ac_eff = achen_verlauf_map.get(t, basis_ac)
    q_haupt = max(0.0, (q_hb_eff + q_sb_eff) * summen_faktor + muehlbach_zusatz_m3s)
    basis_zeilen.append(
        {
            "t": t,
            "ist_bisher": t <= aktuelle_stunde,
            "q_hb": q_hb_eff,
            "q_sb": q_sb_eff,
            "q_ac": q_ac_eff,
            "q_haupt": q_haupt,
        }
    )

df_basis = pd.DataFrame(basis_zeilen)
bisher_mask = df_basis["ist_bisher"]
anzahl_bisher_h = max(1, int(bisher_mask.sum()))

# Benötigte Gesamtleistung (MW) im Schnitt der bisherigen Stunden seit 00:00 Uhr für z.B. 291,5 MWh
soll_leistung_bisher_mw = zaehler_energie_seit_00_mwh / float(anzahl_bisher_h)
soll_q_bisher_m3s = soll_leistung_bisher_mw / max(0.01, mw_pro_m3s)
ist_q_haupt_bisher_m3s = float(df_basis.loc[bisher_mask, "q_haupt"].mean())

if zaehler_abgleich_aktiv and zaehler_energie_seit_00_mwh > 0:
    kleine_zulaufe_m3s = max(0.0, min(80.0, soll_q_bisher_m3s - ist_q_haupt_bisher_m3s))
else:
    kleine_zulaufe_m3s = 4.0

# --- 24-STUNDEN-BERECHNUNG VON 00:00 BIS 23:00 UHR ---
zeilen_24h = []
for idx, row in df_basis.iterrows():
    t = row["t"]
    q_gesamt = max(0.0, row["q_haupt"] + kleine_zulaufe_m3s)
    leistung_mw = q_gesamt * mw_pro_m3s
    arbeit_mwh = leistung_mw  # 1 Stunde -> MW * 1 h = MWh

    zeilen_24h.append(
        {
            "Uhrzeit": t.strftime("%d.%m. %H:%M"),
            "Zeitraum": "Bisher (ab 00:00)" if row["ist_bisher"] else "Prognose",
            "Hochberg Traun": round(row["q_hb"], 1),
            "Seebruck Alz (Chiemsee)": round(row["q_sb"], 1),
            "Tiroler Achen (Staudach)": round(row["q_ac"], 1),
            "Mühlbach (+m³/s)": round(muehlbach_zusatz_m3s, 1),
            "Gesamt (m³/s)": round(q_gesamt, 1),
            "Leistung (MW)": round(leistung_mw, 2),
            "Energie / h (MWh)": round(arbeit_mwh, 2),
            "Wetter-Verhalten": wetter_text_map.get(t, "Neutral"),
        }
    )

df_24h = pd.DataFrame(zeilen_24h)

# Bei aktivem Zählerabgleich stimmt die Summe ab 00:00 Uhr exakt mit dem Zählerstand überein
if zaehler_abgleich_aktiv and zaehler_energie_seit_00_mwh > 0:
    energie_bisher = float(zaehler_energie_seit_00_mwh)
else:
    energie_bisher = float(
        df_24h[df_24h["Zeitraum"] == "Bisher (ab 00:00)"]["Energie / h (MWh)"].sum()
    )

energie_rest = float(
    df_24h[df_24h["Zeitraum"] == "Prognose"]["Energie / h (MWh)"].sum()
)
energie_24h_gesamt = energie_bisher + energie_rest
mittel_q_24h = float(df_24h["Gesamt (m³/s)"].mean())

st.info(
    f"**Aktueller Wetter- & Abflussstatus:** {aktuelles_wetter_info} | "
    f"**Mühlbach:** {muehlbach_modus} | "
    f"**Zähler ab 00:00 Uhr:** {zaehler_energie_seit_00_mwh:.1f} MWh"
)

m1, m2, m3, m4 = st.columns(4)
m1.metric("⚡ 24h-Energie ab 00:00 Uhr", f"{energie_24h_gesamt:.1f} MWh")
m2.metric("🕒 Zählerstand ab 00:00 Uhr", f"{energie_bisher:.1f} MWh")
m3.metric("🔮 Restliche Stunden (24h)", f"{energie_rest:.1f} MWh")
m4.metric("💧 Ø Abfluss (24h)", f"{mittel_q_24h:.1f} m³/s")

tab_prog, tab_chiemsee, tab_wetter, tab_daten = st.tabs(
    [
        "📈 24h-Prognose (ab 00:00)",
        "🏔️ Chiemsee & Tiroler Achen",
        "🌦️ Wetter & Vorhersage Traunstein",
        "📋 Tabellen & Pegelwerte",
    ]
)

with tab_prog:
    st.subheader("Leistungsverlauf über 24 Stunden (00:00 – 23:00 Uhr)")
    st.line_chart(df_24h.set_index("Uhrzeit")[["Leistung (MW)"]])

    st.subheader("Abflussverlauf Hochberg & Seebruck (m³/s)")
    st.area_chart(
        df_24h.set_index("Uhrzeit")[
            ["Hochberg Traun", "Seebruck Alz (Chiemsee)", "Gesamt (m³/s)"]
        ]
    )
    st.dataframe(df_24h, use_container_width=True)

with tab_chiemsee:
    st.subheader("Chiemsee-Puffer: Tiroler Achen -> Chiemsee -> Seebruck")
    c1, c2, c3 = st.columns(3)
    c1.metric("Trend Tiroler Achen (seit 00:00)", f"{trend_ac:+.2f} / h")
    c2.metric("Trend Seebruck (seit 00:00)", f"{trend_sb:+.2f} / h")
    c3.metric("Puffer-Glättung", f"{chiemsee_glaettung_h} h")

    st.line_chart(
        df_24h.set_index("Uhrzeit")[["Tiroler Achen (Staudach)", "Seebruck Alz (Chiemsee)"]]
    )

with tab_wetter:
    st.subheader("Wetter & Vorhersage – Traunstein")
    if not df_wetter.empty:
        st.markdown("**Temperaturvorhersage (°C)**")
        st.line_chart(df_wetter.set_index("Zeit")[["Temperatur (°C)"]])

        st.markdown("**Niederschlag & Regen (mm)**")
        st.bar_chart(df_wetter.set_index("Zeit")[["Niederschlag (mm)", "Regen (mm)"]])

        st.dataframe(df_wetter, use_container_width=True)
    else:
        st.info("Wetterdaten für Traunstein konnten aktuell nicht geladen werden.")

with tab_daten:
    st.subheader("Pegelwerte ab heute 00:00 Uhr")
    for titel, df_p in [
        ("Hochberg / Traun", df_hb),
        ("Staudach / Tiroler Achen", df_ac),
        ("Seebruck / Chiemsee-Alz", df_sb),
    ]:
        st.markdown(f"**{titel}**")
        if not df_p.empty:
            sub = df_p[df_p["Zeit"] >= tag_start_00]
            st.dataframe(sub.tail(30) if not sub.empty else df_p.tail(15), use_container_width=True)
        else:
            st.info("Keine Werte verfügbar.")
