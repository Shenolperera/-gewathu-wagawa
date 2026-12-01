
/*
 * Lower-Level Controller Firmware
 * CyberMax / Arduino / ESP32
 * Competition: City Farming (Professionals 2026)
 *
 * Features:
 * 1. Non-blocking multitasking using millis() without delay().
 * 2. Hardware pump dry-run protection:
 *    Low water level OR water level sensor failure.
 * 3. Automatic nutrient solution mixing algorithm:
 *    Close valves -> Start pump -> Adjust pH ->
 *    Component A -> 30-second pause -> Component B -> Waiting.
 * 4. Bidirectional UART communication with:
 *    - Nextion touchscreen display
 *    - Upper-level controller (Web Server)
 *
 * Testing Procedure:
 * - Open Serial Monitor (9600 baud).
 * - Send "CMD:MODE:MIXING" to test the dosing relay sequence
 *   with a 30000 ms pause between components A and B.
 * - Disconnect the water level sensor pin and verify that
 *   MAIN_PUMP_PIN switches OFF immediately.
 */


// ---------------------------------------------------------
// PIN ASSIGNMENTS
// Adjust according to Module B electrical control panel.
// ---------------------------------------------------------

const int PIN_MAIN_PUMP    = 2;   // Relay 1: Main pump
const int PIN_VALVE_IN     = 3;   // Relay 2: Nutrient supply valve to growing tiers
const int PIN_VALVE_DRAIN  = 4;   // Relay 3: Drain valve

const int PIN_LIGHT_TIER1  = 5;   // Relay 4: Bottom tier lighting
const int PIN_LIGHT_TIER2  = 6;   // Relay 5: Middle tier lighting
const int PIN_LIGHT_TIER3  = 7;   // Relay 6: Top tier lighting

const int PIN_DOSE_PH_UP   = 8;   // Relay 7: pH+ dosing pump (Pump 1 - Black)
const int PIN_DOSE_PH_DOWN = 9;   // Relay 8: pH- dosing pump (Pump 2 - Red)

const int PIN_DOSE_A       = 10;  // Relay 9: Component A dosing pump (Pump 3 - Green)
const int PIN_DOSE_B       = 11;  // Relay 10: Component B dosing pump (Pump 4 - Yellow)


// ---------------------------------------------------------
// SENSOR INPUTS
// Analog and digital inputs.
// ---------------------------------------------------------

const int PIN_LEVEL_LOW    = 12;  // Low-level float switch (INPUT_PULLUP)
const int PIN_LEVEL_FAULT  = 13;  // Water level sensor cable integrity monitoring

const int PIN_PH_ANALOG    = A0;  // pH sensor analog input
const int PIN_EC_ANALOG    = A1;  // EC sensor analog input


// ---------------------------------------------------------
// RELAY CONFIGURATION
// Active LOW relay modules:
// LOW  = ON
// HIGH = OFF
// ---------------------------------------------------------

const int RELAY_ON  = LOW;
const int RELAY_OFF = HIGH;


// ---------------------------------------------------------
// SYSTEM STATE VARIABLES
// ---------------------------------------------------------

String currentMode = "AUTO";
// Available modes:
// AUTO, MANUAL, DRAIN, TEST, MIXING, WAIT_FEED

int dayCounter = 1;

float phValue = 5.8;
float ecValue = 1.4;

float phTargetMin = 5.6;
float phTargetMax = 6.0;

unsigned long doseDurationMs = 3000;
// Dosing duration for components A and B (same duration for both).


// ---------------------------------------------------------
// AUTOMATIC MIXING STATE MACHINE VARIABLES
// ---------------------------------------------------------

int mixStep = 0;

unsigned long mixTimer = 0;

unsigned long lastTelemetryMs = 0;


// ---------------------------------------------------------
// RELAY CONTROL FUNCTION
// ---------------------------------------------------------

void setRelay(int pin, bool state) {

  // Hardware pump protection during water level emergencies
  if (pin == PIN_MAIN_PUMP && state == true) {

    bool isLowLevel = (digitalRead(PIN_LEVEL_LOW) == HIGH);

    bool isSensorFault = (digitalRead(PIN_LEVEL_FAULT) == HIGH);

    if (isLowLevel || isSensorFault) {

      digitalWrite(PIN_MAIN_PUMP, RELAY_OFF);

      sendNextionCmd(
        "t_alarm.txt=\"EMERGENCY: Pump blocked (Water Level)\""
      );

      return;
    }
  }

  digitalWrite(pin, state ? RELAY_ON : RELAY_OFF);
}


// ---------------------------------------------------------
// NEXTION DISPLAY COMMUNICATION
// ---------------------------------------------------------

void sendNextionCmd(String cmd) {

  Serial.print(cmd);

  Serial.write(0xFF);
  Serial.write(0xFF);
  Serial.write(0xFF);
}


// ---------------------------------------------------------
// SYSTEM INITIALIZATION
// ---------------------------------------------------------

void setup() {

  Serial.begin(9600);

  int relayPins[] = {
    PIN_MAIN_PUMP,
    PIN_VALVE_IN,
    PIN_VALVE_DRAIN,

    PIN_LIGHT_TIER1,
    PIN_LIGHT_TIER2,
    PIN_LIGHT_TIER3,

    PIN_DOSE_PH_UP,
    PIN_DOSE_PH_DOWN,

    PIN_DOSE_A,
    PIN_DOSE_B
  };

  // Initialize all relay pins
  for (int i = 0; i < 10; i++) {

    pinMode(relayPins[i], OUTPUT);

    digitalWrite(relayPins[i], RELAY_OFF);
  }

  // Initialize sensor input pins
  pinMode(PIN_LEVEL_LOW, INPUT_PULLUP);

  pinMode(PIN_LEVEL_FAULT, INPUT_PULLUP);
}


