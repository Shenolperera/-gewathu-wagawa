
# -*- coding: utf-8 -*-
"""
Module A: City Farm Management Software (Final 2026)

Features:
- Local web server (Flask) with automatic startup.
- Multitasking background loop:
    * Sensor monitoring
    * Daily counter update at midnight
    * Nextion display synchronization
- Event logging with initiator identification:
    WEB, DISPLAY, AUTO, ALARM
- CSV/XLSX event log export.
- Dual pump protection:
    Low water level OR water level sensor failure.
- Automatic nutrient solution mixing algorithm:
    Close valves -> Start pump -> Adjust pH ->
    Add A and B equally with a 30-second interval -> Waiting.
- Separate lighting control for three growing tiers.

Testing Procedure:
1. Start:
   python3 app.py
   Open http://localhost:5000 from a PC or smartphone.

2. Pump Protection:
   Click "Simulate: Low Water Level" or "Sensor Failure".
   The pump should automatically turn OFF.

3. Automatic Mixing:
   Set minimum/maximum pH and A/B volumes.
   Click "Mix Solution".
   Check the event log and verify the final "Waiting" status.

4. Event Log:
   Filter events by initiator and export as CSV/XLSX.
"""

import csv
import io
import json
import os
import threading
import time
from datetime import datetime
from flask import Flask, jsonify, render_template, request, send_file

try:
    import serial
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

try:
    import openpyxl
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False


app = Flask(__name__)

STATE_FILE = "system_state.json"
LOG_FILE = "events_log.csv"

SERIAL_PORT = "/dev/ttyS0"  # Change to COM3 or /dev/ttyUSB0 when connecting Nextion
SERIAL_BAUD = 9600


# Initial system state
default_state = {
    "farm_name": "City Farm No. 1",
    "farm_number": "FM-01",
    "developer": "Developer",
    "mode": "AUTO",  # AUTO | MANUAL | DRAIN | TEST | WAIT_FEED
    "status_text": "Automatic Mode",

    "day_counter": 1,  # 0..100
    "last_midnight_date": datetime.now().strftime("%d.%m.%Y"),

    "culture": "Leaf Lettuce",
    "week": 1,

    "cycle_day_night": "Day (Lighting ON)",

    "nextion_connected": True,
    "last_nextion_ping": time.time(),

    "sensors": {
        "temp": 22.0,
        "hum": 65.0,
        "co2": 800,
        "ph": 5.8,
        "ec": 1.4,
        "water_temp": 20.5,

        "water_level": 1,  # 0 - Low, 1 - Normal, 2 - Overflow
        "level_sensor_ok": True
    },

    "limits": {
        "temp_min": 18.0,
        "temp_max": 25.0,

        "hum_min": 55.0,
        "hum_max": 75.0,

        "co2_min": 600,
        "co2_max": 1200,

        "ph_min": 5.5,
        "ph_max": 6.2,

        "ec_min": 1.2,
        "ec_max": 1.8,

        "water_temp_min": 18.0,
        "water_temp_max": 23.0
    },

    "mix_params": {
        "ph_target_min": 5.6,
        "ph_target_max": 6.0,

        "dose_a_ml": 15.0,
        "dose_b_ml": 15.0
    },

    "relays": {
        "main_pump": False,

        "valve_in": False,
        "valve_drain": False,

        "light_tier1": False,  # Bottom tier
        "light_tier2": False,  # Middle tier
        "light_tier3": False,  # Top tier

        "dose_ph_up": False,
        "dose_ph_down": False,

        "dose_a": False,
        "dose_b": False
    },

    "manual_events": {
        "pump_on": "08:00",
        "pump_off": "20:00",

        "light_on": "06:00",
        "light_off": "22:00"
    },

    "tech_card": {
        "Leaf Lettuce": {
            "1": {
                "temp": [20, 23],
                "hum": [60, 75],
                "co2": [600, 900],
                "ph": [5.5, 6.0],
                "ec": [1.0, 1.3],
                "light_h": 16,
                "pump_min": 15
            },

            "2": {
                "temp": [19, 23],
                "hum": [60, 70],
                "co2": [700, 1000],
                "ph": [5.6, 6.1],
                "ec": [1.3, 1.6],
                "light_h": 16,
                "pump_min": 20
            },

            "3": {
                "temp": [18, 22],
                "hum": [55, 70],
                "co2": [800, 1100],
                "ph": [5.7, 6.2],
                "ec": [1.5, 1.8],
                "light_h": 16,
                "pump_min": 20
            },

            "4": {
                "temp": [18, 21],
                "hum": [55, 65],
                "co2": [800, 1200],
                "ph": [5.7, 6.2],
                "ec": [1.6, 1.9],
                "light_h": 16,
                "pump_min": 25
            }
        }
    },

    "alarms": []
}


