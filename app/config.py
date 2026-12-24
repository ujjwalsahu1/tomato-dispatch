import os
from dotenv import load_dotenv

load_dotenv(".env")
DB_PATH = os.getenv("DB_PATH", "data/tomato.db")
JWT_SECRET = os.getenv("JWT_SECRET", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
EVAL = os.getenv("ENABLE_EVAL") == "1"
RUN_WORKER = os.getenv("RUN_WORKER", "1") == "1"
RADIUS = float(os.getenv("DISPATCH_RADIUS_KM", "5"))
SUPPORT_LIMIT = int(os.getenv("SUPPORT_PER_MINUTE", "30"))
FRESH_SECONDS = 60
OFFER_SECONDS = 30
MENU = {"THALI": 15000, "POHA": 5000, "CHAI": 2000,
        "BAATI": 19000, "KACHORI": 6500, "GATTE": 16000, "MIRCHI": 5500, "GHEWAR": 12000}


def validate():
    if len(JWT_SECRET) < 32 or not WEBHOOK_SECRET or JWT_SECRET == WEBHOOK_SECRET:
        raise RuntimeError("Set separate JWT and webhook secrets. See scripts.init_env.")
    if not EVAL and WEBHOOK_SECRET == "whsec_aiopen_r2_test":
        raise RuntimeError("Replace the shared webhook key outside evaluation mode.")
    if not 0 < RADIUS <= 100 or SUPPORT_LIMIT < 1:
        raise RuntimeError("Invalid radius or rate limit")
