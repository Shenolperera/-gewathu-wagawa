# -*- coding: utf-8 -*-
"""
Module A: City Farm Management Software (Final 2026 - Agroaspect CyberMax & Nextion 7")

Hardware Target:
- Controller: Agroaspect CyberMax (Wiren Board 7 / Debian Linux + MQTT)
- HMI Display: Nextion NX8048P070-011R-Y (7.0", 800x480, Intelligent Series, UTF-8)

Features:
- Local web server (Flask) accessible over LAN/Router (port 5000)
- Wiren Board MQTT integration for real RS-485/1-Wire relays & sensors (safe fallback when offline)
- Two-way UTF-8 UART communication with Nextion 7" display + Watchdog heartbeat
- Multitasking background loop (midnight day counter, AUTO tech-card, safety checks)
- Dual pump protection (low water level OR water level sensor failure) across Web, Nextion & AUTO
- Automatic nutrient mixing algorithm (valves closed -> pump -> pH -> A -> 30s pause -> B -> WAIT_FEED)
- Event logging (WEB, DISPLAY, AUTO, ALARM) with CSV/XLSX export + Module D Excel endpoint
"""

import csv
import io
import json
import os
import socket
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

try:
    import paho.mqtt.client as mqtt
    MQTT_AVAILABLE = True
except ImportError:
    MQTT_AVAILABLE = False


app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE_DIR, "system_state.json")
LOG_FILE = os.path.join(BASE_DIR, "events_log.csv")

# CyberMax Linux USB-TTL port is usually "/dev/ttyUSB0"
# For Windows local testing, change to e.g. "COM4" or set NEXTION_PORT env variable
SERIAL_PORT = os.environ.get("NEXTION_PORT", "/dev/ttyUSB0")
SERIAL_BAUD = 9600

# Wiren Board built-in MQTT broker (localhost on CyberMax)
MQTT_BROKER = os.environ.get("MQTT_BROKER", "127.0.0.1")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))

# Optional public URL for Nextion QR code (e.g. Cloudflare Tunnel URL); defaults to LAN IP
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip()

# ---------------------------------------------------------
# WIREN BOARD / CYBERMAX MQTT TOPIC MAPPING
# (Update device IDs like wb-mr6c_1 once real RS-485 modules are connected)
# ---------------------------------------------------------
MQTT_RELAY_TOPICS = {
    "main_pump": "/devices/wb-mr6c_1/controls/K1/on",
    "valve_in": "/devices/wb-mr6c_1/controls/K2/on",
    "valve_drain": "/devices/wb-mr6c_1/controls/K3/on",
    "light_tier1": "/devices/wb-mr6c_1/controls/K4/on",
    "light_tier2": "/devices/wb-mr6c_1/controls/K5/on",
    "light_tier3": "/devices/wb-mr6c_1/controls/K6/on",
    "dose_ph_up": "/devices/wb-mr6c_2/controls/K1/on",
    "dose_ph_down": "/devices/wb-mr6c_2/controls/K2/on",
    "dose_a": "/devices/wb-mr6c_2/controls/K3/on",
    "dose_b": "/devices/wb-mr6c_2/controls/K4/on",
}

MQTT_SENSOR_TOPICS = {
    "/devices/wb-msw-v4_1/controls/Temperature": ("temp", float),
    "/devices/wb-msw-v4_1/controls/Humidity": ("hum", float),
    "/devices/wb-msw-v4_1/controls/CO2": ("co2", float),
    "/devices/cityfarm_sensors/controls/pH": ("ph", float),
    "/devices/cityfarm_sensors/controls/EC": ("ec", float),
    "/devices/wb-w1/controls/water_temp": ("water_temp", float),
    "/devices/wb-gpio/controls/A1_IN": ("water_level", int),
    "/devices/wb-gpio/controls/A2_IN": ("level_sensor_ok", lambda v: str(v).lower() in ("1", "true", "on")),
}