state_lock = threading.Lock()
ser = None


def load_state():
    """Load the saved system state from the JSON file."""

    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                default_state.update(saved)
        except Exception:
            pass

    return default_state


def save_state():
    """Save the current system state to the JSON file."""

    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


state = load_state()


def init_log():
    """Initialize the event log CSV file."""

    if not os.path.exists(LOG_FILE):
        with open(LOG_FILE, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow([
                "Date",
                "Time",
                "Type",
                "Initiator",
                "Event"
            ])


def log_event(event_type: str, initiator: str, description: str):
    """Record an event in the log and save it to disk."""

    init_log()
    now = datetime.now()

    row = [
        now.strftime("%d.%m.%Y"),
        now.strftime("%H:%M:%S"),
        event_type,
        initiator,
        description
    ]

    with open(LOG_FILE, "a", newline="", encoding="utf-8-sig") as f:
        csv.writer(f, delimiter=";").writerow(row)


def send_nextion(cmd: str):
    """
    Send a command to the Nextion touchscreen display.
    Each command ends with 0xFF 0xFF 0xFF.
    """

    global ser

    if ser and ser.is_open:
        try:
            ser.write(
                cmd.encode("cp1251", errors="ignore")
                + b"\xff\xff\xff"
            )
        except Exception:
            pass


def check_alarms_and_safety():
    """
    Check sensor abnormalities and provide dual protection
    against dry running of the main pump.
    """

    alarms = []

    s = state["sensors"]
    lim = state["limits"]

    # Dual pump protection:
    # Low water level OR water level sensor failure.
    if s["water_level"] == 0 or not s["level_sensor_ok"]:

        reason = (
            "Low nutrient solution level!"
            if s["water_level"] == 0
            else "Nutrient solution level sensor failure!"
        )

        alarms.append(f"PUMP EMERGENCY: {reason}")

        if state["relays"]["main_pump"]:
            state["relays"]["main_pump"] = False

            log_event(
                "ALARM",
                "AUTO",
                f"Pump blocked: {reason}"
            )

    elif s["water_level"] == 2:
        alarms.append(
            "WARNING: Nutrient solution tank overflow!"
        )

    # Air temperature monitoring
    if not (lim["temp_min"] <= s["temp"] <= lim["temp_max"]):
        alarms.append(
            f"Air temperature out of range: {s['temp']} °C"
        )

    # Humidity monitoring
    if not (lim["hum_min"] <= s["hum"] <= lim["hum_max"]):
        alarms.append(
            f"Humidity out of range: {s['hum']} %"
        )

    # CO2 monitoring
    if not (lim["co2_min"] <= s["co2"] <= lim["co2_max"]):
        alarms.append(
            f"CO2 out of range: {s['co2']} ppm"
        )

    # pH monitoring
    if not (lim["ph_min"] <= s["ph"] <= lim["ph_max"]):
        alarms.append(
            f"pH out of range: {s['ph']}"
        )

    # EC monitoring
    if not (lim["ec_min"] <= s["ec"] <= lim["ec_max"]):
        alarms.append(
            f"EC out of range: {s['ec']} mS/cm"
        )

    state["alarms"] = alarms


def apply_tech_card_by_day():
    """
    Automatically determine the growing week and apply
    the corresponding technical parameters.
    """

    day = state["day_counter"]

    week = (
        min(4, max(1, (day - 1) // 7 + 1))
        if day > 0
        else 1
    )

    state["week"] = week

    card = (
        state["tech_card"]
        .get(state["culture"], {})
        .get(str(week))
    )

    if card:

        state["limits"]["temp_min"], state["limits"]["temp_max"] = card["temp"]

        state["limits"]["hum_min"], state["limits"]["hum_max"] = card["hum"]

        state["limits"]["co2_min"], state["limits"]["co2_max"] = card["co2"]

        state["limits"]["ph_min"], state["limits"]["ph_max"] = card["ph"]

        state["limits"]["ec_min"], state["limits"]["ec_max"] = card["ec"]

        hour = datetime.now().hour

        is_day = 6 <= hour < (6 + card["light_h"])

        state["cycle_day_night"] = (
            "Day (Lighting ON)"
            if is_day
            else "Night (Lighting OFF)"
        )

        state["relays"]["light_tier1"] = is_day
        state["relays"]["light_tier2"] = is_day
        state["relays"]["light_tier3"] = is_day


def auto_mix_worker(initiator="WEB"):
    """
    Automatic nutrient solution mixing algorithm.

    Process:
    1. Close all valves.
    2. Start the main pump.
    3. Adjust pH.
    4. Add component A.
    5. Wait 30 seconds.
    6. Add component B.
    7. Switch to waiting mode.
    """

    with state_lock:

        state["mode"] = "MIXING"
        state["status_text"] = "Nutrient solution mixing in progress..."

        state["relays"]["valve_in"] = False
        state["relays"]["valve_drain"] = False

        log_event(
            "MIX",
            initiator,
            "Automatic mixing cycle started: all valves closed"
        )

    # Check safety before activating the pump
    with state_lock:

        check_alarms_and_safety()

        if (
            state["sensors"]["water_level"] == 0
            or not state["sensors"]["level_sensor_ok"]
        ):

            state["status_text"] = (
                "Mixing error: insufficient water level"
            )

            return

        state["relays"]["main_pump"] = True

        log_event(
            "MIX",
            "AUTO",
            "Main mixing pump activated"
        )

    # Step 1: Initial pH correction
    p_min = state["mix_params"]["ph_target_min"]
    p_max = state["mix_params"]["ph_target_max"]

    for _ in range(10):

        with state_lock:

            cur_ph = state["sensors"]["ph"]

            if p_min <= cur_ph <= p_max:
                break

            if cur_ph > p_max:

                state["relays"]["dose_ph_down"] = True

                log_event(
                    "MIX",
                    "AUTO",
                    f"pH decreasing correction (Current pH={cur_ph})"
                )

                # Simulate pH reduction on the test bench
                state["sensors"]["ph"] = round(cur_ph - 0.15, 2)

            else:

                state["relays"]["dose_ph_up"] = True

                log_event(
                    "MIX",
                    "AUTO",
                    f"pH increasing correction (Current pH={cur_ph})"
                )

                state["sensors"]["ph"] = round(cur_ph + 0.15, 2)

        time.sleep(1.5)

        with state_lock:
            state["relays"]["dose_ph_down"] = False
            state["relays"]["dose_ph_up"] = False

        time.sleep(1.0)

    # Step 2: Add component A
    dose_ml = min(
        state["mix_params"]["dose_a_ml"],
        state["mix_params"]["dose_b_ml"]
    )

    dose_sec = max(1.0, dose_ml * 0.2)

    with state_lock:

        state["relays"]["dose_a"] = True

        log_event(
            "MIX",
            "AUTO",
            f"Adding component A ({dose_ml} ml)"
        )

    time.sleep(dose_sec)

    with state_lock:
        state["relays"]["dose_a"] = False

    # Step 3: Mandatory 30-second interval between A and B
    with state_lock:

        state["status_text"] = (
            "Automatic mixing: 30-second pause before component B"
        )

        log_event(
            "MIX",
            "AUTO",
            "Maintaining a 30-second interval between components A and B"
        )

    time.sleep(30)

    # Step 4: Add component B in the same proportion
    with state_lock:

        state["relays"]["dose_b"] = True

        log_event(
            "MIX",
            "AUTO",
            f"Adding component B ({dose_ml} ml)"
        )

    time.sleep(dose_sec)

    with state_lock:

        state["relays"]["dose_b"] = False

        state["sensors"]["ec"] = round(
            state["sensors"]["ec"] + 0.25,
            2
        )

        state["mode"] = "WAIT_FEED"

        state["status_text"] = (
            "WAITING FOR NUTRIENT SOLUTION SUPPLY TO PLANTS"
        )

        log_event(
            "MIX",
            "AUTO",
            "Solution ready. Switched to waiting-for-supply mode"
        )

        save_state()


def background_loop():
    """
    Background thread:
    - Midnight day counter update.
    - Automatic mode management.
    - Safety monitoring.
    - Nextion display communication.
    """

    while True:

        with state_lock:

            # Detect local midnight
            today_str = datetime.now().strftime("%d.%m.%Y")

            if today_str != state["last_midnight_date"]:

                state["last_midnight_date"] = today_str

                if state["day_counter"] < 100:

                    state["day_counter"] += 1

                    log_event(
                        "DAY",
                        "AUTO",
                        f"Midnight day transition: Day {state['day_counter']}"
                    )

            if state["mode"] == "AUTO":
                apply_tech_card_by_day()

            check_alarms_and_safety()

            # Update information on the Nextion display
            now = datetime.now()

            send_nextion(
                f't_time.txt="{now.strftime("%H:%M %d.%m.%Y")}"'
            )

            send_nextion(
                f't_temp.txt="{state["sensors"]["temp"]} C"'
            )

            send_nextion(
                f't_hum.txt="{state["sensors"]["hum"]} %"'
            )

            send_nextion(
                f't_co2.txt="{state["sensors"]["co2"]} ppm"'
            )

            send_nextion(
                f't_ph.txt="{state["sensors"]["ph"]}"'
            )

            send_nextion(
                f't_ec.txt="{state["sensors"]["ec"]}"'
            )

            send_nextion(
                f't_day.txt="{state["day_counter"]}"'
            )

            send_nextion(
                f't_mode.txt="{state["status_text"]}"'
            )

            send_nextion(
                f't_cycle.txt="{state["cycle_day_night"]}"'
            )

            # Read incoming commands from the Nextion display
            if ser and ser.is_open and ser.in_waiting:

                try:

                    raw = (
                        ser.readline()
                        .decode("utf-8", errors="ignore")
                        .strip()
                    )

                    if raw.startswith("CMD:"):
                        handle_nextion_command(raw)

                except Exception:
                    pass

            save_state()

        time.sleep(0.5)


def handle_nextion_command(cmd: str):
    """
    Process commands received from the Nextion touchscreen.
    Initiator: DISPLAY
    """

    parts = cmd.split(":")

    if len(parts) < 3:
        return

    action = parts[1]
    val = parts[2]

    if action == "MODE":

        set_system_mode(val, initiator="DISPLAY")

    elif action == "DAY":

        try:

            d = max(0, min(100, int(val)))

            state["day_counter"] = d

            log_event(
                "DAY",
                "DISPLAY",
                f"Growing day counter set to: {d}"
            )

        except ValueError:
            pass

    elif action == "RELAY" and len(parts) == 4:

        r_name = parts[2]
        r_val = parts[3] == "1"

        if r_name in state["relays"]:

            state["relays"][r_name] = r_val

            log_event(
                "RELAY",
                "DISPLAY",
                f"Relay {r_name} -> {'ON' if r_val else 'OFF'}"
            )


def set_system_mode(new_mode: str, initiator="WEB"):
    """Change the operating mode of the city farm system."""

    state["mode"] = new_mode

    if new_mode == "AUTO":

        state["status_text"] = "Automatic Mode"

        apply_tech_card_by_day()

    elif new_mode == "MANUAL":

        state["status_text"] = "Manual Control Mode"

    elif new_mode == "TEST":

        state["status_text"] = "Relay Testing Mode"

    elif new_mode == "DRAIN":

        state["status_text"] = "Solution Drain Mode"

        state["relays"]["valve_in"] = False
        state["relays"]["valve_drain"] = True

        if (
            state["sensors"]["water_level"] > 0
            and state["sensors"]["level_sensor_ok"]
        ):

            state["relays"]["main_pump"] = True

    log_event(
        "MODE",
        initiator,
        f"Operating mode changed: {new_mode}"
    )


# ---------------------------------------------------------
# REST API FOR THE WEB INTERFACE
# ---------------------------------------------------------


@app.route("/")
def index():
    """Render the main dashboard."""

    return render_template("index.html")


@app.route("/api/state", methods=["GET"])
def api_state():
    """Return the current system state."""

    with state_lock:

        data = dict(state)

        data["server_time"] = datetime.now().strftime("%H:%M:%S")
        data["server_date"] = datetime.now().strftime("%d.%m.%Y")

        return jsonify(data)


@app.route("/api/mode", methods=["POST"])
def api_mode():
    """Change the operating mode."""

    body = request.json or {}

    new_mode = body.get("mode", "AUTO")

    if new_mode == "MIXING":

        threading.Thread(
            target=auto_mix_worker,
            args=("WEB",),
            daemon=True
        ).start()

        return jsonify({"ok": True})

    with state_lock:

        set_system_mode(new_mode, initiator="WEB")

        save_state()

    return jsonify({"ok": True})


@app.route("/api/relay", methods=["POST"])
def api_relay():
    """Control an individual relay."""

    body = request.json or {}

    name = body.get("name")
    val = bool(body.get("value"))

    with state_lock:

        if name in state["relays"]:

            if name == "main_pump" and val:

                if (
                    state["sensors"]["water_level"] == 0
                    or not state["sensors"]["level_sensor_ok"]
                ):

                    return jsonify({
                        "ok": False,
                        "error": "Pump blocked by water level protection!"
                    }), 400

            state["relays"][name] = val

            log_event(
                "RELAY",
                "WEB",
                f"Channel {name}: {'ON' if val else 'OFF'}"
            )

            save_state()

    return jsonify({"ok": True})


@app.route("/api/day", methods=["POST"])
def api_day():
    """Update the growing day counter."""

    body = request.json or {}

    with state_lock:

        try:

            d = max(0, min(100, int(body.get("day", 0))))

            state["day_counter"] = d

            if state["mode"] == "AUTO":
                apply_tech_card_by_day()

            log_event(
                "DAY",
                "WEB",
                f"Day counter changed to {d}"
            )

            save_state()

        except ValueError:
            pass

    return jsonify({"ok": True})


@app.route("/api/mix_params", methods=["POST"])
def api_mix_params():
    """Update automatic mixing parameters."""

    body = request.json or {}

    with state_lock:

        state["mix_params"]["ph_target_min"] = float(
            body.get("ph_min", 5.6)
        )

        state["mix_params"]["ph_target_max"] = float(
            body.get("ph_max", 6.0)
        )

        state["mix_params"]["dose_a_ml"] = float(
            body.get("dose_a", 15.0)
        )

        state["mix_params"]["dose_b_ml"] = float(
            body.get("dose_b", 15.0)
        )

        log_event(
            "SETTINGS",
            "WEB",
            (
                f"Automatic mixing settings updated: "
                f"pH {state['mix_params']['ph_target_min']}-"
                f"{state['mix_params']['ph_target_max']}, "
                f"A/B={state['mix_params']['dose_a_ml']} ml"
            )
        )

        save_state()

    return jsonify({"ok": True})


@app.route("/api/limits", methods=["POST"])
def api_limits():
    """Update sensor operating limits."""

    body = request.json or {}

    with state_lock:

        for k, v in body.items():

            if k in state["limits"]:
                state["limits"][k] = float(v)

        log_event(
            "SETTINGS",
            "WEB",
            "Sensor operating limits updated"
        )

        save_state()

    return jsonify({"ok": True})


@app.route("/api/simulate", methods=["POST"])
def api_simulate():
    """
    Simulate sensor readings to demonstrate
    system responses during expert testing.
    """

    body = request.json or {}

    with state_lock:

        for k, v in body.items():

            if k in state["sensors"]:
                state["sensors"][k] = v

        check_alarms_and_safety()

        log_event(
            "TEST",
            "WEB",
            f"Test sensor values updated: {body}"
        )

    return jsonify({"ok": True})


@app.route("/api/logs", methods=["GET"])
def api_logs():
    """Retrieve event logs with optional initiator filtering."""

    init_log()

    initiator_filter = request.args.get(
        "initiator",
        ""
    ).strip()

    rows = []

    with open(
        LOG_FILE,
        "r",
        encoding="utf-8-sig"
    ) as f:

        reader = csv.DictReader(
            f,
            delimiter=";"
        )

        for r in reader:

            if (
                not initiator_filter
                or r.get("Initiator") == initiator_filter
            ):

                rows.append(r)

    return jsonify(rows[-100:][::-1])


@app.route("/api/export/<fmt>", methods=["GET"])
def api_export(fmt):
    """Export the event log as CSV or XLSX."""

    init_log()

    if fmt == "xlsx" and OPENPYXL_AVAILABLE:

        wb = openpyxl.Workbook()

        ws = wb.active
        ws.title = "Event Log"

        with open(
            LOG_FILE,
            "r",
            encoding="utf-8-sig"
        ) as f:

            for row in csv.reader(f, delimiter=";"):
                ws.append(row)

        buf = io.BytesIO()

        wb.save(buf)
        buf.seek(0)

        return send_file(
            buf,
            as_attachment=True,
            download_name="cityfarm_journal.xlsx",
            mimetype=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            )
        )

    return send_file(
        LOG_FILE,
        as_attachment=True,
        download_name="cityfarm_journal.csv",
        mimetype="text/csv"
    )


# ---------------------------------------------------------
# APPLICATION ENTRY POINT
# ---------------------------------------------------------


if __name__ == "__main__":

    init_log()

    # Initialize the Nextion serial connection
    if SERIAL_AVAILABLE and os.path.exists(SERIAL_PORT):

        try:

            ser = serial.Serial(
                SERIAL_PORT,
                SERIAL_BAUD,
                timeout=0.1
            )

        except Exception:

            ser = None

    # Start the background monitoring thread
    threading.Thread(
        target=background_loop,
        daemon=True
    ).start()

    # Start the Flask web server
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
