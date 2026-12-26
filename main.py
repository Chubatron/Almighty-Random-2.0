# main.py
import os
import sys
import json
import traceback

# ============================================================================
# ЛОГИРОВАНИЕ — ДОЛЖНО БЫТЬ ДО ИМПОРТА KIVY APP / WINDOW
# Защита от повторной конфигурации Logger, если main.py случайно
# импортируется второй раз (from main import ...). Без этой защиты
# Kivy Logger падает с "Too many logfile, remove them".
#
# ВАЖНО: импорт _platform вынесен из блока if, потому что он используется
# и в _install_java_uncaught_handler() ниже — а при повторном импорте
# блок if пропускается, и _platform должен быть уже определён.
# ============================================================================
import builtins
from kivy.utils import platform as _platform   # ← всегда доступен

if not getattr(builtins, '_ALMIGHTY_LOG_CONFIGURED', False):
    from kivy.config import Config

    if _platform == 'android':
        _LOG_DIR = '/data/data/org.almighty.almightyrandom/files/logs'
    else:
        _LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')

    try:
        os.makedirs(_LOG_DIR, exist_ok=True)
    except Exception as _e:
        _LOG_DIR = '.'
        print(f"[LOG] cannot create log dir: {_e}, fallback to '.'")

    Config.set('kivy', 'log_level', 'info')
    Config.set('kivy', 'log_dir', _LOG_DIR)
    Config.set('kivy', 'log_name', 'almighty_%y-%m-%d_%H-%M-%S.txt')
    Config.set('kivy', 'log_maxfiles', '10')

    builtins._ALMIGHTY_LOG_CONFIGURED = True
    builtins._ALMIGHTY_LOG_DIR = _LOG_DIR

from kivy.logger import Logger

_LOG_DIR = getattr(builtins, '_ALMIGHTY_LOG_DIR', '.')


# ============================================================================
# ГЛОБАЛЬНЫЙ ПЕРЕХВАТ PYTHON-ИСКЛЮЧЕНИЙ
# ============================================================================
def _global_excepthook(exc_type, exc_value, exc_tb):
    try:
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        Logger.error("CRASH: " + tb_text)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)


sys.excepthook = _global_excepthook


# ============================================================================
# JAVA UNCAUGHT EXCEPTION HANDLER (Android) — ловит Java-краши UI-потока.
# C-level SIGSEGV не ловит, но Java-исключения (например, в SDLActivity) — да.
# На ПК этот блок не выполняется (выходим по _platform != 'android').
# ============================================================================
def _install_java_uncaught_handler():
    if _platform != 'android':
        return
    try:
        from jnius import autoclass, PythonJavaClass, java_method

        class _JavaHandler(PythonJavaClass):
            __javainterfaces__ = ['java/lang/Thread$UncaughtExceptionHandler']
            __javacontext__ = 'app'

            @java_method('(Ljava/lang/Thread;Ljava/lang/Throwable;)V')
            def uncaughtException(self, thread, throwable):
                try:
                    from java.io import StringWriter, PrintWriter  # noqa: F401
                    sw = StringWriter()
                    pw = PrintWriter(sw)
                    throwable.printStackTrace(pw)
                    pw.flush()
                    stack = sw.toString()
                    Logger.error("JAVA_CRASH: " + str(stack))
                except Exception:
                    Logger.error(f"JAVA_CRASH: {throwable}")

        Thread = autoclass('java.lang.Thread')
        handler = _JavaHandler()
        Thread.setDefaultUncaughtExceptionHandler(handler)
        Logger.info("[LOG] Java uncaught exception handler installed")
    except Exception as e:
        Logger.warning(f"[LOG] Cannot install Java handler: {e}")


_install_java_uncaught_handler()


# ============================================================================
# ДАЛЬШЕ — ВАШ ОРИГИНАЛЬНЫЙ КОД
# ============================================================================
import importlib
from kivy.app import App
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.core.window import Window
from kivy.utils import platform
from kivy.clock import Clock
from kivy.uix.label import Label
from kivy.uix.floatlayout import FloatLayout  # ✅ FADE: нужен для root-layout
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import Metrics

SHOW_SCREEN_DEBUG_OVERLAY = True


# ✅ RUN_ON_UI_THREAD: вызов Android UI API из python-потока.
# На Android настоящий декоратор, на ПК — заглушка.
if platform == 'android':
    try:
        from android.runnable import run_on_ui_thread
    except ImportError:
        def run_on_ui_thread(f):
            return f
else:
    def run_on_ui_thread(f):
        return f


# ============================================================================
# KIVMOB — ИМПОРТ И ИНИЦИАЛИЗАЦИЯ (только Android)
# На ПК KivMob недоступен, поэтому оборачиваем в try/except.
# ============================================================================
_KIVMOB_AVAILABLE = False
try:
    from kivmob import KivMob, TestIds, BannerListenerInterface
    _KIVMOB_AVAILABLE = True
except Exception as _e:
    Logger.warning(f"[ADS] KivMob import failed (normal on PC): {_e}")

# Менеджер рекламы за вознаграждение (официальный тестовый Rewarded ID от Google)
_REWARDED_ADS_AVAILABLE = False
try:
    from rewarded_ads import (
        TEST_REWARDED_UNIT_ID,
        PROD_REWARDED_UNIT_ID,
        SHOW_REWARDED_DEBUG_WIDGET,
        get_screen_tag,
        RewardedAdsManager,
        RewardedDebugWidget,
    )
    _REWARDED_ADS_AVAILABLE = True
except Exception as _e:
    TEST_REWARDED_UNIT_ID = "ca-app-pub-3940256099942544/5224354917"
    PROD_REWARDED_UNIT_ID = TEST_REWARDED_UNIT_ID
    SHOW_REWARDED_DEBUG_WIDGET = False
    def get_screen_tag(screen_name):
        return "P"
    RewardedAdsManager = None
    RewardedDebugWidget = None
    Logger.warning(f"[ADS] rewarded_ads module import failed: {_e}")
# ============================================================================


