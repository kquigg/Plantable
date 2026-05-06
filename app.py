import streamlit as st
import pandas as pd
from datetime import date
import requests
import pgeocode


@st.cache_data
def get_zip_location(zip_code):
    nomi = pgeocode.Nominatim("us")
    location = nomi.query_postal_code(zip_code)

    if pd.isna(location.latitude) or pd.isna(location.longitude):
        return None

    return {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "city": location.place_name,
        "state": location.state_code
    }


@st.cache_data
def estimate_last_frost(latitude, longitude, year):
    start_date = f"{year}-01-01"
    end_date = f"{year}-06-30"

    url = "https://archive-api.open-meteo.com/v1/archive"

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_min",
        "temperature_unit": "fahrenheit",
        "timezone": "auto"
    }

    response = requests.get(url, params=params)
    response.raise_for_status()

    data = response.json()

    daily = pd.DataFrame({
        "date": pd.to_datetime(data["daily"]["time"]),
        "temp_min": data["daily"]["temperature_2m_min"]
    })

    frost_days = daily[daily["temp_min"] <= 32]

    if frost_days.empty:
        return None

    return frost_days["date"].max().date()

# -------------------------
# Page setup
# -------------------------
st.set_page_config(page_title="Plantable", page_icon="🌱", layout="wide")

st.markdown("""
<style>

/* Main app background */
.stApp {
    background-color: #D5E7B8;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #bed197;
    border-right: 1px solid #c7d3bc;
}

/* Sidebar text */
section[data-testid="stSidebar"] * {
    color: #2f4f2f;
}

/* Headers */
h1, h2, h3 {
    color: #355e3b;
}

/* Metrics */
[data-testid="stMetric"] {
    background-color: #F6F6DB;
    border: 1px solid #d8d2c2;
    padding: 14px;
    border-radius: 12px;
}

/* Input boxes */
.stTextInput input,
.stSelectbox div,
.stMultiSelect div {
    background-color: #fffdf7;
    border-radius: 10px;
}

/* Tabs */
button[data-baseweb="tab"] {
    font-size: 16px;
    color: #355e3b;
}

button[data-baseweb="tab"][aria-selected="true"] {
    border-bottom: 3px solid #6b8f71;
}

</style>
""", unsafe_allow_html=True)

st.title("🌱 Plantable")
st.subheader("What can I plant here?")

st.write(
    "Enter your ZIP code, garden light, and planting goals to get beginner-friendly planting suggestions."
)

# -------------------------
# Load data
# -------------------------
plants = pd.read_csv("data/plants.csv")
zip_zones = pd.read_csv("data/zip_zones.csv", dtype={"zipcode": str})

# Clean up ZIP formatting just in case
zip_zones["zipcode"] = zip_zones["zipcode"].str.zfill(5)

# -------------------------
# Sidebar inputs
# -------------------------
st.sidebar.header("Your garden")

zip_code = st.sidebar.text_input("ZIP code", value="06378")
zip_code = zip_code.strip().zfill(5)

sun = st.sidebar.selectbox(
    "How much sun does this spot get?",
    ["Full sun", "Part sun", "Part shade", "Shade"]
)

goals = st.sidebar.multiselect(
    "What do you want to grow?",
    ["Herbs", "Vegetables", "Edible flowers", "Cut flowers", "Pollinators"],
    default=["Herbs", "Edible flowers"]
)

today = st.sidebar.date_input("Today's date", value=date.today())


zip_location = get_zip_location(zip_code)

if zip_location is None:
    st.error("Could not find latitude/longitude for that ZIP code.")
    st.stop()

frost_year = today.year - 1

estimated_last_frost = estimate_last_frost(
    zip_location["latitude"],
    zip_location["longitude"],
    frost_year
)

if estimated_last_frost is None:
    st.warning("No spring frost date found for this ZIP/year. Using April 25 as fallback.")
    last_frost = date(today.year, 4, 25)
else:
    # Use the historical frost month/day, but apply it to the current year
    last_frost = date(today.year, estimated_last_frost.month, estimated_last_frost.day)

weeks_from_last_frost = (today - last_frost).days / 7

