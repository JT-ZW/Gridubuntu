import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.mqtt.client import get_mqtt_client, set_message_callback
from app.mqtt.handlers import handle_telemetry
from app.tasks.offline_detector import start_scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting Grid Ubuntu EMS backend...")
    set_message_callback(handle_telemetry)
    try:
        get_mqtt_client()
    except Exception as exc:
        logger.warning(f"MQTT startup skipped: {exc}")
    scheduler = start_scheduler()
    yield
    # Shutdown
    scheduler.shutdown()
    logger.info("EMS backend shut down.")


app = FastAPI(
    title="Grid Ubuntu EMS",
    version="1.0.0",
    description="Energy Management System for Grid Ubuntu community microgrids.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api")


@app.get("/health")
def health():
    return {"status": "ok", "service": "gridubuntu-ems"}
