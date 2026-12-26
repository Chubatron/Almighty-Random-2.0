import os
import time
import subprocess
import json
import sys
import threading
from datetime import datetime

PACKAGE = "org.almighty.almightyrandom"
APP_DIR = f"/data/data/{PACKAGE}/files/app"
ADB = "adb.exe"

STATE_FILE = "sync_state.json"
DEVICE_STATE_FILE = "device_state.json"

# ==================== КОНФИГУРАЦИЯ ====================
# Файлы, лежащие в КОРНЕ проекта -> кладутся в корень APP_DIR
ROOT_FILES = [
    "main.py",
    "sound_manager.py",
    "fade_overlay.py",
    "rewarded_ads.py",
    "lucky_token.py",  # ← НОВЫЙ ФАЙЛ
    "camera_position", # новый файл
]

# Папки проекта: (локальная_папка, расширения_или_None, подпапка_в_APP_DIR)
#   расширения = None  -> берём все файлы, кроме мусора (.pyc/.pyo/.DS_Store)
PROJECT_DIRS = [
    ("screens",    (".py",),   "screens"),
    ("components", (".py",),   "components"),
    ("locales",    (".json",), "locales"),
    ("assets",     None,       "assets"),
]

IGNORED_EXT = ('.pyc', '.pyo', '.DS_Store')
# =====================================================


def get_adb_devices():
    """Получает список подключенных устройств"""
    result = subprocess.run(f"{ADB} devices", shell=True, capture_output=True, text=True,
                            encoding='utf-8', errors='ignore')
    lines = result.stdout.strip().split('\n')[1:]

    devices = []
    for line in lines:
        if line.strip() and 'device' in line:
            devices.append(line.split()[0])
    return devices


def load_selected_device():
    if os.path.exists(DEVICE_STATE_FILE):
        with open(DEVICE_STATE_FILE, 'r') as f:
            return json.load(f).get('device')
    return None


def save_selected_device(device):
    with open(DEVICE_STATE_FILE, 'w') as f:
        json.dump({'device': device}, f)


def select_device():
    print("=" * 50)
    print("🔍 Поиск подключенных устройств...")
    print("=" * 50)

    devices = get_adb_devices()
    if not devices:
        print("❌ Не найдено ни одного подключенного устройства!")
        return None

    print(f"\n✅ Найдено устройств: {len(devices)}\n")

    for i, device in enumerate(devices, 1):
        try:
            result = subprocess.run(f"{ADB} -s {device} shell getprop ro.product.model",
                                    shell=True, capture_output=True, text=True,
                                    encoding='utf-8', errors='ignore')
            print(f"  {i}. {device} - {result.stdout.strip()}")
        except:
            print(f"  {i}. {device}")

    print("\n" + "=" * 50)
    print(" 0. Выход")
    print("=" * 50)

    while True:
        try:
            choice = int(input("\n👉 Выберите устройство: "))
            if choice == 0:
                return None
            if 1 <= choice <= len(devices):
                selected = devices[choice - 1]
                print(f"\n✅ Выбрано устройство: {selected}")
                save_selected_device(selected)
                return selected
            print("❌ Неверный выбор")
        except ValueError:
            print("❌ Введите число!")
        except KeyboardInterrupt:
            return None


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, 'r') as f:
            return json.load(f)
    return {}


def save_state(state):
    with open(STATE_FILE, 'w') as f:
        json.dump(state, f)


def format_size(size):
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size < 1024.0:
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


# ==================== ОБЩИЕ ХЕЛПЕРЫ ДЛЯ ADB ====================

def remote_mkdir(device, remote_dir):
    subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} mkdir -p {remote_dir}"', shell=True)


def remote_chmod(device, remote_file):
    subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} chmod 644 {remote_file}"', shell=True)


def push_and_copy(device, local_path, remote_path):
    """Пушит локальный файл на устройство и кладёт в remote_path через run-as."""
    remote_dir = os.path.dirname(remote_path)
    if remote_dir:
        remote_mkdir(device, remote_dir)

    subprocess.run(f'{ADB} -s {device} push "{local_path}" /data/local/tmp/temp_file',
                   shell=True, capture_output=True)
    subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} cp /data/local/tmp/temp_file {remote_path}"',
                   shell=True)
    remote_chmod(device, remote_path)


