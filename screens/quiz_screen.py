from kivy.clock import Clock
from kivy.core.window import Window
from kivy.utils import platform
from kivy.uix.image import Image
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.image import Image as KivyImage
from kivy.graphics import Color, Rectangle, Line, PushMatrix, PopMatrix, Rotate, Translate, Ellipse, Triangle
from kivy.animation import Animation
from kivy.uix.widget import Widget
from kivy.core.text import Label as CoreLabel
from kivy.properties import NumericProperty, BooleanProperty, ColorProperty, ListProperty
from kivy.app import App
from kivy.logger import Logger
import datetime
import math
import random
import os

from screens.base_game_screen import BaseGameScreen
from screens.quiz.template_popup import TemplatePopup
from screens.quiz.template_manager import TemplateManager
from sound_manager import SoundManager
from lucky_token import LuckyToken
from components.token_widget import TokenWidget
from components.ad_button import AdButton


class ImageButton(ButtonBehavior, Image):
    """Кнопка с изображением"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.allow_stretch = True
        self.keep_ratio = True


class AdaptiveBackground(Image):
    """Фон, который растягивается на весь экран без искажений (cover)."""

    def __init__(self, source='', **kwargs):
        super().__init__(**kwargs)
        self.source = source
        self.allow_stretch = True
        self.keep_ratio = True
        self.size_hint = (None, None)
        self.pos_hint = {}

        Window.bind(on_resize=self._on_window_resize)
        self.bind(texture=self._on_texture_loaded)
        Clock.schedule_once(lambda dt: self._update_display(), 0.05)

    def _on_texture_loaded(self, instance, value):
        Clock.schedule_once(lambda dt: self._update_display(), 0.05)

    def _on_window_resize(self, *args):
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


class DustParticle(Widget):
    """Частица пыли/искры с анимацией"""
    velocity_x = NumericProperty(0)
    velocity_y = NumericProperty(0)
    opacity = NumericProperty(1.0)
    size_factor = NumericProperty(1.0)
    color = ColorProperty((1, 1, 0.5, 0.8))
    glow_intensity = NumericProperty(1.0)
    target_glow = NumericProperty(1.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size = (random.uniform(2, 5), random.uniform(2, 5))
        self.velocity_x = random.uniform(-30, 30)
        self.velocity_y = random.uniform(-30, 30)
        self.opacity = random.uniform(0.3, 0.8)
        self.color = (
            random.uniform(0.2, 0.5),
            random.uniform(0.7, 1.0),
            random.uniform(0.9, 1.0),
            self.opacity
        )

        self.glow_intensity = 1.0
        self.target_glow = 1.0
        self.x = random.uniform(0, Window.width)
        self.y = random.uniform(0, Window.height)
        self.bind(pos=self._update_rect, size=self._update_rect)

    def _update_rect(self, *args):
        self.canvas.clear()
        with self.canvas:
            Color(*self.color[:3], self.color[3] * self.glow_intensity)
            Ellipse(pos=self.pos, size=self.size)
            if self.glow_intensity > 0.3:
                glow_size = (self.size[0] * 3, self.size[1] * 3)
                glow_pos = (self.x - self.size[0], self.y - self.size[1])
                Color(*self.color[:3], self.color[3] * self.glow_intensity * 0.3)
                Ellipse(pos=glow_pos, size=glow_size)

    def update(self, dt):
        self.x += self.velocity_x * dt
        self.y += self.velocity_y * dt
        if random.random() < 0.05:
            self.velocity_x += random.uniform(-10, 10)
            self.velocity_y += random.uniform(-10, 10)
        max_speed = 50
        self.velocity_x = max(-max_speed, min(max_speed, self.velocity_x))
        self.velocity_y = max(-max_speed, min(max_speed, self.velocity_y))
        if self.x < -self.width:
            self.x = Window.width
        elif self.x > Window.width:
            self.x = -self.width
        if self.y < -self.height:
            self.y = Window.height
        elif self.y > Window.height:
            self.y = -self.height
        if abs(self.glow_intensity - self.target_glow) > 0.01:
            self.glow_intensity += (self.target_glow - self.glow_intensity) * 0.1


class ParticleSystem(Widget):
    """Система частиц для создания эффекта пыли/искр"""
    particles = ListProperty([])
    is_active = BooleanProperty(False)
    glow_mode = BooleanProperty(False)
    base_glow = NumericProperty(0.5)
    active_glow = NumericProperty(1.2)

    def __init__(self, num_particles=20, **kwargs):
        super().__init__(**kwargs)
        self.num_particles = num_particles
        self.update_clock = None
        self.bind(pos=self._update_all, size=self._update_all)
        self.create_particles()
        self.start_perpetual_motion()

    def create_particles(self):
        self.particles = []
        for _ in range(self.num_particles):
            particle = DustParticle()
            self.particles.append(particle)
            self.add_widget(particle)

    def start_perpetual_motion(self):
        self.is_active = True
        if not self.update_clock:
            self.update_clock = Clock.schedule_interval(self.update_particles, 1 / 60)

    def set_glow_mode(self, active=True):
        self.glow_mode = active
        target_glow = self.active_glow if active else self.base_glow
        for particle in self.particles:
            particle.target_glow = target_glow

    def update_particles(self, dt):
        if not self.is_active:
            return
        for particle in self.particles:
            particle.update(dt)
        if self.glow_mode and random.random() < 0.02:
            for particle in self.particles:
                particle.glow_intensity = min(particle.target_glow * 1.3, 2.0)

    def _update_all(self, *args):
        for particle in self.particles:
            particle._update_rect()

    def cleanup(self):
        self.is_active = False
        if self.update_clock:
            self.update_clock.cancel()
            self.update_clock = None
        self.particles = []
        self.clear_widgets()


class RotatingImage(Image):
    """Вращающееся изображение с правильным вращением вокруг своего центра"""

    rotation_angle = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.allow_stretch = True
        self.keep_ratio = True
        self._rotation_instruction = None

        self.bind(rotation_angle=self._update_rotation)
        self.bind(center=self._update_origin)
        self.bind(size=self._update_origin)
        self.bind(pos=self._update_origin)

        Clock.schedule_once(self._setup_graphics, 0)

    def _setup_graphics(self, dt=None):
        self.canvas.before.clear()
        self.canvas.after.clear()

        with self.canvas.before:
            PushMatrix()
            self._rotation_instruction = Rotate(
                angle=self.rotation_angle,
                origin=self.center
            )
        with self.canvas.after:
            PopMatrix()

    def _update_rotation(self, instance, value):
        if self._rotation_instruction:
            self._rotation_instruction.angle = value

    def _update_origin(self, *args):
        if self._rotation_instruction:
            self._rotation_instruction.origin = (self.center_x, self.center_y)

    def rotate_to(self, angle, duration=3.0, transition='linear'):
        anim = Animation(rotation_angle=angle, duration=duration, transition=transition)
        anim.start(self)
        return anim


class WheelWithLines(Widget):
    """Виджет с вращающимися линиями и цифрами (без изображений)."""

    TEXT_SIZE_SPREAD = 0.15

    rotation_angle = NumericProperty(0)

    def __init__(self, sectors=None, **kwargs):
        super().__init__(**kwargs)
        self.sectors = sectors or ["1", "2", "3", "4", "5", "6", "7", "8"]
        self.is_spinning = False
        self.radius = 0
        self.on_complete_callback = None
        self.winner_index = None
        self.highlight_phase = 0
        self.highlight_timer = None

        self.on_highlight_pulse = None

        self.bind(rotation_angle=self.update_wheel)
        self.bind(size=self.update_wheel)
        self.bind(pos=self.update_wheel)

    def highlight_winner(self, winner_index, duration=2.0, pulses=3):
        self.winner_index = winner_index
        self.highlight_phase = 0

        if self.highlight_timer:
            self.highlight_timer.cancel()
            self.highlight_timer = None

        self._fire_highlight_pulse(initial=True)

        self.highlight_timer = Clock.schedule_interval(
            lambda dt: self._update_highlight(dt, pulses, duration),
            duration / (pulses * 2)
        )

        self.update_wheel()

    def _fire_highlight_pulse(self, initial=False):
        cb = self.on_highlight_pulse
        if callable(cb):
            try:
                cb(initial=initial)
            except Exception as e:
                print(f"⚠️ [WheelWithLines] on_highlight_pulse error: {e}")

    def _update_highlight(self, dt, pulses, duration):
        self.highlight_phase += 1
        self.update_wheel()

        if self.highlight_phase % 2 == 1:
            self._fire_highlight_pulse(initial=False)

        if self.highlight_phase >= pulses * 2:
            if self.highlight_timer:
                self.highlight_timer.cancel()
                self.highlight_timer = None
            self.winner_index = None
            self.highlight_phase = 0
            self.update_wheel()

    def _build_text_textures(self, text, base_font_size, is_highlighted):
        n_chars = len(text)
        if n_chars == 0:
            return []

        center_idx = (n_chars - 1) / 2.0
        char_color = (1, 1, 0, 1) if is_highlighted else (1, 1, 1, 0.95)

        entries = []
        for idx, ch in enumerate(text):
            if n_chars > 1:
                norm = (idx - center_idx) / center_idx
                norm = max(-1.0, min(1.0, norm))
            else:
                norm = 0.0

            char_font_size = base_font_size * (1.0 + norm * self.TEXT_SIZE_SPREAD)
            char_font_size = max(8, char_font_size)

            label = CoreLabel(
                text=ch,
                font_size=char_font_size,
                color=char_color,
            )
            label.refresh()
            tex = label.texture
            if tex is None:
                continue

            entries.append({
                'texture': tex,
                'width': tex.width,
                'height': tex.height,
                'norm': norm,
            })

        return entries

    def update_wheel(self, *args):
        self.canvas.clear()

        if not self.width or not self.height:
            return

        pos_x = self.x
        pos_y = self.y

        self.radius = min(self.width, self.height) / 2 - 10
        center_x = pos_x + self.width / 2
        center_y = pos_y + self.height / 2

        n = len(self.sectors)
        if n == 0:
            return

        angle_per_sector = 360.0 / n

        with self.canvas:
            PushMatrix()
            Translate(center_x, center_y)
            Rotate(angle=self.rotation_angle, origin=(0, 0))

            for i in range(n):
                start_angle = math.radians(i * angle_per_sector)
                end_angle = math.radians((i + 1) * angle_per_sector)

                is_highlighted = (self.winner_index is not None and
                                  i == self.winner_index and
                                  self.highlight_phase % 2 == 1)

                if is_highlighted:
                    Color(1, 1, 0, 0.3)
                    points = []
                    segments = 30
                    for s in range(segments + 1):
                        a = start_angle + (end_angle - start_angle) * s / segments
                        points.extend([
                            self.radius * 0.98 * math.cos(a),
                            self.radius * 0.98 * math.sin(a)
                        ])
                    points.extend([0, 0])
                    from kivy.graphics import Line as KivyLine
                    KivyLine(points=points, close=True, width=0.5)

            for i in range(n):
                angle = math.radians(i * angle_per_sector)
                Color(1.0, 1.0, 1.0, 0.9)
                Line(
                    points=[
                        0, 0,
                        self.radius * math.cos(angle),
                        self.radius * math.sin(angle)
                    ],
                    width=1
                )

            Color(1.0, 1.0, 1.0, 0.8)
            Line(circle=(0, 0, self.radius), width=2)

            for i in range(n):
                start_angle = math.radians(i * angle_per_sector)
                end_angle = math.radians((i + 1) * angle_per_sector)

                mid_angle = start_angle + (end_angle - start_angle) / 2
                text_radius = self.radius * 0.55
                text_x = text_radius * math.cos(mid_angle)
                text_y = text_radius * math.sin(mid_angle)
                rotate_angle = math.degrees(mid_angle)

                is_highlighted = (self.winner_index is not None and
                                  i == self.winner_index and
                                  self.highlight_phase % 2 == 1)

                base_font_size = max(18, self.radius * 0.22) if is_highlighted else max(14, self.radius * 0.15)

                text = str(self.sectors[i])
                entries = self._build_text_textures(text, base_font_size, is_highlighted)
                if not entries:
                    continue

                total_w = sum(e['width'] for e in entries)
                start_offset_x = -total_w / 2.0

                max_h = max(e['height'] for e in entries)
                pad = 3
                bg_x = start_offset_x - pad
                bg_y = -max_h / 2.0 - pad
                bg_w = total_w + pad * 2
                bg_h = max_h + pad * 2

                PushMatrix()
                Translate(text_x, text_y)
                Rotate(angle=rotate_angle, origin=(0, 0))

                Color(0, 0, 0, 0.2 if is_highlighted else 0.1)
                Rectangle(pos=(bg_x, bg_y), size=(bg_w, bg_h))

                cursor_x = start_offset_x
                for e in entries:
                    tex = e['texture']
                    w = e['width']
                    h = e['height']
                    Color(*((1, 1, 0, 1) if is_highlighted else (1, 1, 1, 0.95)))
                    Rectangle(
                        texture=tex,
                        pos=(cursor_x, -h / 2.0),
                        size=(w, h),
                    )
                    cursor_x += w

                PopMatrix()

            Color(0.9, 0.9, 0.9, 0.8)
            Ellipse(pos=(-15, -15), size=(30, 30))
            Color(0.3, 0.3, 0.3, 0.8)
            Ellipse(pos=(-8, -8), size=(16, 16))

            PopMatrix()

            arrow_size = self.radius * 0.08
            arrow_y = self.radius + 5

            with self.canvas:
                Color(1, 0, 0, 1)
                Triangle(
                    points=[
                        center_x - arrow_size, center_y + arrow_y - arrow_size * 0.5,
                        center_x + arrow_size, center_y + arrow_y - arrow_size * 0.5,
                        center_x, center_y + arrow_y + arrow_size * 0.5
                    ]
                )
                Color(0, 0, 0, 0.5)
                Line(
                    points=[
                        center_x - arrow_size, center_y + arrow_y - arrow_size * 0.5,
                        center_x + arrow_size, center_y + arrow_y - arrow_size * 0.5,
                        center_x, center_y + arrow_y + arrow_size * 0.5,
                        center_x - arrow_size, center_y + arrow_y - arrow_size * 0.5
                    ],
                    width=1
                )

    def spin(self, duration=3.0, slowdown_factor=0.7):
        if self.is_spinning:
            return

        self.is_spinning = True

        extra_rotation = random.randint(0, 360)
        target_angle = self.rotation_angle + (random.randint(5, 10) * 360) + extra_rotation

        anim = Animation(
            rotation_angle=target_angle,
            duration=duration,
            transition='out_quad'
        )
        anim.bind(on_complete=self.on_spin_complete)
        anim.start(self)

    def on_spin_complete(self, *args):
        self.is_spinning = False
        if self.on_complete_callback:
            self.on_complete_callback()

    def get_winner(self):
        if not self.sectors:
            return None, None
        n = len(self.sectors)
        angle_per_sector = 360.0 / n

        pointer_angle = (0 - self.rotation_angle + 89) % 360
        index = int(pointer_angle / angle_per_sector) % n
        return index, self.sectors[index]


class QuizScreen(BaseGameScreen):
    """Экран Викторина с колесом"""

    DEBUG_MODE = True

    AD_REWARD_AMOUNT = 10
    AD_REWARD_ANIM_DELAY = 0.5

    FAIRY_DISK_COEFF = 1
    WHEEL_TO_FAIRY_COEFF = 0.8
    DRUM_TO_WHEEL_COEFF = 1
    WHEEL_FPS = 60

    TOKEN_SIZE_COEFF = 0.16
    TOKEN_CENTER_X_COEFF = 0.10
    TOKEN_CENTER_Y_COEFF = 0.90

    LIST_BTN_SIZE_COEFF = 0.10
    LIST_BTN_CENTER_X_COEFF = 0.90
    LIST_BTN_CENTER_Y_COEFF = 0.90

    BACK_BTN_SIZE_COEFF = 0.1
    BACK_BTN_MARGIN_X_COEFF = 0.0875
    BACK_BTN_MARGIN_Y_COEFF = 0.0875

    SPIN_COST = 1

    ROTATE_SOUND_VOLUME_COEFF = 0.5

    # ===== ПОДСКАЗКА =====
    HINT_TEXT = "Pick a template and spin the wheel"

    # Внизу по центру — не перекрывает колесо, list и жетон
    HINT_POS = {'center_x': 0.5, 'center_y': 0.06}
    HINT_ROTATION = 0

    HINT_VISIBLE_DURATION = 3.0
    HINT_FADE_IN = 0.4
    HINT_FADE_OUT = 0.4
    HINT_START_DELAY = 1.0

    HINT_FONT_SIZE_COEFF = 0.05
    HINT_FONT_SIZE_MIN = 14

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.is_game_screen = True
        self.buttons_created = False
        self.fairy_size_coefficient = 1.1

        self.fairy_disk_widget = None
        self.fairy_drum_widget = None
        self.wheel_lines_widget = None
        self.wheel_container = None

        self.background_main = None
        self.background_dark = None
        self.is_night = False
        self.background_anim_main = None
        self.background_anim_dark = None
        self.background_is_forward = False
        self.background_return_timer = None

        self.original_sectors = []
        self.spin_start_time = 0
        self.current_template = None
        self.is_spinning = False
        self._round_active = False

        self.hidden_spin_button = None
        self.particle_system = None
        self.list_button = None

        self.sound_manager = SoundManager()

        self.rotate_sound = None
        self.volume_anim = None
        self.crystal_sound = None
        self.reject_sound = None

        self.template_manager = TemplateManager()

        self.tokens = LuckyToken()
        self.token_widget = None
        self._token_pulse_anim = None
        self._token_base_size = None
        self.ad_button = None
        self._ad_pulse_anim = None
        self._ad_base_size = None
        self._pending_ad_reward_amount = 0
        self._pending_ad_reward_earned = False
        self._pending_reward_anim_ev = None

        self._window_resize_bound = False
        self._leaving = False

        self._crystal_sound_event = None
        self._return_bg_event = None

        # ===== ПОДСКАЗКИ: таймеры =====
        self._hint_sequence_ev = None

        self._load_reject_sound()

        self.check_time_of_day()

        Clock.schedule_once(self.set_landscape, 0.1)

    # ==================== НАГРАДА: ЯКОРЯ И ОТЛОЖЕННАЯ АНИМАЦИЯ ====================

    def get_reward_start_hint(self):
        return {'center_x': 0.5, 'center_y': 0.5}

    def get_reward_target_hint(self):
        layout_w, layout_h = self._get_real_layout_size()
        if self.token_widget and self.token_widget.parent and layout_w > 0 and layout_h > 0:
            return {
                'center_x': self.token_widget.center_x / layout_w,
                'center_y': self.token_widget.center_y / layout_h,
            }
        return {
            'center_x': self.TOKEN_CENTER_X_COEFF,
            'center_y': self.TOKEN_CENTER_Y_COEFF,
        }

    def _compute_token_target_size(self):
        layout_w, layout_h = self._get_real_layout_size()
        size = min(layout_w, layout_h) * self.TOKEN_SIZE_COEFF
        return (size, size)

    def _stop_token_pulse(self):
        if not self.token_widget:
            self._token_pulse_anim = None
            self._token_base_size = None
            return
        if self._token_pulse_anim is not None:
            try:
                self._token_pulse_anim.cancel(self.token_widget)
            except Exception:
                pass
            self._token_pulse_anim = None
        Animation.cancel_all(self.token_widget, 'size')
        restore_size = self._token_base_size or self._compute_token_target_size()
        self.token_widget.size = restore_size
        self._token_base_size = None

    def on_reward_arrived(self):
        if not self.token_widget or not self.token_widget.parent:
            return
        try:
            self.token_widget.set_value(int(self.tokens.get_balance()))
            self.token_widget.set_state(int(self.tokens.get_balance()) > 0)

            target_size = self._token_base_size or self._compute_token_target_size()
            base_w, base_h = target_size
            if base_w <= 0 or base_h <= 0:
                return

            if self._token_pulse_anim is not None:
                try:
                    self._token_pulse_anim.cancel(self.token_widget)
                except Exception:
                    pass
                self._token_pulse_anim = None
            Animation.cancel_all(self.token_widget, 'size')

            self._token_base_size = (base_w, base_h)
            self.token_widget.size = (base_w, base_h)
            big = (base_w * 1.15, base_h * 1.15)
            anim = (
                Animation(size=big, duration=0.12, t='out_quad') +
                Animation(size=(base_w, base_h), duration=0.18, t='in_quad')
            )

            def _restore(*args):
                self._token_pulse_anim = None
                restored = self._token_base_size or self._compute_token_target_size()
                self._token_base_size = None
                if self.token_widget is not None:
                    self.token_widget.size = restored
                    self._position_token_widget()

            anim.bind(on_complete=_restore)
            self._token_pulse_anim = anim
            anim.start(self.token_widget)
        except Exception:
            self._stop_token_pulse()
            self._position_token_widget()

    def _cancel_pending_reward_animation(self):
        if self._pending_reward_anim_ev is not None:
            try:
                self._pending_reward_anim_ev.cancel()
            except Exception:
                pass
            self._pending_reward_anim_ev = None

    def _clear_pending_ad_reward(self):
        self._pending_ad_reward_amount = 0
        self._pending_ad_reward_earned = False

    def _schedule_reward_animation_after_ad_close(self, amount):
        self._cancel_pending_reward_animation()
        if amount <= 0:
            return
        if not (hasattr(self, 'play_reward') and getattr(self, 'layout', None) is not None):
            return

        def _run_delayed_reward(_dt):
            self._pending_reward_anim_ev = None
            if self._leaving or getattr(self, 'layout', None) is None:
                return
            self.play_reward(amount=amount)

        self._pending_reward_anim_ev = Clock.schedule_once(
            _run_delayed_reward,
            self.AD_REWARD_ANIM_DELAY,
        )

    # ==================== ПОДСКАЗКА ====================

    def _get_hint_font_size(self):
        """Размер шрифта — от МИНИМАЛЬНОЙ стороны экрана."""
        layout_w, layout_h = self._get_real_layout_size()
        base = min(layout_w, layout_h)
        size = base * self.HINT_FONT_SIZE_COEFF
        return max(self.HINT_FONT_SIZE_MIN, size)

    def _start_hint_sequence(self):
        """Подсказка — один раз за запуск приложения."""
        app = App.get_running_app()
        flag_key = "quiz_hint"
        if app is not None and hasattr(app, 'hints_shown') and app.hints_shown.get(flag_key):
            print(f"🟩 [QUIZ-HINT] '{flag_key}' уже показан — пропуск")
            return

        if app is not None:
            if not hasattr(app, 'hints_shown') or app.hints_shown is None:
                app.hints_shown = {}
            app.hints_shown[flag_key] = True

        print(f"🟩 [QUIZ-HINT] старт подсказки: {self.HINT_TEXT!r}, "
              f"font_size={self._get_hint_font_size():.1f}")

        self._cancel_hint_sequence()

        def _do(dt):
            if self.is_spinning:
                return
            self.show_hint(
                self.HINT_TEXT,
                pos_hint=self.HINT_POS,
                rotation=self.HINT_ROTATION,
                duration=self.HINT_VISIBLE_DURATION,
                fade_in=self.HINT_FADE_IN,
                fade_out=self.HINT_FADE_OUT,
                font_size=self._get_hint_font_size(),
            )

        self._hint_sequence_ev = Clock.schedule_once(_do, self.HINT_START_DELAY)

    def _cancel_hint_sequence(self):
        if self._hint_sequence_ev is not None:
            try:
                self._hint_sequence_ev.cancel()
            except Exception:
                pass
            self._hint_sequence_ev = None

    # ====================================================

    def _compute_back_button_geometry(self):
        real_width = self.get_screen_width()
        real_height = self.get_screen_height()
        min_side = min(real_width, real_height)
        btn_size = min_side * self.BACK_BTN_SIZE_COEFF
        btn_x = min_side * self.BACK_BTN_MARGIN_X_COEFF
        btn_y = min_side * self.BACK_BTN_MARGIN_Y_COEFF
        return btn_size, btn_x, btn_y

    def _update_button_position(self):
        if not getattr(self, 'back_button', None):
            return
        btn_size, btn_x, btn_y = self._compute_back_button_geometry()
        self.back_button.size = (btn_size, btn_size)
        self.back_button.pos = (btn_x, btn_y)

    def _create_unified_back_button(self):
        class ImageButton(ButtonBehavior, KivyImage):
            pass

        btn_size, btn_x, btn_y = self._compute_back_button_geometry()

        back_btn = ImageButton(
            source='assets/images/buttons/Orange_back_to_menu_button.png',
            size_hint=(None, None),
            size=(btn_size, btn_size),
            pos=(btn_x, btn_y),
            allow_stretch=True,
            mipmap=True,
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

    def _raise_back_button(self):
        if not getattr(self, 'back_button', None):
            return
        if self.back_button.parent is self.layout:
            self.layout.remove_widget(self.back_button)
            self.layout.add_widget(self.back_button)

    def _debug_back_button(self, tag=""):
        bb = getattr(self, 'back_button', None)
        if not bb:
            print(f"🔙 [{tag}] back_button = None")
            return
        print(f"🔙 [{tag}] back_button: size={bb.size}, pos={bb.pos}, "
              f"parent={bb.parent.__class__.__name__ if bb.parent else None}, "
              f"opacity={bb.opacity}, disabled={bb.disabled}, "
              f"in layout={bb in self.layout.children if self.layout else False}")

    def log(self, message, *args):
        if self.DEBUG_MODE:
            if args:
                print(message.format(*args))
            else:
                print(message)

    def _get_real_layout_size(self):
        if self.layout and self.layout.width > 1 and self.layout.height > 1:
            return self.layout.width, self.layout.height
        return Window.width, Window.height

    def _reposition_corner_widgets(self, *args):
        self._position_token_widget()
        self._position_list_button()

    def _on_window_resize(self, *args):
        self._reposition_corner_widgets()

    def _on_layout_resize(self, *args):
        self._reposition_corner_widgets()

    def _on_app_resume(self, *args):
        Clock.schedule_once(lambda dt: self._reposition_corner_widgets(), 0.05)
        Clock.schedule_once(lambda dt: self._reposition_corner_widgets(), 0.4)

    def _bind_window_resize(self):
        if not self._window_resize_bound:
            Window.bind(on_resize=self._on_window_resize)
            if self.layout:
                self.layout.bind(size=self._on_layout_resize)
            app = App.get_running_app()
            if app:
                try:
                    app.bind(on_resume=self._on_app_resume)
                except Exception:
                    pass
            self._window_resize_bound = True

    def _unbind_window_resize(self):
        if not self._window_resize_bound:
            return
        try:
            Window.unbind(on_resize=self._on_window_resize)
        except Exception:
            pass
        if self.layout:
            try:
                self.layout.unbind(size=self._on_layout_resize)
            except Exception:
                pass
        app = App.get_running_app()
        if app:
            try:
                app.unbind(on_resume=self._on_app_resume)
            except Exception:
                pass
        self._window_resize_bound = False

    def _sync_ad_button_state(self):
        """Синхронизирует состояние кнопки рекламы с приложением и вращением колеса."""
        if not self.ad_button:
            return
        app = App.get_running_app()
        if app and hasattr(app, 'sync_ad_button'):
            app.sync_ad_button(self)
        else:
            wheel_spinning = bool(self.wheel_lines_widget and self.wheel_lines_widget.is_spinning)
            locked = bool(self.is_spinning or getattr(self, '_round_active', False) or wheel_spinning)
            self.ad_button.disabled = locked
            self.ad_button.opacity = 0.35 if locked else 1.0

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

    def _create_token_widget(self):
        if not (self.token_widget and self.token_widget.parent):
            self.token_widget = TokenWidget(
                size_hint=(None, None),
                pos_hint={},
            )
            self.token_widget.set_value(self.tokens.get_balance())
            self.token_widget.set_state(self.tokens.get_balance() > 0)
            self.layout.add_widget(self.token_widget)

            self.tokens.bind(on_balance_changed=self._on_token_balance_changed)

            self._position_token_widget()
            Clock.schedule_once(lambda dt: self._position_token_widget(), 0.1)
            Clock.schedule_once(lambda dt: self._position_token_widget(), 0.5)
            Clock.schedule_once(lambda dt: self._position_token_widget(), 1.0)

            self._bind_window_resize()

        if not (self.ad_button and self.ad_button.parent):
            self.ad_button = AdButton(on_ad_click=self.on_ad_button_click)
            self.ad_button.attach_to_token_widget(self.token_widget)
            self.layout.add_widget(self.ad_button)
        elif self.token_widget:
            self._stop_ad_pulse()
            self.ad_button.sync_to_token_widget(self.token_widget)

        self._sync_ad_button_state()

    def _on_ad_reward_earned(self, reward_type=None, reward_amount=None, **kwargs):
        raw_amount = kwargs.get('reward_amount', kwargs.get('amount', reward_amount))
        try:
            amount = int(raw_amount)
        except Exception:
            amount = int(self.AD_REWARD_AMOUNT)
        if amount <= 0:
            amount = int(self.AD_REWARD_AMOUNT)
        self._pending_ad_reward_amount = amount
        self._pending_ad_reward_earned = True
        Logger.info(f"[QUIZ] Награда за рекламу получена (ждём закрытия): +{amount}")

    def _on_ad_not_ready(self, *args, **kwargs):
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()
        Logger.info("[QUIZ] Rewarded-реклама ещё не загружена, запущена предзагрузка")

    def _on_ad_closed(self, earned=False, *args, **kwargs):
        was_earned = bool(earned) or self._pending_ad_reward_earned
        amount = (
            self._pending_ad_reward_amount
            if self._pending_ad_reward_amount > 0
            else int(self.AD_REWARD_AMOUNT)
        )
        self._clear_pending_ad_reward()

        if was_earned:
            try:
                self.tokens.add(amount, reason="rewarded_ad")
                Logger.info(
                    f"[QUIZ] Начислено {amount} жетонов за рекламу, "
                    f"баланс={self.tokens.get_balance()}"
                )
            except Exception as e:
                Logger.warning(f"[QUIZ] Ошибка начисления жетонов за рекламу: {e}")
            self._schedule_reward_animation_after_ad_close(amount)

        Clock.schedule_once(lambda dt: self._sync_ad_button_state(), 0.05)

    def on_ad_button_click(self, instance):
        """Запускает rewarded-рекламу и начисляет жетоны вне вращения колеса."""
        wheel_spinning = bool(self.wheel_lines_widget and self.wheel_lines_widget.is_spinning)
        if self.is_spinning or getattr(self, '_round_active', False) or wheel_spinning:
            Logger.info("[QUIZ] AdButton нажата во время вращения колеса — игнорируем")
            return

        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        app = App.get_running_app()
        started = False

        if app is not None and hasattr(app, 'show_rewarded_ad'):
            started = app.show_rewarded_ad(
                screen_name=getattr(self, 'name', 'quiz'),
                on_reward=self._on_ad_reward_earned,
                on_not_ready=self._on_ad_not_ready,
                on_closed=self._on_ad_closed,
                screen_orientation=getattr(instance, 'screen_orientation', 'landscape'),
                ad_rotation=getattr(instance, 'ad_rotation', 0.0),
            )

        if not started and platform != 'android':
            Logger.info(f"[QUIZ] ПК-режим: тестовое начисление {self.AD_REWARD_AMOUNT} жетонов за рекламу")
            self._on_ad_reward_earned("lucky_token", self.AD_REWARD_AMOUNT)
            self._on_ad_closed(True)

    def _position_token_widget(self):
        if not self.token_widget:
            return

        self.token_widget.size_hint = (None, None)
        self.token_widget.pos_hint = {}

        layout_w, layout_h = self._get_real_layout_size()

        size = min(layout_w, layout_h) * self.TOKEN_SIZE_COEFF
        if self._token_pulse_anim is None:
            self.token_widget.size = (size, size)

        cx = layout_w * self.TOKEN_CENTER_X_COEFF
        cy = layout_h * self.TOKEN_CENTER_Y_COEFF

        self.token_widget.pos = (cx - self.token_widget.width / 2, cy - self.token_widget.height / 2)

        if self.ad_button:
            self._stop_ad_pulse()
            self.ad_button.sync_to_token_widget(self.token_widget)

    def _on_token_balance_changed(self, instance, new_balance):
        if self.token_widget:
            self.token_widget.set_value(int(new_balance))
            self.token_widget.set_state(int(new_balance) > 0)

    def _remove_token_widget(self):
        self._stop_token_pulse()
        self._stop_ad_pulse()
        try:
            self.tokens.unbind(on_balance_changed=self._on_token_balance_changed)
        except Exception:
            pass
        if self.ad_button and self.ad_button.parent:
            self.layout.remove_widget(self.ad_button)
        self.ad_button = None
        if self.token_widget and self.token_widget.parent:
            self.layout.remove_widget(self.token_widget)
        self.token_widget = None

    def _position_list_button(self):
        if not self.list_button:
            return

        layout_w, layout_h = self._get_real_layout_size()

        btn_size = min(layout_w, layout_h) * self.LIST_BTN_SIZE_COEFF

        self.list_button.size_hint = (None, None)
        self.list_button.size = (btn_size, btn_size)

        cx = layout_w * self.LIST_BTN_CENTER_X_COEFF
        cy = layout_h * self.LIST_BTN_CENTER_Y_COEFF

        self.list_button.pos = (cx - btn_size / 2, cy - btn_size / 2)

    def _load_reject_sound(self):
        sound_path = 'assets/sounds/reject.ogg'
        if os.path.exists(sound_path):
            try:
                from kivy.core.audio import SoundLoader
                self.reject_sound = SoundLoader.load(sound_path)
                if self.reject_sound:
                    self.reject_sound.volume = 0.8
            except Exception:
                self.reject_sound = None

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

    def _can_spin(self):
        try:
            balance = int(self.tokens.get_balance())
        except Exception:
            balance = 0
        return balance >= self.SPIN_COST

    def _spend_spin_cost(self):
        try:
            return bool(self.tokens.spend(self.SPIN_COST, reason="quiz_spin"))
        except Exception as e:
            print(f"⚠️ [QuizScreen] tokens.spend error: {e}")
            return False

    def _flash_token_counter(self):
        if not self.token_widget:
            return
        label = getattr(self.token_widget, 'value_label', None)
        if not label:
            return

        try:
            self.vibrate_long()
        except Exception:
            pass

        self._play_reject_sound()
        self._pulse_ad_button()

        yellow = (1, 0.9, 0.2, 1)
        red = (1, 0, 0, 1)

        original_font_size = label.font_size
        label.font_size = original_font_size * 1.15

        schedule = [
            (0.00, red),
            (0.25, yellow),
            (0.50, red),
            (0.75, yellow),
            (1.00, red),
            (1.25, yellow),
        ]

        def make_apply(color, is_last=False):
            def _apply(dt):
                if not (self.token_widget and getattr(self.token_widget, 'value_label', None)):
                    return
                self.token_widget.value_label.color = color
                if is_last:
                    self.token_widget.value_label.font_size = original_font_size
                    if hasattr(self.token_widget, '_update_layout'):
                        self.token_widget._update_layout()
            return _apply

        for delay, color in schedule:
            is_last = (delay == schedule[-1][0])
            Clock.schedule_once(make_apply(color, is_last), delay)

    def _load_rotate_sound(self):
        try:
            from kivy.core.audio import SoundLoader
            self.rotate_sound = SoundLoader.load('assets/sounds/quiz_rotate.ogg')
            if self.rotate_sound:
                self.rotate_sound.volume = self.ROTATE_SOUND_VOLUME_COEFF
                self._rotate_sound_volume = self.ROTATE_SOUND_VOLUME_COEFF
                print(f"🔊 Звук вращения загружен (volume={self.ROTATE_SOUND_VOLUME_COEFF})")
            else:
                print("❌ Не удалось загрузить звук вращения")
        except Exception as e:
            print(f"❌ Ошибка загрузки звука: {e}")
            self.rotate_sound = None

    def _load_crystal_sound(self):
        try:
            from kivy.core.audio import SoundLoader
            self.crystal_sound = SoundLoader.load('assets/sounds/coin/crystal.ogg')
            if self.crystal_sound:
                self.crystal_sound.volume = 1.0
                print("🔊 Звук кристалла загружен")
            else:
                print("❌ Не удалось загрузить звук кристалла")
        except Exception as e:
            print(f"❌ Ошибка загрузки звука кристалла: {e}")
            self.crystal_sound = None

    def _play_crystal_sound(self, dt):
        if self._leaving:
            return
        if self.crystal_sound and not self.sound_manager.is_muted():
            self.crystal_sound.stop()
            self.crystal_sound.volume = 1.0
            self.crystal_sound.play()
            print("🔊 Звук кристалла воспроизведен (100% громкость)")

    def _fade_out_volume(self, duration):
        if not self.rotate_sound:
            return

        if self.volume_anim:
            self.volume_anim.cancel(self)
            self.volume_anim = None

        if self.rotate_sound.state != 'play':
            print("🔊 Звук уже остановлен или не играет")
            return

        self.volume_anim = Animation(
            rotate_sound_volume=0.0,
            duration=duration,
            transition='linear'
        )
        self.volume_anim.bind(on_complete=lambda *args: self._on_volume_fade_complete())
        self.volume_anim.start(self)

    def _on_volume_fade_complete(self):
        if self.rotate_sound:
            self.rotate_sound.volume = 0.0
            self._rotate_sound_volume = 0.0
            self.rotate_sound.stop()
            print("🔊 Звук вращения остановлен (затухание завершено)")
        self.volume_anim = None

    @property
    def rotate_sound_volume(self):
        return getattr(self, '_rotate_sound_volume', self.ROTATE_SOUND_VOLUME_COEFF)

    @rotate_sound_volume.setter
    def rotate_sound_volume(self, value):
        self._rotate_sound_volume = value
        if self.rotate_sound:
            self.rotate_sound.volume = value

    def _kill_sounds(self):
        print("\n🛑🛑🛑 [QUIZ-KILL-SOUNDS] НАЧАЛО остановки всех звуков")

        for attr_name in ('_crystal_sound_event', '_return_bg_event'):
            ev = getattr(self, attr_name, None)
            if ev is not None:
                try:
                    ev.cancel()
                    print(f"   ⏹️ [QUIZ-KILL-SOUNDS] {attr_name} отменён")
                except Exception as e:
                    print(f"   ❌ [QUIZ-KILL-SOUNDS] ошибка отмены {attr_name}: {e}")
                setattr(self, attr_name, None)

        if self.volume_anim is not None:
            try:
                self.volume_anim.cancel(self)
            except Exception:
                pass
            self.volume_anim = None

        targets = [
            ("rotate_sound", self.rotate_sound),
            ("crystal_sound", self.crystal_sound),
            ("reject_sound", self.reject_sound),
            ("back_sound", getattr(self, 'back_sound', None)),
        ]

        for name, s in targets:
            if s is None:
                print(f"   ⚪ {name}: None — пропускаем")
                continue
            try:
                state_before = s.state
                s.stop()
                state_after = s.state
                print(f"   🛑 {name}: id={id(s)}, state {state_before} → {state_after}")
            except Exception as e:
                print(f"   ❌ {name}: ошибка stop(): {e}")

        print("🛑🛑🛑 [QUIZ-KILL-SOUNDS] КОНЕЦ\n")

    def set_landscape(self, dt=None):
        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity
                activity.setRequestedOrientation(6)
            except:
                Window.orientation = 'landscape'
        else:
            Window.size = (700, 400)
        Clock.schedule_once(lambda dt: self.prepare_ui(), 0.3)

    def set_portrait(self, dt=None):
        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity
                activity.setRequestedOrientation(1)
            except:
                Window.orientation = 'portrait'
        else:
            Window.size = (400, 700)

    def prepare_ui(self):
        if not self.buttons_created:
            self.check_time_of_day()
            Clock.schedule_once(self.create_ui_delayed, 0.1)

    def on_enter(self):
        self._leaving = False
        self._round_active = False
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        self.set_landscape()
        super().on_enter()
        self.check_time_of_day()

        self._load_rotate_sound()
        self._load_crystal_sound()

        Clock.schedule_once(lambda dt: self._update_button_position(), 0.1)
        Clock.schedule_once(lambda dt: self._update_button_position(), 0.6)
        Clock.schedule_once(lambda dt: self._update_button_position(), 1.0)

        Clock.schedule_once(self._reorder_widgets_and_update, 0.2)

        Clock.schedule_once(lambda dt: self._create_token_widget(), 0.1)
        Clock.schedule_once(lambda dt: self._position_token_widget(), 0.6)
        Clock.schedule_once(lambda dt: self._position_token_widget(), 1.0)
        Clock.schedule_once(lambda dt: self._sync_ad_button_state(), 0.2)

        Clock.schedule_once(lambda dt: self._position_list_button(), 0.1)
        Clock.schedule_once(lambda dt: self._position_list_button(), 0.6)
        Clock.schedule_once(lambda dt: self._position_list_button(), 1.0)

        Clock.schedule_once(lambda dt: self._debug_back_button("+0.1"), 0.1)
        Clock.schedule_once(lambda dt: self._debug_back_button("+0.3"), 0.3)
        Clock.schedule_once(lambda dt: self._debug_back_button("+0.6"), 0.6)
        Clock.schedule_once(lambda dt: self._debug_back_button("+1.5"), 1.5)

        if self.particle_system:
            self.particle_system.start_perpetual_motion()

        self._layout_ready = True
        w, h = Window.size
        self.relayout(w, h)

        # ✅ ПОДСКАЗКА — один раз за запуск приложения
        self._start_hint_sequence()

        if not self.buttons_created:
            self.notify_ready(delay=1.0)
        else:
            self.notify_ready(delay=0.3)

    def relayout(self, w, h):
        self._position_token_widget()
        self._position_list_button()
        self._update_button_position()

        if not self.buttons_created:
            return

        if self.is_spinning:
            for bg in (self.background_main, self.background_dark):
                if bg is not None and hasattr(bg, '_update_display'):
                    try:
                        bg._update_display()
                    except Exception:
                        pass
            return

        screen_width, screen_height = w, h
        min_side = min(screen_width, screen_height)

        fairy_size = int(min_side * self.FAIRY_DISK_COEFF)
        wheel_size = int(fairy_size * self.WHEEL_TO_FAIRY_COEFF)
        drum_size = int(wheel_size * self.DRUM_TO_WHEEL_COEFF)

        fairy_x = (screen_width - fairy_size) / 2
        fairy_y = (screen_height - fairy_size) / 2

        wheel_x = (screen_width - wheel_size) / 2
        wheel_y = (screen_height - wheel_size) / 2

        drum_x = (screen_width - drum_size) / 2
        drum_y = (screen_height - drum_size) / 2

        for bg in (self.background_main, self.background_dark):
            if bg is not None and hasattr(bg, '_update_display'):
                try:
                    bg._update_display()
                except Exception:
                    pass

        if self.fairy_drum_widget:
            self.fairy_drum_widget.size = (drum_size, drum_size)
            self.fairy_drum_widget.pos = (drum_x, drum_y)

        if self.wheel_lines_widget:
            self.wheel_lines_widget.size = (wheel_size, wheel_size)
            self.wheel_lines_widget.pos = (wheel_x, wheel_y)
            self.wheel_lines_widget.update_wheel()

        if self.fairy_disk_widget:
            self.fairy_disk_widget.size = (fairy_size, fairy_size)
            self.fairy_disk_widget.pos = (fairy_x, fairy_y)

        if self.hidden_spin_button:
            self.hidden_spin_button.size = (wheel_size, wheel_size)
            self.hidden_spin_button.pos = (wheel_x, wheel_y)

    def on_leave(self):
        print("\n🔴🔴🔴 [QUIZ-ON-LEAVE] Выход с экрана Quiz")

        self._cancel_hint_sequence()
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        self._leaving = True
        self._round_active = False
        self._kill_sounds()

        if self.background_return_timer:
            self.background_return_timer.cancel()
            self.background_return_timer = None

        if self.background_anim_main:
            self.background_anim_main.cancel(self.background_main)
            self.background_anim_main = None
        if self.background_anim_dark:
            self.background_anim_dark.cancel(self.background_dark)
            self.background_anim_dark = None

        if self.particle_system:
            self.particle_system.cleanup()
            if self.particle_system in self.layout.children:
                self.layout.remove_widget(self.particle_system)
            self.particle_system = None

        self._remove_token_widget()
        self._unbind_window_resize()

        super().on_leave()
        print("🔴🔴🔴 [QUIZ-ON-LEAVE] Конец\n")

    def _reorder_widgets_and_update(self, dt):
        if hasattr(self, 'layout') and self.layout:
            widgets_to_reorder = []

            for child in self.layout.children[:]:
                if child == self.back_button:
                    continue
                if child == self.background_main or child == self.background_dark:
                    continue
                elif child in [self.fairy_drum_widget, self.wheel_lines_widget,
                               self.fairy_disk_widget, self.list_button,
                               self.hidden_spin_button, self.particle_system]:
                    self.layout.remove_widget(child)
                    widgets_to_reorder.append(child)

            if self.fairy_drum_widget in widgets_to_reorder:
                self.layout.add_widget(self.fairy_drum_widget)
            if self.wheel_lines_widget in widgets_to_reorder:
                self.layout.add_widget(self.wheel_lines_widget)
            if self.fairy_disk_widget in widgets_to_reorder:
                self.layout.add_widget(self.fairy_disk_widget)
            if self.hidden_spin_button in widgets_to_reorder:
                self.layout.add_widget(self.hidden_spin_button)
            if self.list_button in widgets_to_reorder:
                self.layout.add_widget(self.list_button)
            if self.particle_system in widgets_to_reorder:
                self.layout.add_widget(self.particle_system)

            if self.token_widget and self.token_widget.parent:
                self.layout.remove_widget(self.token_widget)
                self.layout.add_widget(self.token_widget)
            if self.ad_button and self.ad_button.parent:
                self.layout.remove_widget(self.ad_button)
                self.layout.add_widget(self.ad_button)

            if self.hidden_spin_button and self.wheel_lines_widget:
                self.hidden_spin_button.size = self.wheel_lines_widget.size
                self.hidden_spin_button.pos = self.wheel_lines_widget.pos

            if self.wheel_lines_widget:
                self.wheel_lines_widget.update_wheel()

            self._raise_back_button()
            self._update_button_position()

            print("🔄 Виджеты переупорядочены и обновлены")

        if hasattr(self, 'wheel_lines_widget') and self.wheel_lines_widget is not None:
            if hasattr(self, 'template_manager'):
                saved_template = self.template_manager.load_selected_template()
                if saved_template and saved_template.get('sectors'):
                    self.current_template = saved_template
                    sectors = saved_template.get('sectors', [])
                    if sectors:
                        self.original_sectors = sectors.copy()
                        display_sectors = self.truncate_sectors(sectors)
                        self.wheel_lines_widget.sectors = display_sectors
                        self.wheel_lines_widget.update_wheel()
                        print(f"📋 Загружен сохраненный шаблон: {saved_template.get('name')}")

    def check_time_of_day(self):
        current_hour = datetime.datetime.now().hour
        self.is_night = current_hour >= 18 or current_hour < 6
        if self.DEBUG_MODE:
            self.log(f"🌓 Время суток: {'Ночь' if self.is_night else 'День'} ({current_hour}:00)")

    def create_ui_delayed(self, dt):
        if not self.buttons_created:
            self.create_ui()
            self.buttons_created = True

    def set_list_button_enabled(self, enabled):
        if self.list_button:
            self.list_button.disabled = not enabled
            if enabled:
                self.list_button.opacity = 1.0
            else:
                self.list_button.opacity = 0.5

    def open_templates(self, instance):
        if self.is_spinning:
            print("⛔ Вращение активно - кнопка списка заблокирована")
            return

        try:
            self.vibrate_short()
        except Exception:
            pass

        self.log("📋 Открытие шаблонов")

        current_id = None
        if self.current_template:
            current_id = self.current_template.get('id')

        popup = TemplatePopup(
            callback=self.on_template_loaded,
            current_template_id=current_id,
            screen=self,
        )
        popup.open()

    def on_template_loaded(self, template):
        self.log(f"📋 Шаблон загружен: {template.get('name')}")
        sectors = template.get('sectors', [])

        if sectors:
            self.original_sectors = sectors.copy()
            display_sectors = self.truncate_sectors(sectors)

            if self.wheel_lines_widget:
                self.wheel_lines_widget.sectors = display_sectors
                self.wheel_lines_widget.update_wheel()

            if hasattr(self, 'template_manager'):
                template_id = template.get('id')
                if template_id:
                    self.template_manager.save_selected_template(template_id)
                    self.current_template = template
                    print(f"💾 Сохранен выбранный шаблон: {template.get('name')}")

            self.log(f"✅ Колесо обновлено: {len(sectors)} секторов")

    def truncate_sectors(self, sectors):
        truncated = []
        for sector in sectors:
            if len(sector) > 9:
                if len(sector) <= 11:
                    truncated_text = sector[:5] + '..' + sector[-2:]
                else:
                    truncated_text = sector[:6] + '..' + sector[-2:]
                truncated.append(truncated_text)
            else:
                truncated.append(sector)
        return truncated

    def create_ui(self):
        self.check_time_of_day()

        for child in self.layout.children[:]:
            if child == self.back_button:
                continue
            if child in [self.fairy_drum_widget, self.wheel_lines_widget,
                         self.fairy_disk_widget, self.list_button,
                         self.hidden_spin_button, self.particle_system,
                         self.background_main, self.background_dark]:
                self.layout.remove_widget(child)

        screen_width = Window.width
        screen_height = Window.height

        self.log("=" * 60)
        self.log("📐 ИНФОРМАЦИЯ ОБ ЭКРАНЕ:")
        self.log(f"   screen_width:  {screen_width}")
        self.log(f"   screen_height: {screen_height}")
        self.log(f"   is_night:      {self.is_night}")
        self.log("=" * 60)

        time_suffix = 'night' if self.is_night else 'day'

        self.background_main = AdaptiveBackground(
            source=f'assets/backgrounds/{time_suffix}_bg.png'
        )
        self.background_main.opacity = 0
        self.layout.add_widget(self.background_main)

        self.background_dark = AdaptiveBackground(
            source=f'assets/backgrounds/{time_suffix}_dark_bg.png'
        )
        self.background_dark.opacity = 1
        self.layout.add_widget(self.background_dark)

        min_side = min(screen_width, screen_height)

        fairy_size = int(min_side * self.FAIRY_DISK_COEFF)
        wheel_size = int(fairy_size * self.WHEEL_TO_FAIRY_COEFF)
        drum_size = int(wheel_size * self.DRUM_TO_WHEEL_COEFF)

        self.log(f"📏 fairy_disk: {fairy_size}, wheel: {wheel_size}, drum: {drum_size}")

        fairy_x = (screen_width - fairy_size) / 2
        fairy_y = (screen_height - fairy_size) / 2

        wheel_x = (screen_width - wheel_size) / 2
        wheel_y = (screen_height - wheel_size) / 2

        drum_x = (screen_width - drum_size) / 2
        drum_y = (screen_height - drum_size) / 2

        self.fairy_drum_widget = RotatingImage(
            source='assets/images/fairy_drum.png',
            size_hint=(None, None),
            size=(drum_size, drum_size),
            pos=(drum_x, drum_y),
            rotation_angle=0
        )
        self.layout.add_widget(self.fairy_drum_widget)

        saved_template = None
        if hasattr(self, 'template_manager'):
            print(f"📋 [create_ui] вызов load_selected_template()")
            saved_template = self.template_manager.load_selected_template()
            print(f"📋 [create_ui] saved_template="
                  f"{saved_template.get('name') if saved_template else None!r}")

        if saved_template and saved_template.get('sectors'):
            initial_sectors = saved_template.get('sectors')
            self.current_template = saved_template
            print(f"📋 Используем сохраненный шаблон: {saved_template.get('name')}")
        else:
            initial_sectors = ["1", "2", "3", "4", "5", "6", "7", "8"]
            print("📋 Используем шаблон по умолчанию")

        self.original_sectors = initial_sectors.copy()
        display_sectors = self.truncate_sectors(initial_sectors)

        self.wheel_lines_widget = WheelWithLines(
            sectors=display_sectors,
            size_hint=(None, None),
            size=(wheel_size, wheel_size),
            pos=(wheel_x, wheel_y)
        )
        self.wheel_lines_widget.on_highlight_pulse = self._on_wheel_highlight_pulse
        self.layout.add_widget(self.wheel_lines_widget)
        Clock.schedule_once(lambda dt: self.wheel_lines_widget.update_wheel(), 0.05)
        self.wheel_container = self.wheel_lines_widget

        self.fairy_disk_widget = Image(
            source='assets/images/fairy_disk.png',
            allow_stretch=True,
            keep_ratio=True,
            size_hint=(None, None),
            size=(fairy_size, fairy_size),
            pos=(fairy_x, fairy_y)
        )
        self.layout.add_widget(self.fairy_disk_widget)

        self.hidden_spin_button = Button(
            size_hint=(None, None),
            size=(wheel_size, wheel_size),
            pos=(wheel_x, wheel_y),
            background_color=(0, 0, 0, 0),
            background_normal='',
            color=(0, 0, 0, 0),
            text='',
            opacity=0
        )
        self.hidden_spin_button.bind(on_press=self.spin_wheel)
        self.layout.add_widget(self.hidden_spin_button)

        self.list_button = ImageButton(
            source='assets/images/buttons/Fairy_list_button.png',
            size_hint=(None, None),
            size=(1, 1),
            pos=(0, 0),
            allow_stretch=True,
            keep_ratio=True
        )
        self.list_button.bind(on_press=self.open_templates)
        self.layout.add_widget(self.list_button)
        self._position_list_button()

        self.particle_system = ParticleSystem(num_particles=25)
        self.layout.add_widget(self.particle_system)

        self._raise_back_button()
        self._update_button_position()

        if self.token_widget and self.token_widget.parent:
            self.layout.remove_widget(self.token_widget)
            self.layout.add_widget(self.token_widget)
        elif self.token_widget is not None:
            self.layout.add_widget(self.token_widget)
        if self.ad_button and self.ad_button.parent:
            self.layout.remove_widget(self.ad_button)
            self.layout.add_widget(self.ad_button)
        elif self.ad_button is not None:
            self.layout.add_widget(self.ad_button)

        self.wheel_lines_widget.on_complete_callback = self.on_spin_complete

        self.log("✅ UI СОЗДАН")
        self.log("=" * 60)

    def _on_wheel_highlight_pulse(self, initial=False):
        try:
            self.vibrate_medium()
        except Exception:
            pass

    def spin_wheel(self, instance):
        # ✅ Если подсказка висит — скрываем её перед вращением
        self._cancel_hint_sequence()
        self.hide_hint(instant=True)

        if self.wheel_lines_widget and not self.wheel_lines_widget.is_spinning:
            if not self._can_spin():
                print("🚫 [QuizScreen] недостаточно жетонов для запуска")
                self._flash_token_counter()
                return

            if not self._spend_spin_cost():
                print("🚫 [QuizScreen] не удалось списать жетон")
                self._flash_token_counter()
                return

            try:
                self.vibrate_long()
            except Exception:
                pass

            self.is_spinning = True
            self._round_active = True
            self.set_list_button_enabled(False)
            self._sync_ad_button_state()

            self.spin_start_time = datetime.datetime.now()
            spin_duration = 6.0

            if self.background_return_timer:
                self.background_return_timer.cancel()
                self.background_return_timer = None

            if self.particle_system:
                self.particle_system.set_glow_mode(True)

            if self.rotate_sound and not self.sound_manager.is_muted():
                if self.volume_anim:
                    self.volume_anim.cancel(self)
                    self.volume_anim = None

                self.rotate_sound.volume = self.ROTATE_SOUND_VOLUME_COEFF
                self._rotate_sound_volume = self.ROTATE_SOUND_VOLUME_COEFF

                self.rotate_sound.stop()
                self.rotate_sound.play()
                print(f"🔊 Звук вращения запущен (volume={self.ROTATE_SOUND_VOLUME_COEFF})")
                self._fade_out_volume(spin_duration)

            self.log("=" * 60)
            self.log("🎡 ЗАПУСК ВРАЩЕНИЯ")
            self.log(f"   Длительность: {spin_duration}с")

            self.animate_background_forward(duration=spin_duration)

            self.wheel_lines_widget.spin(duration=spin_duration, slowdown_factor=0.7)

            if self.fairy_drum_widget:
                extra_rotation = random.randint(0, 360)
                target_angle = self.fairy_drum_widget.rotation_angle + (random.randint(3, 8) * 360) + extra_rotation

                total_rotation = target_angle - self.fairy_drum_widget.rotation_angle
                slowdown_start_angle = self.fairy_drum_widget.rotation_angle + total_rotation * 0.85

                anim1 = Animation(
                    rotation_angle=slowdown_start_angle,
                    duration=spin_duration * 0.7,
                    transition='linear'
                )

                anim2 = Animation(
                    rotation_angle=target_angle,
                    duration=spin_duration * 0.3,
                    transition='out_quad'
                )

                anim1.bind(on_complete=lambda *args: anim2.start(self.fairy_drum_widget))
                anim1.start(self.fairy_drum_widget)

    def on_spin_complete(self):
        self.is_spinning = False
        self._round_active = False
        self.set_list_button_enabled(True)
        self._sync_ad_button_state()

        try:
            self.vibrate_medium()
        except Exception:
            pass

        if self.rotate_sound:
            self.rotate_sound.stop()
            self.rotate_sound.volume = 0.0
            self._rotate_sound_volume = 0.0

        if self.wheel_lines_widget:
            winner_index, winner_text = self.wheel_lines_widget.get_winner()
            if winner_text:
                if self.original_sectors and winner_index < len(self.original_sectors):
                    original_winner = self.original_sectors[winner_index]
                    self.log(f"🏆 ПОБЕДИТЕЛЬ: {original_winner} (сектор {winner_index + 1})")
                else:
                    self.log(f"🏆 ПОБЕДИТЕЛЬ: {winner_text} (сектор {winner_index + 1})")

                if self.wheel_lines_widget:
                    self.wheel_lines_widget.highlight_winner(winner_index, duration=2.0, pulses=3)

        if self.particle_system:
            self.particle_system.set_glow_mode(False)

        self._crystal_sound_event = Clock.schedule_once(self._play_crystal_sound, 0.5)

        if self.background_return_timer:
            self.background_return_timer.cancel()

        self.background_return_timer = Clock.schedule_once(
            self._return_background, 1.0
        )
        self._return_bg_event = self.background_return_timer

    def _return_background(self, dt):
        self.background_return_timer = None
        self._return_bg_event = None
        self.animate_background_backward(duration=2.5)

    def animate_background_forward(self, duration=3.0):
        if not self.background_main or not self.background_dark:
            return

        if self.background_anim_main:
            self.background_anim_main.cancel(self.background_main)
            self.background_anim_main = None
        if self.background_anim_dark:
            self.background_anim_dark.cancel(self.background_dark)
            self.background_anim_dark = None

        self.background_anim_main = Animation(opacity=1, duration=duration, transition='in_out_quad')
        self.background_anim_dark = Animation(opacity=0, duration=duration, transition='in_out_quad')

        self.background_anim_main.start(self.background_main)
        self.background_anim_dark.start(self.background_dark)

        self.background_is_forward = True
        self.log(f"🎬 АНИМАЦИЯ ФОНА ВПЕРЕД ({duration}с)")

    def animate_background_backward(self, duration=2.5):
        if not self.background_main or not self.background_dark:
            return

        if self.background_anim_main:
            self.background_anim_main.cancel(self.background_main)
            self.background_anim_main = None
        if self.background_anim_dark:
            self.background_anim_dark.cancel(self.background_dark)
            self.background_anim_dark = None

        self.background_anim_main = Animation(opacity=0, duration=duration, transition='out_quad')
        self.background_anim_dark = Animation(opacity=1, duration=duration, transition='out_quad')

        self.background_anim_main.start(self.background_main)
        self.background_anim_dark.start(self.background_dark)

        self.background_is_forward = False
        self.log(f"🎬 АНИМАЦИЯ ФОНА НАЗАД ({duration}с)")

    def go_to_menu(self, instance=None):
        print("\n🚪🚪🚪 [QUIZ-GO-TO-MENU] Кнопка Back to menu нажата")

        self._cancel_hint_sequence()
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        self._leaving = True
        self._round_active = False
        self._kill_sounds()

        if self.background_return_timer:
            self.background_return_timer.cancel()
            self.background_return_timer = None
        self._return_bg_event = None

        if self.particle_system:
            self.particle_system.cleanup()

        self._remove_token_widget()
        self._unbind_window_resize()

        from fade_overlay import ScreenFader

        super().go_to_menu()

        delay = ScreenFader.FADE_IN_DURATION + 0.02   # 0.32 с
        Clock.schedule_once(lambda dt: self.set_portrait(), delay)

        print("🚪🚪🚪 [QUIZ-GO-TO-MENU] Конец\n")