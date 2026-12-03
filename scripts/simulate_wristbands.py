import argparse
import json
import random
import ssl
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

INTERVAL = 5
ANOMALY_START = 120
ANOMALY_END = 300


def generate_reading(patient_id, is_anomaly):
    if is_anomaly:
        bpm = random.randint(121, 165)
        spo2 = round(random.uniform(86.0, 91.5), 1)
    else:
        bpm = round(random.gauss(75, 8))
        spo2 = round(min(100.0, max(90.0, random.gauss(97, 2))), 1)
    return {
        "patient_id": patient_id,
        "ts": datetime.now(timezone.utc).isoformat(),
        "bpm": bpm,
        "spo2": spo2,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ra-lider", required=True, help="Três últimos dígitos do RA do líder")
    parser.add_argument("--duration", type=int, default=360, help="Duração em segundos")
    args = parser.parse_args()
    if len(args.ra_lider) != 3 or not args.ra_lider.isascii() or not args.ra_lider.isdecimal():
        parser.error("--ra-lider requer exatamente três dígitos")
    if args.duration <= 0:
        parser.error("--duration deve ser positiva")

    target = f"P{args.ra_lider}"
    patient_ids = [f"P{i:03d}" for i in range(1, 11) if f"P{i:03d}" != target][:9] + [target]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.tls_set(
        ca_certs="certs/ca.crt",
        certfile="certs/shared-device.crt",
        keyfile="certs/shared-device.key",
        tls_version=ssl.PROTOCOL_TLS_CLIENT,
    )
    client.connect("127.0.0.1", 8883, 60)
    client.loop_start()
    print(f"[MQTTS] 10 pulseiras | alvo={target} | duração={args.duration}s", flush=True)
    start = time.monotonic()
    try:
        for elapsed in range(0, args.duration, INTERVAL):
            time.sleep(max(0, start + elapsed - time.monotonic()))
            in_window = ANOMALY_START <= elapsed < ANOMALY_END
            sent = []
            for patient_id in patient_ids:
                payload = generate_reading(patient_id, patient_id == target and in_window)
                topic = f"clinsense/pacientes/{patient_id}/telemetria"
                sent.append(client.publish(topic, json.dumps(payload), qos=1))
            for info in sent:
                info.wait_for_publish(timeout=5)
                if not info.is_published():
                    raise RuntimeError("Leitura sem confirmação MQTT")
            mode = "anomalia" if in_window else "normal"
            print(f"[MQTTS] t={elapsed:03d}s | {len(sent)} leituras confirmadas | {target}: {mode}", flush=True)
        time.sleep(max(0, start + args.duration - time.monotonic()))
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