// ---------------------------------------------------------
// AUTOMATIC NUTRIENT SOLUTION MIXING PROCESS
// Non-blocking state machine using millis().
// ---------------------------------------------------------

void processAutoMix() {

  unsigned long now = millis();


  if (mixStep == 1) {

    // Step 1: Close valves and activate the mixing pump

    setRelay(PIN_VALVE_IN, false);

    setRelay(PIN_VALVE_DRAIN, false);

    setRelay(PIN_MAIN_PUMP, true);

    sendNextionCmd(
      "t_mode.txt=\"Automatic Mixing: pH Correction\""
    );

    mixStep = 2;

    mixTimer = now;
  }


  else if (mixStep == 2) {

    // Step 2: Adjust pH until it reaches the target range

    if (phValue >= phTargetMin && phValue <= phTargetMax) {

      setRelay(PIN_DOSE_PH_UP, false);

      setRelay(PIN_DOSE_PH_DOWN, false);

      mixStep = 3;

      mixTimer = now;

    }

    else if (now - mixTimer >= 2000) {

      mixTimer = now;

      if (phValue > phTargetMax) {

        setRelay(PIN_DOSE_PH_DOWN, true);

        setRelay(PIN_DOSE_PH_UP, false);

      }

      else {

        setRelay(PIN_DOSE_PH_UP, true);

        setRelay(PIN_DOSE_PH_DOWN, false);
      }
    }
  }


  else if (mixStep == 3) {

    // Step 3: Add component A

    setRelay(PIN_DOSE_A, true);

    sendNextionCmd(
      "t_mode.txt=\"Automatic Mixing: Component A\""
    );

    if (now - mixTimer >= doseDurationMs) {

      setRelay(PIN_DOSE_A, false);

      mixStep = 4;

      mixTimer = now;
    }
  }


  else if (mixStep == 4) {

    // Step 4: Mandatory 30-second interval (30000 ms)

    sendNextionCmd(
      "t_mode.txt=\"Automatic Mixing: 30-Second Pause\""
    );

    if (now - mixTimer >= 30000UL) {

      mixStep = 5;

      mixTimer = now;
    }
  }


  else if (mixStep == 5) {

    // Step 5: Add component B in the same proportion

    setRelay(PIN_DOSE_B, true);

    sendNextionCmd(
      "t_mode.txt=\"Automatic Mixing: Component B\""
    );

    if (now - mixTimer >= doseDurationMs) {

      setRelay(PIN_DOSE_B, false);

      mixStep = 0;

      currentMode = "WAIT_FEED";

      sendNextionCmd(
        "t_mode.txt=\"WAITING FOR NUTRIENT SOLUTION SUPPLY\""
      );
    }
  }
}


// ---------------------------------------------------------
// COMMAND PROCESSING
// Commands received through UART.
// ---------------------------------------------------------

void parseCommand(String cmd) {

  cmd.trim();


  if (cmd == "CMD:MODE:AUTO") {

    currentMode = "AUTO";

    mixStep = 0;
  }


  else if (cmd == "CMD:MODE:MANUAL") {

    currentMode = "MANUAL";

    mixStep = 0;
  }


  else if (cmd == "CMD:MODE:DRAIN") {

    currentMode = "DRAIN";

    setRelay(PIN_VALVE_IN, false);

    setRelay(PIN_VALVE_DRAIN, true);

    setRelay(PIN_MAIN_PUMP, true);
  }


  else if (cmd == "CMD:MODE:MIXING") {

    currentMode = "MIXING";

    mixStep = 1;
  }


  else if (cmd.startsWith("CMD:DAY:")) {

    dayCounter = constrain(
      cmd.substring(8).toInt(),
      0,
      100
    );
  }
}


// ---------------------------------------------------------
// MAIN LOOP
// Continuous system monitoring and control.
// ---------------------------------------------------------

void loop() {

  unsigned long now = millis();


  // 1. Continuous pump safety monitoring

  bool isLowLevel = (
    digitalRead(PIN_LEVEL_LOW) == HIGH
  );

  bool isSensorFault = (
    digitalRead(PIN_LEVEL_FAULT) == HIGH
  );


  if (isLowLevel || isSensorFault) {

    setRelay(PIN_MAIN_PUMP, false);
  }


  // 2. Process incoming UART commands

  if (Serial.available()) {

    String incoming = Serial.readStringUntil('\n');

    parseCommand(incoming);
  }


  // 3. Execute automatic mixing process

  if (currentMode == "MIXING" && mixStep > 0) {

    processAutoMix();
  }


  // 4. Periodically read sensors and transmit telemetry
  // Sensor update interval: 1000 milliseconds (1 second).

  if (now - lastTelemetryMs >= 1000) {

    lastTelemetryMs = now;

    int rawPh = analogRead(PIN_PH_ANALOG);

    int rawEc = analogRead(PIN_EC_ANALOG);


    // Convert analog readings into estimated values

    phValue = (rawPh / 1023.0) * 14.0;

    ecValue = (rawEc / 1023.0) * 5.0;


    // Send sensor values to the Nextion display

    sendNextionCmd(
      "t_ph.txt=\"" + String(phValue, 2) + "\""
    );

    sendNextionCmd(
      "t_ec.txt=\"" + String(ecValue, 2) + "\""
    );

    sendNextionCmd(
      "t_day.txt=\"" + String(dayCounter) + "\""
    );
  }
}
