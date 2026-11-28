from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from itertools import islice
import math
import requests
import streamlit as st

st.set_page_config(page_title="Kombi-Finder", page_icon="🎯", layout="wide")

st.markdown(
    "<style>"
    ".stApp { background-color: #0b0f19; color: #f8fafc; }"
    "label, .stRadio label, .stNumberInput label, .stMultiSelect label { color: #f8fafc !important; }"
    ".stAlert p { color: #0f172a !important; font-weight: 600; }"
    ".slip-card { background: linear-gradient(145deg, #131b2e 0%, #0f172a 100%); border-radius: 14px; padding: 18px; margin-bottom: 14px; box-shadow: 0 6px 20px rgba(0,0,0,0.45); color: #f8fafc; }"
    ".slip-gold { border-left: 5px solid #f59e0b; border-top: 1px solid #334155; }"
    ".slip-emerald { border-left: 5px solid #10b981; border-top: 1px solid #334155; }"
    ".slip-blue { border-left: 5px solid #3b82f6; border-top: 1px solid #334155; }"
    ".slip-title { font-size: 1.15rem; font-weight: 800; margin-bottom: 6px; }"
    ".slip-leg { background: rgba(255,255,255,0.06); border-radius: 8px; padding: 8px 12px; margin: 6px 0; font-size: 0.92rem; color: #f8fafc; }"
    "</style>",
    unsafe_allow_html=True,
)

BASE_URL = (
    ".".join(("https://site", "api", "espn", "com"))
    + "/apis/site/v2/sports/soccer"
)

TOP_LEAGUES = {
    "ger.1": "🇩🇪 1. Bundesliga",
    "ger.2": "🇩🇪 2. Bundesliga",
    "eng.1": "🏴󠁧󠁢󠁥󠁮󠁧󠁿 Premier League",
    "eng.2": "🏴󠁧󠁢󠁥󠁮󠁧󠁿 Championship",
    "ned.1": "🇳🇱 Eredivisie",
    "ned.2": "🇳🇱 Eerste Divisie",
    "tur.1": "🇹🇷 Süper Lig",
    "bel.1": "🇧🇪 Jupiler Pro League",
    "esp.1": "🇪🇸 LaLiga",
    "ita.1": "🇮🇹 Serie A",
    "fra.1": "🇫🇷 Ligue 1",
    "por.1": "🇵🇹 Liga Portugal",
    "sco.1": "🏴󠁧󠁢󠁳󠁣󠁴󠁿 Premiership",
}


def parse_stats(comp):
    stats = {}
    for s in comp.get("statistics", ()):
        try:
            stats[s.get("name", "")] = float(s.get("displayValue", 0))
        except Exception:
            pass
    rec_str = ""
    for r in comp.get("records", ()):
        if r.get("type") == "total":
            rec_str = r.get("summary", "")
            break
    wins, draws, losses = 0, 0, 0
    if "-" in rec_str:
        parts = rec_str.split("-")
        if len(parts) >= 3:
            try:
                it = iter(parts)
                wins, draws, losses = int(next(it)), int(next(it)), int(next(it))
            except Exception:
                pass
    gp = max(1, wins + draws + losses)
    gf = stats.get("pointsFor", stats.get("goalsFor", 0))
    ga = stats.get("pointsAgainst", stats.get("goalsAgainst", 0))
    avg_gf = (gf / gp) if gf > 0 else 1.35
    avg_ga = (ga / gp) if ga > 0 else 1.25
    win_rate = wins / gp if (wins + draws + losses) > 0 else 0.40
    return avg_gf, avg_ga, win_rate, rec_str
