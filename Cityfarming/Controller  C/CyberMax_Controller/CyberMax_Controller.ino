/*
 * Скетч прошивки контроллера нижнего уровня (КиберМакс / Arduino / ESP32)
 * Компетенция: Сити-фермерство (Профессионалы 2026)
 *
 * Функции:
 * 1. Многозадачность на millis() без блокирующих delay()
 * 2. Аппаратная защита насоса от сухого хода (низкий уровень И отказ датчика уровня)
 * 3. Алгоритм автозамеса раствора (клапаны закрыты -> насос -> коррекция pH -> А -> пауза 30 сек -> В -> Ожидание)
 * 4. Двусторонний обмен по UART с сенсорным дисплеем Nextion и верхним уровнем (Web-сервером)
 *
 * Методика тестирования:
 * - Открыть Serial Monitor (9600 бод).
 * - Отправить "CMD:MODE:MIXING" для проверки последовательности реле дозаторов с паузой 30000 мс.
 * - Разомкнуть пин датчика уровня -> проверить мгновенное отключение MAIN_PUMP_PIN.
 */

// --- НАЗНАЧЕНИЕ ПИНОВ (скорректировать по схеме электрощита Модуля В) ---
const int PIN_MAIN_PUMP    = 2;   // Реле 1: Основной насос
const int PIN_VALVE_IN     = 3;   // Реле 2: Клапан подачи на ярусы
const int PIN_VALVE_DRAIN  = 4;   // Реле 3: Клапан слива
const int PIN_LIGHT_TIER1  = 5;   // Реле 4: Свет нижний ярус
const int PIN_LIGHT_TIER2  = 6;   // Реле 5: Свет средний ярус
const int PIN_LIGHT_TIER3  = 7;   // Реле 6: Свет верхний ярус
const int PIN_DOSE_PH_UP   = 8;   // Реле 7: Дозатор pH+ (насос 1 - чёрный)
const int PIN_DOSE_PH_DOWN = 9;   // Реле 8: Дозатор pH- (насос 2 - красный)
const int PIN_DOSE_A       = 10;  // Реле 9: Дозатор Компонент А (насос 3 - зелёный)
const int PIN_DOSE_B       = 11;  // Реле 10: Дозатор Компонент В (насос 4 - жёлтый)

// Датчики (аналоговые / дискретные входы)
const int PIN_LEVEL_LOW    = 12;  // Поплавок нижнего уровня (INPUT_PULLUP)
const int PIN_LEVEL_FAULT  = 13;  // Контроль целостности шлейфа датчика уровня
const int PIN_PH_ANALOG    = A0;  // АЦП датчика pH
const int PIN_EC_ANALOG    = A1;  // АЦП датчика EC

// Реле активного низкого уровня (LOW = ВКЛ, HIGH = ВЫКЛ для стандартных модулей реле)
const int RELAY_ON  = LOW;
const int RELAY_OFF = HIGH;

// Переменные состояния
String currentMode = "AUTO"; // AUTO, MANUAL, DRAIN, TEST, MIXING, WAIT_FEED
int dayCounter = 1;
float phValue = 5.8;
float ecValue = 1.4;
float phTargetMin = 5.6;
float phTargetMax = 6.0;
unsigned long doseDurationMs = 3000; // Время дозирования А и В (одинаковое для обоих)

// Переменные конечного автомата автозамеса
int mixStep = 0;
unsigned long mixTimer = 0;
unsigned long lastTelemetryMs = 0;

void setRelay(int pin, bool state) {
  // Аппаратная блокировка насоса при аварии уровня
  if (pin == PIN_MAIN_PUMP && state == true) {
    bool isLowLevel = (digitalRead(PIN_LEVEL_LOW) == HIGH);
    bool isSensorFault = (digitalRead(PIN_LEVEL_FAULT) == HIGH);
    if (isLowLevel || isSensorFault) {
      digitalWrite(PIN_MAIN_PUMP, RELAY_OFF);
      sendNextionCmd("t_alarm.txt=\"АВАРИЯ: Блокировка насоса (уровень)!\"");
      return;
    }
  }
  digitalWrite(pin, state ? RELAY_ON : RELAY_OFF);
}

void sendNextionCmd(String cmd) {
  Serial.print(cmd);
  Serial.write(0xFF);
  Serial.write(0xFF);
  Serial.write(0xFF);
}

void setup() {
  Serial.begin(9600);

  int relayPins[] = {
    PIN_MAIN_PUMP, PIN_VALVE_IN, PIN_VALVE_DRAIN,
    PIN_LIGHT_TIER1, PIN_LIGHT_TIER2, PIN_LIGHT_TIER3,
    PIN_DOSE_PH_UP, PIN_DOSE_PH_DOWN, PIN_DOSE_A, PIN_DOSE_B
  };
  for (int i = 0; i < 10; i++) {
    pinMode(relayPins[i], OUTPUT);
    digitalWrite(relayPins[i], RELAY_OFF);
  }

  pinMode(PIN_LEVEL_LOW, INPUT_PULLUP);
  pinMode(PIN_LEVEL_FAULT, INPUT_PULLUP);
}

