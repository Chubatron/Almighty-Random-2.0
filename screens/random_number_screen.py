# random_number_screen.py

from kivy.uix.image import Image
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.image import Image as KivyImage
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.graphics import PushMatrix, PopMatrix, Rotate, Translate, Color, Rectangle, Line
from kivy.core.window import Window
from kivy.uix.widget import Widget
from kivy.core.image import Image as CoreImage
from kivy.uix.popup import Popup
from kivy.uix.boxlayout import BoxLayout
from kivy.graphics import Color, Rectangle
from kivy.utils import platform
from kivy.core.audio import SoundLoader
from kivy.app import App  # ✅ FIX: для on_resume
from kivy.logger import Logger
import os
import json
import random
from datetime import datetime

from screens.base_game_screen import BaseGameScreen
from screens.random_number.modal_number_input import SimpleNumberInputPopup, CustomModal
from screens.random_number.history_popup import HistoryPopup, set_random_number_screen
from sound_manager import SoundManager
from lucky_token import LuckyToken
from components.token_widget import TokenWidget
from components.ad_button import AdButton

DEBUG_MODE = False
DEBUG_TOKEN_WIDGET = True

# ✅ ВКЛЮЧИТЬ ЛОГИ ЗВУКОВ
DEBUG_SOUND = True

HISTORY_FILE = 'random_numbers_history.txt'
STATE_FILE = 'random_number_state.json'

_history_state = {
    'generation_counter': 0,
    'last_range': "0 - 1000"
}

_range_state = {
    'min_value': 0,
    'max_value': 1000
}


def load_range_state():
    global _range_state
    global _history_state
    try:
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                _range_state['min_value'] = data.get('min_value', 0)
                _range_state['max_value'] = data.get('max_value', 1000)
                print(
                    f"[STATE LOAD] Загружен диапазон: MIN={_range_state['min_value']}, MAX={_range_state['max_value']}")

                saved_range = f"{_range_state['min_value']} - {_range_state['max_value']}"
                _history_state['last_range'] = saved_range
                print(f"[STATE LOAD] Восстановлен last_range: {saved_range}")

                if 'generation_counter' in data:
                    _history_state['generation_counter'] = data['generation_counter']
                    print(f"[STATE LOAD] Восстановлен счётчик: {_history_state['generation_counter']}")
        else:
            print(f"[STATE LOAD] Файл состояния не найден, используем значения по умолчанию: MIN=0, MAX=1000")
            _history_state['last_range'] = "0 - 1000"
            _history_state['generation_counter'] = 0
    except Exception as e:
        print(f"[STATE LOAD] Ошибка загрузки состояния: {e}")
        _history_state['last_range'] = "0 - 1000"
        _history_state['generation_counter'] = 0


def save_range_state(min_val, max_val):
    global _range_state
    global _history_state
    try:
        _range_state['min_value'] = min_val
        _range_state['max_value'] = max_val
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump({
                'min_value': min_val,
                'max_value': max_val,
                'generation_counter': _history_state['generation_counter']
            }, f, ensure_ascii=False, indent=2)
        print(f"[STATE SAVE] Сохранён диапазон: MIN={min_val}, MAX={max_val}")
        print(f"[STATE SAVE] Сохранён счётчик: {_history_state['generation_counter']}")
    except Exception as e:
        print(f"[STATE SAVE] Ошибка сохранения состояния: {e}")


load_range_state()


class AdaptiveBackground(Image):
    def __init__(self, source='', **kwargs):
        super().__init__(**kwargs)
        self.source = source
        self.allow_stretch = True
        self.keep_ratio = False
        self.size_hint = (1, 1)
        self.pos_hint = {'x': 0, 'y': 0}


class SemiTransparentBackground(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(0, 0, 0, 0.1)
            self.bg_rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_bg, size=self._update_bg)

    def _update_bg(self, *args):
        self.bg_rect.pos = self.pos
        self.bg_rect.size = self.size


class ImageButton(ButtonBehavior, KivyImage):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._click_sound = None
        self._sound_manager = SoundManager()
        self._load_click_sound()

    def _load_click_sound(self):
        try:
            sound_path = 'assets/sounds/Schpun.ogg'
            if os.path.exists(sound_path):
                self._click_sound = SoundLoader.load(sound_path)
                if self._click_sound:
                    self._click_sound.volume = 0.6
        except Exception:
            pass

    def play_click_sound(self):
        if self._sound_manager.is_muted():
            return
        if self._click_sound:
            try:
                if self._click_sound.state == 'play':
                    self._click_sound.stop()
                self._click_sound.play()
            except Exception:
                pass

    def on_press(self):
        self.play_click_sound()
        super().on_press()


