"""
Glove production line simulator.

Publishes sensor readings for a simulated glove-dipping line to MQTT.
Models: conveyor speed, oven temperature, latex viscosity, output rate,
defect counter, plus injected realistic faults:
  - slow sensor drift (viscosity creeping up)
  - oven temperature spikes
  - progressive bearing degradation on a coater motor
"""
import json
import math
import random
import time

import paho.mqtt.client as mqtt

MQTT_HOST = "localhost"
MQTT_PORT = 1883
TOPIC = "factory/line1/sensors"
INTERVAL_SECONDS = 5

BOOT_TS = time.time()


def elapsed_hours() -> float:
    """Simulated line runtime in hours (1 real minute = 1 sim hour, sped up for demo)."""
    return (time.time() - BOOT_TS) / 60.0


def read_sensors() -> dict:
    t = elapsed_hours()

    # Conveyor speed: stable around 0.8 m/s with small noise
    conveyor_speed = 0.8 + random.gauss(0, 0.02)

    # Oven temperature: setpoint 140C, occasional spikes
    oven_temp = 140.0 + random.gauss(0, 1.5)
    if random.random() < 0.01:
        oven_temp += random.uniform(8, 15)  # spike event

    # Latex viscosity: slow upward drift (drip feeder running down)
    viscosity = 42.0 + 0.05 * t + random.gauss(0, 0.8)

    # Output rate: roughly proportional to conveyor speed, drops with viscosity drift
    output_per_hour = conveyor_speed * 5000 - max(0.0, viscosity - 45.0) * 40
    output_per_hour = max(0.0, output_per_hour + random.gauss(0, 50))

    # Defects per hour: rises with temp spikes and viscosity drift
    defect_rate = 2.0 + max(0.0, viscosity - 45.0) * 0.8 + max(0.0, oven_temp - 145.0) * 1.5
    defect_rate = max(0.0, defect_rate + random.gauss(0, 0.5))

    # Coater motor bearing degradation: health 1.0 -> 0.4 over 200 sim hours,
    # vibration rises as health falls
    bearing_health = max(0.4, 1.0 - t / 200.0)
    vibration = 2.5 + (1.0 - bearing_health) * 6.0 + random.gauss(0, 0.15)
    motor_temp = 55.0 + (1.0 - bearing_health) * 25.0 + random.gauss(0, 1.0)

    return {
        "ts": time.time(),
        "conveyor_speed_mps": round(conveyor_speed, 3),
        "oven_temp_c": round(oven_temp, 2),
        "latex_viscosity": round(viscosity, 2),
        "output_per_hour": round(output_per_hour),
        "defects_per_hour": round(defect_rate, 2),
        "motor_vibration_mm_s": round(vibration, 3),
        "motor_temp_c": round(motor_temp, 2),
        "bearing_health": round(bearing_health, 3),
    }


def main() -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="line1-simulator")
    client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
    client.loop_start()
    print(f"Publishing to {MQTT_HOST}:{MQTT_PORT} topic={TOPIC} every {INTERVAL_SECONDS}s")
    try:
        while True:
            reading = read_sensors()
            payload = json.dumps(reading)
            client.publish(TOPIC, payload, qos=1)
            print(payload, flush=True)
            time.sleep(INTERVAL_SECONDS)
    except KeyboardInterrupt:
        print("Simulator stopped.")


if __name__ == "__main__":
    main()
