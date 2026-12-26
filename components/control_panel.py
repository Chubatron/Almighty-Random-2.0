from kivy.uix.floatlayout import FloatLayout
from kivy.app import App
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.logger import Logger
from kivy.utils import platform
from components.control_button import ControlButton
from sound_manager import SoundManager
from multilanguage_widgets import MLTextMixin
import json
import os

# Замените на реальный package name приложения из buildozer.spec / AndroidManifest
APP_PACKAGE_NAME = 'org.test.almightyrandom'
PLAY_STORE_MARKET_URI = f'market://details?id={APP_PACKAGE_NAME}'
PLAY_STORE_WEB_URL = f'https://play.google.com/store/apps/details?id={APP_PACKAGE_NAME}'
SHARE_TITLE = 'Almighty Random'
SHARE_TEXT = f'Попробуй игру {SHARE_TITLE} в Google Play: {PLAY_STORE_WEB_URL}'


def get_settings_path():
    """Возвращает правильный путь для settings.json в зависимости от платформы"""
    if platform == 'android':
        try:
            from jnius import autoclass
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            context = PythonActivity.mActivity
            files_dir = context.getFilesDir().getAbsolutePath()
            return os.path.join(files_dir, 'settings.json')
        except Exception:
            return 'settings.json'
    else:
        return 'settings.json'


def save_mute_state(is_muted):
    """Сохраняет состояние звука в файл"""
    settings_path = get_settings_path()
    settings = {}

    if os.path.exists(settings_path):
        try:
            with open(settings_path, 'r', encoding='utf-8') as f:
                settings = json.load(f)
        except Exception:
            pass

    settings['is_muted'] = is_muted

    if 'language' not in settings:
        settings['language'] = {'code': 'ru'}

    try:
        settings_dir = os.path.dirname(settings_path)
        if settings_dir:
            os.makedirs(settings_dir, exist_ok=True)
        with open(settings_path, 'w', encoding='utf-8') as f:
            json.dump(settings, f, ensure_ascii=False, indent=4)
    except Exception:
        pass


def load_mute_state():
    """Загружает состояние звука из файла"""
    settings_path = get_settings_path()

    if os.path.exists(settings_path):
        try:
            with open(settings_path, 'r', encoding='utf-8') as f:
                settings = json.load(f)
                return settings.get('is_muted', False)
        except Exception:
            return False
    else:
        try:
            default_settings = {"is_muted": False, "language": {"code": "ru"}}
            settings_dir = os.path.dirname(settings_path)
            if settings_dir:
                os.makedirs(settings_dir, exist_ok=True)
            with open(settings_path, 'w', encoding='utf-8') as f:
                json.dump(default_settings, f, indent=4)
        except Exception:
            pass
        return False


