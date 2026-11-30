# -*- coding: utf-8 -*-
"""
Модуль А: Программное обеспечение для управления сити-фермой (Финал 2026)
Функции:
- Локальный web-сервер (Flask) с автозапуском
- Многозадачный фоновый цикл (опрос датчиков, счетчик дней в полночь, синхронизация с Nextion)
- Журнал событий с записью инициатора (WEB, DISPLAY, AUTO, ALARM) и экспортом в CSV/XLSX
- Двойная защита насоса (низкий уровень воды ИЛИ отказ датчика уровня)
- Алгоритм автозамеса (закрыть клапаны -> насос -> коррекция pH -> А и В поровну с паузой 30 с -> Ожидание)
- Раздельное управление освещением (верхние ярусы и нижний ярус / 3 яруса)

Методика тестирования:
1. Запуск: python3 app.py -> открыть http://localhost:5000 с ПК или смартфона.
2. Защита насоса: нажать "Имитация: Низкий уровень" или "Отказ датчика" -> насос отключается.
3. Автозамес: задать min/max pH и объем А/В -> нажать "Замешать раствор" -> проверить лог и переход в статус "Ожидание".
4. Журнал: применить фильтр по инициатору и выгрузить CSV/XLSX.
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
SERIAL_PORT = "/dev/ttyS0"  # Изменить на COM3 / /dev/ttyUSB0 при подключении Nextion
SERIAL_BAUD = 9600

# Начальное состояние системы
default_state = {
    "farm_name": "Сити-ферма №1",
    "farm_number": "РМ-01",
    "developer": "Иванов И.И.",
    "mode": "AUTO",  # AUTO | MANUAL | DRAIN | TEST | WAIT_FEED
    "status_text": "Автоматический режим",
    "day_counter": 1,  # 0..100
    "last_midnight_date": datetime.now().strftime("%d.%m.%Y"),
    "culture": "Салат листовой",
    "week": 1,
    "cycle_day_night": "День (освещение ВКЛ)",
    "nextion_connected": True,
    "last_nextion_ping": time.time(),
    "sensors": {
        "temp": 22.0,
        "hum": 65.0,
        "co2": 800,
        "ph": 5.8,
        "ec": 1.4,
        "water_temp": 20.5,
        "water_level": 1,  # 0 - Низкий, 1 - Рабочий, 2 - Перелив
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
        "light_tier1": False,  # Нижний ярус
        "light_tier2": False,  # Средний ярус
        "light_tier3": False,  # Верхний ярус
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
        "Салат листовой": {
            "1": {"temp": [20, 23], "hum": [60, 75], "co2": [600, 900], "ph": [5.5, 6.0], "ec": [1.0, 1.3], "light_h": 16, "pump_min": 15},
            "2": {"temp": [19, 23], "hum": [60, 70], "co2": [700, 1000], "ph": [5.6, 6.1], "ec": [1.3, 1.6], "light_h": 16, "pump_min": 20},
            "3": {"temp": [18, 22], "hum": [55, 70], "co2": [800, 1100], "ph": [5.7, 6.2], "ec": [1.5, 1.8], "light_h": 16, "pump_min": 20},
            "4": {"temp": [18, 21], "hum": [55, 65], "co2": [800, 1200], "ph": [5.7, 6.2], "ec": [1.6, 1.9], "light_h": 16, "pump_min": 25}
        }
    },
    "alarms": []
}

state_lock = threading.Lock()
ser = None


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                default_state.update(saved)
        except Exception:
            pass
    return default_state


def save_state():
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


state = load_state()


def init_log():
    if not os.path.exists(LOG_FILE):
        with open(LOG_FILE, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["Дата", "Время", "Тип", "Инициатор", "Событие"])


def log_event(event_type: str, initiator: str, description: str):
    """Запись события в журнал с сохранением на диск"""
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
    """Отправка команды на сенсорный дисплей Nextion (завершается 0xFF 0xFF 0xFF)"""
    global ser
    if ser and ser.is_open:
        try:
            ser.write(cmd.encode("cp1251", errors="ignore") + b"\xff\xff\xff")
        except Exception:
            pass


def check_alarms_and_safety():
    """Проверка отклонений датчиков и двойная защита насоса от сухого хода"""
    alarms = []
    s = state["sensors"]
    lim = state["limits"]

    # Двойная блокировка насоса (низкий уровень воды ИЛИ отказ датчика)
    if s["water_level"] == 0 or not s["level_sensor_ok"]:
        reason = "Низкий уровень раствора!" if s["water_level"] == 0 else "Отказ датчика уровня раствора!"
        alarms.append(f"АВАРИЯ НАСОСА: {reason}")
        if state["relays"]["main_pump"]:
            state["relays"]["main_pump"] = False
            log_event("ALARM", "AUTO", f"Блокировка насоса: {reason}")
    elif s["water_level"] == 2:
        alarms.append("ВНИМАНИЕ: Перелив раствора в баке!")

    if not (lim["temp_min"] <= s["temp"] <= lim["temp_max"]):
        alarms.append(f"Отклонение температуры воздуха: {s['temp']} °C")
    if not (lim["hum_min"] <= s["hum"] <= lim["hum_max"]):
        alarms.append(f"Отклонение влажности: {s['hum']} %")
    if not (lim["co2_min"] <= s["co2"] <= lim["co2_max"]):
        alarms.append(f"Отклонение CO2: {s['co2']} ppm")
    if not (lim["ph_min"] <= s["ph"] <= lim["ph_max"]):
        alarms.append(f"Отклонение pH: {s['ph']}")
    if not (lim["ec_min"] <= s["ec"] <= lim["ec_max"]):
        alarms.append(f"Отклонение EC: {s['ec']} мСм/см")

    state["alarms"] = alarms


def apply_tech_card_by_day():
    """Автоматический выбор недели и применение параметров техкарты по счётчику дней"""
    day = state["day_counter"]
    week = min(4, max(1, (day - 1) // 7 + 1)) if day > 0 else 1
    state["week"] = week
    card = state["tech_card"].get(state["culture"], {}).get(str(week))
    if card:
        state["limits"]["temp_min"], state["limits"]["temp_max"] = card["temp"]
        state["limits"]["hum_min"], state["limits"]["hum_max"] = card["hum"]
        state["limits"]["co2_min"], state["limits"]["co2_max"] = card["co2"]
        state["limits"]["ph_min"], state["limits"]["ph_max"] = card["ph"]
        state["limits"]["ec_min"], state["limits"]["ec_max"] = card["ec"]

        hour = datetime.now().hour
        is_day = 6 <= hour < (6 + card["light_h"])
        state["cycle_day_night"] = "День (освещение ВКЛ)" if is_day else "Ночь (освещение ВЫКЛ)"
        state["relays"]["light_tier1"] = is_day
        state["relays"]["light_tier2"] = is_day
        state["relays"]["light_tier3"] = is_day


def auto_mix_worker(initiator="WEB"):
    """Алгоритм автозамеса раствора по КЗ 2025-2026"""
    with state_lock:
        state["mode"] = "MIXING"
        state["status_text"] = "Идёт автозамес раствора..."
        state["relays"]["valve_in"] = False
        state["relays"]["valve_drain"] = False
        log_event("MIX", initiator, "Запущен цикл автозамеса: клапаны закрыты")

    # Проверка защиты перед включением насоса
    with state_lock:
        check_alarms_and_safety()
        if state["sensors"]["water_level"] == 0 or not state["sensors"]["level_sensor_ok"]:
            state["status_text"] = "Ошибка замеса: нет уровня воды"
            return
        state["relays"]["main_pump"] = True
        log_event("MIX", "AUTO", "Включён основной насос перемешивания")

    # Шаг 1: Первичная корректировка pH
    p_min = state["mix_params"]["ph_target_min"]
    p_max = state["mix_params"]["ph_target_max"]
    for _ in range(10):
        with state_lock:
            cur_ph = state["sensors"]["ph"]
            if p_min <= cur_ph <= p_max:
                break
            if cur_ph > p_max:
                state["relays"]["dose_ph_down"] = True
                log_event("MIX", "AUTO", f"Коррекция pH вниз (текущий pH={cur_ph})")
                # Имитация снижения pH на стенде
                state["sensors"]["ph"] = round(cur_ph - 0.15, 2)
            else:
                state["relays"]["dose_ph_up"] = True
                log_event("MIX", "AUTO", f"Коррекция pH вверх (текущий pH={cur_ph})")
                state["sensors"]["ph"] = round(cur_ph + 0.15, 2)
        time.sleep(1.5)
        with state_lock:
            state["relays"]["dose_ph_down"] = False
            state["relays"]["dose_ph_up"] = False
        time.sleep(1.0)

    # Шаг 2: Внесение компонента А
    dose_ml = min(state["mix_params"]["dose_a_ml"], state["mix_params"]["dose_b_ml"])
    dose_sec = max(1.0, dose_ml * 0.2)
    with state_lock:
        state["relays"]["dose_a"] = True
        log_event("MIX", "AUTO", f"Внесение компонента А ({dose_ml} мл)")
    time.sleep(dose_sec)
    with state_lock:
        state["relays"]["dose_a"] = False

    # Шаг 3: Строгий интервал не менее 30 секунд между А и В
    with state_lock:
        state["status_text"] = "Автозамес: пауза 30 сек перед компонентом В"
        log_event("MIX", "AUTO", "Выдержка интервала 30 сек между компонентами А и В")
    time.sleep(30)

    # Шаг 4: Внесение компонента В в той же пропорции
    with state_lock:
        state["relays"]["dose_b"] = True
        log_event("MIX", "AUTO", f"Внесение компонента В ({dose_ml} мл)")
    time.sleep(dose_sec)
    with state_lock:
        state["relays"]["dose_b"] = False
        state["sensors"]["ec"] = round(state["sensors"]["ec"] + 0.25, 2)
        state["mode"] = "WAIT_FEED"
        state["status_text"] = "ОЖИДАНИЕ ПОДАЧИ РАСТВОРА РАСТЕНИЯМ"
        log_event("MIX", "AUTO", "Раствор готов. Переход в режим ожидания подачи")
        save_state()


def background_loop():
    """Фоновый поток: переход суток в полночь, авторежим, защита, обмен с Nextion"""
    while True:
        with state_lock:
            # Переход суток в местную полночь
            today_str = datetime.now().strftime("%d.%m.%Y")
            if today_str != state["last_midnight_date"]:
                state["last_midnight_date"] = today_str
                if state["day_counter"] < 100:
                    state["day_counter"] += 1
                    log_event("DAY", "AUTO", f"Переход суток в полночь: день {state['day_counter']}")

            if state["mode"] == "AUTO":
                apply_tech_card_by_day()

            check_alarms_and_safety()

            # Обновление данных на дисплее Nextion
            now = datetime.now()
            send_nextion(f't_time.txt="{now.strftime("%H:%M %d.%m.%Y")}"')
            send_nextion(f't_temp.txt="{state["sensors"]["temp"]} C"')
            send_nextion(f't_hum.txt="{state["sensors"]["hum"]} %"')
            send_nextion(f't_co2.txt="{state["sensors"]["co2"]} ppm"')
            send_nextion(f't_ph.txt="{state["sensors"]["ph"]}"')
            send_nextion(f't_ec.txt="{state["sensors"]["ec"]}"')
            send_nextion(f't_day.txt="{state["day_counter"]}"')
            send_nextion(f't_mode.txt="{state["status_text"]}"')
            send_nextion(f't_cycle.txt="{state["cycle_day_night"]}"')

            # Чтение входящих команд от дисплея Nextion
            if ser and ser.is_open and ser.in_waiting:
                try:
                    raw = ser.readline().decode("utf-8", errors="ignore").strip()
                    if raw.startswith("CMD:"):
                        handle_nextion_command(raw)
                except Exception:
                    pass

            save_state()
        time.sleep(0.5)


def handle_nextion_command(cmd: str):
    """Обработка команд с сенсорного дисплея (инициатор = DISPLAY)"""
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
            log_event("DAY", "DISPLAY", f"Установлен день выращивания: {d}")
        except ValueError:
            pass
    elif action == "RELAY" and len(parts) == 4:
        r_name = parts[2]
        r_val = parts[3] == "1"
        if r_name in state["relays"]:
            state["relays"][r_name] = r_val
            log_event("RELAY", "DISPLAY", f"Реле {r_name} -> {'ВКЛ' if r_val else 'ВЫКЛ'}")


def set_system_mode(new_mode: str, initiator="WEB"):
    state["mode"] = new_mode
    if new_mode == "AUTO":
        state["status_text"] = "Автоматический режим"
        apply_tech_card_by_day()
    elif new_mode == "MANUAL":
        state["status_text"] = "Ручной режим управления"
    elif new_mode == "TEST":
        state["status_text"] = "Режим проверки реле"
    elif new_mode == "DRAIN":
        state["status_text"] = "Режим слива раствора"
        state["relays"]["valve_in"] = False
        state["relays"]["valve_drain"] = True
        if state["sensors"]["water_level"] > 0 and state["sensors"]["level_sensor_ok"]:
            state["relays"]["main_pump"] = True
    log_event("MODE", initiator, f"Переключение режима: {new_mode}")


# --- REST API для Web-интерфейса ---

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/state", methods=["GET"])
def api_state():
    with state_lock:
        data = dict(state)
        data["server_time"] = datetime.now().strftime("%H:%M:%S")
        data["server_date"] = datetime.now().strftime("%d.%m.%Y")
        return jsonify(data)


@app.route("/api/mode", methods=["POST"])
def api_mode():
    body = request.json or {}
    new_mode = body.get("mode", "AUTO")
    if new_mode == "MIXING":
        threading.Thread(target=auto_mix_worker, args=("WEB",), daemon=True).start()
        return jsonify({"ok": True})
    with state_lock:
        set_system_mode(new_mode, initiator="WEB")
        save_state()
    return jsonify({"ok": True})


@app.route("/api/relay", methods=["POST"])
def api_relay():
    body = request.json or {}
    name = body.get("name")
    val = bool(body.get("value"))
    with state_lock:
        if name in state["relays"]:
            if name == "main_pump" and val:
                if state["sensors"]["water_level"] == 0 or not state["sensors"]["level_sensor_ok"]:
                    return jsonify({"ok": False, "error": "Насос заблокирован защитой уровня!"}), 400
            state["relays"][name] = val
            log_event("RELAY", "WEB", f"Канал {name}: {'ВКЛ' if val else 'ВЫКЛ'}")
            save_state()
    return jsonify({"ok": True})


@app.route("/api/day", methods=["POST"])
def api_day():
    body = request.json or {}
    with state_lock:
        try:
            d = max(0, min(100, int(body.get("day", 0))))
            state["day_counter"] = d
            if state["mode"] == "AUTO":
                apply_tech_card_by_day()
            log_event("DAY", "WEB", f"Счётчик дней изменён на {d}")
            save_state()
        except ValueError:
            pass
    return jsonify({"ok": True})


@app.route("/api/mix_params", methods=["POST"])
def api_mix_params():
    body = request.json or {}
    with state_lock:
        state["mix_params"]["ph_target_min"] = float(body.get("ph_min", 5.6))
        state["mix_params"]["ph_target_max"] = float(body.get("ph_max", 6.0))
        state["mix_params"]["dose_a_ml"] = float(body.get("dose_a", 15.0))
        state["mix_params"]["dose_b_ml"] = float(body.get("dose_b", 15.0))
        log_event("SETTINGS", "WEB", f"Обновлены уставки автозамеса: pH {state['mix_params']['ph_target_min']}-{state['mix_params']['ph_target_max']}, A/B={state['mix_params']['dose_a_ml']} мл")
        save_state()
    return jsonify({"ok": True})


@app.route("/api/limits", methods=["POST"])
def api_limits():
    body = request.json or {}
    with state_lock:
        for k, v in body.items():
            if k in state["limits"]:
                state["limits"][k] = float(v)
        log_event("SETTINGS", "WEB", "Обновлены разрешающие диапазоны датчиков")
        save_state()
    return jsonify({"ok": True})


@app.route("/api/simulate", methods=["POST"])
def api_simulate():
    """Ручка для демонстрации и проверки реакций датчиков экспертам"""
    body = request.json or {}
    with state_lock:
        for k, v in body.items():
            if k in state["sensors"]:
                state["sensors"][k] = v
        check_alarms_and_safety()
        log_event("TEST", "WEB", f"Тестовое изменение датчиков: {body}")
    return jsonify({"ok": True})


@app.route("/api/logs", methods=["GET"])
def api_logs():
    init_log()
    initiator_filter = request.args.get("initiator", "").strip()
    rows = []
    with open(LOG_FILE, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=";")
        for r in reader:
            if not initiator_filter or r.get("Инициатор") == initiator_filter:
                rows.append(r)
    return jsonify(rows[-100:][::-1])


@app.route("/api/export/<fmt>", methods=["GET"])
def api_export(fmt):
    init_log()
    if fmt == "xlsx" and OPENPYXL_AVAILABLE:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Журнал событий"
        with open(LOG_FILE, "r", encoding="utf-8-sig") as f:
            for row in csv.reader(f, delimiter=";"):
                ws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name="cityfarm_journal.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return send_file(LOG_FILE, as_attachment=True, download_name="cityfarm_journal.csv", mimetype="text/csv")


if __name__ == "__main__":
    init_log()
    if SERIAL_AVAILABLE and os.path.exists(SERIAL_PORT):
        try:
            ser = serial.Serial(SERIAL_PORT, SERIAL_BAUD, timeout=0.1)
        except Exception:
            ser = None
    threading.Thread(target=background_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=5000, debug=False)