def push_root_file(device, filename):
    """Кладёт файл из корня проекта в корень APP_DIR."""
    local_path = filename
    if not os.path.exists(local_path):
        return False

    subprocess.run(f'{ADB} -s {device} push "{local_path}" /data/local/tmp/',
                   shell=True, capture_output=True)
    base = os.path.basename(local_path)
    remote_path = f"{APP_DIR}/{base}"
    subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} cp /data/local/tmp/{base} {remote_path}"',
                   shell=True)
    remote_chmod(device, remote_path)
    return True


def restart_app(device):
    subprocess.run(f"{ADB} -s {device} shell am force-stop {PACKAGE}", shell=True)
    time.sleep(1)
    subprocess.run(f"{ADB} -s {device} shell am start -n {PACKAGE}/org.kivy.android.PythonActivity",
                   shell=True)
    print("✅ Приложение запущено")


def clear_pycache(device):
    subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} find {APP_DIR} -name *.pyc -delete"',
                   shell=True)


# ==================== ASSETS ====================

def get_assets_file_list(local_dir="assets"):
    files = []
    if not os.path.exists(local_dir):
        return files
    for root, dirs, filenames in os.walk(local_dir):
        for filename in filenames:
            if filename.endswith(IGNORED_EXT):
                continue
            full_path = os.path.join(root, filename)
            relative_path = os.path.relpath(full_path, local_dir).replace("\\", "/")
            files.append({
                "full_path": full_path,
                "relative_path": relative_path,
                "name": filename,
                "size": os.path.getsize(full_path),
            })
    return files


def list_assets_files_with_numbers(local_dir="assets"):
    files = get_assets_file_list(local_dir)
    if not files:
        print("❌ В папке assets нет файлов")
        return {}

    print("\n" + "=" * 70)
    print("📁 ФАЙЛЫ В ПАПКЕ assets (копирование с сохранением структуры):")
    print("=" * 70)

    files_by_folder = {}
    for file in files:
        folder = os.path.dirname(file["relative_path"]) or "(корень)"
        files_by_folder.setdefault(folder, []).append(file)

    file_number = 1
    file_map = {}
    for folder in sorted(files_by_folder.keys()):
        print(f"\n📂 {folder}/")
        for file in files_by_folder[folder]:
            print(f"   {file_number:3}. {file['name']} ({format_size(file['size'])}) -> {file['relative_path']}")
            file_map[file_number] = file
            file_number += 1

    print(f"\n📊 Всего файлов: {len(files)}")
    return file_map


def _parse_selection(choice_str, total):
    """Парсит '1,3,5' или '1-5' или 'a'. Возвращает set чисел."""
    if choice_str == 'a':
        return set(range(1, total + 1))
    selected = set()
    for part in choice_str.replace(' ', '').split(','):
        if '-' in part:
            try:
                start, end = map(int, part.split('-'))
                for num in range(start, end + 1):
                    if 1 <= num <= total:
                        selected.add(num)
            except:
                print(f"⚠️ Неверный диапазон: {part}")
        else:
            try:
                num = int(part)
                if 1 <= num <= total:
                    selected.add(num)
                else:
                    print(f"⚠️ Число {num} вне диапазона (1-{total})")
            except:
                print(f"⚠️ Неверный ввод: {part}")
    return selected