void processAutoMix() {
  unsigned long now = millis();

  if (mixStep == 1) {
    // Шаг 1: Закрыть клапаны и включить насос перемешивания
    setRelay(PIN_VALVE_IN, false);
    setRelay(PIN_VALVE_DRAIN, false);
    setRelay(PIN_MAIN_PUMP, true);
    sendNextionCmd("t_mode.txt=\"Автозамес: коррекция pH\"");
    mixStep = 2;
    mixTimer = now;
  }
  else if (mixStep == 2) {
    // Шаг 2: Корректировка pH до попадания в диапазон
    if (phValue >= phTargetMin && phValue <= phTargetMax) {
      setRelay(PIN_DOSE_PH_UP, false);
      setRelay(PIN_DOSE_PH_DOWN, false);
      mixStep = 3;
      mixTimer = now;
    } else if (now - mixTimer >= 2000) {
      mixTimer = now;
      if (phValue > phTargetMax) {
        setRelay(PIN_DOSE_PH_DOWN, true);
        setRelay(PIN_DOSE_PH_UP, false);
      } else {
        setRelay(PIN_DOSE_PH_UP, true);
        setRelay(PIN_DOSE_PH_DOWN, false);
      }
    }
  }
  else if (mixStep == 3) {
    // Шаг 3: Внесение компонента А
    setRelay(PIN_DOSE_A, true);
    sendNextionCmd("t_mode.txt=\"Автозамес: компонент А\"");
    if (now - mixTimer >= doseDurationMs) {
      setRelay(PIN_DOSE_A, false);
      mixStep = 4;
      mixTimer = now;
    }
  }
  else if (mixStep == 4) {
    // Шаг 4: Строгий интервал 30 секунд (30000 мс)
    sendNextionCmd("t_mode.txt=\"Автозамес: пауза 30 сек\"");
    if (now - mixTimer >= 30000UL) {
      mixStep = 5;
      mixTimer = now;
    }
  }
  else if (mixStep == 5) {
    // Шаг 5: Внесение компонента В в той же пропорции
    setRelay(PIN_DOSE_B, true);
    sendNextionCmd("t_mode.txt=\"Автозамес: компонент В\"");
    if (now - mixTimer >= doseDurationMs) {
      setRelay(PIN_DOSE_B, false);
      mixStep = 0;
      currentMode = "WAIT_FEED";
      sendNextionCmd("t_mode.txt=\"ОЖИДАНИЕ ПОДАЧИ РАСТВОРА\"");
    }
  }
}

void parseCommand(String cmd) {
  cmd.trim();
  if (cmd == "CMD:MODE:AUTO") {
    currentMode = "AUTO";
    mixStep = 0;
  } else if (cmd == "CMD:MODE:MANUAL") {
    currentMode = "MANUAL";
    mixStep = 0;
  } else if (cmd == "CMD:MODE:DRAIN") {
    currentMode = "DRAIN";
    setRelay(PIN_VALVE_IN, false);
    setRelay(PIN_VALVE_DRAIN, true);
    setRelay(PIN_MAIN_PUMP, true);
  } else if (cmd == "CMD:MODE:MIXING") {
    currentMode = "MIXING";
    mixStep = 1;
  } else if (cmd.startsWith("CMD:DAY:")) {
    dayCounter = constrain(cmd.substring(8).toInt(), 0, 100);
  }
}

void loop() {
  unsigned long now = millis();

  // 1. Постоянный контроль защиты насоса
  bool isLowLevel = (digitalRead(PIN_LEVEL_LOW) == HIGH);
  bool isSensorFault = (digitalRead(PIN_LEVEL_FAULT) == HIGH);
  if (isLowLevel || isSensorFault) {
    setRelay(PIN_MAIN_PUMP, false);
  }

  // 2. Обработка входящих команд по UART
  if (Serial.available()) {
    String incoming = Serial.readStringUntil('\n');
    parseCommand(incoming);
  }

  // 3. Выполнение автозамеса (если запущен)
  if (currentMode == "MIXING" && mixStep > 0) {
    processAutoMix();
  }

  // 4. Периодический опрос датчиков и отправка телеметрии раз в 1000 мс
  if (now - lastTelemetryMs >= 1000) {
    lastTelemetryMs = now;
    int rawPh = analogRead(PIN_PH_ANALOG);
    int rawEc = analogRead(PIN_EC_ANALOG);
    phValue = (rawPh / 1023.0) * 14.0;
    ecValue = (rawEc / 1023.0) * 5.0;

    sendNextionCmd("t_ph.txt=\"" + String(phValue, 2) + "\"");
    sendNextionCmd("t_ec.txt=\"" + String(ecValue, 2) + "\"");
    sendNextionCmd("t_day.txt=\"" + String(dayCounter) + "\"");
  }
}