@st.cache_data(ttl=300, show_spinner=False)
def load_prematch(mode, selected_leagues):
    now_utc = datetime.now(timezone.utc)
    d0 = now_utc.strftime("%Y%m%d")
    d1 = (now_utc + timedelta(days=1)).strftime("%Y%m%d")
    d2 = (now_utc + timedelta(days=2)).strftime("%Y%m%d")
    dates_to_check = (d1,) if mode == "Nur Morgen" else ("", d0, d1, d2)
    tasks = tuple((code, d_str) for code in selected_leagues for d_str in dates_to_check)

    def fetch_board(item):
        code, d_str = item
        url = f"{BASE_URL}/{code}/scoreboard" + (f"?dates={d_str}" if d_str else "")
        try:
            return code, requests.get(url, timeout=8).json().get("events", ())
        except Exception:
            return code, ()

    matches, seen_ids, debug_states = [], set(), set()
    with ThreadPoolExecutor(max_workers=4) as ex:
        results = tuple(ex.map(fetch_board, tasks))

    for code, evs in results:
        for ev in evs:
            ev_id = ev.get("id", "")
            if ev_id in seen_ids:
                continue
            comp = next(iter(ev.get("competitions", ())), None)
            if not comp:
                continue
            st_type = comp.get("status", {}).get("type", {}) or ev.get("status", {}).get("type", {})
            state = str(st_type.get("state", "")).lower()
            debug_states.add(state)
            raw_date = ev.get("date", "")
            is_future = False
            try:
                dt_utc = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                is_future = dt_utc > (now_utc - timedelta(minutes=10))
            except Exception:
                pass
            if st_type.get("completed", False) or (state in ("post", "in") and not is_future):
                continue
            teams = comp.get("competitors", ())
            if len(teams) < 2:
                continue
            seen_ids.add(ev_id)
            t_iter = iter(teams)
            t1, t2 = next(t_iter), next(t_iter)
            home = next((t for t in teams if t.get("homeAway") == "home"), t1)
            away = next((t for t in teams if t.get("homeAway") == "away"), t2)
            h_name = home.get("team", {}).get("shortDisplayName", "Heim")
            a_name = away.get("team", {}).get("shortDisplayName", "Gast")
            h_gf, h_ga, h_wr, h_rec = parse_stats(home)
            a_gf, a_ga, a_wr, a_rec = parse_stats(away)

            league_base = 3.05 if code in ("ger.1", "ger.2", "ned.1", "ned.2", "eng.1", "sui.1", "aut.1") else 2.75
            raw_exp = ((h_gf + a_ga) / 2) + ((a_gf + h_ga) / 2)
            exp_goals = round(league_base if abs(raw_exp - 2.60) < 0.02 else raw_exp, 2)

            odds_list = comp.get("odds", ())
            api_ou = None
            if odds_list:
                first_odd = next(iter(odds_list), {})
                try:
                    api_ou = float(first_odd.get("overUnder", 0)) or None
                except Exception:
                    api_ou = None
            if api_ou and api_ou >= 2.0:
                exp_goals = round((exp_goals + api_ou) / 2, 2)

            lam = max(1.6, min(4.2, exp_goals))
            p0 = math.exp(-lam)
            p1 = lam * p0
            p2 = (lam ** 2 / 2.0) * p0
            p_o15 = max(0.35, min(0.92, 1.0 - (p0 + p1)))
            p_o25 = max(0.25, min(0.82, 1.0 - (p0 + p1 + p2)))

            q_o15 = round(max(1.12, min(1.48, (1.0 / p_o15) * 0.94)), 2)
            q_o25 = round(max(1.38, min(2.15, (1.0 / p_o25) * 0.94)), 2)
            fav_edge = round((h_wr - a_wr) * 100, 1)
            q_home = round(max(1.30, min(2.50, 2.15 - (h_wr - a_wr) * 1.35)), 2)

            kickoff = raw_date
            try:
                dt_local = datetime.fromisoformat(raw_date.replace("Z", "+00:00")) + timedelta(hours=1)
                kickoff = dt_local.strftime("%a %d.%m. %H:%M Uhr")
            except Exception:
                pass

            matches.append({
                "Liga": TOP_LEAGUES.get(code, code),
                "Anstoß": kickoff,
                "Spiel": f"{h_name} vs. {a_name}",
                "Form": f"{h_rec or '?'} | {a_rec or '?'}",
                "Ø_Tore": exp_goals,
                "Q_O15": q_o15,
                "Q_O25": q_o25,
                "Heim_Edge": fav_edge,
                "Q_Heim": q_home,
            })
    return matches, sorted(debug_states)


st.title("🎯 Pre-Match Kombi-Finder")
st.caption("Automatische Kombi-Scheine auf Basis echter Saison-Torquoten & Teamform")

c1, c2, c3 = st.columns((1.3, 1.1, 2.6))
with c1:
    tag_wahl = st.radio("Zeitraum wählen:", ("Heute & Morgen", "Nur Morgen"), horizontal=True)
with c2:
    einsatz = st.number_input("Kombi-Einsatz (€):", min_value=0.5, max_value=200.0, value=2.0, step=0.5)