def copy_single_file_to_assets(device):
    print("\n" + "=" * 50)
    print("📋 КОПИРОВАНИЕ ФАЙЛА В assets")
    print("=" * 50)

    file_map = list_assets_files_with_numbers("assets")
    if not file_map:
        return

    while True:
        try:
            choice = int(input(f"\n👉 Выберите номер файла (1-{len(file_map)}) или 0: "))
            if choice == 0:
                return
            if 1 <= choice <= len(file_map):
                selected = file_map[choice]
                break
            print(f"❌ Введите число от 1 до {len(file_map)}")
        except ValueError:
            print("❌ Введите число!")

    if input(f"\n🔄 Скопировать {selected['relative_path']}? (y/n): ").lower() != 'y':
        print("❌ Отменено")
        return

    target_file = f"{APP_DIR}/assets/{selected['relative_path']}"
    print(f"\n🚀 Копирую в {target_file}...")
    push_and_copy(device, selected['full_path'], target_file)
    print(f"✅ Файл скопирован: {selected['relative_path']}")

    if input("\n🔄 Перезапустить приложение? (y/n): ").lower() == 'y':
        restart_app(device)


def copy_multiple_files_to_assets(device):
    print("\n" + "=" * 50)
    print("📋 КОПИРОВАНИЕ НЕСКОЛЬКИХ ФАЙЛОВ В assets")
    print("=" * 50)

    file_map = list_assets_files_with_numbers("assets")
    if not file_map:
        return

    print("\n💡 Номера через запятую (1,3,5), диапазон (1-5), 'a' — все, '0' — выход")
    while True:
        choice = input("\n👉 Выберите файлы: ").strip().lower()
        if choice == '0':
            return
        selected = _parse_selection(choice, len(file_map))
        if selected:
            print(f"✅ Выбрано файлов: {len(selected)}")
            break
        print("❌ Не выбрано ни одного файла!")

    print("\n📋 Выбранные файлы:")
    for num in sorted(selected):
        print(f"   {num}. {file_map[num]['relative_path']}")

    if input(f"\n🔄 Скопировать {len(selected)} файл(ов)? (y/n): ").lower() != 'y':
        print("❌ Отменено")
        return

    success = failed = 0
    for num in sorted(selected):
        info = file_map[num]
        target = f"{APP_DIR}/assets/{info['relative_path']}"
        print(f"\n📄 {info['relative_path']}")
        try:
            push_and_copy(device, info['full_path'], target)
            print("   ✅ Скопирован")
            success += 1
        except Exception as e:
            print(f"   ❌ Ошибка: {e}")
            failed += 1

    print(f"\n✅ Успешно: {success}/{len(selected)}")
    if failed:
        print(f"❌ Ошибок: {failed}")

    if input("\n🔄 Перезапустить приложение? (y/n): ").lower() == 'y':
        restart_app(device)


def check_assets(device):
    print("\n" + "=" * 50)
    print("🔍 ПРОВЕРКА ФАЙЛОВ ASSETS")
    print("=" * 50)

    result = subprocess.run(
        f'{ADB} -s {device} shell "run-as {PACKAGE} find {APP_DIR}/assets -type d 2>/dev/null"',
        shell=True, capture_output=True, text=True, encoding='utf-8', errors='ignore')
    print("\n📁 Структура папок assets:")
    for line in result.stdout.strip().split('\n'):
        if line:
            print(f"   {line}")

    result = subprocess.run(
        f'{ADB} -s {device} shell "run-as {PACKAGE} find {APP_DIR}/assets -name *.png 2>/dev/null"',
        shell=True, capture_output=True, text=True, encoding='utf-8', errors='ignore')
    print("\n🖼️ Найденные PNG файлы:")
    for line in result.stdout.strip().split('\n'):
        if line:
            print(f"   {line}")

    test_path = f"{APP_DIR}/assets/images/buttons/neon_button.png"
    result = subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} ls -la {test_path} 2>/dev/null"',
                            shell=True, capture_output=True, text=True, encoding='utf-8', errors='ignore')
    print(f"\n🔍 Проверка neon_button.png:")
    print(f"   {'✅ НАЙДЕН' if result.stdout.strip() else '❌ НЕ НАЙДЕН'}: {test_path}")


# ==================== СИНХРОНИЗАЦИЯ ====================

