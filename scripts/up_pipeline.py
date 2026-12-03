import os
import subprocess
import sys
from pathlib import Path

from generate_certs import generate_mqtt_tls_certs

CERT_NAMES = ("ca", "broker", "shared-device")


def mqtt_credentials():
    entries = dict(
        line.split("=", 1)
        for line in Path(".env").read_text(encoding="utf-8-sig").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    username = entries.get("MQTT_USERNAME", "").strip()
    password = entries.get("MQTT_PASSWORD", "").strip()
    if not username or not password:
        raise SystemExit("Preencha MQTT_USERNAME e MQTT_PASSWORD no .env existente.")
    return username, password


def main():
    paths = [Path("certs", f"{name}.{ext}") for name in CERT_NAMES for ext in ("crt", "key")]
    if not any(path.is_file() for path in paths if path.suffix == ".key"):
        generate_mqtt_tls_certs()
    if not all(path.is_file() for path in paths):
        raise SystemExit("Conjunto TLS incompleto em certs/. Restaure os arquivos correspondentes antes de subir.")

    if not Path(".env").exists():
        username = "bridge_" + subprocess.check_output(["openssl", "rand", "-hex", "8"], text=True).strip()
        password = subprocess.check_output(["openssl", "rand", "-hex", "16"], text=True).strip()
        generated = {"MQTT_USERNAME": username, "MQTT_PASSWORD": password}
        template = Path(".env.example").read_text(encoding="utf-8")
        content = "\n".join(
            f"{line.partition('=')[0]}={generated[line.partition('=')[0]]}"
            if line.partition("=")[0] in generated else line
            for line in template.splitlines()
        )
        fd = os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as dotenv:
            dotenv.write(content + "\n")
        print("[ENV] Credenciais locais geradas.", flush=True)

    username, password = mqtt_credentials()
    compose_env = dict(os.environ, MQTT_USERNAME=username, MQTT_PASSWORD=password)
    subprocess.run(["docker", "compose", "up", "-d", "--wait", "--wait-timeout", "180"],
                   env=compose_env, check=True)
    subprocess.run([sys.executable, "-u", "scripts/setup_bc_pipeline.py"], check=True)


if __name__ == "__main__":
    main()
