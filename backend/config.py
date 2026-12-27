import os
from dotenv import load_dotenv

load_dotenv()

TMS_BASE = "https://d2fx6o52qv8n2b.cloudfront.net"
TMS_KEY = os.getenv("TMS_KEY", "")          # set after POST /v1/sandbox/tenants
OPENAI_KEY = os.getenv("OPENAI_API_KEY", "")
MODEL = os.getenv("MODEL", "gpt-4o-mini")

REMINDER_AFTER_MINUTES = 30
MAX_TURNS = 6