# Initial system state
default_state = {
    "farm_name": "City Farm No. 1",
    "farm_number": "FM-01",
    "developer": "Developer",
    "controller_model": "Agroaspect CyberMax (WB7)",
    "hmi_model": "Nextion NX8048P070-011R-Y",
    "mode": "AUTO",  # AUTO | MANUAL | DRAIN | TEST | MIXING | WAIT_FEED
    "status_text": "Automatic Mode",

    "day_counter": 1,  # 0..100
    "last_midnight_date": datetime.now().strftime("%d.%m.%Y"),

    "culture": "Leaf Lettuce",
    "week": 1,

    "cycle_day_night": "Day (Lighting ON)",

    "nextion_connected": False,
    "mqtt_connected": False,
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
        "temp_min": 18.0, "temp_max": 25.0,
        "hum_min": 55.0, "hum_max": 75.0,
        "co2_min": 600, "co2_max": 1200,
        "ph_min": 5.5, "ph_max": 6.2,
        "ec_min": 1.2, "ec_max": 1.8,
        "water_temp_min": 18.0, "water_temp_max": 23.0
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
                "temp": [20, 23], "hum": [60, 75], "co2": [600, 900],
                "ph": [5.5, 6.0], "ec": [1.0, 1.3], "light_h": 16, "pump_min": 15
            },
            "2": {
                "temp": [19, 23], "hum": [60, 70], "co2": [700, 1000],
                "ph": [5.6, 6.1], "ec": [1.3, 1.6], "light_h": 16, "pump_min": 20
            },
            "3": {
                "temp": [18, 22], "hum": [55, 70], "co2": [800, 1100],
                "ph": [5.7, 6.2], "ec": [1.5, 1.8], "light_h": 16, "pump_min": 20
            },
            "4": {
                "temp": [18, 21], "hum": [55, 65], "co2": [800, 1200],
                "ph": [5.7, 6.2], "ec": [1.6, 1.9], "light_h": 16, "pump_min": 25
            }
        }
    },

    "alarms": []
}


state_lock = threading.Lock()
ser = None
mqtt_client = None
_last_saved_snapshot = ""


def get_lan_url() -> str:
    """Determine the local router URL (or PUBLIC_URL if set) for Nextion QR code."""
    if PUBLIC_URL:
        return PUBLIC_URL
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return f"http://{ip}:5000"
    except Exception:
        return "http://localhost:5000"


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


def save_state(force: bool = False):
    """Save current state to disk only when changed (protects CyberMax eMMC flash)."""
    global _last_saved_snapshot
    try:
        snapshot = json.dumps(state, ensure_ascii=False, sort_keys=True)
        if force or snapshot != _last_saved_snapshot:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
            _last_saved_snapshot = snapshot
    except Exception:
        pass


state = load_state()


def init_log():
    """Initialize the event log CSV file with Russian headers matching index.html."""
    if not os.path.exists(LOG_FILE):
        with open(LOG_FILE, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["Дата", "Время", "Тип", "Инициатор", "Событие"])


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


# ---------------------------------------------------------
# MQTT (AGROASPECT CYBERMAX / WIREN BOARD)
# ---------------------------------------------------------

def publish_relay_mqtt(relay_name: str, is_on: bool):
    """Publish a relay command to Wiren Board MQTT broker if connected."""
    if mqtt_client and state.get("mqtt_connected") and relay_name in MQTT_RELAY_TOPICS:
        try:
            mqtt_client.publish(MQTT_RELAY_TOPICS[relay_name], "1" if is_on else "0", retain=False)
        except Exception:
            pass


def init_mqtt():
    """Connect to the local Wiren Board MQTT broker (safe no-op if unavailable)."""
    global mqtt_client
    if not MQTT_AVAILABLE:
        return

    def on_connect(client, userdata, flags, rc, properties=None):
        if rc == 0:
            with state_lock:
                state["mqtt_connected"] = True
            for topic in MQTT_SENSOR_TOPICS:
                client.subscribe(topic)
            with state_lock:
                for r_name, r_val in state["relays"].items():
                    publish_relay_mqtt(r_name, r_val)
            print(f"[MQTT] Connected to CyberMax broker {MQTT_BROKER}:{MQTT_PORT}")

    def on_disconnect(client, userdata, rc, properties=None, reason_code=None):
        with state_lock:
            state["mqtt_connected"] = False

    def on_message(client, userdata, msg):
        mapping = MQTT_SENSOR_TOPICS.get(msg.topic)
        if not mapping:
            return
        sensor_key, caster = mapping
        try:
            raw_val = msg.payload.decode("utf-8", errors="ignore").strip()
            val = caster(raw_val)
            with state_lock:
                state["sensors"][sensor_key] = round(val, 2) if isinstance(val, float) else val
        except Exception:
            pass

    try:
        try:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="cityfarm_app")
        except AttributeError:
            client = mqtt.Client(client_id="cityfarm_app")

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message
        client.connect_async(MQTT_BROKER, MQTT_PORT, keepalive=60)
        client.loop_start()
        mqtt_client = client
    except Exception as e:
        print(f"[MQTT] Broker not available ({e}) - running in standalone mode.")
        mqtt_client = None