class SpriteSheetButton(ButtonBehavior, Widget):
    WIDGET_WIDTH_COEFF = 0.068
    WIDGET_HEIGHT_COEFF = 0.33

    def __init__(self, button_index=0, sprite_sheet_path='assets/sprites/numbers_spritesheet.png', **kwargs):
        super().__init__(**kwargs)
        self.button_index = button_index
        self.sprite_sheet_path = sprite_sheet_path
        self.sprite_image = None
        self.sprite_texture_region = None
        self.current_col = 0
        self.current_row = 0
        self.frame_width = 54
        self.frame_height = 140
        self.is_animating = False
        self.total_frames_for_animation = 0
        self._sound_manager = SoundManager()
        self._end_sound = None
        self._end_sound_played = False
        self._load_end_sound()

        self._update_size_from_window()

        print(f"[SPRITE INIT] Создана кнопка {button_index} с путём: {sprite_sheet_path}")

    def _update_size_from_window(self):
        self.size_hint = (None, None)
        self.width = Window.width * self.WIDGET_WIDTH_COEFF
        self.height = Window.height * self.WIDGET_HEIGHT_COEFF
        if getattr(self, 'sprite_image', None):
            self.sprite_image.size = (self.width, self.height)

    def update_size(self):
        self._update_size_from_window()

    def _load_end_sound(self):
        try:
            sound_path = 'assets/sounds/r_number/end.ogg'
            if os.path.exists(sound_path):
                self._end_sound = SoundLoader.load(sound_path)
                if self._end_sound:
                    self._end_sound.volume = 0.5
                    if DEBUG_SOUND:
                        print(f"🔊 [SOUND] SpriteSheetButton[{self.button_index}] загрузил end.ogg "
                              f"(id={id(self._end_sound)})")
        except Exception:
            pass

    def play_end_sound(self):
        if self._sound_manager.is_muted():
            return
        if self._end_sound and not self._end_sound_played:
            try:
                if DEBUG_SOUND:
                    print(f"▶️ [SOUND] SpriteSheetButton[{self.button_index}] play end.ogg "
                          f"(id={id(self._end_sound)}, state={self._end_sound.state})")
                if self._end_sound.state == 'play':
                    self._end_sound.stop()
                self._end_sound.play()
                self._end_sound_played = True
            except Exception as e:
                if DEBUG_SOUND:
                    print(f"❌ [SOUND] SpriteSheetButton[{self.button_index}] ошибка play: {e}")

    def stop_animation(self):
        if self.is_animating:
            self.is_animating = False
            if DEBUG_SOUND:
                print(f"⏹️ [SOUND] SpriteSheetButton[{self.button_index}] stop_animation()")

    def set_frame(self, col, row):
        if 0 <= col < 10 and 0 <= row < 12:
            self._load_sprite(col, row)

    def animate_to_frame(self, target_col, target_row, duration=1.0, on_complete=None):
        if self.is_animating:
            return 0

        self.is_animating = True
        self._end_sound_played = False

        current_frame = self.current_col * 12 + (11 - self.current_row)
        target_frame = target_col * 12 + (11 - target_row)

        if current_frame <= target_frame:
            frames_to_target = target_frame - current_frame
        else:
            frames_to_target = (120 - current_frame) + target_frame

        total_frames = frames_to_target + 240
        self.total_frames_for_animation = total_frames

        step_duration = duration / total_frames
        sound_trigger_step = total_frames - int(0.3 / step_duration)
        if sound_trigger_step < 0:
            sound_trigger_step = 0

        steps_passed = 0

        def next_frame(dt):
            nonlocal steps_passed

            if not self.is_animating:
                if on_complete:
                    on_complete()
                return

            current_frame = self.current_col * 12 + (11 - self.current_row)
            next_frame_num = (current_frame + 1) % 120

            next_col = next_frame_num // 12
            next_row = 11 - (next_frame_num % 12)

            self._load_sprite(next_col, next_row)
            steps_passed += 1

            if not self._end_sound_played and steps_passed >= sound_trigger_step:
                self.play_end_sound()

            if steps_passed >= total_frames:
                self._load_sprite(target_col, target_row)
                self.is_animating = False
                if not self._end_sound_played:
                    self.play_end_sound()
                if on_complete:
                    on_complete()
            else:
                Clock.schedule_once(next_frame, step_duration)

        Clock.schedule_once(next_frame, step_duration)
        return total_frames

    def _load_sprite(self, col, row):
        try:
            sprite_sheet = CoreImage(self.sprite_sheet_path)
            texture_height = sprite_sheet.texture.height

            y_offset = texture_height - ((row + 1) * self.frame_height)
            x_offset = col * self.frame_width

            if x_offset + self.frame_width <= sprite_sheet.texture.width and \
                    y_offset >= 0 and y_offset + self.frame_height <= texture_height:

                self.sprite_texture_region = sprite_sheet.texture.get_region(
                    x=x_offset, y=y_offset,
                    width=self.frame_width, height=self.frame_height
                )

                if self.sprite_image is None:
                    self.sprite_image = KivyImage(
                        texture=self.sprite_texture_region,
                        allow_stretch=True, keep_ratio=False,
                        size=(self.width, self.height), pos=(self.x, self.y)
                    )
                    self.add_widget(self.sprite_image)
                    self.bind(pos=self._update_image_position, size=self._update_image_size)
                else:
                    self.sprite_image.texture = self.sprite_texture_region

                self.current_col = col
                self.current_row = row

        except Exception as e:
            print(f"[LOAD_SPRITE] ОШИБКА: {e}")

    def _update_image_position(self, instance, value):
        if self.sprite_image:
            self.sprite_image.pos = (self.x, self.y)

    def _update_image_size(self, instance, value):
        if self.sprite_image:
            self.sprite_image.size = (self.width, self.height)

    def on_press(self):
        pass

    def on_release(self):
        pass


class NeonButton(ButtonBehavior, KivyImage):
    def __init__(self, text='', text_color=(1, 1, 1, 1), text_size=30, debug_color=None, value=None, **kwargs):
        super().__init__(**kwargs)
        self.base_text = text
        self.value = value
        self.text_color = text_color
        self.text_size = text_size
        self.text_label = None
        self.debug_color = debug_color
        self.allow_stretch = True
        self.keep_ratio = False
        self._click_sound = None
        self._sound_manager = SoundManager()

        Clock.schedule_once(self._load_click_sound, 0.1)
        Clock.schedule_once(self._create_label, 0.2)

    def _load_click_sound(self, dt):
        try:
            sound_path = 'assets/sounds/Schpun.ogg'
            if os.path.exists(sound_path):
                self._click_sound = SoundLoader.load(sound_path)
                if self._click_sound:
                    self._click_sound.volume = 0.6
        except Exception:
            pass

    def play_click_sound(self):
        if self._sound_manager.is_muted():
            return
        if self._click_sound:
            try:
                if self._click_sound.state == 'play':
                    self._click_sound.stop()
                self._click_sound.play()
            except Exception:
                pass

    def update_value(self, new_value):
        self.value = new_value
        if self.text_label:
            if self.value is not None and self.base_text in ["MIN", "MAX"]:
                self.text_label.text = f"{self.base_text}: {self.value}"
            else:
                self.text_label.text = self.base_text
            Clock.schedule_once(lambda dt: self._update_text_pos(), 0.05)

    def _create_label(self, dt):
        if self.text_label:
            return
        if not self.parent or self.width == 0 or self.height == 0:
            Clock.schedule_once(self._create_label, 0.1)
            return

        display_text = self.base_text
        if self.value is not None and self.base_text in ["MIN", "MAX"]:
            display_text = f"{self.base_text}: {self.value}"

        self.text_label = Label(
            text=display_text,
            color=self.text_color,
            font_size=self.text_size,
            size_hint=(None, None),
            halign='center', valign='middle',
            bold=True, opacity=0
        )

        center_x = self.x + self.width / 2
        center_y = self.y + self.height / 2
        self.text_label.text_size = (None, None)
        self.text_label.size = self.text_label.texture_size

        with self.text_label.canvas.before:
            PushMatrix()
            Translate(center_x, center_y, 0)
            Translate(-center_x, -center_y, 0)

        with self.text_label.canvas.after:
            PopMatrix()

        self.text_label.pos = (center_x - self.text_label.width / 2, center_y - self.text_label.height / 2)
        self.parent.add_widget(self.text_label)
        self.text_label.opacity = 1
        self.bind(pos=self._update_text_pos, size=self._update_text_pos)

    def _update_text_pos(self, *args):
        if not self.text_label or not self.text_label.parent:
            return
        center_x = self.x + self.width / 2
        center_y = self.y + self.height / 2

        self.text_label.canvas.before.clear()
        self.text_label.canvas.after.clear()
        self.text_label.text_size = (None, None)
        self.text_label.size = self.text_label.texture_size

        with self.text_label.canvas.before:
            PushMatrix()
            Translate(center_x, center_y, 0)
            Translate(-center_x, -center_y, 0)

        with self.text_label.canvas.after:
            PopMatrix()

        self.text_label.pos = (center_x - self.text_label.width / 2, center_y - self.text_label.height / 2)

    def on_size(self, *args):
        if self.text_label:
            new_size = min(self.height / 1.5, self.width * 0.4)
            self.text_label.font_size = max(16, min(new_size, 50))
            self._update_text_pos()

    def on_pos(self, *args):
        if self.text_label:
            self._update_text_pos()

    def on_press(self):
        self.play_click_sound()
        super().on_press()


