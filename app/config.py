"""Warehouse floor plan, robot fleet and alert thresholds.

The warehouse is fictional: a fulfilment centre of "PT Nusa Fulfilmen Cikarang" in the Jababeka
industrial estate, Cikarang (Kabupaten Bekasi, Jawa Barat), the logistics belt east of Jakarta.
Its 20 autonomous mobile robots (AMRs) are fictional models; every number is simulated.

The floor is a 48 m x 30 m grid (1 unit = 1 metre, origin at the top-left corner). Robots drive
along vertical aisles between rack rows and along three cross-aisles, bring totes from rack
locations to pick stations on the west wall, and charge at docks on the north wall.

Thresholds are operating assumptions, not a standard: battery limits follow common lithium AMR
practice (charge before 20-25 %, avoid deep discharge below 10 %), and stuck/backlog limits are
set per site. Tune them for your own fleet before relying on the alerts.
"""
import os
from datetime import timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("RF_DB", ROOT / "data" / "fleet.db"))

WIB = timezone(timedelta(hours=7))

SITE = {
    "name": "PT Nusa Fulfilmen Cikarang",
    "note": "fictional warehouse, simulated data",
    "site": "Kawasan Industri Jababeka, Cikarang, Kabupaten Bekasi, Jawa Barat",
    "lat": -6.296, "lon": 107.153,
}

# ---- floor plan (metres) ------------------------------------------------
FLOOR = {"width": 48, "height": 30}
AISLES_X = [6 + 4 * k for k in range(11)]          # vertical aisle centre lines
CROSS_AISLES_Y = [2, 15, 28]                       # horizontal aisles
HIGHWAY_X = 3                                      # open lane along the pick stations
RACK_ZONES_Y = [(4, 13), (17, 26)]                 # racks run between these y values
RACKS = [{"id": f"R{k + 1:02d}{'AB'[z]}", "x": 7 + 4 * k, "y": y0, "w": 2, "h": y1 - y0}
         for k in range(10) for z, (y0, y1) in enumerate(RACK_ZONES_Y)]
STATIONS = [{"id": f"PS-{i + 1}", "x": 1.0, "y": y, "dock": [HIGHWAY_X, y]} for i, y in enumerate([6, 12, 18, 24])]
DOCKS = [{"id": f"CD-{i + 1}", "x": x, "y": 0.4, "dock": [x, 1]} for i, x in enumerate([28, 31, 34, 37, 40, 43])]

# ---- fleet ----------------------------------------------------------------
# Fictional robot models. speed in m/s, drain in % battery per minute by state.
MODELS = {
    "Kancil-L": {"en": "Light tote AMR", "id": "AMR tote ringan", "speed": 1.2, "payload_kg": 100},
    "Badak-H": {"en": "Heavy shelf AMR", "id": "AMR rak berat", "speed": 0.9, "payload_kg": 600},
}
ROBOTS = [{"id": f"AMR-{n:02d}", "model": "Badak-H" if n % 4 == 0 else "Kancil-L",
           "battery_health": 0.45 if n in (7, 15) else 1.0} for n in range(1, 21)]
ROBOT_IDS = {r["id"] for r in ROBOTS}

STATES = {
    "idle": {"en": "Idle", "id": "Menganggur", "color": "#8a8f98"},
    "moving": {"en": "Moving", "id": "Bergerak", "color": "#2563eb"},
    "picking": {"en": "Picking", "id": "Mengambil", "color": "#1f9d6b"},
    "charging": {"en": "Charging", "id": "Mengisi daya", "color": "#d98a00"},
    "error": {"en": "Error", "id": "Galat", "color": "#c8102e"},
}
BUSY_STATES = {"moving", "picking"}

ERROR_CODES = {
    "E-OBST": {"en": "Path blocked by an obstacle", "id": "Jalur terhalang rintangan"},
    "E-LOC": {"en": "Localisation lost", "id": "Kehilangan lokalisasi"},
    "E-ESTOP": {"en": "Emergency stop pressed", "id": "Tombol henti darurat ditekan"},
    "E-BUMP": {"en": "Bumper contact", "id": "Bumper tersentuh"},
    "E-DRV": {"en": "Drive motor overcurrent", "id": "Arus lebih motor penggerak"},
}

TASK_KINDS = {
    "pick": {"en": "Pick to station", "id": "Ambil ke stasiun"},
    "replenish": {"en": "Return to rack", "id": "Kembalikan ke rak"},
}

# ---- thresholds (operating assumptions, see module docstring) -------------
LOW_BATTERY = float(os.environ.get("RF_LOW_BATTERY", "20"))        # % : alert
CRITICAL_BATTERY = 10.0                                            # % : high severity
CHARGE_AT = 25.0                                                   # % : go to a dock when idle
CHARGE_UNTIL = 95.0                                                # % : leave the dock
STUCK_MINUTES = float(os.environ.get("RF_STUCK_MINUTES", "3"))     # moving but not moving
QUEUE_LIMIT = int(os.environ.get("RF_QUEUE_LIMIT", "30"))          # tasks waiting
QUEUE_WAIT_MINUTES = float(os.environ.get("RF_QUEUE_WAIT", "10"))  # oldest task waiting
