import io
import json
from contextlib import asynccontextmanager
from fastapi.staticfiles import StaticFiles
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
import asyncio
from datetime import datetime, timezone

import osint_engine as eng


class ChannelPayload(BaseModel):
    channel: str
    note: str = ""


class ChannelConfigItem(BaseModel):
    username: str
    enabled: bool = True
    note: str = ""


class SaveChannelsPayload(BaseModel):
    channels: list[ChannelConfigItem]


class TextPayload(BaseModel):
    text: str


class CreateIncidentPayload(BaseModel):
    title: str
    lat: float
    lon: float
    notes: str = ""


class UpdateIncidentPayload(BaseModel):
    status: str
    notes: str


class CreatePoiPayload(BaseModel):
    name: str
    category: str = "REFINERY"
    lat: float
    lon: float
    radius_km: float = 2.5


class OverpassPayload(BaseModel):
    lat: float
    lon: float
    radius_km: float = 15.0


class DiffPayload(BaseModel):
    before_url: str
    after_url: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(eng.init_db)
    await asyncio.to_thread(eng.reparse_existing_posts)
    await asyncio.to_thread(eng.refresh_from_telegram)
    SCHEDULER["last_tg_run"] = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    task = asyncio.create_task(scheduler_loop())
    yield
    task.cancel()


SCHEDULER = {
    "enabled": True,
    "tg_interval_min": 3,
    "nasa_interval_min": 30,
    "nasa_window": "24h",
    "last_tg_run": "—",
    "last_nasa_run": "—",
    "running_now": False,
}


async def scheduler_loop():
    """Background async loop that periodically refreshes Telegram and NASA FIRMS."""
    tg_elapsed = 0
    nasa_elapsed = 0
    while True:
        await asyncio.sleep(30)
        if not SCHEDULER["enabled"]:
            continue
        tg_elapsed += 30
        nasa_elapsed += 30

        try:
            if tg_elapsed >= SCHEDULER["tg_interval_min"] * 60:
                tg_elapsed = 0
                SCHEDULER["running_now"] = True
                await asyncio.to_thread(eng.refresh_from_telegram)
                SCHEDULER["last_tg_run"] = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")

            if nasa_elapsed >= SCHEDULER["nasa_interval_min"] * 60:
                nasa_elapsed = 0
                SCHEDULER["running_now"] = True
                await asyncio.to_thread(eng.fetch_nasa_firms, SCHEDULER["nasa_window"])
                SCHEDULER["last_nasa_run"] = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
        except Exception as exc:
            print(f"[SCHEDULER] Error: {exc}")
        finally:
            SCHEDULER["running_now"] = False
            

app = FastAPI(title="Air-OSINT & Satellite Fusion v4.0", lifespan=lifespan)
app.mount("/uploads", StaticFiles(directory=eng.UPLOAD_DIR), name="uploads")


@app.get("/")
def serve_ui():
    return FileResponse("index.html")


@app.get("/api/state")
def api_state(hours: int = 48, feed_filter: str = "relevant"):
    return eng.get_fused_state(hours_back=hours, feed_filter=feed_filter)


@app.post("/api/fetch")
def api_fetch(hours: int = 48, feed_filter: str = "relevant"):
    report = eng.refresh_from_telegram()
    state = eng.get_fused_state(hours_back=hours, feed_filter=feed_filter)
    state["fetch_report"] = report
    return state


@app.post("/api/firms/fetch")
def api_fetch_firms(window: str = "24h", hours: int = 48, feed_filter: str = "relevant"):
    firms_rep = eng.fetch_nasa_firms(window=window)
    state = eng.get_fused_state(hours_back=hours, feed_filter=feed_filter)
    state["firms_report"] = firms_rep
    return state


@app.get("/api/satellite/sentinel")
def api_sentinel(lat: float, lon: float, radius_km: float = 1.5):
    scenes = eng.search_sentinel2(lat, lon, radius_km=radius_km)
    return {"scenes": scenes}


@app.post("/api/satellite/diff")
def api_satellite_diff(payload: DiffPayload):
    return eng.compute_satellite_diff(payload.before_url, payload.after_url)


@app.post("/api/pois/create")
def api_create_poi(payload: CreatePoiPayload):
    eng.create_poi(payload.name, payload.category, payload.lat, payload.lon, payload.radius_km)
    return eng.get_fused_state()


@app.delete("/api/pois/{poi_id}")
def api_delete_poi(poi_id: int):
    eng.delete_poi(poi_id)
    return eng.get_fused_state()