with c3:
    sel_leagues = st.multiselect(
        "Aktive Top-Ligen:",
        options=tuple(TOP_LEAGUES.keys()),
        default=tuple(TOP_LEAGUES.keys()),
        format_func=lambda k: TOP_LEAGUES.get(k, k),
    )

with st.spinner("Lade aktuelle Quoten & Formdaten..."):
    games, dbg = load_prematch(tag_wahl, sel_leagues)

if not games:
    st.warning(f"Keine offenen Spiele gefunden (States: {dbg} | UTC-Datum: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}).")
    st.stop()

by_goals = sorted(games, key=lambda x: x.get("Ø_Tore", 0), reverse=True)
safe_picks = tuple(islice(by_goals, 2))
goal_picks = tuple(islice(by_goals, 3))
fav_sorted = sorted((g for g in games if g.get("Heim_Edge", 0) >= 15), key=lambda x: x.get("Heim_Edge", 0), reverse=True)
fav_picks = tuple(islice(fav_sorted, 2))

col1, col2, col3 = st.columns(3)
with col1:
    q1, html1 = 1.0, ""
    for g in safe_picks:
        q1 *= g.get("Q_O15", 1.25)
        html1 += f"<div class='slip-leg'><b>{g.get('Spiel')}</b><br><span style='color:#94a3b8'>{g.get('Liga')} • {g.get('Anstoß')}</span><br>🎯 <b>Über 1.5 Tore</b> • Ø {g.get('Ø_Tore')} • ~{g.get('Q_O15', 1.25):.2f}</div>"
    st.markdown(f"<div class='slip-card slip-gold'><div class='slip-title' style='color:#fbbf24'>🛡️ Sicherheits-2er (Über 1.5)</div>{html1}<hr style='border-color:#334155'><div>Gesamtquote: <b>~{q1:.2f}</b> | Auszahlung: <b style='color:#fbbf24'>{einsatz*q1:.2f} €</b></div></div>", unsafe_allow_html=True)

with col2:
    q2, html2 = 1.0, ""
    for g in goal_picks:
        q2 *= g.get("Q_O25", 1.75)
        html2 += f"<div class='slip-leg'><b>{g.get('Spiel')}</b><br><span style='color:#94a3b8'>{g.get('Liga')} • {g.get('Anstoß')}</span><br>🔥 <b>Über 2.5 Tore</b> • Ø {g.get('Ø_Tore')} • ~{g.get('Q_O25', 1.75):.2f}</div>"
    st.markdown(f"<div class='slip-card slip-emerald'><div class='slip-title' style='color:#34d399'>🔥 Offensiv-3er (Über 2.5)</div>{html2}<hr style='border-color:#334155'><div>Gesamtquote: <b>~{q2:.2f}</b> | Auszahlung: <b style='color:#34d399'>{einsatz*q2:.2f} €</b></div></div>", unsafe_allow_html=True)

with col3:
    if len(fav_picks) >= 2:
        q3, html3 = 1.0, ""
        for g in fav_picks:
            q3 *= g.get("Q_Heim", 1.65)
            html3 += f"<div class='slip-leg'><b>{g.get('Spiel')}</b><br><span style='color:#94a3b8'>{g.get('Liga')} • {g.get('Anstoß')}</span><br>👑 <b>Heimsieg (1)</b> • Form {g.get('Form')} • ~{g.get('Q_Heim', 1.65):.2f}</div>"
        st.markdown(f"<div class='slip-card slip-blue'><div class='slip-title' style='color:#60a5fa'>👑 Heim-Favoriten 2er (1)</div>{html3}<hr style='border-color:#334155'><div>Gesamtquote: <b>~{q3:.2f}</b> | Auszahlung: <b style='color:#60a5fa'>{einsatz*q3:.2f} €</b></div></div>", unsafe_allow_html=True)
    else:
        st.markdown("<div class='slip-card slip-blue'><div class='slip-title' style='color:#60a5fa'>👑 Heim-Favoriten 2er (1)</div><div style='color:#94a3b8;padding:24px 0'>Aktuell weniger als 2 klare Heim-Favoriten im Zeitfenster.</div></div>", unsafe_allow_html=True)

st.divider()
st.subheader(f"📋 Alle {len(games)} kommenden Spiele ({tag_wahl}) im Überblick")
st.dataframe(by_goals, width="stretch", hide_index=True)
