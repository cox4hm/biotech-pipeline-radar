"""Settings read from environment variables (see .env.example)."""
import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://biotech:biotech@localhost:5432/biotech_radar"
)
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
CTGOV_BASE = os.environ.get("CTGOV_BASE", "https://clinicaltrials.gov/api/v2")
OPENFDA_BASE = os.environ.get("OPENFDA_BASE", "https://api.fda.gov")
OPENFDA_API_KEY = os.environ.get("OPENFDA_API_KEY", "")   # optional: raises the daily limit
REQUEST_PAUSE_SECONDS = float(os.environ.get("REQUEST_PAUSE_SECONDS", "0.5"))
SCHEDULE_AT = os.environ.get("SCHEDULE_AT", "07:10")
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
# Quick start: the very first load pulls only new-medicine trials (a few minutes), and the
# full download of every study follows right after. Handy for anyone trying the project out.
QUICK_START = os.environ.get("QUICK_START", "1") not in ("0", "false", "no", "")
# Optional: link to your portfolio site, shown in the page footer
PORTFOLIO_URL = os.environ.get("PORTFOLIO_URL", "https://cox4hm.github.io/")
SOURCE_URL = os.environ.get("SOURCE_URL", "https://github.com/cox4hm/biotech-pipeline-radar")      # e.g. https://github.com/you/biotech-pipeline-radar