def sync_file(filepath, device):
    """Синхронизирует ОДИН файл на устройстве, используя конфиг."""
    normalized = filepath.replace("\\", "/")
    print(f"🔄 {normalized}")

    # 1. Файлы из корня проекта
    if normalized in ROOT_FILES:
        push_root_file(device, normalized)
        print(f"   ✅ {normalized}")
        return

    # 2. Файлы внутри папок проекта
    for local_dir, _, remote_sub in PROJECT_DIRS:
        prefix = f"{local_dir}/"
        if normalized.startswith(prefix):
            relative_path = normalized[len(prefix):]
            target_file = f"{APP_DIR}/{remote_sub}/{relative_path}"
            push_and_copy(device, normalized, target_file)
            print(f"   ✅ {relative_path}")
            return

    print(f"   ⚠️ Не знаю, куда синхронизировать {normalized} (проверьте конфиг)")


def sync_directory(local_dir, remote_dir, device):
    """Синхронизирует целую папку (не удаляя существующие файлы)."""
    if not os.path.exists(local_dir):
        print(f"⚠️ Папка {local_dir} не существует")
        return

    print(f"📁 Синхронизация {local_dir}/")
    remote_mkdir(device, remote_dir)

    for root, dirs, files in os.walk(local_dir):
        for file in files:
            if file.endswith(IGNORED_EXT):
                continue
            local_path = os.path.join(root, file)
            relative_path = os.path.relpath(local_path, local_dir).replace("\\", "/")
            remote_path = f"{remote_dir}/{relative_path}"
            push_and_copy(device, local_path, remote_path)
            print(f"   ✅ {relative_path}")


# ==================== ВЫБОРОЧНАЯ СИНХРОНИЗАЦИЯ ====================

def _build_folder_menu():
    """Строит словарь пунктов меню из конфига."""
    items = {}
    idx = 1

    for d in PROJECT_DIRS:
        local_dir, _, remote_sub = d
        items[str(idx)] = {
            "name": local_dir,
            "local": local_dir,
            "remote": f"{APP_DIR}/{remote_sub}",
            "is_file": False,
        }
        idx += 1

    for f in ROOT_FILES:
        items[str(idx)] = {
            "name": f,
            "local": f,
            "remote": f"{APP_DIR}/{f}",
            "is_file": True,
        }
        idx += 1

    return items


def sync_selected_folders(device):
    print("\n" + "=" * 50)
    print("📁 ВЫБОРОЧНАЯ СИНХРОНИЗАЦИЯ")
    print("=" * 50)

    folders = _build_folder_menu()
    available = []

    for key, item in folders.items():
        exists = os.path.exists(item["local"])
        suffix = " (файл)" if item.get("is_file") else "/"
        status = "" if exists else " [НЕ СУЩЕСТВУЕТ]"
        print(f" {key}. {item['name']}{suffix}{status}")
        if exists:
            available.append(key)

    print("\n a. Выбрать все")
    print(" 0. Назад")
    print("=" * 50)

    while True:
        choice = input("\n👉 Выберите (через запятую, например: 1,2,5): ").strip().lower()
        if choice == '0':
            return
        if choice == 'a':
            selected_keys = available
            break

        selected_keys = []
        for part in choice.replace(' ', '').split(','):
            if part in available:
                selected_keys.append(part)
            elif part in folders:
                print(f"⚠️ {folders[part]['name']} не существует локально")
            else:
                print(f"❌ Неверный выбор: {part}")

        if selected_keys:
            break
        print("❌ Не выбрано ни одного элемента!")

    names = ', '.join(folders[k]['name'] for k in selected_keys)
    if input(f"\n🔄 Синхронизировать: {names}? (y/n): ").lower() != 'y':
        print("❌ Отменено")
        return

    # Останавливаем приложение, если есть что-то кроме assets
    only_assets = all(folders[k]['name'] == 'assets' for k in selected_keys)
    if not only_assets:
        print("⏹️ Останавливаем приложение...")
        subprocess.run(f"{ADB} -s {device} shell am force-stop {PACKAGE}", shell=True)
        time.sleep(1)

    print("\n🚀 Начинаю синхронизацию...\n")
    for key in selected_keys:
        item = folders[key]
        if item.get("is_file"):
            print(f"\n📄 {item['name']}")
            if push_root_file(device, item["local"]):
                print(f"   ✅ {item['name']}")
            else:
                print("   ❌ Файл не найден!")
        else:
            sync_directory(item["local"], item["remote"], device)

    print("\n🧹 Очищаем Python кэш...")
    clear_pycache(device)

    print("\n" + "=" * 50)
    print("✅ СИНХРОНИЗАЦИЯ ЗАВЕРШЕНА")
    print("=" * 50)

    if not only_assets:
        print("\n🔄 Перезапускаем приложение...")
        time.sleep(1)
        subprocess.run(f"{ADB} -s {device} shell am start -n {PACKAGE}/org.kivy.android.PythonActivity",
                       shell=True)

    if input("\n📋 Показать логи приложения? (y/n): ").lower() == 'y':
        show_app_logs(device)