# ==================== КЛАСС ЭКРАНА ====================
class RandomNumberScreen(BaseGameScreen):

    CHEAT_MAX_VALUE = 270788

    AD_REWARD_AMOUNT = 10
    AD_REWARD_ANIM_DELAY = 0.5

    TOKEN_SIZE_COEFF = 0.16
    TOKEN_POS_X_COEFF = 0.05
    TOKEN_POS_Y_COEFF = 0.25

    # === BACK TO MENU: размер/позиция от МЕНЬШЕЙ стороны экрана ===
    BACK_BTN_SIZE_COEFF = 0.1
    BACK_BTN_MARGIN_X_COEFF = 0.0875
    BACK_BTN_MARGIN_Y_COEFF = 0.0875
    # ================================================================

    # ===== ПОДСКАЗКА =====
    HINT_TEXT = "Set the range and generate a number"

    # Вверху по центру — над спрайтами и неоновыми кнопками
    HINT_POS = {'center_x': 0.5, 'center_y': 0.5}
    HINT_ROTATION = 0

    HINT_VISIBLE_DURATION = 3.0
    HINT_FADE_IN = 0.4
    HINT_FADE_OUT = 0.4
    HINT_START_DELAY = 1.0

    HINT_FONT_SIZE_COEFF = 0.06
    HINT_FONT_SIZE_MIN = 14

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.adaptive_background = None
        self.neon_buttons = []
        self.sprite_buttons = []
        self.buttons_created = False
        self.semi_transparent_bg = None
        self._sound_manager = SoundManager()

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

        global _range_state
        self.min_value = _range_state['min_value']
        self.max_value = _range_state['max_value']
        self.is_positive = True

        self.min_button = None
        self.max_button = None
        self.current_action = None

        global _history_state
        self.generation_counter = _history_state['generation_counter']
        self.last_range = _history_state['last_range']

        self.is_animating = False
        self._round_active = False
        self.machine_sound = None
        self.animation_completed = 0
        self.total_buttons_to_animate = 0
        self.unlocked = False
        self.machine_sound_played = False

        self._input_modal_open = False
        self._anim_lock = False

        self._active_sprite_anims = 0
        self._safety_unlock_event = None

        self._lever_sound = None
        self._reject_sound = None
        self._machine_sound_event = None
        self._leaving = False

        self._window_resize_bound = False

        self._set_value_sound = None
        self._load_set_value_sound()

        # ===== ПОДСКАЗКИ: таймеры =====
        self._hint_sequence_ev = None

        set_random_number_screen(self)

        Clock.schedule_once(lambda dt: self.set_landscape(), 0.1)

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
            'center_x': self.TOKEN_POS_X_COEFF + self.TOKEN_SIZE_COEFF * 0.5,
            'center_y': self.TOKEN_POS_Y_COEFF + self.TOKEN_SIZE_COEFF * 0.5,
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
        flag_key = "random_number_hint"
        if app is not None and hasattr(app, 'hints_shown') and app.hints_shown.get(flag_key):
            print(f"🟩 [RANDOM-HINT] '{flag_key}' уже показан — пропуск")
            return

        if app is not None:
            if not hasattr(app, 'hints_shown') or app.hints_shown is None:
                app.hints_shown = {}
            app.hints_shown[flag_key] = True

        print(f"🟩 [RANDOM-HINT] старт подсказки: {self.HINT_TEXT!r}, "
              f"font_size={self._get_hint_font_size():.1f}")

        self._cancel_hint_sequence()

        def _do(dt):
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

    # ==================== ОРИЕНТАЦИЯ ====================

    def set_landscape(self):
        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity

                requested = activity.getRequestedOrientation()
                config_orient = activity.getResources().getConfiguration().orientation
                print(f"🔍 [set_landscape] requested={requested}, "
                      f"config.orientation={config_orient}, "
                      f"Window.size={Window.size}")

                if requested == 6:
                    print("🔍 [set_landscape] уже запрошен landscape (6) — пропускаем")
                    return

                if config_orient == 2:
                    print("🔍 [set_landscape] config уже landscape — пропускаем")
                    return

                activity.setRequestedOrientation(6)
                print("🔍 [set_landscape] setRequestedOrientation(6) выполнен")
            except Exception as e:
                print(f"⚠️ [set_landscape] jnius error: {e}")
                Window.orientation = 'landscape'
        else:
            if Window.width < Window.height:
                Window.size = (700, 400)

    def set_portrait(self):
        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity
                activity.setRequestedOrientation(1)
            except Exception:
                Window.orientation = 'portrait'
        else:
            Window.size = (400, 700)

    def _save_state(self):
        global _history_state
        _history_state['generation_counter'] = self.generation_counter
        _history_state['last_range'] = self.last_range

    def _save_range(self):
        save_range_state(self.min_value, self.max_value)

    def reset_history_state(self):
        self.generation_counter = 0
        self.last_range = f"{self.min_value} - {self.max_value}"
        self._save_state()
        self._save_range()

    def update_range(self, is_min=True, new_value=None):
        if is_min:
            self.min_value = new_value
        else:
            self.max_value = new_value
        self._save_range()
        self.update_min_max_buttons()

    def is_history_file_empty(self):
        if not os.path.exists(HISTORY_FILE):
            return True
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                content = f.read().strip()
                return len(content) == 0
        except Exception:
            return True

    def save_to_history(self, number, min_val, max_val):
        self.generation_counter += 1
        current_range = f"{min_val} - {max_val}"

        try:
            file_is_empty = self.is_history_file_empty()
            range_changed = (current_range != self.last_range)
            need_write_range = file_is_empty or range_changed

            with open(HISTORY_FILE, 'a', encoding='utf-8') as f:
                if need_write_range:
                    f.write(f"{current_range}\n")
                    f.write(f"  #{self.generation_counter}.   {number}\n")
                    self.last_range = current_range
                else:
                    f.write(f"  #{self.generation_counter}.   {number}\n")

            self._save_state()
            self._save_range()
        except Exception as e:
            print(f"[ERROR] Error saving to file: {e}")

    def show_history_popup(self):
        self._input_modal_open = True
        self._update_buttons_lock_state()

        popup = HistoryPopup()

        def _on_dismiss(*args):
            self._input_modal_open = False
            self._update_buttons_lock_state()

        popup.bind(on_dismiss=_on_dismiss)
        popup.open()

    def _kill_sounds(self):
        print("\n🛑🛑🛑 [KILL-SOUNDS] НАЧАЛО остановки всех звуков")

        if self._machine_sound_event is not None:
            try:
                self._machine_sound_event.cancel()
                print(f"   ⏹️ [KILL-SOUNDS] _machine_sound_event отменён")
            except Exception as e:
                print(f"   ❌ [KILL-SOUNDS] ошибка отмены _machine_sound_event: {e}")
            self._machine_sound_event = None

        for b in self.sprite_buttons:
            try:
                b.stop_animation()
            except Exception as e:
                print(f"   ❌ [KILL-SOUNDS] ошибка stop_animation у кнопки {b.button_index}: {e}")

        targets = [
            ("_lever_sound", self._lever_sound),
            ("_reject_sound", self._reject_sound),
            ("_set_value_sound", self._set_value_sound),
            ("machine_sound", self.machine_sound),
            ("back_sound", getattr(self, 'back_sound', None)),
        ]

        for name, s in targets:
            if s is None:
                print(f"   ⚪ {name}: None — пропускаем")
                continue
            try:
                state_before = s.state
                volume_before = s.volume
                s.stop()
                state_after = s.state
                print(f"   🛑 {name}: id={id(s)}, state {state_before} → {state_after}, "
                      f"volume {volume_before:.2f}")
            except Exception as e:
                print(f"   ❌ {name}: ошибка stop(): {e}")

        for b in self.sprite_buttons:
            s = getattr(b, '_end_sound', None)
            if s is None:
                continue
            try:
                state_before = s.state
                s.stop()
                state_after = s.state
                print(f"   🛑 end_sound[{b.button_index}]: id={id(s)}, "
                      f"state {state_before} → {state_after}")
            except Exception as e:
                print(f"   ❌ end_sound[{b.button_index}]: ошибка stop(): {e}")

        print("🛑🛑🛑 [KILL-SOUNDS] КОНЕЦ\n")

    def _get_real_layout_size(self):
        if self.layout and self.layout.width > 1 and self.layout.height > 1:
            return self.layout.width, self.layout.height
        return Window.width, Window.height

    def _debug_token_widget(self, tag=""):
        if not DEBUG_TOKEN_WIDGET:
            return
        try:
            sw, sh = self._get_real_layout_size()
            win_w, win_h = Window.width, Window.height
            print(f"\n🟡 [TOKEN-DEBUG] {tag}")
            print(f"   Window.size   : {win_w:.0f} x {win_h:.0f}")
            print(f"   Layout size   : {self.layout.width:.0f} x {self.layout.height:.0f}")

            if self.token_widget is None:
                print(f"   token_widget = None")
                return

            tw = self.token_widget
            print(f"   parent   = {tw.parent.__class__.__name__ if tw.parent else None}")
            print(f"   pos      = {tw.pos}")
            print(f"   size     = {tw.size}")
            print(f"   size_hint= {tw.size_hint}")
            print(f"   pos_hint = {getattr(tw, 'pos_hint', None)}")
            print(f"   opacity  = {tw.opacity}")
            print(f"   value    = {getattr(tw, 'value', None)}")
            print(f"   balance  = {self.tokens.get_balance()}")
            print(f"   layout.children count = {len(self.layout.children)}")
            x_ok = 0 <= tw.x <= sw
            y_ok = 0 <= tw.y <= sh
            print(f"   inside layout? x_ok={x_ok}, y_ok={y_ok}")
        except Exception as e:
            print(f"⚠️ [TOKEN-DEBUG] Ошибка: {e}")

    def _reposition_corner_widgets(self, *args):
        self._position_token_widget()
        self._update_sprite_buttons_size()
        if self.semi_transparent_bg:
            self.semi_transparent_bg.size = (Window.width, Window.height)
            self.semi_transparent_bg.pos = (0, 0)

    def _on_layout_resize(self, *args):
        self._reposition_corner_widgets()

    def _on_app_resume(self, *args):
        Clock.schedule_once(lambda dt: self._reposition_corner_widgets(), 0.05)
        Clock.schedule_once(lambda dt: self._reposition_corner_widgets(), 0.4)

    def _bind_window_resize(self):
        if self._window_resize_bound:
            return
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
        """Синхронизирует состояние кнопки рекламы с приложением и анимацией."""
        if not self.ad_button:
            return
        app = App.get_running_app()
        if app and hasattr(app, 'sync_ad_button'):
            app.sync_ad_button(self)
        else:
            locked = bool(
                self.is_animating
                or self._anim_lock
                or self._input_modal_open
                or getattr(self, '_round_active', False)
            )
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

            self.tokens.bind(on_balance_changed=self._on_balance_changed)

            self._position_token_widget()

            Clock.schedule_once(lambda dt: self._position_token_widget(), 0.1)
            Clock.schedule_once(lambda dt: self._position_token_widget(), 0.5)
            Clock.schedule_once(lambda dt: self._position_token_widget(), 1.0)

            self._bind_window_resize()

            Clock.schedule_once(lambda dt: self._debug_token_widget("+0.0 c"), 0.0)
            Clock.schedule_once(lambda dt: self._debug_token_widget("+0.5 c"), 0.5)
            Clock.schedule_once(lambda dt: self._debug_token_widget("+1.0 c"), 1.0)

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
        Logger.info(f"[RANDOM] Награда за рекламу получена (ждём закрытия): +{amount}")

    def _on_ad_not_ready(self, *args, **kwargs):
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()
        Logger.info("[RANDOM] Rewarded-реклама ещё не загружена, запущена предзагрузка")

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
                    f"[RANDOM] Начислено {amount} жетонов за рекламу, "
                    f"баланс={self.tokens.get_balance()}"
                )
            except Exception as e:
                Logger.warning(f"[RANDOM] Ошибка начисления жетонов за рекламу: {e}")
            self._schedule_reward_animation_after_ad_close(amount)

        Clock.schedule_once(lambda dt: self._sync_ad_button_state(), 0.05)

    def on_ad_button_click(self, instance):
        """Запускает rewarded-рекламу и начисляет жетоны вне анимации генерации."""
        if (
            self.is_animating
            or self._anim_lock
            or self._input_modal_open
            or getattr(self, '_round_active', False)
        ):
            Logger.info("[RANDOM] AdButton нажата во время анимации/модального окна — игнорируем")
            return

        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        app = App.get_running_app()
        started = False

        if app is not None and hasattr(app, 'show_rewarded_ad'):
            started = app.show_rewarded_ad(
                screen_name=getattr(self, 'name', 'random_number'),
                on_reward=self._on_ad_reward_earned,
                on_not_ready=self._on_ad_not_ready,
                on_closed=self._on_ad_closed,
                screen_orientation=getattr(instance, 'screen_orientation', 'landscape'),
                ad_rotation=getattr(instance, 'ad_rotation', 0.0),
            )

        if not started and platform != 'android':
            Logger.info(f"[RANDOM] ПК-режим: тестовое начисление {self.AD_REWARD_AMOUNT} жетонов за рекламу")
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

        self.token_widget.pos = (
            layout_w * self.TOKEN_POS_X_COEFF,
            layout_h * self.TOKEN_POS_Y_COEFF,
        )

        if self.ad_button:
            self._stop_ad_pulse()
            self.ad_button.sync_to_token_widget(self.token_widget)

        if DEBUG_TOKEN_WIDGET:
            print(f"🟡 [TOKEN] _position: layout={layout_w:.0f}x{layout_h:.0f}, "
                  f"size={self.token_widget.size}, pos={self.token_widget.pos}")

    def _on_window_resize(self, *args):
        print(f"🟡 [RANDOM] Window resize: "
              f"new size={Window.size}, "
              f"token={'yes' if self.token_widget else 'no'}, "
              f"sprites={len(self.sprite_buttons)}")

        self._reposition_corner_widgets()

    def _on_balance_changed(self, instance, new_balance):
        if self.token_widget:
            self.token_widget.set_value(int(new_balance))
            self.token_widget.set_state(int(new_balance) > 0)

    def _remove_token_widget(self):
        self._stop_token_pulse()
        self._stop_ad_pulse()
        try:
            self.tokens.unbind(on_balance_changed=self._on_balance_changed)
        except Exception:
            pass
        self._unbind_window_resize()
        if self.ad_button and self.ad_button.parent:
            self.layout.remove_widget(self.ad_button)
        self.ad_button = None
        if self.token_widget and self.token_widget.parent:
            self.layout.remove_widget(self.token_widget)
        self.token_widget = None

    def _update_sprite_buttons_size(self):
        for b in self.sprite_buttons:
            try:
                b.update_size()
            except Exception as e:
                print(f"⚠️ [SPRITE] update_size error: {e}")

    def on_enter(self):
        print("\n🟢🟢🟢 [ON-ENTER] Вход на экран RandomNumber")
        self._leaving = False
        self._machine_sound_event = None
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        was_first_entry = not self.buttons_created

        self.set_landscape()

        try:
            from kivy.app import App
            app = App.get_running_app()
            if hasattr(app, '_log_window_state'):
                app._log_window_state("RANDOM_ON_ENTER")
        except Exception as e:
            print(f"⚠️ [RANDOM_ON_ENTER] diag error: {e}")

        super().on_enter()

        Clock.schedule_once(lambda dt: self._update_button_position(), 0.1)
        Clock.schedule_once(lambda dt: self._update_button_position(), 0.6)
        Clock.schedule_once(lambda dt: self._update_button_position(), 1.0)

        if not self.adaptive_background:
            self.adaptive_background = AdaptiveBackground(source='assets/backgrounds/random_number_bg.png')
            self.layout.add_widget(self.adaptive_background, index=0)

        if not self.buttons_created:
            self.create_sprite_buttons()
            self.create_semi_transparent_background()
            self.create_neon_buttons()
            self.buttons_created = True

            self._update_sprite_buttons_size()
            Clock.schedule_once(lambda dt: self._update_sprite_buttons_size(), 0.1)
            Clock.schedule_once(lambda dt: self._update_sprite_buttons_size(), 0.3)
            Clock.schedule_once(lambda dt: self._update_sprite_buttons_size(), 0.6)
            Clock.schedule_once(lambda dt: self._update_sprite_buttons_size(), 1.0)
        else:
            self.update_min_max_buttons()
            self._update_sprite_buttons_size()

        self._input_modal_open = False
        self._anim_lock = False
        self._round_active = False
        self._active_sprite_anims = 0
        self._cancel_safety_unlock()
        self._update_buttons_lock_state()

        self._create_token_widget()
        self._sync_ad_button_state()

        Clock.schedule_once(lambda dt: self._debug_token_widget("on_enter +1.0 c"), 1.0)
        Clock.schedule_once(lambda dt: self._position_token_widget(), 1.0)

        self._layout_ready = True
        w, h = Window.size
        self.relayout(w, h)

        # ✅ ПОДСКАЗКА — один раз за запуск приложения
        self._start_hint_sequence()

        self.notify_ready(delay=1.0 if was_first_entry else 0.3)

        print("🟢🟢🟢 [ON-ENTER] Конец\n")

    def relayout(self, w, h):
        self._reposition_corner_widgets()
        self._update_button_position()

        if self.adaptive_background:
            try:
                self.adaptive_background.canvas.ask_update()
            except Exception:
                pass

        for b in self.neon_buttons:
            try:
                if b.text_label:
                    b._update_text_pos()
            except Exception:
                pass

    def on_leave(self):
        print("\n🔴🔴🔴 [ON-LEAVE] Выход с экрана RandomNumber")

        self._cancel_hint_sequence()
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        self._leaving = True
        self._kill_sounds()

        super().on_leave()
        self.stop_machine_sound()
        self._save_range()

        self._cancel_safety_unlock()
        self._anim_lock = False
        self._round_active = False
        self._input_modal_open = False
        self._active_sprite_anims = 0

        for button in self.neon_buttons:
            if button.text_label and button.text_label in self.layout.children:
                button.text_label.opacity = 0
                self.layout.remove_widget(button.text_label)
                button.text_label = None

        self._remove_token_widget()
        print("🔴🔴🔴 [ON-LEAVE] Конец\n")

    def create_semi_transparent_background(self):
        if self.semi_transparent_bg:
            self.layout.remove_widget(self.semi_transparent_bg)

        screen_width = Window.width
        screen_height = Window.height

        self.semi_transparent_bg = SemiTransparentBackground(
            size_hint=(None, None),
            size=(screen_width, screen_height),
            pos=(0, 0)
        )
        self.layout.add_widget(self.semi_transparent_bg)

    def create_sprite_buttons(self):
        sprite_sheet_path = 'assets/sprites/numbers_spritesheet.png'
        berry_sprite_sheet_path = 'assets/sprites/berry_spritesheet.png'

        button_positions = [
            {'x': 0.91, 'y': 0.5},
            {'x': 0.812, 'y': 0.5},
            {'x': 0.715, 'y': 0.5},
            {'x': 0.615, 'y': 0.5},
            {'x': 0.517, 'y': 0.5},
            {'x': 0.415, 'y': 0.5},
            {'x': 0.318, 'y': 0.5},
            {'x': 0.22, 'y': 0.5},
            {'x': 0.12, 'y': 0.5},
            {'x': 0.02, 'y': 0.5}
        ]

        for i, pos in enumerate(reversed(button_positions)):
            if i == 0:
                sprite_button = SpriteSheetButton(
                    button_index=i,
                    sprite_sheet_path=berry_sprite_sheet_path,
                    pos_hint={'x': pos['x'], 'y': pos['y']}
                )
                sprite_button.set_frame(0, 0)
            else:
                sprite_button = SpriteSheetButton(
                    button_index=i,
                    sprite_sheet_path=sprite_sheet_path,
                    pos_hint={'x': pos['x'], 'y': pos['y']}
                )
                sprite_button.set_frame(9, 0)

            sprite_button.button_id = i
            sprite_button.button_number = i + 1
            self.layout.add_widget(sprite_button)
            self.sprite_buttons.append(sprite_button)

    def play_machine_sound(self):
        if self._leaving:
            return
        if self._sound_manager.is_muted():
            return
        if self.machine_sound_played:
            return
        try:
            sound_path = 'assets/sounds/r_number/machine.ogg'
            if os.path.exists(sound_path):
                self.machine_sound = SoundLoader.load(sound_path)
                if self.machine_sound:
                    self.machine_sound.volume = 0.5
                    self.machine_sound.play()
                    self.machine_sound_played = True
                    if DEBUG_SOUND:
                        print(f"▶️ [SOUND] machine.ogg play (id={id(self.machine_sound)})")
        except Exception:
            pass

    def stop_machine_sound(self):
        if hasattr(self, 'machine_sound') and self.machine_sound:
            try:
                if self.machine_sound.state == 'play':
                    self.machine_sound.stop()
                    if DEBUG_SOUND:
                        print(f"🛑 [SOUND] machine.ogg stop (id={id(self.machine_sound)})")
            except Exception:
                pass

    def get_digit_coords(self, digit):
        if digit == 0:
            return (9, 0)
        else:
            return (digit - 1, 0)

    def get_sign_coords(self, is_positive):
        if is_positive:
            random_col = random.randint(0, 8)
            return random_col, 0
        else:
            return 9, 0

    def calculate_actual_duration(self, button, target_col, target_row, base_duration):
        current_frame = button.current_col * 12 + (11 - button.current_row)
        target_frame = target_col * 12 + (11 - target_row)

        if current_frame <= target_frame:
            frames_to_target = target_frame - current_frame
        else:
            frames_to_target = (120 - current_frame) + target_frame

        total_frames = frames_to_target + 240
        actual_duration = (total_frames / 120) * base_duration
        return actual_duration

    def animate_number(self, number):
        is_positive = number >= 0
        abs_number = abs(number)
        number_str = str(abs_number).zfill(9)

        sign_coords = self.get_sign_coords(is_positive)
        digit_coords = [self.get_digit_coords(int(d)) for d in number_str]

        self.animation_completed = 0
        self.total_buttons_to_animate = len(self.sprite_buttons)
        self.unlocked = False
        self.machine_sound_played = False

        self.is_animating = True
        self._anim_lock = True
        self._round_active = True
        self._set_neon_buttons_enabled(False)
        self._sync_ad_button_state()

        self._cancel_safety_unlock()

        ANIMATION_DURATION = 1.5
        BUTTON_DELAY = 0.1

        button_timings = []
        anim_plan = []

        sign_button = self.sprite_buttons[0]
        sign_actual_duration = self.calculate_actual_duration(
            sign_button, sign_coords[0], sign_coords[1], ANIMATION_DURATION
        )
        anim_plan.append((sign_button, sign_coords[0], sign_coords[1],
                          0.0, sign_actual_duration))
        button_timings.append(sign_actual_duration)

        for i, (col, row) in enumerate(digit_coords, start=1):
            button = self.sprite_buttons[i]
            delay = i * BUTTON_DELAY
            actual_duration = self.calculate_actual_duration(button, col, row, ANIMATION_DURATION)
            anim_plan.append((button, col, row, delay, actual_duration))
            button_timings.append(delay + actual_duration)

        max_duration = max(button_timings) if button_timings else 0.0

        last_index = 0
        best_time = -1.0
        for idx, (btn, c, r, delay, ad) in enumerate(anim_plan):
            total_time = delay + ad
            if total_time > best_time:
                best_time = total_time
                last_index = idx

        self._active_sprite_anims = len(anim_plan)

        for idx, (btn, c, r, delay, ad) in enumerate(anim_plan):
            is_last = (idx == last_index)

            def make_on_complete(is_last_flag=is_last):
                def _on_complete():
                    self.vibrate_medium()

                    self._active_sprite_anims -= 1
                    if self._active_sprite_anims <= 0 or is_last_flag:
                        self._active_sprite_anims = 0
                        self._finish_animation_unlock()
                return _on_complete

            if delay <= 0:
                btn.animate_to_frame(
                    c, r,
                    duration=ANIMATION_DURATION,
                    on_complete=make_on_complete()
                )
            else:
                Clock.schedule_once(
                    lambda dt, b=btn, cc=c, rr=r, cb=make_on_complete():
                    b.animate_to_frame(
                        cc, rr,
                        duration=ANIMATION_DURATION,
                        on_complete=cb
                    ),
                    delay
                )

        self._safety_unlock_event = Clock.schedule_once(
            lambda dt: self._finish_animation_unlock(force=True),
            max_duration + 3.0,
        )

        self._machine_sound_event = Clock.schedule_once(
            lambda dt: self.play_machine_sound(), 3.0
        )

    def _cancel_safety_unlock(self):
        if self._safety_unlock_event is not None:
            try:
                self._safety_unlock_event.cancel()
            except Exception:
                pass
            self._safety_unlock_event = None

    def _cancel_machine_sound_event(self):
        if self._machine_sound_event is not None:
            try:
                self._machine_sound_event.cancel()
            except Exception:
                pass
            self._machine_sound_event = None

    def _finish_animation_unlock(self, force=False):
        if not self._anim_lock:
            return
        if not force and self._active_sprite_anims > 0:
            return

        self._anim_lock = False
        self.is_animating = False
        self._round_active = False
        self.unlocked = True
        self._active_sprite_anims = 0
        self._cancel_safety_unlock()
        self._update_buttons_lock_state()
        self.stop_machine_sound()
        self._sync_ad_button_state()

    def _on_button_animation_complete(self, button_index):
        self.animation_completed += 1
        if self.animation_completed >= self.total_buttons_to_animate:
            self.stop_machine_sound()

    def _update_buttons_lock_state(self):
        enabled = (not self._anim_lock) and (not self._input_modal_open)
        self._set_neon_buttons_enabled(enabled)

    def _set_neon_buttons_enabled(self, enabled):
        for button in self.neon_buttons:
            button.disabled = not enabled
            button.opacity = 1.0 if enabled else 0.5
            if hasattr(button, 'text_label') and button.text_label:
                button.text_label.opacity = 1.0 if enabled else 0.5

    def create_neon_buttons(self):
        button_configs = [
            {"text": "MIN", "pos_hint": {'x': 0.2, 'y': 0.255}, "id": "min", "value": self.min_value},
            {"text": "MAX", "pos_hint": {'x': 0.6, 'y': 0.255}, "id": "max", "value": self.max_value},
            {"text": "LIST", "pos_hint": {'x': 0.2, 'y': 0.05}, "id": "list", "value": None},
            {"text": "GENERATE", "pos_hint": {'x': 0.6, 'y': 0.05}, "id": "generate", "value": None}
        ]

        for config in button_configs:
            button = NeonButton(
                source='assets/images/buttons/neon_button.png',
                text=config["text"], text_color=(0.2, 0.8, 1, 1),
                size_hint=(0.3, 0.15), pos_hint=config["pos_hint"],
                allow_stretch=True, value=config["value"]
            )
            button.action_id = config["id"]
            button.bind(on_press=self.on_button_press_animation)
            button.bind(on_release=lambda instance, aid=config["id"]: self.on_button_release(instance, aid))
            self.layout.add_widget(button)
            self.neon_buttons.append(button)

            if config["id"] == "min":
                self.min_button = button
            elif config["id"] == "max":
                self.max_button = button

    def update_min_max_buttons(self):
        if self.min_button:
            self.min_button.update_value(self.min_value)
        if self.max_button:
            self.max_button.update_value(self.max_value)

    def show_number_input_popup(self, action_type, current_value):
        self.current_action = action_type
        self.set_landscape()

        self._input_modal_open = True
        self._update_buttons_lock_state()

        popup = SimpleNumberInputPopup(
            current_value=current_value,
            on_submit=self.on_value_submitted
        )

        def _on_dismiss(*args):
            self._input_modal_open = False
            self._update_buttons_lock_state()

        popup.bind(on_dismiss=_on_dismiss)
        popup.open()

    def on_value_submitted(self, value):
        if value is None:
            self.current_action = None
            return

        self.play_set_value_sound()

        if self.current_action == "min":
            self.update_range(is_min=True, new_value=value)
        elif self.current_action == "max":
            self.update_range(is_min=False, new_value=value)
        self.current_action = None

    def generate_random_number(self):
        if self.min_value > self.max_value:
            self.min_value, self.max_value = self.max_value, self.min_value
            self.update_min_max_buttons()
            self._save_range()
        return random.randint(self.min_value, self.max_value) if self.min_value != self.max_value else self.min_value

    def show_warning(self, message):
        layout = BoxLayout(orientation='vertical', padding=10, spacing=10)
        layout.add_widget(Label(text=message, font_size=20, halign='center', valign='middle'))
        close_btn = Button(text="OK", size_hint=(1, 0.3))
        layout.add_widget(close_btn)

        popup = Popup(title="Warning", content=layout, size_hint=(0.7, 0.4))
        close_btn.bind(on_press=popup.dismiss)
        popup.open()

    def on_button_press_animation(self, instance):
        if self._anim_lock or self._input_modal_open:
            return
        if not self.is_animating:
            Animation(opacity=0.8, duration=0.05).start(instance)

    def play_generate_sound(self):
        if self._leaving:
            return
        if self._sound_manager.is_muted():
            return
        try:
            if self._lever_sound is None:
                sound_path = 'assets/sounds/r_number/lever.ogg'
                if os.path.exists(sound_path):
                    self._lever_sound = SoundLoader.load(sound_path)
                    if self._lever_sound:
                        self._lever_sound.volume = 0.7
                        if DEBUG_SOUND:
                            print(f"📥 [SOUND] lever.ogg загружен (id={id(self._lever_sound)})")
            if self._lever_sound:
                if DEBUG_SOUND:
                    print(f"▶️ [SOUND] lever.ogg play (id={id(self._lever_sound)}, "
                          f"state_before={self._lever_sound.state})")
                self._lever_sound.stop()
                self._lever_sound.play()
        except Exception as e:
            if DEBUG_SOUND:
                print(f"❌ [SOUND] lever.ogg ошибка: {e}")

    def play_reject_sound(self):
        if self._leaving:
            return
        if self._sound_manager.is_muted():
            return
        try:
            if self._reject_sound is None:
                sound_path = 'assets/sounds/reject.ogg'
                if os.path.exists(sound_path):
                    self._reject_sound = SoundLoader.load(sound_path)
                    if self._reject_sound:
                        self._reject_sound.volume = 0.8
                        if DEBUG_SOUND:
                            print(f"📥 [SOUND] reject.ogg загружен (id={id(self._reject_sound)})")
                else:
                    print(f"⚠️ [REJECT] Звук не найден: {sound_path}")
            if self._reject_sound:
                if DEBUG_SOUND:
                    print(f"▶️ [SOUND] reject.ogg play (id={id(self._reject_sound)}, "
                          f"state_before={self._reject_sound.state})")
                self._reject_sound.stop()
                self._reject_sound.play()
        except Exception as e:
            print(f"⚠️ [REJECT] Ошибка воспроизведения: {e}")

    def _load_set_value_sound(self):
        try:
            sound_path = 'assets/sounds/r_number/set_value2.ogg'
            if os.path.exists(sound_path):
                self._set_value_sound = SoundLoader.load(sound_path)
                if self._set_value_sound:
                    self._set_value_sound.volume = 0.8
                    if DEBUG_SOUND:
                        print(f"📥 [SOUND] set_value2.ogg загружен (id={id(self._set_value_sound)})")
                else:
                    print(f"❌ [SOUND] Не удалось загрузить set_value2.ogg")
            else:
                print(f"⚠️ [SOUND] Файл не найден: {sound_path}")
        except Exception as e:
            print(f"❌ [SOUND] Ошибка загрузки set_value2.ogg: {e}")
            self._set_value_sound = None

    def play_set_value_sound(self):
        if self._leaving:
            return
        if self._sound_manager.is_muted():
            return
        try:
            if self._set_value_sound is None:
                self._load_set_value_sound()
            if self._set_value_sound:
                if DEBUG_SOUND:
                    print(f"▶️ [SOUND] set_value2.ogg play (id={id(self._set_value_sound)}, "
                          f"state_before={self._set_value_sound.state})")
                if self._set_value_sound.state == 'play':
                    self._set_value_sound.stop()
                self._set_value_sound.play()
        except Exception as e:
            if DEBUG_SOUND:
                print(f"❌ [SOUND] set_value2.ogg ошибка: {e}")

    def _flash_token_counter(self):
        if not self.token_widget:
            return
        label = getattr(self.token_widget, 'value_label', None)
        if not label:
            return

        self.vibrate_long()

        self.play_reject_sound()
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

    def _apply_cheat_code(self):
        try:
            target_balance = int(self.min_value)
            current = self.tokens.get_balance()
            delta = target_balance - current

            if delta > 0:
                self.tokens.add(delta, reason="cheat_code")
            elif delta < 0:
                self.tokens.spend(abs(delta), reason="cheat_code")

            print(f"🎁 [CHEAT] MAX={self.CHEAT_MAX_VALUE} → "
                  f"баланс установлен на {target_balance} (было {current})")
        except Exception as e:
            print(f"⚠️ [CHEAT] Ошибка установки баланса: {e}")

    def on_button_release(self, instance, action_id):
        if self._anim_lock or self._input_modal_open or self.is_animating:
            print(f"🚫 [BUTTON] '{action_id}' заблокировано "
                  f"(anim_lock={self._anim_lock}, modal={self._input_modal_open}, animating={self.is_animating})")
            return

        Animation(opacity=1.0, duration=0.05).start(instance)

        self.vibrate_short()

        if action_id == "min":
            self.show_number_input_popup("min", self.min_value)
        elif action_id == "max":
            self.show_number_input_popup("max", self.max_value)
        elif action_id == "generate":
            is_cheat = (self.max_value == self.CHEAT_MAX_VALUE)

            if is_cheat:
                self._apply_cheat_code()
            else:
                if self.tokens.get_balance() <= 0:
                    print("🚫 [GENERATE] Нет жетонов — анимация отменена")
                    self._flash_token_counter()
                    return

                try:
                    spent = self.tokens.spend(1, reason="generate_random_number")
                    print(f"💸 [GENERATE] Списано 1 жетон, остаток: {self.tokens.get_balance()}")
                    if spent is False:
                        print("🚫 [GENERATE] spend вернул False — отмена")
                        self._flash_token_counter()
                        return
                except Exception as e:
                    print(f"⚠️ [GENERATE] spend error: {e}")
                    self._flash_token_counter()
                    return

            self.vibrate_medium()

            self.play_generate_sound()

            result = self.generate_random_number()
            if result is not None:
                self.save_to_history(result, self.min_value, self.max_value)
                self.animate_number(result)
        elif action_id == "list":
            self.show_history_popup()

    def go_to_menu(self):
        print("\n🚪🚪🚪 [GO-TO-MENU] Кнопка Back to menu нажата")

        self._cancel_hint_sequence()
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        self._leaving = True
        self._round_active = False
        self._kill_sounds()

        from main import switch_screen
        from fade_overlay import ScreenFader

        switch_screen('menu')

        delay = ScreenFader.FADE_IN_DURATION + 0.02   # 0.32 с
        Clock.schedule_once(lambda dt: self.set_portrait(), delay)

        print("🚪🚪🚪 [GO-TO-MENU] Конец\n")