class ScreenDebugOverlay(Label):
    """Отладочный оверлей размеров и состояния экрана: X по центру, Y на 1/3."""

    def __init__(self, app, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        self.size_hint = (None, None)
        self.pos_hint = {'center_x': 0.5, 'center_y': 1.0 / 3.0}
        self.halign = 'center'
        self.valign = 'middle'
        self.font_size = '13sp'
        self.bold = True
        self.color = (1, 0.95, 0.3, 1)
        self.outline_color = (0, 0, 0, 0.95)
        self.outline_width = 2
        self._last_event = 'INIT'
        self._event_count = 0

        with self.canvas.before:
            self._bg_color = Color(0, 0, 0, 0.65)
            self._bg_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[8])

        self.bind(pos=self._sync_bg, size=self._sync_bg, texture_size=self._sync_size)
        Window.bind(size=self._on_win_resize)
        self._ev = Clock.schedule_interval(lambda dt: self.refresh(), 0.25)
        self.refresh()

    def on_touch_down(self, touch):
        return False

    def on_touch_move(self, touch):
        return False

    def on_touch_up(self, touch):
        return False

    def _sync_bg(self, *args):
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size

    def _sync_size(self, *args):
        tw, th = self.texture_size
        self.size = (tw + 28, th + 18)
        self._sync_bg()

    def _on_win_resize(self, *args):
        self.mark_event('RESIZE')

    def mark_event(self, tag):
        self._last_event = tag
        self._event_count += 1
        self.refresh()

    def _get_sys_ui_hex(self):
        if platform != 'android':
            return 'pc'
        try:
            from jnius import autoclass
            activity = autoclass('org.kivy.android.PythonActivity').mActivity
            vis = activity.getWindow().getDecorView().getSystemUiVisibility()
            return f'0x{vis:x}'
        except Exception:
            return 'err'

    def refresh(self):
        ww, wh = Window.size
        sw, sh = Window.system_size
        sm = getattr(self.app, 'sm', None)
        cur = getattr(sm, 'current', None) if sm else None
        cur_screen = sm.current_screen if (sm and cur) else None
        layout = getattr(cur_screen, 'layout', None)
        lw = int(layout.width) if layout else 0
        lh = int(layout.height) if layout else 0

        cam = getattr(camera_detector, 'position', None) if camera_detector else '?'

        lines = [
            f'WIN: {int(ww)}x{int(wh)} | SYS: {int(sw)}x{int(sh)}',
            f'SCR: {cur or "-"} | LAY: {lw}x{lh}',
            f'CAM: {cam or "?"} | DPI: {Metrics.dpi:.0f} | UI: {self._get_sys_ui_hex()}',
            f'EVT: {self._last_event} #{self._event_count}',
        ]
        self.text = '\n'.join(lines)
        self._sync_size()

    def stop(self):
        if self._ev is not None:
            try:
                self._ev.cancel()
            except Exception:
                pass
            self._ev = None
        try:
            Window.unbind(size=self._on_win_resize)
        except Exception:
            pass


class _AppBannerListener(
    BannerListenerInterface if _KIVMOB_AVAILABLE else object
):
    """Forwards real AdMob banner events to AlmightyRandomApp."""

    def __init__(self, app):
        self.app = app

    def on_banner_loaded(self):
        self.app._on_banner_loaded()

    def on_banner_failed(self, message, error_code):
        self.app._on_banner_failed(message, error_code)


# --- ФУНКЦИЯ ДЛЯ ДИНАМИЧЕСГО ИМПОРТА ЭКРАНА ---
def get_screen_class(screen_name, screen_file, class_name):
    """Динамически импортирует класс экрана, всегда загружая свежую версию.

    screen_file может быть как 'menu_screen', так и 'draw.draw_main' —
    importlib корректно разберёт вложенные пути.
    """
    try:
        module_name = f"screens.{screen_file}"

        if module_name in sys.modules:
            del sys.modules[module_name]
            Logger.debug(f"[IMPORT] removed from cache: {module_name}")

        module = importlib.import_module(module_name)
        screen_class = getattr(module, class_name)

        Logger.info(f"[IMPORT] loaded screen: {screen_name}")
        return screen_class
    except Exception as e:
        Logger.error(f"[IMPORT] failed {screen_name}: {e}")
        Logger.error(traceback.format_exc())
        return None


# --- ПРАВИЛЬНАЯ РАБОЧАЯ ДИРЕКТОРИЯ ДЛЯ ANDROID ---
if platform == 'android':
    app_dir = "/data/data/org.almighty.almightyrandom/files/app"

    if os.path.exists(app_dir):
        os.chdir(app_dir)
        Logger.info(f"[DEBUG] Working directory set to: {os.getcwd()}")
    else:
        Logger.error(f"[ERROR] App directory not found: {app_dir}")

    if os.path.exists('assets'):
        Logger.info(f"[DEBUG] Assets folder found!")
    else:
        Logger.error(f"[ERROR] Assets folder not found in {os.getcwd()}")

    sync_path = "/data/data/org.almighty.almightyrandom/files/sync"
    if not os.path.exists(sync_path):
        os.makedirs(sync_path)

    if sync_path not in sys.path:
        sys.path.insert(0, sync_path)
# -----------------------------------------

# Импорты менеджеров (они редко меняются)
from language_manager import LanguageManager
from sound_manager import SoundManager
from lucky_token import LuckyToken

# ✅ FADE: глобальный менеджер затемнения переходов
from fade_overlay import ScreenFader

# Определение положения фронтальной камеры (TC / TL)
try:
    from camera_position import camera_detector
except Exception as _cam_err:
    camera_detector = None
    Logger.warning(f"[CAM] camera_position import failed: {_cam_err}")


def get_settings_path():
    """Возвращает правильный путь для settings.json"""
    if platform == 'android':
        try:
            from jnius import autoclass
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            context = PythonActivity.mActivity
            files_dir = context.getFilesDir().getAbsolutePath()
            settings_path = os.path.join(files_dir, 'settings.json')
            return settings_path
        except Exception as e:
            Logger.warning(f"Ошибка получения пути: {e}")
            return 'settings.json'
    else:
        return 'settings.json'


def load_mute_state():
    """Загружает состояние звука из файла"""
    settings_path = get_settings_path()

    if os.path.exists(settings_path):
        try:
            with open(settings_path, 'r', encoding='utf-8') as f:
                settings = json.load(f)
                is_muted = settings.get('is_muted', False)
                Logger.info(f"Загружено состояние звука: muted={is_muted}")
                return is_muted
        except Exception as e:
            Logger.warning(f"Ошибка загрузки: {e}")
            return False
    else:
        try:
            default_settings = {"is_muted": False}
            os.makedirs(os.path.dirname(settings_path), exist_ok=True)
            with open(settings_path, 'w', encoding='utf-8') as f:
                json.dump(default_settings, f, indent=4)
            Logger.info(f"Создан файл настроек: {settings_path}")
        except Exception as e:
            Logger.error(f"Ошибка создания: {e}")
        return False