# ==================== ПОЛНОЕ ОБНОВЛЕНИЕ ====================

def full_update(device):
    print("\n" + "=" * 50)
    print("🔄 ПОЛНОЕ ОБНОВЛЕНИЕ (С ОЧИСТКОЙ)")
    print("=" * 50)
    print("⚠️ Удалит ВСЕ файлы приложения, включая assets!")
    print("=" * 50)

    if input("\nВы уверены? (yes/no): ").lower() != 'yes':
        print("❌ Отменено")
        return False

    print("\n🚀 Начинаю обновление...\n")
    print("⏹️ Останавливаем приложение...")
    subprocess.run(f"{ADB} -s {device} shell am force-stop {PACKAGE}", shell=True)
    time.sleep(1)

    # Очищаем папки из конфига
    print("🗑️ Очищаем старые папки...")
    for local_dir, _, remote_sub in PROJECT_DIRS:
        subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} rm -rf {APP_DIR}/{remote_sub}"', shell=True)
        subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} mkdir -p {APP_DIR}/{remote_sub}"', shell=True)
        print(f"   ✅ {remote_sub}")

    # Корневые файлы
    for f in ROOT_FILES:
        if os.path.exists(f):
            print(f"\n📄 {f}")
            push_root_file(device, f)

    # Папки
    for local_dir, _, remote_sub in PROJECT_DIRS:
        if os.path.exists(local_dir):
            sync_directory(local_dir, f"{APP_DIR}/{remote_sub}", device)

    print("\n🧹 Очищаем кэш...")
    subprocess.run(f'{ADB} -s {device} shell "run-as {PACKAGE} rm -rf {APP_DIR}/__pycache__"', shell=True)
    clear_pycache(device)

    check_assets(device)
    show_app_logs(device)

    print("\n" + "=" * 50)
    print("✅ ОБНОВЛЕНИЕ ЗАВЕРШЕНО")
    print("=" * 50)
    return True


# ==================== ОТСЛЕЖИВАНИЕ ====================

def get_all_files():
    """Собирает все файлы для отслеживания на основе конфига."""
    files = []

    # Корневые файлы
    for f in ROOT_FILES:
        if os.path.exists(f):
            files.append(f)

    # Файлы в папках
    for local_dir, exts, _ in PROJECT_DIRS:
        if not os.path.exists(local_dir):
            continue
        for root, dirs, filenames in os.walk(local_dir):
            for filename in filenames:
                if filename.endswith(IGNORED_EXT):
                    continue
                # Если заданы расширения — фильтруем по ним
                if exts is not None and not filename.endswith(exts):
                    continue
                full_path = os.path.join(root, filename).replace("\\", "/")
                files.append(full_path)

    return files


# ==================== ЛОГИ ====================

