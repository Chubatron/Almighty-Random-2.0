# screens/menu_screen.py
from kivy.uix.screenmanager import Screen
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.clock import Clock
from kivy.properties import StringProperty
from kivy.graphics import Color, Rectangle
from kivy.logger import Logger
from kivy.app import App
from components.control_panel import ControlPanel
from components.icon_button import IconButton
from components.ad_button import AdButton
from sound_manager import SoundManager
from lucky_token import LuckyToken
from components.token_widget import TokenWidget
from kivy.core.window import Window

import sys
import os
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from animated_background import AnimatedBackground

try:
    from camera_position import camera_detector
except Exception:
    camera_detector = None


class MainMenuScreen(Screen):
    """Главное меню с кнопками"""

    coin_text = StringProperty('0')

    # ✅ FADE: сколько секунд держать защиту от повторного клика
    TRANSITION_LOCK_SECONDS = 1.5

    # ✅ Смещение token_widget при профиле камеры TOP LEFT (TL) в долях экрана (X, Y)
    TOKEN_TL_OFFSET_X = 0.0
    TOKEN_TL_OFFSET_Y = 0.0

    def __init__(self, **kwargs):
        self.screen_params = kwargs.pop('screen_params', None)
        super().__init__(**kwargs)

        self.sound_manager = SoundManager()
        self.tokens = LuckyToken()

        # Базовые доли позиции token_widget (из TokenWidget.DEFAULT_*)
        self._base_token_pos_hint = dict(
            getattr(TokenWidget, 'DEFAULT_POS_HINT', {'center_x': 0.5, 'center_y': 0.9})
        )

        # ✅ FADE: флаг «переход уже идёт» — блокирует повторные клики
        self._transitioning = False
        self._transition_reset_event = None

        layout = FloatLayout()

        # Анимированный фон
        self.background = AnimatedBackground()
        layout.add_widget(self.background)

        # Статический фон
        bg = Image(
            source='assets/backgrounds/indigo_bg.png',
            fit_mode='fill',
            size_hint=(1, 1),
            opacity=0.7
        )
        layout.add_widget(bg)

        # =====================================================================
        # ЗАГОЛОВОК — размер и позиция теперь в долях экрана
        # =====================================================================
        title = Label(
            text='TEST YOUR LUCK',
            font_name='assets/fonts/JockeyOne-Regular.ttf',
            font_size='32sp',
            bold=True,
            color=(1, 1, 1, 1),
            outline_color=(0, 0, 0, 1),
            outline_width=2,
            size_hint=(0.70, 0.07),
            pos_hint={'center_x': 0.5, 'top': 0.93},
        )
        with title.canvas.before:
            Color(1, 0, 0, 0)
            title._red_bg = Rectangle(pos=title.pos, size=title.size)
        title.bind(
            pos=lambda *a: setattr(title._red_bg, 'pos', title.pos),
            size=lambda *a: setattr(title._red_bg, 'size', title.size),
        )
        layout.add_widget(title)

        # ==================== LUCKY_TOKEN: ВИДЖЕТ ====================
        self.token_widget = TokenWidget()
        self.token_widget.set_value(self.tokens.get_balance())
        self.token_widget.set_state(True)
        layout.add_widget(self.token_widget)

        self.ad_button = AdButton(on_ad_click=self.on_ad_button_click)
        self.ad_button.attach_to_token_widget(self.token_widget)
        self._set_ad_button_visible(False)
        layout.add_widget(self.ad_button)

        self._apply_token_widget_position()
        self.tokens.bind(on_balance_changed=self._on_balance_changed)
        # ===========================================================

        # =====================================================================
        # КОНТЕЙНЕР С КНОПКАМИ (красная заливка) — в долях экрана.
        # =====================================================================
        bw, bh = 0.4, 0.12
        hs, vs = 0.1, 0.03
        sx, sy = 0.05, 0.7

        grid_w = 2 * bw + hs               # 0.9
        grid_h = 4 * bh + 3 * vs           # 0.57

        grid_y = sy - (grid_h - bh)        # 0.25

        games_bg = FloatLayout(
            size_hint=(grid_w, grid_h),
            pos_hint={'x': sx, 'y': grid_y},
        )
        with games_bg.canvas.before:
            Color(1, 0, 0, 0)
            games_bg._red_bg = Rectangle(pos=games_bg.pos, size=games_bg.size)
        games_bg.bind(
            pos=lambda *a: setattr(games_bg._red_bg, 'pos', games_bg.pos),
            size=lambda *a: setattr(games_bg._red_bg, 'size', games_bg.size),
        )
        layout.add_widget(games_bg)
        # =====================================================================

        # Создаем кнопки
        self.create_buttons(layout)

        # Панель управления
        self.control_panel = ControlPanel()
        layout.add_widget(self.control_panel)

        self.add_widget(layout)

    def _is_camera_tl(self):
        """Возвращает True, если активен профиль камеры TOP LEFT (TL)."""
        if camera_detector is None:
            return False
        if hasattr(camera_detector, 'is_tl'):
            return bool(camera_detector.is_tl)
        return getattr(camera_detector, 'position', 'TC') == 'TL'

    def _apply_token_widget_position(self):
        """Ставит token_widget в базовую позицию (TC) либо со смещением (TL)."""
        if not hasattr(self, 'token_widget') or self.token_widget is None:
            return

        base = dict(self._base_token_pos_hint)
        if not base:
            base = {'center_x': 0.5, 'center_y': 0.9}

        offset_x = float(self.TOKEN_TL_OFFSET_X) if self._is_camera_tl() else 0.0
        offset_y = float(self.TOKEN_TL_OFFSET_Y) if self._is_camera_tl() else 0.0

        updated = dict(base)
        if 'center_x' in updated:
            updated['center_x'] = float(updated['center_x']) + offset_x
        elif 'x' in updated:
            updated['x'] = float(updated['x']) + offset_x

        if 'center_y' in updated:
            updated['center_y'] = float(updated['center_y']) + offset_y
        elif 'y' in updated:
            updated['y'] = float(updated['y']) + offset_y
        elif 'top' in updated:
            updated['top'] = float(updated['top']) + offset_y

        self.token_widget.pos_hint = updated

        if hasattr(self, 'ad_button') and self.ad_button is not None:
            self.ad_button.sync_to_token_widget(self.token_widget)

    def _set_ad_button_visible(self, visible):
        """Показывает или скрывает ad_button в зависимости от готовности ролика."""
        if not hasattr(self, 'ad_button') or self.ad_button is None:
            return
        self.ad_button.disabled = not visible
        self.ad_button.opacity = 1.0 if visible else 0.0
        if visible and hasattr(self, 'token_widget') and self.token_widget is not None:
            self.ad_button.sync_to_token_widget(self.token_widget)

    def _sync_ad_button_with_app(self):
        """Синхронизирует видимость ad_button с состоянием rewarded-рекламы в App."""
        app = App.get_running_app()
        if app is not None and hasattr(app, 'sync_ad_button'):
            app.sync_ad_button(self)
            return

        ready = False
        if app is not None and hasattr(app, 'is_rewarded_ready'):
            try:
                ready = bool(app.is_rewarded_ready())
            except Exception as e:
                Logger.warning(f"[MENU] is_rewarded_ready error: {e}")
        self._set_ad_button_visible(ready)

    def _on_ad_reward(self, reward_type=None, reward_amount=None):
        """Начисляет награду за просмотр рекламы через LuckyToken."""
        try:
            self.tokens.reward_ad_watched()
            self._refresh_balance()
            Logger.info(
                f"[MENU] Начислена награда за рекламу через LuckyToken "
                f"(type={reward_type}, amount={reward_amount})"
            )
        except Exception as e:
            Logger.error(f"[MENU] Ошибка начисления награды за рекламу: {e}")

    def on_ad_button_click(self, instance):
        """Запускает rewarded-рекламу, если ролик загружен и готов к показу."""
        if self._transitioning:
            return

        app = App.get_running_app()
        if app is None or not hasattr(app, 'show_rewarded_ad'):
            Logger.warning("[MENU] Rewarded-реклама недоступна в App")
            self._set_ad_button_visible(False)
            return

        if hasattr(app, 'is_rewarded_ready') and not app.is_rewarded_ready():
            Logger.info("[MENU] Ролик ещё не готов — скрываем ad_button")
            self._set_ad_button_visible(False)
            return

        Logger.info("[MENU] Запуск rewarded-рекламы по нажатию ad_button")
        started = app.show_rewarded_ad(
            screen_name=self.name,
            on_reward=self._on_ad_reward,
            on_not_ready=lambda: self._set_ad_button_visible(False),
            on_closed=lambda _earned: self._sync_ad_button_with_app(),
            screen_orientation=getattr(self.ad_button, 'screen_orientation', 'landscape'),
            ad_rotation=getattr(self.ad_button, 'ad_rotation', 0.0),
        )
        if not started:
            self._set_ad_button_visible(False)

    # ==================== ✅ БАННЕР: СИНХРОНИЗАЦИЯ С App ====================

    def _sync_control_panel_with_banner(self):
        """Приводит положение панели в соответствие с флагом banner_ready у App.

        Вызывается при входе в меню. Если баннер уже загружен —
        панель сразу ставится на место (без анимации), чтобы не было
        «прыжка» на уже отрисованном экране.
        """
        app = App.get_running_app()
        if app is None:
            return
        try:
            banner_ready = bool(getattr(app, 'banner_ready', False))
            if banner_ready:
                Logger.info("[MENU] banner_ready=True → панель поднимается мгновенно")
                self.control_panel.raise_for_banner(duration=0)
            else:
                Logger.info("[MENU] banner_ready=False → панель остаётся внизу")
                self.control_panel.lower_without_banner(duration=0)
        except Exception as e:
            Logger.warning(f"[MENU] _sync_control_panel_with_banner error: {e}")

    # =====================================================================

    # ==================== ✅ FADE: СИГНАЛ ГОТОВНОСТИ ====================

    def notify_ready(self, delay=None):
        """Сообщает ScreenFader, что меню отрисовано — можно гасить затемнение."""
        Logger.info(f"[SCREEN] {self.name}: notify_ready scheduled (delay={delay})")
        try:
            from fade_overlay import ScreenFader
            fader = ScreenFader()
        except Exception as e:
            Logger.warning(f"[MainMenuScreen.notify_ready] не удалось получить ScreenFader: {e}")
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

    # ==================== ✅ FADE: ОЖИДАНИЕ ПОРТРЕТА ====================

    def _wait_for_portrait_then_ready(self):
        """Ждёт, пока Window.size станет портретным И стабилизируется."""
        STABLE_FRAMES = 3          # сколько проверок подряд должен быть портрет
        CHECK_INTERVAL = 0.05      # 50 мс
        timeout = 2.5

        start = Clock.get_boottime()
        stable_count = [0]
        last_size = [None]

        def check(dt):
            elapsed = Clock.get_boottime() - start
            current_size = (Window.width, Window.height)
            is_portrait = Window.height >= Window.width

            if current_size != last_size[0]:
                last_size[0] = current_size
                stable_count[0] = 0
                Logger.debug(f"[MENU] check: Window.size={current_size}, "
                             f"elapsed={elapsed:.2f}s (размер изменился, счётчик сброшен)")

            if is_portrait:
                stable_count[0] += 1
                if stable_count[0] >= STABLE_FRAMES:
                    Logger.info(f"[MENU] портрет стабилен ({current_size}), "
                                f"elapsed={elapsed:.2f}s, stable={stable_count[0]} → notify_ready")
                    self.notify_ready(delay=0.2)
                    return False
            else:
                stable_count[0] = 0

            if elapsed >= timeout:
                Logger.warning(f"[MENU] таймаут ожидания портрета "
                               f"({current_size}), elapsed={elapsed:.2f}s → notify_ready принудительно")
                self.notify_ready(delay=0.1)
                return False

            return True

        Clock.schedule_interval(check, CHECK_INTERVAL)

    # ==================== ✅ FADE: ЗАЩИТА ОТ ДВОЙНОГО КЛИКА ====================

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

    # ========================================================================

    def on_pre_enter(self, *args):
        Logger.info(f"[SCREEN] on_pre_enter START: {self.name}")
        try:
            from kivy.utils import platform

            self._apply_token_widget_position()
            self._refresh_balance()
            self._cancel_transition_lock()
            if hasattr(self, 'ad_button') and hasattr(self, 'token_widget'):
                self.ad_button.sync_to_token_widget(self.token_widget)
            self._sync_ad_button_with_app()

            # ✅ БАННЕР: синхронизируем положение панели с фактическим
            # состоянием баннера ДО отрисовки, чтобы не было «прыжка».
            self._sync_control_panel_with_banner()

            if not self.sound_manager.is_muted():
                self.sound_manager.play()
            else:
                Logger.info(f"[MENU] Звук выключен, не запускаем")

            if platform == 'android':
                self._wait_for_portrait_then_ready()
            else:
                self.notify_ready(delay=0.2)
        except Exception:
            Logger.error(f"[SCREEN] on_pre_enter FAILED: {self.name}\n" + traceback.format_exc())
            raise
        Logger.info(f"[SCREEN] on_pre_enter END: {self.name}")

    def _refresh_balance(self):
        if hasattr(self, 'token_widget') and self.token_widget:
            self.token_widget.set_value(self.tokens.get_balance())
            self.token_widget.set_state(self.tokens.get_balance() > 0)

    def _on_balance_changed(self, instance, new_balance):
        if hasattr(self, 'token_widget') and self.token_widget:
            self.token_widget.set_value(int(new_balance))
            self.token_widget.set_state(int(new_balance) > 0)

    def on_leave(self, *args):
        Logger.info(f"[SCREEN] on_leave START: {self.name}")
        try:
            try:
                self.tokens.unbind(on_balance_changed=self._on_balance_changed)
            except Exception:
                pass

            self._cancel_transition_lock()
        except Exception:
            Logger.error(f"[SCREEN] on_leave FAILED: {self.name}\n" + traceback.format_exc())
            raise
        Logger.info(f"[SCREEN] on_leave END: {self.name}")

    def create_buttons(self, layout):
        # Порядок слева направо, сверху вниз:
        # Coin, Dice, Roulette, Rus_roulette, RPS, Magic_ball, RandNum, Quiz
        sports = [
            ('Heads or Tails?', 'assets/images/buttons/Grey_cent_button.png', 'coin', self.change_to_game),
            ('Dice', 'assets/images/buttons/Dice_button.png', 'dice', self.change_to_game),
            ('Roulette', 'assets/images/buttons/Blue_roulette_button.png', 'roulette', self.change_to_game),
            ('Rus Roulette', 'assets/images/buttons/Red_rus_roulette_button.png', 'rus_roulette', self.change_to_game),
            ('Rock, Paper, Scissors', 'assets/images/buttons/rsp_button.png', 'rsp', self.change_to_game),
            ('MagicBall', 'assets/images/buttons/Football_ball_button.png', 'magic_ball', self.change_to_game),
            ('RandNum', 'assets/images/buttons/Green_random_button.png', 'random', self.change_to_game),
            ('Quiz', 'assets/images/buttons/Green_quiz_button.png', 'quiz', self.change_to_game),
        ]

        rows, cols = 4, 2
        button_width, button_height = 0.4, 0.12
        horizontal_spacing, vertical_spacing = 0.1, 0.03
        start_x, start_y = 0.05, 0.7

        for i, (text, icon_path, screen_name, callback) in enumerate(sports):
            row, col = i // cols, i % cols
            x_pos = start_x + col * (button_width + horizontal_spacing)
            y_pos = start_y - row * (button_height + vertical_spacing)

            btn = IconButton(
                text=text,
                icon_path=icon_path,
                sport=screen_name,
                size_hint=(button_width, button_height),
                pos_hint={'x': x_pos, 'y': y_pos},
                callback=callback,
                sound_manager=self.sound_manager
            )
            layout.add_widget(btn)

    # ==================== ✅ FADE: ПЕРЕХОДЫ С БЛОКИРОВКОЙ ====================

    def change_to_game(self, instance):
        if self._transitioning:
            Logger.info(f"[MENU] change_to_game('{instance.sport}') — переход уже идёт, игнор")
            return

        Logger.info(f"🎮 [MENU] Переход на {instance.sport}")

        self._lock_transition()

        try:
            from main import switch_screen
            switch_screen(instance.sport)
        except Exception:
            Logger.error(f"[MENU] switch_screen('{instance.sport}') failed\n" + traceback.format_exc())
            self._cancel_transition_lock()
            return

        def call_start_game(dt):
            try:
                screen = self.manager.get_screen(instance.sport)
                if hasattr(screen, 'start_game'):
                    screen.start_game()
                    Logger.info(f"[MENU] start_game вызван для {instance.sport}")
            except Exception as e:
                Logger.warning(f"[MENU] Ошибка вызова start_game для {instance.sport}: {e}")

        Clock.schedule_once(call_start_game, 0.2)

    def change_to_intermediate_roulette(self, instance):
        if self._transitioning:
            Logger.info(f"[MENU] change_to_intermediate_roulette() — переход уже идёт, игнор")
            return

        Logger.info(f"🎲 [MENU] Переход на промежуточный экран рулетки")

        self._lock_transition()

        try:
            from main import switch_screen
            switch_screen('intermediate_roulette')
        except Exception:
            Logger.error(f"[MENU] switch_screen('intermediate_roulette') failed\n" + traceback.format_exc())
            self._cancel_transition_lock()
            return