st.write("Debug weeks from last frost:", weeks_from_last_frost)
st.write("Debug last frost used:", last_frost)

# -------------------------
# ZIP → zone lookup
# -------------------------
location_match = zip_zones[zip_zones["zipcode"] == zip_code]

if location_match.empty:
    st.error("ZIP code not found in the USDA zone dataset.")
    st.stop()

location = location_match.iloc[0]

zone = location["zone"]
trange = location["trange"]
zonetitle = location["zonetitle"]

zone_number = int(zone[:-1])

# -------------------------
# Display zone info
# -------------------------
col1, col2, col3, col4 = st.columns(4)

col1.metric("ZIP Code", zip_code)
col2.metric("USDA Zone", zone)
col3.metric("Temp Range", trange)
col4.metric("Estimated last frost", f"{last_frost.strftime('%b %d')} ({frost_year})")

st.caption(f"Zone detail: {zonetitle}")

st.divider()

# -------------------------
# Basic sun compatibility logic
# -------------------------
def sun_matches(user_sun, plant_sun):
    compatibility = {
        "Full sun": ["Full sun"],
        "Part sun": ["Full sun", "Part sun"],
        "Part shade": ["Part sun", "Part shade"],
        "Shade": ["Part shade", "Shade"],
    }

    return plant_sun in compatibility.get(user_sun, [])


# -------------------------
# Recommendation logic
# -------------------------

recommendations = []

for _, plant in plants.iterrows():
    zone_ok = plant["min_zone"] <= zone_number <= plant["max_zone"]
    category_ok = plant["category"] in goals
    sun_ok = sun_matches(sun, plant["sun"])

    start_indoors = plant["start_indoors_weeks_before_last_frost"]
    outdoor_start = plant["start_weeks_from_last_frost"]
    outdoor_end = plant["end_weeks_from_last_frost"]

    indoor_start_week = -start_indoors

    if zone_ok and category_ok and sun_ok and outdoor_start <= weeks_from_last_frost <= outdoor_end:
        status = "Plant outdoors now"
    elif zone_ok and category_ok and sun_ok and start_indoors > 0 and indoor_start_week <= weeks_from_last_frost < outdoor_start:
        status = "Start indoors now"
    elif zone_ok and category_ok and sun_ok and weeks_from_last_frost < indoor_start_week:
        status = "Too early"
    elif zone_ok and category_ok and sun_ok and weeks_from_last_frost > outdoor_end:
        status = "Window passed"
    elif zone_ok and category_ok and not sun_ok:
        status = "Sun mismatch"
    elif zone_ok and not category_ok:
        status = "Outside selected goals"
    else:
        status = "Not recommended"

    recommendations.append({
        "Plant": plant["plant_name"],
        "Category": plant["category"],
        "Preferred Sun": plant["sun"],
        "Status": status,
        "Days to Maturity": plant["days_to_maturity"],
        "Container Friendly": plant["container_friendly"],
        "Shade Tolerant": plant["shade_tolerant"],
        "Notes": plant["notes"],
    })

results = pd.DataFrame(recommendations)

plant_outdoors = results[results["Status"] == "Plant outdoors now"]
start_indoors = results[results["Status"] == "Start indoors now"]
too_early = results[results["Status"] == "Too early"]
window_passed = results[results["Status"] == "Window passed"]
sun_mismatch = results[results["Status"] == "Sun mismatch"]

# -------------------------
# Display recommendations
# -------------------------


st.header("🌿 Plant outdoors now")

if plant_outdoors.empty:
    st.warning("No outdoor planting matches right now.")
else:
    st.dataframe(plant_outdoors, use_container_width=True, hide_index=True)

st.header("🌱 Start indoors now")

if start_indoors.empty:
    st.info("No indoor-starting matches right now.")
else:
    st.dataframe(start_indoors, use_container_width=True, hide_index=True)

with st.expander("Too early"):
    st.dataframe(too_early, use_container_width=True, hide_index=True)

with st.expander("Window passed"):
    st.dataframe(window_passed, use_container_width=True, hide_index=True)

with st.expander("Plants that match your goals but not your sunlight"):
    st.dataframe(sun_mismatch, use_container_width=True, hide_index=True)