def show_app_logs(device):
    print("\n" + "=" * 60)
    print("📋 ЛОГИ ПРИЛОЖЕНИЯ AlmightyRandom")
    print("=" * 60)

    subprocess.run(f"{ADB} -s {device} logcat -c", shell=True)
    subprocess.run(f"{ADB} -s {device} shell am start -n {PACKAGE}/org.kivy.android.PythonActivity",
                   shell=True)
    print("⏳ Ждём 5 секунд...")
    time.sleep(5)

    result = subprocess.run(
        f'{ADB} -s {device} logcat -d | findstr /i "{PACKAGE} python Kivy Traceback FATAL AndroidRuntime"',
        shell=True, capture_output=True, text=True, encoding='utf-8', errors='ignore')

    if result.stdout:
        lines = result.stdout.strip().split('\n')[-100:]
        error_found = False
        for line in lines:
            if any(x in line for x in ('FATAL', 'Exception', 'Traceback', 'Error')):
                print(f"\033[91m{line}\033[0m")
                error_found = True
            elif 'Warning' in line or 'WARNING' in line:
                print(f"\033[93m{line}\033[0m")
            else:
                print(line)
        if not error_found:
            print("\n✅ Нет критических ошибок")
    else:
        print("❌ Нет логов")

    status = subprocess.run(f"{ADB} -s {device} shell pidof {PACKAGE}",
                            shell=True, capture_output=True, text=True,
                            encoding='utf-8', errors='ignore')
    print("\n" + "=" * 60)
    if status.stdout.strip():
        print(f"✅ ПРИЛОЖЕНИЕ ЗАПУЩЕНО (PID: {status.stdout.strip()})")
    else:
        print("❌ ПРИЛОЖЕНИЕ НЕ ЗАПУЩЕНО ИЛИ УПАЛО")

    log_file = f"app_logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    with open(log_file, 'w', encoding='utf-8') as f:
        f.write("ЛОГИ ПРИЛОЖЕНИЯ AlmightyRandom\n" + "=" * 60 + "\n\n")
        if result.stdout:
            f.write(result.stdout)
    print(f"\n📁 Логи сохранены в: {log_file}")


def interactive_log_viewer(device):
    print("\n" + "=" * 60)
    print("📋 ИНТЕРАКТИВНЫЙ ПРОСМОТР ЛОГОВ")
    print("=" * 60)

    input("\n👉 ENTER для начала записи...")

    subprocess.run(f"{ADB} -s {device} logcat -c", shell=True)
    subprocess.run(f"{ADB} -s {device} shell am start -n {PACKAGE}/org.kivy.android.PythonActivity",
                   shell=True)

    print("\n⏳ ИДЕТ ЗАПИСЬ ЛОГОВ...")
    print("📱 Выполните действия в приложении\n")

    log_data = []
    stop_logging = False

    def collect_logs():
        nonlocal stop_logging
        process = subprocess.Popen(
            f'{ADB} -s {device} logcat -v time',
            shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding='utf-8', errors='ignore', bufsize=1
        )
        while not stop_logging:
            try:
                line = process.stdout.readline()
                if line and (PACKAGE in line or 'python' in line.lower() or 'kivy' in line.lower()):
                    log_data.append(line)
                    print(f"   {line.strip()}")
            except:
                break
        process.terminate()

    threading.Thread(target=collect_logs, daemon=True).start()
    input("\n👉 ENTER для остановки...")

    print("\n⏹️ Останавливаем запись...")
    stop_logging = True
    time.sleep(0.5)

    print("\n" + "=" * 60)
    print("📋 СОБРАННЫЕ ЛОГИ:")
    print("=" * 60)

    if log_data:
        keyboard_logs = [l for l in log_data if 'KEYBOARD' in l]
        error_logs = [l for l in log_data if any(x in l.upper() for x in ('ERROR', 'FATAL', 'EXCEPTION'))]
        other_logs = [l for l in log_data if l not in keyboard_logs and l not in error_logs]

        if keyboard_logs:
            print(f"\n⌨️ ЛОГИ КЛАВИАТУРЫ ({len(keyboard_logs)}):")
            for line in keyboard_logs[-50:]:
                print(f"   {line.strip()}")
        if error_logs:
            print(f"\n❌ ОШИБКИ ({len(error_logs)}):")
            for line in error_logs[-20:]:
                print(f"\033[91m{line.strip()}\033[0m")
        if other_logs:
            print(f"\n📝 ДРУГИЕ ЛОГИ ({len(other_logs)}):")
            for line in other_logs[-20:]:
                print(f"   {line.strip()}")

        log_file = f"app_logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        with open(log_file, 'w', encoding='utf-8') as f:
            f.write("ЛОГИ ПРИЛОЖЕНИЯ\n" + "=" * 60 + "\n")
            for line in log_data:
                f.write(line)
        print(f"\n📁 Логи сохранены: {log_file}")
    else:
        print("❌ Логи не собраны!")

    print("\n" + "=" * 60)
    print("✅ ЗАВЕРШЕНО")
    print("=" * 60)