def save_mute_state(is_muted):
    """Сохраняет состояние звука в файл"""
    settings_path = get_settings_path()
    settings = {}

    if os.path.exists(settings_path):
        try:
            with open(settings_path, 'r', encoding='utf-8') as f:
                settings = json.load(f)
        except:
            pass

    settings['is_muted'] = is_muted

    try:
        os.makedirs(os.path.dirname(settings_path), exist_ok=True)
        with open(settings_path, 'w', encoding='utf-8') as f:
            json.dump(settings, f, ensure_ascii=False, indent=4)
        Logger.info(f"Сохранено состояние звука: muted={is_muted}")
        return True
    except Exception as e:
        Logger.warning(f"Ошибка сохранения: {e}")
        return False


class ScreenParams:
    """Класс для хранения параметров экрана"""

    def __init__(self):
        from kivy.core.window import Window

        if platform == 'android':
            self.width, self.height = Window.system_size
        else:
            if hasattr(Window, 'system_size') and Window.system_size[0] > 0:
                self.width, self.height = Window.system_size
            else:
                self.width, self.height = Window.width, Window.height

        self.aspect_ratio = self.width / self.height
        self.is_phone = platform == 'android'
        self.is_tablet = self.width > 600 if self.is_phone else False

        self.base_width = 400
        self.base_height = 700

        self.scale_x = self.width / self.base_width
        self.scale_y = self.height / self.base_height
        self.scale = min(self.scale_x, self.scale_y)

        Logger.info(f"Screen params: {self.width}x{self.height}, scale={self.scale:.2f}")

    def get_size(self, width, height):
        return (width * self.scale, height * self.scale)

    def get_x(self, x):
        return x * self.scale_x

    def get_y(self, y):
        return y * self.scale_y

    def get_font_size(self, size):
        return size * self.scale