# ---------------------------------------------------------
# NEXTION 7" DISPLAY (UTF-8 UART)
# ---------------------------------------------------------

def send_nextion(cmd: str):
    """Send a UTF-8 command to Nextion 7-inch display terminated by 0xFF 0xFF 0xFF."""
    global ser
    if ser and ser.is_open:
        try:
            ser.write(cmd.encode("utf-8", errors="ignore") + b"\xff\xff\xff")
        except Exception:
            state["nextion_connected"] = False


def set_relay_state(name: str, val: bool) -> bool:
    """
    Centralized relay setter:
    - Enforces dual pump protection (low water level OR sensor failure).
    - Updates state and publishes to Wiren Board MQTT.
    Returns True if applied, False if blocked by safety.
    """
    if name not in state["relays"]:
        return False

    if name == "main_pump" and val:
        if state["sensors"]["water_level"] == 0 or not state["sensors"]["level_sensor_ok"]:
            state["relays"]["main_pump"] = False
            publish_relay_mqtt("main_pump", False)
            return False

    changed = (state["relays"][name] != val)
    state["relays"][name] = val
    if changed:
        publish_relay_mqtt(name, val)
    return True


def check_alarms_and_safety():
    """Check sensor abnormalities and enforce dual protection against dry running."""
    alarms = []
    s = state["sensors"]
    lim = state["limits"]

    # Dual pump protection: Low water level OR level sensor failure
    if s["water_level"] == 0 or not s["level_sensor_ok"]:
        reason = (
            "Low nutrient solution level!"
            if s["water_level"] == 0
            else "Nutrient solution level sensor failure!"
        )
        alarms.append(f"PUMP EMERGENCY: {reason}")
        if state["relays"]["main_pump"]:
            set_relay_state("main_pump", False)
            log_event("ALARM", "AUTO", f"Pump blocked: {reason}")
    elif s["water_level"] == 2:
        alarms.append("WARNING: Nutrient solution tank overflow!")

    if not (lim["temp_min"] <= s["temp"] <= lim["temp_max"]):
        alarms.append(f"Air temperature out of range: {s['temp']} C")
    if not (lim["hum_min"] <= s["hum"] <= lim["hum_max"]):
        alarms.append(f"Humidity out of range: {s['hum']} %")
    if not (lim["co2_min"] <= s["co2"] <= lim["co2_max"]):
        alarms.append(f"CO2 out of range: {s['co2']} ppm")
    if not (lim["ph_min"] <= s["ph"] <= lim["ph_max"]):
        alarms.append(f"pH out of range: {s['ph']}")
    if not (lim["ec_min"] <= s["ec"] <= lim["ec_max"]):
        alarms.append(f"EC out of range: {s['ec']} mS/cm")

    state["alarms"] = alarms


def apply_tech_card_by_week(week: int):
    """Apply technical card limits and day/night lighting schedule for a given week (1..4)."""
    week = min(4, max(1, week))
    state["week"] = week
    tech_cards = state.get("tech_card", {})
    culture_cards = tech_cards.get(state["culture"])
    if not culture_cards and tech_cards:
        culture_cards = next(iter(tech_cards.values()))
    card = culture_cards.get(str(week)) if culture_cards else None

    if card:
        state["limits"]["temp_min"], state["limits"]["temp_max"] = card["temp"]
        state["limits"]["hum_min"], state["limits"]["hum_max"] = card["hum"]
        state["limits"]["co2_min"], state["limits"]["co2_max"] = card["co2"]
        state["limits"]["ph_min"], state["limits"]["ph_max"] = card["ph"]
        state["limits"]["ec_min"], state["limits"]["ec_max"] = card["ec"]

        hour = datetime.now().hour
        is_day = 6 <= hour < (6 + card["light_h"])
        state["cycle_day_night"] = "Day (Lighting ON)" if is_day else "Night (Lighting OFF)"
        set_relay_state("light_tier1", is_day)
        set_relay_state("light_tier2", is_day)
        set_relay_state("light_tier3", is_day)