# ==================== МЕНЮ ====================

def main_menu(device):
    print("\n" + "=" * 50)
    print(f"📱 УСТРОЙСТВО: {device}")
    print("=" * 50)
    print(" 1. Обычный режим (отслеживание изменений)")
    print(" 2. Полное обновление (ОПАСНО - удаляет всё!)")
    print(" 3. Выборочная синхронизация (БЕЗОПАСНО)")
    print(" 4. Копировать файл(ы) в assets (БЕЗОПАСНО)")
    print(" 5. Проверить assets")
    print(" 6. Посмотреть логи приложения")
    print(" 7. ИНТЕРАКТИВНЫЙ ПРОСМОТР ЛОГОВ")
    print(" 8. Сменить устройство")
    print(" 0. Выход")
    print("=" * 50)

    while True:
        try:
            choice = int(input("\n👉 Выберите режим: "))
            if choice == 0:
                return False
            if choice == 1:
                return "normal"
            if choice == 2:
                full_update(device)
                return "restart"
            if choice == 3:
                sync_selected_folders(device)
                return "restart"
            if choice == 4:
                print("\n 1. Один файл")
                print(" 2. Несколько файлов")
                print(" 0. Назад")
                sub = input("\n👉 Выберите: ")
                if sub == '1':
                    copy_single_file_to_assets(device)
                elif sub == '2':
                    copy_multiple_files_to_assets(device)
            elif choice == 5:
                check_assets(device)
            elif choice == 6:
                show_app_logs(device)
            elif choice == 7:
                interactive_log_viewer(device)
            elif choice == 8:
                return "change_device"
            else:
                print("❌ Неверный выбор")
        except ValueError:
            print("❌ Введите число")
        except KeyboardInterrupt:
            return False


# ==================== MAIN ====================

print("=" * 50)
print("🚀 СИНХРОНИЗАЦИЯ ПРОЕКТА")
print("=" * 50)

try:
    subprocess.run(f"{ADB} version", shell=True, capture_output=True, check=True)
except:
    print("❌ ADB не найден!")
    input("Enter для выхода...")
    exit(1)

while True:
    selected_device = load_selected_device()
    if selected_device and selected_device not in get_adb_devices():
        print(f"⚠️ Устройство {selected_device} не найдено")
        selected_device = None

    if not selected_device:
        selected_device = select_device()
        if not selected_device:
            exit(0)

    mode = main_menu(selected_device)

    if mode == "normal":
        break
    if mode == "change_device":
        if os.path.exists(DEVICE_STATE_FILE):
            os.remove(DEVICE_STATE_FILE)
        continue
    if mode == "restart":
        continue
    exit(0)

print(f"\n📱 Работа с устройством: {selected_device}")
print("=" * 50)
print("👀 ОТСЛЕЖИВАНИЕ ИЗМЕНЕНИЙ")
print("=" * 50)
print("Сохраняйте файлы (Ctrl+S) для синхронизации")
print("Ctrl+C для выхода")
print("=" * 50)

state = load_state()
files_to_watch = get_all_files()

print(f"\nОтслеживается {len(files_to_watch)} файлов:")
for f in files_to_watch:
    print(f"   • {f}")
    if f not in state:
        state[f] = 0
save_state(state)

try:
    while True:
        changed = False
        for file in files_to_watch:
            if os.path.exists(file):
                mtime = os.path.getmtime(file)
                if mtime != state.get(file, 0):
                    state[file] = mtime
                    changed = True
                    print(f"\n📝 {file}")
                    sync_file(file, selected_device)
                    save_state(state)
        if not changed:
            time.sleep(1)
except KeyboardInterrupt:
    print("\n\n👋 Завершение...")
    save_state(state)