from kivy.uix.image import Image
from kivy.uix.widget import Widget
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.app import App
from kivy.properties import (
    NumericProperty,
    BooleanProperty,
    ColorProperty,
    ListProperty,
    StringProperty,
)
from kivy.core.window import Window
from kivy.core.image import Image as CoreImage
from kivy.core.audio import SoundLoader
from kivy.graphics import (
    Color,
    Ellipse,
    Rectangle,
    Line,
    PushMatrix,
    PopMatrix,
    Rotate,
    Translate,
    Scale,
)
from kivy.graphics.texture import Texture
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.image import Image as KivyImage
from kivy.utils import platform
from kivy.logger import Logger
from PIL import Image as PILImage
import random
import os
import math
import time

from screens.base_game_screen import BaseGameScreen
from components.token_widget import TokenWidget
from components.ad_button import AdButton
from lucky_token import LuckyToken

DEBUG_TOKEN_WIDGET = False
DEBUG_BORDERS = False
DEBUG_ELLIPSE_OVERLAY = False


class _EllipseDebugOverlay(Widget):
    """Отладочная подсветка эллипса орбиты монеты и его центра."""

    def __init__(self, screen_ref, **kwargs):
        super().__init__(**kwargs)
        self._screen = screen_ref
        self.size_hint = (1, 1)
        self.pos_hint = {'x': 0, 'y': 0}
        self.bind(pos=self.redraw, size=self.redraw)

    def redraw(self, *args):
        self.canvas.clear()
        if not DEBUG_ELLIPSE_OVERLAY or not self._screen:
            return
        w = self.width if self.width > 1 else Window.width
        h = self.height if self.height > 1 else Window.height
        if w <= 1 or h <= 1:
            return

        cx = w * self._screen.center_pos_x
        cy = h * self._screen.center_pos_y
        rx = w * self._screen.ellipse_radius_x
        ry = h * self._screen.ellipse_radius_y

        with self.canvas:
            Color(0.1, 0.95, 1.0, 0.85)
            Line(ellipse=(cx - rx, cy - ry, rx * 2, ry * 2), width=2)

            Color(0.1, 0.95, 1.0, 0.35)
            Line(points=[cx - rx, cy, cx + rx, cy], width=1)
            Line(points=[cx, cy - ry, cx, cy + ry], width=1)

            r_dot = max(6.0, min(w, h) * 0.015)
            Color(1.0, 0.25, 0.2, 0.35)
            Ellipse(pos=(cx - r_dot * 1.8, cy - r_dot * 1.8), size=(r_dot * 3.6, r_dot * 3.6))

            Color(1.0, 0.2, 0.15, 1.0)
            Ellipse(pos=(cx - r_dot, cy - r_dot), size=(r_dot * 2, r_dot * 2))

    def on_touch_down(self, touch):
        return False


