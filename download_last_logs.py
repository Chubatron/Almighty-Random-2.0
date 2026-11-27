#!/usr/bin/env python3
"""
download_last_logs.py — скачивает последние N логов с Android-устройства.

Требования:
  - adb в PATH
  - USB-отладка включена
  - приложение уже запускалось хотя бы раз (папка logs существует)

Использование:
  python download_last_logs.py            # последние 10 логов
  python download_last_logs.py -n 5       # последние 5
  python download_last_logs.py -o ./my_logs
"""

import argparse
import os
import re
import subprocess
import sys


PACKAGE = "org.almighty.almightyrandom"
DEVICE_LOG_DIR = f"/data/data/{PACKAGE}/files/logs"

# Имя файла в main.py: log_name = 'almighty_%y-%m-%d_%H-%M-%S.txt'
# Сортировка по имени = сортировка по дате/времени (формат %y-%m-%d_%H-%M-%S).
LOG_NAME_RE = re.compile(r"^almighty_\d{2}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.txt$")


def run_adb(args, check=True):
    """Запускает adb с аргументами и возвращает stdout (str)."""
    cmd = ["adb"] + args
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=check,
            text=True,
        )
        return res.stdout
    except FileNotFoundError:
        print("[ERROR] adb не найден в PATH. Установите platform-tools.", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] adb {' '.join(args)} вернул код {e.returncode}", file=sys.stderr)
        if e.stderr:
            print(e.stderr, file=sys.stderr)
        sys.exit(1)


def list_device_logs():
    """Возвращает список имён файлов логов на устройстве (только наши)."""
    # run-as нужен, потому что /data/data/<pkg>/files доступен только приложению.
    # run-as работает для debuggable-сборок (buildozer android debug — да).
    out = run_adb(["shell", f"run-as {PACKAGE} ls {DEVICE_LOG_DIR}"], check=False)
    if not out.strip():
        # fallback: попробовать без run-as (например, если устройство rooted)
        out = run_adb(["shell", f"ls {DEVICE_LOG_DIR}"], check=False)

    names = []
    for line in out.splitlines():
        name = line.strip()
        if LOG_NAME_RE.match(name):
            names.append(name)
    return names


def download_file(device_name, local_dir):
    """Скачивает один файл лога с устройства в local_dir."""
    local_path = os.path.join(local_dir, device_name)

    # adb exec-out run-as ... cat — надёжнее, чем adb pull (pull не умеет run-as).
    cmd = ["adb", "exec-out", f"run-as {PACKAGE} cat {DEVICE_LOG_DIR}/{device_name}"]
    try:
        with open(local_path, "wb") as f:
            res = subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, check=True)
        return local_path, os.path.getsize(local_path)
    except subprocess.CalledProcessError as e:
        print(f"[WARN] не удалось скачать {device_name}: {e.stderr.decode(errors='ignore')}",
              file=sys.stderr)
        if os.path.exists(local_path):
            os.remove(local_path)
        return None, 0


def main():
    parser = argparse.ArgumentParser(description="Скачать последние логи Almighty Random")
    parser.add_argument("-n", "--num", type=int, default=10, help="сколько последних логов (по умолчанию 10)")
    parser.add_argument("-o", "--out", default="./logs_from_device", help="локальная папка для сохранения")
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)

    print(f"[*] Устройство: {run_adb(['get-state']).strip()}")
    print(f"[*] Папка на устройстве: {DEVICE_LOG_DIR}")
    print(f"[*] Запрашиваю список логов...")

    names = list_device_logs()
    if not names:
        print("[!] Логи не найдены. Проверьте, что приложение запускалось и PACKAGE совпадает.")
        sys.exit(2)

    names.sort()  # по имени = по времени (%y-%m-%d_%H-%M-%S)
    last = names[-args.num:]
    print(f"[*] Всего логов: {len(names)}, качаю последние {len(last)}")

    ok = 0
    total_bytes = 0
    for i, name in enumerate(last, 1):
        print(f"    [{i}/{len(last)}] {name} ... ", end="", flush=True)
        path, size = download_file(name, args.out)
        if path:
            print(f"OK ({size} B)")
            ok += 1
            total_bytes += size
        else:
            print("FAIL")

    print(f"\n[✓] Скачано {ok} из {len(last)} файлов, {total_bytes} байт.")
    print(f"[✓] Локальная папка: {os.path.abspath(args.out)}")


if __name__ == "__main__":
    main()