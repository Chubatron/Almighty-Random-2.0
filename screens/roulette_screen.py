"""
RouletteScreen — экран рулетки.
"""
import os
import math
import random
from kivy.animation import Animation
from kivy.core.audio import SoundLoader
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.widget import Widget
from kivy.uix.popup import Popup
from kivy.graphics import Color, Rectangle, Ellipse, Line
from screens.base_game_screen import BaseGameScreen
from kivy.properties import NumericProperty
from kivy.graphics import Rotate, PushMatrix, PopMatrix
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.utils import platform
from kivy.logger import Logger
from kivy.app import App

from components.token_widget import TokenWidget
from components.ad_button import AdButton
from lucky_token import LuckyToken
from screens.roulette.bets_modal import BetsModal


WHEEL_DEBUG = True
BUTTON_DEBUG = True


def _wheel_log(stage, **kwargs):
    if not WHEEL_DEBUG:
        return
    parts = [f"🎡 [WHEEL][{stage}]"]
    for k, v in kwargs.items():
        parts.append(f"{k}={v}")
    print(" | ".join(parts))


def _btn_log(stage, **kwargs):
    if not BUTTON_DEBUG:
        return
    parts = [f"🔲 [BTN][{stage}]"]
    for k, v in kwargs.items():
        parts.append(f"{k}={v}")
    print(" | ".join(parts))


def _log_button_geometry(label, btn, ref_w=None, ref_h=None):
    if not btn:
        print(f"🔲 [BTN][{label}] — кнопка отсутствует (None)")
        return
    sw = ref_w if ref_w is not None else Window.width
    sh = ref_h if ref_h is not None else Window.height
    print(
        f"🔲 [BTN][{label}] "
        f"size=({btn.width:.1f} x {btn.height:.1f}) | "
        f"pos=({btn.x:.1f}, {btn.y:.1f}) | "
        f"center=({btn.center_x:.1f}, {btn.center_y:.1f}) | "
        f"right={btn.right:.1f} top={btn.top:.1f} | "
        f"gaps: L={btn.x:.1f} R={sw - btn.right:.1f} "
        f"B={btn.y:.1f} T={sh - btn.top:.1f} | "
        f"ref_screen=({sw:.1f} x {sh:.1f})"
    )


def _log_all_buttons(screen, stage):
    if not BUTTON_DEBUG:
        return
    sw, sh = Window.width, Window.height
    _btn_log(stage,
             screen_w=f"{sw:.1f}",
             screen_h=f"{sh:.1f}",
             layout_w=f"{screen.layout.width:.1f}" if screen.layout else "None",
             layout_h=f"{screen.layout.height:.1f}" if screen.layout else "None")
    _log_button_geometry("BACK", getattr(screen, 'back_button', None), sw, sh)
    _log_button_geometry("CHIPS", getattr(screen, 'bets_button', None), sw, sh)


class AdaptiveBackground(Image):

    def __init__(self, source='', **kwargs):
        super().__init__(**kwargs)
        self.source = source
        self.allow_stretch = True
        self.keep_ratio = True
        self.size_hint = (None, None)
        Window.bind(on_resize=self._on_window_resize)
        self.bind(texture=self._on_texture_loaded)
        # ✅ Отписка при удалении из дерева, чтобы не копились зомби-подписки
        self.bind(parent=self._on_parent)
        Clock.schedule_once(lambda dt: self._update_display(), 0.1)

    def _on_parent(self, instance, parent):
        if parent is None:
            try:
                Window.unbind(on_resize=self._on_window_resize)
            except Exception:
                pass
            try:
                self.unbind(texture=self._on_texture_loaded)
            except Exception:
                pass
            try:
                self.unbind(parent=self._on_parent)
            except Exception:
                pass

    def _on_texture_loaded(self, instance, value):
        Clock.schedule_once(lambda dt: self._update_display(), 0.1)

    def _on_window_resize(self, window, width, height):
        Clock.schedule_once(lambda dt: self._update_display(), 0.05)

    def _update_display(self, *args):
        if not self.texture:
            return
        if Window.width <= 0 or Window.height <= 0:
            return
        tex_w = self.texture.width
        tex_h = self.texture.height
        if tex_w == 0 or tex_h == 0:
            return
        screen_w = Window.width
        screen_h = Window.height
        scale = max(screen_w / tex_w, screen_h / tex_h)
        self.width = tex_w * scale
        self.height = tex_h * scale
        self.x = (screen_w - self.width) / 2
        self.y = (screen_h - self.height) / 2


class RotatingImage(Image):
    angle = NumericProperty(0)

    def __init__(self, **kwargs):
        kwargs.setdefault('allow_stretch', True)
        kwargs.setdefault('keep_ratio', True)
        kwargs.setdefault('mipmap', True)
        super().__init__(**kwargs)
        self._rotate = None
        self._setup_graphics()
        self.bind(pos=self._update_origin, size=self._update_origin,
                  angle=self._update_angle)

    def _setup_graphics(self):
        with self.canvas.before:
            PushMatrix()
            self._rotate = Rotate(angle=self.angle, origin=self.center)
        with self.canvas.after:
            PopMatrix()

    def _update_angle(self, instance, value):
        if self._rotate:
            self._rotate.angle = value

    def _update_origin(self, *args):
        if self._rotate:
            self._rotate.origin = (self.x + self.width / 2,
                                   self.y + self.height / 2)


class ImageButton(ButtonBehavior, Image):
    pass


