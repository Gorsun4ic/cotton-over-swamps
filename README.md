readme.md(https://github.com/user-attachments/files/35578145/readme_file.md)# Multi-INT OSINT Threat & Emergency Monitoring Platform

A local **Multi-INT Fusion** OSINT platform for automated monitoring, spatio-temporal geocoding, kinematic tracking, verification, and tactical map visualization of aerial threats and emergencies from open sources.

---

## Key Features

1. **Automated Telegram Collection & Filtering**
   - Scrapes public Telegram channels via web preview (`t.me/s/...`) without authentication.
   - Filters out ads, reposts, and generic summaries, classifying events by type (`UAV`, `MISSILE`, `STRIKE`, `AIR_DEFENSE`, `ALL_CLEAR`).
2. **NLP Geocoding & Vector Parsing**
   - Resolves settlements across grammatical cases using a local gazetteer with an online OpenStreetMap Nominatim fallback.
   - Extracts directional phrases (e.g., *"from X to Y"*, *"towards X from Y"*, compass bearings) and deduplicates cross-channel reports.
3. **Kinematic Tracking & ETA Forecasting**
   - Stitches fragmented reports into flight tracks based on speed and heading.
   - Estimates arrival windows (`+15` / `+30` / `+45` min) factoring in 120 m altitude wind data from Open-Meteo.
4. **Infrastructure & Thermal Correlation (Data Fusion)**
   - Correlates Telegram events with NASA FIRMS active fire anomalies and Points of Interest (built-in + OpenStreetMap Overpass API) to build Incidents with a **Confidence Score (%)**.
5. **Satellite BDA & Media Verification**
   - Queries Sentinel-2 L2A scenes via Element 84 STAC API and renders `1024×1024` px True Color and SWIR crops via TiTiler.
   - Provides an interactive Before/After comparison slider, pixel-level change mask (`Diff`) with thermal/burn area percentages (`hot_pct %`, `burn_pct %`), and local photo ingestion (`.jpg`, `.png`) with automatic EXIF extraction (GPS, camera, timestamp).

---

## Inputs & Outputs

### Inputs
* **User Settings:** Public Telegram channel list (username, active flag, notes), imported JSON config (`tg_channels_config`), feed filters (time window `6–168 h`, stream filter type).
* **Text Messages:** Raw Telegram posts (`t.me/s/...`), timestamps, post URLs, and manual operator test reports.
* **Thermal Monitoring (NASA FIRMS):** Active anomaly CSV streams from Suomi-NPP and NOAA-20 (`latitude`, `longitude`, `bright_ti4`, `frp`, `confidence`, `acq_date`, `acq_time`) over `24h`, `48h`, or `7d`.
* **Satellite & Map APIs:** Sentinel-2 L2A metadata (Element 84 STAC API), raster COG tiles/crops (TiTiler, Esri, OpenStreetMap), 120 m wind data (Open-Meteo API), and POI data (OSM Overpass API).
* **Local Media & Analyst Actions:** Uploaded `.jpg`/`.png` photos (with optional EXIF GPS), map clicks for manual incidents or POI, status updates (`NEW`, `CONFIRMED`, `FALSE_ALARM`), and analyst notes.

### Outputs
* **Interactive Tactical Map (Web UI):** Threat vectors, stitched flight tracks, ETA markers, NASA FIRMS points, POI zones, confirmed incidents, EXIF photo markers, and Sentinel-2 / Diff overlays.
* **Incident Registry & Dossiers:** Ranked incidents with confidence score (%), linked Telegram posts with source links, NASA satellite detections, and attached media/satellite imagery.
* **Satellite Change Analysis:** Sentinel-2 crops (True Color / SWIR), Before/After view, and generated `Diff` PNG mask with `hot_pct %` and `burn_pct %` metrics.
* **Analytics & Exports:** Top active locations, threat-type breakdown, Excel/CSV reports, JSON channel export, and local **SQLite** database storage.

### Screenshots
<img width="3810" height="1970" alt="image" src="https://github.com/user-attachments/assets/4099b6af-b393-40e6-a16b-58be140dd271" />
<img width="3807" height="1975" alt="image" src="https://github.com/user-attachments/assets/c9b54967-f0c0-4691-acfc-c0d30dfa374d" />
<img width="609" height="794" alt="image" src="https://github.com/user-attachments/assets/ea642ed0-d91a-4e0e-9661-073a37943b14" />
<img width="569" height="1483" alt="image" src="https://github.com/user-attachments/assets/00e084a6-829c-4684-8dc8-b93e97b56d69" />




---

## Getting Started

### Step-by-Step Setup & Launch

1. **Clone the repository and navigate to the project directory:**
   ```bash
   git clone [<repository-url>](https://github.com/Gorsun4ic/cotton-over-swamps.git)
   cd cotton-over-swamps
   ```

2. **Install the required libraries:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Launch the application:**
   ```bash
   python app.py
   ```

4. **Import Telegram configuration:**
   - Open the web interface in your browser.
   - Navigate to the **TG Channels** tab located in the top-left corner.
   - Import the `tg_channels_config` JSON file included in the repository.
   - Click **Save** to apply the configuration and start data ingestion.