class AlmightyRandomApp(App):
    """Главный класс приложения Almighty Random"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._is_stopping = False
        self._is_paused = False
        self.fader = None
        self._root_layout = None
        self._rewarded_debug_widget = None
        self.screen_debug_overlay = None
        self.ads = None  # ← KivMob объект (или None, если недоступен)
        self.rewarded_ads = None  # ← менеджер рекламы за вознаграждение

        # ✅ REWARDED: флаг «ролик загружен, подходит под экран и готов к показу».
        self.rewarded_ready = False
        self._rewarded_watch_event = None
        self._deferred_ad_preload_event = None

        # ✅ БАННЕР: флаг «баннер реально показан и готов».
        # Панель управления в меню поднимается только когда этот флаг True.
        self.banner_ready = False

        # Таймер повторного запроса баннера до получения callback AdMob.
        self._banner_check_event = None
        self._banner_listener = None

        # ✅ Глобальные флаги «подсказки показаны» для каждого экрана.
        # Живут в App — переживают пересоздание экранов при навигации.
        # Ключ: имя экрана (например 'magic_ball'), значение: bool.
        self.hints_shown = {}

    # ==================== HINTS API ====================

    def is_hint_shown(self, screen_name):
        """True, если подсказки для экрана уже были показаны."""
        return bool(self.hints_shown.get(screen_name, False))

    def mark_hint_shown(self, screen_name):
        """Помечает, что подсказки для экрана показаны."""
        self.hints_shown[screen_name] = True

    # =====================================================

    # ==================== ✅ БАННЕР & REWARDED: УПРАВЛЕНИЕ ====================

    def _get_current_screen_name(self):
        sm = getattr(self, 'sm', None)
        if sm is not None and getattr(sm, 'current', None):
            return sm.current
        return 'menu'

    def _find_ad_button(self, screen):
        """Находит кнопку AdButton на экране (ad_button / AD_button)."""
        if screen is None:
            return None
        for attr in ('ad_button', 'AD_button'):
            btn = getattr(screen, attr, None)
            if btn is not None:
                return btn
        ids = getattr(screen, 'ids', None)
        if isinstance(ids, dict):
            for key in ('ad_button', 'AD_button'):
                btn = ids.get(key)
                if btn is not None:
                    return btn
        return None

    def _is_round_locked(self, screen=None):
        """Возвращает True, если на целевом или активном экране идёт раунд."""
        sm = getattr(self, 'sm', None)
        cur = sm.current_screen if sm is not None else None
        for candidate in (screen, cur):
            if candidate is not None and getattr(candidate, '_round_active', False):
                return True
        return False

    def _apply_ad_button_visibility(self, btn, visible, screen=None):
        """Показывает или деактивирует кнопку просмотра рекламы."""
        if btn is None:
            return
        if self._is_round_locked(screen):
            btn.disabled = True
            btn.opacity = 0.35
            return
        btn.disabled = not visible
        btn.opacity = 1.0 if visible else 0.3

    def is_rewarded_ready(self, screen_name=None):
        """Возвращает True, если rewarded-ролик загружен и подходит под экран."""
        if self._is_stopping or self.rewarded_ads is None:
            self.rewarded_ready = False
            return False
        target_name = screen_name or self._get_current_screen_name()
        try:
            ready = bool(self.rewarded_ads.is_ready(target_name))
            self.rewarded_ready = ready
            return ready
        except Exception as e:
            Logger.warning(f"[ADS] Ошибка проверки rewarded_ads.is_ready(): {e}")
            return bool(self.rewarded_ready)

    def sync_ad_button(self, screen=None):
        """Синхронизирует видимость и активность кнопки рекламы на экране."""
        sm = getattr(self, 'sm', None)
        target = screen if screen is not None else (sm.current_screen if sm is not None else None)

        btn = self._find_ad_button(target)
        if btn is None:
            return

        if self._is_round_locked(target):
            btn.disabled = True
            btn.opacity = 0.35
            return

        target_name = getattr(target, 'name', None) or self._get_current_screen_name()
        ready = self.is_rewarded_ready(target_name)
        self._apply_ad_button_visibility(btn, ready, screen=target)
        if ready and hasattr(btn, 'sync_to_token_widget') and getattr(target, 'token_widget', None):
            btn.sync_to_token_widget(target.token_widget)

    def _refresh_camera_position(self):
        """Обновляет позицию фронтальной камеры ('TC' или 'TL') и возвращает её код."""
        if camera_detector is None:
            return 'TC'
        try:
            if hasattr(camera_detector, 'detect'):
                pos = camera_detector.detect()
            else:
                pos = getattr(camera_detector, 'position', 'TC')
            return 'TL' if pos == 'TL' else 'TC'
        except Exception as e:
            Logger.warning(f"[CAM] Ошибка обновления позиции камеры: {e}")
            return getattr(camera_detector, 'position', 'TC') or 'TC'

    def _ensure_rewarded_debug_widget(self):
        """Создаёт/удаляет отладочный виджет статуса ролика по центру экрана."""
        enabled = bool(SHOW_REWARDED_DEBUG_WIDGET and RewardedDebugWidget is not None)
        if not enabled:
            if self._rewarded_debug_widget is not None:
                if self._rewarded_debug_widget.parent is not None:
                    try:
                        self._rewarded_debug_widget.parent.remove_widget(self._rewarded_debug_widget)
                    except Exception:
                        pass
                self._rewarded_debug_widget = None
            return

        if self._root_layout is None:
            return
        if self._rewarded_debug_widget is None:
            self._rewarded_debug_widget = RewardedDebugWidget()
        if self._rewarded_debug_widget.parent is not self._root_layout:
            if self._rewarded_debug_widget.parent is not None:
                try:
                    self._rewarded_debug_widget.parent.remove_widget(self._rewarded_debug_widget)
                except Exception:
                    pass
            self._root_layout.add_widget(self._rewarded_debug_widget)

    def sync_rewarded_debug_widget(self, *args):
        """Обновляет показания загруженного ролика, экрана и камеры в дебаг-виджете."""
        if self._is_stopping:
            return
        self._ensure_rewarded_debug_widget()
        if self._rewarded_debug_widget is None:
            return

        cam_pos = self._refresh_camera_position()
        if hasattr(self._rewarded_debug_widget, 'set_camera_position'):
            self._rewarded_debug_widget.set_camera_position(cam_pos)
        else:
            setattr(self._rewarded_debug_widget, 'camera_position', cam_pos)

        cur_screen = self._get_current_screen_name()
        if self.rewarded_ads is not None and hasattr(self.rewarded_ads, "get_debug_info"):
            info = self.rewarded_ads.get_debug_info(cur_screen)
            self._rewarded_debug_widget.update_status(
                loaded_tag=info["loaded_tag"],
                loading_tag=info["loading_tag"],
                screen_name=info["screen_name"],
                needed_tag=info["needed_tag"],
            )
        else:
            self._rewarded_debug_widget.update_status(
                loaded_tag=None,
                loading_tag=None,
                screen_name=cur_screen,
                needed_tag=get_screen_tag(cur_screen),
            )

    def _ensure_screen_debug_overlay(self):
        if not SHOW_SCREEN_DEBUG_OVERLAY or self._root_layout is None:
            return
        if self.screen_debug_overlay is None:
            self.screen_debug_overlay = ScreenDebugOverlay(self)
        if self.screen_debug_overlay.parent is not self._root_layout:
            if self.screen_debug_overlay.parent is not None:
                try:
                    self.screen_debug_overlay.parent.remove_widget(self.screen_debug_overlay)
                except Exception:
                    pass
            self._root_layout.add_widget(self.screen_debug_overlay)

    def on_rewarded_ad_reset(self):
        """Сбрасывает готовность ролика и деактивирует кнопку до загрузки нового."""
        if self._is_stopping:
            return
        self.rewarded_ready = False
        self.sync_ad_button()
        self.sync_rewarded_debug_widget()

    def on_rewarded_ad_loaded(self):
        """Вызывается при успешной загрузке rewarded-ролика."""
        if self._is_stopping:
            return
        self.rewarded_ready = self.is_rewarded_ready()
        Logger.info(f"[ADS] Rewarded-ролик загружен (ready_for_screen={self.rewarded_ready})")
        if not self._is_round_locked():
            self.sync_ad_button()
        self.sync_rewarded_debug_widget()

    def on_rewarded_ad_failed(self, error_code=None):
        """Вызывается при ошибке загрузки или показа rewarded-ролика."""
        if self._is_stopping:
            return
        self.rewarded_ready = self.is_rewarded_ready()
        Logger.warning(f"[ADS] Rewarded-ролик не готов (code={error_code})")
        if not self._is_round_locked():
            self.sync_ad_button()
        self.sync_rewarded_debug_widget()

    def on_rewarded_ad_closed(self):
        """Вызывается после закрытия rewarded-ролика."""
        if self._is_stopping:
            return
        self.rewarded_ready = self.is_rewarded_ready()
        Logger.info("[ADS] Rewarded-ролик закрыт")
        if not self._is_round_locked():
            self.sync_ad_button()
        self.sync_rewarded_debug_widget()

    def _cancel_deferred_ad_preload(self):
        if self._deferred_ad_preload_event is not None:
            try:
                self._deferred_ad_preload_event.cancel()
            except Exception:
                pass
            self._deferred_ad_preload_event = None

    def _schedule_ad_preload_after_render(self, screen_name, delay=0.45):
        """Запускает загрузку ролика только после отрисовки экрана и завершения перехода."""
        self._cancel_deferred_ad_preload()
        if self._is_stopping or self.rewarded_ads is None:
            return
        if not screen_name or screen_name == 'menu':
            return

        def _run(_dt):
            self._deferred_ad_preload_event = None
            if self._is_stopping or self.rewarded_ads is None:
                return
            cur_name = self._get_current_screen_name()
            if cur_name != screen_name:
                return
            if self.fader is not None and getattr(self.fader, 'is_transitioning', False):
                self._schedule_ad_preload_after_render(screen_name, delay=0.15)
                return
            if hasattr(self.rewarded_ads, 'start_deferred_preload'):
                self.rewarded_ads.start_deferred_preload(screen_name=screen_name)
            else:
                self.rewarded_ads.preload(force=True, screen_name=screen_name)

        self._deferred_ad_preload_event = Clock.schedule_once(_run, delay)

    def _start_rewarded_watch(self, interval=0.5):
        """Следит за готовностью rewarded-ролика и обновляет кнопку и дебаг-виджет."""
        if self._rewarded_watch_event is not None:
            try:
                self._rewarded_watch_event.cancel()
            except Exception:
                pass
            self._rewarded_watch_event = None

        if self._is_stopping or self.rewarded_ads is None:
            return

        def _check(_dt):
            if self._is_stopping or self.rewarded_ads is None:
                return
            prev = self.rewarded_ready
            curr = self.is_rewarded_ready()
            if curr != prev:
                Logger.info(f"[ADS] Статус готовности rewarded-ролика: {prev} -> {curr}")
            self.sync_rewarded_debug_widget()
            if self._is_round_locked():
                return
            self.sync_ad_button()

        self._rewarded_watch_event = Clock.schedule_interval(_check, interval)

    def _notify_menu_panel_raise(self, duration=0.3):
        """Raise menu controls when the banner is genuinely loaded."""
        try:
            sm = getattr(self, 'sm', None)
            if sm is None or sm.current != 'menu':
                return
            menu = sm.get_screen('menu')
            if menu is not None and hasattr(menu, 'control_panel'):
                menu.control_panel.raise_for_banner(duration=duration)
                Logger.info("[ADS] Панель в меню поднята")
        except Exception as e:
            Logger.warning(f"[ADS] _notify_menu_panel_raise error: {e}")

    def _notify_menu_panel_lower(self, duration=0.3):
        """Lower menu controls while no loaded banner is available."""
        try:
            sm = getattr(self, 'sm', None)
            if sm is None or sm.current != 'menu':
                return
            menu = sm.get_screen('menu')
            if menu is not None and hasattr(menu, 'control_panel'):
                menu.control_panel.lower_without_banner(duration=duration)
                Logger.info("[ADS] Панель в меню опущена")
        except Exception as e:
            Logger.warning(f"[ADS] _notify_menu_panel_lower error: {e}")

    def _cancel_banner_retry(self):
        """Cancel a pending retry timer, if any."""
        if self._banner_check_event is not None:
            try:
                self._banner_check_event.cancel()
            except Exception:
                pass
            self._banner_check_event = None

    def _start_banner_load_watch(self, delay=10):
        """Retry loading; this timer never marks a banner as loaded."""
        self._cancel_banner_retry()
        if self._is_stopping or self.ads is None or self.banner_ready:
            return

        def _retry(dt):
            self._banner_check_event = None
            if self._is_stopping or self.ads is None or self.banner_ready:
                return
            try:
                Logger.info("[ADS] Повторный запрос баннера")
                self.ads.request_banner()
            except Exception as e:
                Logger.warning(f"[ADS] Ошибка повторного запроса баннера: {e}")
            if not self._is_stopping and not self.banner_ready:
                self._start_banner_load_watch(delay=10)

        self._banner_check_event = Clock.schedule_once(_retry, delay)
        Logger.info(f"[ADS] Следующая попытка загрузки через {delay} с")

    def _apply_banner_visibility(self):
        """Show a loaded banner only on menu; otherwise keep it hidden."""
        if self.ads is None:
            return
        sm = getattr(self, 'sm', None)
        try:
            if sm is not None and sm.current == 'menu' and self.banner_ready:
                self.ads.show_banner()
                self._notify_menu_panel_raise(duration=0.3)
                Logger.info("[ADS] Загруженный баннер показан в меню")
            else:
                self.ads.hide_banner()
                if sm is not None and sm.current == 'menu':
                    self._notify_menu_panel_lower(duration=0.3)
                Logger.info("[ADS] Баннер скрыт: меню неактивно или загрузка не завершена")
        except Exception as e:
            Logger.warning(f"[ADS] Ошибка синхронизации видимости баннера: {e}")

    def _on_banner_loaded(self):
        """Handle the real AdMob onAdLoaded callback."""
        if self._is_stopping:
            return
        self.banner_ready = True
        self._cancel_banner_retry()
        Logger.info("[ADS] Получен AdMob onAdLoaded: баннер действительно загружен")
        self._apply_banner_visibility()

    def _on_banner_failed(self, message, error_code):
        """Handle the real AdMob onAdFailedToLoad callback."""
        if self._is_stopping:
            return
        self.banner_ready = False
        Logger.warning(
            f"[ADS] AdMob onAdFailedToLoad, code={error_code}: {message}"
        )
        if self.ads is not None:
            try:
                self.ads.hide_banner()
            except Exception as e:
                Logger.warning(f"[ADS] hide_banner после ошибки: {e}")
        self._notify_menu_panel_lower(duration=0.3)
        self._start_banner_load_watch(delay=10)

    def _reset_banner_state(self):
        """Reset banner state and cancel pending retries."""
        self.banner_ready = False
        self._cancel_banner_retry()

    def _init_rewarded_ads(self):
        """Инициализация менеджера rewarded-рекламы и загрузка ролика с пометкой экрана."""
        self.rewarded_ready = False
        self.sync_ad_button()
        self.sync_rewarded_debug_widget()

        if self._is_stopping or self.ads is None:
            return
        if not (_REWARDED_ADS_AVAILABLE and RewardedAdsManager is not None):
            Logger.warning("[ADS] RewardedAdsManager недоступен")
            return
        try:
            self.rewarded_ads = RewardedAdsManager(
                self.ads,
                unit_id=PROD_REWARDED_UNIT_ID,
            )
            if self._is_paused and hasattr(self.rewarded_ads, 'on_app_pause'):
                self.rewarded_ads.on_app_pause()
            Logger.info("[ADS] RewardedAdsManager создан (режим пометок P/L + фейд поворота)")
            self._start_rewarded_watch(interval=0.5)
            Clock.schedule_once(lambda _dt: self._preload_rewarded_safely(), 1.0)
        except Exception as e:
            Logger.error(f"[ADS] Ошибка создания RewardedAdsManager: {e}")
            Logger.error("[ADS] Полный трейсбек:\n" + traceback.format_exc())
            self.rewarded_ads = None
            self.rewarded_ready = False
            self.sync_ad_button()
            self.sync_rewarded_debug_widget()

    def _preload_rewarded_safely(self, screen_name=None, force=False):
        if self._is_stopping or self.rewarded_ads is None:
            return
        target_screen = screen_name or self._get_current_screen_name()
        try:
            self.rewarded_ads.preload(force=force, screen_name=target_screen)
            if not self._is_round_locked():
                self.sync_ad_button()
            self.sync_rewarded_debug_widget()
        except Exception as e:
            Logger.warning(f"[ADS] Ошибка предзагрузки rewarded ({target_screen}): {e}")

    def show_rewarded_ad(
        self,
        screen_name,
        on_reward,
        on_not_ready=None,
        on_closed=None,
        **kwargs,
    ):
        """Запускает rewarded-рекламу через RewardedAdsManager."""
        if self._is_stopping:
            return False
        target_screen = screen_name or self._get_current_screen_name()
        if self.rewarded_ads is None or not self.is_rewarded_ready(target_screen):
            Logger.warning("[ADS] Rewarded-ролик ещё не загружен или не подходит под экран")
            if not self._is_round_locked():
                self.sync_ad_button()
            self.sync_rewarded_debug_widget()
            if callable(on_not_ready):
                on_not_ready()
            return False

        self.rewarded_ready = False
        if not self._is_round_locked():
            self.sync_ad_button()
        self.sync_rewarded_debug_widget()

        def _wrapped_closed(*args, **kw):
            try:
                if callable(on_closed):
                    on_closed(*args, **kw)
            finally:
                self.on_rewarded_ad_closed()

        return self.rewarded_ads.request_reward(
            screen_name=target_screen,
            on_reward=on_reward,
            on_not_ready=on_not_ready,
            on_closed=_wrapped_closed,
        )

    def _init_ads(self):
        """Инициализация KivMob отложенно, чтобы не блокировать главный поток."""
        if not (_KIVMOB_AVAILABLE and platform == 'android'):
            Logger.info("[ADS] KivMob недоступен — инициализация пропущена")
            self.rewarded_ready = False
            self.sync_ad_button()
            self.sync_rewarded_debug_widget()
            return
        if self._is_stopping:
            return
        try:
            Logger.info("[ADS] Создание KivMob (отложенно)")
            self.ads = KivMob(TestIds.APP)

            Logger.info("[ADS] Создание AdMob banner view")
            self.ads.new_banner(TestIds.BANNER, top_pos=False)

            self._banner_listener = _AppBannerListener(self)
            self.ads.set_banner_ad_listener(self._banner_listener)

            Logger.info("[ADS] Отправка первого запроса баннера")
            self.ads.request_banner()
            self._start_banner_load_watch(delay=10)

            self._init_rewarded_ads()
        except Exception as e:
            Logger.error(f"[ADS] Ошибка инициализации KivMob: {e}")
            Logger.error("[ADS] Полный трейсбек:\n" + traceback.format_exc())
            self.ads = None
            self.rewarded_ads = None
            self.rewarded_ready = False
            self._banner_listener = None
            self.sync_ad_button()
            self.sync_rewarded_debug_widget()

    # ============================================================

    def build(self):
        Logger.info("🔴🔴🔴 [MARKER_WAKE_v2_2026_12_21] NEW MAIN.PY LOADED — THIS IS THE FRESH FILE 🔴🔴🔴")
        Logger.info("🚀 [App] Запуск Almighty Random (v2 — immersive fix)")

        if platform == 'android':
            Window.fullscreen = 'auto'
        else:
            Window.size = (400, 700)

        Window.clearcolor = (0.1, 0.1, 0.1, 1)

        self.screen_params = ScreenParams()

        Logger.info("🔧 [App] Инициализация менеджеров")
        self.lang = LanguageManager()
        self.sound_mgr = SoundManager()
        self.tokens = LuckyToken()

        Logger.info(f"🎟️ [App] Lucky_Token готов. Баланс: {self.tokens.get_balance()}")

        if load_mute_state():
            self.sound_mgr.mute()
            Logger.info("🔇 [App] Звук ВЫКЛЮЧЕН")
        else:
            Logger.info("🔊 [App] Звук ВКЛЮЧЕН")

        try:
            sound_path = "assets/sounds/background.ogg"
            if os.path.exists(sound_path):
                self.sound_mgr.initialize(sound_path)
                Logger.info("✅ [App] Звук загружен")
            else:
                Logger.warning("❌ [App] Файл звука не найден")
        except Exception as e:
            Logger.error(f"❌ [App] Ошибка звука: {e}")

        from kivy.uix.screenmanager import NoTransition  # ✅ FADE
        self.sm = ScreenManager(transition=NoTransition())

        menu_class = get_screen_class('menu', 'menu_screen', 'MainMenuScreen')
        if menu_class:
            menu = menu_class(name='menu', screen_params=self.screen_params)
            self.sm.add_widget(menu)
            Logger.info("✅ [App] Создано меню")
            self.sync_ad_button(menu)
            Clock.schedule_once(lambda dt: self._apply_banner_visibility(), 0)
        else:
            Logger.error("❌ [App] Ошибка: не удалось загрузить меню")
            error_screen = Screen(name='error')
            error_screen.add_widget(Label(text="Ошибка загрузки меню"))
            self.sm.add_widget(error_screen)

        def start_music(dt):
            if not self.sound_mgr.is_muted():
                self.sound_mgr.play()

        Clock.schedule_once(start_music, 0.5)

        # === FADE OVERLAY + DEBUG WIDGETS ===
        root = FloatLayout()
        self._root_layout = root
        root.add_widget(self.sm)

        self.fader = ScreenFader()
        self.fader.attach(root)
        self._refresh_camera_position()
        self.sync_rewarded_debug_widget()
        self._ensure_screen_debug_overlay()
        # ====================================

        # ✅ KIVMOB: инициализация рекламы — ОТЛОЖЕННО, после отрисовки UI.
        Clock.schedule_once(lambda dt: self._init_ads(), 5.0)

        Logger.info("✅ [App] Almighty Random запущено")
        return root

    @run_on_ui_thread
    def _restore_immersive_mode(self):
        """Принудительно возвращает immersive sticky mode без ресайза SDL-окна."""
        try:
            from jnius import autoclass
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            activity = PythonActivity.mActivity
            decor = activity.getWindow().getDecorView()

            flags = (
                0x00001000 |
                0x00000002 |
                0x00000004 |
                0x00000100 |
                0x00000200 |
                0x00000400
            )
            decor.setSystemUiVisibility(flags)
            Logger.info(f"🖥️ [IMMERSIVE] setSystemUiVisibility(0x{flags:x}) применён")
        except Exception as e:
            Logger.warning(f"[IMMERSIVE] error: {e}")

    def _set_android_orientation(self, requested_orientation):
        """Устанавливает ориентацию экрана через Activity на Android (1=portrait, 6=landscape)."""
        if platform != 'android':
            if requested_orientation == 1 and Window.width > Window.height:
                Window.size = (400, 700)
            elif requested_orientation == 6 and Window.width < Window.height:
                Window.size = (700, 400)
            return
        try:
            from jnius import autoclass
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            activity = PythonActivity.mActivity
            if activity is None:
                Window.orientation = 'portrait' if requested_orientation == 1 else 'landscape'
                return
            current_req = activity.getRequestedOrientation()
            current_cfg = activity.getResources().getConfiguration().orientation
            expected_cfg = 1 if requested_orientation == 1 else 2
            if current_req == requested_orientation or current_cfg == expected_cfg:
                return
            activity.setRequestedOrientation(requested_orientation)
            Logger.info(f"🧭 [NAV] setRequestedOrientation({requested_orientation})")
        except Exception as e:
            Logger.warning(f"[NAV] Ошибка смены ориентации ({requested_orientation}): {e}")
            Window.orientation = 'portrait' if requested_orientation == 1 else 'landscape'

    # ========================================================================
    # ПРОБУЖДЕНИЕ ЭКРАНА ПОСЛЕ СВОРАЧИВАНИЯ
    # ========================================================================
    def _wake_current_screen(self, dt=None):
        """Будит текущий экран после on_resume."""
        Logger.info("🔔 [App] _wake_current_screen: старт")
        sm = getattr(self, 'sm', None)
        if sm is None:
            Logger.warning("⚠️ [App] _wake_current_screen: sm отсутствует")
            return

        woken = 0

        cur = sm.current_screen
        if cur is not None and hasattr(cur, 'on_wake'):
            try:
                cur.on_wake()
                woken += 1
                Logger.info(f"🌅 [App] on_wake({cur.name}) вызван")
            except Exception as e:
                Logger.warning(f"[App] on_wake({getattr(cur, 'name', '?')}) упал: {e}")
        else:
            Logger.debug(
                f"[App] у {getattr(cur, 'name', '?')} нет on_wake — пропускаю"
            )

        try:
            Window.canvas.ask_update()
            root = Window.children[0] if Window.children else None
            if root is not None:
                root.canvas.ask_update()
            Logger.debug("[App] Window.canvas.ask_update() выполнен")
        except Exception as e:
            Logger.warning(f"[App] ask_update error: {e}")

        if self.screen_debug_overlay is not None:
            self.screen_debug_overlay.mark_event('WAKE')

        Logger.info(f"🔔 [App] _wake_current_screen: разбужено экранов = {woken}")

    # ========================================================================

    def _log_window_state(self, tag):
        Logger.info("=" * 60)
        Logger.info(f"🔄 [{tag}]")
        try:
            Logger.info(f"   Window.size        = {Window.size}")
            Logger.info(f"   Window.width/height= {Window.width} x {Window.height}")
            Logger.info(f"   Window.system_size = {Window.system_size}")
            Logger.info(f"   Window.orientation = {getattr(Window, 'orientation', 'n/a')}")
        except Exception as e:
            Logger.warning(f"   Window error: {e}")

        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity

                Logger.info(f"   requestedOrientation = {activity.getRequestedOrientation()}")

                config = activity.getResources().getConfiguration()
                Logger.info(f"   config.orientation   = {config.orientation}")
                Logger.info(f"   config.screenWidthDp = {getattr(config, 'screenWidthDp', 'n/a')}")
                Logger.info(f"   config.screenHeightDp= {getattr(config, 'screenHeightDp', 'n/a')}")

                decor = activity.getWindow().getDecorView()
                vis = decor.getSystemUiVisibility()
                Logger.info(f"   systemUiVisibility   = {vis} (0x{vis:x})")
                Logger.info(f"     IMMERSIVE_STICKY   = {bool(vis & 0x1000)}")
                Logger.info(f"     HIDE_NAVIGATION    = {bool(vis & 0x2)}")
                Logger.info(f"     FULLSCREEN         = {bool(vis & 0x4)}")
                Logger.info(f"     LAYOUT_STABLE      = {bool(vis & 0x100)}")
                Logger.info(f"     LAYOUT_HIDE_NAV    = {bool(vis & 0x200)}")
                Logger.info(f"     LAYOUT_FULLSCREEN  = {bool(vis & 0x400)}")
            except Exception as e:
                Logger.warning(f"   jni error: {e}")
        Logger.info("=" * 60)

    def transition_to(self, screen_name, **kwargs):
        if self._is_stopping:
            Logger.warning(f"[NAV] transition_to('{screen_name}') пропущен — приложение завершается")
            return

        fader = self.fader
        if fader is None:
            Logger.warning(f"[NAV] transition_to('{screen_name}') без фейдера — fallback")
            self.switch_to_screen(screen_name, **kwargs)
            if screen_name == 'menu':
                self._set_android_orientation(1)
            return

        if fader.is_transitioning:
            Logger.info(f"[NAV] transition_to('{screen_name}') — переход уже идёт, игнор")
            return

        Logger.info(f"🎬 [NAV] transition_to('{screen_name}')")
        fader.fade_in(target_screen_name=screen_name)

        def _do_switch(dt):
            self.switch_to_screen(screen_name, **kwargs)
            if screen_name == 'menu':
                cur = self.sm.current_screen if getattr(self, 'sm', None) else None
                if cur is not None and hasattr(cur, 'set_portrait'):
                    cur.set_portrait()
                else:
                    self._set_android_orientation(1)
            fader.wait_ready()

        Clock.schedule_once(_do_switch, ScreenFader.FADE_IN_DURATION + 0.01)

    def switch_to_screen(self, screen_name, **kwargs):
        if self._is_stopping:
            Logger.warning(f"[NAV] switch_to_screen('{screen_name}') пропущен — приложение завершается")
            return

        Logger.info(f"🔄 [NAV] Переключение на {screen_name}")

        screen_map = {
            'menu': ('menu_screen', 'MainMenuScreen'),
            'random_number': ('random_number_screen', 'RandomNumberScreen'),
            'random': ('random_number_screen', 'RandomNumberScreen'),
            'coin': ('coin_screen', 'CoinScreen'),
            'dice': ('dice_screen', 'DiceScreen'),
            'roulette': ('roulette_screen', 'RouletteScreen'),
            'rus_roulette': ('rus_roulette_screen', 'RusRouletteScreen'),
            'quiz': ('quiz_screen', 'QuizScreen'),
            'magic_ball': ('magic_ball_screen', 'MagicBallScreen'),
            'rsp': ('rsp_screen', 'RSPScreen'),
        }

        if screen_name not in screen_map:
            Logger.error(f"[NAV] Неизвестный экран: {screen_name}")
            return

        file_name, class_name = screen_map[screen_name]

        Logger.info(f"   [NAV] Загрузка свежей версии {file_name}.py...")
        screen_class = get_screen_class(screen_name, file_name, class_name)

        if screen_class is None:
            Logger.error(f"[NAV] Не удалось загрузить экран {screen_name}")
            return

        if self.sm.has_screen(screen_name):
            old_screen = self.sm.get_screen(screen_name)
            self.sm.remove_widget(old_screen)
            Logger.info(f"   [NAV] Удален старый экран {screen_name}")

        try:
            new_screen = screen_class(name=screen_name, screen_params=self.screen_params, **kwargs)
            self.sm.add_widget(new_screen)
            Logger.info(f"   [NAV] Создан новый экран {screen_name}")
        except Exception as e:
            Logger.error(f"[NAV] Ошибка создания экрана {screen_name}: {e}")
            Logger.error(traceback.format_exc())
            return

        self.sm.current = screen_name
        Logger.info(f"✅ [NAV] Переключено на {screen_name}")

        if self.rewarded_ads is not None:
            self.rewarded_ads.on_screen_entered(screen_name)
            fade_in_d = getattr(ScreenFader, 'FADE_IN_DURATION', 0.2)
            fade_out_d = getattr(ScreenFader, 'FADE_OUT_DURATION', 0.2)
            self._schedule_ad_preload_after_render(
                screen_name,
                delay=fade_in_d + fade_out_d + 0.15,
            )

        self.sync_ad_button(new_screen)
        self.sync_rewarded_debug_widget()
        self._ensure_screen_debug_overlay()
        if self.screen_debug_overlay is not None:
            self.screen_debug_overlay.mark_event(f'NAV:{screen_name}')

        # ====================================================================
        # KIVMOB: show the banner only after the real AdMob loaded callback.
        # ====================================================================
        if self.ads is not None:
            if screen_name == 'menu':
                self._apply_banner_visibility()
                if not self.banner_ready:
                    self._start_banner_load_watch(delay=10)
            else:
                try:
                    self.ads.hide_banner()
                    Logger.info(f"[ADS] Баннер скрыт на экране {screen_name}")
                except Exception as e:
                    Logger.warning(f"[ADS] Ошибка скрытия баннера: {e}")
        # ====================================================================

    def go_to_menu(self):
        self.transition_to('menu')

    def on_pause(self):
        Logger.info("📱 [App] on_pause - приложение свернуто")
        self._is_paused = True
        self._log_window_state("ON_PAUSE")
        if self.rewarded_ads is not None and hasattr(self.rewarded_ads, 'on_app_pause'):
            try:
                self.rewarded_ads.on_app_pause()
            except Exception as e:
                Logger.warning(f"[ADS] on_app_pause error: {e}")
        if self.screen_debug_overlay is not None:
            self.screen_debug_overlay.mark_event('PAUSE')
        if hasattr(self, 'sound_mgr'):
            self.sound_mgr.pause()
        return True

    def on_resume(self):
        Logger.info("📱 [App] on_resume - приложение восстановлено")
        self._is_paused = False
        self._log_window_state("ON_RESUME")

        if self._is_stopping:
            Logger.info("🔊 [App] on_resume: приложение завершается, звук не запускаем")
            return

        self._ensure_screen_debug_overlay()
        if self.screen_debug_overlay is not None:
            self.screen_debug_overlay.mark_event('RESUME')

        if platform == 'android':
            Logger.info("🖥️ [IMMERSIVE] планирую восстановление: 0.15 c и 0.70 c")
            Clock.schedule_once(lambda dt: self._restore_immersive_mode(), 0.15)
            Clock.schedule_once(lambda dt: self._restore_immersive_mode(), 0.70)
            Clock.schedule_once(self._wake_current_screen, 0.85)

            if self.ads is not None:
                if self.banner_ready:
                    self._apply_banner_visibility()
                else:
                    Logger.info("[ADS] on_resume: баннер не загружен — ждём таймер")
                    # НЕ вызываем request_banner() здесь — таймер уже работает
                    self._start_banner_load_watch(delay=10)

            if self.rewarded_ads is not None:
                if hasattr(self.rewarded_ads, 'on_app_resume'):
                    try:
                        self.rewarded_ads.on_app_resume()
                    except Exception as e:
                        Logger.warning(f"[ADS] on_app_resume error: {e}")
                self._preload_rewarded_safely(screen_name=self._get_current_screen_name())
        elif self.rewarded_ads is not None and hasattr(self.rewarded_ads, 'on_app_resume'):
            try:
                self.rewarded_ads.on_app_resume()
            except Exception as e:
                Logger.warning(f"[ADS] on_app_resume error: {e}")

        if not self._is_round_locked():
            self.sync_ad_button()
        self.sync_rewarded_debug_widget()

        if hasattr(self, 'sound_mgr'):
            if not self.sound_mgr.is_muted():
                self.sound_mgr.play()

        Clock.schedule_once(lambda dt: self._log_window_state("ON_RESUME + 0.5s"), 0.5)
        Clock.schedule_once(lambda dt: self._log_window_state("ON_RESUME + 1.5s"), 1.5)

    def on_stop(self):
        Logger.info("🛑 [App] on_stop — приложение закрывается")
        self._is_stopping = True
        self._is_paused = True

        self._cancel_banner_retry()
        self._cancel_deferred_ad_preload()

        if self.screen_debug_overlay is not None:
            self.screen_debug_overlay.stop()
            self.screen_debug_overlay = None

        if self._rewarded_watch_event is not None:
            try:
                self._rewarded_watch_event.cancel()
            except Exception:
                pass
            self._rewarded_watch_event = None

        if self.ads is not None:
            try:
                self.ads.hide_banner()
            except Exception:
                pass

        try:
            if self.fader is not None:
                self.fader.reset()
        except Exception as e:
            Logger.warning(f"[App] Ошибка fader.reset: {e}")

        if hasattr(self, 'sound_mgr') and self.sound_mgr:
            try:
                self.sound_mgr.hard_stop()
            except Exception as e:
                Logger.warning(f"[App] Ошибка hard_stop: {e}")

        try:
            Clock.unschedule_all()
        except Exception:
            pass

        Logger.info("👋 [App] Ресурсы освобождены")

    def _(self, key):
        return self.lang._(key)


# =====================================================================
# ✅ FADE: глобальная switch_screen.
# =====================================================================
def switch_screen(screen_name, **kwargs):
    app = App.get_running_app()
    if hasattr(app, 'transition_to'):
        app.transition_to(screen_name, **kwargs)
    elif hasattr(app, 'switch_to_screen'):
        app.switch_to_screen(screen_name, **kwargs)
    else:
        app.sm.current = screen_name


if __name__ == '__main__':
    Logger.info("🎮 Запуск Almighty Random...")
    Logger.info(f"📁 Логи пишутся в: {_LOG_DIR}")
    try:
        AlmightyRandomApp().run()
    except Exception:
        Logger.error("FATAL: " + traceback.format_exc())
        raise
    Logger.info("👋 Приложение завершено")