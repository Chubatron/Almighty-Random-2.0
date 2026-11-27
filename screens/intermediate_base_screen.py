# screens/intermediate_base_screen.py
from kivy.uix.screenmanager import Screen
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.properties import StringProperty
from kivy.clock import Clock
from kivy.animation import Animation
from kivy.uix.behaviors import ButtonBehavior
from kivy.core.audio import SoundLoader
from kivy.utils import platform
from kivy.core.window import Window
from kivy.logger import Logger
from sound_manager import SoundManager
import os
import traceback


class IntermediateScreen(Screen):
    """Базовый класс для промежуточных экранов (меню выбора)"""

    # ✅ FADE: сколько секунд блокировать повторные клики после первого
    TRANSITION_LOCK_SECONDS = 1.5

    def __init__(self, **kwargs):
        # Извлекаем screen_params
        self.screen_params = kwargs.pop('screen_params', None)
        super().__init__(**kwargs)

        self.layout = FloatLayout()
        self.sound_manager = SoundManager()

        # Кнопка назад (будет создана позже, после получения размеров экрана)
        self.back_button = None
        self.back_sound = None

        # ✅ FADE: защита от двойного клика
        self._transitioning = False
        self._transition_reset_event = None

        # Загружаем звук для кнопки
        self.load_back_sound()

        self.add_widget(self.layout)

        # ✅ Обновляем позицию кнопки при изменении размера экрана
        # (как в BaseGameScreen: _on_size_change → _update_button_position)
        self.bind(size=self._on_size_change)

    # ==================== РАЗМЕРЫ ЭКРАНА (как в BaseGameScreen) ====================

    def get_screen_width(self):
        if platform == 'android':
            return Window.system_size[0]
        else:
            if self.screen_params and self.screen_params.width > 0:
                return self.screen_params.width
            return Window.width

    def get_screen_height(self):
        if platform == 'android':
            return Window.system_size[1]
        else:
            if self.screen_params and self.screen_params.height > 0:
                return self.screen_params.height
            return Window.height

    # ==================== ЗВУК ====================

    def load_back_sound(self):
        """Загружает звук для кнопки назад"""
        sound_path = 'assets/sounds/Schpun.ogg'
        if os.path.exists(sound_path):
            self.back_sound = SoundLoader.load(sound_path)
            if self.back_sound:
                self.back_sound.volume = 0.8
        else:
            Logger.warning(f"[INTERMEDIATE] Back button sound file not found: {sound_path}")

    def play_back_sound(self):
        """Воспроизводит звук при нажатии на кнопку назад (с учётом mute)"""
        if self.sound_manager and self.sound_manager.is_muted():
            return
        if hasattr(self, 'back_sound') and self.back_sound:
            try:
                self.back_sound.play()
                Logger.info(f"[INTERMEDIATE] {self.name}: back sound played")
            except Exception:
                pass

    # ==================== ✅ FADE: СИГНАЛ ГОТОВНОСТИ ====================

    def notify_ready(self, delay=None):
        """Сообщает ScreenFader, что экран отрисован — можно гасить затемнение.

        IntermediateScreen наследует Screen, а не BaseGameScreen,
        поэтому метод дублируется здесь. Один раз — работает для всех
        промежуточных экранов (roulette, dice, ...).
        """
        Logger.info(f"[SCREEN] {self.name}: notify_ready scheduled (delay={delay})")
        try:
            from fade_overlay import ScreenFader
            fader = ScreenFader()
        except Exception as e:
            Logger.warning(f"[IntermediateScreen.notify_ready] не удалось получить ScreenFader: {e}")
            return

        screen_name = self.name

        def _call(dt):
            try:
                fader.notify_ready(screen_name)
                Logger.info(f"[SCREEN] {screen_name}: fade released")
            except Exception:
                Logger.error(f"[SCREEN] {screen_name}: notify_ready callback failed\n" + traceback.format_exc())

        if delay is None:
            Clock.schedule_once(_call, 0)
        else:
            Clock.schedule_once(_call, delay)

    # ==================== ✅ FADE: ЛОК ПЕРЕХОДА ====================

    def _lock_transition(self):
        """Ставит блокировку и планирует её снятие через TRANSITION_LOCK_SECONDS."""
        self._transitioning = True
        if self._transition_reset_event is not None:
            try:
                self._transition_reset_event.cancel()
            except Exception:
                pass
        self._transition_reset_event = Clock.schedule_once(
            self._reset_transition_lock, self.TRANSITION_LOCK_SECONDS
        )

    def _reset_transition_lock(self, dt):
        self._transitioning = False
        self._transition_reset_event = None

    def _cancel_transition_lock(self):
        if self._transition_reset_event is not None:
            try:
                self._transition_reset_event.cancel()
            except Exception:
                pass
            self._transition_reset_event = None
        self._transitioning = False

    # ================================================================

    # ==================== ЖИЗНЕННЫЙ ЦИКЛ ====================

    def on_enter(self):
        """При входе на промежуточный экран - возвращаем громкость и создаём кнопку"""
        Logger.info(f"[SCREEN] on_enter START: {self.name}")
        try:
            self.sound_manager.fade_to(1.0, duration=0.5)
            # Создаём кнопку после получения размеров экрана
            Clock.schedule_once(lambda dt: self.create_back_button(), 0.05)

            # ✅ FADE: на случай, если предыдущий переход не сбросил флаг
            # (например, пользователь вернулся, но блокировка "залипла").
            self._cancel_transition_lock()

            # ✅ FADE: сигнал фасаду — 0.15 с хватает на отрисовку кнопки + фона
            self.notify_ready(delay=0.15)
        except Exception:
            Logger.error(f"[SCREEN] on_enter FAILED: {self.name}\n" + traceback.format_exc())
            raise
        Logger.info(f"[SCREEN] on_enter END: {self.name}")

    def on_leave(self):
        """При выходе с промежуточного экрана"""
        Logger.info(f"[SCREEN] on_leave START: {self.name}")
        try:
            # ✅ FADE: снимаем блокировку при выходе
            self._cancel_transition_lock()
        except Exception:
            Logger.error(f"[SCREEN] on_leave FAILED: {self.name}\n" + traceback.format_exc())
            raise
        Logger.info(f"[SCREEN] on_leave END: {self.name}")

    # ==================== РЕСАЙЗ ====================

    def _on_size_change(self, instance, value):
        """При изменении размера экрана обновляем позицию кнопки."""
        if self.back_button:
            Clock.schedule_once(lambda dt: self._update_button_position(), 0.05)

    def _update_button_position(self):
        """Обновляет размер и позицию кнопки — ИДЕНТИЧНО BaseGameScreen."""
        if not self.back_button:
            return
        real_width = self.get_screen_width()
        real_height = self.get_screen_height()
        btn_size = real_width * 0.1
        btn_x = real_width * 0.05      # ✅ 5% — как в BaseGameScreen
        btn_y = real_height * 0.05     # ✅ 5% — как в BaseGameScreen
        self.back_button.size = (btn_size, btn_size)
        self.back_button.pos = (btn_x, btn_y)

    # ==================== КНОПКА НАЗАД ====================

    def create_back_button(self):
        """Создает единую кнопку возврата в меню для всех промежуточных экранов.

        Позиция и размер ИДЕНТИЧНЫ BaseGameScreen:
            btn_size = real_width * 0.1
            btn_x    = real_width * 0.05
            btn_y    = real_height * 0.05
        """
        # Удаляем старую кнопку если есть
        if self.back_button and self.back_button in self.layout.children:
            self.layout.remove_widget(self.back_button)

        class ImageButton(ButtonBehavior, Image):
            pass

        # Получаем реальные размеры экрана
        real_width = self.get_screen_width()
        real_height = self.get_screen_height()

        Logger.debug(f"[INTERMEDIATE] {self.name}: screen size {real_width}x{real_height}")

        # ✅ Размер и позиция — точно как в BaseGameScreen
        btn_size = real_width * 0.1
        btn_x = real_width * 0.05      # 5% от ширины (было 10%)
        btn_y = real_height * 0.05     # 5% от высоты

        Logger.debug(f"[INTERMEDIATE] {self.name}: back button size={btn_size}, pos=({btn_x}, {btn_y})")

        back_btn = ImageButton(
            source='assets/images/buttons/Orange_back_to_menu_button.png',
            size_hint=(None, None),
            size=(btn_size, btn_size),
            pos=(btn_x, btn_y),
            allow_stretch=True,
            mipmap=True,               # ✅ как в BaseGameScreen
        )

        def on_press(instance):
            Animation(opacity=0.7, duration=0.1).start(instance)

        def on_release(instance):
            Animation(opacity=1.0, duration=0.1).start(instance)
            self.play_back_sound()
            Clock.schedule_once(lambda dt: self.go_to_menu(), 0.1)

        back_btn.bind(on_press=on_press)
        back_btn.bind(on_release=on_release)

        self.back_button = back_btn
        self.layout.add_widget(back_btn)
        Logger.info(f"[INTERMEDIATE] {self.name}: back button added at pos={back_btn.pos}, size={back_btn.size}")

    # ==================== НАВИГАЦИЯ ====================

    def go_to_menu(self, instance=None):
        """Возврат в главное меню - используем switch_screen для пересоздания экранов
        (внутри main.switch_screen теперь срабатывает fade overlay)."""
        Logger.info(f"[INTERMEDIATE] {self.name}: go_to_menu")
        try:
            from main import switch_screen
            switch_screen('menu')
        except Exception:
            Logger.error(f"[INTERMEDIATE] {self.name}: switch_screen('menu') failed\n"
                         + traceback.format_exc())

    def go_to_game(self, game_name):
        """Переход к игре - используем switch_screen для пересоздания экранов
        (внутри main.switch_screen теперь срабатывает fade overlay)."""
        Logger.info(f"[INTERMEDIATE] {self.name}: go_to_game('{game_name}')")
        try:
            from main import switch_screen
            switch_screen(game_name)
        except Exception:
            Logger.error(f"[INTERMEDIATE] {self.name}: switch_screen('{game_name}') failed\n"
                         + traceback.format_exc())