@app.post("/api/pois/overpass")
def api_overpass_pois(payload: OverpassPayload):
    rep = eng.fetch_overpass_pois(payload.lat, payload.lon, payload.radius_km)
    state = eng.get_fused_state()
    state["overpass_report"] = rep
    return state


@app.post("/api/incidents/create")
def api_create_incident(payload: CreateIncidentPayload):
    eng.create_manual_incident(payload.title, payload.lat, payload.lon, payload.notes)
    return eng.get_fused_state()


@app.patch("/api/incidents/{inc_id}")
def api_update_incident(inc_id: int, payload: UpdateIncidentPayload):
    eng.update_incident(inc_id, payload.status, payload.notes)
    return eng.get_fused_state()


@app.post("/api/channels")
def api_add_channel(payload: ChannelPayload):
    try:
        ch = eng.add_channel(payload.channel, payload.note)
        report = eng.refresh_from_telegram()
        state = eng.get_fused_state()
        state["added"] = ch
        state["fetch_report"] = report
        return state
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/channels/save")
def api_save_channels(payload: SaveChannelsPayload):
    eng.save_channels_config([c.model_dump() for c in payload.channels])
    eng.refresh_from_telegram()
    return eng.get_fused_state()


@app.delete("/api/channels/{username}")
def api_del_channel(username: str):
    eng.remove_channel(username)
    return eng.get_fused_state()


@app.get("/api/channels/export")
def api_export_channels():
    channels = [
        {"username": c["username"], "enabled": bool(c["enabled"]), "note": c["note"]}
        for c in eng.get_channels_detailed()
    ]
    data = json.dumps(channels, ensure_ascii=False, indent=2).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=tg_channels_config.json"},
    )


@app.post("/api/channels/import")
def api_import_channels(payload: SaveChannelsPayload):
    eng.save_channels_config([c.model_dump() for c in payload.channels])
    eng.refresh_from_telegram()
    return eng.get_fused_state()


@app.post("/api/manual")
def api_manual(payload: TextPayload):
    cnt = eng.inject_manual_text(payload.text)
    state = eng.get_fused_state()
    state["parsed_count"] = cnt
    return state


@app.post("/api/demo")
def api_demo():
    eng.load_demo_archive()
    return eng.get_fused_state()


@app.post("/api/clear")
def api_clear():
    eng.clear_all_events()
    return eng.get_fused_state()


@app.get("/api/export")
def api_export():
    df = eng.export_events_df()
    buf = io.BytesIO()
    try:
        df.to_excel(buf, index=False, engine="openpyxl")
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=osint_incidents_report.xlsx"},
        )
    except Exception:
        csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
        return StreamingResponse(
            io.BytesIO(csv_bytes),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=osint_incidents_report.csv"},
        )

class AttachSatPayload(BaseModel):
    image_url: str
    caption: str = ""
    source_type: str = "SENTINEL2"


@app.post("/api/incidents/{inc_id}/upload")
async def api_upload_media(inc_id: int, file: UploadFile = File(...), caption: str = Form("")):
    content = await file.read()
    res = eng.save_uploaded_media(inc_id, file.filename, content, caption)
    state = eng.get_fused_state()
    state["uploaded_media"] = res
    return state


@app.post("/api/incidents/{inc_id}/attach_satellite")
def api_attach_sat(inc_id: int, payload: AttachSatPayload):
    eng.attach_satellite_to_incident(inc_id, payload.image_url, payload.caption, payload.source_type)
    return eng.get_fused_state()


@app.delete("/api/media/{media_id}")
def api_delete_media(media_id: int):
    eng.delete_media(media_id)
    return eng.get_fused_state()


class SchedulerConfig(BaseModel):
    enabled: bool = True
    tg_interval_min: int = 3
    nasa_interval_min: int = 30
    nasa_window: str = "24h"


@app.get("/api/satellite/sar")
def api_sentinel_sar(lat: float, lon: float):
    scenes = eng.search_sentinel1_sar(lat, lon)
    return {"scenes": scenes}


@app.get("/api/scheduler")
def api_get_scheduler():
    return SCHEDULER


@app.post("/api/scheduler")
def api_set_scheduler(cfg: SchedulerConfig):
    SCHEDULER["enabled"] = cfg.enabled
    SCHEDULER["tg_interval_min"] = max(1, cfg.tg_interval_min)
    SCHEDULER["nasa_interval_min"] = max(5, cfg.nasa_interval_min)
    SCHEDULER["nasa_window"] = cfg.nasa_window
    return SCHEDULER

if __name__ == "__main__":
    print("Air-OSINT & Satellite Fusion v4.0 -> http://127.0.0.1:8000")
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False, ws="none")