class _ExitFadeOverlay(Widget):
    """Полноэкранный слой затемнения при выходе из экрана и плавного ухода в меню."""

    fade_alpha = NumericProperty(0.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (1, 1)
        self.pos_hint = {'x': 0, 'y': 0}
        self.bind(pos=self._redraw, size=self._redraw, fade_alpha=self._redraw)
        self._redraw()

    def _redraw(self, *args):
        self.canvas.clear()
        a = max(0.0, min(1.0, float(self.fade_alpha)))
        if a <= 0.0:
            return
        with self.canvas:
            Color(0.0, 0.0, 0.0, a)
            Rectangle(pos=self.pos, size=self.size)

    def on_touch_down(self, touch):
        return max(0.0, min(1.0, float(self.fade_alpha))) > 0.01


# ==================== ДЕТИ КОНТЕЙНЕРА ====================

class CoinSprite(Widget):
    """Спрайт-виджет монеты. Показывает ОДИН кадр из одного из двух
    спрайт-листов. Координаты кадра задаются через (row, col).
    Умеет анимировать переход: сдвиг по X и Y, масштаб, прозрачность."""

    frame_width = NumericProperty(128)
    frame_height = NumericProperty(128)
    cols = NumericProperty(12)
    rows = NumericProperty(9)

    sheet1_source = StringProperty('assets/sprites/coin_spritesheet_1.png')
    sheet2_source = StringProperty('assets/sprites/coin_spritesheet_2.png')

    sheet1_row = NumericProperty(0)
    sheet1_col = NumericProperty(0)

    sheet2_row = NumericProperty(0)
    sheet2_col = NumericProperty(0)

    active_sheet = NumericProperty(1)

    image_rotation = NumericProperty(0)

    slide_offset_x = NumericProperty(0.0)
    slide_offset_y = NumericProperty(0.0)
    slide_scale = NumericProperty(1.0)
    slide_opacity = NumericProperty(1.0)

    pulse_scale = NumericProperty(1.0)
    darken = NumericProperty(0.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self._texture = None
        self._sheet_cache = {1: [], 2: []}

        self.bind(
            pos=self._redraw,
            size=self._redraw,
            center=self._redraw,
            sheet1_source=self._reload_sheet1,
            sheet2_source=self._reload_sheet2,
            active_sheet=self._apply_frame,
            sheet1_row=self._apply_frame,
            sheet1_col=self._apply_frame,
            sheet2_row=self._apply_frame,
            sheet2_col=self._apply_frame,
            image_rotation=self._reload_all,
            slide_offset_x=self._redraw,
            slide_offset_y=self._redraw,
            slide_scale=self._redraw,
            slide_opacity=self._redraw,
            pulse_scale=self._redraw,
            darken=self._redraw,
        )

        self._load_sheet(1)
        self._load_sheet(2)

    def _load_sheet(self, sheet_index):
        source = self.sheet1_source if sheet_index == 1 else self.sheet2_source
        if not source or not os.path.exists(source):
            print(f"=== CoinSprite: sheet{sheet_index} не найден: {source}")
            self._sheet_cache[sheet_index] = []
            return
        try:
            img = PILImage.open(source).convert('RGBA')
            tex_w, tex_h = img.size
            frame_w = min(self.frame_width, tex_w // self.cols)
            frame_h = min(self.frame_height, tex_h // self.rows)

            frames = []
            total = self.cols * self.rows
            for idx in range(total):
                row = idx // self.cols
                col = idx % self.cols

                left = col * frame_w
                upper = tex_h - (row + 1) * frame_h
                right = left + frame_w
                lower = upper + frame_h

                crop = img.crop((left, upper, right, lower))
                crop = crop.transpose(PILImage.FLIP_TOP_BOTTOM)

                if self.image_rotation:
                    crop = crop.rotate(-self.image_rotation, expand=True)

                tex = Texture.create(size=crop.size, colorfmt='rgba')
                tex.blit_buffer(crop.tobytes(), colorfmt='rgba', bufferfmt='ubyte')
                tex.mag_filter = 'linear'
                tex.min_filter = 'linear'
                frames.append(tex)

            self._sheet_cache[sheet_index] = frames
            print(f"=== CoinSprite: sheet{sheet_index} нарезан, "
                  f"кадров={len(frames)} rot={self.image_rotation}")
        except Exception as e:
            print(f"=== CoinSprite: ошибка загрузки sheet{sheet_index}: {e}")
            self._sheet_cache[sheet_index] = []

        if sheet_index == self.active_sheet:
            self._apply_frame()

    def _reload_sheet1(self, *args):
        self._load_sheet(1)

    def _reload_sheet2(self, *args):
        self._load_sheet(2)

    def _reload_all(self, *args):
        self._load_sheet(1)
        self._load_sheet(2)

    def _frame_index_for_sheet(self, sheet):
        if sheet == 1:
            row, col = int(self.sheet1_row), int(self.sheet1_col)
        else:
            row, col = int(self.sheet2_row), int(self.sheet2_col)
        row = max(0, min(row, self.rows - 1))
        col = max(0, min(col, self.cols - 1))
        return row * self.cols + col

    def _apply_frame(self, *args):
        sheet = self.active_sheet
        frames = self._sheet_cache.get(sheet, [])
        if not frames:
            self._texture = None
            self._redraw()
            return
        idx = self._frame_index_for_sheet(sheet)
        if idx >= len(frames):
            idx = len(frames) - 1
        self._texture = frames[idx]
        self._redraw()

    def show_sheet1_frame(self):
        self.active_sheet = 1

    def show_sheet2_frame(self):
        self.active_sheet = 2

    def _redraw(self, *args):
        self.canvas.clear()
        if self.width <= 0 or self.height <= 0:
            return

        ps = max(0.01, self.pulse_scale) * max(0.01, self.slide_scale)
        draw_w = self.width * ps
        draw_h = self.height * ps

        draw_cx = self.center_x + self.slide_offset_x
        draw_cy = self.center_y + self.slide_offset_y

        draw_x = draw_cx - draw_w / 2
        draw_y = draw_cy - draw_h / 2

        brightness = 1.0
        final_op = max(0.0, min(1.0, self.slide_opacity))
        img_color = (brightness, brightness, brightness, final_op)

        with self.canvas:
            if self._texture is not None:
                Color(*img_color)
                Rectangle(pos=(draw_x, draw_y), size=(draw_w, draw_h),
                          texture=self._texture)
            else:
                Color(0.2, 0.6, 1, final_op)
                Rectangle(pos=(draw_x, draw_y), size=(draw_w, draw_h))

    def cleanup(self):
        self._sheet_cache = {1: [], 2: []}
        self._texture = None
        self.canvas.clear()


class ButtonSprite(ButtonBehavior, Widget):
    """Кнопка-треугольник. Генерирует on_press/on_release.
    Умеет анимировать прозрачность (opacity) при блокировке.
    Играет звук Schpun.ogg при нажатии."""

    source = StringProperty('')
    mirrored = BooleanProperty(False)
    flip_vertical = BooleanProperty(False)
    image_rotation = NumericProperty(0)

    opacity = NumericProperty(1.0)

    click_sound_path = StringProperty('assets/sounds/Schpun.ogg')
    click_volume = NumericProperty(0.6)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self._texture = None

        self.click_sound = None
        self._load_click_sound()

        self.bind(
            source=self._load_texture,
            pos=self._redraw,
            size=self._redraw,
            opacity=self._redraw,
            mirrored=self._load_texture,
            flip_vertical=self._load_texture,
            image_rotation=self._load_texture,
        )

        if self.source:
            self._load_texture()

        self.bind(on_press=self._play_click_sound)

    def _load_click_sound(self):
        if os.path.exists(self.click_sound_path):
            self.click_sound = SoundLoader.load(self.click_sound_path)
            if self.click_sound:
                self.click_sound.volume = self.click_volume
                print(f"=== ButtonSprite: загружен звук "
                      f"{os.path.basename(self.click_sound_path)}")

    def _play_click_sound(self, *args):
        if not self.click_sound:
            return
        try:
            from sound_manager import SoundManager
            if SoundManager().is_muted():
                return
        except Exception:
            pass

        try:
            if self.click_sound.state == 'play':
                self.click_sound.stop()
            self.click_sound.play()
        except Exception:
            pass

    def _load_texture(self, *args):
        if not self.source or not os.path.exists(self.source):
            print(f"=== ButtonSprite: источник не найден: {self.source}")
            return
        try:
            img = PILImage.open(self.source).convert('RGBA')
            if self.image_rotation:
                img = img.rotate(-self.image_rotation, expand=True)
            img = img.transpose(PILImage.FLIP_TOP_BOTTOM)
            if self.mirrored:
                img = img.transpose(PILImage.FLIP_LEFT_RIGHT)
            if self.flip_vertical:
                img = img.transpose(PILImage.FLIP_TOP_BOTTOM)

            self._texture = Texture.create(size=img.size, colorfmt='rgba')
            self._texture.blit_buffer(img.tobytes(), colorfmt='rgba', bufferfmt='ubyte')
            self._texture.mag_filter = 'linear'
            self._texture.min_filter = 'linear'
            print(f"=== ButtonSprite: загружено "
                  f"{os.path.basename(self.source)} rot={self.image_rotation}")
            self._redraw()
        except Exception as e:
            print(f"=== ButtonSprite: ошибка загрузки {e}")

    def _redraw(self, *args):
        self.canvas.clear()
        if self.width <= 0 or self.height <= 0:
            return
        op = max(0.0, min(1.0, self.opacity))
        with self.canvas:
            if self._texture is not None:
                Color(1, 1, 1, op)
                Rectangle(pos=self.pos, size=self.size, texture=self._texture)
            else:
                Color(1, 0.5, 0, op)
                Rectangle(pos=self.pos, size=self.size)

    def cleanup(self):
        self._texture = None
        self.canvas.clear()


# ==================== КОНТЕЙНЕР ====================

class DebugOverlay(Widget):
    """Контейнер с монетой и двумя кнопками."""

    buttons_blocked = BooleanProperty(False)
    blocked_opacity = NumericProperty(0.35)
    unblocked_opacity = NumericProperty(1.0)
    block_fade_duration = NumericProperty(0.2)

    coin_size_coef = NumericProperty(0.6)
    button_size_coef = NumericProperty(0.18)
    button_margin_coef = NumericProperty(0.06)
    button_image_rotation = NumericProperty(-90)

    coin_image_rotation = NumericProperty(90)

    slide_duration = NumericProperty(0.28)
    slide_distance_coef = NumericProperty(1.2)
    slide_min_scale = NumericProperty(0.3)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._transitioning = False
        self._on_bet_changed_cb = None

        self.coin_sprite_a = CoinSprite(
            frame_width=128, frame_height=128,
            cols=12, rows=9,
            sheet1_source='assets/sprites/coin_spritesheet_1.png',
            sheet2_source='assets/sprites/coin_spritesheet_2.png',
            sheet1_row=0, sheet1_col=0,
            sheet2_row=0, sheet2_col=0,
            active_sheet=1,
            image_rotation=self.coin_image_rotation,
        )
        self.coin_sprite_b = CoinSprite(
            frame_width=128, frame_height=128,
            cols=12, rows=9,
            sheet1_source='assets/sprites/coin_spritesheet_1.png',
            sheet2_source='assets/sprites/coin_spritesheet_2.png',
            sheet1_row=0, sheet1_col=0,
            sheet2_row=0, sheet2_col=0,
            active_sheet=2,
            image_rotation=self.coin_image_rotation,
        )
        self.coin_sprite_b.slide_opacity = 0.0

        self.coin_sprite = self.coin_sprite_a
        self._inactive_sprite = self.coin_sprite_b

        self.top_button_sprite = ButtonSprite(
            source='assets/images/buttons/triangle_button.png',
            mirrored=False,
            flip_vertical=False,
            image_rotation=self.button_image_rotation,
        )

        self.bottom_button_sprite = ButtonSprite(
            source='assets/images/buttons/triangle_button.png',
            mirrored=True,
            flip_vertical=True,
            image_rotation=self.button_image_rotation,
        )

        self.add_widget(self.coin_sprite_a)
        self.add_widget(self.coin_sprite_b)
        self.add_widget(self.top_button_sprite)
        self.add_widget(self.bottom_button_sprite)

        self.top_button_sprite.bind(on_press=self._on_top_button_press)
        self.bottom_button_sprite.bind(on_press=self._on_bottom_button_press)

        self.bind(
            pos=self._on_geometry_changed,
            size=self._on_geometry_changed,
            coin_size_coef=self._on_geometry_changed,
            button_size_coef=self._on_geometry_changed,
            button_margin_coef=self._on_geometry_changed,
            button_image_rotation=self._on_button_rotation_changed,
            coin_image_rotation=self._on_coin_rotation_changed,
        )

        self._on_geometry_changed()
        for cs in (self.coin_sprite_a, self.coin_sprite_b):
            if cs:
                cs._apply_frame()

    def set_bet_callback(self, cb):
        self._on_bet_changed_cb = cb

    def _notify_bet_changed(self, sheet=None):
        if sheet is None:
            sheet = self.coin_sprite.active_sheet
        if self._on_bet_changed_cb:
            try:
                self._on_bet_changed_cb(sheet)
            except Exception:
                pass

    def get_active_sheet(self):
        return self.coin_sprite.active_sheet

    def block_buttons(self):
        self.buttons_blocked = True
        for btn in (self.top_button_sprite, self.bottom_button_sprite):
            if not btn:
                continue
            Animation.cancel_all(btn, 'opacity')
            Animation(
                opacity=self.blocked_opacity,
                duration=self.block_fade_duration,
                t='out_quad'
            ).start(btn)
            btn.disabled = True

    def unblock_buttons(self):
        self.buttons_blocked = False
        for btn in (self.top_button_sprite, self.bottom_button_sprite):
            if not btn:
                continue
            Animation.cancel_all(btn, 'opacity')
            Animation(
                opacity=self.unblocked_opacity,
                duration=self.block_fade_duration,
                t='out_quad'
            ).start(btn)
            btn.disabled = False

    def _on_top_button_press(self, *args):
        if self.buttons_blocked:
            return
        target = self._opposite_sheet_of_active()
        self._notify_bet_changed(target)
        self._start_slide_transition(target_sheet=target, direction=+1)

    def _on_bottom_button_press(self, *args):
        if self.buttons_blocked:
            return
        target = self._opposite_sheet_of_active()
        self._notify_bet_changed(target)
        self._start_slide_transition(target_sheet=target, direction=-1)

    def _opposite_sheet_of_active(self):
        return 2 if self.coin_sprite.active_sheet == 1 else 1

    def _start_slide_transition(self, target_sheet, direction):
        if self._transitioning:
            return
        self._transitioning = True

        old_img = self.coin_sprite
        new_img = self._inactive_sprite

        dist = self.width * self.slide_distance_coef

        new_img.active_sheet = target_sheet
        new_img.sheet1_row = old_img.sheet1_row
        new_img.sheet1_col = old_img.sheet1_col
        new_img.sheet2_row = old_img.sheet2_row
        new_img.sheet2_col = old_img.sheet2_col
        new_img.image_rotation = self.coin_image_rotation
        new_img._apply_frame()

        new_img.slide_offset_x = -direction * dist
        new_img.slide_offset_y = 0.0
        new_img.slide_scale = self.slide_min_scale
        new_img.slide_opacity = 0.0
        new_img.pulse_scale = 1.0
        new_img.darken = 0.0
        new_img._redraw()

        old_img.slide_offset_x = 0.0
        old_img.slide_offset_y = 0.0
        old_img.slide_scale = 1.0
        old_img.slide_opacity = 1.0
        old_img.pulse_scale = 1.0
        old_img.darken = 0.0
        old_img._redraw()

        out_anim = Animation(
            slide_offset_x=direction * dist,
            slide_offset_y=0.0,
            slide_scale=self.slide_min_scale,
            slide_opacity=0.0,
            duration=self.slide_duration,
            t='in_quad',
        )
        in_anim = Animation(
            slide_offset_x=0.0,
            slide_offset_y=0.0,
            slide_scale=1.0,
            slide_opacity=1.0,
            duration=self.slide_duration,
            t='out_quad',
        )

        finished = {'out': False, 'in': False}

        def on_out_done(*args):
            finished['out'] = True
            self._check_slide_finished(finished)

        def on_in_done(*args):
            finished['in'] = True
            self._check_slide_finished(finished)

        out_anim.bind(on_complete=on_out_done)
        in_anim.bind(on_complete=on_in_done)

        out_anim.start(old_img)
        in_anim.start(new_img)

    def _check_slide_finished(self, finished):
        if not (finished['out'] and finished['in']):
            return

        old_img = self.coin_sprite
        new_img = self._inactive_sprite

        old_img.slide_offset_x = 0.0
        old_img.slide_offset_y = 0.0
        old_img.slide_scale = 1.0
        old_img.slide_opacity = 0.0
        old_img.pulse_scale = 1.0
        old_img.darken = 0.0
        old_img._redraw()

        new_img.slide_offset_x = 0.0
        new_img.slide_offset_y = 0.0
        new_img.slide_scale = 1.0
        new_img.slide_opacity = 1.0
        new_img.pulse_scale = 1.0
        new_img.darken = 0.0
        new_img._redraw()

        self.coin_sprite = new_img
        self._inactive_sprite = old_img

        self._transitioning = False

    def _on_button_rotation_changed(self, *args):
        if self.top_button_sprite:
            self.top_button_sprite.image_rotation = self.button_image_rotation
        if self.bottom_button_sprite:
            self.bottom_button_sprite.image_rotation = self.button_image_rotation

    def _on_coin_rotation_changed(self, *args):
        for cs in (self.coin_sprite_a, self.coin_sprite_b):
            if cs:
                cs.image_rotation = self.coin_image_rotation

    def _on_geometry_changed(self, *args):
        self.update_layout()
        for cs in (self.coin_sprite_a, self.coin_sprite_b):
            if cs:
                cs._apply_frame()

    def update_layout(self):
        if self.width <= 0 or self.height <= 0:
            return
        min_dim = min(self.width, self.height)
        cx = self.center_x
        cy = self.center_y

        coin_size = min_dim * self.coin_size_coef
        for cs in (self.coin_sprite_a, self.coin_sprite_b):
            cs.size = (coin_size, coin_size)
            cs.center = (cx, cy)

        btn_size = min_dim * self.button_size_coef
        margin = min_dim * self.button_margin_coef

        self.top_button_sprite.size = (btn_size, btn_size)
        self.top_button_sprite.center = (self.right - margin - btn_size / 2, cy)

        self.bottom_button_sprite.size = (btn_size, btn_size)
        self.bottom_button_sprite.center = (self.x + margin + btn_size / 2, cy)

    def cleanup(self):
        for cs in (self.coin_sprite_a, self.coin_sprite_b):
            if cs:
                Animation.cancel_all(cs)
                cs.cleanup()
        for btn in (self.top_button_sprite, self.bottom_button_sprite):
            if btn:
                Animation.cancel_all(btn)
                btn.cleanup()
        self.coin_sprite = None
        self._inactive_sprite = None
        self.canvas.clear()


# ==================== ОСТАЛЬНЫЕ КЛАССЫ ====================

class AdaptiveBackground(Image):
    def __init__(self, source='', **kwargs):
        super().__init__(**kwargs)
        self.source = source
        self.allow_stretch = True
        self.keep_ratio = False
        self.size_hint = (1, 1)
        self.pos_hint = {'x': 0, 'y': 0}

    def cleanup(self):
        Animation.cancel_all(self)
        self.texture = None
        self.source = ''
        self.canvas.clear()


class DustParticle(Widget):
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
            random.uniform(0.8, 1.0),
            random.uniform(0.5, 0.8),
            random.uniform(0.2, 0.4),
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


class FullScreenTouchArea(Widget):
    is_enabled = BooleanProperty(False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (1, 1)
        self.pos_hint = {'x': 0, 'y': 0}

    def on_touch_down(self, touch):
        if self.is_enabled and self.collide_point(*touch.pos):
            return True
        return super().on_touch_down(touch)


class TouchArea(Widget):
    is_enabled = BooleanProperty(True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def on_touch_down(self, touch):
        return super().on_touch_down(touch)


class SpritesheetCoin(Image):
    """Монета из спрайт-листа 12x9 (108 кадров) — для игровой монеты.
    Включены мипмапы для более гладкого уменьшения текстуры."""

    current_frame = NumericProperty(0)
    is_animating = BooleanProperty(False)
    frames = ListProperty([])
    rotation_angle = NumericProperty(0)
    coin_mirror = NumericProperty(1)
    animation_range = ListProperty([0, 11])
    ellipse_offset_x = NumericProperty(0)
    ellipse_offset_y = NumericProperty(0)
    extra_offset_x = NumericProperty(0)
    extra_offset_y = NumericProperty(0)
    shadow_offset_x = NumericProperty(0)
    shadow_offset_y = NumericProperty(0)
    shadow_scale_y = NumericProperty(1)
    shadow_alpha = NumericProperty(0.6)
    frame_step = NumericProperty(1)
    spiral_factor = NumericProperty(1.0)
    coin_opacity = NumericProperty(1.0)
    current_spritesheet = StringProperty('')
    _updating = BooleanProperty(False)

    def __init__(self, spritesheet_paths=None, frame_width=64, frame_height=64,
                 cols=12, rows=9, total_frames=108, start_frame=0,
                 shadow_offset_x=0, shadow_offset_y=0,
                 shadow_scale_y=1.0, shadow_alpha=0.6, coin_opacity=1.0,
                 mipmap=True, **kwargs):
        super().__init__(mipmap=mipmap, **kwargs)

        self.frame_width = frame_width
        self.frame_height = frame_height
        self.cols = cols
        self.rows = rows
        self.total_frames = total_frames
        self.start_frame = start_frame
        self.anim_clock = None
        self.current_fps = 60
        self.spritesheet_paths = spritesheet_paths or {}
        self.frame_step = 1
        self.spiral_factor = 1.0
        self.coin_opacity = coin_opacity
        self.shadow_offset_x = shadow_offset_x
        self.shadow_offset_y = shadow_offset_y
        self.shadow_scale_y = shadow_scale_y
        self.shadow_alpha = shadow_alpha
        self.bind(texture=self._update_rotation)
        self.bind(pos=self._update_rotation, size=self._update_rotation)
        self.bind(rotation_angle=self._update_rotation)
        self.bind(ellipse_offset_x=self._update_position,
                  ellipse_offset_y=self._update_position,
                  extra_offset_x=self._update_position,
                  extra_offset_y=self._update_position)
        self.bind(coin_mirror=self._update_rotation)
        self.bind(spiral_factor=self._update_position)
        self.bind(coin_opacity=self._update_rotation)
        self.bind(shadow_offset_x=self._update_rotation,
                  shadow_offset_y=self._update_rotation,
                  shadow_scale_y=self._update_rotation,
                  shadow_alpha=self._update_rotation)

    def load_spritesheet(self, spritesheet_path):
        if not os.path.exists(spritesheet_path):
            return False
        try:
            img = CoreImage(spritesheet_path)
            texture = img.texture
            if not texture:
                return False
            tex_width, tex_height = texture.size
            frame_w = min(self.frame_width, tex_width // self.cols)
            frame_h = min(self.frame_height, tex_height // self.rows)
            frames = []
            for i in range(self.total_frames):
                row = i // self.cols
                col = i % self.cols
                x = col * frame_w
                y = (self.rows - 1 - row) * frame_h
                try:
                    frame = texture.get_region(x, y, frame_w, frame_h)
                    frame.mag_filter = 'linear'
                    frame.min_filter = 'linear_mipmap_linear'
                    frames.append(frame)
                except Exception:
                    pass
            self.frames = frames
            self.current_spritesheet = spritesheet_path
            if self.frames and 0 <= self.start_frame < len(self.frames):
                self.texture = self.frames[self.start_frame]
            return True
        except Exception:
            return False

    def set_animation_range(self, start_frame, end_frame):
        if not self.frames:
            return
        start_frame = max(0, min(start_frame, len(self.frames) - 1))
        end_frame = max(0, min(end_frame, len(self.frames) - 1))
        if start_frame > end_frame:
            start_frame, end_frame = end_frame, start_frame
        self.animation_range = [start_frame, end_frame]

    def _apply_mipmap_filter(self):
        tex = self.texture
        if tex:
            tex.mag_filter = 'linear'
            tex.min_filter = 'linear_mipmap_linear'

    def _update_rotation(self, *args):
        if not self.texture:
            return
        if self.width <= 0 or self.height <= 0:
            return
        if self._updating:
            return
        self._updating = True

        self._apply_mipmap_filter()

        center_x = self.x + self.width / 2
        center_y = self.y + self.height / 2

        if not hasattr(self, '_gfx_ready') or not self._gfx_ready:
            self.canvas.clear()
            with self.canvas:
                PushMatrix()
                self._shadow_translate_center = Translate(center_x, center_y)
                self._shadow_rotate = Rotate(angle=self.rotation_angle, origin=(0, 0))
                self._shadow_translate_offset = Translate(self.shadow_offset_x, self.shadow_offset_y)
                self._shadow_scale = Scale(1, -abs(self.shadow_scale_y), 1)
                self._shadow_translate_back = Translate(-center_x, -center_y)
                self._shadow_color = Color(0, 0, 0, self.shadow_alpha)
                self._shadow_rect = Rectangle(texture=self.texture, pos=self.pos, size=self.size)
                PopMatrix()

                PushMatrix()
                self._coin_translate_center = Translate(center_x, center_y)
                self._coin_scale = Scale(self.coin_mirror, 1, 1)
                self._coin_rotate = Rotate(angle=self.rotation_angle, origin=(0, 0))
                self._coin_translate_back = Translate(-center_x, -center_y)
                self._coin_color = Color(1.3, 1.3, 1.3, self.coin_opacity)
                self._coin_rect = Rectangle(texture=self.texture, pos=self.pos, size=self.size)
                PopMatrix()
            self._gfx_ready = True
        else:
            self._shadow_translate_center.x = center_x
            self._shadow_translate_center.y = center_y
            self._shadow_rotate.angle = self.rotation_angle
            self._shadow_translate_offset.x = self.shadow_offset_x
            self._shadow_translate_offset.y = self.shadow_offset_y
            self._shadow_scale.y = -abs(self.shadow_scale_y)
            self._shadow_translate_back.x = -center_x
            self._shadow_translate_back.y = -center_y
            self._shadow_color.a = self.shadow_alpha
            self._shadow_rect.texture = self.texture
            self._shadow_rect.pos = self.pos
            self._shadow_rect.size = self.size

            self._coin_translate_center.x = center_x
            self._coin_translate_center.y = center_y
            self._coin_scale.x = self.coin_mirror
            self._coin_rotate.angle = self.rotation_angle
            self._coin_translate_back.x = -center_x
            self._coin_translate_back.y = -center_y
            self._coin_color.a = self.coin_opacity
            self._coin_rect.texture = self.texture
            self._coin_rect.pos = self.pos
            self._coin_rect.size = self.size

        self._updating = False

    def _update_position(self, *args):
        base_center_x = 0.5
        base_center_y = 0.35
        current_offset_x = self.ellipse_offset_x * self.spiral_factor
        current_offset_y = self.ellipse_offset_y * self.spiral_factor
        self.pos_hint = {
            'center_x': base_center_x + current_offset_x + (self.extra_offset_x / Window.width),
            'center_y': base_center_y + current_offset_y + (self.extra_offset_y / Window.height)
        }
        self._update_rotation()

    def start_animation(self, fps=60, frame_step=1):
        if not self.frames or self.is_animating:
            return
        self.is_animating = True
        self.current_fps = fps
        self.frame_step = max(1, frame_step)
        self.current_frame = self.animation_range[0]
        self.frame_duration = 1.0 / fps
        if self.anim_clock:
            self.anim_clock.cancel()
        self.anim_clock = Clock.schedule_interval(self.next_frame, self.frame_duration)

    def next_frame(self, dt):
        if not self.is_animating or not self.frames:
            return
        next_frame = self.current_frame + self.frame_step
        if next_frame > self.animation_range[1]:
            range_size = self.animation_range[1] - self.animation_range[0] + 1
            next_frame = self.animation_range[0] + ((next_frame - self.animation_range[0]) % range_size)
        elif next_frame < self.animation_range[0]:
            range_size = self.animation_range[1] - self.animation_range[0] + 1
            next_frame = self.animation_range[1] - ((self.animation_range[1] - next_frame) % range_size)
        next_frame = max(self.animation_range[0], min(next_frame, self.animation_range[1]))
        self.current_frame = next_frame
        self.texture = self.frames[self.current_frame]

    def stop_animation(self):
        self.is_animating = False
        if self.anim_clock:
            self.anim_clock.cancel()
            self.anim_clock = None

    def set_result(self, result):
        if not self.frames:
            return
        self.stop_animation()
        frame_index = 107
        self.texture = self.frames[frame_index]
        self.canvas.clear()
        self._force_redraw()

    def _force_redraw(self):
        self._updating = False
        self._update_rotation()

    def reset_to_first_animation(self, start_frame=0):
        self.stop_animation()
        self.set_animation_range(0, min(11, len(self.frames) - 1))
        self.extra_offset_x = 0
        self.extra_offset_y = 0
        self.ellipse_offset_x = 0
        self.ellipse_offset_y = 0
        self.spiral_factor = 1.0
        self.coin_opacity = 1.0
        if 0 <= start_frame < len(self.frames):
            self.texture = self.frames[start_frame]
        self._update_rotation()

    def cleanup(self):
        self.stop_animation()
        self.frames = []
        self.texture = None
        self._gfx_ready = False
        self.canvas.clear()


class FinalSpritesheetCoin(Image):
    """Финальная монета — тоже с мипмапами."""

    current_frame = NumericProperty(0)
    is_animating = BooleanProperty(False)
    frames = ListProperty([])
    rotation_angle = NumericProperty(0)

    shadow_offset_x = NumericProperty(0)
    shadow_offset_y = NumericProperty(0)
    shadow_scale_y = NumericProperty(1)
    shadow_alpha = NumericProperty(0.6)
    coin_opacity = NumericProperty(1.0)

    _updating = BooleanProperty(False)

    def __init__(self, spritesheet_path, frame_width=128, frame_height=128,
                 cols=6, rows=6, total_frames=36, start_frame=0,
                 shadow_offset_x=0, shadow_offset_y=0,
                 shadow_scale_y=1.0, shadow_alpha=0.6, coin_opacity=1.0,
                 mipmap=True, **kwargs):
        super().__init__(mipmap=mipmap, **kwargs)

        self.frame_width = frame_width
        self.frame_height = frame_height
        self.cols = cols
        self.rows = rows
        self.total_frames = total_frames
        self.start_frame = start_frame
        self.anim_clock = None
        self.current_fps = 60
        self.shadow_offset_x = shadow_offset_x
        self.shadow_offset_y = shadow_offset_y
        self.shadow_scale_y = shadow_scale_y
        self.shadow_alpha = shadow_alpha
        self.coin_opacity = coin_opacity

        self.load_spritesheet(spritesheet_path)

        self.bind(texture=self._update_display)
        self.bind(pos=self._update_display, size=self._update_display)
        self.bind(shadow_offset_x=self._update_display,
                  shadow_offset_y=self._update_display,
                  shadow_scale_y=self._update_display,
                  shadow_alpha=self._update_display,
                  coin_opacity=self._update_display)

    def load_spritesheet(self, spritesheet_path):
        if not os.path.exists(spritesheet_path):
            return False
        try:
            img = CoreImage(spritesheet_path)
            texture = img.texture
            if not texture:
                return False
            tex_width, tex_height = texture.size
            frame_w = min(self.frame_width, tex_width // self.cols)
            frame_h = min(self.frame_height, tex_height // self.rows)
            frames = []
            for i in range(self.total_frames):
                row = i // self.cols
                col = i % self.cols
                x = col * frame_w
                y = (self.rows - 1 - row) * frame_h
                try:
                    frame = texture.get_region(x, y, frame_w, frame_h)
                    frame.mag_filter = 'linear'
                    frame.min_filter = 'linear_mipmap_linear'
                    frames.append(frame)
                except Exception:
                    pass
            self.frames = frames
            if self.frames and 0 <= self.start_frame < len(self.frames):
                self.texture = self.frames[self.start_frame]
            return True
        except Exception:
            return False

    def start_animation(self, fps=30, loop=False):
        if not self.frames or self.is_animating:
            return
        self.is_animating = True
        self.current_fps = fps
        self.current_frame = 0
        self.loop = loop
        self.frame_duration = 1.0 / fps
        if self.anim_clock:
            self.anim_clock.cancel()
        self.anim_clock = Clock.schedule_interval(self.next_frame, self.frame_duration)

    def next_frame(self, dt):
        if not self.is_animating or not self.frames:
            return
        next_frame = self.current_frame + 1
        if next_frame >= len(self.frames):
            if self.loop:
                next_frame = 0
            else:
                self.stop_animation()
                return
        self.current_frame = next_frame
        self.texture = self.frames[self.current_frame]
        self._update_display()

    def stop_animation(self):
        self.is_animating = False
        if self.anim_clock:
            self.anim_clock.cancel()
            self.anim_clock = None

    def _apply_mipmap_filter(self):
        tex = self.texture
        if tex:
            tex.mag_filter = 'linear'
            tex.min_filter = 'linear_mipmap_linear'

    def _update_display(self, *args):
        if not self.texture:
            return
        if self.width <= 0 or self.height <= 0:
            return
        if self._updating:
            return
        self._updating = True

        self._apply_mipmap_filter()

        self.canvas.clear()
        center_x = self.x + self.width / 2
        center_y = self.y + self.height / 2

        with self.canvas:
            PushMatrix()
            Translate(center_x, center_y)
            Rotate(angle=self.rotation_angle, origin=(0, 0))
            Translate(self.shadow_offset_x, self.shadow_offset_y)
            Scale(1, -abs(self.shadow_scale_y), 1)
            Translate(-center_x, -center_y)
            Color(0, 0, 0, self.shadow_alpha)
            Rectangle(texture=self.texture, pos=self.pos, size=self.size)
            PopMatrix()

            PushMatrix()
            Translate(center_x, center_y)
            Rotate(angle=self.rotation_angle, origin=(0, 0))
            Translate(-center_x, -center_y)
            Color(1.3, 1.3, 1.3, self.coin_opacity)
            Rectangle(texture=self.texture, pos=self.pos, size=self.size)
            PopMatrix()

        self._updating = False

    def cleanup(self):
        self.stop_animation()
        self.frames = []
        self.texture = None
        self.canvas.clear()


class CoinScreen(BaseGameScreen):
    """Игровой экран с монетой из спрайт-листов 12x9 (108 кадров)"""

    SCREEN_ORIENTATION_LANDSCAPE = 6
    SCREEN_ORIENTATION_PORTRAIT = 1

    SWIPE_THRESHOLD = 30
    TAP_MAX_DURATION = 1

    BG_DARK_TO_LIGHT_DURATION = 12.5
    BG_LIGHT_TO_DARK_DURATION = 1.5
    EXIT_FADE_IN_DURATION = 0.28
    EXIT_FADE_OUT_DURATION = 0.35

    TOKEN_SIZE_COEFF = 0.16
    TOKEN_CENTER_X_COEFF = 0.50
    TOKEN_CENTER_Y_COEFF = 0.90

    BACK_BTN_SIZE_COEFF = 0.1
    BACK_BTN_MARGIN_X_COEFF = 0.0875
    BACK_BTN_MARGIN_Y_COEFF = 0.0875

    DEBUG_OVERLAY_SIZE_HINT = (0.4, 0.4)
    DEBUG_OVERLAY_POS_HINT = {'center_x': 0.2, 'center_y': 0.8}

    BET_AMOUNT = 1
    WIN_PAYOUT = 2

    reward_rotation = 0
    AD_REWARD_AMOUNT = 10
    AD_REWARD_ANIM_DELAY = 0.5
    FORCED_AD_REWARD_AMOUNT = 0

    COIN_LAUNCH_THRESHOLD = 10
    FORCED_AD_COOLDOWN_SECONDS = 4 * 60  # 4 минуты (240 сек)

    reject_sound_path = StringProperty('assets/sounds/reject.ogg')

    HINT_TEXT = "Pick heads or tails and flip the coin"
    HINT_POS = {'center_x': 0.5, 'center_y': 0.5}
    HINT_ROTATION = 0
    HINT_VISIBLE_DURATION = 3.0
    HINT_FADE_IN = 0.4
    HINT_FADE_OUT = 0.4
    HINT_START_DELAY = 2.0
    HINT_FONT_SIZE_COEFF = 0.07
    HINT_FONT_SIZE_MIN = 14

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self.tokens = LuckyToken()
        self.token_widget = None
        self.ad_button = None
        self._ad_pulse_anim = None
        self._ad_base_size = None
        self._active_reward_rotates = []
        self._resize_bound = False
        self._layout_size_bound = False
        self._app_resume_bound = False
        self._exiting_to_menu = False
        self._exit_fade_overlay = None
        self._exit_fade_anim = None
        self._exit_fade_out_timer = None
        self._hint_delay_ev = None
        self._pending_reward_anim_ev = None
        self._pending_reward_anim_amount = 0

        self._coin_launches = 0
        self._last_ad_watched_time = None
        self._ads_watched_on_screen = 0
        self._reward_recorded_for_current_ad = False
        self._reward_earned_for_current_ad = False
        self._reward_earned_amount = 0

        self.debug_overlay = None
        self._ellipse_debug_overlay = None

        self.adaptive_background_dark = None
        self.adaptive_background_light = None
        self.adaptive_background = None

        self._bg_fade_anim_dark = None
        self._bg_fade_anim_light = None

        self.spritesheet_path_1 = 'assets/sprites/coin_spritesheet_1.png'
        self.spritesheet_path_2 = 'assets/sprites/coin_spritesheet_2.png'
        self.final_spritesheet_orel = 'assets/sprites/orel_spritesheet.png'
        self.final_spritesheet_reshka = 'assets/sprites/reshka_spritesheet.png'
        self.orel_image = 'assets/sprites/orel.png'
        self.reshka_image = 'assets/sprites/reshka.png'

        self.coin = None
        self.final_coin = None
        self.touch_area = None
        self.fullscreen_touch_area = None
        self.info_label = None
        self.stats_label = None
        self.flip_sound = None
        self.crystal_sound = None
        self.particle_system = None
        self.return_animation_active = False
        self.is_animating = False
        self.vibration_event = None
        self.vibration_event_pause = None

        self.current_side = 0
        self.total_flips = 0
        self.heads_count = 0
        self.tails_count = 0
        self.coin_start_frame = 0
        self.coin_start_side = 0

        self.coin_height = 55
        self.final_coin_size = 220
        self.initial_shadow_offset = -53.35
        self.current_shadow_offset = -53.35
        self.shadow_reduction_factor = 11

        self.ellipse_radius_x = 0.2
        self.ellipse_radius_y = 0.4
        self.start_offset_x = 0
        self.start_offset_y = -0.2

        self.final_offset_y_pixels = -18.15

        self.center_pos_x = 0.5
        self.center_pos_y = 0.35
        self.start_pos_x = self.center_pos_x
        self.start_pos_y = self.center_pos_y - self.ellipse_radius_y

        self.debug_mode = False
        self.rotation_direction = 1

        self._gesture_active = False
        self._gesture_start_pos = None
        self._gesture_start_time = 0
        self._gesture_swipe_handled = False
        self._window_gestures_bound = False

        self._bet_placed_this_round = False
        self._no_tokens_flash_shown = False
        self._player_bet_sheet = 1

        self._hint_shown_this_visit = False

        self.reject_sound = None
        self._load_reject_sound()

    # ==================== ПРИНУДИТЕЛЬНАЯ РЕКЛАМА ПО ЗАПУСКАМ МОНЕТЫ ====================

    def _should_show_forced_ad(self):
        """Проверяет условие принудительного показа рекламы после возврата монеты на старт.

        1) Если с момента входа на экран не просмотрено ни одной рекламы —
           ждём накопления 10 запусков/раундов монеты.
        2) Если реклама уже просматривалась — должно пройти > 4 минут с последнего
           просмотра И количество запусков должно превышать 10 раз.
        """
        if self._ads_watched_on_screen <= 0:
            return self._coin_launches >= self.COIN_LAUNCH_THRESHOLD

        if self._last_ad_watched_time is None:
            return False

        elapsed = time.monotonic() - self._last_ad_watched_time
        return (
            elapsed > self.FORCED_AD_COOLDOWN_SECONDS
            and self._coin_launches > self.COIN_LAUNCH_THRESHOLD
        )

    def _record_ad_watched(self):
        self._last_ad_watched_time = time.monotonic()
        self._ads_watched_on_screen += 1
        Logger.info(
            f"[COIN_DIAG] record_ad_watched: ads_on_screen={self._ads_watched_on_screen}, "
            f"last_time={self._last_ad_watched_time:.2f}"
        )

    def _on_forced_ad_reward(self, reward_type=None, reward_amount=None):
        """Вознаграждение за принудительную рекламу всегда равно 0."""
        self._record_ad_watched()
        Logger.info(
            f"[COIN_DIAG] forced_ad_reward: type={reward_type}, amt={reward_amount}, "
            f"granted={self.FORCED_AD_REWARD_AMOUNT}"
        )

    def _on_forced_ad_closed(self, earned):
        if earned:
            self._record_ad_watched()
        Logger.info(
            f"[COIN_DIAG] forced_ad_closed: earned={earned}, is_animating={self.is_animating}, "
            f"exiting={self._exiting_to_menu}"
        )
        self._restore_after_ad()

    def _maybe_trigger_forced_ad(self):
        """Вызывается после завершения движения монеты на стартовую позицию и её уменьшения."""
        if not self._should_show_forced_ad():
            return

        Logger.info(
            f"[COIN_DIAG] forced_ad_trigger: launches={self._coin_launches}, "
            f"ads_on_screen={self._ads_watched_on_screen}"
        )
        self._coin_launches = 0

        app = App.get_running_app()
        screen_name = self.name or "coin"

        started = False
        if app is not None and hasattr(app, "show_rewarded_ad"):
            self.set_animating_state(True)
            self._block_debug_overlay_buttons()
            started = bool(
                app.show_rewarded_ad(
                    screen_name=screen_name,
                    on_reward=self._on_forced_ad_reward,
                    on_not_ready=self._on_ad_not_ready,
                    on_closed=self._on_forced_ad_closed,
                    screen_orientation="landscape",
                    ad_rotation=0.0,
                    force_landscape=True,
                )
            )
            Logger.info(f"[COIN_DIAG] forced_ad via app.show_rewarded_ad: started={started}")
            if not started:
                self._restore_after_ad()
            return

        mgr = None
        if app is not None:
            for attr in ("rewarded_ads", "rewarded_manager", "ads_manager"):
                candidate = getattr(app, attr, None)
                if candidate is not None and hasattr(candidate, "request_reward"):
                    mgr = candidate
                    break

        if mgr is not None:
            self.set_animating_state(True)
            self._block_debug_overlay_buttons()
            try:
                mgr.request_reward(
                    screen_name=screen_name,
                    on_reward=self._on_forced_ad_reward,
                    on_not_ready=self._on_ad_not_ready,
                    on_closed=self._on_forced_ad_closed,
                )
                started = True
            except Exception as e:
                Logger.warning(f"[COIN_DIAG] forced_ad error: {e}")
                started = False
            Logger.info(f"[COIN_DIAG] forced_ad via mgr.request_reward: started={started}")
            if not started:
                self._restore_after_ad()

    # ==================== ОТМЕНА СОСТОЯНИЙ И ЗАТЕМНЕНИЕ ВЫХОДА ====================

    def _cancel_pending_reward_animation(self):
        if self._pending_reward_anim_ev is not None:
            try:
                self._pending_reward_anim_ev.cancel()
            except Exception:
                pass
            self._pending_reward_anim_ev = None
        self._pending_reward_anim_amount = 0

    def _schedule_reward_animation_after_ad_close(self, amount):
        self._cancel_pending_reward_animation()
        if self._exiting_to_menu:
            return
        if not hasattr(self, 'play_reward'):
            return
        amt = max(1, int(amount))
        self._pending_reward_anim_amount = amt

        def _run_delayed_reward(_dt):
            self._pending_reward_anim_ev = None
            pending_amt = self._pending_reward_anim_amount
            self._pending_reward_anim_amount = 0
            if self._exiting_to_menu or not getattr(self, 'layout', None):
                return
            Logger.info(
                f"[COIN_DIAG] play_reward_after_ad_close: amount={pending_amt}, "
                f"delay={self.AD_REWARD_ANIM_DELAY}"
            )
            self.play_reward(amount=pending_amt)

        Logger.info(
            f"[COIN_DIAG] schedule_reward_after_ad_close: amount={amt}, "
            f"delay={self.AD_REWARD_ANIM_DELAY}"
        )
        self._pending_reward_anim_ev = Clock.schedule_once(
            _run_delayed_reward,
            self.AD_REWARD_ANIM_DELAY,
        )

    def _cancel_screen_timers(self):
        if self._hint_delay_ev is not None:
            try:
                self._hint_delay_ev.cancel()
            except Exception:
                pass
            self._hint_delay_ev = None
        if self._exit_fade_out_timer is not None:
            try:
                self._exit_fade_out_timer.cancel()
            except Exception:
                pass
            self._exit_fade_out_timer = None
        self._cancel_pending_reward_animation()
        self.hide_hint(instant=True)

    def _get_top_host_widget(self):
        app = App.get_running_app()
        root = getattr(app, 'root', None) if app is not None else None
        if root is not None:
            return root
        return Window

    def _attach_overlay_to_host(self, overlay):
        host = self._get_top_host_widget()
        if overlay.parent is not host:
            if overlay.parent:
                try:
                    overlay.parent.remove_widget(overlay)
                except Exception:
                    pass
            try:
                host.add_widget(overlay)
            except Exception:
                Window.add_widget(overlay)
        if host is Window:
            overlay.pos = (0, 0)
            overlay.size = Window.size

    def _remove_exit_fade_overlay(self):
        if self._exit_fade_out_timer is not None:
            try:
                self._exit_fade_out_timer.cancel()
            except Exception:
                pass
            self._exit_fade_out_timer = None
        if self._exit_fade_overlay is not None:
            try:
                Animation.cancel_all(self._exit_fade_overlay, 'fade_alpha')
            except Exception:
                pass
            if self._exit_fade_overlay.parent:
                try:
                    self._exit_fade_overlay.parent.remove_widget(self._exit_fade_overlay)
                except Exception:
                    pass
            self._exit_fade_overlay = None
        self._exit_fade_anim = None

    def _fade_out_overlay_in_menu(self, overlay):
        if overlay is None:
            return
        self._attach_overlay_to_host(overlay)
        overlay.fade_alpha = 1.0
        Animation.cancel_all(overlay, 'fade_alpha')

        out_anim = Animation(
            fade_alpha=0.0,
            duration=self.EXIT_FADE_OUT_DURATION,
            t='in_quad',
        )

        def _cleanup_overlay(*_args):
            if self._exit_fade_overlay is overlay:
                self._remove_exit_fade_overlay()
            elif overlay.parent:
                try:
                    overlay.parent.remove_widget(overlay)
                except Exception:
                    pass

        out_anim.bind(on_complete=_cleanup_overlay)
        self._exit_fade_anim = out_anim
        out_anim.start(overlay)

    # ==================== УБОРКА ИЗОБРАЖЕНИЙ, ОРИЕНТАЦИЯ И ВЫХОД ====================

    def _cleanup_backgrounds(self):
        for attr in ('adaptive_background_dark', 'adaptive_background_light', 'adaptive_background'):
            bg = getattr(self, attr, None)
            if bg is not None:
                if hasattr(bg, 'cleanup'):
                    try:
                        bg.cleanup()
                    except Exception:
                        pass
                if bg.parent:
                    try:
                        bg.parent.remove_widget(bg)
                    except Exception:
                        pass
                setattr(self, attr, None)

    def _cleanup_exit_visuals(self):
        """Убирает изображения, фоны, оверлеи и виджеты после полного затемнения."""
        self._cancel_screen_timers()
        self._unblock_debug_overlay_buttons()
        self._unbind_window_gestures()
        self._unbind_resize()
        self._remove_token_widget()
        self._remove_debug_overlay()
        self._reset_bet_flag()
        self.cleanup_all()
        self._cleanup_backgrounds()
        self.stop_sound()
        if not self.sound_manager.is_muted():
            self.sound_manager.fade_to(1.0, duration=0.5)

    def _perform_exit_to_menu(self):
        """Шаг 2 и 3 выхода: затемнение уже завершено -> чистим визуал -> меню -> портрет."""
        Logger.info(f"[COIN] {self.name}: шаг 2 — уборка изображений после затемнения")
        overlay = self._exit_fade_overlay
        if overlay is not None:
            try:
                Animation.cancel_all(overlay, 'fade_alpha')
            except Exception:
                pass
            overlay.fade_alpha = 1.0
            self._attach_overlay_to_host(overlay)

        self._cleanup_exit_visuals()

        from main import switch_screen
        switch_screen('menu')
        self.set_portrait()

        if overlay is not None:
            self._exit_fade_out_timer = Clock.schedule_once(
                lambda _dt: self._fade_out_overlay_in_menu(overlay), 0.02
            )
        self._exiting_to_menu = False

    def go_to_menu(self):
        """Шаг 1 выхода: сначала полное затемнение текущего экрана, затем уборка и переход."""
        if self._exiting_to_menu:
            return
        self._exiting_to_menu = True
        self._cancel_screen_timers()
        self.set_animating_state(True)

        self._remove_exit_fade_overlay()
        overlay = _ExitFadeOverlay(fade_alpha=0.0)
        self._attach_overlay_to_host(overlay)
        self._exit_fade_overlay = overlay

        anim = Animation(
            fade_alpha=1.0,
            duration=self.EXIT_FADE_IN_DURATION,
            t='out_quad',
        )

        def _on_fade_done(*_args):
            if not self._exiting_to_menu:
                return
            self._perform_exit_to_menu()

        anim.bind(on_complete=_on_fade_done)
        self._exit_fade_anim = anim
        anim.start(overlay)

    def set_landscape(self, dt=None):
        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity
                if activity is None:
                    Window.orientation = 'landscape'
                    return

                requested = activity.getRequestedOrientation()
                config_orient = activity.getResources().getConfiguration().orientation
                Logger.info(
                    f"[COIN set_landscape] requested={requested}, "
                    f"config.orientation={config_orient}, Window.size={Window.size}"
                )

                if requested == self.SCREEN_ORIENTATION_LANDSCAPE or config_orient == 2:
                    return

                activity.setRequestedOrientation(self.SCREEN_ORIENTATION_LANDSCAPE)
                return
            except Exception as e:
                Logger.warning(f"[COIN set_landscape] Ошибка на Android: {e}")
                Window.orientation = 'landscape'
        else:
            if Window.width < Window.height:
                Window.size = (700, 400)

    def set_portrait(self, dt=None):
        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity
                if activity is None:
                    Window.orientation = 'portrait'
                    return

                requested = activity.getRequestedOrientation()
                config_orient = activity.getResources().getConfiguration().orientation
                Logger.info(
                    f"[COIN set_portrait] requested={requested}, "
                    f"config.orientation={config_orient}, Window.size={Window.size}"
                )

                if requested == self.SCREEN_ORIENTATION_PORTRAIT or config_orient == 1:
                    return

                activity.setRequestedOrientation(self.SCREEN_ORIENTATION_PORTRAIT)
                return
            except Exception as e:
                Logger.warning(f"[COIN set_portrait] Ошибка на Android: {e}")
                Window.orientation = 'portrait'
        else:
            if Window.width > Window.height:
                Window.size = (400, 700)

    def _ensure_ellipse_debug_overlay(self):
        if not DEBUG_ELLIPSE_OVERLAY or not getattr(self, 'layout', None):
            return
        if self._ellipse_debug_overlay is None:
            self._ellipse_debug_overlay = _EllipseDebugOverlay(self)
        if self._ellipse_debug_overlay.parent is not self.layout:
            self.layout.add_widget(self._ellipse_debug_overlay)
        self._raise_ellipse_debug_overlay()
        self._ellipse_debug_overlay.redraw()

    def _raise_ellipse_debug_overlay(self):
        ov = getattr(self, '_ellipse_debug_overlay', None)
        if not ov or not getattr(self, 'layout', None):
            return
        if ov.parent is self.layout:
            self.layout.remove_widget(ov)
            self.layout.add_widget(ov)
        self._raise_back_button()

    def _remove_ellipse_debug_overlay(self):
        ov = getattr(self, '_ellipse_debug_overlay', None)
        if ov and ov.parent:
            ov.parent.remove_widget(ov)
        self._ellipse_debug_overlay = None

    def _compute_back_button_geometry(self):
        real_width, real_height = self.get_screen_size()
        min_side = min(real_width, real_height)
        btn_size = min_side * self.BACK_BTN_SIZE_COEFF
        btn_x = min_side * self.BACK_BTN_MARGIN_X_COEFF
        btn_y = min_side * self.BACK_BTN_MARGIN_Y_COEFF
        return btn_size, btn_x, btn_y

    def _update_button_position(self):
        if not getattr(self, 'back_button', None):
            return
        btn_size, btn_x, btn_y = self._compute_back_button_geometry()
        self.back_button.size_hint = (None, None)
        self.back_button.pos_hint = {}
        self.back_button.size = (btn_size, btn_size)
        self.back_button.pos = (btn_x, btn_y)

    def _raise_back_button(self):
        if not getattr(self, 'back_button', None) or not getattr(self, 'layout', None):
            return
        if self.back_button.parent is self.layout:
            self.layout.remove_widget(self.back_button)
            self.layout.add_widget(self.back_button)

    def _on_layout_resize(self, *args):
        self._position_token_widget()
        self._update_button_position()

    def _on_app_resume(self, *args):
        Logger.info(
            f"[COIN_DIAG] on_app_resume: exiting={self._exiting_to_menu}, "
            f"layout={getattr(self, 'layout', None) is not None}, win={Window.size}"
        )
        if self._exiting_to_menu:
            return
        self.reset_round_to_initial_state()
        w, h = Window.size
        self.relayout(w, h)

    def _bind_resize(self):
        if not self._resize_bound:
            Window.bind(on_resize=self.on_window_resize)
            self._resize_bound = True

        if not self._layout_size_bound and getattr(self, 'layout', None):
            try:
                self.layout.bind(size=self._on_layout_resize)
                self._layout_size_bound = True
            except Exception:
                pass

        if not self._app_resume_bound:
            app = App.get_running_app()
            if app:
                try:
                    app.bind(on_resume=self._on_app_resume)
                    self._app_resume_bound = True
                except Exception:
                    pass

    def _unbind_resize(self):
        if self._resize_bound:
            try:
                Window.unbind(on_resize=self.on_window_resize)
            except Exception:
                pass
            self._resize_bound = False

        if self._layout_size_bound:
            if getattr(self, 'layout', None):
                try:
                    self.layout.unbind(size=self._on_layout_resize)
                except Exception:
                    pass
            self._layout_size_bound = False

        if self._app_resume_bound:
            app = App.get_running_app()
            if app:
                try:
                    app.unbind(on_resume=self._on_app_resume)
                except Exception:
                    pass
            self._app_resume_bound = False

    def get_screen_size(self):
        if platform == 'android':
            width, height = Window.system_size
        else:
            if self.screen_params:
                width = self.screen_params.width
                height = self.screen_params.height
            else:
                width = Window.width
                height = Window.height
        return width, height

    # ==================== ПОДСКАЗКА ====================

    def _get_hint_font_size(self):
        screen_width, screen_height = self.get_screen_size()
        base = min(screen_width, screen_height)
        size = base * self.HINT_FONT_SIZE_COEFF
        return max(self.HINT_FONT_SIZE_MIN, size)

    def _start_hint_sequence(self):
        self._hint_delay_ev = None
        if self._hint_shown_this_visit:
            return
        app = App.get_running_app()
        flag_key = "coin_hint"
        if app is not None and hasattr(app, 'hints_shown') and app.hints_shown.get(flag_key):
            self._hint_shown_this_visit = True
            print(f"🟩 [COIN-HINT] '{flag_key}' уже показан — пропуск")
            return

        if app is not None:
            if not hasattr(app, 'hints_shown') or app.hints_shown is None:
                app.hints_shown = {}
            app.hints_shown[flag_key] = True

        self._hint_shown_this_visit = True
        print(f"🟩 [COIN-HINT] старт подсказки: {self.HINT_TEXT!r}, "
              f"font_size={self._get_hint_font_size():.1f}")

        self.show_hint(
            self.HINT_TEXT,
            pos_hint=self.HINT_POS,
            rotation=self.HINT_ROTATION,
            duration=self.HINT_VISIBLE_DURATION,
            fade_in=self.HINT_FADE_IN,
            fade_out=self.HINT_FADE_OUT,
            font_size=self._get_hint_font_size(),
        )

    # ==================== РАСЧЁТЫ ====================

    def calculate_ellipse_params(self):
        screen_width, screen_height = self.get_screen_size()
        radius_x = 0.35
        radius_y = 0.2
        aspect_ratio = screen_width / screen_height
        if aspect_ratio > 1.5:
            radius_y = min(radius_y * 1.0, 0.35)
        elif aspect_ratio < 0.7:
            radius_x = min(radius_x * 1.2, 0.55)
        return radius_x, radius_y

    def calculate_coin_size(self):
        screen_width, screen_height = self.get_screen_size()
        base_width = 450
        base_coin_size = 55
        scale = screen_width / base_width
        coin_size = base_coin_size * scale
        coin_size = max(28, min(coin_size, 75))
        return coin_size

    def calculate_shadow_offset(self, coin_height):
        return -coin_height * 0.97 + coin_height * 0.13

    def calculate_final_coin_size(self, coin_height):
        return coin_height * 4

    def calculate_final_offset(self, coin_height):
        return -coin_height * 0.33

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

    # ==================== ЛОГИКА СТАВОК ====================

    def _can_play(self):
        if self._bet_placed_this_round:
            return True
        try:
            balance = int(self.tokens.get_balance())
        except Exception:
            balance = 0
        return balance >= self.BET_AMOUNT

    def _try_place_bet(self):
        if self._bet_placed_this_round:
            return True

        try:
            balance = int(self.tokens.get_balance())
        except Exception:
            balance = 0

        if balance < self.BET_AMOUNT:
            if not self._no_tokens_flash_shown:
                self._flash_token_counter()
                self._no_tokens_flash_shown = True
            print(f"🚫 [BET] Недостаточно жетонов: "
                  f"balance={balance}, bet={self.BET_AMOUNT}")
            return False

        try:
            ok = bool(self.tokens.spend(self.BET_AMOUNT, reason="coin_bet"))
        except Exception as e:
            print(f"⚠️ [BET] tokens.spend error: {e}")
            ok = False

        if not ok:
            self._flash_token_counter()
            return False

        self._bet_placed_this_round = True
        print(f"💸 [BET] Ставка {self.BET_AMOUNT} списана. "
              f"balance={self.tokens.get_balance()}")
        return True

    def _refund_bet_if_needed(self):
        if not self._bet_placed_this_round:
            return

        self.tokens.add(self.BET_AMOUNT, reason="coin_bet_refund")
        print(f"↩️ [BET] Ставка {self.BET_AMOUNT} возвращена. "
              f"balance={self.tokens.get_balance()}")

        self._bet_placed_this_round = False
        self._no_tokens_flash_shown = False

    def _reset_bet_flag(self):
        self._bet_placed_this_round = False
        self._no_tokens_flash_shown = False

    def _apply_bet_result(self, result_side):
        """result_side: 0 — орёл (лист 1), 1 — решка (лист 2)."""
        result_sheet = result_side + 1
        win = (result_sheet == self._player_bet_sheet)

        print(f"🎲 [RESULT] bet_sheet={self._player_bet_sheet}, "
              f"result_sheet={result_sheet}, win={win}")

        if win and self.WIN_PAYOUT > 0:
            self.tokens.add(self.WIN_PAYOUT, reason="coin_win")
            print(f"💰 [PAYOUT] Начислено {self.WIN_PAYOUT}. "
                  f"balance={self.tokens.get_balance()}")
            Logger.info(
                f"[COIN_DIAG] win_payout: amount={self.WIN_PAYOUT}, "
                f"has_play_reward={hasattr(self, 'play_reward')}"
            )
            self.play_reward(amount=self.WIN_PAYOUT)
        else:
            print(f"😢 [RESULT] Проигрыш. balance={self.tokens.get_balance()}")

        self._reset_bet_flag()

    # ==================== НАГРАДА: ПОВОРОТ ЛЕТЯЩЕЙ МОНЕТКИ ====================

    def _build_reward_image(self, size, pos_hint):
        if isinstance(size, (list, tuple)):
            img_size = tuple(size)
        else:
            img_size = (size, size)

        Logger.info(
            f"[COIN_DIAG] build_reward_image: source={getattr(self, 'reward_source', None)}, "
            f"size={img_size}, pos_hint={pos_hint}"
        )

        img = KivyImage(
            source=self.reward_source,
            size_hint=(None, None),
            size=img_size,
            pos_hint=dict(pos_hint),
            allow_stretch=True,
            keep_ratio=True,
            mipmap=True,
            opacity=0,
        )

        with img.canvas.before:
            PushMatrix()
            rotate_gfx = Rotate(angle=self.reward_rotation, origin=(0, 0))

        with img.canvas.after:
            PopMatrix()

        img._rotate_gfx = rotate_gfx
        self._active_reward_rotates.append(rotate_gfx)

        def _update_rotate_origin(*args):
            if img.width > 0 and img.height > 0:
                rotate_gfx.origin = (img.center_x, img.center_y)

        def _cleanup_on_parent(*args):
            if img.parent is None:
                try:
                    self._active_reward_rotates.remove(rotate_gfx)
                except ValueError:
                    pass

        img.bind(pos=_update_rotate_origin, size=_update_rotate_origin)
        img.bind(parent=_cleanup_on_parent)

        _update_rotate_origin()

        return img

    # ==================== НАГРАДА: ЯКОРЯ ====================

    def get_reward_start_hint(self):
        return {'center_x': 0.5, 'center_y': 0.5}

    def get_reward_target_hint(self):
        layout_w, layout_h = self._get_real_layout_size()

        if self.token_widget and self.token_widget.parent:
            return {
                'center_x': self.token_widget.center_x / layout_w,
                'center_y': self.token_widget.center_y / layout_h,
            }

        return {
            'center_x': self.TOKEN_CENTER_X_COEFF,
            'center_y': self.TOKEN_CENTER_Y_COEFF,
        }

    def on_reward_arrived(self):
        Logger.info(
            f"[COIN_DIAG] on_reward_arrived: token_widget={self.token_widget is not None}, "
            f"parent={getattr(self.token_widget, 'parent', None) is not None}"
        )
        if not self.token_widget:
            return
        try:
            layout_w, layout_h = self._get_real_layout_size()
            base_size = min(layout_w, layout_h) * self.TOKEN_SIZE_COEFF
            base = (base_size, base_size)

            Animation.cancel_all(self.token_widget, 'size')
            self.token_widget.size = base

            big = (base[0] * 1.15, base[1] * 1.15)
            anim = (
                Animation(size=big, duration=0.12, t='out_quad') +
                Animation(size=base, duration=0.18, t='in_quad')
            )
            anim.start(self.token_widget)
        except Exception as e:
            print(f"⚠️ [CoinScreen] on_reward_arrived: {e}")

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

    def _get_real_layout_size(self):
        if self.layout and self.layout.width > 1 and self.layout.height > 1:
            return self.layout.width, self.layout.height
        return Window.width, Window.height

    def _is_rewarded_ad_ready(self):
        app = App.get_running_app()
        if app is None:
            return True
        for attr in ('is_rewarded_ad_ready', 'rewarded_ad_ready', 'ad_ready', 'rewarded_ready'):
            val = getattr(app, attr, None)
            if callable(val):
                try:
                    return bool(val())
                except Exception:
                    pass
            elif isinstance(val, bool):
                return val
        return True

    def _set_ad_button_active(self, active, animate=True):
        btn = getattr(self, 'ad_button', None)
        if not btn:
            return
        can_use = bool(active) and self._is_rewarded_ad_ready()
        if not can_use:
            self._stop_ad_pulse()
        btn.disabled = not can_use
        target_opacity = 1.0 if can_use else 0.35
        Animation.cancel_all(btn, 'opacity')
        if animate:
            Animation(opacity=target_opacity, duration=0.18, t='out_quad').start(btn)
        else:
            btn.opacity = target_opacity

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
            self._bind_resize()

        if not (self.ad_button and self.ad_button.parent):
            self.ad_button = AdButton(on_ad_click=self.on_ad_button_click)
            self.ad_button.attach_to_token_widget(self.token_widget)
            self.layout.add_widget(self.ad_button)
        elif self.token_widget:
            self._stop_ad_pulse()
            self.ad_button.sync_to_token_widget(self.token_widget)

        self._set_ad_button_active(not self.is_animating, animate=False)

    def _place_coin_at_start(self):
        """Жёстко возвращает монету и тень в стартовую точку."""
        new_rx, new_ry = self.calculate_ellipse_params()
        self.ellipse_radius_x = new_rx
        self.ellipse_radius_y = new_ry
        self.start_pos_x = self.center_pos_x
        self.start_pos_y = self.center_pos_y - self.ellipse_radius_y

        new_size = self.calculate_coin_size()
        self.coin_height = new_size
        self.final_coin_size = self.calculate_final_coin_size(new_size)
        self.initial_shadow_offset = self.calculate_shadow_offset(new_size)
        self.final_offset_y_pixels = self.calculate_final_offset(new_size)

        if self.final_coin:
            self.final_coin.stop_animation()
            Animation.cancel_all(self.final_coin)
            self.final_coin.opacity = 0

        if self.coin:
            self.coin.stop_animation()
            Animation.cancel_all(self.coin)
            sheet = self.spritesheet_path_1 if self.current_side == 0 else self.spritesheet_path_2
            self.coin.load_spritesheet(sheet)
            if self.coin.frames:
                self.coin.texture = self.coin.frames[0]
            self.coin.opacity = 1
            self.coin.coin_opacity = 1.0
            self.coin.size = (new_size, new_size)
            self.coin.ellipse_offset_x = 0
            self.coin.ellipse_offset_y = -self.ellipse_radius_y
            self.coin.spiral_factor = 1.0
            self.coin.extra_offset_x = 0
            self.coin.extra_offset_y = 0
            self.coin.shadow_offset_x = 0
            self.coin.shadow_offset_y = self.initial_shadow_offset
            self.coin.shadow_scale_y = 1.0
            self.coin.shadow_alpha = 0.5
            self.coin.pos_hint = {
                'center_x': self.start_pos_x,
                'center_y': self.start_pos_y,
            }
            self.coin._update_position()

    def reset_round_to_initial_state(self):
        """Возвращает игровой экран и активный раунд в начальное состояние."""
        if not getattr(self, 'layout', None):
            return

        self._cancel_screen_timers()
        self._cancel_spiral_clock()
        self._cancel_final_frame_clock()
        self.stop_vibration()
        self.stop_pause_vibration()
        self.stop_flip_sound()
        self.stop_crystal_sound()

        if self.coin:
            Animation.cancel_all(self.coin)
        if self.final_coin:
            Animation.cancel_all(self.final_coin)

        self._refund_bet_if_needed()
        self._reward_recorded_for_current_ad = False
        self._reward_earned_for_current_ad = False
        self._reward_earned_amount = 0

        self.is_animating = False
        self.return_animation_active = False
        self._reset_gesture_state()

        if self.fullscreen_touch_area:
            self.fullscreen_touch_area.is_enabled = False
        if self.touch_area:
            self.touch_area.disabled = False
            self.touch_area.is_enabled = True
        if self.particle_system:
            self.particle_system.set_glow_mode(False)

        self._fade_backgrounds(dark_target=1, light_target=0, duration=0)
        self._unblock_debug_overlay_buttons()
        self._set_ad_button_active(True, animate=False)
        self._place_coin_at_start()
        self._raise_back_button()
        self._update_button_position()

    def _restore_after_ad(self):
        """Восстанавливает управление, жесты и стартовую позицию после закрытия рекламы."""
        Logger.info(
            f"[COIN_DIAG] restore_after_ad: win={Window.size}, "
            f"coin={self.coin is not None}, final_coin={self.final_coin is not None}, "
            f"token_widget={self.token_widget is not None}"
        )
        self.is_animating = False
        self.return_animation_active = False
        self._reset_gesture_state()
        self._unbind_window_gestures()
        self._bind_window_gestures()
        if self.fullscreen_touch_area:
            self.fullscreen_touch_area.is_enabled = False
        if self.touch_area:
            self.touch_area.disabled = False
            self.touch_area.is_enabled = True
        self._unblock_debug_overlay_buttons()
        self._set_ad_button_active(True, animate=False)

        def _sync_after_ad(_dt):
            self.relayout(*Window.size)
            if not self.return_animation_active:
                self._place_coin_at_start()

        Clock.schedule_once(_sync_after_ad, 0)

    def on_ad_button_click(self, instance):
        """Запускает rewarded-рекламу."""
        if self.is_animating:
            Logger.info("[COIN_DIAG] ad_button_click skipped: is_animating=True")
            return

        self._refund_bet_if_needed()
        self._cancel_pending_reward_animation()
        self._reward_recorded_for_current_ad = False
        self._reward_earned_for_current_ad = False
        self._reward_earned_amount = 0
        app = App.get_running_app()

        started = False
        if app is not None and hasattr(app, "show_rewarded_ad"):
            started = app.show_rewarded_ad(
                screen_name=self.name or "coin",
                on_reward=self._on_ad_reward_earned,
                on_not_ready=self._on_ad_not_ready,
                on_closed=self._on_ad_closed,
                screen_orientation=getattr(instance, 'screen_orientation', 'landscape'),
                ad_rotation=getattr(instance, 'ad_rotation', 0.0),
                force_landscape=True,
            )
            Logger.info(f"[COIN_DIAG] ad_button_click show_rewarded_ad -> started={started}")

        if not started and platform != 'android':
            Logger.info(f"[COIN] ПК-режим: тестовое начисление {self.AD_REWARD_AMOUNT} жетонов за рекламу")
            self._on_ad_reward_earned("lucky_token", 1)
            self._on_ad_closed(True)
        elif not started:
            Logger.info("[COIN] Реклама не запущена")
            self._restore_after_ad()

    def _on_ad_reward_earned(self, reward_type=None, reward_amount=None):
        self._record_ad_watched()
        self._reward_recorded_for_current_ad = True
        amount = int(self.AD_REWARD_AMOUNT)
        if amount <= 0:
            amount = 1
        before = self.tokens.get_balance()
        self.tokens.add(amount, reason="admob_rewarded_coin")
        after = self.tokens.get_balance()
        self._reward_earned_for_current_ad = True
        self._reward_earned_amount = amount
        Logger.info(
            f"[COIN_DIAG] reward_earned: type={reward_type}, amt={reward_amount}, "
            f"tokens {before}->{after}, deferred_anim_amount={amount}, "
            f"exiting={self._exiting_to_menu}, layout={getattr(self, 'layout', None) is not None}"
        )

    def _on_ad_not_ready(self):
        Logger.info("[COIN_DIAG] ad_not_ready: предзагрузка запущена")

    def _on_ad_closed(self, earned):
        if earned and not self._reward_recorded_for_current_ad:
            self._record_ad_watched()
        should_play_anim = bool(earned or self._reward_earned_for_current_ad)
        anim_amount = self._reward_earned_amount or int(self.AD_REWARD_AMOUNT)
        if anim_amount <= 0:
            anim_amount = 1

        self._reward_recorded_for_current_ad = False
        self._reward_earned_for_current_ad = False
        self._reward_earned_amount = 0

        Logger.info(
            f"[COIN_DIAG] ad_closed: earned={earned}, should_play_anim={should_play_anim}, "
            f"amount={anim_amount}, is_animating={self.is_animating}, "
            f"token_widget={self.token_widget is not None}, exiting={self._exiting_to_menu}"
        )
        self._restore_after_ad()

        if should_play_anim and not self._exiting_to_menu:
            self._schedule_reward_animation_after_ad_close(anim_amount)

    def _position_token_widget(self):
        if not self.token_widget:
            return

        self.token_widget.size_hint = (None, None)
        self.token_widget.pos_hint = {}

        layout_w, layout_h = self._get_real_layout_size()

        size = min(layout_w, layout_h) * self.TOKEN_SIZE_COEFF
        self.token_widget.size = (size, size)

        cx = layout_w * self.TOKEN_CENTER_X_COEFF
        cy = layout_h * self.TOKEN_CENTER_Y_COEFF

        self.token_widget.pos = (cx - size / 2, cy - size / 2)

        if self.ad_button:
            self._stop_ad_pulse()
            self.ad_button.sync_to_token_widget(self.token_widget)

    def _on_token_balance_changed(self, instance, new_balance):
        Logger.info(
            f"[COIN_DIAG] balance_changed: new={new_balance}, "
            f"widget={self.token_widget is not None}, "
            f"parent={getattr(self.token_widget, 'parent', None) is not None}"
        )
        if self.token_widget:
            self.token_widget.set_value(int(new_balance))
            self.token_widget.set_state(int(new_balance) > 0)

    def _remove_token_widget(self):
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

    # ==================== КОЛБЭК СТАВКИ ОВЕРЛЕЯ ====================

    def _on_overlay_bet_changed(self, sheet):
        self._player_bet_sheet = sheet
        print(f"🎯 [BET] Игрок выбрал лист {sheet} "
              f"('орёл' if sheet == 1 else 'решка')")

    # ==================== БЛОКИРОВКА КНОПОК ОВЕРЛЕЯ ====================

    def _block_debug_overlay_buttons(self):
        if self.debug_overlay:
            self.debug_overlay.block_buttons()

    def _unblock_debug_overlay_buttons(self):
        if self.debug_overlay:
            self.debug_overlay.unblock_buttons()

    # ==================== ОТЛАДОЧНЫЙ ВИДЖЕТ ====================

    def _create_debug_overlay(self):
        if self.debug_overlay and self.debug_overlay.parent:
            return

        self.debug_overlay = DebugOverlay(
            size_hint=self.DEBUG_OVERLAY_SIZE_HINT,
            pos_hint=self.DEBUG_OVERLAY_POS_HINT,
            coin_size_coef=0.6,
            button_size_coef=0.3,
            button_margin_coef=0.06,
            button_image_rotation=180,
            coin_image_rotation=0,
            slide_duration=0.28,
            slide_distance_coef=0.5,
            slide_min_scale=0.3,
        )
        self.layout.add_widget(self.debug_overlay)

        for cs in (self.debug_overlay.coin_sprite_a, self.debug_overlay.coin_sprite_b):
            cs.sheet1_row = 7
            cs.sheet1_col = 0
            cs.sheet2_row = 7
            cs.sheet2_col = 0

        self.debug_overlay.coin_sprite_a.active_sheet = 1
        self.debug_overlay.coin_sprite_b.active_sheet = 2
        self.debug_overlay.coin_sprite_a._apply_frame()
        self.debug_overlay.coin_sprite_b._apply_frame()

        self.debug_overlay.coin_sprite = self.debug_overlay.coin_sprite_a
        self._inactive_sprite = self.debug_overlay.coin_sprite_b

        self.debug_overlay.set_bet_callback(self._on_overlay_bet_changed)
        self._player_bet_sheet = self.debug_overlay.get_active_sheet()
        print(f"🎯 [BET] Начальная ставка: лист {self._player_bet_sheet}")

        self.debug_overlay.unblock_buttons()
        self.debug_overlay._on_geometry_changed()

    def _remove_debug_overlay(self):
        if self.debug_overlay:
            if hasattr(self.debug_overlay, 'cleanup'):
                try:
                    self.debug_overlay.cleanup()
                except Exception:
                    pass
            if self.debug_overlay.parent:
                self.layout.remove_widget(self.debug_overlay)
        self.debug_overlay = None

    # ==================== ФОН ====================

    def _ensure_backgrounds(self):
        if self.adaptive_background_light is None:
            self.adaptive_background_light = AdaptiveBackground(
                source='assets/backgrounds/coin_bg.png'
            )
            self.adaptive_background_light.opacity = 0
            self.layout.add_widget(self.adaptive_background_light, index=0)

        if self.adaptive_background_dark is None:
            self.adaptive_background_dark = AdaptiveBackground(
                source='assets/backgrounds/coin_dark_bg.png'
            )
            self.adaptive_background_dark.opacity = 1
            self.layout.add_widget(self.adaptive_background_dark, index=1)

        self.adaptive_background = self.adaptive_background_light

    def _fade_backgrounds(self, dark_target, light_target, duration):
        if not self.adaptive_background_dark or not self.adaptive_background_light:
            return
        if self._bg_fade_anim_dark:
            self._bg_fade_anim_dark.cancel(self.adaptive_background_dark)
            self._bg_fade_anim_dark = None
        if self._bg_fade_anim_light:
            self._bg_fade_anim_light.cancel(self.adaptive_background_light)
            self._bg_fade_anim_light = None
        self._bg_fade_anim_dark = Animation(opacity=dark_target, duration=duration, t='linear')
        self._bg_fade_anim_light = Animation(opacity=light_target, duration=duration, t='linear')
        self._bg_fade_anim_dark.start(self.adaptive_background_dark)
        self._bg_fade_anim_light.start(self.adaptive_background_light)

    def _show_dark_background(self, duration=None):
        if duration is None:
            duration = self.BG_LIGHT_TO_DARK_DURATION
        self._fade_backgrounds(dark_target=1, light_target=0, duration=duration)

    def _show_light_background(self, duration=None):
        if duration is None:
            duration = self.BG_DARK_TO_LIGHT_DURATION
        self._fade_backgrounds(dark_target=0, light_target=1, duration=duration)

    def _finalize_light_background(self):
        if self.adaptive_background_dark:
            if self._bg_fade_anim_dark:
                self._bg_fade_anim_dark.cancel(self.adaptive_background_dark)
                self._bg_fade_anim_dark = None
            self.adaptive_background_dark.opacity = 0
        if self.adaptive_background_light:
            if self._bg_fade_anim_light:
                self._bg_fade_anim_light.cancel(self.adaptive_background_light)
                self._bg_fade_anim_light = None
            self.adaptive_background_light.opacity = 1

    # ==================== ON_ENTER / ON_LEAVE ====================

    def on_enter(self):
        Logger.info(f"[COIN_DIAG] on_enter: win={Window.size}")
        self._remove_exit_fade_overlay()
        self._exiting_to_menu = False
        self._coin_launches = 0
        self._last_ad_watched_time = None
        self._ads_watched_on_screen = 0
        self.set_landscape()
        self._bind_resize()
        self._ensure_backgrounds()
        self._fade_backgrounds(dark_target=1, light_target=0, duration=0)

        super().on_enter()

        if hasattr(self, 'bg_image') and self.bg_image:
            if self.bg_image in self.layout.children:
                self.layout.remove_widget(self.bg_image)
            self.bg_image = None

        self.setup_game_ui()
        self.load_flip_sound()
        self.load_crystal_sound()
        self._bind_window_gestures()

        if self.coin:
            self.coin.stop_animation()
            Animation.cancel_all(self.coin)
            if self.current_side == 0:
                self.coin.load_spritesheet(self.spritesheet_path_1)
            else:
                self.coin.load_spritesheet(self.spritesheet_path_2)
            if self.coin.frames and len(self.coin.frames) > 0:
                self.coin.texture = self.coin.frames[0]
            self.coin.opacity = 1
            self.coin.shadow_offset_x = 0
            self.coin.shadow_scale_y = 1.0
            self.coin.shadow_alpha = 0.5
            self.coin.ellipse_offset_x = 0
            self.coin.ellipse_offset_y = -self.ellipse_radius_y
            self.coin.spiral_factor = 1.0
            self.coin.extra_offset_x = 0
            self.coin.extra_offset_y = 0

        if self.final_coin:
            self.final_coin.stop_animation()
            Animation.cancel_all(self.final_coin)
            self.final_coin.opacity = 0

        self.is_animating = False
        self.return_animation_active = False
        self._reset_gesture_state()

        if self.fullscreen_touch_area:
            self.fullscreen_touch_area.is_enabled = False
        if self.touch_area:
            self.touch_area.is_enabled = True
        if self.particle_system:
            self.particle_system.set_glow_mode(False)

        self._reset_bet_flag()
        self._create_token_widget()
        self._create_debug_overlay()
        self._unblock_debug_overlay_buttons()
        self._raise_back_button()
        self._update_button_position()

        self._layout_ready = True
        w, h = Window.size
        self.relayout(w, h)
        self._cancel_screen_timers()
        self._hint_delay_ev = Clock.schedule_once(
            lambda _dt: self._start_hint_sequence(),
            self.HINT_START_DELAY,
        )
        self.notify_ready(delay=0)

    # ==================== ПРОБУЖДЕНИЕ / ВОЗВРАТ ИЗ РЕКЛАМЫ ====================

    def on_wake(self):
        Logger.info(
            f"[COIN_DIAG] on_wake: exiting={self._exiting_to_menu}, "
            f"layout={getattr(self, 'layout', None) is not None}, win={Window.size}"
        )
        if not getattr(self, 'layout', None) or self._exiting_to_menu:
            return
        self.reset_round_to_initial_state()
        w, h = Window.size
        self.relayout(w, h)
        self.notify_ready(delay=0)

    # ==================== RELAYOUT ====================

    def relayout(self, w, h):
        if not getattr(self, 'layout', None):
            return

        if self._exit_fade_overlay is not None and self._exit_fade_overlay.parent is Window:
            self._exit_fade_overlay.pos = (0, 0)
            self._exit_fade_overlay.size = (w, h)

        if self.coin:
            new_radius_x, new_radius_y = self.calculate_ellipse_params()
            self.ellipse_radius_x = new_radius_x
            self.ellipse_radius_y = new_radius_y
            self.start_pos_x = self.center_pos_x
            self.start_pos_y = self.center_pos_y - self.ellipse_radius_y

            new_coin_size = self.calculate_coin_size()
            self.coin_height = new_coin_size
            self.coin.size = (new_coin_size, new_coin_size)

            self.final_coin_size = self.calculate_final_coin_size(new_coin_size)
            self.initial_shadow_offset = self.calculate_shadow_offset(new_coin_size)
            self.final_offset_y_pixels = self.calculate_final_offset(new_coin_size)

            if not self.coin.is_animating:
                self.coin.shadow_offset_y = self.initial_shadow_offset
                self.coin.ellipse_offset_x = 0
                self.coin.ellipse_offset_y = -self.ellipse_radius_y
                self.coin.pos_hint = {
                    'center_x': self.start_pos_x,
                    'center_y': self.start_pos_y,
                }
                self.coin._update_position()

        if self.final_coin:
            self.final_coin.size = (self.coin_height, self.coin_height)

        if self.touch_area:
            touch_area_size = min(0.4, 0.4 * (w / 400))
            self.touch_area.size_hint = (touch_area_size, touch_area_size)
            self.touch_area.pos_hint = {
                'center_x': self.start_pos_x,
                'center_y': self.start_pos_y,
            }

        self._position_token_widget()
        self._update_button_position()
        self._ensure_ellipse_debug_overlay()

        if self.debug_overlay:
            self.debug_overlay._on_geometry_changed()

    def on_leave(self):
        Logger.info(f"[COIN_DIAG] on_leave: exiting={self._exiting_to_menu}")
        self._exiting_to_menu = False
        if self._exit_fade_overlay is None:
            self._remove_exit_fade_overlay()
        self._cancel_screen_timers()

        self._unblock_debug_overlay_buttons()
        self._unbind_window_gestures()
        self._unbind_resize()
        self._remove_token_widget()
        self._remove_debug_overlay()
        self._reset_bet_flag()
        super().on_leave()
        self.cleanup_all()
        self._cleanup_backgrounds()

    def _bind_window_gestures(self):
        if self._window_gestures_bound:
            return
        Window.bind(on_touch_down=self._on_window_touch_down)
        Window.bind(on_touch_move=self._on_window_touch_move)
        Window.bind(on_touch_up=self._on_window_touch_up)
        self._window_gestures_bound = True

    def _unbind_window_gestures(self):
        if not self._window_gestures_bound:
            return
        try:
            Window.unbind(on_touch_down=self._on_window_touch_down)
            Window.unbind(on_touch_move=self._on_window_touch_move)
            Window.unbind(on_touch_up=self._on_window_touch_up)
        except Exception:
            pass
        self._window_gestures_bound = False

    def _reset_gesture_state(self):
        self._gesture_active = False
        self._gesture_start_pos = None
        self._gesture_start_time = 0
        self._gesture_swipe_handled = False

    def _is_touch_on_coin(self, touch):
        if not self.touch_area:
            return False
        if not self.touch_area.is_enabled:
            return False
        if self.touch_area.collide_point(*touch.pos):
            return True
        if self.coin and self.coin.opacity > 0 and self.coin.collide_point(*touch.pos):
            return True
        return False

    def _is_touch_on_final_coin(self, touch):
        if not self.final_coin:
            return False
        if self.final_coin.opacity <= 0:
            return False
        return self.final_coin.collide_point(*touch.pos)

    def _on_window_touch_down(self, window, touch):
        if self._gesture_active:
            return False
        if self._is_touch_on_final_coin(touch) and not self.final_coin.is_animating:
            self.return_coin_to_start()
            return False
        if not self._is_touch_on_coin(touch):
            return False
        if self.is_animating:
            return False
        self._gesture_active = True
        self._gesture_start_pos = (touch.x, touch.y)
        self._gesture_start_time = Clock.get_boottime()
        self._gesture_swipe_handled = False
        return False

    def _on_window_touch_move(self, window, touch):
        if not self._gesture_active or self._gesture_start_pos is None:
            return False
        if self.is_animating:
            self._reset_gesture_state()
            return False
        dx = touch.x - self._gesture_start_pos[0]
        dy = touch.y - self._gesture_start_pos[1]
        distance = math.hypot(dx, dy)
        if not self._gesture_swipe_handled and distance >= self.SWIPE_THRESHOLD:
            self._gesture_swipe_handled = True
            self._on_coin_swipe(dx, dy)
        return False

    def _on_window_touch_up(self, window, touch):
        if not self._gesture_active:
            return False
        was_swipe = self._gesture_swipe_handled
        elapsed = Clock.get_boottime() - self._gesture_start_time
        self._reset_gesture_state()
        if was_swipe:
            return False
        if self.is_animating:
            return False
        if elapsed <= self.TAP_MAX_DURATION:
            self._on_coin_tap()
        return False

    def cleanup_all(self):
        self._cancel_screen_timers()
        self._cancel_spiral_clock()
        self._cancel_final_frame_clock()
        if self.coin:
            Animation.cancel_all(self.coin)
            self.coin.cleanup()
            if self.coin in self.layout.children:
                self.layout.remove_widget(self.coin)
            self.coin = None
        if self.final_coin:
            Animation.cancel_all(self.final_coin)
            self.final_coin.cleanup()
            if self.final_coin in self.layout.children:
                self.layout.remove_widget(self.final_coin)
            self.final_coin = None
        if self.particle_system:
            self.particle_system.cleanup()
            if self.particle_system in self.layout.children:
                self.layout.remove_widget(self.particle_system)
            self.particle_system = None
        if self.touch_area and self.touch_area in self.layout.children:
            self.layout.remove_widget(self.touch_area)
            self.touch_area = None
        if self.fullscreen_touch_area and self.fullscreen_touch_area in self.layout.children:
            self.layout.remove_widget(self.fullscreen_touch_area)
            self.fullscreen_touch_area = None
        if self.flip_sound:
            self.flip_sound.stop()
            self.flip_sound.unload()
            self.flip_sound = None
        if self.crystal_sound:
            self.crystal_sound.stop()
            self.crystal_sound.unload()
            self.crystal_sound = None
        if self._bg_fade_anim_dark and self.adaptive_background_dark:
            self._bg_fade_anim_dark.cancel(self.adaptive_background_dark)
        if self._bg_fade_anim_light and self.adaptive_background_light:
            self._bg_fade_anim_light.cancel(self.adaptive_background_light)
        self._bg_fade_anim_dark = None
        self._bg_fade_anim_light = None
        self.is_animating = False
        self.return_animation_active = False
        self.stop_vibration()
        self.stop_pause_vibration()
        self._remove_ellipse_debug_overlay()
        self._reset_bet_flag()
        self._unblock_debug_overlay_buttons()

    def on_window_resize(self, instance, width, height):
        self.relayout(width, height)

    def check_file(self, path):
        return os.path.exists(path)

    def load_flip_sound(self):
        sound_path = 'assets/sounds/coin/coin_13s.ogg'
        if os.path.exists(sound_path):
            self.flip_sound = SoundLoader.load(sound_path)
            if self.flip_sound:
                self.flip_sound.volume = 0.7

    def load_crystal_sound(self):
        sound_path = 'assets/sounds/coin/crystal.ogg'
        if os.path.exists(sound_path):
            self.crystal_sound = SoundLoader.load(sound_path)
            if self.crystal_sound:
                self.crystal_sound.volume = 1.0

    def play_flip_sound(self):
        if self.sound_manager.is_muted():
            return
        if self.flip_sound:
            try:
                if self.flip_sound.state == 'play':
                    self.flip_sound.stop()
                self.flip_sound.play()
            except Exception:
                pass

    def stop_flip_sound(self):
        if self.flip_sound and self.flip_sound.state == 'play':
            self.flip_sound.stop()

    def play_crystal_sound(self):
        if self.sound_manager.is_muted():
            return
        if self.crystal_sound:
            try:
                if self.crystal_sound.state == 'play':
                    self.crystal_sound.stop()
                self.crystal_sound.play()
            except Exception:
                pass

    def stop_crystal_sound(self):
        if self.crystal_sound and self.crystal_sound.state == 'play':
            self.crystal_sound.stop()

    def setup_game_ui(self):
        self.check_file(self.spritesheet_path_1)
        self.check_file(self.spritesheet_path_2)
        self.check_file(self.final_spritesheet_orel)
        self.check_file(self.final_spritesheet_reshka)
        self.check_file(self.orel_image)
        self.check_file(self.reshka_image)

        screen_width, screen_height = self.get_screen_size()

        self.ellipse_radius_x, self.ellipse_radius_y = self.calculate_ellipse_params()
        self.start_pos_x = self.center_pos_x
        self.start_pos_y = self.center_pos_y - self.ellipse_radius_y

        self.coin_height = self.calculate_coin_size()
        self.final_coin_size = self.calculate_final_coin_size(self.coin_height)
        self.initial_shadow_offset = self.calculate_shadow_offset(self.coin_height)
        self.final_offset_y_pixels = self.calculate_final_offset(self.coin_height)

        self.current_side = random.randint(0, 1)

        if self.current_side == 0:
            self.coin_start_side = 0
            self.coin_start_frame = 0
            initial_spritesheet = self.spritesheet_path_1
        else:
            self.coin_start_side = 1
            self.coin_start_frame = 0
            initial_spritesheet = self.spritesheet_path_2

        spritesheet_paths = {
            'heads': self.spritesheet_path_1,
            'tails': self.spritesheet_path_2
        }

        self.coin = SpritesheetCoin(
            spritesheet_paths=spritesheet_paths,
            frame_width=128,
            frame_height=128,
            cols=12,
            rows=9,
            total_frames=108,
            start_frame=self.coin_start_frame,
            rotation_angle=0,
            size_hint=(None, None),
            size=(self.coin_height, self.coin_height),
            pos_hint={'center_x': self.start_pos_x, 'center_y': self.start_pos_y},
            allow_stretch=True,
            mipmap=False,
            shadow_offset_x=0,
            shadow_offset_y=self.initial_shadow_offset,
            shadow_scale_y=1.0,
            shadow_alpha=0.5,
            coin_opacity=1.0
        )

        self.coin.load_spritesheet(initial_spritesheet)
        if self.coin.frames and len(self.coin.frames) > 0:
            self.coin.texture = self.coin.frames[0]
        self.coin.ellipse_offset_x = 0
        self.coin.ellipse_offset_y = -self.ellipse_radius_y
        self.coin.spiral_factor = 1.0
        self.layout.add_widget(self.coin)

        self.final_coin = FinalSpritesheetCoin(
            spritesheet_path=self.final_spritesheet_orel,
            frame_width=128, frame_height=128,
            cols=6, rows=6, total_frames=36,
            start_frame=0,
            size_hint=(None, None),
            size=(self.final_coin_size, self.final_coin_size),
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
            allow_stretch=True,
            mipmap=True,
            shadow_offset_x=0,
            shadow_offset_y=self.initial_shadow_offset,
            shadow_scale_y=1.0,
            shadow_alpha=0.5,
            coin_opacity=1.0,
            opacity=0
        )
        self.layout.add_widget(self.final_coin)

        self.particle_system = ParticleSystem(num_particles=30)
        self.layout.add_widget(self.particle_system)

        self.fullscreen_touch_area = FullScreenTouchArea()
        self.fullscreen_touch_area.is_enabled = False
        self.layout.add_widget(self.fullscreen_touch_area)

        touch_area_size = min(0.4, 0.4 * (screen_width / 400))
        self.touch_area = TouchArea(
            size_hint=(touch_area_size, touch_area_size),
            pos_hint={'center_x': self.start_pos_x, 'center_y': self.start_pos_y},
        )
        self.layout.add_widget(self.touch_area)

        self._raise_back_button()
        self._update_button_position()
        self._ensure_ellipse_debug_overlay()

    def _cancel_spiral_clock(self):
        ev = getattr(self, '_spiral_clock_ev', None)
        if ev is not None:
            try:
                ev.cancel()
            except Exception:
                pass
            self._spiral_clock_ev = None

    def create_spiral_animation(self, duration=8.0, rotations=3, direction=1):
        self._cancel_spiral_clock()
        start_angle = math.pi
        end_angle = start_angle + (2 * math.pi * rotations * direction)
        state = {'elapsed': 0.0, 'completed': False}
        driver = Widget()

        def _tick(dt):
            if state['completed'] or self.coin is None or self.return_animation_active:
                self._cancel_spiral_clock()
                return False
            state['elapsed'] += dt
            t = min(1.0, state['elapsed'] / max(0.001, duration))
            current_angle = start_angle + (end_angle - start_angle) * t
            self.coin.ellipse_offset_x = self.ellipse_radius_x * math.sin(current_angle)
            self.coin.ellipse_offset_y = self.ellipse_radius_y * math.cos(current_angle)
            self.coin.spiral_factor = 1.0 - t
            if t >= 1.0:
                state['completed'] = True
                self._cancel_spiral_clock()
                driver.dispatch('on_complete', self.coin)
                return False
            return True

        class _SpiralHandle:
            def __init__(self, screen, tick_fn, on_done_holder):
                self._screen = screen
                self._tick_fn = tick_fn
                self._on_done_holder = on_done_holder

            def bind(self, on_complete=None):
                self._on_done_holder['cb'] = on_complete

            def start(self, target_widget):
                self._screen._cancel_spiral_clock()
                self._screen._spiral_clock_ev = Clock.schedule_interval(self._tick_fn, 0)

        done_holder = {'cb': None}

        def _fire_complete(anim_obj, coin_obj):
            cb = done_holder.get('cb')
            if callable(cb):
                cb(anim_obj, coin_obj)

        driver.dispatch = lambda ev_name, coin_obj: _fire_complete(driver, coin_obj) if ev_name == 'on_complete' else None
        return _SpiralHandle(self, _tick, done_holder)

    def _direction_label(self, direction):
        return "ПРОТИВ ЧАСОВОЙ" if direction == 1 else "ПО ЧАСОВОЙ"

    def _on_coin_tap(self):
        if self.is_animating:
            return
        if self.final_coin and self.final_coin.opacity == 1 and not self.final_coin.is_animating:
            self.return_coin_to_start()
            return
        if not self.coin.is_animating and not self.final_coin.is_animating:
            if not self._can_play():
                self._flash_token_counter()
                return
            self.rotation_direction = random.choice([1, -1])
            self.flip_coin()

    def _on_coin_swipe(self, dx, dy):
        if self.is_animating:
            return
        if self.final_coin and self.final_coin.opacity == 1 and not self.final_coin.is_animating:
            self.return_coin_to_start()
            return
        if not self.coin.is_animating and not self.final_coin.is_animating:
            if not self._can_play():
                self._flash_token_counter()
                return
            if dy < 0:
                self.rotation_direction = 1
            elif dy > 0:
                self.rotation_direction = -1
            else:
                self.rotation_direction = random.choice([1, -1])
            self.flip_coin()

    def set_animating_state(self, animating):
        self.is_animating = animating
        if self.touch_area:
            self.touch_area.is_enabled = not animating
        self._set_ad_button_active(not animating, animate=True)

    def flip_coin(self):
        if self.coin.is_animating:
            return

        if not self._try_place_bet():
            self._flash_token_counter()
            return

        self._coin_launches += 1
        Logger.info(f"[COIN] Запуск монеты #{self._coin_launches} (ads_on_screen={self._ads_watched_on_screen})")

        self._block_debug_overlay_buttons()

        self._show_light_background()
        self.set_animating_state(True)
        if self.fullscreen_touch_area:
            self.fullscreen_touch_area.is_enabled = False
        if self.final_coin:
            self.final_coin.stop_animation()
            self.final_coin.opacity = 0
        self.vibrate_long()
        Clock.schedule_once(lambda dt: self.play_flip_sound(), 0.3)
        if self.particle_system:
            self.particle_system.set_glow_mode(True)
        result = random.randint(0, 1)
        if result == 0:
            spritesheet_to_use = self.spritesheet_path_1
            self.heads_count += 1
        else:
            spritesheet_to_use = self.spritesheet_path_2
            self.tails_count += 1
        self.total_flips += 1
        self.coin.load_spritesheet(spritesheet_to_use)
        self.coin.reset_to_first_animation(0)
        self.coin.shadow_offset_y = self.initial_shadow_offset
        self.current_shadow_offset = self.initial_shadow_offset
        self.coin.ellipse_offset_x = 0
        self.coin.ellipse_offset_y = -self.ellipse_radius_y
        self.coin.spiral_factor = 1.0
        self.coin.extra_offset_x = 0
        self.coin.extra_offset_y = 0

        base_fps = 50
        base_frame_step = 1
        spiral_duration = 8.0
        center_rotation_duration = 2.0
        rotations = 3

        self.coin.set_animation_range(0, 11)
        self.coin.start_animation(fps=base_fps, frame_step=base_frame_step)

        spiral_anim = self.create_spiral_animation(
            spiral_duration, rotations, direction=self.rotation_direction
        )

        def on_spiral_complete(animation, coin):
            if self.coin is not None and not self.return_animation_active:
                self.start_center_rotation(result, base_fps, base_frame_step,
                                           center_rotation_duration)
        spiral_anim.bind(on_complete=on_spiral_complete)
        spiral_anim.start(self.coin)

    def start_center_rotation(self, result, fps, frame_step, duration):
        if self.coin is None:
            return
        self.coin.spiral_factor = 0
        self.coin.set_animation_range(0, 11)
        self.coin.start_animation(fps=fps, frame_step=frame_step)
        Clock.schedule_once(lambda dt: self.start_final_rotation_with_offset(result, fps, frame_step)
        if self.coin is not None and not self.return_animation_active else None, duration)

    def start_final_rotation_with_offset(self, result, fps, frame_step):
        if self.coin is None:
            return
        self.coin.stop_animation()
        self.coin.set_animation_range(12, 107)
        frames_to_play = 96
        frame_duration = 1.0 / fps
        total_duration = frames_to_play * frame_duration
        self.coin.current_frame = 12
        self.coin.texture = self.coin.frames[12]

        offset_anim = Animation(
            extra_offset_y=self.final_offset_y_pixels,
            duration=total_duration, t='linear'
        )
        target_shadow_offset = self.initial_shadow_offset * 0.1
        shadow_anim = Animation(
            shadow_offset_y=target_shadow_offset,
            duration=total_duration, t='linear'
        )
        self.coin.is_animating = True

        vibration_interval = 0.25
        vibration_duration_ms = 40
        self.vibration_event = Clock.schedule_interval(
            lambda dt: self.vibrate_custom(vibration_duration_ms),
            vibration_interval
        )
        Clock.schedule_once(lambda dt: self.stop_vibration(), total_duration)

        def update_frame(dt):
            if self.coin is None or not self.coin.is_animating:
                self._final_frame_clock = None
                return False
            next_frame = self.coin.current_frame + 1
            if next_frame > 107:
                self._final_frame_clock = None
                self.coin.is_animating = False
                self.finish_rotation(result)
                return False
            self.coin.current_frame = next_frame
            self.coin.texture = self.coin.frames[next_frame]
            return True

        self._cancel_final_frame_clock()
        frame_interval = 1.0 / fps
        self._final_frame_clock = Clock.schedule_interval(update_frame, frame_interval)
        offset_anim.start(self.coin)
        shadow_anim.start(self.coin)

    def _cancel_final_frame_clock(self):
        ev = getattr(self, '_final_frame_clock', None)
        if ev is not None:
            try:
                ev.cancel()
            except Exception:
                pass
            self._final_frame_clock = None

    def stop_vibration(self):
        if hasattr(self, 'vibration_event') and self.vibration_event:
            self.vibration_event.cancel()
            self.vibration_event = None

    def finish_rotation(self, result):
        self._cancel_final_frame_clock()
        if self.coin is None:
            return
        if self.coin:
            self.coin.stop_animation()
        pause_duration = 0.5
        self.vibration_event_pause = Clock.schedule_interval(
            lambda dt: self.vibrate_short(), 0.2
        )
        Clock.schedule_once(lambda dt: self.stop_pause_vibration(), pause_duration)
        Clock.schedule_once(lambda dt: self.start_final_animation(result)
        if self.coin is not None and not self.return_animation_active else None, pause_duration)

    def stop_pause_vibration(self):
        if hasattr(self, 'vibration_event_pause') and self.vibration_event_pause:
            self.vibration_event_pause.cancel()
            self.vibration_event_pause = None

    def start_final_animation(self, result):
        if self.final_coin is None:
            return
        if self.coin:
            self.coin.opacity = 0
        if result == 0:
            final_spritesheet = self.final_spritesheet_orel
        else:
            final_spritesheet = self.final_spritesheet_reshka
        self.final_coin.load_spritesheet(final_spritesheet)
        self.final_coin.opacity = 1
        self.final_coin.size = (self.coin_height, self.coin_height)
        self.final_coin.pos_hint = {'center_x': self.center_pos_x, 'center_y': self.center_pos_y}
        self.final_coin.shadow_offset_x = 0
        self.final_coin.shadow_offset_y = self.initial_shadow_offset
        self.final_coin.shadow_scale_y = 1.0
        self.final_coin.shadow_alpha = 0.5
        self.final_coin.coin_opacity = 1.0
        self.final_coin.pos = self.final_coin.pos
        self.final_coin.size = self.final_coin.size

        animation_duration = 1.5
        target_size = self.final_coin_size
        frame_fps = 36 / animation_duration
        self.final_coin.start_animation(fps=frame_fps, loop=False)

        grow_anim = Animation(
            size=(target_size, target_size),
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
            duration=animation_duration, t='linear'
        )
        shadow_move_anim = Animation(
            shadow_offset_y=-self.coin_height * 15,
            shadow_alpha=0.5,
            duration=animation_duration, t='linear'
        )

        def on_grow_complete(animation, coin):
            self.play_crystal_sound()
            self.vibrate_custom(200)
            if self.particle_system:
                self.particle_system.set_glow_mode(False)
            self._finalize_light_background()
            self.set_animating_state(False)
            if self.fullscreen_touch_area:
                self.fullscreen_touch_area.is_enabled = True
            self._apply_bet_result(result)
            self._unblock_debug_overlay_buttons()

        grow_anim.bind(on_complete=on_grow_complete)
        grow_anim.start(self.final_coin)
        shadow_move_anim.start(self.final_coin)
        self.stop_flip_sound()
        self.current_side = result

    def return_coin_to_start(self):
        self._cancel_spiral_clock()
        self._cancel_final_frame_clock()
        self.set_animating_state(True)
        if self.fullscreen_touch_area:
            self.fullscreen_touch_area.is_enabled = False
        self.return_animation_active = True
        self.stop_crystal_sound()
        self._show_dark_background()
        if self.final_coin:
            self.final_coin.stop_animation()
            self.final_coin.opacity = 0
        if self.coin:
            self.coin.opacity = 1
            if self.current_side == 0:
                self.coin.load_spritesheet(self.spritesheet_path_1)
            else:
                self.coin.load_spritesheet(self.spritesheet_path_2)
            if self.coin.frames and len(self.coin.frames) > 0:
                self.coin.texture = self.coin.frames[0]
            self.coin.shadow_offset_x = 0
            self.coin.shadow_offset_y = -Window.height
            self.coin.shadow_scale_y = 1.0
            self.coin.shadow_alpha = 0.5
            self.coin.pos_hint = {'center_x': 0.5, 'center_y': 0.5}
            self.coin.size = (self.final_coin_size, self.final_coin_size)

        return_anim = Animation(
            size=(self.coin_height, self.coin_height),
            pos_hint={'center_x': self.start_pos_x, 'center_y': self.start_pos_y},
            duration=1.2, t='out_quad'
        )
        shadow_return_anim = Animation(
            shadow_offset_y=self.initial_shadow_offset,
            shadow_offset_x=0,
            duration=1.2, t='out_quad'
        )

        def on_return_complete(animation, coin):
            self.return_animation_active = False
            self.set_animating_state(False)
            self._unblock_debug_overlay_buttons()
            self._place_coin_at_start()
            self._maybe_trigger_forced_ad()

        return_anim.bind(on_complete=on_return_complete)
        return_anim.start(self.coin)
        shadow_return_anim.start(self.coin)