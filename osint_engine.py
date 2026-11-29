import base64
import hashlib
import io
import os
import json
import math
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

DB_PATH = "osint_map.db"
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)
_WIND_CACHE = {}

FIRMS_WINDOW_FEEDS = {
    "24h": [
        ("Suomi-NPP", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/suomi-npp-viirs-c2/csv/SUOMI_VIIRS_C2_Russia_Asia_24h.csv"),
        ("NOAA-20", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_Russia_Asia_24h.csv"),
    ],
    "48h": [
        ("Suomi-NPP", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/suomi-npp-viirs-c2/csv/SUOMI_VIIRS_C2_Russia_Asia_48h.csv"),
        ("NOAA-20", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_Russia_Asia_48h.csv"),
    ],
    "7d": [
        ("Suomi-NPP", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/suomi-npp-viirs-c2/csv/SUOMI_VIIRS_C2_Russia_Asia_7d.csv"),
        ("NOAA-20", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_Russia_Asia_7d.csv"),
    ],
}

# Seed strategic POIs (airbases and refineries) for automated NASA FIRMS correlation
SEED_POIS = [
    ("Аеродром Енгельс-2", "AIRFIELD", 51.4811, 46.2106, 3.0),
    ("Аеродром Шайковка", "AIRFIELD", 54.2267, 34.3717, 3.0),
    ("Аеродром Дягілєво", "AIRFIELD", 54.6423, 39.5690, 3.0),
    ("Аеродром Саваслейка", "AIRFIELD", 55.4397, 42.3090, 3.0),
    ("Аеродром Міллерово", "AIRFIELD", 48.9552, 40.2964, 3.0),
    ("Аеродром Морозовськ", "AIRFIELD", 48.3130, 41.7910, 3.0),
    ("Аеродром Моздок", "AIRFIELD", 43.7850, 44.6000, 3.0),
    ("Рязанський НПЗ", "REFINERY", 54.5600, 39.7500, 2.5),
    ("Саратовський НПЗ", "REFINERY", 51.4500, 45.9400, 2.5),
    ("Волгоградський НПЗ", "REFINERY", 48.4900, 44.6300, 2.5),
    ("Ільський НПЗ", "REFINERY", 44.8600, 38.6200, 2.5),
]

LOCATIONS = [
    ("Москва", 55.7558, 37.6173, [r"москв[аеиоуы]"]),
    ("Підмосков'я", 55.6500, 37.9000, [r"подмосков", r"московск\w*\s+обл"]),
    ("Подольськ", 55.4312, 37.5458, [r"подольск"]),
    ("Домодєдово", 55.4370, 37.7670, [r"домодедов"]),
    ("Жуковський / Раменське", 55.5950, 38.1200, [r"жуковск", r"раменск"]),
    ("Коломна", 55.0940, 38.7780, [r"коломн"]),
    ("Серпухов", 54.9160, 37.4110, [r"серпухов"]),
    ("Кашира", 54.8350, 38.1510, [r"кашир"]),
    ("Клин", 56.3330, 36.7290, [r"клин(?![а-яё])", r"клин[аеоу]"]),
    ("Зеленоград", 55.9825, 37.1814, [r"зеленоград"]),
    ("Одинцово", 55.6780, 37.2640, [r"одинцов"]),
    ("Люберці", 55.6770, 37.8930, [r"люберц"]),
    ("Балашиха", 55.8090, 37.9580, [r"балаших"]),
    ("Ногінськ / Електросталь", 55.8500, 38.4400, [r"ногинск", r"электростал"]),
    ("Наро-Фомінськ", 55.3880, 36.7330, [r"наро-?фомин"]),
    ("Істра", 55.9150, 36.8600, [r"истр[аеиоуы]"]),
    ("Дубна", 56.7360, 37.1620, [r"дубн[аеиоуы]"]),
    ("Шатура", 55.5730, 39.5430, [r"шатур"]),
    ("Воскресенськ", 55.3170, 38.6830, [r"воскресенск"]),
    ("Сергієв Посад", 56.3000, 38.1330, [r"сергиев\w*\s+посад"]),
    ("Корольов / Митищі", 55.9200, 37.8200, [r"королев", r"мытищ"]),
    ("Щолково", 55.9200, 38.0000, [r"щелков", r"щёлков"]),

    ("Бєлгород", 50.5997, 36.5983, [r"белгород", r"бєлгород"]),
    ("Грайворон", 50.4770, 35.6770, [r"грайворон"]),
    ("Шебекіно", 50.4080, 36.8900, [r"шебекин"]),
    ("Валуйки", 50.2030, 38.1070, [r"валуй"]),
    ("Волоконовка", 50.4833, 37.8500, [r"волоконов"]),
    ("Красна Яруга", 50.8010, 35.6580, [r"красн\w*\s+яруг", r"краснояруж"]),
    ("Борисовка", 50.6019, 36.0175, [r"борисовк", r"борисовск"]),
    ("Ракитне", 50.8386, 35.8478, [r"ракит"]),
    ("Короча", 50.8114, 37.1939, [r"короч"]),
    ("Новий Оскол", 50.7644, 37.8686, [r"нов\w*\s+оскол"]),
    ("Старий Оскол", 51.2967, 37.8417, [r"стар\w*\s+оскол"]),
    ("Губкін", 51.2833, 37.5500, [r"губкин"]),
    ("Алексєєвка", 50.6308, 38.6903, [r"алексеевк", r"алексеевск"]),

    ("Курськ", 51.7373, 36.1874, [r"курск", r"курськ"]),
    ("Курчатов", 51.6600, 35.6520, [r"курчатов"]),
    ("Суджа", 51.1900, 35.2700, [r"судж"]),
    ("Рильськ", 51.5660, 34.6830, [r"рыльск"]),
    ("Льгов", 51.6670, 35.2670, [r"льгов"]),
    ("Глушково", 51.3450, 34.6400, [r"глушков"]),
    ("Коренево", 51.4090, 34.8980, [r"коренев"]),
    ("Тьоткіно", 51.2830, 34.2830, [r"теткин", r"тёткин"]),
    ("Железногорськ", 52.3330, 35.3670, [r"железногорск"]),
    ("Брянськ", 53.2521, 34.3717, [r"брянск", r"брянськ"]),
    ("Клинці", 52.7530, 32.2380, [r"клинц"]),
    ("Климово", 52.3800, 32.1900, [r"климов"]),
    ("Суземка", 52.3200, 34.0800, [r"сузем"]),
    ("Трубчевськ", 52.5830, 33.7670, [r"трубчевск"]),
    ("Стародуб", 52.5830, 32.7670, [r"стародуб"]),
    ("Унеча", 52.8450, 32.6750, [r"унеч"]),
    ("Орел", 52.9651, 36.0785, [r"ор[её]л(?![а-яё])", r"орл[аеиоуы]", r"орловск"]),
    ("Воронеж", 51.6720, 39.1843, [r"воронеж"]),
    ("Борисоглібськ", 51.3660, 42.0830, [r"борисоглебск"]),
    ("Липецьк", 52.6088, 39.5992, [r"липецк", r"липецьк"]),
    ("Єлець", 52.6240, 38.5040, [r"елец", r"ельц"]),
    ("Тула", 54.1931, 37.6173, [r"тул[аеиоуыь]", r"тульск"]),
    ("Новомосковськ", 54.0110, 38.2910, [r"новомосковск"]),
    ("Калуга", 54.5293, 36.2754, [r"калуг", r"калуж", r"шайковк"]),
    ("Обнінськ", 55.0950, 36.6120, [r"обнинск"]),
    ("Рязань", 54.6269, 39.6916, [r"рязан"]),
    ("Тамбов", 52.7212, 41.4523, [r"тамбов"]),
    ("Мічурінськ", 52.8970, 40.4910, [r"мичуринск"]),
    ("Смоленськ", 54.7818, 32.0401, [r"смоленск", r"смоленськ"]),
    ("Твер", 56.8587, 35.9176, [r"твер[ьию](?![а-яё])", r"тверск", r"торопец"]),
    ("Ярославль", 57.6261, 39.8845, [r"ярославл", r"ярославск", r"рыбинск"]),
    ("Владимир", 56.1291, 40.4066, [r"владимир"]),
    ("Іваново", 57.0003, 40.9739, [r"иванов"]),
    ("Кострома", 57.7679, 40.9269, [r"костром"]),

    ("Нижній Новгород", 56.3269, 44.0059, [r"нижн\w*\s+новгород", r"нижегород", r"дзержинск", r"кстово"]),
    ("Казань", 55.7961, 49.1064, [r"казан", r"татарстан"]),
    ("Єлабуга", 55.7613, 52.0649, [r"елабуг", r"єлабуг", r"алабуг"]),
    ("Нижньокамськ", 55.6367, 51.8244, [r"нижнекамск"]),
    ("Альметьєвськ", 54.9014, 52.2972, [r"альметьев"]),
    ("Самара", 53.1959, 50.1002, [r"самар[аеиоуы]", r"самарск", r"тольятт"]),
    ("Сизрань", 53.1557, 48.4745, [r"сызран"]),
    ("Ульяновськ", 54.3142, 48.4031, [r"ульянов"]),
    ("Пенза", 53.1950, 45.0183, [r"пенз"]),
    ("Саранськ", 54.1874, 45.1839, [r"саранск", r"мордов"]),
    ("Саратов", 51.5336, 46.0343, [r"саратов", r"балаков"]),
    ("Енгельс", 51.4860, 46.1300, [r"энгельс", r"енгельс"]),
    ("Волгоград", 48.7080, 44.5133, [r"волгоград", r"мариновк", r"камышин"]),
    ("Астрахань", 46.3476, 48.0302, [r"астрахан", r"ахтубинск", r"капустин"]),
    ("Уфа", 54.7388, 55.9721, [r"уф[аеиоуы]", r"башкортостан", r"башкири", r"салават"]),
    ("Іжевськ", 56.8526, 53.2069, [r"ижевск", r"удмурт"]),
    ("Перм", 58.0105, 56.2502, [r"перм[ьию]", r"пермск"]),
    ("Оренбург", 51.7682, 55.0970, [r"оренбург", r"орск(?![а-яё])", r"орск[аеоу]"]),

    ("Ростов-на-Дону", 47.2357, 39.7015, [r"ростов"]),
    ("Таганрог", 47.2362, 38.8969, [r"таганрог"]),
    ("Міллерово", 48.9225, 40.3967, [r"миллеров"]),
    ("Морозовськ", 48.3536, 41.8297, [r"морозовск"]),
    ("Краснодар", 45.0355, 38.9753, [r"краснодар", r"кубан", r"афипск", r"ильск", r"славянск-?на-?кубан"]),
    ("Новоросійськ", 44.7244, 37.7675, [r"новороссийск", r"новоросійськ"]),
    ("Туапсе", 44.0981, 39.0772, [r"туапсе"]),
    ("Сочі", 43.5855, 39.7231, [r"сочи", r"сочі", r"адлер"]),
    ("Анапа", 44.8950, 37.3162, [r"анап"]),
    ("Єйськ", 46.7114, 38.2739, [r"ейск"]),
    ("Приморсько-Ахтарськ", 46.0467, 38.1742, [r"приморско-?ахтар"]),
    ("Ставрополь", 45.0445, 41.9691, [r"ставропол"]),
    ("Моздок", 43.7431, 44.6586, [r"моздок"]),
    ("Каспійськ", 42.8816, 47.6392, [r"каспийск", r"дагестан"]),
    ("Крим", 45.3453, 34.4997, [r"крым", r"крим", r"джанко", r"севастопол", r"феодоси", r"керч"]),
    ("Чорне море", 44.5000, 35.5000, [r"черн\w*\s+мор", r"чорн\w*\s+мор", r"акватор"]),

    ("Санкт-Петербург", 59.9343, 30.3351, [r"петербург", r"питер", r"ленинградск", r"усть-?луг"]),
    ("Псков", 57.8193, 28.3317, [r"псков"]),
    ("Великий Новгород", 58.5215, 31.2755, [r"великий\s+новгород", r"новгородск"]),
    ("Мурманськ", 68.9585, 33.0827, [r"мурманск", r"оленья", r"оленегорск"]),
    ("Архангельськ", 64.5399, 40.5158, [r"архангельск"]),
]

AD_SPAM_KEYWORDS = [
    "erid:", "erid=", "реклама", "подписаться", "подпишись", "розыгрыш",
    "скидка", "промокод", "вакансия", "курс доллара", "прислать новость",
    "предложить новость", "наш резервный канал"
]


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS channels (
            username TEXT PRIMARY KEY,
            added_at TEXT,
            enabled INTEGER DEFAULT 1,
            note TEXT DEFAULT '',
            last_checked TEXT DEFAULT '',
            last_error TEXT DEFAULT ''
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS media_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id INTEGER,
            source_type TEXT DEFAULT 'PHOTO_UPLOAD',
            file_path TEXT,
            url TEXT,
            caption TEXT DEFAULT '',
            exif_lat REAL,
            exif_lon REAL,
            camera_model TEXT DEFAULT '',
            captured_at TEXT DEFAULT '',
            created_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS raw_posts (
            post_id TEXT PRIMARY KEY,
            channel TEXT,
            url TEXT,
            published_at TEXT,
            text TEXT,
            views TEXT,
            category TEXT DEFAULT 'OTHER',
            relevance_score INTEGER DEFAULT 0,
            matched_count INTEGER DEFAULT 0
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS extracted_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id TEXT,
            channel TEXT,
            url TEXT,
            published_at TEXT,
            event_type TEXT,
            origin_name TEXT,
            origin_lat REAL,
            origin_lon REAL,
            dest_name TEXT,
            dest_lat REAL,
            dest_lon REAL,
            azimuth REAL,
            line_text TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS geocode_cache (
            query TEXT PRIMARY KEY,
            name TEXT,
            lat REAL,
            lon REAL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS nasa_fires (
            fire_id TEXT PRIMARY KEY,
            satellite TEXT,
            lat REAL,
            lon REAL,
            brightness REAL,
            frp REAL,
            confidence TEXT,
            acq_datetime TEXT,
            nearest_city TEXT,
            dist_to_city_km REAL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pois (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poi_key TEXT UNIQUE,
            name TEXT,
            category TEXT,
            lat REAL,
            lon REAL,
            radius_km REAL DEFAULT 2.5,
            source TEXT DEFAULT 'SEED'
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inc_key TEXT UNIQUE,
            title TEXT,
            incident_type TEXT,
            status TEXT DEFAULT 'NEW',
            lat REAL,
            lon REAL,
            city_name TEXT,
            confidence INTEGER,
            has_tg INTEGER DEFAULT 0,
            has_nasa INTEGER DEFAULT 0,
            frp_max REAL DEFAULT 0,
            tg_summary TEXT DEFAULT '',
            nasa_summary TEXT DEFAULT '',
            tg_reports_json TEXT DEFAULT '[]',
            nasa_points_json TEXT DEFAULT '[]',
            notes TEXT DEFAULT '',
            updated_at TEXT
        )
    """)

    cols_ch = {r[1] for r in conn.execute("PRAGMA table_info(channels)").fetchall()}
    for col, sql_def in [
        ("enabled", "INTEGER DEFAULT 1"),
        ("note", "TEXT DEFAULT ''"),
        ("last_checked", "TEXT DEFAULT ''"),
        ("last_error", "TEXT DEFAULT ''"),
    ]:
        if col not in cols_ch:
            conn.execute(f"ALTER TABLE channels ADD COLUMN {col} {sql_def}")

    cols_posts = {r[1] for r in conn.execute("PRAGMA table_info(raw_posts)").fetchall()}
    for col, sql_def in [
        ("category", "TEXT DEFAULT 'OTHER'"),
        ("relevance_score", "INTEGER DEFAULT 0"),
        ("matched_count", "INTEGER DEFAULT 0"),
    ]:
        if col not in cols_posts:
            conn.execute(f"ALTER TABLE raw_posts ADD COLUMN {col} {sql_def}")

    cols_inc = {r[1] for r in conn.execute("PRAGMA table_info(incidents)").fetchall()}
    for col, sql_def in [
        ("tg_reports_json", "TEXT DEFAULT '[]'"),
        ("nasa_points_json", "TEXT DEFAULT '[]'"),
    ]:
        if col not in cols_inc:
            conn.execute(f"ALTER TABLE incidents ADD COLUMN {col} {sql_def}")

    # Seed initial infrastructure POIs if table is empty
    if conn.execute("SELECT COUNT(*) FROM pois").fetchone()[0] == 0:
        for name, cat, lat, lon, r_km in SEED_POIS:
            key = f"SEED_{name}"
            conn.execute(
                "INSERT OR IGNORE INTO pois (poi_key, name, category, lat, lon, radius_km, source) VALUES (?, ?, ?, ?, ?, ?, 'SEED')",
                (key, name, cat, lat, lon, r_km)
            )

    conn.commit()
    conn.close()


def normalize_channel(raw: str) -> str:
    s = raw.strip()
    s = re.sub(r"^https?://(t\.me|telegram\.me)/(s/)?", "", s)
    s = s.lstrip("@").split("/")[0].split("?")[0]
    return s.lower()


def get_channels_detailed() -> list[dict]:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM channels ORDER BY added_at ASC").fetchall()]
    for r in rows:
        stats = conn.execute(
            "SELECT COUNT(*), SUM(CASE WHEN matched_count > 0 THEN 1 ELSE 0 END) FROM raw_posts WHERE channel = ?",
            (r["username"],)
        ).fetchone()
        r["total_posts"] = stats[0] or 0
        r["relevant_posts"] = stats[1] or 0
    conn.close()
    return rows


def add_channel(raw: str, note: str = "") -> str:
    init_db()
    ch = normalize_channel(raw)
    if not ch:
        raise ValueError("Empty channel handle")
    if ch.startswith("+"):
        raise ValueError("Приватні інвайт-посилання (t.me/+...) не підтримуються без акаунта")
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT OR IGNORE INTO channels (username, added_at, enabled, note) VALUES (?, ?, 1, ?)",
        (ch, datetime.now(timezone.utc).isoformat(), note)
    )
    conn.commit()
    conn.close()
    return ch


def save_channels_config(items: list[dict]):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    for item in items:
        ch = normalize_channel(item["username"])
        if not ch:
            continue
        enabled = 1 if item.get("enabled", True) else 0
        note = item.get("note", "")
        conn.execute("""
            INSERT INTO channels (username, added_at, enabled, note)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(username) DO UPDATE SET enabled = excluded.enabled, note = excluded.note
        """, (ch, datetime.now(timezone.utc).isoformat(), enabled, note))
    conn.commit()
    conn.close()


def remove_channel(username: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM channels WHERE username = ?", (username,))
    conn.commit()
    conn.close()


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def nearest_city(lat: float, lon: float) -> tuple[str, float]:
    best_name = "Невідомо"
    best_dist = 9999.0
    for name, clat, clon, _ in LOCATIONS:
        d = haversine_km(lat, lon, clat, clon)
        if d < best_dist:
            best_dist = d
            best_name = name
    return best_name, round(best_dist, 1)


def compute_azimuth(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return round(math.degrees(math.atan2(x, y)) % 360, 1)


def angle_diff_deg(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def project_latlon(lat: float, lon: float, az_deg: float, dist_km: float = 75.0) -> tuple[float, float]:
    km_lat = 111.32
    km_lon = 111.32 * math.cos(math.radians(lat))
    rad = math.radians(az_deg)
    return (
        round(lat + (dist_km * math.cos(rad)) / km_lat, 5),
        round(lon + (dist_km * math.sin(rad)) / km_lon, 5),
    )


def create_poi(name: str, category: str, lat: float, lon: float, radius_km: float = 2.5) -> int:
    init_db()
    key = f"USER_{name}_{round(lat, 3)}_{round(lon, 3)}"
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        "INSERT OR REPLACE INTO pois (poi_key, name, category, lat, lon, radius_km, source) VALUES (?, ?, ?, ?, ?, ?, 'USER')",
        (key, name, category, round(lat, 5), round(lon, 5), radius_km)
    )
    poi_id = cur.lastrowid
    conn.commit()
    conn.close()
    rebuild_incidents()
    return poi_id


def delete_poi(poi_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM pois WHERE id = ?", (poi_id,))
    conn.commit()
    conn.close()
    rebuild_incidents()


def fetch_overpass_pois(lat: float, lon: float, radius_km: float = 15.0) -> dict:
    """Query OpenStreetMap Overpass API for airfields, refineries, power plants, and substations."""
    init_db()
    r_m = int(min(30.0, max(2.0, radius_km)) * 1000)
    query = f"""
    [out:json][timeout:15];
    (
      node["aeroway"="aerodrome"](around:{r_m},{lat},{lon});
      way["aeroway"="aerodrome"](around:{r_m},{lat},{lon});
      node["power"~"plant|substation"](around:{r_m},{lat},{lon});
      way["power"~"plant|substation"](around:{r_m},{lat},{lon});
      way["industrial"~"oil|refinery|chemical"](around:{r_m},{lat},{lon});
      node["man_made"="works"](around:{r_m},{lat},{lon});
      way["man_made"="works"](around:{r_m},{lat},{lon});
    );
    out center 45;
    """
    try:
        r = requests.post("https://overpass-api.de/api/interpreter", data={"data": query}, timeout=18)
        r.raise_for_status()
        elements = r.json().get("elements", [])
    except Exception as exc:
        print(f"[Overpass] Error: {exc}")
        return {"added": 0, "error": str(exc)}

    conn = sqlite3.connect(DB_PATH)
    added = 0
    for el in elements:
        tags = el.get("tags", {})
        name = tags.get("name:uk") or tags.get("name:ru") or tags.get("name")
        if not name:
            continue
        elat = el.get("lat") or el.get("center", {}).get("lat")
        elon = el.get("lon") or el.get("center", {}).get("lon")
        if elat is None or elon is None:
            continue

        if tags.get("aeroway") == "aerodrome":
            cat = "AIRFIELD"
        elif tags.get("industrial") in ("oil", "refinery", "chemical"):
            cat = "REFINERY"
        elif tags.get("power") in ("plant", "substation"):
            cat = "POWER"
        else:
            cat = "INDUSTRIAL"

        key = f"OSM_{el.get('type')}_{el.get('id')}"
        cur = conn.execute(
            "INSERT OR IGNORE INTO pois (poi_key, name, category, lat, lon, radius_km, source) VALUES (?, ?, ?, ?, ?, 2.5, 'OSM')",
            (key, name, cat, round(float(elat), 5), round(float(elon), 5))
        )
        if cur.rowcount > 0:
            added += 1

    conn.commit()
    conn.close()
    rebuild_incidents()
    print(f"[Overpass] Found {len(elements)} raw elements, stored {added} named POIs")
    return {"added": added, "error": None}


def nominatim_fallback(text: str) -> list[dict]:
    m = re.search(r"(?:над|под|під|возле|около|біля|в\s+районе|в|на)\s+([а-яёіїєґ\-]{3,})", text.lower())
    if not m:
        return []
    raw_word = m.group(1)
    if raw_word in ("небом", "городом", "нами", "трассой", "областью", "районом", "россией"):
        return []
    stem = re.sub(r"(ой|ою|ем|ом|ам|ах|у|е|и|ы)$", "", raw_word)
    if len(stem) < 3:
        stem = raw_word

    conn = sqlite3.connect(DB_PATH)
    cached = conn.execute("SELECT name, lat, lon FROM geocode_cache WHERE query = ?", (stem,)).fetchone()
    if cached:
        conn.close()
        return [{"pos": m.start(1), "name": cached[0], "lat": cached[1], "lon": cached[2]}] if cached[1] else []

    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": raw_word, "format": "json", "limit": 1, "accept-language": "ru"},
            headers={"User-Agent": "AirOSINT-EduProject/1.0"},
            timeout=3
        )
        data = r.json()
        if data:
            lat, lon = round(float(data[0]["lat"]), 4), round(float(data[0]["lon"]), 4)
            name = data[0].get("display_name", raw_word).split(",")[0]
            conn.execute("INSERT OR REPLACE INTO geocode_cache VALUES (?, ?, ?, ?)", (stem, name, lat, lon))
            conn.commit()
            conn.close()
            return [{"pos": m.start(1), "name": name, "lat": lat, "lon": lon}]
    except Exception:
        pass
    conn.close()
    return []


def find_locations_in_text(text: str, allow_online: bool = False) -> list[dict]:
    tl = text.lower()
    matches = []
    for name, lat, lon, patterns in LOCATIONS:
        for pat in patterns:
            bounded_pat = rf"(?:^|[^а-яёіїєґ])({pat})"
            m = re.search(bounded_pat, tl)
            if m:
                matches.append({"pos": m.start(1), "name": name, "lat": lat, "lon": lon})
                break

    matches.sort(key=lambda x: x["pos"])
    seen = set()
    unique = []
    for m in matches:
        if m["name"] not in seen:
            seen.add(m["name"])
            unique.append(m)

    if not unique and allow_online:
        return nominatim_fallback(text)
    return unique


def extract_compass_azimuth(text: str) -> float | None:
    tl = text.lower()
    compass = [
        (["северо-восток", "северо-восточ", "північно-схід", "північний схід"], 45.0),
        (["северо-запад", "північно-захід", "північний захід"], 315.0),
        (["юго-восток", "юго-восточ", "південно-схід", "південний схід"], 135.0),
        (["юго-запад", "південно-захід", "південний захід"], 225.0),
        (["на север", "севернее", "северн", "на північ", "північн"], 0.0),
        (["на юг", "южнее", "южн", "на південь", "південн"], 180.0),
        (["на восток", "восточнее", "восточ", "на схід", "східн"], 90.0),
        (["на запад", "западнее", "западн", "на захід", "західн"], 270.0),
    ]
    for keys, deg in compass:
        if any(k in tl for k in keys):
            return deg
    return None


def classify_event(text: str) -> str:
    tl = text.lower()
    if any(k in tl for k in AD_SPAM_KEYWORDS):
        return "NOISE"
    if any(k in tl for k in [
        "дежурными средствами пво", "уничтожено и перехвачено", "сбили за ночь",
        "в ночь на", "у ніч на", "минобороны рф сообщило", "всего за ночь", "за прошедшую ночь"
    ]):
        return "SUMMARY"
    if any(k in tl for k in ["отбой", "відбій", "опасность снята", "угроза миновала"]):
        return "ALL_CLEAR"
    if any(k in tl for k in [
        "взрыв", "вибух", "прилет", "приліт", "прильот", "хлопок", "хлопк", "громко",
        "пожар", "пожеж", "возгоран", "горит", "задымлен", "попадан", "влучан",
        "поврежден", "ранен", "пострадал", "погиб"
    ]) or re.search(r"(?:^|[^а-яё])удар(?:а|ов|ы|ом|ами)?(?![а-яё])", tl):
        return "STRIKE"
    if any(k in tl for k in [
        "работает пво", "працює ппо", "отражен", "сбит", "збито", "перехвачен", "работа пво"
    ]):
        return "AIR_DEFENSE"
    if any(k in tl for k in ["ракет", "баллист", "калибр", "нептун", "фламинго", "шторм"]):
        return "MISSILE"
    if any(k in tl for k in [
        "бпла", "беспилот", "дрон", "шахед", "лютый", "опасность бпла",
        "опасность атаки", "угроза бпла", "атака бпла"
    ]):
        return "UAV"
    return "OTHER"


def parse_directional_clause(clause: str) -> tuple[dict, dict | None, float | None] | None:
    cl = clause.lower()
    m_rev = re.search(
        r"(?:в\s+сторону|в\s+направлении|в|на|к|у\s+бік|у\s+напрямку)\s+([^,.\n]+?)\s+"
        r"(?:со\s+стороны|из|із|від|з)\s+([^,.\n]+)",
        cl
    )
    if m_rev:
        dest_locs = find_locations_in_text(m_rev.group(1))
        orig_locs = find_locations_in_text(m_rev.group(2))
        if orig_locs and dest_locs and orig_locs[0]["name"] != dest_locs[0]["name"]:
            o, d = orig_locs[0], dest_locs[0]
            if haversine_km(o["lat"], o["lon"], d["lat"], d["lon"]) > 8.0:
                return o, d, compute_azimuth(o["lat"], o["lon"], d["lat"], d["lon"])

    m_fwd = re.search(
        r"(.+?)\s+(?:курс(?:ом)?(?:\s+на)?|в\s+сторону|в\s+направлении|у\s+бік|"
        r"у\s+напрямку|летит(?:\s+в|\s+на|\s+к)?|идет(?:\s+на|\s+в)?|рухається(?:\s+на|\s+в)?)\s+(.+)",
        cl
    )
    if m_fwd:
        orig_locs = find_locations_in_text(m_fwd.group(1))
        dest_locs = find_locations_in_text(m_fwd.group(2))
        if orig_locs and dest_locs and orig_locs[0]["name"] != dest_locs[0]["name"]:
            o, d = orig_locs[0], dest_locs[0]
            if haversine_km(o["lat"], o["lon"], d["lat"], d["lon"]) > 8.0:
                return o, d, compute_azimuth(o["lat"], o["lon"], d["lat"], d["lon"])

    m_from = re.search(
        r"(?:из|со\s+стороны|от|з|із|від)\s+([^,.\n]+?)\s+(?:в|на|к|до)\s+([^,.\n]+)",
        cl
    )
    if m_from:
        orig_locs = find_locations_in_text(m_from.group(1))
        dest_locs = find_locations_in_text(m_from.group(2))
        if orig_locs and dest_locs and orig_locs[0]["name"] != dest_locs[0]["name"]:
            o, d = orig_locs[0], dest_locs[0]
            if haversine_km(o["lat"], o["lon"], d["lat"], d["lon"]) > 8.0:
                return o, d, compute_azimuth(o["lat"], o["lon"], d["lat"], d["lon"])

    return None


def parse_post_lines(
    post_id: str, channel: str, url: str, published_at: str, text: str, allow_online_geo: bool = False
) -> tuple[str, int, list[dict]]:
    top_type = classify_event(text)
    if top_type in ("NOISE", "SUMMARY", "ALL_CLEAR"):
        return top_type, 0, []

    lines = [ln.strip(" -•🔹🔸⚠️🔴🟢🟡❗️⚡\t") for ln in re.split(r"[\n;]+", text) if len(ln.strip()) > 6]
    events = []

    for line in lines:
        ev_type = classify_event(line)
        if ev_type == "OTHER":
            ev_type = top_type
        if ev_type in ("OTHER", "NOISE", "SUMMARY", "ALL_CLEAR"):
            continue

        locs = find_locations_in_text(line, allow_online=allow_online_geo)
        if not locs:
            continue

        if ev_type in ("UAV", "MISSILE"):
            vec = parse_directional_clause(line)
            if vec:
                origin, dest, az = vec
                events.append({
                    "post_id": post_id, "channel": channel, "url": url, "published_at": published_at,
                    "event_type": ev_type,
                    "origin_name": origin["name"], "origin_lat": origin["lat"], "origin_lon": origin["lon"],
                    "dest_name": dest["name"], "dest_lat": dest["lat"], "dest_lon": dest["lon"],
                    "azimuth": az, "line_text": line,
                })
                continue

            comp_az = extract_compass_azimuth(line)
            if len(locs) == 1 and comp_az is not None:
                origin = locs[0]
                d_lat, d_lon = project_latlon(origin["lat"], origin["lon"], comp_az, dist_km=75.0)
                events.append({
                    "post_id": post_id, "channel": channel, "url": url, "published_at": published_at,
                    "event_type": ev_type,
                    "origin_name": origin["name"], "origin_lat": origin["lat"], "origin_lon": origin["lon"],
                    "dest_name": f"Вектор {int(comp_az)}°", "dest_lat": d_lat, "dest_lon": d_lon,
                    "azimuth": comp_az, "line_text": line,
                })
                continue

        for loc in locs:
            events.append({
                "post_id": post_id, "channel": channel, "url": url, "published_at": published_at,
                "event_type": ev_type,
                "origin_name": loc["name"], "origin_lat": loc["lat"], "origin_lon": loc["lon"],
                "dest_name": None, "dest_lat": None, "dest_lon": None,
                "azimuth": None, "line_text": line,
            })

    if not events:
        return "NOISE", 0, []

    score = 55
    if any(e["dest_lat"] is not None for e in events):
        score += 25
    if any(e["event_type"] in ("STRIKE", "MISSILE") for e in events):
        score += 15
    if any(w in text.lower() for w in ["возможно", "слух", "неподтвержд", "якобы"]):
        score -= 20
    score = max(10, min(100, score))

    return events[0]["event_type"], score, events


def scrape_channel(channel: str) -> tuple[list[dict], str | None]:
    url = f"https://t.me/s/{channel}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9,uk;q=0.8,en;q=0.7",
    }
    try:
        r = requests.get(url, headers=headers, timeout=12)
        r.raise_for_status()
    except Exception as exc:
        print(f"[TG] @{channel}: HTTP error -> {exc}")
        return [], f"Помилка доступу ({exc})"

    soup = BeautifulSoup(r.text, "html.parser")
    for br in soup.select(".tgme_widget_message_text br"):
        br.replace_with("\n")

    msgs = soup.select("div.tgme_widget_message[data-post]")
    if not msgs:
        print(f"[TG] @{channel}: 0 messages in HTML preview")
        return [], "Немає веб-прев'ю (приватний або обмежений канал)"

    posts = []
    for msg in msgs:
        post_id = msg.get("data-post")
        text_parts = [
            el.get_text().strip()
            for el in msg.select(".tgme_widget_message_text")
            if not el.find_parent(class_="tgme_widget_message_reply")
        ]
        text = "\n".join(p for p in text_parts if p).strip()
        time_el = msg.select_one("time[datetime]")
        views_el = msg.select_one(".tgme_widget_message_views")
        if not post_id or not text or not time_el:
            continue
        posts.append({
            "post_id": post_id,
            "channel": channel,
            "url": f"https://t.me/{post_id}",
            "published_at": time_el.get("datetime", ""),
            "text": text,
            "views": views_el.text.strip() if views_el else "",
        })

    print(f"[TG] @{channel}: scraped {len(posts)} text posts")
    return posts, None


def reparse_existing_posts():
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM raw_posts").fetchall()]
    conn.execute("DELETE FROM extracted_events")
    for p in rows:
        cat, rel_score, extracted = parse_post_lines(
            p["post_id"], p["channel"], p["url"], p["published_at"], p["text"]
        )
        conn.execute(
            "UPDATE raw_posts SET category = ?, relevance_score = ?, matched_count = ? WHERE post_id = ?",
            (cat, rel_score, len(extracted), p["post_id"])
        )
        for ev in extracted:
            conn.execute("""
                INSERT INTO extracted_events
                (post_id, channel, url, published_at, event_type, origin_name, origin_lat, origin_lon,
                 dest_name, dest_lat, dest_lon, azimuth, line_text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                ev["post_id"], ev["channel"], ev["url"], ev["published_at"], ev["event_type"],
                ev["origin_name"], ev["origin_lat"], ev["origin_lon"],
                ev["dest_name"], ev["dest_lat"], ev["dest_lon"],
                ev["azimuth"], ev["line_text"]
            ))
    conn.commit()
    conn.close()
    rebuild_incidents()


def refresh_from_telegram() -> dict:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    enabled_channels = [
        r[0] for r in conn.execute("SELECT username FROM channels WHERE enabled = 1").fetchall()
    ]
    errors = []
    new_posts = 0
    new_events = 0
    now_str = datetime.now(timezone.utc).strftime("%H:%M:%S")

    for ch in enabled_channels:
        posts, err = scrape_channel(ch)
        if err:
            errors.append(f"@{ch}: {err}")
            conn.execute(
                "UPDATE channels SET last_checked = ?, last_error = ? WHERE username = ?",
                (now_str, err, ch)
            )
            continue

        conn.execute(
            "UPDATE channels SET last_checked = ?, last_error = '' WHERE username = ?",
            (now_str, ch)
        )

        for p in posts:
            if conn.execute("SELECT 1 FROM raw_posts WHERE post_id = ?", (p["post_id"],)).fetchone():
                continue

            cat, rel_score, extracted = parse_post_lines(
                p["post_id"], p["channel"], p["url"], p["published_at"], p["text"]
            )
            conn.execute("""
                INSERT INTO raw_posts
                (post_id, channel, url, published_at, text, views, category, relevance_score, matched_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                p["post_id"], p["channel"], p["url"], p["published_at"],
                p["text"], p["views"], cat, rel_score, len(extracted)
            ))
            new_posts += 1

            for ev in extracted:
                conn.execute("""
                    INSERT INTO extracted_events
                    (post_id, channel, url, published_at, event_type, origin_name, origin_lat, origin_lon,
                     dest_name, dest_lat, dest_lon, azimuth, line_text)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    ev["post_id"], ev["channel"], ev["url"], ev["published_at"], ev["event_type"],
                    ev["origin_name"], ev["origin_lat"], ev["origin_lon"],
                    ev["dest_name"], ev["dest_lat"], ev["dest_lon"],
                    ev["azimuth"], ev["line_text"]
                ))
                new_events += 1

    conn.commit()
    conn.close()
    rebuild_incidents()
    return {"channels_checked": len(enabled_channels), "new_posts": new_posts, "new_events": new_events, "errors": errors}


def fetch_nasa_firms(window: str = "24h") -> dict:
    init_db()
    feeds = FIRMS_WINDOW_FEEDS.get(window, FIRMS_WINDOW_FEEDS["24h"])
    total_loaded = 0
    errors = []

    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM nasa_fires")

    frames = []
    for sat_name, url in feeds:
        try:
            r = requests.get(url, timeout=25)
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text))
            df["sat_label"] = sat_name
            frames.append(df)
            print(f"[NASA FIRMS {window}] {sat_name}: downloaded {len(df)} rows")
        except Exception as exc:
            errors.append(f"{sat_name}: {exc}")

    if frames:
        all_df = pd.concat(frames, ignore_index=True)
        box_df = all_df[
            (all_df["latitude"] >= 43.0) & (all_df["latitude"] <= 62.0) &
            (all_df["longitude"] >= 27.0) & (all_df["longitude"] <= 58.0) &
            (all_df["confidence"].astype(str).str.lower() != "l")
        ].copy()

        max_rows = 800 if window == "7d" else 500
        box_df = box_df.sort_values("frp", ascending=False).head(max_rows)

        rows_to_insert = []
        for _, row in box_df.iterrows():
            lat = round(float(row["latitude"]), 5)
            lon = round(float(row["longitude"]), 5)
            acq_t = str(int(row["acq_time"])).zfill(4) if pd.notna(row.get("acq_time")) else "0000"
            acq_dt = f"{row['acq_date']} {acq_t[:2]}:{acq_t[2:]} UTC"
            city, d_km = nearest_city(lat, lon)
            fid = hashlib.md5(f"{row['sat_label']}_{lat}_{lon}_{acq_dt}".encode()).hexdigest()[:14]
            rows_to_insert.append((
                fid, row["sat_label"], lat, lon,
                round(float(row.get("bright_ti4", 0)), 1),
                round(float(row.get("frp", 0)), 1),
                str(row.get("confidence", "n")),
                acq_dt, city, d_km,
            ))

        conn.executemany("""
            INSERT OR IGNORE INTO nasa_fires
            (fire_id, satellite, lat, lon, brightness, frp, confidence, acq_datetime, nearest_city, dist_to_city_km)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, rows_to_insert)
        total_loaded = len(rows_to_insert)
        print(f"[NASA FIRMS {window}] Filtered to region: {total_loaded} detections stored")

    conn.commit()
    conn.close()
    rebuild_incidents()
    return {"loaded": total_loaded, "window": window, "errors": errors}


def search_sentinel2(lat: float, lon: float, radius_km: float = 1.5) -> list[dict]:
    """Query Element 84 STAC and build 1024x1024 True-Color & SWIR Fire TiTiler crop URLs."""
    end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(days=45)

    d_lat = radius_km / 111.32
    d_lon = radius_km / (111.32 * max(0.2, math.cos(math.radians(lat))))
    minx, miny = round(lon - d_lon, 5), round(lat - d_lat, 5)
    maxx, maxy = round(lon + d_lon, 5), round(lat + d_lat, 5)

    payload = {
        "collections": ["sentinel-2-l2a"],
        "bbox": [lon - 0.015, lat - 0.015, lon + 0.015, lat + 0.015],
        "datetime": f"{start_dt.strftime('%Y-%m-%dT%H:%M:%SZ')}/{end_dt.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "limit": 10,
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
    }
    try:
        r = requests.post("https://earth-search.aws.element84.com/v1/search", json=payload, timeout=12)
        r.raise_for_status()
        features = r.json().get("features", [])
        results = []
        for f in features:
            props = f.get("properties", {})
            assets = f.get("assets", {})
            visual_href = assets.get("visual", {}).get("href")
            thumb = (
                assets.get("thumbnail", {}).get("href")
                or assets.get("rendered_preview", {}).get("href")
            )
            self_href = next((lk["href"] for lk in f.get("links", []) if lk.get("rel") == "self"), None)
            if not self_href and f.get("id"):
                self_href = f"https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/{f.get('id')}"

            cropped_url = None
            diff_cog_url = None
            if visual_href:
                cropped_url = (
                    f"https://titiler.xyz/cog/bbox/{minx},{miny},{maxx},{maxy}/1024x1024.png"
                    f"?url={quote(visual_href, safe='')}&resampling=lanczos"
                )
                diff_cog_url = (
                    f"https://titiler.xyz/cog/bbox/{minx},{miny},{maxx},{maxy}/512x512.png"
                    f"?url={quote(visual_href, safe='')}&resampling=lanczos"
                )

            swir_url = None
            swir_diff_url = None
            if self_href:
                swir_url = (
                    f"https://titiler.xyz/stac/bbox/{minx},{miny},{maxx},{maxy}/1024x1024.png"
                    f"?url={quote(self_href, safe='')}&assets=swir22&assets=swir16&assets=red"
                    f"&rescale=0,3500&resampling=lanczos"
                )
                swir_diff_url = (
                    f"https://titiler.xyz/stac/bbox/{minx},{miny},{maxx},{maxy}/512x512.png"
                    f"?url={quote(self_href, safe='')}&assets=swir22&assets=swir16&assets=red"
                    f"&rescale=0,3500&resampling=lanczos"
                )

            results.append({
                "id": f.get("id"),
                "datetime": props.get("datetime", "")[:19].replace("T", " ") + " UTC",
                "cloud_cover": round(float(props.get("eo:cloud_cover", 0)), 1),
                "platform": props.get("platform", "sentinel-2"),
                "cropped_url": cropped_url,
                "swir_url": swir_url,
                "diff_cog_url": diff_cog_url,
                "swir_diff_url": swir_diff_url,
                "thumbnail": thumb,
                "bbox": [[miny, minx], [maxy, maxx]],
                "radius_km": radius_km,
            })
        return results
    except Exception as exc:
        print(f"[STAC] Sentinel-2 query error: {exc}")
        return []

def _latlon_to_tile(lat: float, lon: float, zoom: int) -> tuple[int, int]:
    lat_rad = math.radians(lat)
    n = 2.0 ** zoom
    xtile = int((lon + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xtile, ytile


def search_sentinel1_sar(lat: float, lon: float) -> list[dict]:
    """Query Microsoft Planetary Computer STAC for Sentinel-1 SAR (sees through clouds & night)."""
    end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(days=45)
    payload = {
        "collections": ["sentinel-1-rtc", "sentinel-1-grd"],
        "bbox": [lon - 0.02, lat - 0.02, lon + 0.02, lat + 0.02],
        "datetime": f"{start_dt.strftime('%Y-%m-%dT%H:%M:%SZ')}/{end_dt.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "limit": 8,
    }
    try:
        r = requests.post("https://planetarycomputer.microsoft.com/api/stac/v1/search", json=payload, timeout=12)
        r.raise_for_status()
        features = r.json().get("features", [])
        features.sort(key=lambda x: x.get("properties", {}).get("datetime", ""), reverse=True)

        zoom = 12
        tx, ty = _latlon_to_tile(lat, lon, zoom)
        results = []
        for f in features[:8]:
            props = f.get("properties", {})
            col = f.get("collection", "sentinel-1-rtc")
            item_id = f.get("id")
            assets = f.get("assets", {})
            rendered_preview = assets.get("rendered_preview", {}).get("href")

            if col == "sentinel-1-rtc":
                # Terrain-corrected gamma0 SAR backscatter: VV & VH composite or grayscale VV
                tile_url = (
                    f"https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x"
                    f"?collection={col}&item={item_id}&assets=vv&rescale=0,0.35"
                )
                zoomed_preview = (
                    f"https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/WebMercatorQuad/{zoom}/{tx}/{ty}@2x"
                    f"?collection={col}&item={item_id}&assets=vv&rescale=0,0.35"
                )
            else:
                tile_url = (
                    f"https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x"
                    f"?collection={col}&item={item_id}&assets=vv&rescale=0,600"
                )
                zoomed_preview = (
                    f"https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/WebMercatorQuad/{zoom}/{tx}/{ty}@2x"
                    f"?collection={col}&item={item_id}&assets=vv&rescale=0,600"
                )

            results.append({
                "id": item_id,
                "collection": col,
                "datetime": props.get("datetime", "")[:19].replace("T", " ") + " UTC",
                "platform": props.get("platform", "sentinel-1"),
                "orbit": props.get("sat:orbit_state", ""),
                "tile_url": tile_url,
                "zoomed_preview": zoomed_preview,
                "fallback_preview": rendered_preview,
            })
        return results
    except Exception as exc:
        print(f"[SAR] Sentinel-1 query error: {exc}")
        return []

def compute_satellite_diff(before_url: str, after_url: str) -> dict:
    """Compute per-pixel change detection mask between Before and After satellite crops."""
    if not HAS_PIL:
        return {"error": "Не встановлено бібліотеку Pillow (виконайте: pip install pillow)"}
    try:
        r1 = requests.get(before_url, timeout=22)
        r1.raise_for_status()
        r2 = requests.get(after_url, timeout=22)
        r2.raise_for_status()

        img_b = Image.open(io.BytesIO(r1.content)).convert("RGB")
        img_a = Image.open(io.BytesIO(r2.content)).convert("RGB")
        if img_b.size != img_a.size:
            img_b = img_b.resize(img_a.size, Image.Resampling.BILINEAR)

        arr_b = np.asarray(img_b, dtype=np.float32)
        arr_a = np.asarray(img_a, dtype=np.float32)

        # Positive brightness/thermal spike (new fire, smoke plume, bright debris)
        lum_b = arr_b.mean(axis=2)
        lum_a = arr_a.mean(axis=2)
        red_boost = (arr_a[:, :, 0] - arr_b[:, :, 0])

        hot_mask = (red_boost > 42.0) & ((lum_a - lum_b) > 25.0)
        # Negative darkening (new burn scar, crater, oil spill, dark soot)
        burn_mask = (lum_b - lum_a) > 38.0

        # Blend highlights cleanly onto the After image
        out = arr_a.copy()
        out[hot_mask] = out[hot_mask] * 0.35 + np.array([255.0, 45.0, 45.0]) * 0.65
        out[burn_mask] = out[burn_mask] * 0.40 + np.array([255.0, 195.0, 0.0]) * 0.60

        changed_pixels = int(np.sum(hot_mask | burn_mask))
        total_pixels = int(arr_a.shape[0] * arr_a.shape[1])
        change_pct = round((changed_pixels / max(1, total_pixels)) * 100.0, 2)

        out_img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
        buf = io.BytesIO()
        out_img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return {
            "diff_image": f"data:image/png;base64,{b64}",
            "change_pct": change_pct,
            "hot_pct": round((int(np.sum(hot_mask)) / max(1, total_pixels)) * 100.0, 2),
            "burn_pct": round((int(np.sum(burn_mask)) / max(1, total_pixels)) * 100.0, 2),
            "error": None,
        }
    except Exception as exc:
        print(f"[DIFF] Error: {exc}")
        return {"error": f"Помилка аналізу змін ({exc})"}


def inject_manual_text(text: str) -> int:
    init_db()
    now_iso = datetime.now(timezone.utc).isoformat()
    post_id = f"manual/{int(datetime.now().timestamp() * 1000)}"
    cat, rel_score, extracted = parse_post_lines(post_id, "manual_input", "#", now_iso, text, allow_online_geo=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        INSERT INTO raw_posts
        (post_id, channel, url, published_at, text, views, category, relevance_score, matched_count)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (post_id, "manual_input", "#", now_iso, text, "", cat, rel_score, len(extracted)))
    for ev in extracted:
        conn.execute("""
            INSERT INTO extracted_events
            (post_id, channel, url, published_at, event_type, origin_name, origin_lat, origin_lon,
             dest_name, dest_lat, dest_lon, azimuth, line_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            ev["post_id"], ev["channel"], ev["url"], ev["published_at"], ev["event_type"],
            ev["origin_name"], ev["origin_lat"], ev["origin_lon"],
            ev["dest_name"], ev["dest_lat"], ev["dest_lon"],
            ev["azimuth"], ev["line_text"]
        ))
    conn.commit()
    conn.close()
    rebuild_incidents()
    return len(extracted)


def load_demo_archive():
    samples = [
        ("msk_alert/demo_1", "msk_alert", -145, "Опасность БПЛА над Брянском, летит в сторону Калуги."),
        ("osint_ru/demo_2", "osint_monitor", -65, "В Наро-Фоминск летят БПЛА со стороны Калуги!"),
        ("msk_alert/demo_3", "msk_alert", -63, "БПЛА над Калугой курсом на Москву."),
        ("osint_ru/demo_4", "osint_monitor", -18, "В Подольске и Домодедово работает ПВО по беспилотникам!"),
        ("voronezh_ch/demo_5", "voronezh_alert", -55, "БПЛА над Воронежем курсом на Липецк."),
        ("lipetsk_ch/demo_6", "lipetsk_alert", -12, "Беспилотники замечены над Липецком, курс на север в сторону Рязани."),
        ("saratov_ch/demo_7", "saratov_live", -8, "Взрывы и пожар в районе Саратова и Энгельса."),
        ("saratov_ch/demo_8", "engels_news", -6, "Сильный пожар после прилета в районе Энгельса."),
        ("msk_alert/demo_spam", "msk_alert", -5, "Скидка 30% на курс по крипте! Подписаться erid: 2VtzqX"),
        ("msk_alert/demo_sum", "msk_alert", -3, "Дежурными средствами ПВО за ночь уничтожены 28 БПЛА над Брянской и Курской областями."),
    ]
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM raw_posts WHERE post_id LIKE '%/demo_%'")
    conn.execute("DELETE FROM extracted_events WHERE post_id LIKE '%/demo_%'")

    now = datetime.now(timezone.utc)
    for pid, ch, offset_m, txt in samples:
        dt_iso = (now + timedelta(minutes=offset_m)).isoformat()
        cat, rel_score, extracted = parse_post_lines(pid, ch, f"https://t.me/{pid}", dt_iso, txt)
        conn.execute("""
            INSERT INTO raw_posts
            (post_id, channel, url, published_at, text, views, category, relevance_score, matched_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (pid, ch, f"https://t.me/{pid}", dt_iso, txt, "demo", cat, rel_score, len(extracted)))
        for ev in extracted:
            conn.execute("""
                INSERT INTO extracted_events
                (post_id, channel, url, published_at, event_type, origin_name, origin_lat, origin_lon,
                 dest_name, dest_lat, dest_lon, azimuth, line_text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                ev["post_id"], ev["channel"], ev["url"], ev["published_at"], ev["event_type"],
                ev["origin_name"], ev["origin_lat"], ev["origin_lon"],
                ev["dest_name"], ev["dest_lat"], ev["dest_lon"],
                ev["azimuth"], ev["line_text"]
            ))
    conn.commit()
    conn.close()
    rebuild_incidents()


def clear_all_events():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM raw_posts")
    conn.execute("DELETE FROM extracted_events")
    conn.execute("DELETE FROM nasa_fires")
    conn.execute("DELETE FROM incidents")
    conn.commit()
    conn.close()


def rebuild_incidents(hours_back: int = 48):
    """Build high-confidence (>= 80%) Incidents from POI+NASA, TG+NASA, and multi-channel TG."""
    def _dms_to_deg(vals, ref) -> float | None:
        try:
            def to_f(v):
                return float(v[0]) / float(v[1]) if isinstance(v, tuple) else float(v)
            d = to_f(vals[0]) + to_f(vals[1]) / 60.0 + to_f(vals[2]) / 3600.0
            ref_s = ref.decode() if isinstance(ref, bytes) else str(ref)
            if ref_s.upper() in ("S", "W"):
                d = -d
            return round(d, 6)
        except Exception:
            return None
    
    
    def extract_exif_metadata(image_bytes: bytes) -> dict:
        """Extract GPS coordinates, camera model, and capture time from uncompressed photo EXIF."""
        res = {"exif_lat": None, "exif_lon": None, "camera_model": "", "captured_at": ""}
        if not HAS_PIL:
            return res
        try:
            img = Image.open(io.BytesIO(image_bytes))
            exif = img.getexif()
            if not exif:
                return res
    
            make = str(exif.get(271, "") or "").strip()
            model = str(exif.get(272, "") or "").strip()
            res["camera_model"] = f"{make} {model}".strip()
    
            if hasattr(exif, "get_ifd"):
                exif_ifd = exif.get_ifd(0x8769) or {}
                res["captured_at"] = str(exif_ifd.get(36867) or exif.get(306) or "")
                gps = exif.get_ifd(0x8825) or {}
                if 2 in gps and 4 in gps:
                    res["exif_lat"] = _dms_to_deg(gps[2], gps.get(1, "N"))
                    res["exif_lon"] = _dms_to_deg(gps[4], gps.get(3, "E"))
        except Exception as exc:
            print(f"[EXIF] Parse error: {exc}")
        return res
    
    
    def save_uploaded_media(incident_id: int, filename: str, file_bytes: bytes, caption: str = "", source_type: str = "PHOTO_UPLOAD") -> dict:
        """Save uploaded photo (or future Telethon media), extract EXIF GPS, and attach to Incident."""
        init_db()
        safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", filename or "image.jpg")
        stored_name = f"inc{incident_id}_{int(datetime.now().timestamp() * 1000)}_{safe_name}"
        full_path = os.path.join(UPLOAD_DIR, stored_name)
        with open(full_path, "wb") as f:
            f.write(file_bytes)
    
        meta = extract_exif_metadata(file_bytes)
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        url_path = f"/uploads/{stored_name}"
    
        conn = sqlite3.connect(DB_PATH)
        conn.execute("""
            INSERT INTO media_attachments
            (incident_id, source_type, file_path, url, caption, exif_lat, exif_lon, camera_model, captured_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            incident_id, source_type, full_path, url_path, caption or filename,
            meta["exif_lat"], meta["exif_lon"], meta["camera_model"], meta["captured_at"], now_iso
        ))
        conn.commit()
        conn.close()
        return {"url": url_path, **meta}
    
    
    def attach_satellite_to_incident(incident_id: int, image_url: str, caption: str, source_type: str = "SENTINEL2") -> dict:
        """Persist a Sentinel-2 crop or Diff map directly as evidence inside an Incident."""
        init_db()
        stored_name = f"sat_{incident_id}_{int(datetime.now().timestamp() * 1000)}.png"
        full_path = os.path.join(UPLOAD_DIR, stored_name)
        final_url = image_url
        saved_path = ""
    
        try:
            if image_url.startswith("data:image/"):
                b64_part = image_url.split(",", 1)[1]
                with open(full_path, "wb") as f:
                    f.write(base64.b64decode(b64_part))
                final_url = f"/uploads/{stored_name}"
                saved_path = full_path
            elif image_url.startswith("http"):
                r = requests.get(image_url,  headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/128.0.0.0"}, 
                                 timeout=18)
                if r.ok and len(r.content) > 500:
                    with open(full_path, "wb") as f:
                        f.write(r.content)
                    final_url = f"/uploads/{stored_name}"
                    saved_path = full_path
        except Exception as exc:
            print(f"[MEDIA] Satellite download fallback to URL: {exc}")
    
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        conn = sqlite3.connect(DB_PATH)
        conn.execute("""
            INSERT INTO media_attachments
            (incident_id, source_type, file_path, url, caption, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (incident_id, source_type, saved_path, final_url, caption, now_iso))
        conn.commit()
        conn.close()
        return {"url": final_url}
    
    
    def delete_media(media_id: int):
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute("SELECT file_path FROM media_attachments WHERE id = ?", (media_id,)).fetchone()
        if row and row[0] and os.path.exists(row[0]):
            try:
                os.remove(row[0])
            except Exception:
                pass
        conn.execute("DELETE FROM media_attachments WHERE id = ?", (media_id,))
        conn.commit()
        conn.close()
    
    
    def get_wind_120m(lat: float, lon: float) -> dict:
        """Fetch 120m altitude wind from Open-Meteo (15-min grid cache, no API key)."""
        key = (round(lat * 2) / 2, round(lon * 2) / 2)
        now_ts = datetime.now(timezone.utc).timestamp()
        cached = _WIND_CACHE.get(key)
        if cached and (now_ts - cached["ts"]) < 900:
            return cached["data"]
    
        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
            f"&hourly=wind_speed_120m,wind_direction_120m&wind_speed_unit=kmh&forecast_days=1"
        )
        try:
            r = requests.get(url, timeout=3)
            r.raise_for_status()
            hourly = r.json().get("hourly", {})
            idx = min(datetime.now(timezone.utc).hour, len(hourly.get("wind_speed_120m", [0])) - 1)
            data = {
                "wind_kmh": round(float(hourly["wind_speed_120m"][idx] or 0), 1),
                "wind_from_deg": round(float(hourly["wind_direction_120m"][idx] or 0), 0),
            }
            _WIND_CACHE[key] = {"ts": now_ts, "data": data}
            return data
        except Exception:
            return {"wind_kmh": 0.0, "wind_from_deg": 0.0}
    state = get_fused_state(hours_back=hours_back, feed_filter="relevant", include_incidents=False)
    tg_objs = state["objects"]

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("DELETE FROM incidents WHERE status = 'NEW' AND incident_type != 'MANUAL'")

    fires = [dict(r) for r in conn.execute("SELECT * FROM nasa_fires").fetchall()]
    pois = [dict(r) for r in conn.execute("SELECT * FROM pois").fetchall()]
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def gather_all_tg_reports(center_lat: float, center_lon: float, city_name: str) -> list[dict]:
        collected = []
        seen_keys = set()
        for o in tg_objs:
            if o["origin_name"] == city_name or haversine_km(center_lat, center_lon, o["origin_lat"], o["origin_lon"]) <= 20.0:
                for rep in o["reports"]:
                    k = (rep["channel"], rep["text"])
                    if k not in seen_keys:
                        seen_keys.add(k)
                        collected.append({
                            "channel": rep["channel"], "time": rep["time"], "text": rep["text"],
                            "url": rep["url"], "event_type": o["event_type"],
                        })
        collected.sort(key=lambda x: x["time"], reverse=True)
        return collected

    def upsert_inc(
        key, title, itype, default_status, lat, lon, city, confidence,
        has_tg, has_nasa, frp_max, tg_sum, nasa_sum, tg_reports, nasa_points
    ):
        tg_json = json.dumps(tg_reports, ensure_ascii=False)
        nasa_json = json.dumps(nasa_points, ensure_ascii=False)
        existing = conn.execute("SELECT status FROM incidents WHERE inc_key = ?", (key,)).fetchone()
        if existing:
            status = existing["status"]
            if status == "NEW" and default_status == "CONFIRMED":
                status = "CONFIRMED"
            conn.execute("""
                UPDATE incidents SET
                title=?, incident_type=?, status=?, lat=?, lon=?, city_name=?, confidence=?,
                has_tg=?, has_nasa=?, frp_max=?, tg_summary=?, nasa_summary=?,
                tg_reports_json=?, nasa_points_json=?, updated_at=?
                WHERE inc_key=?
            """, (
                title, itype, status, lat, lon, city, confidence,
                has_tg, has_nasa, frp_max, tg_sum, nasa_sum, tg_json, nasa_json, now_iso, key
            ))
        else:
            conn.execute("""
                INSERT INTO incidents
                (inc_key, title, incident_type, status, lat, lon, city_name, confidence,
                 has_tg, has_nasa, frp_max, tg_summary, nasa_summary, tg_reports_json, nasa_points_json, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)
            """, (
                key, title, itype, default_status, lat, lon, city, confidence,
                has_tg, has_nasa, frp_max, tg_sum, nasa_sum, tg_json, nasa_json, now_iso
            ))

    matched_fire_ids = set()

    # 1. Priority: Strategic POI + NASA FIRMS thermal match (and optional TG confirmation)
    for poi in pois:
        poi_fires = [
            f for f in fires
            if haversine_km(poi["lat"], poi["lon"], f["lat"], f["lon"]) <= poi["radius_km"]
        ]
        if not poi_fires:
            continue
        for pf in poi_fires:
            matched_fire_ids.add(pf["fire_id"])

        top_f = max(poi_fires, key=lambda x: x["frp"])
        d_km = round(haversine_km(poi["lat"], poi["lon"], top_f["lat"], top_f["lon"]), 2)
        tg_reps = gather_all_tg_reports(poi["lat"], poi["lon"], poi["name"])
        has_tg = 1 if tg_reps else 0
        conf = 98 if has_tg else (95 if top_f["frp"] >= 20.0 else 88)

        nasa_txt = f"{len(poi_fires)} точок за {d_km} км від {poi['name']} (макс FRP {top_f['frp']} MW)"
        nasa_pts = [
            {
                "satellite": nf["satellite"], "frp": nf["frp"], "brightness": nf["brightness"],
                "acq_datetime": nf["acq_datetime"], "lat": nf["lat"], "lon": nf["lon"],
            }
            for nf in sorted(poi_fires, key=lambda x: x["frp"], reverse=True)
        ]
        upsert_inc(
            key=f"POI_NASA_{poi['poi_key']}",
            title=f"🏭 Об'єкт: {poi['name']} ({top_f['frp']} MW, {d_km} км)",
            itype="POI_THERMAL",
            default_status="CONFIRMED",
            lat=top_f["lat"],
            lon=top_f["lon"],
            city=f"{poi['name']} [{poi['category']}]",
            confidence=conf,
            has_tg=has_tg,
            has_nasa=1,
            frp_max=top_f["frp"],
            tg_sum=f"Зібрано {len(tg_reps)} постів TG поруч" if tg_reps else "Лише супутникова фіксація по POI",
            nasa_sum=nasa_txt,
            tg_reports=tg_reps,
            nasa_points=nasa_pts,
        )

    # 2. City-level TG + NASA FIRMS correlation & Multi-channel TG Strikes
    for obj in tg_objs:
        nearby_fires = [
            f for f in fires
            if f["fire_id"] not in matched_fire_ids
            and haversine_km(obj["origin_lat"], obj["origin_lon"], f["lat"], f["lon"]) <= 20.0
        ]
        all_reports = gather_all_tg_reports(obj["origin_lat"], obj["origin_lon"], obj["origin_name"])
        channels_cnt = len({r["channel"] for r in all_reports})
        tg_txt = f"Зібрано {len(all_reports)} постів з {channels_cnt} каналів"

        if nearby_fires:
            top_fire = max(nearby_fires, key=lambda x: x["frp"])
            for nf in nearby_fires:
                matched_fire_ids.add(nf["fire_id"])
            conf = 96 if obj["event_type"] in ("STRIKE", "MISSILE") else 91
            nasa_txt = f"{len(nearby_fires)} тепл. точок ({top_fire['satellite']}, макс FRP {top_fire['frp']} MW)"
            nasa_pts = [
                {
                    "satellite": nf["satellite"], "frp": nf["frp"], "brightness": nf["brightness"],
                    "acq_datetime": nf["acq_datetime"], "lat": nf["lat"], "lon": nf["lon"],
                }
                for nf in sorted(nearby_fires, key=lambda x: x["frp"], reverse=True)
            ]
            upsert_inc(
                key=f"TG_NASA_{obj['origin_name']}",
                title=f"Підтверджено: {obj['origin_name']} (TG + Супутник)",
                itype="CORRELATED_STRIKE",
                default_status="CONFIRMED",
                lat=top_fire["lat"],
                lon=top_fire["lon"],
                city=obj["origin_name"],
                confidence=conf,
                has_tg=1,
                has_nasa=1,
                frp_max=top_fire["frp"],
                tg_sum=tg_txt,
                nasa_sum=nasa_txt,
                tg_reports=all_reports,
                nasa_points=nasa_pts,
            )
        elif obj["event_type"] in ("STRIKE", "MISSILE") and channels_cnt >= 2:
            conf = min(96, 82 + (channels_cnt - 2) * 7)
            upsert_inc(
                key=f"TG_MULTI_{obj['origin_name']}",
                title=f"Багатоканальне підтвердження: {obj['origin_name']} ({channels_cnt} кан.)",
                itype="TG_STRIKE",
                default_status="CONFIRMED" if conf >= 90 else "NEW",
                lat=obj["origin_lat"],
                lon=obj["origin_lon"],
                city=obj["origin_name"],
                confidence=conf,
                has_tg=1,
                has_nasa=0,
                frp_max=0.0,
                tg_sum=tg_txt,
                nasa_sum="Очікує супутникового прольоту / підтвердження",
                tg_reports=all_reports,
                nasa_points=[],
            )

    # 3. Remaining extreme NASA anomalies near cities
    high_clusters = []
    for f in fires:
        if f["fire_id"] in matched_fire_ids or f["dist_to_city_km"] > 25.0:
            continue
        placed = False
        for cl in high_clusters:
            if haversine_km(f["lat"], f["lon"], cl[0]["lat"], cl[0]["lon"]) <= 3.0:
                cl.append(f)
                placed = True
                break
        if not placed:
            high_clusters.append([f])

    for cl in high_clusters:
        top_f = max(cl, key=lambda x: x["frp"])
        is_extreme_single = (top_f["confidence"].lower() == "h" and top_f["frp"] >= 35.0)
        is_dense_cluster = (len(cl) >= 3 and top_f["frp"] >= 20.0)
        if not (is_extreme_single or is_dense_cluster):
            continue

        conf = 89 if (top_f["frp"] >= 60.0 or len(cl) >= 4) else 83
        nasa_txt = (
            f"{len(cl)} точок біля {top_f['nearest_city']} (~{top_f['dist_to_city_km']} км, "
            f"макс FRP {top_f['frp']} MW, впевн. '{top_f['confidence']}')"
        )
        nasa_pts = [
            {
                "satellite": nf["satellite"], "frp": nf["frp"], "brightness": nf["brightness"],
                "acq_datetime": nf["acq_datetime"], "lat": nf["lat"], "lon": nf["lon"],
            }
            for nf in sorted(cl, key=lambda x: x["frp"], reverse=True)
        ]
        upsert_inc(
            key=f"NASA_HIGH_{top_f['nearest_city']}_{round(top_f['lat'], 2)}_{round(top_f['lon'], 2)}",
            title=f"Потужна аномалія біля {top_f['nearest_city']} ({top_f['frp']} MW)",
            itype="NASA_THERMAL",
            default_status="NEW",
            lat=top_f["lat"],
            lon=top_f["lon"],
            city=top_f["nearest_city"],
            confidence=conf,
            has_tg=0,
            has_nasa=1,
            frp_max=top_f["frp"],
            tg_sum="Поки не підтверджено Telegram-каналами",
            nasa_sum=nasa_txt,
            tg_reports=[],
            nasa_points=nasa_pts,
        )

    conn.commit()
    conn.close()


def create_manual_incident(title: str, lat: float, lon: float, notes: str = "") -> int:
    init_db()
    city, d_km = nearest_city(lat, lon)
    key = f"MANUAL_{int(datetime.now().timestamp() * 1000)}"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("""
        INSERT INTO incidents
        (inc_key, title, incident_type, status, lat, lon, city_name, confidence,
         has_tg, has_nasa, frp_max, tg_summary, nasa_summary, tg_reports_json, nasa_points_json, notes, updated_at)
        VALUES (?, ?, 'MANUAL', 'NEW', ?, ?, ?, 85, 0, 1, 0, '', ?, '[]', '[]', ?, ?)
    """, (key, title, lat, lon, f"{city} ({d_km} км)", f"Ручне виділення ({round(lat, 4)}, {round(lon, 4)})", notes, now_iso))
    inc_id = cur.lastrowid
    conn.commit()
    conn.close()
    return inc_id


def update_incident(inc_id: int, status: str, notes: str):
    conn = sqlite3.connect(DB_PATH)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    conn.execute("UPDATE incidents SET status = ?, notes = ?, updated_at = ? WHERE id = ?", (status, notes, now_iso, inc_id))
    conn.commit()
    conn.close()


def get_fused_state(hours_back: int = 48, feed_filter: str = "relevant", include_incidents: bool = True) -> dict:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    ev_rows = [dict(r) for r in conn.execute("SELECT * FROM extracted_events ORDER BY published_at DESC").fetchall()]

    if feed_filter == "relevant":
        posts_query = "SELECT * FROM raw_posts WHERE matched_count > 0 ORDER BY published_at DESC LIMIT 50"
    elif feed_filter == "alerts_plus_summary":
        posts_query = "SELECT * FROM raw_posts WHERE category != 'NOISE' ORDER BY published_at DESC LIMIT 50"
    else:
        posts_query = "SELECT * FROM raw_posts ORDER BY published_at DESC LIMIT 60"

    posts_rows = [dict(r) for r in conn.execute(posts_query).fetchall()]
    total_posts_cnt = conn.execute("SELECT COUNT(*) FROM raw_posts").fetchone()[0]
    filtered_out_cnt = conn.execute("SELECT COUNT(*) FROM raw_posts WHERE matched_count = 0").fetchone()[0]
    nasa_rows = [dict(r) for r in conn.execute("SELECT * FROM nasa_fires ORDER BY frp DESC LIMIT 500").fetchall()]
    poi_rows = [dict(r) for r in conn.execute("SELECT * FROM pois ORDER BY id ASC").fetchall()]
    inc_rows = (
        [dict(r) for r in conn.execute("SELECT * FROM incidents ORDER BY (has_tg + has_nasa) DESC, confidence DESC, id DESC").fetchall()]
        if include_incidents else []
    )
    media_rows = [dict(r) for r in conn.execute("SELECT * FROM media_attachments ORDER BY id DESC").fetchall()]
    conn.close()

    for inc in inc_rows:
     try:
         inc["tg_reports"] = json.loads(inc.pop("tg_reports_json", "[]") or "[]")
     except Exception:
         inc["tg_reports"] = []
     try:
         inc["nasa_points"] = json.loads(inc.pop("nasa_points_json", "[]") or "[]")
     except Exception:
         inc["nasa_points"] = []
     # IMPORTANT: must be indented INSIDE the for loop!
     inc["media"] = [m for m in media_rows if m["incident_id"] == inc["id"]]
     

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_back)

    def parse_dt(s: str) -> datetime:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return datetime.now(timezone.utc)

    filtered = [
        e for e in ev_rows
        if e["origin_lat"] is not None and parse_dt(e["published_at"]) >= cutoff
    ]

    fused_objects = []
    for ev in filtered:
        ev_dt = parse_dt(ev["published_at"])
        matched = None
        for obj in fused_objects:
            if obj["event_type"] != ev["event_type"]:
                continue
            obj_dt = parse_dt(obj["latest_at"])
            if abs((ev_dt - obj_dt).total_seconds()) <= 900:
                same_city = (ev["origin_name"] == obj["origin_name"])
                close_cross_channel = (
                    ev["channel"] not in obj["sources"]
                    and haversine_km(ev["origin_lat"], ev["origin_lon"], obj["origin_lat"], obj["origin_lon"]) <= 10.0
                )
                if same_city or close_cross_channel:
                    matched = obj
                    break
        if matched:
            matched["sources"].add(ev["channel"])
            dup_key = (ev["channel"], ev["line_text"])
            if not any((r["channel"], r["text"]) == dup_key for r in matched["reports"]):
                matched["reports"].append({
                    "channel": ev["channel"], "time": ev["published_at"], "text": ev["line_text"], "url": ev["url"],
                })
            if not matched["dest_lat"] and ev["dest_lat"]:
                matched["dest_name"] = ev["dest_name"]
                matched["dest_lat"] = ev["dest_lat"]
                matched["dest_lon"] = ev["dest_lon"]
                matched["azimuth"] = ev["azimuth"]
        else:
            fused_objects.append({
                "id": len(fused_objects) + 1,
                "event_type": ev["event_type"],
                "origin_name": ev["origin_name"],
                "origin_lat": ev["origin_lat"],
                "origin_lon": ev["origin_lon"],
                "dest_name": ev["dest_name"],
                "dest_lat": ev["dest_lat"],
                "dest_lon": ev["dest_lon"],
                "azimuth": ev["azimuth"],
                "latest_at": ev["published_at"],
                "sources": {ev["channel"]},
                "reports": [{
                    "channel": ev["channel"], "time": ev["published_at"], "text": ev["line_text"], "url": ev["url"],
                }],
            })

    for obj in fused_objects:
        obj["confirmations"] = len(obj["sources"])
        obj["sources"] = sorted(list(obj["sources"]))
        conf = 45 + min(35, (obj["confirmations"] - 1) * 25)
        if obj["dest_lat"]:
            conf += 15
        obj["confidence"] = min(98, conf)
        obj["eta_points"] = []
        obj["wind_info"] = None
        if obj["event_type"] in ("UAV", "MISSILE") and obj["azimuth"] is not None:
            w = get_wind_120m(obj["origin_lat"], obj["origin_lon"])
            # Meteorological wind_from -> direction wind is blowing toward
            wind_to_deg = (w["wind_from_deg"] + 180.0) % 360.0
            tailwind = w["wind_kmh"] * math.cos(math.radians(wind_to_deg - obj["azimuth"]))
            base_spd = 135.0 if obj["event_type"] == "UAV" else 800.0
            ground_spd = round(max(45.0, base_spd + tailwind), 0)
            steps = [15, 30, 45] if obj["event_type"] == "UAV" else [5, 10, 15]
            obj["wind_info"] = {
                "wind_kmh": w["wind_kmh"],
                "wind_from": w["wind_from_deg"],
                "tailwind_kmh": round(tailwind, 1),
                "ground_speed": ground_spd,
            }
            for mins in steps:
                dkm = ground_spd * (mins / 60.0)
                elat, elon = project_latlon(obj["origin_lat"], obj["origin_lon"], obj["azimuth"], dist_km=dkm)
                obj["eta_points"].append({"min": mins, "lat": elat, "lon": elon, "dist_km": round(dkm, 1)})

    stitched_tracks = []
    for threat_type in ("UAV", "MISSILE"):
        pts = sorted([o for o in fused_objects if o["event_type"] == threat_type], key=lambda x: x["latest_at"])
        used = set()
        min_spd, max_spd = (65.0, 260.0) if threat_type == "UAV" else (450.0, 1500.0)

        for i in range(len(pts)):
            if pts[i]["id"] in used:
                continue
            chain = [pts[i]]
            curr = pts[i]
            curr_az = curr["azimuth"]

            while True:
                best_j = None
                best_score = 1e9
                for j in range(len(pts)):
                    if pts[j]["id"] in used or pts[j]["id"] in {c["id"] for c in chain}:
                        continue
                    dt_min = (parse_dt(pts[j]["latest_at"]) - parse_dt(curr["latest_at"])).total_seconds() / 60.0
                    if not (5.0 <= dt_min <= 120.0):
                        continue
                    d_km = haversine_km(curr["origin_lat"], curr["origin_lon"], pts[j]["origin_lat"], pts[j]["origin_lon"])
                    if d_km < 25.0:
                        continue
                    implied_speed = d_km / (dt_min / 60.0)
                    if not (min_spd <= implied_speed <= max_spd):
                        continue

                    link_az = compute_azimuth(curr["origin_lat"], curr["origin_lon"], pts[j]["origin_lat"], pts[j]["origin_lon"])
                    if curr_az is not None and angle_diff_deg(curr_az, link_az) > 55.0:
                        continue

                    ang_penalty = angle_diff_deg(curr_az, link_az) if curr_az is not None else 20.0
                    score = d_km + ang_penalty * 2.0
                    if score < best_score:
                        best_score = score
                        best_j = j

                if best_j is None:
                    break
                nxt = pts[best_j]
                curr_az = nxt["azimuth"] if nxt["azimuth"] is not None else compute_azimuth(
                    curr["origin_lat"], curr["origin_lon"], nxt["origin_lat"], nxt["origin_lon"]
                )
                chain.append(nxt)
                curr = nxt

            if len(chain) >= 2:
                for c in chain:
                    used.add(c["id"])
                stitched_tracks.append({
                    "type": threat_type,
                    "label": " → ".join(c["origin_name"] for c in chain),
                    "coords": [[c["origin_lat"], c["origin_lon"]] for c in chain],
                })

    if filtered:
        df = pd.DataFrame(filtered)
        top_locations = df["origin_name"].value_counts().head(6).to_dict()
        by_type = df["event_type"].value_counts().to_dict()
    else:
        top_locations = {}
        by_type = {}

    return {
        "channels": get_channels_detailed(),
        "objects": fused_objects,
        "stitched_tracks": stitched_tracks,
        "nasa_fires": nasa_rows,
        "pois": poi_rows,
        "incidents": inc_rows,
        "raw_posts": posts_rows,
        "media_pins": [m for m in media_rows if m["exif_lat"] is not None and m["exif_lon"] is not None],
        "analytics": {
            "total_events": len(filtered),
            "dedup_objects": len(fused_objects),
            "total_posts": total_posts_cnt,
            "filtered_noise_posts": filtered_out_cnt,
            "nasa_count": len(nasa_rows),
            "poi_count": len(poi_rows),
            "incidents_count": len(inc_rows),
            "top_locations": top_locations,
            "by_type": by_type,
        },
    }


def export_events_df() -> pd.DataFrame:
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("SELECT * FROM incidents ORDER BY confidence DESC", conn)
    if df.empty:
        df = pd.read_sql_query("SELECT * FROM extracted_events ORDER BY published_at DESC", conn)
    conn.close()
    return df