def apply_tech_card_by_day():
    """Automatically determine the growing week from day_counter and apply limits."""
    day = state["day_counter"]
    week = min(4, max(1, (day - 1) // 7 + 1)) if day > 0 else 1
    apply_tech_card_by_week(week)


def auto_mix_worker(initiator="WEB"):
    """
    Automatic nutrient solution mixing algorithm:
    1. Close all valves.
    2. Check safety & start main pump.
    3. Adjust pH into target window.
    4. Dose component A.
    5. Mandatory 30-second interval.
    6. Dose component B equally.
    7. Switch to WAIT_FEED.
    """
    with state_lock:
        if state["mode"] == "MIXING":
            return
        state["mode"] = "MIXING"
        state["status_text"] = "Nutrient solution mixing in progress..."
        set_relay_state("valve_in", False)
        set_relay_state("valve_drain", False)
        log_event("MIX", initiator, "Automatic mixing cycle started: all valves closed")

    with state_lock:
        check_alarms_and_safety()
        if state["sensors"]["water_level"] == 0 or not state["sensors"]["level_sensor_ok"]:
            state["status_text"] = "Mixing error: insufficient water level"
            save_state()
            return
        set_relay_state("main_pump", True)
        log_event("MIX", "AUTO", "Main mixing pump activated")

    # Step 1: pH correction
    p_min = state["mix_params"]["ph_target_min"]
    p_max = state["mix_params"]["ph_target_max"]

    for _ in range(10):
        with state_lock:
            if state["mode"] != "MIXING":
                return
            cur_ph = state["sensors"]["ph"]
            if p_min <= cur_ph <= p_max:
                break
            if cur_ph > p_max:
                set_relay_state("dose_ph_down", True)
                log_event("MIX", "AUTO", f"pH decreasing correction (Current pH={cur_ph})")
                if not state.get("mqtt_connected"):
                    state["sensors"]["ph"] = round(cur_ph - 0.15, 2)
            else:
                set_relay_state("dose_ph_up", True)
                log_event("MIX", "AUTO", f"pH increasing correction (Current pH={cur_ph})")
                if not state.get("mqtt_connected"):
                    state["sensors"]["ph"] = round(cur_ph + 0.15, 2)

        time.sleep(1.5)
        with state_lock:
            set_relay_state("dose_ph_down", False)
            set_relay_state("dose_ph_up", False)
        time.sleep(1.0)

    # Step 2: Add component A
    dose_ml = min(state["mix_params"]["dose_a_ml"], state["mix_params"]["dose_b_ml"])
    dose_sec = max(1.0, dose_ml * 0.2)

    with state_lock:
        if state["mode"] != "MIXING":
            return
        set_relay_state("dose_a", True)
        log_event("MIX", "AUTO", f"Adding component A ({dose_ml} ml)")
    time.sleep(dose_sec)
    with state_lock:
        set_relay_state("dose_a", False)

    # Step 3: Mandatory 30-second pause between A and B
    with state_lock:
        if state["mode"] != "MIXING":
            return
        state["status_text"] = "Auto-mix: 30s pause before component B"
        log_event("MIX", "AUTO", "Maintaining 30-second interval between components A and B")
    time.sleep(30)

    # Step 4: Add component B in equal proportion
    with state_lock:
        if state["mode"] != "MIXING":
            return
        set_relay_state("dose_b", True)
        log_event("MIX", "AUTO", f"Adding component B ({dose_ml} ml)")
    time.sleep(dose_sec)
    with state_lock:
        set_relay_state("dose_b", False)
        if not state.get("mqtt_connected"):
            state["sensors"]["ec"] = round(state["sensors"]["ec"] + 0.25, 2)
        state["mode"] = "WAIT_FEED"
        state["status_text"] = "WAITING FOR NUTRIENT SOLUTION SUPPLY"
        log_event("MIX", "AUTO", "Solution ready. Switched to waiting-for-supply mode")
        save_state()


def background_loop():
    """
    Background thread:
    - Midnight day counter transition.
    - AUTO mode execution and dual safety checks.
    - Two-way UTF-8 communication with Nextion 7" HMI + Watchdog heartbeat.
    """
    qr_url = get_lan_url()
    tick = 0

    while True:
        with state_lock:
            # Midnight day transition
            today_str = datetime.now().strftime("%d.%m.%Y")
            if today_str != state["last_midnight_date"]:
                state["last_midnight_date"] = today_str
                if state["day_counter"] < 100:
                    state["day_counter"] += 1
                    log_event("DAY", "AUTO", f"Midnight day transition: Day {state['day_counter']}")

            if state["mode"] == "AUTO":
                apply_tech_card_by_day()

            check_alarms_and_safety()

            # Sync telemetry & watchdog heartbeat to Nextion 7" display
            if ser and ser.is_open:
                state["nextion_connected"] = True
                now = datetime.now()
                send_nextion('tm_watchdog.tim=3000')
                send_nextion(f't_time.txt="{now.strftime("%H:%M %d.%m.%Y")}"')
                send_nextion(f't_temp.txt="{state["sensors"]["temp"]} C"')
                send_nextion(f't_hum.txt="{state["sensors"]["hum"]} %"')
                send_nextion(f't_co2.txt="{state["sensors"]["co2"]} ppm"')
                send_nextion(f't_ph.txt="pH: {state["sensors"]["ph"]}"')
                send_nextion(f't_ec.txt="EC: {state["sensors"]["ec"]}"')
                send_nextion(f't_day.txt="{state["day_counter"]}"')
                send_nextion(f't_mode.txt="{state["status_text"]}"')
                send_nextion(f't_cycle.txt="{state["cycle_day_night"]}"')

                alarm_msg = state["alarms"][0].replace('"', "'") if state["alarms"] else ""
                send_nextion(f't_alarm.txt="{alarm_msg}"')

                # Refresh QR code URL periodically (every ~10s)
                if tick % 20 == 0:
                    send_nextion(f'qr0.txt="{qr_url}"')

                # Read incoming commands from Nextion display
                while ser.in_waiting:
                    try:
                        raw = ser.readline().decode("utf-8", errors="ignore").strip()
                        if raw.startswith("CMD:"):
                            state["last_nextion_ping"] = time.time()
                            handle_nextion_command(raw)
                    except Exception:
                        break
            else:
                state["nextion_connected"] = False

            save_state()

        tick += 1
        time.sleep(0.5)


def handle_nextion_command(cmd: str):
    """Process commands received from the Nextion touchscreen (Initiator: DISPLAY)."""
    parts = cmd.split(":")
    if len(parts) < 3:
        return

    action = parts[1].upper()
    val = parts[2]

    if action == "MODE":
        if val.upper() == "MIXING":
            threading.Thread(target=auto_mix_worker, args=("DISPLAY",), daemon=True).start()
        else:
            set_system_mode(val.upper(), initiator="DISPLAY")

    elif action == "DAY":
        try:
            d = max(0, min(100, int(val)))
            state["day_counter"] = d
            if state["mode"] == "AUTO":
                apply_tech_card_by_day()
            log_event("DAY", "DISPLAY", f"Growing day counter set to: {d}")
        except ValueError:
            pass

    elif action in ("WEEK", "CARD"):
        try:
            week_token = parts[-1].upper().replace("W", "")
            w = max(1, min(4, int(week_token)))
            apply_tech_card_by_week(w)
            log_event("SETTINGS", "DISPLAY", f"Tech card switched to Week {w}")
        except ValueError:
            pass

    elif action == "RELAY" and len(parts) == 4:
        r_name = parts[2]
        r_val = parts[3] == "1"
        if r_name in state["relays"]:
            ok = set_relay_state(r_name, r_val)
            if ok:
                log_event("RELAY", "DISPLAY", f"Relay {r_name} -> {'ON' if r_val else 'OFF'}")
            else:
                log_event("ALARM", "DISPLAY", f"Blocked {r_name} ON: water level safety!")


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
        set_relay_state("valve_in", False)
        set_relay_state("valve_drain", True)
        set_relay_state("main_pump", True)

    log_event("MODE", initiator, f"Operating mode changed: {new_mode}")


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
        data["lan_url"] = get_lan_url()
        return jsonify(data)


@app.route("/api/mode", methods=["POST"])
def api_mode():
    """Change the operating mode."""
    body = request.json or {}
    new_mode = body.get("mode", "AUTO").upper()

    if new_mode == "MIXING":
        threading.Thread(target=auto_mix_worker, args=("WEB",), daemon=True).start()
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
            ok = set_relay_state(name, val)
            if not ok:
                return jsonify({
                    "ok": False,
                    "error": "Pump blocked by water level protection!"
                }), 400
            log_event("RELAY", "WEB", f"Channel {name}: {'ON' if val else 'OFF'}")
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
            log_event("DAY", "WEB", f"Day counter changed to {d}")
            save_state()
        except ValueError:
            pass
    return jsonify({"ok": True})


@app.route("/api/mix_params", methods=["POST"])
def api_mix_params():
    """Update automatic mixing parameters."""
    body = request.json or {}
    with state_lock:
        state["mix_params"]["ph_target_min"] = float(body.get("ph_min", 5.6))
        state["mix_params"]["ph_target_max"] = float(body.get("ph_max", 6.0))
        state["mix_params"]["dose_a_ml"] = float(body.get("dose_a", 15.0))
        state["mix_params"]["dose_b_ml"] = float(body.get("dose_b", 15.0))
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
        log_event("SETTINGS", "WEB", "Sensor operating limits updated")
        save_state()
    return jsonify({"ok": True})


@app.route("/api/simulate", methods=["POST"])
def api_simulate():
    """Simulate sensor readings to demonstrate system responses during expert testing."""
    body = request.json or {}
    with state_lock:
        for k, v in body.items():
            if k in state["sensors"]:
                state["sensors"][k] = v
        check_alarms_and_safety()
        log_event("TEST", "WEB", f"Test sensor values updated: {body}")
        save_state()
    return jsonify({"ok": True})


@app.route("/api/logs", methods=["GET"])
def api_logs():
    """Retrieve event logs with optional initiator filtering."""
    init_log()
    initiator_filter = request.args.get("initiator", "").strip()
    rows = []
    with open(LOG_FILE, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=";")
        for r in reader:
            row_init = r.get("Initiator") or r.get("Инициатор") or ""
            if not initiator_filter or row_init == initiator_filter:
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
        with open(LOG_FILE, "r", encoding="utf-8-sig") as f:
            for row in csv.reader(f, delimiter=";"):
                ws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(
            buf,
            as_attachment=True,
            download_name="cityfarm_journal.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    return send_file(LOG_FILE, as_attachment=True, download_name="cityfarm_journal.csv", mimetype="text/csv")


@app.route("/api/economics", methods=["GET"])
def api_economics():
    """Serve Module D Excel financial model directly from the web server."""
    candidates = [
        os.path.join(BASE_DIR, "..", "dawasa4", "Cityfarming_Module_D_Ekonomika_2026.xlsx"),
        os.path.join(BASE_DIR, "..", "dawasa 4", "Cityfarming_Module_D_Ekonomika_2026.xlsx"),
        os.path.join(BASE_DIR, "..", "Economics  D", "Cityfarming_Module_D_Ekonomika_2026.xlsx"),
        os.path.join(BASE_DIR, "..", "Economics D", "Cityfarming_Module_D_Ekonomika_2026.xlsx"),
        os.path.join(BASE_DIR, "Cityfarming_Module_D_Ekonomika_2026.xlsx"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return send_file(
                path,
                as_attachment=True,
                download_name="Cityfarming_Module_D_Ekonomika_2026.xlsx"
            )
    return jsonify({"ok": False, "error": "Module D Excel file not found"}), 404


# ---------------------------------------------------------
# APPLICATION ENTRY POINT
# ---------------------------------------------------------

if __name__ == "__main__":
    init_log()
    init_mqtt()

    # Initialize Nextion 7" serial connection (works on both Linux /dev/ttyUSB0 and Windows COMx)
    if SERIAL_AVAILABLE:
        try:
            ser = serial.Serial(SERIAL_PORT, SERIAL_BAUD, timeout=0.1)
            print(f"[NEXTION] Connected on {SERIAL_PORT} @ {SERIAL_BAUD} baud")
        except Exception as e:
            print(f"[NEXTION] Port {SERIAL_PORT} not connected ({e}) - continuing without HMI.")
            ser = None

    threading.Thread(target=background_loop, daemon=True).start()
    print(f"[SERVER] City Farm dashboard starting at {get_lan_url()}")
    app.run(host="0.0.0.0", port=5000, debug=False)