class RouletteScreen(BaseGameScreen):
    DEBUG_MODE = False

    reject_sound_path = 'assets/sounds/reject.ogg'

    SPIN_PULSE_SCALE     = 1.15
    SPIN_PULSE_DURATION  = 0.45
    SPIN_PULSE_REPEATS   = 3

    CHIPS_PULSE_SCALE     = 1.15
    CHIPS_PULSE_DURATION  = 0.35
    CHIPS_PULSE_REPEATS   = 3

    BETS_BTN_ENABLED_OPACITY = 1.0
    BETS_TIMER_SECONDS = 12
    PAYOUT_DELAY_SECONDS = 0.5
    PAYOUT_STEP_SECONDS = 0.08

    # ===== ЖЕТОН (как в CoinScreen) =====
    TOKEN_SIZE_COEFF = 0.16
    TOKEN_CENTER_X_COEFF = 0.5
    TOKEN_CENTER_Y_COEFF = 0.96

    # ===== ЖЁСТКИЙ ЛИМИТ ПУЛЬСАЦИЙ ЗА СЕРИЮ =====
    MAX_TOKEN_PULSES = 5
    TOKEN_PULSE_MIN_GAP = 0.08
    TOKEN_PULSE_UP = 0.12
    TOKEN_PULSE_DOWN = 0.18

    # ===== ОГРАНИЧЕНИЕ ЦВЕТОВЫХ МИГАНИЙ =====
    MAX_FLASHES = 5
    FLASH_MIN_GAP = 0.25

    def __init__(self, game_manager=None, **kwargs):
        super().__init__(**kwargs)
        self.name = 'roulette'
        self.sound_file = 'assets/sounds/roulette_music.mp3'

        self.adaptive_bg = None
        self.roulette_type = 'european'

        self.wheel = None
        self.wheel_container = None
        self.is_spinning = False
        self._round_active = False
        self.current_rotation = 0
        self.ball_launched = False
        self.result_popup_closed = True
        self.wheel_only_mode = False

        self.spin_button = None
        self.bets_button = None
        self.bets_modal = None

        self.wheel_spin_sound = None
        self.ball_roll_sound = None
        self.chamber_sound = None

        self.spin_timer = None
        self.ball_timer = None

        self.spin_pulse_anim = None
        self.chips_pulse_anim = None

        self.bets_timer_seconds_left = None
        self.bets_timer_event = None
        self.bets_placed = False

        self.last_bets = {}
        self.current_bets = {}
        self._winning_number = None
        self._result_popup_center_hint = None

        self._reward_start_queue = []
        self._current_start_hint = None

        self._reward_credited = 0
        self._reward_target = 0

        self._payout_queue = []
        self._payout_event = None
        self._payout_remaining = 0

        self.screen_density = 1.0

        self.tokens = LuckyToken()
        self.token_widget = None
        self.ad_button = None
        self._ad_pulse_anim = None
        self._ad_base_size = None

        # ✅ Привязка позиции жетона к геометрии layout (а не только к Window)
        self._layout_geom_bound = False

        self._back_pos_bound = False

        self.reject_sound = None
        self._load_reject_sound()

        # ===== ПУЛЬСАЦИИ ЖЕТОНА =====
        self._token_pulse_active = False
        self._token_pulse_pending = 0
        self._token_pulse_event = None
        self._token_pulses_played = 0

        # ===== ЦВЕТОВЫЕ МИГАНИЯ =====
        self._flash_active = False
        self._flash_count = 0
        self._flash_last_time = 0.0

        self.roulette_data = {
            'european': {
                'button_image': 'assets/images/buttons/Roulette_switch_button.png',
                'name': 'EUROPEAN ROULETTE',
                'button_text': 'SWITCH',
                'button_color': (0.2, 0.4, 0.8, 1),
                'numbers': [
                    '0', '32', '15', '19', '4', '21', '2', '25', '17', '34',
                    '6', '27', '13', '36', '11', '30', '8', '23', '10', '5',
                    '24', '16', '33', '1', '20', '14', '31', '9', '22', '18',
                    '29', '7', '28', '12', '35', '3', '26'
                ],
                'colors': {
                    '0': (0, 0.5, 0, 1),
                    '32': (0.8, 0, 0, 1), '15': (0, 0, 0, 1), '19': (0.8, 0, 0, 1),
                    '4': (0, 0, 0, 1), '21': (0.8, 0, 0, 1), '2': (0, 0, 0, 1),
                    '25': (0.8, 0, 0, 1), '17': (0, 0, 0, 1), '34': (0.8, 0, 0, 1),
                    '6': (0, 0, 0, 1), '27': (0.8, 0, 0, 1), '13': (0, 0, 0, 1),
                    '36': (0.8, 0, 0, 1), '11': (0, 0, 0, 1), '30': (0.8, 0, 0, 1),
                    '8': (0, 0, 0, 1), '23': (0, 0, 0, 1), '10': (0, 0, 0, 1),
                    '5': (0.8, 0, 0, 1), '24': (0, 0, 0, 1), '16': (0, 0, 0, 1),
                    '33': (0.8, 0, 0, 1), '1': (0.8, 0, 0, 1), '20': (0, 0, 0, 1),
                    '14': (0.8, 0, 0, 1), '31': (0, 0, 0, 1), '9': (0.8, 0, 0, 1),
                    '22': (0, 0, 0, 1), '18': (0, 0, 0, 1), '29': (0, 0, 0, 1),
                    '7': (0.8, 0, 0, 1), '28': (0, 0, 0, 1), '12': (0.8, 0, 0, 1),
                    '35': (0, 0, 0, 1), '3': (0.8, 0, 0, 1), '26': (0, 0, 0, 1)
                }
            },
            'american': {
                'button_image': 'assets/images/buttons/Roulette_switch_button.png',
                'name': 'AMERICAN ROULETTE',
                'button_text': 'SWITCH',
                'button_color': (0.8, 0.2, 0.2, 1),
                'numbers': [
                    '0', '28', '9', '26', '30', '11', '7', '20', '32', '17',
                    '5', '22', '34', '15', '3', '24', '36', '13', '1', '00',
                    '27', '10', '25', '29', '12', '8', '19', '31', '18', '6',
                    '21', '33', '16', '4', '23', '35', '14', '2'
                ],
                'colors': {
                    '0': (0, 0.5, 0, 1),
                    '00': (0, 0.5, 0, 1),
                    '28': (0, 0, 0, 1), '9': (0.8, 0, 0, 1), '26': (0, 0, 0, 1),
                    '30': (0, 0, 0, 1), '11': (0.8, 0, 0, 1), '7': (0.8, 0, 0, 1),
                    '20': (0, 0, 0, 1), '32': (0.8, 0, 0, 1), '17': (0.8, 0, 0, 1),
                    '5': (0, 0, 0, 1), '22': (0.8, 0, 0, 1), '34': (0, 0, 0, 1),
                    '15': (0.8, 0, 0, 1), '3': (0, 0, 0, 1), '24': (0, 0, 0, 1),
                    '36': (0, 0, 0, 1), '13': (0, 0, 0, 1), '1': (0.8, 0, 0, 1),
                    '27': (0.8, 0, 0, 1), '10': (0, 0, 0, 1), '25': (0.8, 0, 0, 1),
                    '29': (0, 0, 0, 1), '12': (0, 0, 0, 1), '8': (0, 0, 0, 1),
                    '19': (0.8, 0, 0, 1), '31': (0, 0, 0, 1), '18': (0, 0, 0, 1),
                    '6': (0, 0, 0, 1), '21': (0.8, 0, 0, 1), '33': (0, 0, 0, 1),
                    '16': (0, 0, 0, 1), '4': (0, 0, 0, 1), '23': (0, 0, 0, 1),
                    '35': (0, 0, 0, 1), '14': (0, 0, 0, 1), '2': (0, 0, 0, 1)
                }
            }
        }

        self.bind(size=self.on_size)

    # ==================== ЗВУК ОТКАЗА ====================

    def _load_reject_sound(self):
        if os.path.exists(self.reject_sound_path):
            self.reject_sound = SoundLoader.load(self.reject_sound_path)
            if self.reject_sound:
                self.reject_sound.volume = 0.8

    def _play_reject_sound(self):
        if self.sound_manager.is_muted():
            return
        if self.reject_sound:
            try:
                if self.reject_sound.state == 'play':
                    self.reject_sound.stop()
                self.reject_sound.play()
            except Exception:
                pass

    # ==================== НАГРАДА ====================

    def _get_real_layout_size(self):
        """
        Переопределяем ТОЛЬКО чтобы не подменять размерами Window.
        Возвращает (layout.width, layout.height) — как ожидает BaseGameScreen.
        Если layout ещё не готов — возвращаем (0, 0), чтобы вызывающий код
        мог отложить позиционирование.

        ⚠️ ВАЖНО: сигнатура (2 значения) сохранена специально, потому что
        BaseGameScreen._create_reward_image делает:
            layout_w, layout_h = self._get_real_layout_size()
        """
        layout = self.layout
        if layout is None or layout.width <= 1 or layout.height <= 1:
            return (0, 0)
        return (layout.width, layout.height)

    def _get_layout_geometry(self):
        """
        Расширенная геометрия layout'а: (w, h, x, y) или None, если не готов.
        Используется ТОЛЬКО внутри RouletteScreen для позиционирования
        жетона и расчёта подсказок наград.
        """
        layout = self.layout
        if layout is None or layout.width <= 1 or layout.height <= 1:
            return None
        return (layout.width, layout.height, layout.x, layout.y)

    def _capture_result_popup_center(self):
        try:
            if self.result_popup is None:
                self._result_popup_center_hint = None
                return
            content = self.result_popup.content
            if content is None:
                self._result_popup_center_hint = None
                return
            geom = self._get_layout_geometry()
            if geom is None:
                return
            layout_w, layout_h, layout_x, layout_y = geom
            cx = (content.center_x - layout_x) / layout_w
            cy = (content.center_y - layout_y) / layout_h
            self._result_popup_center_hint = {'center_x': cx, 'center_y': cy}
            _wheel_log("_capture_result_popup_center",
                       cx=cx, cy=cy)
        except Exception as e:
            print(f"⚠️ [RouletteScreen] _capture_result_popup_center error: {e}")
            self._result_popup_center_hint = None

    def get_reward_start_hint(self):
        if self._current_start_hint is not None:
            return dict(self._current_start_hint)
        if self._result_popup_center_hint is not None:
            return dict(self._result_popup_center_hint)
        return {'center_x': 0.5, 'center_y': 0.5}

    def get_reward_target_hint(self):
        geom = self._get_layout_geometry()
        if geom is None:
            return {'center_x': 0.5, 'center_y': 0.5}
        layout_w, layout_h, layout_x, layout_y = geom
        if self.token_widget and self.token_widget.parent:
            return {
                'center_x': (self.token_widget.center_x - layout_x) / layout_w,
                'center_y': (self.token_widget.center_y - layout_y) / layout_h,
            }
        return {'center_x': 0.5, 'center_y': 0.5}

    def _build_reward_start_points(self, amount):
        base = (
            dict(self._result_popup_center_hint)
            if self._result_popup_center_hint is not None
            else {'center_x': 0.5, 'center_y': 0.5}
        )
        return [dict(base) for _ in range(amount)]

    def _create_single_reward(self):
        if self._reward_start_queue:
            self._current_start_hint = self._reward_start_queue.pop(0)
        else:
            self._current_start_hint = None
        return super()._create_single_reward()

    def show_reward(self, amount=1):
        try:
            amount = int(amount)
        except Exception:
            amount = 1
        if amount < 1:
            amount = 1
        self._reward_start_queue = self._build_reward_start_points(amount)
        self._current_start_hint = None
        super().show_reward(amount=amount)

    # ==================== ПРИЛЁТ НАГРАДЫ = НАЧИСЛЕНИЕ + ПУЛЬС + МЕРЦАНИЕ ====================

    def on_reward_arrived(self):
        print(f"🎯 [RouletteScreen] on_reward_arrived, "
              f"token_widget={self.token_widget is not None}, "
              f"credited={self._reward_credited}/{self._reward_target}, "
              f"pulses_played={self._token_pulses_played}/{self.MAX_TOKEN_PULSES}")

        if not self.token_widget:
            return

        if self._reward_credited < self._reward_target:
            self._reward_credited += 1
            try:
                self.tokens.add(1, reason="roulette_win")
                _wheel_log("on_reward_arrived.add",
                           credited=self._reward_credited,
                           target=self._reward_target,
                           balance=self.tokens.get_balance())
            except Exception as e:
                print(f"⚠️ [RouletteScreen] tokens.add(1) in on_reward_arrived: {e}")

        self._request_token_pulse()
        self._request_flash_token_widget()

    def _recalc_token_base_size(self):
        geom = self._get_layout_geometry()
        if geom is None:
            # Безопасный fallback — не ломаемся до готовности layout.
            return (1.0, 1.0)
        layout_w, layout_h, _, _ = geom
        base_size = min(layout_w, layout_h) * self.TOKEN_SIZE_COEFF
        return (base_size, base_size)

    def _force_token_base_size(self, also_reposition=False):
        """Принудительно ставит эталонный размер (и позицию, если нужно),
        отменяя все size-анимации. Безопасно вызывать в любой момент.
        """
        if not self.token_widget:
            return
        try:
            Animation.cancel_all(self.token_widget, 'size')
        except Exception:
            pass
        base = self._recalc_token_base_size()
        try:
            self.token_widget.size = base
        except Exception:
            return
        if also_reposition:
            self._position_token_widget()

    def _request_token_pulse(self):
        if not self.token_widget:
            return

        if self._token_pulses_played >= self.MAX_TOKEN_PULSES:
            # Лимит исчерпан — просто гарантируем нормальный размер.
            if not self._token_pulse_active:
                self._force_token_base_size()
            return

        if self._token_pulse_active:
            remaining_budget = self.MAX_TOKEN_PULSES - self._token_pulses_played
            if remaining_budget <= 0:
                return
            if self._token_pulse_pending < remaining_budget:
                self._token_pulse_pending += 1
            return

        self._start_token_pulse()

    def _start_token_pulse(self):
        if not self.token_widget:
            return
        if self._token_pulses_played >= self.MAX_TOKEN_PULSES:
            # Защита: не запускаем сверх лимита, но размер нормализуем.
            self._force_token_base_size()
            return

        geom = self._get_layout_geometry()
        if geom is None:
            # layout ещё не готов — попробуем позже.
            self._token_pulse_event = Clock.schedule_once(
                lambda dt: self._start_token_pulse(),
                self.TOKEN_PULSE_MIN_GAP
            )
            return

        base = self._recalc_token_base_size()

        # Перед стартом всегда явно ставим эталон — это убирает накопления.
        try:
            Animation.cancel_all(self.token_widget, 'size')
        except Exception:
            pass
        try:
            self.token_widget.size = base
        except Exception:
            return

        self._token_pulse_active = True
        self._token_pulses_played += 1

        big = (base[0] * 1.15, base[1] * 1.15)

        anim = (
            Animation(size=big, duration=self.TOKEN_PULSE_UP, t='out_quad') +
            Animation(size=base, duration=self.TOKEN_PULSE_DOWN, t='in_quad')
        )

        def _on_complete(*_args):
            # ✅ Гарантированно возвращаем эталон после пульсации.
            if self.token_widget:
                try:
                    Animation.cancel_all(self.token_widget, 'size')
                except Exception:
                    pass
                try:
                    self.token_widget.size = base
                except Exception:
                    pass

            self._token_pulse_active = False

            # Есть ещё в очереди и бюджет?
            if (self._token_pulse_pending > 0
                    and self._token_pulses_played < self.MAX_TOKEN_PULSES):
                self._token_pulse_pending -= 1
                if self._token_pulse_event:
                    try:
                        self._token_pulse_event.cancel()
                    except Exception:
                        pass
                self._token_pulse_event = Clock.schedule_once(
                    lambda dt: self._start_token_pulse(),
                    self.TOKEN_PULSE_MIN_GAP
                )
            else:
                # Серия завершена — на всякий случай ещё раз эталон.
                self._force_token_base_size()

        anim.bind(on_complete=_on_complete)
        anim.start(self.token_widget)

    def _cancel_token_pulses(self):
        if self._token_pulse_event:
            try:
                self._token_pulse_event.cancel()
            except Exception:
                pass
            self._token_pulse_event = None
        if self.token_widget:
            try:
                Animation.cancel_all(self.token_widget, 'size')
            except Exception:
                pass
            # ✅ Всегда возвращаем эталон.
            try:
                base = self._recalc_token_base_size()
                self.token_widget.size = base
            except Exception:
                pass
        self._token_pulse_active = False
        self._token_pulse_pending = 0
        self._token_pulses_played = 0

    def _reset_reward_counters(self):
        self._reward_credited = 0
        self._reward_target = 0

    # ==================== ВЫПЛАТА ПО 1 МОНЕТЕ ====================

    def _payout_wins(self):
        if not self.current_bets:
            _wheel_log("_payout_wins", reason="no bets")
            return

        winning_number = self._winning_number
        if winning_number is None:
            _wheel_log("_payout_wins", reason="no winning number")
            return

        total_payout = 0
        winning_groups = []

        for group_key, count in self.current_bets.items():
            payout = self._calculate_group_payout(group_key, count, winning_number)
            if payout > 0:
                total_payout += payout
                winning_groups.append((group_key, count, payout))

        _wheel_log("_payout_wins",
                   winning_number=winning_number,
                   bets=dict(self.current_bets),
                   winning_groups=winning_groups,
                   total_payout=total_payout)

        if total_payout <= 0:
            return

        self._start_payout(total_payout)

    def _start_payout(self, total_payout):
        self._cancel_payout()
        total_payout = int(total_payout)
        if total_payout <= 0:
            return
        self._payout_remaining = total_payout
        self._payout_queue = [1] * total_payout

        self._reward_credited = 0
        self._reward_target = total_payout

        # Новая серия наград — сброс лимитов пульсов и мерцаний.
        self._token_pulses_played = 0
        self._token_pulse_pending = 0
        self._reset_flash_counter()

        _wheel_log("_start_payout",
                   total=total_payout,
                   step_seconds=self.PAYOUT_STEP_SECONDS)
        self._payout_step()
        if self._payout_remaining > 0:
            self._payout_event = Clock.schedule_interval(
                self._payout_step_interval, self.PAYOUT_STEP_SECONDS
            )

    def _payout_step_interval(self, dt):
        if self._payout_remaining <= 0:
            self._cancel_payout()
            return False
        self._payout_step()
        return self._payout_remaining > 0

    def _payout_step(self):
        if self._payout_remaining <= 0:
            self._cancel_payout()
            return

        try:
            self.show_reward(amount=1)
        except Exception as e:
            print(f"⚠️ [RouletteScreen] show_reward(1) error: {e}")
        self._payout_remaining -= 1
        _wheel_log("_payout_step", remaining=self._payout_remaining)
        if self._payout_remaining <= 0:
            self._cancel_payout()

    def _cancel_payout(self):
        if self._payout_event is not None:
            try:
                self._payout_event.cancel()
            except Exception:
                pass
            self._payout_event = None
        self._payout_remaining = 0
        self._payout_queue = []

    # ==================== ВЫПЛАТЫ ====================
    #
    # Множители возврата (от суммы ставки):
    #   число / ZERO / DOUBLE ZERO ........ ×36
    #   RED / BLACK / EVEN / ODD / half ... ×2
    #   дюжина / колонка .................. ×3
    #
    # Стоимость клика: 1 фишка для ВСЕХ ставок.
    # => 1 клик на RED  → ставка 1 → при выигрыше возврат 1×2 = 2 фишки
    # => 1 клик на 1st12 → ставка 1 → при выигрыше возврат 1×3 = 3 фишки
    #
    def _calculate_group_payout(self, group_key, count, winning_number):
        try:
            label, gtype, column = group_key
        except Exception:
            return 0

        wn_str = str(winning_number)

        win = False
        multiplier = 0

        if gtype == 'zero':
            if label == 'ZERO' and wn_str == '0':
                win = True
                multiplier = 36
            elif label == 'DOUBLE ZERO' and wn_str == '00':
                win = True
                multiplier = 36

        else:
            try:
                num = int(winning_number)
            except Exception:
                return 0

            if gtype == 'number':
                try:
                    target = int(label)
                except Exception:
                    target = -1
                if target == num:
                    win = True
                    multiplier = 36

            elif gtype == 'color':
                red_numbers = {
                    1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36
                }
                if num != 0:
                    is_red = num in red_numbers
                    if (label == 'RED' and is_red) or (label == 'BLACK' and not is_red):
                        win = True
                        multiplier = 2

            elif gtype == 'parity':
                if num != 0:
                    is_even = (num % 2 == 0)
                    if (label == 'EVEN' and is_even) or (label == 'ODD' and not is_even):
                        win = True
                        multiplier = 2

            elif gtype == 'half':
                if num != 0:
                    if (label == '1-18' and 1 <= num <= 18) or \
                       (label == '19-36' and 19 <= num <= 36):
                        win = True
                        multiplier = 2

            elif gtype == 'dozen':
                if num != 0:
                    if label == '1st 12' and 1 <= num <= 12:
                        win = True
                        multiplier = 3
                    elif label == '2nd 12' and 13 <= num <= 24:
                        win = True
                        multiplier = 3
                    elif label == '3rd 12' and 25 <= num <= 36:
                        win = True
                        multiplier = 3

            elif gtype == 'column':
                if num != 0 and column is not None:
                    mapping = {1: 1, 2: 2, 0: 3}
                    if mapping.get(num % 3) == column:
                        win = True
                        multiplier = 3

        if not win:
            return 0

        cost = self._group_cost_for_bet(group_key)
        bet_amount = int(count) * int(cost)
        return bet_amount * int(multiplier)

    def _group_cost_for_bet(self, group_key):
        """Стоимость одного клика на группу.

        ✅ Приведено к 1 фишке для ВСЕХ ставок (внешних и внутренних).
        Множители выигрыша считаются отдельно в _calculate_group_payout.
        """
        return 1

    # ==================== ПУЛЬСАЦИЯ КНОПКИ С ШАРОМ ====================

    def _start_spin_button_pulse(self):
        if not self.spin_button:
            return
        self._stop_spin_button_pulse()
        btn = self.spin_button
        base_size = btn.size[:]
        base_pos  = btn.pos[:]
        base_cx   = base_pos[0] + base_size[0] / 2
        base_cy   = base_pos[1] + base_size[1] / 2

        scale = self.SPIN_PULSE_SCALE
        duration = self.SPIN_PULSE_DURATION
        repeats = self.SPIN_PULSE_REPEATS

        big_w = base_size[0] * scale
        big_h = base_size[1] * scale
        big_pos = (base_cx - big_w / 2, base_cy - big_h / 2)

        btn._pulse_base_size = base_size
        btn._pulse_base_pos  = base_pos

        anim_big_size = Animation(size=(big_w, big_h), duration=duration, t='in_out_sine')
        anim_big_pos  = Animation(pos=big_pos,          duration=duration, t='in_out_sine')
        anim_small_size = Animation(size=base_size, duration=duration, t='in_out_sine')
        anim_small_pos  = Animation(pos=base_pos,   duration=duration, t='in_out_sine')

        pulse = (
            (anim_big_size & anim_big_pos)
            + (anim_small_size & anim_small_pos)
        )
        pulse.repeat = repeats
        self.spin_pulse_anim = pulse
        pulse.start(btn)

    def _stop_spin_button_pulse(self, reset_size=True):
        if self.spin_pulse_anim is not None:
            try:
                self.spin_pulse_anim.cancel(self.spin_button)
            except Exception:
                pass
            self.spin_pulse_anim = None
        if reset_size and self.spin_button:
            base_size = getattr(self.spin_button, '_pulse_base_size', None)
            base_pos  = getattr(self.spin_button, '_pulse_base_pos', None)
            if base_size and base_pos:
                try:
                    self.spin_button.size = base_size
                    self.spin_button.pos  = base_pos
                except Exception:
                    pass

    # ==================== ПУЛЬСАЦИЯ CHIPS ====================

    def _chips_pulse_allowed(self):
        if self.bets_modal is not None:
            return False
        if getattr(self, 'result_popup', None) is not None:
            return False
        if not self.result_popup_closed:
            return False
        return True

    def _start_chips_pulse(self):
        btn = self.bets_button
        if not btn:
            return
        if not self._chips_pulse_allowed():
            _btn_log("chips_pulse.skip", reason="modal_or_popup_open")
            return

        self._stop_chips_pulse()
        Animation.cancel_all(btn, 'size', 'pos')

        base_size = btn.size[:]
        base_pos  = btn.pos[:]
        base_cx   = base_pos[0] + base_size[0] / 2
        base_cy   = base_pos[1] + base_size[1] / 2

        scale = self.CHIPS_PULSE_SCALE
        duration = self.CHIPS_PULSE_DURATION
        repeats = self.CHIPS_PULSE_REPEATS

        big_w = base_size[0] * scale
        big_h = base_size[1] * scale
        big_pos = (base_cx - big_w / 2, base_cy - big_h / 2)

        btn._chips_pulse_base_size = base_size
        btn._chips_pulse_base_pos  = base_pos

        anim_big_size = Animation(size=(big_w, big_h), duration=duration, t='in_out_sine')
        anim_big_pos  = Animation(pos=big_pos,          duration=duration, t='in_out_sine')
        anim_small_size = Animation(size=base_size, duration=duration, t='in_out_sine')
        anim_small_pos  = Animation(pos=base_pos,   duration=duration, t='in_out_sine')

        one_pulse = (anim_big_size & anim_big_pos) + (anim_small_size & anim_small_pos)

        pulse = None
        for _ in range(repeats):
            if pulse is None:
                pulse = one_pulse
            else:
                a_bs = Animation(size=(big_w, big_h), duration=duration, t='in_out_sine')
                a_bp = Animation(pos=big_pos,          duration=duration, t='in_out_sine')
                a_ss = Animation(size=base_size, duration=duration, t='in_out_sine')
                a_sp = Animation(pos=base_pos,   duration=duration, t='in_out_sine')
                pulse = pulse + ((a_bs & a_bp) + (a_ss & a_sp))

        def _on_complete(*_args):
            try:
                btn.size = base_size
                btn.pos  = base_pos
            except Exception:
                pass
            self._align_bets_button_with_back()
            self.chips_pulse_anim = None
            _btn_log("chips_pulse.done")

        pulse.bind(on_complete=_on_complete)
        self.chips_pulse_anim = pulse
        pulse.start(btn)

        _btn_log("chips_pulse.start",
                 base_size=f"{base_size}",
                 big_size=f"({big_w:.1f} x {big_h:.1f})",
                 repeats=repeats,
                 duration=duration)

    def _stop_chips_pulse(self, reset_size=True):
        if self.chips_pulse_anim is not None:
            try:
                self.chips_pulse_anim.cancel(self.bets_button)
            except Exception:
                pass
            self.chips_pulse_anim = None
        if self.bets_button:
            try:
                Animation.cancel_all(self.bets_button, 'size', 'pos')
            except Exception:
                pass
        if reset_size and self.bets_button:
            base_size = getattr(self.bets_button, '_chips_pulse_base_size', None)
            base_pos  = getattr(self.bets_button, '_chips_pulse_base_pos', None)
            if base_size and base_pos:
                try:
                    self.bets_button.size = base_size
                    self.bets_button.pos  = base_pos
                except Exception:
                    pass
            self._align_bets_button_with_back()

    # ==================== КНОПКА CHIPS ====================

    def _update_bets_button_state(self):
        btn = self.bets_button
        if not btn:
            return
        btn.disabled = False
        btn.opacity = self.BETS_BTN_ENABLED_OPACITY

    # ==================== ПРИВЯЗКА CHIPS К BACK ====================

    def _bind_back_button_pos(self):
        back = getattr(self, 'back_button', None)
        if back is None or self._back_pos_bound:
            return
        try:
            back.bind(pos=self._on_back_button_moved,
                      size=self._on_back_button_moved)
            self._back_pos_bound = True
            _btn_log("bind_back_button_pos", status="OK")
        except Exception as e:
            print(f"⚠️ [RouletteScreen] bind back_button error: {e}")

    def _unbind_back_button_pos(self):
        back = getattr(self, 'back_button', None)
        if back is None or not self._back_pos_bound:
            return
        try:
            back.unbind(pos=self._on_back_button_moved,
                        size=self._on_back_button_moved)
        except Exception:
            pass
        self._back_pos_bound = False

    def _on_back_button_moved(self, instance, value):
        self._align_bets_button_with_back()

    def _align_bets_button_with_back(self, *args):
        if not self.bets_button:
            return
        if self.chips_pulse_anim is not None:
            return
        back = getattr(self, 'back_button', None)
        if back is None:
            self.bets_button.y = self.layout.height * 0.05
            return
        self.bets_button.y = back.y
        _btn_log("align_chips_with_back",
                 back_y=f"{back.y:.1f}",
                 chips_y=f"{self.bets_button.y:.1f}")

    # ==================== ТАЙМЕР СТАВОК ====================

    def start_bets_timer(self):
        self.stop_bets_timer()
        self.bets_timer_seconds_left = self.BETS_TIMER_SECONDS
        self._notify_bets_modal_timer()
        self.bets_timer_event = Clock.schedule_interval(self._tick_bets_timer, 1.0)
        _wheel_log("start_bets_timer", seconds=self.bets_timer_seconds_left)

    def _tick_bets_timer(self, dt):
        if self.bets_timer_seconds_left is None:
            return False
        self.bets_timer_seconds_left -= 1
        if self.bets_timer_seconds_left < 0:
            self.bets_timer_seconds_left = 0
        self._notify_bets_modal_timer()
        if self.bets_timer_seconds_left <= 0:
            self.stop_bets_timer()
            self._on_bets_timer_expired()
            return False
        return True

    def stop_bets_timer(self):
        if self.bets_timer_event:
            self.bets_timer_event.cancel()
            self.bets_timer_event = None
        self.bets_timer_seconds_left = None

    def _notify_bets_modal_timer(self):
        modal = self.bets_modal
        if modal is None or self.bets_timer_seconds_left is None:
            return
        try:
            modal.on_bets_timer_tick(self.bets_timer_seconds_left)
        except Exception as e:
            print(f"⚠️ [RouletteScreen] on_bets_timer_tick error: {e}")

    def _on_bets_timer_expired(self):
        if self.bets_placed:
            return
        self.bets_placed = True
        if self.bets_modal is not None:
            try:
                current = self.bets_modal.get_current_bets()
                self.current_bets = dict(current)
                if current:
                    self.last_bets = dict(current)
                print(f"💾 [RouletteScreen] фиксация по таймеру, "
                      f"last_bets={self.last_bets}")
            except Exception as e:
                print(f"⚠️ [RouletteScreen] get_current_bets error: {e}")
            try:
                self.bets_modal.lock()
            except Exception as e:
                print(f"⚠️ [RouletteScreen] bets_modal.lock error: {e}")

    # ==================== ЖЕТОН И КНОПКА РЕКЛАМЫ ====================

    def _stop_ad_pulse(self):
        if not self.ad_button:
            return
        if self._ad_pulse_anim is not None:
            try:
                self._ad_pulse_anim.cancel(self.ad_button)
            except Exception:
                pass
            self._ad_pulse_anim = None
        if self._ad_base_size is not None:
            self.ad_button.size = self._ad_base_size
            self._ad_base_size = None

    def _pulse_ad_button(self, scale_up=1.3, pulses=2, duration_up=0.18, duration_down=0.2):
        """Пульсирует кнопку рекламы указанное число раз (по умолчанию 2 раза до 1.3x)."""
        if not self.ad_button or not self.ad_button.parent:
            return
        if self.ad_button.disabled or self.ad_button.opacity <= 0.05:
            return

        self._stop_ad_pulse()
        base_w, base_h = self.ad_button.size
        if base_w <= 0 or base_h <= 0:
            return

        self._ad_base_size = (base_w, base_h)
        big_size = (base_w * scale_up, base_h * scale_up)

        single_cycle = (
            Animation(size=big_size, duration=duration_up, t='out_quad') +
            Animation(size=(base_w, base_h), duration=duration_down, t='in_quad')
        )
        anim = single_cycle
        for _ in range(max(1, pulses) - 1):
            anim = anim + (
                Animation(size=big_size, duration=duration_up, t='out_quad') +
                Animation(size=(base_w, base_h), duration=duration_down, t='in_quad')
            )

        def _restore_size(*args):
            if self.ad_button is not None and self._ad_base_size is not None:
                self.ad_button.size = self._ad_base_size
            self._ad_pulse_anim = None
            self._ad_base_size = None

        anim.bind(on_complete=_restore_size)
        self._ad_pulse_anim = anim
        anim.start(self.ad_button)

    def _sync_ad_button_state(self):
        """Синхронизирует AdButton: при вращении колеса/активном раунде — блеклая и неактивна,
        в остальных случаях — через app.sync_ad_button(self)."""
        btn = self.ad_button
        if not btn:
            return
        if self._round_active or self.is_spinning:
            self._stop_ad_pulse()
            btn.disabled = True
            btn.opacity = 0.35
            return
        app = App.get_running_app()
        if app and hasattr(app, 'sync_ad_button'):
            app.sync_ad_button(self)
        else:
            btn.disabled = False
            btn.opacity = 1.0

    def _create_token_widget(self):
        if not (self.token_widget and self.token_widget.parent):
            self.token_widget = TokenWidget(
                size_hint=(None, None),
                pos_hint={},
            )
            self.token_widget.set_value(self.tokens.get_balance())
            self.token_widget.set_state(self.tokens.get_balance() > 0)
            self.layout.add_widget(self.token_widget)

            self.tokens.bind(on_balance_changed=self._on_balance_changed)

            # ✅ Подписка на геометрию layout'а — позиция жетона пересчитывается
            #    при любом изменении size/pos самого layout'а (включая resume,
            #    когда Window.on_resize уже отгремел, а layout догоняет позже).
            self._bind_layout_geometry()

            self._position_token_widget()
            Clock.schedule_once(lambda dt: self._position_token_widget(), 0.1)
            Clock.schedule_once(lambda dt: self._position_token_widget(), 0.5)
            Clock.schedule_once(lambda dt: self._position_token_widget(), 1.0)

            Window.bind(on_resize=self._on_window_resize)

        if not (self.ad_button and self.ad_button.parent):
            self.ad_button = AdButton(on_ad_click=self.on_ad_button_click)
            self.ad_button.attach_to_token_widget(self.token_widget)
            self.layout.add_widget(self.ad_button)
        elif self.token_widget:
            self.ad_button.sync_to_token_widget(self.token_widget)

        self._sync_ad_button_state()

    def on_ad_button_click(self, instance):
        """Запускает rewarded-рекламу при нажатии вне вращения колеса."""
        if self._round_active or self.is_spinning or not self.result_popup_closed:
            Logger.info("[ROULETTE] AdButton нажата во время вращения — игнорируем")
            return

        app = App.get_running_app()
        if app is None or not hasattr(app, 'show_rewarded_ad'):
            Logger.warning("[ROULETTE] show_rewarded_ad недоступен")
            return

        def _on_reward(*args, **kwargs):
            try:
                self.tokens.add(10, reason="rewarded_ad")
                Logger.info(f"[ROULETTE] Начислен 1 жетон за рекламу, баланс={self.tokens.get_balance()}")
            except Exception as e:
                Logger.warning(f"[ROULETTE] Ошибка начисления жетона за рекламу: {e}")

        def _on_closed(*args, **kwargs):
            Clock.schedule_once(lambda dt: self._sync_ad_button_state(), 0.05)

        app.show_rewarded_ad(
            screen_name=self.name,
            on_reward=_on_reward,
            on_closed=_on_closed,
            screen_orientation=getattr(instance, 'screen_orientation', 'landscape'),
            ad_rotation=getattr(instance, 'ad_rotation', 0.0),
        )

    def _bind_layout_geometry(self):
        if self._layout_geom_bound:
            return
        layout = self.layout
        if layout is None:
            return
        try:
            layout.bind(size=self._on_layout_geometry_changed,
                        pos=self._on_layout_geometry_changed)
            self._layout_geom_bound = True
        except Exception as e:
            print(f"⚠️ [RouletteScreen] bind layout geometry error: {e}")

    def _unbind_layout_geometry(self):
        if not self._layout_geom_bound:
            return
        layout = self.layout
        if layout is None:
            self._layout_geom_bound = False
            return
        try:
            layout.unbind(size=self._on_layout_geometry_changed,
                          pos=self._on_layout_geometry_changed)
        except Exception:
            pass
        self._layout_geom_bound = False

    def _on_layout_geometry_changed(self, *args):
        # При пульсации не трогаем size, но позицию можно обновлять —
        # она считается от layout.x/y, которые только что изменились.
        self._position_token_widget()

    def _position_token_widget(self, *args):
        if not self.token_widget:
            return

        geom = self._get_layout_geometry()
        if geom is None:
            # ✅ layout ещё не получил валидные размеры (например, сразу после
            #    resume Android-приложения). Откладываем — иначе посчитаем
            #    позицию от промежуточной геометрии, и жетон «уедет».
            Clock.schedule_once(lambda dt: self._position_token_widget(), 0.15)
            return

        layout_w, layout_h, layout_x, layout_y = geom

        # ✅ Если идёт пульсация, не трогаем size — только позицию.
        if self._token_pulse_active:
            cx = layout_x + layout_w * self.TOKEN_CENTER_X_COEFF
            cy = layout_y + layout_h * self.TOKEN_CENTER_Y_COEFF
            self.token_widget.pos = (cx - self.token_widget.width / 2,
                                     cy - self.token_widget.height / 2)
            if self.ad_button:
                self.ad_button.sync_to_token_widget(self.token_widget)
            return

        self.token_widget.size_hint = (None, None)
        self.token_widget.pos_hint = {}

        size = min(layout_w, layout_h) * self.TOKEN_SIZE_COEFF
        self.token_widget.size = (size, size)

        cx = layout_x + layout_w * self.TOKEN_CENTER_X_COEFF
        cy = layout_y + layout_h * self.TOKEN_CENTER_Y_COEFF
        self.token_widget.pos = (cx - size / 2, cy - size / 2)
        if self.ad_button:
            self.ad_button.sync_to_token_widget(self.token_widget)

    def _on_window_resize(self, *args):
        # ✅ После resume Android присылает размеры порциями — layout
        #    «догоняет» Window с задержкой. Поэтому позиционируем несколько
        #    раз с нарастающей задержкой, а не один.
        if self._token_pulse_active:
            return
        for delay in (0.0, 0.05, 0.15, 0.4):
            Clock.schedule_once(lambda dt: self._position_token_widget(), delay)

    def _on_balance_changed(self, instance, new_balance):
        if not self.token_widget:
            return
        if self._token_pulse_active:
            # ✅ Во время пульса не дергаем set_value/_update_layout —
            #    иначе size сбросится. Меняем только текст.
            try:
                if self.token_widget.value_label:
                    self.token_widget.value_label.text = str(int(new_balance))
            except Exception:
                self.token_widget.set_value(int(new_balance))
        else:
            self.token_widget.set_value(int(new_balance))
            self.token_widget.set_state(int(new_balance) > 0)

    def _remove_token_widget(self):
        self._stop_ad_pulse()
        self._cancel_token_pulses()
        self._unbind_layout_geometry()
        try:
            self.tokens.unbind(on_balance_changed=self._on_balance_changed)
        except Exception:
            pass
        try:
            Window.unbind(on_resize=self._on_window_resize)
        except Exception:
            pass
        if self.ad_button and self.ad_button.parent:
            self.layout.remove_widget(self.ad_button)
        self.ad_button = None
        if self.token_widget and self.token_widget.parent:
            self.layout.remove_widget(self.token_widget)
        self.token_widget = None

    # ==================== МЕРЦАНИЕ ВИДЖЕТА ====================

    def _request_flash_token_widget(self):
        if not self.token_widget:
            return
        now = Clock.get_boottime()
        if (now - self._flash_last_time) < self.FLASH_MIN_GAP:
            return
        if self._flash_count >= self.MAX_FLASHES:
            return
        self._flash_count += 1
        self._flash_last_time = now
        self._do_flash_token_widget()

    def _reset_flash_counter(self):
        self._flash_count = 0
        self._flash_last_time = 0.0
        self._flash_active = False

    def _do_flash_token_widget(self):
        if not self.token_widget:
            return
        label = self.token_widget.value_label
        if not label:
            return
        yellow = (1, 0.9, 0.2, 1)
        red = (1, 0, 0, 1)
        original_font_size = label.font_size
        label.font_size = original_font_size * 1.15

        schedule = [
            (0.00, red), (0.25, yellow), (0.50, red),
            (0.75, yellow), (1.00, red), (1.25, yellow),
        ]

        def make_apply(color, is_last=False):
            def _apply(dt):
                if not (self.token_widget and self.token_widget.value_label):
                    return
                self.token_widget.value_label.color = color
                if is_last:
                    self.token_widget._update_layout()
            return _apply

        for delay, color in schedule:
            is_last = (delay == schedule[-1][0])
            Clock.schedule_once(make_apply(color, is_last), delay)

    def _flash_token_widget(self):
        self._request_flash_token_widget()

    # ==================== SIZE / DENSITY ====================

    def on_size(self, *args):
        Clock.schedule_once(lambda dt: self._force_update_wheel_size(), 0.1)
        Clock.schedule_once(lambda dt: self._align_bets_button_with_back(), 0.1)

    def get_device_density(self):
        if platform == 'android':
            try:
                from jnius import autoclass
                DisplayMetrics = autoclass('android.util.DisplayMetrics')
                metrics = DisplayMetrics()
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity
                display = activity.getWindowManager().getDefaultDisplay()
                display.getRealMetrics(metrics)
                return metrics.density
            except Exception:
                return 1.0
        return 1.0

    def _get_real_screen_size(self):
        if platform == 'android':
            self.screen_density = self.get_device_density()
        return Window.width, Window.height

    def _force_update_wheel_size(self):
        if self.wheel_container:
            screen_width, screen_height = self._get_real_screen_size()
            if platform == 'android':
                container_size = min(screen_width, screen_height) * 0.95
            else:
                container_size = min(screen_width, screen_height) * 0.85
            container_x = (screen_width - container_size) / 2
            container_y = (screen_height - container_size) / 2
            self.wheel_container.size = (container_size, container_size)
            self.wheel_container.pos = (container_x, container_y)
            if self.wheel:
                self.wheel.canvas.ask_update()

    def get_screen_size(self):
        return self._get_real_screen_size()

    # ==================== WAKE UP (после resume Android) ====================

    def _force_sdl_surface_recreate(self, *args):
        """
        После смены systemUiVisibility (immersive restore) SDL держит старый
        buffer size, а SurfaceView ждёт новый → BLASTBufferQueue rejecting
        buffer → чёрный экран до первого тача.

        Лечится форс-ресайзом Window на 1px: SDL получает
        SDL_WINDOWEVENT_RESIZED, пересоздаёт ANativeWindow buffer с новыми
        размерами — и BLASTBufferQueue снова принимает кадры.
        """
        w, h = Window.size
        try:
            wi, hi = int(w), int(h)
        except Exception:
            return
        print(f"🖥️ [IMMERSIVE] force SDL surface recreate: "
              f"{wi}x{hi} → {wi-1}x{hi-1} → {wi}x{hi}")

        def _shrink(dt):
            try:
                Window.size = (wi - 1, hi - 1)
            except Exception as e:
                print(f"⚠️ [IMMERSIVE] Window.size shrink error: {e}")

        def _restore(dt):
            try:
                Window.size = (wi, hi)
            except Exception as e:
                print(f"⚠️ [IMMERSIVE] Window.size restore error: {e}")

        Clock.schedule_once(_shrink, 0.0)
        Clock.schedule_once(_restore, 0.05)

    def _wake_up_renderer(self, *args):
        """
        Будит GL-контекст после resume на Android, НЕ меняя игровое состояние.
        """
        print("🔔 [RouletteScreen] _wake_up_renderer вызван")

        def _ask(dt):
            try:
                Window.canvas.ask_update()
                if self.layout:
                    self.layout.canvas.ask_update()
                    for child in self.layout.children:
                        try:
                            child.canvas.ask_update()
                        except Exception:
                            pass
            except Exception:
                pass

        for delay in (0.0, 0.05, 0.15, 0.35, 0.6):
            Clock.schedule_once(_ask, delay)

        def _nudge_opacity(dt):
            if not self.adaptive_bg:
                return
            try:
                self.adaptive_bg.opacity = 0.999
                Clock.schedule_once(
                    lambda d: setattr(self.adaptive_bg, 'opacity', 1.0),
                    0.02
                )
            except Exception:
                pass
        Clock.schedule_once(_nudge_opacity, 0.1)

        if self.wheel:
            try:
                self.wheel.canvas.ask_update()
            except Exception:
                pass
        if self.wheel_container:
            try:
                self.wheel_container.canvas.ask_update()
            except Exception:
                pass
        if self.token_widget:
            try:
                self.token_widget.canvas.ask_update()
            except Exception:
                pass
        if self.ad_button:
            try:
                self.ad_button.canvas.ask_update()
            except Exception:
                pass

    # ==================== ON ENTER ====================
    def on_enter(self):
        self.result_popup_closed = True
        self._round_active = False
        self.set_switch_button_state(True)
        self.set_spin_button_state(True)

        if not self.adaptive_bg:
            self.adaptive_bg = AdaptiveBackground(
                source='assets/backgrounds/roulette_bg.jpg'
            )
            self.layout.add_widget(self.adaptive_bg, index=0)

        if hasattr(self, 'bg_image') and self.bg_image:
            if self.bg_image in self.layout.children:
                self.layout.remove_widget(self.bg_image)
            self.bg_image = None

        super().on_enter()
        self._bind_back_button_pos()
        self.show_wheel_view()
        self._create_token_widget()

        # ✅ RELAYOUT: первый расчёт после входа.
        self._layout_ready = True
        w, h = Window.size
        self.relayout(w, h)

        # ✅ FADE: AdaptiveBackground + колесо (RotatingImage) + SpinButton +
        # BetsButton + TokenWidget. 0.3 с покрывает загрузку текстуры колеса
        # и `_force_update_wheel_size` (отложен на 0.1 с внутри show_wheel_view).
        self.notify_ready(delay=0.3)

    # ==================== ✅ RELAYOUT ====================

    def relayout(self, w, h):
        """Пересчёт позиций Roulette под актуальный Window.size.

        НЕ создаёт виджеты — только двигает/масштабирует существующие.
        Вызывается базой при: on_enter, стабильном resize, on_wake.
        """
        # Колесо
        self._force_update_wheel_size()

        # Жетон и кнопка рекламы
        self._position_token_widget()
        if self.ad_button and self.token_widget:
            self._stop_ad_pulse()
            self.ad_button.sync_to_token_widget(self.token_widget)
            self.ad_button.canvas.ask_update()
        self._sync_ad_button_state()

        # Кнопка CHIPS подстраивается под BACK-кнопку
        self._align_bets_button_with_back()

        # Back button (BasicGameScreen сам двигает через _update_button_position
        # при resize, но при wake это нужно принудительно)
        if getattr(self, 'back_button', None):
            self._update_button_position()

        # AdaptiveBackground — size_hint, но его _update_display тоже от Window
        if self.adaptive_bg and hasattr(self.adaptive_bg, '_update_display'):
            try:
                self.adaptive_bg._update_display()
            except Exception:
                pass

        # Spin button — размер зависит от min(screen_w, screen_h)
        if self.spin_button:
            screen_width, screen_height = self._get_real_screen_size()
            if platform == 'android':
                button_size = min(screen_width, screen_height) * 0.15
            else:
                button_size = min(screen_width, screen_height) * 0.12
            self.spin_button.size = (button_size, button_size)

        # Bets button — размер от ширины экрана
        if self.bets_button:
            real_width = self.get_screen_width()
            button_size = real_width * 0.1
            self.bets_button.size = (button_size, button_size)

        # Кнопка SWITCH — базовый метод
        if self.type_switch_button:
            self.update_switch_button_size()

    # ====================================================

    def show_wheel_view(self):
        screen_width, screen_height = self._get_real_screen_size()

        self.is_spinning = False
        self._round_active = False
        self.ball_launched = False
        self.wheel_only_mode = False

        self._stop_spin_button_pulse()
        self._stop_chips_pulse()
        self._cancel_payout()
        self._cancel_token_pulses()
        self._reset_flash_counter()
        self._reset_reward_counters()
        self.stop_bets_timer()

        if self.spin_timer:
            self.spin_timer.cancel()
            self.spin_timer = None
        if self.ball_timer:
            self.ball_timer.cancel()
            self.ball_timer = None

        self.clear_layout()

        data = self.roulette_data[self.roulette_type]
        self.create_switch_button(
            text=data['button_text'],
            icon_path=data['button_image'],
            callback=self.toggle_roulette_type
        )

        if platform == 'android':
            container_size = min(screen_width, screen_height) * 0.95
        else:
            container_size = min(screen_width, screen_height) * 0.85

        container_x = (screen_width - container_size) / 2
        container_y = (screen_height - container_size) / 2

        self.wheel_container = FloatLayout(
            size_hint=(None, None),
            size=(container_size, container_size),
            pos=(container_x, container_y)
        )

        wheel_source = ('assets/images/Roulette_wheel_00.png'
                        if self.roulette_type == 'american'
                        else 'assets/images/Roulette_wheel_0.png')

        self.wheel = RotatingImage(
            source=wheel_source,
            size_hint=(1.0, 1.0),
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
            allow_stretch=True,
            keep_ratio=True,
            mipmap=True,
        )

        self.wheel_container.add_widget(self.wheel)
        self.layout.add_widget(self.wheel_container)

        Clock.schedule_once(lambda dt: self._force_update_wheel_size(), 0.1)

        if platform == 'android':
            button_size = min(screen_width, screen_height) * 0.15
        else:
            button_size = min(screen_width, screen_height) * 0.12

        self.spin_button = ImageButton(
            source='assets/images/buttons/Roulette_ball.png',
            size_hint=(None, None),
            size=(button_size, button_size),
            pos_hint={'center_x': 0.5, 'y': 0.05},
            color=(1, 1, 1, 1)
        )
        self.spin_button.bind(on_press=self.launch_ball_only)
        self.layout.add_widget(self.spin_button)

        self.create_bets_button()
        self._update_bets_button_state()

        if self.token_widget:
            self._remove_token_widget()
        self._create_token_widget()

        Clock.schedule_once(lambda dt: self._align_bets_button_with_back(), 0.25)

    def set_switch_button_state(self, enabled):
        super().set_switch_button_state(enabled)

    def set_spin_button_state(self, enabled, hide=False):
        if self.spin_button:
            self.spin_button.disabled = not enabled
            if hide:
                self.spin_button.opacity = 0 if not enabled else 1
            else:
                self.spin_button.opacity = 1 if enabled else 0.5

    # ==================== КНОПКА СТАВОК ====================

    def create_bets_button(self):
        if self.bets_button:
            if self.bets_button.parent:
                self.bets_button.parent.remove_widget(self.bets_button)
            self.bets_button = None

        real_width = self.get_screen_width()
        button_size = real_width * 0.1

        self.bets_button = ImageButton(
            source='assets/images/buttons/Chips.png',
            size_hint=(None, None),
            size=(button_size, button_size),
            pos_hint={'right': 0.95},
            allow_stretch=True,
            mipmap=True,
            color=(1, 1, 1, 1)
        )
        self.bets_button.bind(on_press=self.show_bets_modal)
        self.layout.add_widget(self.bets_button)

        self._bind_back_button_pos()
        self._align_bets_button_with_back()
        Clock.schedule_once(lambda dt: self._align_bets_button_with_back(), 0.1)

    def show_bets_modal(self, instance):
        self.play_chamber_sound()
        self._stop_chips_pulse()

        locked = (not self.ball_launched)
        saved = dict(self.last_bets) if self.last_bets else {}
        winning_number = self._winning_number if locked else None

        _wheel_log("show_bets_modal",
                   locked=locked,
                   is_spinning=self.is_spinning,
                   ball_launched=self.ball_launched,
                   saved=saved,
                   bets_placed=self.bets_placed,
                   winning_number=winning_number,
                   roulette_type=self.roulette_type)

        self.bets_modal = BetsModal(
            self,
            bets_timer_seconds_left=self.bets_timer_seconds_left,
            saved_bets=saved,
            locked=locked,
            winning_number=winning_number,
            roulette_type=self.roulette_type,
        )
        self.bets_modal.open()

    def _close_bets_modal_if_open(self):
        modal = self.bets_modal
        if modal is None:
            return
        try:
            if getattr(modal, '_window', None) is not None:
                modal.dismiss()
        except Exception as e:
            print(f"⚠️ [RouletteScreen] _close_bets_modal_if_open error: {e}")
        finally:
            self.bets_modal = None
            self._stop_chips_pulse()

    def on_bets_confirmed(self, bets):
        print(f"✅ [RouletteScreen] on_bets_confirmed, bets={bets}")
        self.current_bets = dict(bets) if bets else {}
        if self.current_bets:
            self.last_bets = dict(self.current_bets)
            print(f"💾 [RouletteScreen] PLACE BETS: last_bets={self.last_bets}")
        self.bets_placed = True
        self.bets_modal = None
        self._stop_chips_pulse()

    # ==================== ЗВУКИ ====================

    def play_wheel_spin_sound(self):
        if self.sound_manager.is_muted():
            return
        try:
            if not self.wheel_spin_sound:
                self.wheel_spin_sound = SoundLoader.load('assets/sounds/Roulette/roulette_drum_revolution.ogg')
            if self.wheel_spin_sound:
                if self.wheel_spin_sound.state == 'play':
                    self.wheel_spin_sound.stop()
                self.wheel_spin_sound.loop = False
                self.wheel_spin_sound.play()
        except Exception:
            pass

    def play_ball_roll_sound(self):
        if self.sound_manager.is_muted():
            return 15.0
        try:
            if not self.ball_roll_sound:
                self.ball_roll_sound = SoundLoader.load('assets/sounds/Roulette/ball_throw_american.ogg')
            if self.ball_roll_sound:
                if self.ball_roll_sound.state == 'play':
                    self.ball_roll_sound.stop()
                self.ball_roll_sound.loop = False
                self.ball_roll_sound.play()
                sound_length = self.ball_roll_sound.length
                return sound_length if sound_length else 15.0
        except Exception:
            return 15.0

    def play_chamber_sound(self):
        if self.sound_manager.is_muted():
            return
        try:
            if not self.chamber_sound:
                self.chamber_sound = SoundLoader.load('assets/sounds/Roulette/chamber_out.ogg')
            if self.chamber_sound:
                if self.chamber_sound.state == 'play':
                    self.chamber_sound.stop()
                self.chamber_sound.play()
        except Exception:
            pass

    # ==================== ЛОГИКА СПИНА ====================

    def toggle_roulette_type(self, instance=None):
        if self.is_spinning or not self.result_popup_closed:
            return
        self.roulette_type = 'american' if self.roulette_type == 'european' else 'european'
        data = self.roulette_data[self.roulette_type]
        if hasattr(self, 'type_switch_button') and self.type_switch_button:
            self.type_switch_button.icon.source = data['button_image']
            self.type_switch_button.label.text = data['button_text']
        print(f"🎰 [RouletteScreen] roulette_type → {self.roulette_type}")
        self.show_wheel_view()

    def start_wheel_only(self, instance=None):
        if self.is_spinning or not self.wheel or not self.result_popup_closed:
            return
        self.vibrate_medium()
        self.set_switch_button_state(False)
        self.result_popup_closed = False
        self.wheel_only_mode = True
        self.ball_launched = False
        self.spin_wheel(skip_pulse=False)

    def launch_ball_only(self, instance=None):
        if not self.is_spinning or self.ball_launched:
            return
        self.vibrate_medium()
        self._stop_spin_button_pulse()
        self.set_spin_button_state(False, hide=False)
        sound_duration = self.play_ball_roll_sound()
        self.ball_launched = True
        if self.spin_timer:
            self.spin_timer.cancel()
            self.spin_timer = None
        result_delay = sound_duration + 0.5
        self.ball_timer = Clock.schedule_once(self._show_result_popup, result_delay)

    def start_full_roulette(self, instance=None):
        if self.is_spinning or not self.wheel or not self.result_popup_closed:
            return
        self.vibrate_medium()
        self.set_switch_button_state(False)
        self.set_spin_button_state(False)
        self.result_popup_closed = False
        self.wheel_only_mode = False
        self.ball_launched = True

        # ✅ Вращение — без авто-запуска шара.
        self.spin_wheel(skip_pulse=True, suppress_auto_ball=True)

        # ✅ Звук шара — ПОСЛЕ spin_wheel, чтобы его не убил stop_all_sounds().
        sound_duration = self.play_ball_roll_sound()

        if self.ball_timer:
            self.ball_timer.cancel()
        self.ball_timer = Clock.schedule_once(
            self._show_result_popup, sound_duration + 0.5
        )

    def spin_wheel(self, instance=None, skip_pulse=False,
                   ball_sound_duration=None, suppress_auto_ball=False):
        if self.is_spinning or not self.wheel:
            return

        _wheel_log("spin_wheel.start",
                   last_bets_before=dict(self.last_bets),
                   roulette_type=self.roulette_type)

        self.stop_all_sounds()
        self.play_wheel_spin_sound()
        self.is_spinning = True
        self._round_active = True
        self._sync_ad_button_state()

        self.bets_placed = False
        self.last_bets = {}
        self.current_bets = {}
        self._winning_number = None
        self._result_popup_center_hint = None
        self._cancel_payout()
        self._cancel_token_pulses()
        self._reset_flash_counter()
        self._reset_reward_counters()

        self.start_bets_timer()

        if not skip_pulse:
            self._start_spin_button_pulse()

        current_angle = self.wheel.angle % 360
        self.wheel.angle = current_angle
        full_rotations = random.randint(8, 12)
        additional_angle = random.randint(0, 360)
        target_angle = current_angle + 360 * full_rotations + additional_angle
        anim = Animation(angle=target_angle, duration=16.0, t='out_quad')
        anim.bind(on_complete=self._on_wheel_spin_complete)
        anim.start(self.wheel)
        self.current_animation = anim
        self.spin_timer = Clock.schedule_once(self._force_stop_wheel, 18.0)

        if ball_sound_duration is not None:
            result_delay = ball_sound_duration + 0.5
            if self.ball_timer:
                self.ball_timer.cancel()
            self.ball_timer = Clock.schedule_once(self._show_result_popup, result_delay)
        elif not self.wheel_only_mode and not suppress_auto_ball:
            Clock.schedule_once(lambda dt: self.launch_ball_only(), 2.0)

    def _on_wheel_spin_complete(self, animation, widget):
        if self.spin_timer:
            self.spin_timer.cancel()
            self.spin_timer = None
        if self.wheel_only_mode and not self.ball_launched:
            self._enable_buttons_after_wheel_only()

    def _force_stop_wheel(self, dt):
        if self.is_spinning:
            if hasattr(self, 'current_animation') and self.current_animation:
                self.current_animation.stop(self.wheel)
            if self.wheel_only_mode and not self.ball_launched:
                self._enable_buttons_after_wheel_only()

    def _enable_buttons_after_wheel_only(self):
        self._stop_spin_button_pulse()
        self.is_spinning = False
        self._round_active = False
        self.result_popup_closed = True
        self.set_switch_button_state(True)
        self.set_spin_button_state(True)
        self.stop_bets_timer()
        self._sync_ad_button_state()

    def _show_result_popup(self, dt):
        self._stop_spin_button_pulse()
        self._stop_chips_pulse()

        self.bets_placed = False
        self._close_bets_modal_if_open()

        if self.ball_roll_sound:
            self.ball_roll_sound.stop()
        if self.wheel_spin_sound:
            self.wheel_spin_sound.stop()
            self.wheel_spin_sound.loop = False

        if hasattr(self, 'current_animation') and self.current_animation:
            self.current_animation.stop(self.wheel)

        self.is_spinning = False
        self.ball_launched = False
        self.stop_bets_timer()

        winning_number = self.get_random_number()
        self._winning_number = winning_number

        _wheel_log("_show_result_popup",
                   winning_number=winning_number,
                   bets=dict(self.current_bets),
                   last_bets=dict(self.last_bets))

        if not self.current_bets:
            try:
                current_balance = int(self.tokens.get_balance())
                if current_balance > 0:
                    self.tokens.spend(1, reason="roulette_no_bets")
                    print(f"💸 [RouletteScreen] Нет ставок — списан 1 жетон "
                          f"за спин, остаток: {self.tokens.get_balance()}")
                else:
                    print("⚠️ [RouletteScreen] Баланс уже 0 — списание пропущено")
            except Exception as e:
                print(f"⚠️ [RouletteScreen] spend(1) при выводе результата error: {e}")

        Clock.schedule_once(lambda dt: self.vibrate_long(), 0.1)
        self._show_result(winning_number)

        Clock.schedule_once(
            lambda dt: self._payout_wins(),
            self.PAYOUT_DELAY_SECONDS,
        )

    def get_random_number(self):
        return random.choice(self.roulette_data[self.roulette_type]['numbers'])

    def _show_result(self, number):
        main_layout = FloatLayout()
        main_layout.size_hint = (0.7, 0.7)
        main_layout.pos_hint = {'center_x': 0.5, 'center_y': 0.5}
        main_layout.scale = 0.8
        main_layout.opacity = 0

        try:
            popup_bg = Image(
                source='assets/images/Out_image.png',
                allow_stretch=True, keep_ratio=True,
                size_hint=(1, 1), pos_hint={'x': 0, 'y': 0}
            )
            main_layout.add_widget(popup_bg)
        except Exception:
            with main_layout.canvas.before:
                Color(0.1, 0.1, 0.2, 0.95)
                Rectangle(size=main_layout.size, pos=main_layout.pos)
            main_layout.bind(size=self._update_rect, pos=self._update_rect)

        if number == '0' or number == '00':
            number_color = (0, 0.5, 0, 1)
        elif self.roulette_data[self.roulette_type]['colors'].get(number) == (0.8, 0, 0, 1):
            number_color = (0.8, 0, 0, 1)
        else:
            number_color = (0, 0, 0, 1)

        number_label = Label(
            text=str(number), font_size='96sp', bold=True,
            color=number_color, size_hint=(None, None), size=(200, 200),
            pos_hint={'center_x': 0.5, 'center_y': 0.5}
        )
        main_layout.add_widget(number_label)

        def dismiss_popup_with_animation(instance):
            anim_scale = Animation(scale=0.8, opacity=0, duration=0.3, t='out_cubic')
            anim_scale.start(main_layout)
            anim_text = Animation(opacity=0, duration=0.3, t='out_cubic')
            anim_text.start(number_label)
            Clock.schedule_once(lambda dt: self.result_popup.dismiss(), 0.35)
            Clock.schedule_once(lambda dt: self._enable_all_buttons(), 0.5)

        tap_zone = Button(
            text='', size_hint=(1, 1), pos_hint={'x': 0, 'y': 0},
            background_normal='', background_color=(0, 0, 0, 0),
        )
        tap_zone.bind(on_press=dismiss_popup_with_animation)

        popup_root = FloatLayout()
        popup_root.add_widget(main_layout)
        popup_root.add_widget(tap_zone)

        self.result_popup = Popup(
            title='', content=popup_root,
            size_hint=(1.0, 1.0), pos_hint={'center_x': 0.5, 'center_y': 0.5},
            separator_height=0, padding=0, background='',
            background_color=(0, 0, 0, 0), auto_dismiss=False, opacity=0
        )

        def animate_popup_open():
            self.result_popup.opacity = 1
            Animation(scale=1, opacity=1, duration=0.4, t='out_back').start(main_layout)
            number_label.opacity = 0
            number_label.scale = 1.2
            anim_text_scale = Animation(scale=1, duration=0.4, t='out_back')
            anim_text_opacity = Animation(opacity=1, duration=0.4, t='out_cubic')
            Clock.schedule_once(
                lambda dt: (anim_text_scale.start(number_label),
                            anim_text_opacity.start(number_label)),
                0.15
            )
            Clock.schedule_once(lambda dt: self._capture_result_popup_center(), 0.1)

        self.result_popup.open()
        animate_popup_open()

    def _enable_all_buttons(self):
        self.result_popup_closed = True
        self._round_active = False
        self._stop_chips_pulse()
        self.set_switch_button_state(True)
        self.set_spin_button_state(True)
        self._sync_ad_button_state()

    @staticmethod
    def _update_rect(instance, value):
        if hasattr(instance, 'canvas'):
            instance.canvas.before.clear()
            with instance.canvas.before:
                Color(0.1, 0.1, 0.2, 0.95)
                Rectangle(pos=instance.pos, size=instance.size)

    def clear_layout(self):
        preserved = [self.adaptive_bg, self.back_button, self.token_widget, self.ad_button]
        for child in self.layout.children[:]:
            if child not in preserved:
                self.layout.remove_widget(child)

    def on_leave(self):
        self._stop_ad_pulse()
        self._stop_spin_button_pulse()
        self._stop_chips_pulse()
        self._cancel_payout()
        self._cancel_token_pulses()
        self._reset_flash_counter()
        self._reset_reward_counters()
        self._close_bets_modal_if_open()
        self.last_bets = {}
        self.current_bets = {}
        self.bets_placed = False
        self._winning_number = None
        self._result_popup_center_hint = None
        self.stop_bets_timer()

        self._unbind_back_button_pos()
        self._unbind_layout_geometry()

        self.stop_all_sounds()
        Animation.cancel_all(self)
        if self.spin_timer:
            self.spin_timer.cancel()
            self.spin_timer = None
        if self.ball_timer:
            self.ball_timer.cancel()
            self.ball_timer = None
        self.is_spinning = False
        self._round_active = False
        self.ball_launched = False
        self.wheel_only_mode = False
        self.result_popup_closed = True
        self.set_switch_button_state(True)
        self.set_spin_button_state(True)

        if self.wheel:
            self.wheel.angle = 0

        self.remove_switch_button()
        self._remove_token_widget()
        super().on_leave()

    def stop_all_sounds(self):
        if self.wheel_spin_sound:
            self.wheel_spin_sound.stop()
            self.wheel_spin_sound.loop = False
        if self.ball_roll_sound:
            self.ball_roll_sound.stop()
            self.ball_roll_sound.loop = False

    def go_to_menu(self):
        self.stop_all_sounds()
        self._remove_token_widget()
        super().go_to_menu()

    def on_touch_down(self, touch):
        if self.ad_button and self.ad_button.parent and self.ad_button.collide_point(touch.x, touch.y):
            return super().on_touch_down(touch)
        if self.wheel_container and self.wheel_container.collide_point(touch.x, touch.y):
            if not self.is_spinning and self.result_popup_closed:
                self.start_wheel_only()
                return True
        if self.spin_button and self.spin_button.collide_point(touch.x, touch.y):
            if self.spin_button.disabled:
                return True

            if self.tokens.get_balance() <= 0:
                print("🚫 [RouletteScreen] Нет жетонов — шар не запущен")
                self._play_reject_sound()
                self._flash_token_widget()
                self._pulse_ad_button()
                return True

            self.vibrate_medium()
            self._start_chips_pulse()
            if self.is_spinning:
                self.launch_ball_only()
            else:
                self.start_full_roulette()
            return True
        return super().on_touch_down(touch)
