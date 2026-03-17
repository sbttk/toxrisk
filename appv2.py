import streamlit as st
import requests
import pandas as pd
import re

# --- Seiten-Konfiguration ---
st.set_page_config(page_title="Tox-Risikobewertung", page_icon="⚠️", layout="wide")

st.title("⚠️ Automatisierte Tox-Risikobewertung")

with st.expander("ℹ️ Was bedeuten die toxikologischen Werte?"):
    st.markdown("""
    **Was wir hier messen:**
    * **LD50:** Maß für akute Vergiftung. (🔴 < 50 mg/kg = Hochgiftig)
    * **NOAEL:** Schwellenwert für Alltags-Aufnahme. (🔴 < 5 mg/kg = Sehr strenger Grenzwert)
    """)

st.sidebar.header("⚙️ Einstellungen")
api_key = st.sidebar.text_input("Dein CCTE API-Key:", type="password")

cas_input = st.text_area(
    "CAS-Nummern eingeben (z.B. 7647-14-5 für Kochsalz, 50-00-0 für Formaldehyd):", 
    "7647-14-5\n50-00-0"
)

if 'raw_data' not in st.session_state:
    st.session_state.raw_data = pd.DataFrame()

def berechne_ampel(row):
    tox_type = str(row.get('toxval_type', '')).upper()
    numeric_val = str(row.get('toxval_numeric', ''))
    unit = str(row.get('toxval_units', '')).lower()

    if 'mg/kg' not in unit: return '⚪ Andere Einheit'
    clean_val = re.sub(r'[^\d.]', '', numeric_val)
    if not clean_val: return '⚪ Unbekannt'
    
    try: val = float(clean_val)
    except ValueError: return '⚪ Unbekannt'

    if 'LD50' in tox_type:
        if val < 50: return '🔴 Hochgiftig (< 50 mg/kg)'
        elif val <= 500: return '🟡 Gesundheitsschädlich (50-500 mg/kg)'
        else: return '🟢 Geringere Toxizität (> 500 mg/kg)'
    elif 'NOAEL' in tox_type:
        if val < 5: return '🔴 Sehr kritisch (< 5 mg/kg)'
        elif val <= 50: return '🟡 Kritisch (5-50 mg/kg)'
        else: return '🟢 Weniger kritisch (> 50 mg/kg)'
    
    return '⚪ Keine Regel'

if st.button("Daten abrufen", type="primary"):
    if not api_key:
        st.warning("Bitte gib links deinen API-Key ein!")
    else:
        headers = {"x-api-key": api_key, "Accept": "application/json"}
        cas_list = [cas.strip() for cas in cas_input.replace(',', '\n').split('\n') if cas.strip()]
        all_results = []
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        for index, cas in enumerate(cas_list):
            status_text.text(f"Verarbeite CAS {cas}...")
            try:
                chem_url = f"https://comptox.epa.gov/ctx-api/chemical/search/equal/{cas}"
                chem_res = requests.get(chem_url, headers=headers)
                if chem_res.status_code == 200 and chem_res.json():
                    chem_data = chem_res.json()[0]
                    dtxsid = chem_data.get('dtxsid')
                    chem_name = chem_data.get('preferredName', 'Unbekannt')
                    
                    hazard_url = f"https://comptox.epa.gov/ctx-api/hazard/toxval/search/by-dtxsid/{dtxsid}"
                    hazard_res = requests.get(hazard_url, headers=headers)
                    if hazard_res.status_code == 200 and hazard_res.json():
                        hazard_data = hazard_res.json()
                        for entry in hazard_data:
                            entry['Eingabe_CAS'] = cas
                            entry['Stoffname'] = chem_name
                            all_results.append(entry)
            except Exception as e:
                st.error(f"Fehler: {e}")
            progress_bar.progress((index + 1) / len(cas_list))
            
        status_text.text("Abruf abgeschlossen!")
        
        if all_results:
            df_temp = pd.DataFrame(all_results)
            
            # --- WICHTIGER FIX: EPA-Spaltennamen standardisieren ---
            rename_dict = {
                'humanEco': 'human_eco', 'studyType': 'study_type',
                'toxvalType': 'toxval_type', 'toxvalNumeric': 'toxval_numeric',
                'toxvalUnits': 'toxval_units', 'criticalEffect': 'critical_effect'
            }
            df_temp.rename(columns=rename_dict, inplace=True)
            
            df_temp['Risiko_Ampel'] = df_temp.apply(berechne_ampel, axis=1)
            st.session_state.raw_data = df_temp
            st.success(f"Erfolgreich {len(df_temp)} Einträge geladen!")
        else:
            st.warning("Keine Daten gefunden.")
            st.session_state.raw_data = pd.DataFrame()

if not st.session_state.raw_data.empty:
    df = st.session_state.raw_data.copy().astype(str)
    
    st.sidebar.markdown("---")
    st.sidebar.header("🔎 Filter (Live-Update)")
    
    cols_to_keep = [
        'Stoffname', 'Eingabe_CAS', 'Risiko_Ampel', 'human_eco', 'study_type', 
        'toxval_type', 'toxval_numeric', 'toxval_units', 'species', 'critical_effect'
    ]
    df_clean = df[[c for c in cols_to_keep if c in df.columns]]

    if 'human_eco' in df_clean.columns:
        he_options = sorted(df_clean['human_eco'].unique())
        selected_he = st.sidebar.multiselect("Bereich (Human/Eco):", he_options, default=he_options)
    else: selected_he = []

    if 'toxval_type' in df_clean.columns:
        tox_options = sorted(df_clean['toxval_type'].unique())
        default_tox = [t for t in tox_options if t in ['NOAEL', 'LOAEL', 'LD50', 'LC50']]
        if not default_tox: default_tox = tox_options
        selected_tox = st.sidebar.multiselect("Messwert-Typ:", tox_options, default=default_tox)
    else: selected_tox = []

    df_filtered = df_clean.copy()
    if 'human_eco' in df_filtered.columns: df_filtered = df_filtered[df_filtered['human_eco'].isin(selected_he)]
    if 'toxval_type' in df_filtered.columns: df_filtered = df_filtered[df_filtered['toxval_type'].isin(selected_tox)]

    st.write(f"### Gefilterte Ergebnisse: {len(df_filtered)} von {len(df)}")
    st.dataframe(df_filtered, use_container_width=True)
    
    csv_data = df_filtered.to_csv(index=False).encode('utf-8')
    st.download_button("📥 Tabelle herunterladen (CSV)", data=csv_data, file_name="gefilterte_toxdaten.csv", mime="text/csv")