class ControlPanel(FloatLayout):
    """Панель служебных кнопок внизу экрана"""

    BANNER_OFFSET_Y = 0.08

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (1, 0.15)
        self.pos_hint = {'x': 0, 'y': 0}

        self.buttons = []
        self.buttons_data = None
        self._is_raised = False

        Clock.schedule_once(lambda dt: self.create_buttons(), 0.1)

    # ==================== БАННЕР: УПРАВЛЕНИЕ ПОЛОЖЕНИЕМ ====================

    def raise_for_banner(self, duration=0.3):
        """Плавно поднимает панель, освобождая место под баннер."""
        if self._is_raised:
            return
        self._is_raised = True

        target = {'x': 0, 'y': self.BANNER_OFFSET_Y}

        if duration <= 0:
            Animation.cancel_all(self, 'pos_hint')
            self.pos_hint = target
            return

        Animation.cancel_all(self, 'pos_hint')
        anim = Animation(pos_hint=target, duration=duration, t='out_quad')
        anim.start(self)

    def lower_without_banner(self, duration=0.3):
        """Плавно опускает панель в самый низ (баннера нет)."""
        if not self._is_raised:
            return
        self._is_raised = False

        target = {'x': 0, 'y': 0}

        if duration <= 0:
            Animation.cancel_all(self, 'pos_hint')
            self.pos_hint = target
            return

        Animation.cancel_all(self, 'pos_hint')
        anim = Animation(pos_hint=target, duration=duration, t='out_quad')
        anim.start(self)

    # =====================================================================

    def create_buttons(self, *args):
        sound_mgr = SoundManager()
        is_sound_on = not (sound_mgr.is_muted() or sound_mgr.get_volume() == 0)

        self.buttons_data = [
            {
                'text_key': 'sound_on' if is_sound_on else 'sound_off',
                'text': 'SOUND ON' if is_sound_on else 'SOUND OFF',
                'callback': self.toggle_sound,
                'icon_path': 'assets/images/buttons/White_sound_on_button.png' if is_sound_on else 'assets/images/buttons/white_sound_off_button.png',
                'background_color': (0.2, 0.8, 0.2, 1) if is_sound_on else (0.5, 0.5, 0.5, 1)
            },
            {
                'text_key': 'share',
                'text': 'SHARE',
                'callback': self.share_game,
                'icon_path': 'assets/images/buttons/White_share_button.png',
                'background_color': (0.1, 0.6, 0.9, 1)
            },
            {
                'text_key': 'rate',
                'text': 'RATE',
                'callback': self.rate_game,
                'icon_path': 'assets/images/buttons/White_rate_button.png',
                'background_color': (1, 0.8, 0.1, 1)
            },
            {
                'text_key': 'exit',
                'text': 'EXIT',
                'callback': self.exit_game,
                'icon_path': 'assets/images/buttons/white_exit_button.png',
                'background_color': (0.8, 0.1, 0.1, 1)
            },
        ]

        self.clear_widgets()
        self.buttons.clear()
        self.create_buttons_uniform()

    def create_buttons_uniform(self):
        num_buttons = len(self.buttons_data)
        if num_buttons == 0:
            return
        available_width = 0.9
        spacing = 0.01
        total_spacing = spacing * (num_buttons - 1)
        button_width = (available_width - total_spacing) / num_buttons
        start_x = 0.05

        for i, btn_data in enumerate(self.buttons_data):
            x_pos = start_x + i * (button_width + spacing)

            btn = LanguageControlButton(
                text_key=btn_data.get('text_key', ''),
                fallback_text=btn_data['text'],
                icon_path=btn_data['icon_path'],
                background_color=btn_data['background_color'],
                size_hint=(button_width, 0.8),
                pos_hint={'x': x_pos, 'y': 0.1},
                callback=btn_data['callback']
            )
            self.add_widget(btn)
            self.buttons.append(btn)

    def on_size(self, *args):
        if self.buttons_data:
            Clock.schedule_once(lambda dt: self.reposition_buttons(), 0)

    def reposition_buttons(self):
        if not self.buttons:
            return

        num_buttons = len(self.buttons)
        available_width = 0.9
        spacing = 0.01
        total_spacing = spacing * (num_buttons - 1)
        button_width = (available_width - total_spacing) / num_buttons
        start_x = 0.05

        for i, btn in enumerate(self.buttons):
            x_pos = start_x + i * (button_width + spacing)
            btn.size_hint = (button_width, 0.8)
            btn.pos_hint = {'x': x_pos, 'y': 0.1}

    def toggle_sound(self, instance):
        """Переключение звука и вибрации"""
        sound_mgr = SoundManager()

        if sound_mgr.is_muted():
            sound_mgr.unmute()
            save_mute_state(False)
            self.update_sound_button(instance, True)
            Logger.info("[ControlPanel] Звук и вибрация ВКЛЮЧЕНЫ")
        else:
            sound_mgr.mute()
            save_mute_state(True)
            self.update_sound_button(instance, False)
            Logger.info("[ControlPanel] Звук и вибрация ВЫКЛЮЧЕНЫ")

    def update_sound_button(self, instance, sound_on):
        """Обновляет внешний вид кнопки звука"""
        if sound_on:
            instance.text_key = 'sound_on'
            instance.fallback_text = 'SOUND ON'
            instance.background_color = (0.2, 0.8, 0.2, 1)
            instance.update_icon('assets/images/buttons/White_sound_on_button.png')
        else:
            instance.text_key = 'sound_off'
            instance.fallback_text = 'SOUND OFF'
            instance.background_color = (0.5, 0.5, 0.5, 1)
            instance.update_icon('assets/images/buttons/white_sound_off_button.png')

        instance.update_text()

    def _get_share_text(self):
        app = App.get_running_app()
        if app and hasattr(app, '_'):
            translated = app._('share_text')
            if translated and translated != 'share_text':
                return f"{translated} {PLAY_STORE_WEB_URL}"
        return SHARE_TEXT

    def _get_share_title(self):
        app = App.get_running_app()
        if app and hasattr(app, '_'):
            translated = app._('share_title')
            if translated and translated != 'share_title':
                return translated
        return SHARE_TITLE

    def share_game(self, instance):
        """Открывает системное меню «Поделиться» на Android или копирует/логирует на ПК"""
        share_text = self._get_share_text()
        share_title = self._get_share_title()

        if platform == 'android':
            try:
                from jnius import autoclass, cast
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                Intent = autoclass('android.content.Intent')
                String = autoclass('java.lang.String')

                activity = PythonActivity.mActivity
                if activity is None:
                    Logger.warning("[ControlPanel] share_game: PythonActivity.mActivity is None")
                    return

                send_intent = Intent(Intent.ACTION_SEND)
                send_intent.setType('text/plain')
                send_intent.putExtra(Intent.EXTRA_SUBJECT, cast('java.lang.CharSequence', String(share_title)))
                send_intent.putExtra(Intent.EXTRA_TEXT, cast('java.lang.CharSequence', String(share_text)))

                chooser = Intent.createChooser(
                    send_intent,
                    cast('java.lang.CharSequence', String(share_title))
                )
                activity.startActivity(chooser)
                Logger.info("[ControlPanel] Открыто системное меню Share")
            except Exception as e:
                Logger.warning(f"[ControlPanel] Ошибка при вызове Share на Android: {e}")
        else:
            try:
                from kivy.core.clipboard import Clipboard
                Clipboard.copy(share_text)
                Logger.info(f"[ControlPanel] [ПК] Текст для шаринга скопирован в буфер: {share_text}")
            except Exception as e:
                Logger.info(f"[ControlPanel] [ПК] Share: {share_text} ({e})")

    def rate_game(self, instance):
        """Открывает страницу приложения в Google Play (с fallback на браузер)"""
        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                Intent = autoclass('android.content.Intent')
                Uri = autoclass('android.net.Uri')

                activity = PythonActivity.mActivity
                if activity is None:
                    Logger.warning("[ControlPanel] rate_game: PythonActivity.mActivity is None")
                    return

                market_intent = Intent(Intent.ACTION_VIEW, Uri.parse(PLAY_STORE_MARKET_URI))
                market_intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

                package_manager = activity.getPackageManager()
                if market_intent.resolveActivity(package_manager) is not None:
                    activity.startActivity(market_intent)
                    Logger.info(f"[ControlPanel] Открыт Google Play по URI: {PLAY_STORE_MARKET_URI}")
                else:
                    web_intent = Intent(Intent.ACTION_VIEW, Uri.parse(PLAY_STORE_WEB_URL))
                    web_intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    activity.startActivity(web_intent)
                    Logger.info(f"[ControlPanel] Открыт веб-страница Play Store: {PLAY_STORE_WEB_URL}")
            except Exception as e:
                Logger.warning(f"[ControlPanel] Ошибка при открытии оценки приложения: {e}")
        else:
            try:
                import webbrowser
                webbrowser.open(PLAY_STORE_WEB_URL)
                Logger.info(f"[ControlPanel] [ПК] Открыта ссылка для оценки: {PLAY_STORE_WEB_URL}")
            except Exception as e:
                Logger.info(f"[ControlPanel] [ПК] Rate URL: {PLAY_STORE_WEB_URL} ({e})")

    def exit_game(self, instance):
        app = App.get_running_app()
        if app:
            app.stop()


class LanguageControlButton(ControlButton, MLTextMixin):
    """Кнопка управления с поддержкой языков"""

    def __init__(self, text_key='', fallback_text='', **kwargs):
        self.fallback_text = fallback_text

        if text_key:
            kwargs['text_key'] = text_key

        super().__init__(**kwargs)
        Clock.schedule_once(lambda dt: self.update_text(), 0)

    def update_text(self, *args):
        app = App.get_running_app()
        if self.text_key and app and hasattr(app, '_'):
            new_text = app._(self.text_key)
            if self.text != new_text:
                self.text = new_text
        else:
            self.text = self.fallback_text