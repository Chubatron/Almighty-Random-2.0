"""
Dice Screen - экран с кубиками из спрайт-листа (ландшафтная ориентация)
"""
import os
import random
import math
from kivy.app import App
from kivy.logger import Logger
from kivy.uix.image import Image
from kivy.graphics import Color, Ellipse, Line, Rotate, PushMatrix, PopMatrix
from kivy.properties import StringProperty, NumericProperty
from kivy.clock import Clock
from kivy.animation import Animation
from kivy.core.window import Window
from kivy.utils import platform
from kivy.core.audio import SoundLoader
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.image import Image as KivyImage

from screens.base_game_screen import BaseGameScreen
from screens.dice import (
    DropZone, DiceWidget, GlassWidget, ShadowWidget
)
from screens.dice.magnetic_field import MagneticField
from screens.dice.particle_effects import ParticleSystem

from components.token_widget import TokenWidget
from components.ad_button import AdButton
from lucky_token import LuckyToken


class RotatedTokenWidget(TokenWidget):
    """TokenWidget с поворотом вокруг центра."""

    rotation = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._rotate = None
        self._setup_rotation_graphics()
        self.bind(
            pos=self._update_rotation_origin,
            size=self._update_rotation_origin,
            center=self._update_rotation_origin,
            rotation=self._update_rotation_angle,
        )

    def _setup_rotation_graphics(self):
        with self.canvas.before:
            PushMatrix()
            self._rotate = Rotate(angle=self.rotation, origin=self.center)
        with self.canvas.after:
            PopMatrix()

    def _update_rotation_angle(self, instance, value):
        if self._rotate:
            self._rotate.angle = value

    def _update_rotation_origin(self, *args):
        if self._rotate:
            self._rotate.origin = (self.center_x, self.center_y)


class DiceScreen(BaseGameScreen):
    """Экран с кубиками на столе и стаканом рядом (ландшафтная ориентация)"""

    SCREEN_ORIENTATION_LANDSCAPE = 6
    SCREEN_ORIENTATION_PORTRAIT = 1

    BACK_BTN_SIZE_COEFF = 0.1
    BACK_BTN_MARGIN_X_COEFF = 0.0875
    BACK_BTN_MARGIN_Y_COEFF = 0.0875

    TOKEN_SIZE_COEFF = 0.16
    TOKEN_CENTER_X_COEFF = 0.5
    TOKEN_CENTER_Y_COEFF = 0.9

    BET_AMOUNT = 1
    SINGLE_BET_AMOUNT = 1
    DOUBLE_BET_AMOUNT = 2
    WIN_PAYOUT = 2

    # ===== РЕЖИМ 1 КУБИК: награды за значения =====
    SINGLE_PAYOUTS = {
        5: 2,
        6: 3,
    }

    # ===== РЕЖИМ 2 КУБИКА =====
    DOUBLE_SUM_PAYOUTS = {
        9: 4,
        10: 4,
        11: 4,
        12: 4,
    }
    DOUBLE_PAYOUTS = {
        1: 4,
        2: 4,
        3: 4,
        4: 6,
        5: 6,
        6: 6,
    }

    reject_sound_path = StringProperty('assets/sounds/reject.ogg')
    bonus_sound_path = StringProperty('assets/sounds/bonus.ogg')
    BONUS_STAGGER_DELAY = 0.35
    AD_REWARD_ANIM_DELAY = 0.5

    background_image = StringProperty('assets/backgrounds/dice_bg_dark.png')
    background_bright_image = StringProperty('assets/backgrounds/dice_bg.png')
    sprite_sheet_path = StringProperty('assets/sprites/spritesheet_cube.png')
    enlarge_sprite_sheet_path = StringProperty('assets/sprites/spritesheet_cube_changed.png')
    glass_sprite_sheet_path = StringProperty('assets/sprites/spritesheet_glass12.png')
    shadow_sprite_sheet_path = StringProperty('assets/sprites/spritesheet_shadow.png')

    shadow_scale_factor = NumericProperty(2.6)
    shadow_rotation = NumericProperty(0)
    shadow_offset_x_factor = NumericProperty(-0.9)
    shadow_offset_y_factor = NumericProperty(-1.25)
    shadow_opacity = NumericProperty(0.7)
    shadow_move_factor_x = NumericProperty(0.0)
    shadow_move_factor_y = NumericProperty(-1.0)

    ANIMATION_DURATION = 1.5
    FIRST_ANIMATION_DURATION = 1
    SECOND_ANIMATION_DURATION = 1

    BRIGHTNESS_CHARGE_RATE = 0.001
    BRIGHTNESS_DRAIN_RATE = 0.25
    MAX_BRIGHTNESS = 1.0
    MIN_BRIGHTNESS = 0.0

    SOUND_DELAY = 0.15

    MAGNETIC_DISTANCE_X_FACTOR = 0.8
    MAGNETIC_DISTANCE_Y_FACTOR = 0.7
    MAGNETIC_FORCE_FACTOR = 0.8

    TOKEN_ROTATION_ANGLE = 0
    reward_rotation = 0

    DICE_ROWS = 6
    DICE_COLS = 24
    DICE_ROW_TO_VALUE = (1, 2, 3, 4, 5, 6)

    HINT_SINGLE_TEXT = "Roll 5 or 6 to win"
    HINT_DOUBLE_TEXT = "Roll a double or 9+ to win"
    HINT_POS = {'center_x': 0.5, 'center_y': 0.8}
    HINT_ROTATION = 0

    HINT_VISIBLE_DURATION = 3.0
    HINT_FADE_IN = 0.4
    HINT_FADE_OUT = 0.4
    HINT_START_DELAY = 1.0

    HINT_FONT_SIZE_COEFF = 0.08
    HINT_FONT_SIZE_MIN = 14

    DEBUG_DROP_ZONE_HIGHLIGHT = False
    _z_dbg_seq = 0

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self.disappear_duration = 0.3
        self.appear_duration = 0.3
        self.overlap_time = 0.2

        self.single_dice_size = 0
        self.double_dice_size = 0
        self.large_dice_size = 0
        self.glass_size = 0
        self.shadow_size = 0

        self.START_POSITION_DICE_X = 0
        self.START_POSITION_DICE_Y = 0
        self.START_POSITION_GLASS_X = 0
        self.START_POSITION_GLASS_Y = 0
        self.SHADOW_POSITION_X = 0
        self.SHADOW_POSITION_Y = 0
        self.SHADOW_TARGET_POSITION_X = 0
        self.SHADOW_TARGET_POSITION_Y = 0

        self.dice_list = []
        self.glass = None
        self.shadow = None
        self.drop_zone = None
        self._drop_zone_debug_fill_color = None
        self._drop_zone_debug_fill_ellipse = None
        self._drop_zone_debug_border_color = None
        self._drop_zone_debug_border_line = None
        self._drag_zone_log_clock = None
        self._glass_hit_expanded_x = False
        self._last_logged_hit_bounds = None
        self._zone_touch_uid = None
        self._zone_touch_last_pos = None
        self._zone_touch_moved = False
        self._point_a_dot_color = None
        self._point_a_dot_ellipse = None
        self._resize_bound = False
        self.current_mode = 1
        self.bg_dark = None
        self.bg_bright = None
        self.is_animating = False
        self.animation_counter = 0
        self.dice_hidden = False
        self.pending_hide_dice = False

        self.glass_start_pos = None
        self.glass_target_pos = None
        self.is_at_target = True

        self.last_dice_center = None
        self.saved_point_a_position = None
        self.saved_dice_positions = []

        self.last_touch_pos = None
        self.last_touch_time = None
        self.max_speed = 0
        self.has_moved_with_dice = False

        self.total_distance_traveled = 0.0
        self.current_brightness = 0.0
        self.drain_clock = None
        self.is_charging = False
        self.is_draining_scheduled = False
        self._reset_charge_clock = None

        self.sound_glass_lower = None
        self.sound_glass_raise = None
        self.sound_dice_roll = None
        self.sound_glass_drag = None
        self.sound_dice_appear = None
        self.sound_dice_disappear = None

        self.reject_sound = None
        self.bonus_sound = None

        self.volume_fade_clock = None
        self.target_volume = 0.0

        self._last_drag_time = 0.0
        self._glass_drag_silence_clock = None

        self._reward_start_queue = []
        self._current_start_hint = None

        self.is_dice_enlarged = False
        self.is_glass_blocked = False
        self.is_dice_blocked = False

        self.magnetic_field = None
        self.particle_system = None

        self.frame_change_threshold = 40.0
        self.contact_monitor = None
        self.dice_contact_flags = {}
        self.dice_frame_accumulators = {}

        self.tokens = LuckyToken()
        self.token_widget = None
        self.ad_button = None
        self._ad_pulse_anim = None
        self._ad_base_size = None
        self._pending_ad_reward_amount = 0
        self._pending_ad_reward_earned = False
        self._pending_reward_anim_ev = None

        self._bet_placed_this_round = False
        self._placed_bet_amount = 0
        self._no_tokens_flash_shown = False
        self._last_result = None

        self._bonus_queue = 0
        self._bonus_clock = None

        self._active_reward_rotates = []

        self.input_locked = False
        self.active_drag_touch_uid = None
        self._menu_exit_pending = False
        self._menu_exit_ev = None

        self._hint_sequence_ev = None
        self._round_counter = 0
        self._post_frame_dbg_ev = None

        self._load_reject_sound()
        self._load_bonus_sound()
        self.bind(reward_rotation=self._on_reward_rotation_changed)

    # ==================== ЛОГИРОВАНИЕ ПОДЪЁМА СТАКАНА, КУБОВ И Z-ORDER ====================

    def _fmt_pair(self, pair):
        if not pair or len(pair) < 2:
            return None
        return (round(float(pair[0]), 1), round(float(pair[1]), 1))

    def _canvas_counts(self, w):
        c = getattr(w, 'canvas', None)
        if c is None:
            return None
        try:
            return (len(c.children), len(c.before.children), len(c.after.children))
        except Exception:
            return None

    def _widget_role(self, w):
        if w is None:
            return "None"
        if w is getattr(self, 'glass', None):
            return "GLASS"
        if w is getattr(self, 'shadow', None):
            return "SHADOW"
        if w is getattr(self, 'drop_zone', None):
            return "DROP_ZONE"
        if w is getattr(self, 'back_button', None):
            return "BACK"
        if w is getattr(self, 'token_widget', None):
            return "TOKEN"
        if w is getattr(self, 'ad_button', None):
            return "AD_BTN"
        if w is getattr(self, 'particle_system', None):
            return "PARTICLES"
        if w is getattr(self, 'bg_dark', None):
            return "BG_DARK"
        if w is getattr(self, 'bg_bright', None):
            return "BG_BRIGHT"
        dice_list = getattr(self, 'dice_list', None) or []
        if w in dice_list:
            return f"DICE[{dice_list.index(w)}]"
        return w.__class__.__name__

    def _dump_z_state(self, tag, extra="", schedule_after_frame=False):
        DiceScreen._z_dbg_seq += 1
        seq = DiceScreen._z_dbg_seq
        layout = getattr(self, 'layout', None)
        raw_children = list(getattr(layout, 'children', None) or [])
        z_ordered = list(reversed(raw_children))

        glass = self.glass
        glass_z = z_ordered.index(glass) if (glass is not None and glass in z_ordered) else -1
        glass_ch = raw_children.index(glass) if (glass is not None and glass in raw_children) else -1

        order_items = []
        for z_idx, w in enumerate(z_ordered):
            role = self._widget_role(w)
            op = getattr(w, 'opacity', None)
            pos = self._fmt_pair(getattr(w, 'pos', None))
            size = self._fmt_pair(getattr(w, 'size', None))
            order_items.append(f"{z_idx}:{role}@{id(w) & 0xFFFF:x}(op={op},pos={pos},sz={size})")

        Logger.info(
            f"[Z_DBG#{seq}][{tag}] round={self._round_counter} mode={self.current_mode} "
            f"count={len(self.dice_list)} is_at_target={self.is_at_target} "
            f"dice_hidden={self.dice_hidden} pending_hide={self.pending_hide_dice} "
            f"enlarged={self.is_dice_enlarged} blocked=(g:{self.is_glass_blocked},d:{self.is_dice_blocked}) "
            f"anim={self.is_animating} bright={self.current_brightness:.3f} "
            f"glass_pos={self._fmt_pair(getattr(glass, 'pos', None))} glass_z={glass_z} glass_ch={glass_ch} "
            f"start={self._fmt_pair(self.glass_start_pos)} target={self._fmt_pair(self.glass_target_pos)} "
            f"children_len={len(raw_children)} {extra}"
        )
        Logger.info(f"[Z_DBG#{seq}][ORDER_Z] {' -> '.join(order_items)}")

        for i, d in enumerate(self.dice_list):
            ch_idx = raw_children.index(d) if d in raw_children else -1
            z_idx = z_ordered.index(d) if d in z_ordered else -1
            glow = getattr(d, 'glow', None)
            glow_parent_ok = (glow.parent is layout) if (glow is not None and layout is not None) else None
            glow_ch = raw_children.index(glow) if (glow is not None and glow in raw_children) else -1
            glow_op = getattr(glow, 'opacity', None) if glow is not None else None
            glow_pos = self._fmt_pair(getattr(glow, 'pos', None)) if glow is not None else None
            Logger.info(
                f"[Z_DBG#{seq}][{tag}]  dice[{i}] id={id(d)} parent_ok={d.parent is layout} "
                f"z={z_idx} ch={ch_idx} above_glass={(z_idx > glass_z if glass_z >= 0 and z_idx >= 0 else None)} "
                f"op={d.opacity} frame={getattr(d, 'frame_index', None)} "
                f"scale_anim={getattr(d, 'is_animating_scale', None)} "
                f"pos={self._fmt_pair(d.pos)} size={self._fmt_pair(d.size)} "
                f"dice_size={round(float(getattr(d, 'dice_size', 0.0)), 1)} "
                f"orig_pos={self._fmt_pair(getattr(d, 'original_position', None))} "
                f"canvas={self._canvas_counts(d)} "
                f"glow_id={id(glow) if glow else None} glow_ok={glow_parent_ok} "
                f"glow_ch={glow_ch} glow_op={glow_op} glow_pos={glow_pos} glow_c={self._canvas_counts(glow)}"
            )

        if schedule_after_frame:
            if self._post_frame_dbg_ev is not None:
                try:
                    self._post_frame_dbg_ev.cancel()
                except Exception:
                    pass
            self._post_frame_dbg_ev = Clock.schedule_once(
                lambda _dt, s=seq, t=tag: self._dump_z_state(
                    f"{t}:POST_FRAME_50ms",
                    extra=f"from_seq={s}",
                    schedule_after_frame=False,
                ),
                0.05,
            )

    def _log_dice_snapshot(self, tag):
        self._dump_z_state(tag, schedule_after_frame=False)

    # ==================== ПОДСВЕТКА DROP ZONE (ОВАЛ, ОТЛАДКА) ====================

    def _build_oval_points(self, x, y, w, h, segments=64):
        cx = x + w / 2.0
        cy = y + h / 2.0
        rx = w / 2.0
        ry = h / 2.0
        pts = []
        for i in range(segments):
            angle = (2.0 * math.pi * i) / segments
            pts.append(cx + rx * math.cos(angle))
            pts.append(cy + ry * math.sin(angle))
        return pts

    def _get_drop_zone_oval_rect(self):
        dz = self.drop_zone
        if not dz:
            return None

        cx = cy = None
        if hasattr(dz, 'center') and isinstance(dz.center, (list, tuple)) and len(dz.center) >= 2:
            cx, cy = float(dz.center[0]), float(dz.center[1])
        elif all(hasattr(dz, a) for a in ('center_x', 'center_y')):
            cx, cy = float(dz.center_x), float(dz.center_y)

        rx = ry = None
        for rx_name, ry_name in (
            ('radius_x', 'radius_y'),
            ('rx', 'ry'),
            ('a', 'b'),
        ):
            if hasattr(dz, rx_name) and hasattr(dz, ry_name):
                rx_val = float(getattr(dz, rx_name))
                ry_val = float(getattr(dz, ry_name))
                if rx_val > 0 and ry_val > 0:
                    rx, ry = rx_val, ry_val
                    break

        if cx is not None and cy is not None and rx is not None and ry is not None:
            return (cx - rx, cy - ry, rx * 2.0, ry * 2.0)

        for attr_tuple in (('x', 'y', 'width', 'height'), ('zone_x', 'zone_y', 'zone_width', 'zone_height')):
            if all(hasattr(dz, a) for a in attr_tuple):
                x, y, w, h = (float(getattr(dz, a)) for a in attr_tuple)
                if w > 0 and h > 0:
                    return (x, y, w, h)

        if hasattr(dz, 'bounds') and dz.bounds:
            b = dz.bounds
            if len(b) >= 4:
                x1, y1, x2, y2 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
                if x2 > x1 and y2 > y1:
                    return (x1, y1, x2 - x1, y2 - y1)

        if hasattr(dz, 'get_bounds'):
            try:
                b = dz.get_bounds()
                if b and len(b) >= 4:
                    return (float(b[0]), float(b[1]), float(b[2]), float(b[3]))
            except Exception:
                pass

        return None

    def _remove_drop_zone_highlight(self):
        target = self.drop_zone if (self.drop_zone and getattr(self.drop_zone, 'canvas', None)) else getattr(self, 'layout', None)
        canvas_after = getattr(target, 'canvas', None)
        if canvas_after:
            canvas_after = canvas_after.after
            for item in (
                self._drop_zone_debug_fill_ellipse,
                self._drop_zone_debug_fill_color,
                self._drop_zone_debug_border_line,
                self._drop_zone_debug_border_color,
            ):
                if item is not None:
                    try:
                        canvas_after.remove(item)
                    except Exception:
                        pass

        self._drop_zone_debug_fill_color = None
        self._drop_zone_debug_fill_ellipse = None
        self._drop_zone_debug_border_color = None
        self._drop_zone_debug_border_line = None

    def _update_drop_zone_highlight(self):
        if not self.DEBUG_DROP_ZONE_HIGHLIGHT or not self.drop_zone or not getattr(self.drop_zone, 'canvas', None):
            self._remove_drop_zone_highlight()
            return

        rect = self._get_drop_zone_oval_rect()
        if rect is None:
            return

        x, y, w, h = rect
        oval_pts = self._build_oval_points(x, y, w, h, segments=64)
        canvas_after = self.drop_zone.canvas.after

        if (self._drop_zone_debug_fill_ellipse is None
                or self._drop_zone_debug_fill_color is None
                or self._drop_zone_debug_border_line is None
                or self._drop_zone_debug_border_color is None):
            self._remove_drop_zone_highlight()
            with canvas_after:
                self._drop_zone_debug_fill_color = Color(0.1, 0.9, 0.4, 0.18)
                self._drop_zone_debug_fill_ellipse = Ellipse(pos=(x, y), size=(w, h))
                self._drop_zone_debug_border_color = Color(0.1, 1.0, 0.45, 0.9)
                self._drop_zone_debug_border_line = Line(points=oval_pts, close=True, width=2.0)
        else:
            self._drop_zone_debug_fill_color.rgba = (0.1, 0.9, 0.4, 0.18)
            self._drop_zone_debug_fill_ellipse.pos = (x, y)
            self._drop_zone_debug_fill_ellipse.size = (w, h)
            self._drop_zone_debug_border_color.rgba = (0.1, 1.0, 0.45, 0.9)
            self._drop_zone_debug_border_line.points = oval_pts
            self._drop_zone_debug_border_line.close = True
            self._drop_zone_debug_border_line.width = 2.0

        self.drop_zone.canvas.ask_update()

    def _log_drop_zone_status_during_drag(self, dt=None):
        if not self.drop_zone:
            return
        point_a_x, point_a_y = self._get_current_point_a_position()
        in_zone = bool(self.drop_zone.check_point_in_zone(point_a_x, point_a_y))
        status = "В ЗОНЕ" if in_zone else "ВНЕ ЗОНЫ"
        print(f"[DEBUG][GLASS_DRAG 0.3s] {status} | точка А=({point_a_x:.1f}, {point_a_y:.1f})")

    def _start_drag_zone_logging(self):
        if self._drag_zone_log_clock is None:
            self._log_drop_zone_status_during_drag()
            self._drag_zone_log_clock = Clock.schedule_interval(
                self._log_drop_zone_status_during_drag, 0.3
            )

    def _stop_drag_zone_logging(self):
        if self._drag_zone_log_clock is not None:
            self._drag_zone_log_clock.cancel()
            self._drag_zone_log_clock = None

    # ==================== ЗОНА САМОНАВЕДЕНИЯ ====================

    def _get_homing_zone_bounds(self):
        if not self.dice_list or self.dice_hidden:
            return None

        total_x = 0.0
        total_y = 0.0
        for dice in self.dice_list:
            cx = float(dice.pos[0]) + float(dice.width) / 2.0
            cy = float(dice.pos[1]) + float(dice.height) / 2.0
            total_x += cx
            total_y += cy

        dice_center_x = total_x / len(self.dice_list)
        dice_center_y = total_y / len(self.dice_list)

        current_dice_size = self.single_dice_size if self.current_mode == 1 else self.double_dice_size
        if not current_dice_size or current_dice_size <= 0:
            return None

        max_distance_x = float(current_dice_size) * float(self.MAGNETIC_DISTANCE_X_FACTOR)
        max_distance_y = float(current_dice_size) * float(self.MAGNETIC_DISTANCE_Y_FACTOR)

        x = dice_center_x - max_distance_x
        y = dice_center_y - max_distance_y
        w = max_distance_x * 2.0
        h = max_distance_y * 2.0
        return (x, y, w, h, dice_center_x, dice_center_y)

    # ==================== ЗОНА СТАКАНА И ТОЧКА А ====================

    def _is_point_a_at_x_threshold(self, threshold_ratio=0.9):
        if not self.glass_start_pos or not self.glass_size:
            return False
        screen_width, _ = self.get_screen_size()
        if screen_width <= 0:
            return False
        point_a_x, _ = self._get_current_point_a_position()
        threshold_x = screen_width * threshold_ratio
        return point_a_x >= threshold_x

    def _sync_glass_hit_expansion(self):
        expanded = self._is_point_a_at_x_threshold(0.9)
        changed = (expanded != self._glass_hit_expanded_x)
        self._glass_hit_expanded_x = expanded
        if changed:
            point_a_x, point_a_y = self._get_current_point_a_position()
            screen_width, _ = self.get_screen_size()
            print(
                f"[DEBUG][GLASS_HIT] Сработал порог 90% X: expanded={expanded}, "
                f"point_a=({point_a_x:.1f}, {point_a_y:.1f}), threshold_x={screen_width * 0.9:.1f} "
                f"(screen_w={screen_width:.1f})"
            )
        return self._glass_hit_expanded_x

    def _get_glass_hit_bounds(self):
        glass = self.glass
        if not glass:
            return None
        base_w = float(glass.width) if getattr(glass, 'width', 0) > 0 else float(self.glass_size or 0)
        base_h = float(glass.height) if getattr(glass, 'height', 0) > 0 else float(self.glass_size or 0)
        if base_w <= 0 or base_h <= 0:
            return None

        self._glass_hit_expanded_x = self._is_point_a_at_x_threshold(0.9)
        base_x = float(glass.x)
        y = float(glass.y)
        h = base_h

        if self._glass_hit_expanded_x:
            w = base_w * 2.0
            right_x = base_x + base_w
            x = right_x - w
        else:
            w = base_w
            x = base_x

        bounds = (x, y, w, h)

        if self._last_logged_hit_bounds != bounds:
            self._last_logged_hit_bounds = bounds
            print(
                f"[DEBUG][GLASS_HIT] Размер зоны стакана: expanded_x={self._glass_hit_expanded_x}, "
                f"base_w={base_w:.1f} -> w={w:.1f}, h={h:.1f}, pos=({x:.1f}, {y:.1f})"
            )

        return bounds

    def is_point_in_glass_hit_zone(self, touch_x, touch_y):
        bounds = self._get_glass_hit_bounds()
        if bounds is None:
            return False
        x, y, w, h = bounds
        return (x <= touch_x <= x + w) and (y <= touch_y <= y + h)

    def _remove_glass_hit_visual(self):
        self._glass_hit_expanded_x = False
        self._last_logged_hit_bounds = None
        self._zone_touch_uid = None
        self._zone_touch_last_pos = None
        self._zone_touch_moved = False

    def _update_point_a_dot(self):
        if not getattr(self, 'layout', None) or not self.glass_start_pos or not self.glass_size:
            return

        px, py = self._get_current_point_a_position()
        dot_size = 3.0
        dot_pos = (px - dot_size / 2.0, py - dot_size / 2.0)

        if self._point_a_dot_ellipse is None or self._point_a_dot_color is None:
            with self.layout.canvas.after:
                self._point_a_dot_color = Color(1, 1, 1, 1)
                self._point_a_dot_ellipse = Ellipse(pos=dot_pos, size=(dot_size, dot_size))
        else:
            self._point_a_dot_color.rgba = (1, 1, 1, 0.5)
            self._point_a_dot_ellipse.pos = dot_pos
            self._point_a_dot_ellipse.size = (dot_size, dot_size)

        self._sync_glass_hit_expansion()

    def _remove_point_a_dot(self):
        if getattr(self, 'layout', None) and getattr(self, 'layout').canvas:
            if self._point_a_dot_ellipse is not None:
                try:
                    self.layout.canvas.after.remove(self._point_a_dot_ellipse)
                except Exception:
                    pass
                self._point_a_dot_ellipse = None
            if self._point_a_dot_color is not None:
                try:
                    self.layout.canvas.after.remove(self._point_a_dot_color)
                except Exception:
                    pass
                self._point_a_dot_color = None
        self._remove_glass_hit_visual()

    # ==================== ОРИЕНТАЦИЯ ЭКРАНА ====================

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

                if requested == self.SCREEN_ORIENTATION_LANDSCAPE or config_orient == 2:
                    return

                activity.setRequestedOrientation(self.SCREEN_ORIENTATION_LANDSCAPE)
                return
            except Exception:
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

                if requested == self.SCREEN_ORIENTATION_PORTRAIT or config_orient == 1:
                    return

                activity.setRequestedOrientation(self.SCREEN_ORIENTATION_PORTRAIT)
                return
            except Exception:
                Window.orientation = 'portrait'
        else:
            if Window.width > Window.height:
                Window.size = (400, 700)

    def _bind_resize(self):
        if not self._resize_bound:
            Window.bind(on_resize=self._on_window_resize_event)
            self._resize_bound = True

    def _unbind_resize(self):
        if self._resize_bound:
            try:
                Window.unbind(on_resize=self._on_window_resize_event)
            except Exception:
                pass
            self._resize_bound = False

    def _on_window_resize_event(self, instance, width, height):
        if self._menu_exit_pending:
            return
        self.relayout(*self.get_screen_size())
        Clock.schedule_once(lambda dt: self.relayout(*self.get_screen_size()) if not self._menu_exit_pending else None, 0)

    def _recompute_landscape_metrics(self):
        screen_width, screen_height = self.get_screen_size()
        self.single_dice_size = screen_height * 0.126
        self.double_dice_size = screen_height * 0.1
        self.large_dice_size = self.single_dice_size * 5
        self.glass_size = screen_height * 0.20
        self.shadow_size = self.glass_size * 0.9

        self.START_POSITION_DICE_X = screen_width * 0.5 - (self.single_dice_size // 2)
        self.START_POSITION_DICE_Y = screen_height * 0.25
        self.START_POSITION_GLASS_X = screen_width * 0.75
        self.START_POSITION_GLASS_Y = screen_height * 0.25

        self.SHADOW_POSITION_X = self.START_POSITION_GLASS_X + (self.glass_size * self.shadow_offset_x_factor)
        self.SHADOW_POSITION_Y = self.START_POSITION_GLASS_Y + (self.glass_size * self.shadow_offset_y_factor)

        self.glass_start_pos = (self.START_POSITION_GLASS_X, self.START_POSITION_GLASS_Y)
        self.glass_target_pos = (
            self.START_POSITION_GLASS_X + self.glass_size,
            self.START_POSITION_GLASS_Y + self.glass_size,
        )

        self.SHADOW_TARGET_POSITION_X = self.SHADOW_POSITION_X + (self.glass_size * self.shadow_move_factor_x)
        self.SHADOW_TARGET_POSITION_Y = self.SHADOW_POSITION_Y + (self.glass_size * self.shadow_move_factor_y)

    def _on_reward_rotation_changed(self, instance, value):
        for rotate_gfx in list(self._active_reward_rotates):
            try:
                rotate_gfx.angle = value
            except Exception:
                pass

    def get_screen_size(self):
        if platform == 'android':
            if self.layout and self.layout.width > 1 and self.layout.height > 1:
                w, h = float(self.layout.width), float(self.layout.height)
            else:
                w, h = Window.system_size
        else:
            if self.layout and self.layout.width > 1 and self.layout.height > 1:
                w, h = float(self.layout.width), float(self.layout.height)
            elif Window.width > 1 and Window.height > 1:
                w, h = float(Window.width), float(Window.height)
            else:
                w, h = Window.system_size

        landscape_w = max(w, h)
        landscape_h = min(w, h)
        return landscape_w, landscape_h

    # ==================== БЛОКИРОВКА ВВОДА ====================

    def _begin_input_lock(self, touch):
        if touch is None:
            return
        if self.input_locked and self.active_drag_touch_uid == touch.uid:
            return
        self.input_locked = True
        self.active_drag_touch_uid = touch.uid

    def _end_input_lock(self, touch=None):
        if touch is not None:
            if self.active_drag_touch_uid is not None and touch.uid != self.active_drag_touch_uid:
                return
        self.input_locked = False
        self.active_drag_touch_uid = None

    def _force_reset_input_lock(self):
        self.input_locked = False
        self.active_drag_touch_uid = None

    def _is_active_drag_touch(self, touch):
        if touch is None:
            return False
        return self.active_drag_touch_uid is not None and touch.uid == self.active_drag_touch_uid

    # ==================== ПЕРЕХВАТ КАСАНИЙ НА УРОВНЕ ЭКРАНА ====================

    def _is_touch_directly_on_glass(self, touch):
        if not self.glass or not self.glass.parent:
            return False
        try:
            return bool(self.glass.collide_point(touch.x, touch.y))
        except Exception:
            return False

    def on_touch_down(self, touch):
        if self.input_locked or self._menu_exit_pending:
            return True

        handled = super().on_touch_down(touch)
        if handled:
            return True

        if (self.glass and not self.is_glass_blocked and not self.is_animating
                and not self._is_touch_directly_on_glass(touch)
                and self.is_point_in_glass_hit_zone(touch.x, touch.y)):
            self._zone_touch_uid = touch.uid
            self._zone_touch_last_pos = (float(touch.x), float(touch.y))
            self._zone_touch_moved = False
            touch.grab(self)
            print(
                f"[DEBUG][GLASS_HIT] Нажатие внутри расширенной зоны стакана: "
                f"pos=({touch.x:.1f}, {touch.y:.1f}), expanded_x={self._glass_hit_expanded_x}"
            )
            return True

        return False

    def on_touch_move(self, touch):
        if self._menu_exit_pending:
            return True
        if self._zone_touch_uid is not None and touch.uid == self._zone_touch_uid:
            if self.input_locked and not self._is_active_drag_touch(touch):
                return True
            last_x, last_y = self._zone_touch_last_pos or (float(touch.x), float(touch.y))
            dx = float(touch.x) - last_x
            dy = float(touch.y) - last_y
            self._zone_touch_last_pos = (float(touch.x), float(touch.y))
            if abs(dx) > 2.0 or abs(dy) > 2.0:
                self._zone_touch_moved = True
            if dx != 0.0 or dy != 0.0:
                self._on_glass_drag(dx, dy, touch)
            return True

        if self.input_locked:
            if self._is_active_drag_touch(touch):
                return super().on_touch_move(touch)
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if self._menu_exit_pending:
            return True
        if self._zone_touch_uid is not None and touch.uid == self._zone_touch_uid:
            was_moved = self._zone_touch_moved
            self._zone_touch_uid = None
            self._zone_touch_last_pos = None
            self._zone_touch_moved = False
            try:
                touch.ungrab(self)
            except Exception:
                pass

            if was_moved or self._is_active_drag_touch(touch):
                self._on_glass_drag_end(touch)
            else:
                print(
                    f"[DEBUG][GLASS_HIT] Клик через расширенную зону стакана: "
                    f"pos=({touch.x:.1f}, {touch.y:.1f}), expanded_x={self._glass_hit_expanded_x}"
                )
                self._on_glass_click()
            return True

        if self.input_locked:
            if self._is_active_drag_touch(touch):
                return super().on_touch_up(touch)
            return True
        return super().on_touch_up(touch)

    # ==================== ПОДСКАЗКИ ====================

    def _get_hint_font_size(self):
        screen_width, screen_height = self.get_screen_size()
        base = min(screen_width, screen_height)
        size = base * self.HINT_FONT_SIZE_COEFF
        return max(self.HINT_FONT_SIZE_MIN, size)

    def _start_hint_sequence_for(self, mode):
        if mode == 'single':
            text = self.HINT_SINGLE_TEXT
            flag_key_suffix = 'single'
        else:
            text = self.HINT_DOUBLE_TEXT
            flag_key_suffix = 'double'

        app = App.get_running_app()
        flag_key = f"dice_{flag_key_suffix}"
        if app is not None and hasattr(app, 'hints_shown') and app.hints_shown.get(flag_key):
            return

        if app is not None:
            if not hasattr(app, 'hints_shown') or app.hints_shown is None:
                app.hints_shown = {}
            app.hints_shown[flag_key] = True

        self._cancel_hint_sequence()

        def _do(dt):
            self.show_hint(
                text,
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

    # ==================== НАГРАДА: ПОВОРОТ ЛЕТЯЩЕЙ МОНЕТКИ ====================

    def _build_reward_image(self, size, pos_hint):
        if isinstance(size, (list, tuple)):
            img_size = tuple(size)
        else:
            img_size = (size, size)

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
        Clock.schedule_once(lambda dt: _update_rotate_origin(), 0)
        return img

    # ==================== НАГРАДА: ЯКОРЯ ====================

    def _get_real_layout_size(self):
        if self.layout and self.layout.width > 1 and self.layout.height > 1:
            return self.layout.width, self.layout.height
        return Window.width, Window.height

    def _dice_center_hint(self, dice):
        layout_w, layout_h = self._get_real_layout_size()
        cx = dice.center_x / layout_w if layout_w > 0 else 0.5
        cy = dice.center_y / layout_h if layout_h > 0 else 0.5
        return {'center_x': cx, 'center_y': cy}

    def _build_reward_start_points(self, amount):
        if not self.dice_list:
            base = {'center_x': 0.5, 'center_y': 0.5}
            return [dict(base) for _ in range(amount)]

        if len(self.dice_list) == 1:
            base = self._dice_center_hint(self.dice_list[0])
            return [dict(base) for _ in range(amount)]

        hint_a = self._dice_center_hint(self.dice_list[0])
        hint_b = self._dice_center_hint(self.dice_list[1])

        points = []
        i = 0
        while len(points) < amount:
            points.append(dict(hint_a) if i % 2 == 0 else dict(hint_b))
            i += 1

        random.shuffle(points)
        return points

    def get_reward_start_hint(self):
        if self._current_start_hint is not None:
            return dict(self._current_start_hint)
        if self.dice_list:
            return self._dice_center_hint(self.dice_list[0])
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
        except Exception:
            pass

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

    # ==================== ЗВУКИ ====================

    def _load_reject_sound(self):
        if os.path.exists(self.reject_sound_path):
            self.reject_sound = SoundLoader.load(self.reject_sound_path)
            if self.reject_sound:
                self.reject_sound.volume = 0.8

    def _load_bonus_sound(self):
        if os.path.exists(self.bonus_sound_path):
            self.bonus_sound = SoundLoader.load(self.bonus_sound_path)
            if self.bonus_sound:
                self.bonus_sound.volume = 0.9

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

    def _play_bonus_sound(self):
        if self.sound_manager.is_muted():
            return
        if self.bonus_sound:
            try:
                if self.bonus_sound.state == 'play':
                    self.bonus_sound.stop()
                self.bonus_sound.play()
            except Exception:
                pass

    def _schedule_bonus_sounds(self, count):
        if count <= 0:
            return
        self._bonus_queue = count

        if self._bonus_clock:
            self._bonus_clock.cancel()
            self._bonus_clock = None

        def _tick(dt):
            if self._bonus_queue <= 0:
                self._bonus_clock = None
                return
            self._bonus_queue -= 1
            self._play_bonus_sound()
            if self._bonus_queue > 0:
                self._bonus_clock = Clock.schedule_once(_tick, self.BONUS_STAGGER_DELAY)
            else:
                self._bonus_clock = None

        self._bonus_clock = Clock.schedule_once(_tick, 0.0)

    # ==================== ЛОГИКА ИГРЫ: СТАВКИ ====================

    def _get_current_bet_amount(self):
        if self.current_mode == 2:
            return self.DOUBLE_BET_AMOUNT
        return self.SINGLE_BET_AMOUNT

    def _can_play(self):
        if self._bet_placed_this_round:
            return True
        return self.tokens.get_balance() >= self._get_current_bet_amount()

    def _try_place_bet(self):
        if self._bet_placed_this_round:
            return True

        bet_amount = self._get_current_bet_amount()
        if self.tokens.get_balance() < bet_amount:
            if not self._no_tokens_flash_shown:
                self._flash_token_widget(with_reject_sound=True)
                self._no_tokens_flash_shown = True
            return False

        ok = self.tokens.spend(bet_amount, reason=f"dice_bet_mode_{self.current_mode}")
        if not ok:
            self._flash_token_widget(with_reject_sound=True)
            return False

        self._bet_placed_this_round = True
        self._placed_bet_amount = bet_amount
        return True

    def _refund_bet_if_needed(self):
        if not self._bet_placed_this_round:
            return

        refund_amount = self._placed_bet_amount if self._placed_bet_amount > 0 else self._get_current_bet_amount()
        self.tokens.add(refund_amount, reason="dice_bet_refund")
        self._bet_placed_this_round = False
        self._placed_bet_amount = 0
        self._no_tokens_flash_shown = False

    def _reset_bet_flag(self):
        self._bet_placed_this_round = False
        self._placed_bet_amount = 0
        self._no_tokens_flash_shown = False

    # ==================== ЛОГИКА ИГРЫ: РЕЗУЛЬТАТ ====================

    def _frame_to_value(self, frame_index):
        if frame_index is None:
            return None
        total_frames = self.DICE_ROWS * self.DICE_COLS
        if total_frames <= 0:
            return None
        frame_index = frame_index % total_frames
        row = frame_index // self.DICE_COLS
        if 0 <= row < len(self.DICE_ROW_TO_VALUE):
            return self.DICE_ROW_TO_VALUE[row]
        return None

    def _get_dice_result_value(self, dice):
        try:
            frame = getattr(dice, 'frame_index', None)
            return self._frame_to_value(frame)
        except Exception:
            return None

    def _evaluate_result(self):
        result = {
            'win': False,
            'payout': 0,
            'mode': self.current_mode,
            'values': [],
            'sum': 0,
            'reason': '',
        }

        values = []
        for dice in self.dice_list:
            v = self._get_dice_result_value(dice)
            if v is not None:
                values.append(v)

        result['values'] = values
        if not values:
            result['reason'] = 'no_values'
            return result

        if self.current_mode == 1:
            v = values[0]
            result['sum'] = v
            if v in self.SINGLE_PAYOUTS:
                result['win'] = True
                result['payout'] = self.SINGLE_PAYOUTS[v]
                result['reason'] = f'single {v} -> payout {result["payout"]}'
            else:
                result['reason'] = f'single {v} -> no win'
            return result

        if len(values) < 2:
            result['reason'] = 'double mode but <2 dice'
            return result

        v1, v2 = values[0], values[1]
        total = v1 + v2
        result['sum'] = total
        is_double = (v1 == v2)

        if is_double:
            payout = self.DOUBLE_PAYOUTS.get(v1, 0)
            if payout > 0:
                result['win'] = True
                result['payout'] = payout
                result['reason'] = (f'double {v1}+{v2} = {total} '
                                    f'(duplicate) -> payout {payout}')
            else:
                result['reason'] = f'double {v1}+{v2} = {total} (no payout)'
            return result

        if total in self.DOUBLE_SUM_PAYOUTS:
            result['win'] = True
            result['payout'] = self.DOUBLE_SUM_PAYOUTS[total]
            result['reason'] = f'sum {total} -> payout {result["payout"]}'
        else:
            result['reason'] = f'sum {total} -> no win'

        return result

    def _apply_bet_result(self):
        result = self._evaluate_result()
        self._last_result = result

        if result['win'] and result['payout'] > 0:
            self.tokens.add(result['payout'], reason="dice_win")
            self._flash_token_widget(with_reject_sound=False)
            self.play_reward(amount=result['payout'])
            self._schedule_bonus_sounds(result['payout'])

        self._reset_bet_flag()
        return result

    # ==================== ЖЕТОН И РЕКЛАМА ====================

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

    def _create_token_widget(self):
        if not (self.token_widget and self.token_widget.parent):
            self.token_widget = RotatedTokenWidget(
                size_hint=(None, None),
                pos_hint={},
            )
            self.token_widget.rotation = self.TOKEN_ROTATION_ANGLE

            self.token_widget.set_value(self.tokens.get_balance())
            self.token_widget.set_state(self.tokens.get_balance() > 0)
            self.layout.add_widget(self.token_widget)

            self.tokens.bind(on_balance_changed=self._on_balance_changed)

            self._position_token_widget()
            self._bind_resize()

        if not (self.ad_button and self.ad_button.parent):
            self.ad_button = AdButton(
                on_ad_click=self.on_ad_button_click,
                rotation=self.TOKEN_ROTATION_ANGLE,
                screen_orientation='landscape',
                ad_rotation=0.0,
            )
            self.ad_button.attach_to_token_widget(
                self.token_widget,
                rotation=self.TOKEN_ROTATION_ANGLE,
            )
            self.layout.add_widget(self.ad_button)
        elif self.token_widget:
            self._stop_ad_pulse()
            self.ad_button.rotation = self.TOKEN_ROTATION_ANGLE
            self.ad_button.sync_to_token_widget(self.token_widget)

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
            if getattr(self, 'layout', None) is None:
                return
            self.play_reward(amount=amount)

        self._pending_reward_anim_ev = Clock.schedule_once(
            _run_delayed_reward,
            self.AD_REWARD_ANIM_DELAY,
        )

    def on_ad_button_click(self, instance):
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        app = App.get_running_app()
        started = False

        if app is not None and hasattr(app, "show_rewarded_ad"):
            started = app.show_rewarded_ad(
                screen_name=self.name or "dice",
                on_reward=self._on_ad_reward_earned,
                on_not_ready=self._on_ad_not_ready,
                on_closed=self._on_ad_closed,
                screen_orientation=getattr(instance, 'screen_orientation', 'landscape'),
                ad_rotation=getattr(instance, 'ad_rotation', 0.0),
                force_landscape=True,
            )

        if not started and platform != 'android':
            self._on_ad_reward_earned("lucky_token", 1)
            self._on_ad_closed(True)

    def _on_ad_reward_earned(self, reward_type, reward_amount):
        try:
            amount = int(reward_amount)
        except Exception:
            amount = 1
        if amount <= 0:
            amount = 1
        self._pending_ad_reward_amount = amount
        self._pending_ad_reward_earned = True

    def _on_ad_not_ready(self):
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

    def _on_ad_closed(self, earned):
        was_earned = bool(earned) or self._pending_ad_reward_earned
        amount = self._pending_ad_reward_amount if self._pending_ad_reward_amount > 0 else 1
        self._clear_pending_ad_reward()

        if not was_earned:
            return

        self.tokens.add(amount, reason="admob_rewarded_dice")
        self._schedule_reward_animation_after_ad_close(amount)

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
        self.token_widget.rotation = self.TOKEN_ROTATION_ANGLE

        if self.ad_button:
            self._stop_ad_pulse()
            self.ad_button.rotation = self.TOKEN_ROTATION_ANGLE
            self.ad_button.sync_to_token_widget(self.token_widget)

    def _on_window_resize(self, *args):
        if self._menu_exit_pending:
            return
        self._position_token_widget()

    def _on_balance_changed(self, instance, new_balance):
        if self.token_widget:
            self.token_widget.set_value(int(new_balance))
            self.token_widget.set_state(int(new_balance) > 0)

    def _remove_token_widget(self):
        self._stop_ad_pulse()
        try:
            self.tokens.unbind(on_balance_changed=self._on_balance_changed)
        except Exception:
            pass
        if self.ad_button and self.ad_button.parent:
            self.layout.remove_widget(self.ad_button)
        self.ad_button = None
        if self.token_widget and self.token_widget.parent:
            self.layout.remove_widget(self.token_widget)
        self.token_widget = None

    def _flash_token_widget(self, with_reject_sound=False):
        if not self.token_widget:
            return
        label = getattr(self.token_widget, 'value_label', None)
        if not label:
            return

        if with_reject_sound:
            self._play_reject_sound()
            self._pulse_ad_button()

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

    # ==================== КНОПКА BACK ====================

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

    def begin_menu_fade_exit(self, fade_duration=0.35):
        if self._menu_exit_pending:
            return
        self._menu_exit_pending = True
        self.input_locked = True
        self._unbind_resize()
        if self._menu_exit_ev is not None:
            try:
                self._menu_exit_ev.cancel()
            except Exception:
                pass
        self._menu_exit_ev = Clock.schedule_once(lambda _dt: self.complete_menu_exit(), fade_duration)

    def complete_menu_exit(self):
        if not self._menu_exit_pending:
            return
        self._menu_exit_ev = None
        self.go_to_menu()

    def _create_unified_back_button(self):
        if getattr(self, 'back_button', None) and self.back_button.parent:
            self.back_button.parent.remove_widget(self.back_button)
            self.back_button = None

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
            if self.input_locked or self._menu_exit_pending:
                return
            Animation(opacity=0.7, duration=0.1).start(instance)

        def on_release(instance):
            if self.input_locked or self._menu_exit_pending:
                return
            Animation(opacity=1.0, duration=0.1).start(instance)
            self.play_back_sound()
            self.begin_menu_fade_exit(fade_duration=0.35)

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
        self._dump_z_state("raise_back_button", schedule_after_frame=False)

    def _is_dice_above_glass(self, dice):
        if not self.glass or not dice:
            return False
        glass_index = self.layout.children.index(self.glass) if self.glass in self.layout.children else -1
        dice_index = self.layout.children.index(dice) if dice in self.layout.children else -1
        return dice_index > glass_index

    def _ensure_dice_above_glass_for_animation(self):
        self._dump_z_state("ensure_dice_above_glass:BEFORE")
        if not self.glass or not self.dice_list:
            return
        glass_center_x = self.glass.pos[0] + self.glass.width / 2
        for dice in self.dice_list:
            dice_center_x = dice.pos[0] + dice.width / 2
            if dice_center_x < glass_center_x:
                if dice.parent:
                    dice.parent.remove_widget(dice)
                self.layout.add_widget(dice)
        if self.glass and self.glass.parent:
            self.glass.parent.remove_widget(self.glass)
            self.layout.add_widget(self.glass)
        self._dump_z_state("ensure_dice_above_glass:AFTER", schedule_after_frame=True)

    def _ensure_glass_on_top_during_lowering(self):
        self._dump_z_state("ensure_glass_on_top_lowering:BEFORE")
        if self.glass and self.glass.parent:
            self.glass.parent.remove_widget(self.glass)
        if self.glass:
            self.layout.add_widget(self.glass)
        if self.shadow and self.shadow.parent:
            self.shadow.parent.remove_widget(self.shadow)
        if self.shadow:
            self.layout.add_widget(self.shadow)
        self._dump_z_state("ensure_glass_on_top_lowering:AFTER", schedule_after_frame=True)

    def _update_dice_z_order(self):
        if not self.glass or not self.dice_list:
            self._dump_z_state("z_order_skip_empty")
            return

        if not self.is_at_target:
            self._dump_z_state("z_order_raised:BEFORE")
            if self.glass.parent:
                self.glass.parent.remove_widget(self.glass)
            for dice in self.dice_list:
                if dice.parent:
                    dice.parent.remove_widget(dice)

            for dice in self.dice_list:
                self.layout.add_widget(dice)

            self.layout.add_widget(self.glass)
            self._dump_z_state("z_order_raised:AFTER", schedule_after_frame=True)
            return

        if self.dice_hidden:
            self._dump_z_state("z_order_hidden:BEFORE")
            for dice in self.dice_list:
                if dice.parent:
                    dice.parent.remove_widget(dice)
            for dice in self.dice_list:
                self.layout.add_widget(dice, index=0)
            if self.glass.parent:
                self.glass.parent.remove_widget(self.glass)
            self.layout.add_widget(self.glass)
            self._dump_z_state("z_order_hidden:AFTER", schedule_after_frame=True)
            return

        _, point_a_y = self._get_current_point_a_position()
        above_glass = []
        below_glass = []

        for dice in self.dice_list:
            dice_center_y = dice.pos[1] + dice.height / 2
            if dice_center_y < point_a_y:
                above_glass.append(dice)
            else:
                below_glass.append(dice)

        self._dump_z_state(
            "z_order_split:BEFORE",
            extra=f"point_a_y={point_a_y:.1f} below={len(below_glass)} above={len(above_glass)}"
        )

        if self.glass.parent:
            self.glass.parent.remove_widget(self.glass)
        for dice in self.dice_list:
            if dice.parent:
                dice.parent.remove_widget(dice)

        for dice in below_glass:
            self.layout.add_widget(dice)
        if self.glass:
            self.layout.add_widget(self.glass)
        for dice in above_glass:
            self.layout.add_widget(dice)
        self._dump_z_state("z_order_split:AFTER", schedule_after_frame=True)

    def _get_center_positions(self):
        screen_width, screen_height = self.get_screen_size()
        center_y = screen_height / 2
        pos1_x = screen_width * 0.33
        pos2_x = screen_width * 0.5
        pos3_x = screen_width * 0.66
        return {
            'pos1': (pos1_x, center_y),
            'pos2': (pos2_x, center_y),
            'pos3': (pos3_x, center_y)
        }

    def _get_dice_target_position(self, dice, mode='grow'):
        positions = self._get_center_positions()
        if mode == 'grow':
            if len(self.dice_list) == 1:
                target_x = positions['pos2'][0] - dice.width / 2
                target_y = positions['pos2'][1] - dice.height / 2
                return (target_x, target_y)
            else:
                index = self.dice_list.index(dice) if dice in self.dice_list else 0
                if index == 0:
                    target_x = positions['pos1'][0] - dice.width / 2
                    target_y = positions['pos1'][1] - dice.height / 2
                else:
                    target_x = positions['pos3'][0] - dice.width / 2
                    target_y = positions['pos3'][1] - dice.height / 2
                return (target_x, target_y)
        else:
            if hasattr(dice, 'original_position') and dice.original_position:
                return dice.original_position
            return (self.START_POSITION_DICE_X, self.START_POSITION_DICE_Y)

    def _get_dice_original_positions(self):
        positions = {}
        if len(self.dice_list) == 1:
            positions[0] = (self.START_POSITION_DICE_X, self.START_POSITION_DICE_Y)
        else:
            distance_between = self.double_dice_size * 0.3
            center_x = self.START_POSITION_DICE_X + (self.single_dice_size // 2) - (self.double_dice_size // 2)
            center_y = self.START_POSITION_DICE_Y + (self.single_dice_size // 2) - (self.double_dice_size // 2)
            x_left = center_x - distance_between
            x_right = center_x + distance_between
            positions[0] = (x_left, center_y)
            positions[1] = (x_right, center_y)
        return positions

    def _load_dice_sounds(self):
        try:
            if os.path.exists('assets/sounds/dice/glass_lower.ogg'):
                self.sound_glass_lower = SoundLoader.load('assets/sounds/dice/glass_lower.ogg')
            if os.path.exists('assets/sounds/dice/glass_raise.ogg'):
                self.sound_glass_raise = SoundLoader.load('assets/sounds/dice/glass_raise.ogg')
            if os.path.exists('assets/sounds/dice/dice_roll.ogg'):
                self.sound_dice_roll = SoundLoader.load('assets/sounds/dice/dice_roll.ogg')
            if os.path.exists('assets/sounds/dice/glass_drag.ogg'):
                self.sound_glass_drag = SoundLoader.load('assets/sounds/dice/glass_drag.ogg')
                if self.sound_glass_drag:
                    self.sound_glass_drag.loop = True
                    self.sound_glass_drag.volume = 0.0
                    self.sound_glass_drag.play()
            if os.path.exists('assets/sounds/dice/dice_appear.ogg'):
                self.sound_dice_appear = SoundLoader.load('assets/sounds/dice/dice_appear.ogg')
            if os.path.exists('assets/sounds/dice/dice_appear.ogg'):
                self.sound_dice_disappear = SoundLoader.load('assets/sounds/dice/dice_appear.ogg')
        except Exception:
            pass

    def _tick_glass_drag_silence(self, dt):
        if not self.sound_glass_drag:
            return
        if self.sound_manager.is_muted():
            return

        if not self.is_at_target:
            if self.sound_glass_drag.volume > 0.01:
                self._fade_volume(0.0, 0.15)
            return

        elapsed = Clock.get_time() - self._last_drag_time
        if elapsed > 0.1:
            if self.sound_glass_drag.volume > 0.01:
                self._fade_volume(0.0, 0.15)

    def _fade_volume(self, target_volume, duration=0.2):
        if not self.sound_glass_drag:
            return
        self.target_volume = target_volume
        start_volume = self.sound_glass_drag.volume
        if self.volume_fade_clock:
            self.volume_fade_clock.cancel()
            self.volume_fade_clock = None

        def update_volume(step, steps):
            if step <= 0:
                self.sound_glass_drag.volume = target_volume
                self.volume_fade_clock = None
                return
            progress = step / steps
            self.sound_glass_drag.volume = start_volume + (target_volume - start_volume) * (1 - progress)
            self.volume_fade_clock = Clock.schedule_once(
                lambda dt: update_volume(step - 1, steps), duration / steps)

        steps = 20
        update_volume(steps, steps)

    def play_dice_roll_sound(self):
        if self.sound_dice_roll and not self.sound_manager.is_muted():
            self.sound_dice_roll.play()
            self.sound_manager.vibrate_short()

    def play_dice_appear_sound(self):
        if self.sound_dice_appear and not self.sound_manager.is_muted():
            self.sound_dice_appear.play()
            self.sound_manager.vibrate_short()

    def play_dice_disappear_sound(self):
        if self.sound_dice_disappear and not self.sound_manager.is_muted():
            self.sound_dice_disappear.play()
            self.sound_manager.vibrate_short()

    def _block_glass(self):
        self.is_glass_blocked = True

    def _unblock_glass(self):
        self.is_glass_blocked = False

    def _block_dice(self):
        self.is_dice_blocked = True

    def _unblock_dice(self):
        self.is_dice_blocked = False

    def _update_brightness(self, delta_distance=0):
        if delta_distance > 0 and self.dice_hidden:
            if not self._bet_placed_this_round:
                if not self._try_place_bet():
                    return

            self.current_brightness += delta_distance * self.BRIGHTNESS_CHARGE_RATE

            reached_max = False
            if self.current_brightness >= self.MAX_BRIGHTNESS:
                self.current_brightness = self.MAX_BRIGHTNESS
                reached_max = True

            self.is_charging = True

            if reached_max:
                self._cancel_drain()
                self.sound_manager.vibrate_long()
                if self.particle_system:
                    self.particle_system.set_glow_mode(True)
            else:
                self._start_drain()

        if self.bg_dark and self.bg_bright:
            self.bg_bright.opacity = self.current_brightness
            self.bg_dark.opacity = 1.0 - self.current_brightness

    def _start_drain(self):
        if self.current_brightness <= self.MIN_BRIGHTNESS:
            return
        if self.drain_clock and self.is_draining_scheduled:
            return
        if self.drain_clock:
            self.drain_clock.cancel()
            self.drain_clock = None

        self.is_draining_scheduled = True

        def drain_step(dt):
            if self.is_charging:
                self.is_draining_scheduled = False
                self.drain_clock = None
                return
            if self.current_brightness > self.MIN_BRIGHTNESS:
                self.current_brightness -= self.BRIGHTNESS_DRAIN_RATE * dt
                if self.current_brightness < self.MIN_BRIGHTNESS:
                    self.current_brightness = self.MIN_BRIGHTNESS
                if self.bg_dark and self.bg_bright:
                    self.bg_bright.opacity = self.current_brightness
                    self.bg_dark.opacity = 1.0 - self.current_brightness
                if self.current_brightness > self.MIN_BRIGHTNESS and not self.is_charging:
                    self.drain_clock = Clock.schedule_once(drain_step, 0.05)
                    self.is_draining_scheduled = True
                else:
                    self.drain_clock = None
                    self.is_draining_scheduled = False
            else:
                self.drain_clock = None
                self.is_draining_scheduled = False
                if self.particle_system:
                    self.particle_system.set_glow_mode(False)

        self.drain_clock = Clock.schedule_once(drain_step, 0.05)

    def _cancel_drain(self):
        if self.drain_clock:
            self.drain_clock.cancel()
            self.drain_clock = None
        self.is_draining_scheduled = False

    def _reset_brightness(self):
        self.total_distance_traveled = 0.0
        self.current_brightness = 0.0
        self.is_charging = False
        self._cancel_drain()
        if self.bg_dark and self.bg_bright:
            self.bg_bright.opacity = 0.0
            self.bg_dark.opacity = 1.0
        if self.particle_system:
            self.particle_system.set_glow_mode(False)

    def _animate_dice_grow_with_move(self, dice, target_size, target_position, on_complete_callback=None):
        dice_idx = self.dice_list.index(dice) if dice in self.dice_list else -1
        already_anim = bool(hasattr(dice, 'is_animating_scale') and dice.is_animating_scale)
        Logger.info(
            f"[RAISE_DBG][GROW_START] idx={dice_idx} id={id(dice)} already_anim={already_anim} "
            f"op={dice.opacity} pos={self._fmt_pair(dice.pos)} -> target={self._fmt_pair(target_position)} "
            f"size={round(float(dice.dice_size), 1)} -> {round(float(target_size), 1)}"
        )
        self._dump_z_state(f"grow_start_d{dice_idx}")
        if already_anim:
            Logger.warning(f"[RAISE_DBG][GROW_SKIP] idx={dice_idx} id={id(dice)} пропущен из-за is_animating_scale=True")
            return
        dice.is_animating_scale = True
        self._block_glass()
        if dice.original_center is None:
            dice.original_center = (dice.pos[0] + dice.width / 2, dice.pos[1] + dice.height / 2)
        if dice.glow:
            Animation(opacity=0, duration=0.3).start(dice.glow)

        if self.current_brightness > 0:
            self.is_charging = False
            self._start_drain()

        dice.load_enlarge_spritesheet(self.enlarge_sprite_sheet_path)
        current_frame = dice.frame_index

        dice.animate_enlarge(
            current_frame,
            duration=self.FIRST_ANIMATION_DURATION + self.SECOND_ANIMATION_DURATION
        )

        anim_grow = Animation(
            dice_size=target_size,
            duration=self.SECOND_ANIMATION_DURATION,
            t='linear'
        )
        anim_move = Animation(
            pos=target_position,
            duration=self.SECOND_ANIMATION_DURATION,
            t='linear'
        )

        already_called = {'done': False}

        def fire_callback():
            if already_called['done']:
                return
            already_called['done'] = True
            dice.is_animating_scale = False
            self.is_dice_enlarged = True
            dice.enlarged_size = target_size
            self._unblock_dice()
            if self.particle_system:
                self.particle_system.set_glow_mode(False)
            Logger.info(
                f"[RAISE_DBG][GROW_DONE] idx={dice_idx} id={id(dice)} "
                f"op={dice.opacity} pos={self._fmt_pair(dice.pos)} size={self._fmt_pair(dice.size)}"
            )
            self._dump_z_state(f"grow_done_d{dice_idx}", schedule_after_frame=True)
            if on_complete_callback:
                on_complete_callback()

        Clock.schedule_once(
            lambda dt: fire_callback(),
            self.FIRST_ANIMATION_DURATION + self.SECOND_ANIMATION_DURATION
        )

        anim_grow.start(dice)
        anim_move.start(dice)

    def _animate_dice_shrink_with_move(self, dice, original_size, target_position, on_complete_callback=None):
        if hasattr(dice, 'is_animating_scale') and dice.is_animating_scale:
            return
        dice_idx = self.dice_list.index(dice) if dice in self.dice_list else -1
        self._dump_z_state(f"shrink_start_d{dice_idx}")
        dice.is_animating_scale = True
        dice.load_enlarge_spritesheet(self.enlarge_sprite_sheet_path)
        current_frame = dice.frame_index
        dice.animate_shrink(current_frame, duration=self.FIRST_ANIMATION_DURATION + self.SECOND_ANIMATION_DURATION)
        if dice.glow:
            dice.glow.opacity = 0
            Clock.schedule_once(lambda dt: self._appear_glow(dice.glow), self.ANIMATION_DURATION + 0.3)
        anim_shrink = Animation(dice_size=original_size, duration=self.SECOND_ANIMATION_DURATION * 2, t='linear')
        anim_move_back = Animation(pos=target_position, duration=self.SECOND_ANIMATION_DURATION * 2, t='linear')

        def on_complete(*args):
            dice.is_animating_scale = False
            dice.original_center = None
            if self.particle_system:
                self.particle_system.set_glow_mode(True)
                Clock.schedule_once(lambda dt: self.particle_system.set_glow_mode(False) if self.particle_system else None, 0.5)
            self._dump_z_state(f"shrink_done_d{dice_idx}", schedule_after_frame=True)
            if on_complete_callback:
                on_complete_callback()

        anim_shrink.bind(on_complete=on_complete)
        anim_shrink.start(dice)
        anim_move_back.start(dice)

    def _appear_glow(self, glow):
        if glow:
            Animation(opacity=1, duration=0.1).start(glow)

    def _bring_dice_above_glass(self):
        self._dump_z_state("bring_dice_above_glass:BEFORE")
        for dice in self.dice_list:
            if dice.parent:
                dice.parent.remove_widget(dice)
                self.layout.add_widget(dice)
        self._dump_z_state("bring_dice_above_glass:AFTER", schedule_after_frame=True)

    def _animate_dice_appearance(self):
        self._log_dice_snapshot("appear_enter")
        self._bring_dice_above_glass()
        self._block_dice()
        self.saved_point_a_position = self._get_current_point_a_position()
        positions = self._get_center_positions()
        original_positions = self._get_dice_original_positions()
        completed_animations = [0]
        total_dice = len(self.dice_list)

        def check_all_complete():
            completed_animations[0] += 1
            if completed_animations[0] >= total_dice:
                self._apply_bet_result()

        for i, dice in enumerate(self.dice_list):
            if not hasattr(dice, 'original_position') or dice.original_position is None:
                dice.original_position = original_positions.get(i, dice.pos)
            if not hasattr(dice, 'original_size') or dice.original_size is None:
                dice.original_size = dice.dice_size
            if dice.original_center is None:
                dice.original_center = (dice.pos[0] + dice.width / 2, dice.pos[1] + dice.height / 2)
            target_size = dice.original_size * 5
            if len(self.dice_list) == 1:
                target_x = positions['pos2'][0] - target_size / 2
                target_y = positions['pos2'][1] - target_size / 2
            else:
                if i == 0:
                    target_x = positions['pos1'][0] - target_size / 2
                    target_y = positions['pos1'][1] - target_size / 2
                else:
                    target_x = positions['pos3'][0] - target_size / 2
                    target_y = positions['pos3'][1] - target_size / 2
            self._animate_dice_grow_with_move(dice, target_size, (target_x, target_y), check_all_complete)

    def _send_dice_below_glass(self):
        self._dump_z_state("send_dice_below_glass:BEFORE")
        for dice in self.dice_list:
            if dice.parent:
                dice.parent.remove_widget(dice)
        for dice in self.dice_list:
            self.layout.add_widget(dice, index=0)
        if self.glass and self.glass.parent:
            self.glass.parent.remove_widget(self.glass)
        if self.glass:
            self.layout.add_widget(self.glass)
        self._dump_z_state("send_dice_below_glass:AFTER", schedule_after_frame=True)

    def _shrink_all_dice(self, on_complete_callback=None):
        if not self.is_dice_enlarged:
            if on_complete_callback:
                on_complete_callback()
            return
        self._block_dice()
        completed_animations = [0]
        total_dice = len(self.dice_list)

        def check_all_complete():
            completed_animations[0] += 1
            if completed_animations[0] >= total_dice:
                self.is_dice_enlarged = False
                self._unblock_glass()
                self._unblock_dice()
                self._send_dice_below_glass()
                if on_complete_callback:
                    on_complete_callback()

        for dice in self.dice_list:
            original_size = getattr(dice, 'original_size', dice.dice_size)
            if self.saved_point_a_position:
                point_a_x, point_a_y = self.saved_point_a_position
                if len(self.dice_list) == 1:
                    target_x = point_a_x - original_size / 2
                    target_y = point_a_y - original_size / 2
                else:
                    distance_between = self.double_dice_size * 0.3
                    index = self.dice_list.index(dice)
                    if index == 0:
                        target_x = point_a_x - distance_between - original_size / 2
                    else:
                        target_x = point_a_x + distance_between - original_size / 2
                    target_y = point_a_y - original_size / 2
            else:
                target_x, target_y = dice.original_position
            self._animate_dice_shrink_with_move(dice, original_size, (target_x, target_y), check_all_complete)

    def _raise_glass(self, on_complete_callback=None, flash_after=False):
        Logger.info(
            f"[RAISE_DBG][RAISE_START] round={self._round_counter} flash_after={flash_after} "
            f"has_cb={on_complete_callback is not None}"
        )
        self._log_dice_snapshot("raise_before")
        if self.magnetic_field:
            self.magnetic_field.stop()
        self._block_dice()
        if self.sound_glass_raise and not self.sound_manager.is_muted():
            self.sound_glass_raise.play()
            self.sound_manager.vibrate_short()
        shadow_target_pos = (self.SHADOW_TARGET_POSITION_X, self.SHADOW_TARGET_POSITION_Y)
        for dice in self.dice_list:
            if dice.glow:
                dice.glow.update_position(dice.pos, dice.dice_size)
            dice.enable_glow()

        def on_animation_complete(*args):
            self.is_at_target = False
            self._log_dice_snapshot("raise_done_before_cb")
            if self._on_glass_move_complete:
                self._on_glass_move_complete()
            if on_complete_callback:
                on_complete_callback()
            self._enforce_point_a_in_zone()
            self._unblock_dice()
            self._update_dice_z_order()
            self._dump_z_state("raise_done_after_z", schedule_after_frame=True)

            if flash_after:
                self._flash_token_widget(with_reject_sound=True)

        self.glass.animate_movement(
            start_pos=self.glass_start_pos,
            end_pos=self.glass_target_pos,
            duration=0.6,
            forward=True,
            callback=on_animation_complete
        )
        self.shadow.animate_movement_to_target(
            target_pos=shadow_target_pos,
            duration=0.6,
            forward=True
        )

    def _lower_glass(self):
        self._dump_z_state("lower_glass:START")
        if self.magnetic_field:
            self.magnetic_field.update_glass_position(self.glass_start_pos)
        self._block_dice()
        self._ensure_glass_on_top_during_lowering()
        self.max_speed = 0
        self.last_touch_pos = None
        self.last_touch_time = None
        self.shadow.pos = (self.SHADOW_TARGET_POSITION_X, self.SHADOW_TARGET_POSITION_Y)
        shadow_target_pos = (self.SHADOW_POSITION_X, self.SHADOW_POSITION_Y)

        def on_animation_complete(*args):
            self.is_at_target = True
            if self.sound_glass_lower and not self.sound_manager.is_muted():
                self.sound_glass_lower.play()
                self.sound_manager.vibrate_short()
            if self._on_glass_move_complete:
                self._on_glass_move_complete()
            self._enforce_point_a_in_zone()
            self._unblock_dice()
            if self.magnetic_field and not self.dice_hidden and not self.is_dice_enlarged:
                self.magnetic_field.start()
            self._update_dice_z_order()
            self._dump_z_state("lower_glass:DONE", schedule_after_frame=True)

        self.glass.animate_movement(
            start_pos=self.glass_target_pos,
            end_pos=self.glass_start_pos,
            duration=0.6,
            forward=False,
            callback=on_animation_complete
        )
        self.shadow.animate_movement_to_target(
            target_pos=shadow_target_pos,
            duration=0.6,
            forward=False
        )

    def _lower_glass_to_center(self, target_center_x, target_center_y, point_a_before=None):
        self._dump_z_state("lower_glass_to_center:START")
        self.saved_dice_positions = []
        for dice in self.dice_list:
            self.saved_dice_positions.append((dice.pos[0], dice.pos[1]))
        if self.magnetic_field:
            self.magnetic_field.update_glass_position(self.glass_start_pos)
        self._block_dice()
        self._ensure_glass_on_top_during_lowering()
        self.max_speed = 0
        self.last_touch_pos = None
        self.last_touch_time = None

        old_start_x = self.glass_start_pos[0]
        old_start_y = self.glass_start_pos[1]
        old_target_x = self.glass_target_pos[0]
        old_target_y = self.glass_target_pos[1]
        old_shadow_x = self.SHADOW_POSITION_X
        old_shadow_y = self.SHADOW_POSITION_Y
        old_shadow_target_x = self.SHADOW_TARGET_POSITION_X
        old_shadow_target_y = self.SHADOW_TARGET_POSITION_Y

        new_start_x = target_center_x - self.glass_size / 2
        new_start_y = target_center_y - self.glass_size / 6.5

        offset_x = new_start_x - old_start_x
        offset_y = new_start_y - old_start_y

        new_target_x = old_target_x + offset_x
        new_target_y = old_target_y + offset_y
        new_shadow_x = old_shadow_x + offset_x
        new_shadow_y = old_shadow_y + offset_y
        new_shadow_target_x = old_shadow_target_x + offset_x
        new_shadow_target_y = old_shadow_target_y + offset_y

        point_a_x, point_a_y = point_a_before if point_a_before is not None else self._get_current_point_a_position()
        print(
            f"[DEBUG][GLASS_LOWER] Опускание на кубики: "
            f"центр кубов=({target_center_x:.1f}, {target_center_y:.1f}), "
            f"точка А=({point_a_x:.1f}, {point_a_y:.1f}), "
            f"точка опускания стакана=({new_start_x:.1f}, {new_start_y:.1f})"
        )

        self.shadow.pos = (old_shadow_target_x, old_shadow_target_y)
        shadow_target_pos = (new_shadow_x, new_shadow_y)
        Clock.schedule_once(lambda dt: self._disable_glow_for_all_dice(), 0.7)
        animation_duration = 0.8

        def on_animation_complete(*args):
            self.glass_start_pos = (new_start_x, new_start_y)
            self.glass_target_pos = (new_target_x, new_target_y)
            self.SHADOW_POSITION_X = new_shadow_x
            self.SHADOW_POSITION_Y = new_shadow_y
            self.SHADOW_TARGET_POSITION_X = new_shadow_target_x
            self.SHADOW_TARGET_POSITION_Y = new_shadow_target_y
            self.glass.pos = self.glass_start_pos
            self.is_at_target = True
            if self.sound_glass_lower and not self.sound_manager.is_muted():
                self.sound_glass_lower.play()
                self.sound_manager.vibrate_short()
            if self.pending_hide_dice:
                for dice in self.dice_list:
                    dice.opacity = 0
                    if dice.glow:
                        dice.glow.opacity = 0
                self.dice_hidden = True
                self.pending_hide_dice = False
            self._enforce_point_a_in_zone()
            self._unblock_dice()
            self._update_dice_z_order()
            self._dump_z_state("lower_glass_to_center:DONE", schedule_after_frame=True)
            if self._on_glass_move_complete:
                self._on_glass_move_complete()

        self.glass.animate_movement(
            start_pos=self.glass_target_pos,
            end_pos=(new_start_x, new_start_y),
            duration=animation_duration,
            forward=False,
            callback=on_animation_complete
        )
        self.shadow.animate_movement_to_target(
            target_pos=shadow_target_pos,
            duration=animation_duration,
            forward=False
        )

    def _update_dice_rotation_by_magnetic_field(self, glass_delta_x, glass_delta_y):
        if not self.is_at_target:
            return
        if not self.dice_list:
            return
        distance = math.sqrt(glass_delta_x * glass_delta_x + glass_delta_y * glass_delta_y)
        if distance <= 0:
            return
        for dice in self.dice_list:
            if not self.dice_contact_flags.get(dice, False):
                continue
            if self._is_dice_above_glass(dice):
                if abs(glass_delta_x) > abs(glass_delta_y):
                    frame_change = 1 if glass_delta_x > 0 else -1
                else:
                    frame_change = 1 if glass_delta_y > 0 else -1
            else:
                if abs(glass_delta_x) > abs(glass_delta_y):
                    frame_change = -1 if glass_delta_x > 0 else 1
                else:
                    frame_change = -1 if glass_delta_y > 0 else 1
            accumulator = self.dice_frame_accumulators.get(dice, 0.0)
            accumulator += distance
            while accumulator >= self.frame_change_threshold:
                current_frame = dice.frame_index
                new_frame = current_frame + frame_change
                total_frames = dice.rows * dice.cols
                if new_frame >= total_frames:
                    new_frame = 0
                elif new_frame < 0:
                    new_frame = total_frames - 1
                dice.set_frame_direct(new_frame)
                accumulator -= self.frame_change_threshold
            self.dice_frame_accumulators[dice] = accumulator

    def _start_magnetic_contact_monitoring(self):
        def check_contact(dt):
            if not self.is_at_target:
                for dice in self.dice_list:
                    self.dice_contact_flags[dice] = False
                    self.dice_frame_accumulators[dice] = 0.0
                return
            if not self.magnetic_field or not self.glass or not self.dice_list:
                return
            glass_x = self.glass.pos[0] + self.glass.width / 2
            glass_y = self.glass.pos[1] + self.glass.height / 2
            contact_radius = self.glass_size * 0.8
            for dice in self.dice_list:
                dice_x = dice.pos[0] + dice.width / 2
                dice_y = dice.pos[1] + dice.height / 2
                distance = math.sqrt((glass_x - dice_x)**2 + (glass_y - dice_y)**2)
                was_contact = self.dice_contact_flags.get(dice, False)
                is_contact = distance < contact_radius
                if is_contact and not was_contact:
                    self.dice_contact_flags[dice] = True
                    self.dice_frame_accumulators[dice] = 0.0
                elif not is_contact and was_contact:
                    self.dice_contact_flags[dice] = False
                    self.dice_frame_accumulators[dice] = 0.0

        self.contact_monitor = Clock.schedule_interval(check_contact, 0.05)

    def _on_dice_click(self):
        self._dump_z_state("dice_click", extra=f"enlarged={self.is_dice_enlarged} anim={self.is_animating}")
        if self.input_locked or self._menu_exit_pending:
            return
        if self.is_dice_blocked:
            return
        if self.is_animating:
            return
        if self.is_dice_enlarged:
            self._shrink_all_dice()
        else:
            self._start_switch_animation()

    def on_enter(self):
        self._menu_exit_pending = False
        if self._menu_exit_ev is not None:
            try:
                self._menu_exit_ev.cancel()
            except Exception:
                pass
            self._menu_exit_ev = None
        self.set_landscape()
        self._bind_resize()
        super().on_enter()
        self._force_reset_input_lock()
        self._load_dice_sounds()
        self._recompute_landscape_metrics()

        self._reset_bet_flag()
        self._last_result = None

        self._last_drag_time = Clock.get_time()
        if self._glass_drag_silence_clock:
            self._glass_drag_silence_clock.cancel()
            self._glass_drag_silence_clock = None
        self._glass_drag_silence_clock = Clock.schedule_interval(
            self._tick_glass_drag_silence, 0.05)

        self._setup_ui()
        self._create_token_widget()

        Clock.schedule_once(lambda dt: self._create_drop_zone(), 0.1)
        Clock.schedule_once(lambda dt: self._create_magnetic_field(), 0.3)

        self._layout_ready = True
        w, h = self.get_screen_size()
        self.relayout(w, h)
        Clock.schedule_once(lambda dt: self.relayout(*self.get_screen_size()), 0)

        self._start_hint_sequence_for('single')
        self.notify_ready(delay=0.35)
        self._dump_z_state("on_enter:END", schedule_after_frame=True)

    def relayout(self, w, h):
        if self._menu_exit_pending:
            return
        if not getattr(self, 'layout', None):
            return

        w, h = self.get_screen_size()
        self.layout.size_hint = (None, None)
        self.layout.pos_hint = {}
        self.layout.pos = (0, 0)
        self.layout.size = (w, h)

        prev_start_x, prev_start_y = self.glass_start_pos or (0, 0)
        prev_target_x, prev_target_y = self.glass_target_pos or (0, 0)
        prev_shadow_x, prev_shadow_y = self.SHADOW_POSITION_X, self.SHADOW_POSITION_Y
        prev_shadow_tx, prev_shadow_ty = self.SHADOW_TARGET_POSITION_X, self.SHADOW_TARGET_POSITION_Y

        self._recompute_landscape_metrics()

        if self.is_animating or self.is_dice_enlarged or self.dice_hidden or not self.is_at_target:
            self.glass_start_pos = (prev_start_x, prev_start_y)
            self.glass_target_pos = (prev_target_x, prev_target_y)
            self.SHADOW_POSITION_X = prev_shadow_x
            self.SHADOW_POSITION_Y = prev_shadow_y
            self.SHADOW_TARGET_POSITION_X = prev_shadow_tx
            self.SHADOW_TARGET_POSITION_Y = prev_shadow_ty

        self._position_token_widget()

        if getattr(self, 'back_button', None):
            self._update_button_position()

        if self.glass:
            try:
                self.glass.size = (self.glass_size, self.glass_size)
                if hasattr(self.glass, 'glass_size'):
                    self.glass.glass_size = self.glass_size
                if not self.is_animating:
                    self.glass.pos = self.glass_start_pos if self.is_at_target else self.glass_target_pos
            except Exception:
                pass

        if self.drop_zone:
            screen_width, screen_height = self.get_screen_size()
            try:
                self.drop_zone.recalculate_layout(screen_width, screen_height)
            except AttributeError:
                self._remove_drop_zone_highlight()
                try:
                    self.layout.remove_widget(self.drop_zone)
                except Exception:
                    pass
                self.drop_zone = None
                Clock.schedule_once(lambda dt: self._create_drop_zone(), 0.05)
            else:
                self._update_drop_zone_highlight()

        if not (self.is_animating or self.is_dice_enlarged
                or self.dice_hidden or not self.is_at_target):
            if self.shadow:
                try:
                    self.shadow.size = (
                        self.shadow_size * self.shadow_scale_factor,
                        self.shadow_size * self.shadow_scale_factor,
                    )
                    self.shadow.pos = (self.SHADOW_POSITION_X, self.SHADOW_POSITION_Y)
                except Exception:
                    pass

            if self.dice_list:
                orig_positions = self._get_dice_original_positions()
                target_d_size = self.single_dice_size if self.current_mode == 1 else self.double_dice_size
                for idx, dice in enumerate(self.dice_list):
                    if not getattr(dice, 'is_animating_scale', False):
                        dice.dice_size = target_d_size
                        dice.size = (target_d_size, target_d_size)
                        dice.original_size = target_d_size
                        if idx in orig_positions:
                            dice.original_position = orig_positions[idx]
                        if not self.has_moved_with_dice and idx in orig_positions:
                            dice.pos = orig_positions[idx]
                        if getattr(dice, 'glow', None):
                            dice.glow.update_position(dice.pos, dice.dice_size)

            if self.magnetic_field and self.is_at_target:
                try:
                    self.magnetic_field.update_glass_position(self.glass_start_pos)
                except Exception:
                    pass

        self._enforce_point_a_in_zone()
        self._update_point_a_dot()
        self._sync_glass_hit_expansion()
        self._dump_z_state("relayout:END", extra=f"size=({w:.1f},{h:.1f})")

    def _create_drop_zone(self):
        screen_width, screen_height = self.get_screen_size()
        self.drop_zone = DropZone(screen_width, screen_height)
        self.layout.add_widget(self.drop_zone)
        self._update_drop_zone_highlight()
        self._enforce_point_a_in_zone()
        self._update_point_a_dot()
        self._dump_z_state("create_drop_zone")

    def _create_magnetic_field(self):
        if self.drop_zone and self.dice_list:
            current_dice_size = self.single_dice_size if self.current_mode == 1 else self.double_dice_size
            self.magnetic_field = MagneticField(
                drop_zone=self.drop_zone,
                dice_list=self.dice_list,
                glass_start_pos=self.glass_start_pos,
                glass_size=self.glass_size,
                dice_size=current_dice_size
            )
            cond = self.is_at_target and not self.dice_hidden and not self.is_dice_enlarged
            if cond:
                self.magnetic_field.start()
            for dice in self.dice_list:
                self.dice_contact_flags[dice] = False
                self.dice_frame_accumulators[dice] = 0.0
            self._start_magnetic_contact_monitoring()

    def _get_current_point_a_position(self):
        point_a_x = self.glass_start_pos[0] + self.glass_size / 2
        point_a_y = self.glass_start_pos[1] + self.glass_size / 6.5
        return (point_a_x, point_a_y)

    def _sync_dice_to_point_a(self):
        self._dump_z_state("sync_dice_to_point_a:BEFORE")
        if not self.dice_list:
            return
        point_a_x, point_a_y = self._get_current_point_a_position()

        if len(self.dice_list) == 1:
            dice = self.dice_list[0]
            if not self.has_moved_with_dice and self.saved_dice_positions and len(self.saved_dice_positions) >= 1:
                target_x, target_y = self.saved_dice_positions[0]
            else:
                target_x = point_a_x - dice.width / 2
                target_y = point_a_y - dice.height / 2
            dice.pos = (target_x, target_y)
            dice.opacity = 1
            if dice.glow:
                dice.glow.update_position(dice.pos, dice.dice_size)
                dice.glow.opacity = 1
        else:
            distance_between = self.double_dice_size * 0.3
            for i, dice in enumerate(self.dice_list):
                if not self.has_moved_with_dice and self.saved_dice_positions and len(self.saved_dice_positions) > i:
                    target_x, target_y = self.saved_dice_positions[i]
                else:
                    if i == 0:
                        target_x = point_a_x - distance_between - dice.width / 2
                    else:
                        target_x = point_a_x + distance_between - dice.width / 2
                    target_y = point_a_y - dice.height / 2
                dice.pos = (target_x, target_y)
                dice.opacity = 1
                if dice.glow:
                    dice.glow.update_position(dice.pos, dice.dice_size)
                    dice.glow.opacity = 1

        self.saved_dice_positions = []
        for dice in self.dice_list:
            dice.canvas.ask_update()
            if dice.glow:
                dice.glow.canvas.ask_update()
        self._update_dice_z_order()
        self._dump_z_state("sync_dice_to_point_a:AFTER", schedule_after_frame=True)

    def _update_dice_position(self, delta_x, delta_y):
        if not self.dice_list:
            return
        for dice in self.dice_list:
            new_x = dice.pos[0] + delta_x
            new_y = dice.pos[1] + delta_y
            dice.pos = (new_x, new_y)
            if dice.glow:
                dice.glow.update_position(dice.pos, dice.dice_size)
        self._update_dice_z_order()

    def _enforce_point_a_in_zone(self):
        if not self.drop_zone or not self.glass:
            return
        point_a_x, point_a_y = self._get_current_point_a_position()
        if self.drop_zone.check_point_in_zone(point_a_x, point_a_y):
            self._update_point_a_dot()
            return
        clamped_point_a = self.drop_zone.clamp_point_to_zone(point_a_x, point_a_y)
        new_glass_x = clamped_point_a[0] - self.glass_size / 2
        new_glass_y = clamped_point_a[1] - self.glass_size / 6.5
        delta_x = new_glass_x - self.glass_start_pos[0]
        delta_y = new_glass_y - self.glass_start_pos[1]
        self.glass_start_pos = (new_glass_x, new_glass_y)
        self.glass_target_pos = (self.glass_target_pos[0] + delta_x, self.glass_target_pos[1] + delta_y)
        if self.is_at_target:
            self.glass.pos = self.glass_start_pos
        else:
            self.glass.pos = self.glass_target_pos
        self.SHADOW_POSITION_X += delta_x
        self.SHADOW_POSITION_Y += delta_y
        self.SHADOW_TARGET_POSITION_X += delta_x
        self.SHADOW_TARGET_POSITION_Y += delta_y
        self.shadow.move_by_delta(delta_x, delta_y)
        if self.dice_hidden:
            self._update_dice_position(delta_x, delta_y)
        if self.magnetic_field:
            self.magnetic_field.update_glass_position(self.glass_start_pos)
        self._update_point_a_dot()
        self._update_dice_z_order()
        self._dump_z_state("enforce_point_a_clamped", extra=f"delta=({delta_x:.1f},{delta_y:.1f})")

    def _pull_point_into_zone(self, point_x, point_y, margin=0.92):
        if not self.drop_zone:
            return (point_x, point_y)

        cx = self.drop_zone.pos[0] + self.drop_zone.size[0] / 2.0
        cy = self.drop_zone.pos[1] + self.drop_zone.size[1] / 2.0
        rx = (self.drop_zone.size[0] / 2.0) * margin
        ry = (self.drop_zone.size[1] / 2.0) * margin

        if rx <= 0 or ry <= 0:
            return (point_x, point_y)

        nx = (point_x - cx) / rx
        ny = (point_y - cy) / ry
        dist_sq = nx * nx + ny * ny

        if dist_sq <= 1.0:
            return (point_x, point_y)

        scale = 1.0 / math.sqrt(dist_sq)
        return (cx + nx * scale * rx, cy + ny * scale * ry)

    def _clamp_position_to_zone(self, pos_x, pos_y):
        if not self.drop_zone:
            return (pos_x, pos_y)

        if not self.is_at_target:
            delta_x = pos_x - self.glass_target_pos[0]
            delta_y = pos_y - self.glass_target_pos[1]
            new_start_x = self.glass_start_pos[0] + delta_x
            new_start_y = self.glass_start_pos[1] + delta_y
        else:
            new_start_x = pos_x
            new_start_y = pos_y

        point_a_x = new_start_x + self.glass_size / 2.0
        point_a_y = new_start_y + self.glass_size / 6.5

        pulled_x, pulled_y = self._pull_point_into_zone(point_a_x, point_a_y, margin=0.92)
        if abs(pulled_x - point_a_x) < 1e-6 and abs(pulled_y - point_a_y) < 1e-6:
            return (pos_x, pos_y)

        clamped_start_x = pulled_x - self.glass_size / 2.0
        clamped_start_y = pulled_y - self.glass_size / 6.5

        if not self.is_at_target:
            delta_x = clamped_start_x - self.glass_start_pos[0]
            delta_y = clamped_start_y - self.glass_start_pos[1]
            return (self.glass_target_pos[0] + delta_x, self.glass_target_pos[1] + delta_y)

        return (clamped_start_x, clamped_start_y)

    def _cleanup_screen_resources(self):
        self._dump_z_state("cleanup:START")
        if self._post_frame_dbg_ev is not None:
            try:
                self._post_frame_dbg_ev.cancel()
            except Exception:
                pass
            self._post_frame_dbg_ev = None
        if self._menu_exit_ev is not None:
            try:
                self._menu_exit_ev.cancel()
            except Exception:
                pass
            self._menu_exit_ev = None
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()
        self._stop_drag_zone_logging()
        self._cancel_hint_sequence()
        self._remove_drop_zone_highlight()
        self._remove_point_a_dot()
        self._unbind_resize()
        self._force_reset_input_lock()
        if hasattr(self, 'contact_monitor') and self.contact_monitor:
            self.contact_monitor.cancel()
            self.contact_monitor = None
        if hasattr(self, '_animation_monitor') and self._animation_monitor:
            self._animation_monitor.cancel()
        if self.particle_system:
            self.particle_system.cleanup()
            if self.particle_system in self.layout.children:
                self.layout.remove_widget(self.particle_system)
            self.particle_system = None
        if self.magnetic_field:
            self.magnetic_field.stop()
            self.magnetic_field = None
        self._reset_brightness()
        if self.volume_fade_clock:
            self.volume_fade_clock.cancel()
            self.volume_fade_clock = None
        if self.sound_glass_drag:
            try:
                self.sound_glass_drag.stop()
            except Exception:
                pass
        if self._glass_drag_silence_clock:
            self._glass_drag_silence_clock.cancel()
            self._glass_drag_silence_clock = None
        if self._bonus_clock:
            self._bonus_clock.cancel()
            self._bonus_clock = None
        self._bonus_queue = 0
        self._clear_all_dice()
        if self.glass and self.glass.parent:
            self.layout.remove_widget(self.glass)
            self.glass = None
        if self.shadow and self.shadow.parent:
            self.layout.remove_widget(self.shadow)
            self.shadow = None
        if self.drop_zone and self.drop_zone.parent:
            self.layout.remove_widget(self.drop_zone)
            self.drop_zone = None
        self._remove_token_widget()
        self._reset_bet_flag()

    def on_leave(self):
        self._dump_z_state("on_leave:START")
        self._cleanup_screen_resources()
        self._menu_exit_pending = False
        if self.bg_dark and self.bg_dark.parent:
            self.layout.remove_widget(self.bg_dark)
            self.bg_dark = None
        if self.bg_bright and self.bg_bright.parent:
            self.layout.remove_widget(self.bg_bright)
            self.bg_bright = None
        super().on_leave()

    def _setup_ui(self):
        if os.path.exists(self.background_image):
            self.bg_dark = Image(source=self.background_image, allow_stretch=True, keep_ratio=False, size_hint=(1, 1), opacity=1)
            self.layout.add_widget(self.bg_dark, index=0)
        if os.path.exists(self.background_bright_image):
            self.bg_bright = Image(source=self.background_bright_image, allow_stretch=True, keep_ratio=False, size_hint=(1, 1), opacity=0)
            self.layout.add_widget(self.bg_bright, index=0)
        self.particle_system = ParticleSystem(num_particles=30)
        self.layout.add_widget(self.particle_system)
        self._reset_brightness()
        self._create_shadow()
        self._create_dice_for_mode(1, animate=False)
        self._create_glass()
        self._create_unified_back_button()
        self._raise_back_button()
        self._update_point_a_dot()
        Clock.schedule_once(lambda dt: self._update_dice_z_order(), 0)
        self._dump_z_state("setup_ui:END")

    def _create_shadow(self):
        offset_x_px = self.glass_size * self.shadow_offset_x_factor
        offset_y_px = self.glass_size * self.shadow_offset_y_factor
        self.shadow = ShadowWidget(
            sprite_sheet_path=self.shadow_sprite_sheet_path,
            shadow_size=self.shadow_size,
            rows=2,
            cols=12,
            frame_index=0,
            rotation_angle=self.shadow_rotation,
            scale_factor=self.shadow_scale_factor,
            offset_x=offset_x_px,
            offset_y=offset_y_px,
            opacity=self.shadow_opacity,
            move_factor_x=self.shadow_move_factor_x,
            move_factor_y=self.shadow_move_factor_y,
            glass_size=self.glass_size,
            size_hint=(None, None),
            size=(self.shadow_size * self.shadow_scale_factor, self.shadow_size * self.shadow_scale_factor),
            pos=(self.SHADOW_POSITION_X, self.SHADOW_POSITION_Y)
        )
        self.shadow.set_frame(0)
        self.layout.add_widget(self.shadow)

    def _create_glass(self):
        self.glass = GlassWidget(
            sprite_sheet_path=self.glass_sprite_sheet_path,
            glass_size=self.glass_size,
            rows=2,
            cols=12,
            frame_index=0,
            rotation_angle=0,
            size_hint=(None, None),
            size=(self.glass_size, self.glass_size),
            pos=self.glass_start_pos,
            on_glass_click=self._on_glass_click,
            on_glass_drag=self._on_glass_drag,
            on_glass_drag_end=self._on_glass_drag_end,
            debug_mode=False
        )
        self.glass.set_frame(0)
        self.layout.add_widget(self.glass)
        self.is_at_target = True

    def _on_glass_drag(self, delta_x, delta_y, touch):
        if self._menu_exit_pending:
            return
        if self.active_drag_touch_uid is not None and touch is not None:
            if touch.uid != self.active_drag_touch_uid:
                return
        if self.is_glass_blocked:
            return
        if self.is_animating:
            return
        if delta_x == 0 and delta_y == 0:
            return

        if self.active_drag_touch_uid is None:
            self._begin_input_lock(touch)

        self._start_drag_zone_logging()

        self._last_drag_time = Clock.get_time()
        self._update_dice_rotation_by_magnetic_field(delta_x, delta_y)

        if self.dice_hidden:
            self.has_moved_with_dice = True
            distance = math.sqrt(delta_x * delta_x + delta_y * delta_y)
            if distance > 0:
                self._update_brightness(delta_distance=distance)

            def reset_charging_flag(dt):
                if not self.dice_hidden:
                    self.is_charging = False
                elif self.current_brightness >= self.MAX_BRIGHTNESS:
                    pass
                else:
                    self.is_charging = False
                    if self.current_brightness > 0:
                        self._start_drain()

            if self._reset_charge_clock:
                self._reset_charge_clock.cancel()
            self._reset_charge_clock = Clock.schedule_once(reset_charging_flag, 0.05)

        if self.is_at_target:
            current_time = Clock.get_time()
            current_pos = (touch.x, touch.y) if touch is not None else (0, 0)
            if self.last_touch_pos is None or self.last_touch_time is None:
                self.last_touch_pos = current_pos
                self.last_touch_time = current_time
                current_speed = 0
            else:
                dx = current_pos[0] - self.last_touch_pos[0]
                dy = current_pos[1] - self.last_touch_pos[1]
                distance = math.sqrt(dx * dx + dy * dy)
                dt = current_time - self.last_touch_time
                if dt > 0:
                    current_speed = distance / dt
                    if current_speed > self.max_speed:
                        self.max_speed = current_speed
                else:
                    current_speed = 0
                self.last_touch_pos = current_pos
                self.last_touch_time = current_time
            MIN_SPEED = 50
            MAX_SPEED = 800
            MIN_VOLUME = 0.0
            MAX_VOLUME = 0.5
            if current_speed > MIN_SPEED:
                target_volume = MIN_VOLUME + (current_speed - MIN_SPEED) / (MAX_SPEED - MIN_SPEED) * (MAX_VOLUME - MIN_VOLUME)
                target_volume = max(MIN_VOLUME, min(MAX_VOLUME, target_volume))
            else:
                target_volume = 0.0
            if self.sound_glass_drag and not self.sound_manager.is_muted():
                if abs(target_volume - self.sound_glass_drag.volume) > 0.1:
                    self._fade_volume(target_volume, 0.1)
                else:
                    self.sound_glass_drag.volume = target_volume
        else:
            if self.sound_glass_drag:
                self._fade_volume(0.0, 0.2)

        if self.dice_hidden:
            self._update_dice_position(delta_x, delta_y)

        if self.is_at_target:
            new_glass_x = self.glass_start_pos[0] + delta_x
            new_glass_y = self.glass_start_pos[1] + delta_y
        else:
            new_glass_x = self.glass_target_pos[0] + delta_x
            new_glass_y = self.glass_target_pos[1] + delta_y

        clamped_pos = self._clamp_position_to_zone(new_glass_x, new_glass_y)
        if self.is_at_target:
            actual_delta_x = clamped_pos[0] - self.glass_start_pos[0]
            actual_delta_y = clamped_pos[1] - self.glass_start_pos[1]
            self.glass_start_pos = clamped_pos
            self.glass_target_pos = (self.glass_target_pos[0] + actual_delta_x, self.glass_target_pos[1] + actual_delta_y)
            self.glass.pos = self.glass_start_pos
        else:
            actual_delta_x = clamped_pos[0] - self.glass_target_pos[0]
            actual_delta_y = clamped_pos[1] - self.glass_target_pos[1]
            self.glass_target_pos = clamped_pos
            self.glass_start_pos = (self.glass_start_pos[0] + actual_delta_x, self.glass_start_pos[1] + actual_delta_y)
            self.glass.pos = self.glass_target_pos

        self.SHADOW_POSITION_X += actual_delta_x
        self.SHADOW_POSITION_Y += actual_delta_y
        self.SHADOW_TARGET_POSITION_X += actual_delta_x
        self.SHADOW_TARGET_POSITION_Y += actual_delta_y
        self.shadow.move_by_delta(actual_delta_x, actual_delta_y)
        if self.magnetic_field and self.is_at_target:
            self.magnetic_field.update_glass_position(self.glass_start_pos)
        self._update_point_a_dot()
        if not self.dice_hidden:
            self._update_dice_z_order()

    def _on_glass_drag_end(self, touch):
        self._dump_z_state("drag_end:START")
        self._stop_drag_zone_logging()
        if self.sound_glass_drag:
            self._fade_volume(0.0, 0.3)
        self.last_touch_pos = None
        self.last_touch_time = None
        if self._reset_charge_clock:
            self._reset_charge_clock.cancel()
            self._reset_charge_clock = None
        self._enforce_point_a_in_zone()
        if self.dice_hidden and self.current_brightness > 0 and not self.is_charging:
            self.is_charging = False
            if self.current_brightness < self.MAX_BRIGHTNESS:
                self._start_drain()
        self._update_dice_z_order()
        if self.magnetic_field and self.is_at_target and not self.dice_hidden and not self.is_dice_enlarged:
            if not self.magnetic_field.is_magnetic_active():
                self.magnetic_field.start()

        self._end_input_lock(touch)
        self._dump_z_state("drag_end:END", schedule_after_frame=True)

    def _on_glass_click(self):
        self._round_counter += 1
        Logger.info(
            f"[RAISE_DBG][CLICK] round={self._round_counter} locked={self.input_locked} "
            f"blocked={self.is_glass_blocked} anim={self.is_animating} "
            f"is_at_target={self.is_at_target} dice_hidden={self.dice_hidden} "
            f"bright={self.current_brightness:.3f} moved={self.has_moved_with_dice} "
            f"max_speed={self.max_speed:.1f} mode={self.current_mode}"
        )
        self._dump_z_state("click:START")
        if self.input_locked or self._menu_exit_pending:
            return
        if self.is_glass_blocked:
            return
        if self.is_animating:
            return

        if self.is_at_target:
            was_dice_hidden = self.dice_hidden

            if self.dice_hidden:
                self._sync_dice_to_point_a()
                for dice in self.dice_list:
                    dice.opacity = 1
                    if dice.glow:
                        dice.glow.opacity = 1
                self.dice_hidden = False
                self.pending_hide_dice = False
                for dice in self.dice_list:
                    dice.enable_glow()
                self._log_dice_snapshot("click_unhide_done")

            if self.current_brightness >= self.MAX_BRIGHTNESS - 0.001:
                if not self._bet_placed_this_round and not self._can_play():
                    self._flash_token_widget(with_reject_sound=True)
                    return

                self.play_dice_roll_sound()
                if self.has_moved_with_dice:
                    SPEED_THRESHOLD = 300
                    if self.max_speed > SPEED_THRESHOLD:
                        for dice in self.dice_list:
                            dice.set_random_frame()
                    else:
                        for dice in self.dice_list:
                            dice.set_random_frame_same_row()
                    self.has_moved_with_dice = False
                self.max_speed = 0
                self.last_touch_pos = None
                self.last_touch_time = None

                def after_glass_raise():
                    Logger.info(f"[RAISE_DBG][AFTER_RAISE_CB] round={self._round_counter} schedule appear 0.1s")
                    Clock.schedule_once(lambda dt: self._animate_dice_appearance(), 0.1)

                self._raise_glass(on_complete_callback=after_glass_raise)
            else:
                if self.dice_hidden or self._bet_placed_this_round:
                    self._refund_bet_if_needed()

                flash_after = (was_dice_hidden
                               and self.tokens.get_balance() < self._get_current_bet_amount()
                               and not self._bet_placed_this_round)

                if self.has_moved_with_dice:
                    SPEED_THRESHOLD = 300
                    if self.max_speed > SPEED_THRESHOLD:
                        for dice in self.dice_list:
                            dice.set_random_frame()
                    else:
                        for dice in self.dice_list:
                            dice.set_random_frame_same_row()
                    self.has_moved_with_dice = False
                self.max_speed = 0
                self.last_touch_pos = None
                self.last_touch_time = None
                self._raise_glass(flash_after=flash_after)
        else:
            if self.is_dice_enlarged:
                self._cancel_drain()
                self._shrink_all_dice()
                Clock.schedule_once(lambda dt: self._process_glass_lower(), 0.4)
            else:
                self._process_glass_lower()

    def _process_glass_lower(self):
        self._dump_z_state("process_glass_lower:START")
        point_a_before = self._get_current_point_a_position()
        current_point_a_x = self.glass_start_pos[0] + self.glass_size / 2
        current_point_a_y = self.glass_start_pos[1] + self.glass_size / 6.5

        bounds = self._get_homing_zone_bounds()
        if bounds is not None:
            _, _, max_w, max_h, dice_center_x, dice_center_y = bounds
            max_distance_x = max_w / 2.0
            max_distance_y = max_h / 2.0

            distance_x = abs(current_point_a_x - dice_center_x)
            distance_y = abs(current_point_a_y - dice_center_y)

            homing_triggered = (distance_x <= max_distance_x and distance_y <= max_distance_y)
            print(
                f"[DEBUG][GLASS_LOWER] distance_x={distance_x:.2f} (max={max_distance_x:.2f}), "
                f"distance_y={distance_y:.2f} (max={max_distance_y:.2f}), homing={homing_triggered}"
            )

            if homing_triggered:
                if self.magnetic_field:
                    self.magnetic_field.stop()
                self.pending_hide_dice = True
                self._lower_glass_to_center(dice_center_x, dice_center_y, point_a_before=point_a_before)
            else:
                self._lower_glass()
        else:
            print("[DEBUG][GLASS_LOWER] distance_x=None, distance_y=None (зона кубов недоступна)")
            self._lower_glass()

    def _disable_glow_for_all_dice(self):
        for dice in self.dice_list:
            dice.disable_glow()
        self._dump_z_state("disable_glow_all")

    def _on_glass_move_complete(self):
        pass

    def _on_appearance_complete(self, dice):
        self.animation_counter += 1
        if self.animation_counter >= 2:
            self.is_animating = False
            self.animation_counter = 0
        self._dump_z_state("appearance_complete", extra=f"counter={self.animation_counter}")

    def _get_dice_center(self):
        if not self.dice_list:
            if self.last_dice_center:
                return self.last_dice_center
            center_x = self.START_POSITION_DICE_X + self.single_dice_size // 2
            center_y = self.START_POSITION_DICE_Y + self.single_dice_size // 2
            return (center_x, center_y)
        if len(self.dice_list) == 1:
            dice = self.dice_list[0]
            center = (dice.pos[0] + dice.width / 2, dice.pos[1] + dice.height / 2)
            self.last_dice_center = center
            return center
        else:
            total_x = 0
            total_y = 0
            for dice in self.dice_list:
                total_x += dice.pos[0] + dice.width / 2
                total_y += dice.pos[1] + dice.height / 2
            center = (total_x / len(self.dice_list), total_y / len(self.dice_list))
            self.last_dice_center = center
            return center

    def _create_dice_for_mode(self, mode, animate=True, sound_delay=0.15):
        self._dump_z_state("create_dice_for_mode:START", extra=f"mode={mode} animate={animate}")
        self._clear_all_dice()
        self.saved_dice_positions = []
        self.dice_hidden = False
        self.pending_hide_dice = False
        self.is_dice_enlarged = False

        if not animate:
            if mode == 1:
                dice = DiceWidget(
                    sprite_sheet_path=self.sprite_sheet_path,
                    dice_size=self.single_dice_size,
                    rows=self.DICE_ROWS,
                    cols=self.DICE_COLS,
                    frame_index=0,
                    rotation_angle=0,
                    size_hint=(None, None),
                    size=(self.single_dice_size, self.single_dice_size),
                    pos=(self.START_POSITION_DICE_X, self.START_POSITION_DICE_Y),
                    on_dice_click=self._on_dice_click
                )
                dice.set_random_frame()
                dice.original_position = dice.pos
                dice.original_size = dice.dice_size
                dice.opacity = 1
                self.layout.add_widget(dice)
                self.dice_list.append(dice)
                Clock.schedule_once(lambda dt: dice._create_glow(), 0)
            elif mode == 2:
                distance_between = self.double_dice_size * 0.3
                center_x = self.START_POSITION_DICE_X + (self.single_dice_size // 2) - (self.double_dice_size // 2)
                center_y = self.START_POSITION_DICE_Y + (self.single_dice_size // 2) - (self.double_dice_size // 2)
                x_left = center_x - distance_between
                x_right = center_x + distance_between

                dice1 = DiceWidget(
                    sprite_sheet_path=self.sprite_sheet_path,
                    dice_size=self.double_dice_size,
                    rows=self.DICE_ROWS,
                    cols=self.DICE_COLS,
                    frame_index=0,
                    rotation_angle=0,
                    size_hint=(None, None),
                    size=(self.double_dice_size, self.double_dice_size),
                    pos=(x_left, center_y),
                    on_dice_click=self._on_dice_click
                )
                dice1.original_position = dice1.pos
                dice1.original_size = dice1.dice_size
                dice1.opacity = 1

                dice2 = DiceWidget(
                    sprite_sheet_path=self.sprite_sheet_path,
                    dice_size=self.double_dice_size,
                    rows=self.DICE_ROWS,
                    cols=self.DICE_COLS,
                    frame_index=0,
                    rotation_angle=0,
                    size_hint=(None, None),
                    size=(self.double_dice_size, self.double_dice_size),
                    pos=(x_right, center_y),
                    on_dice_click=self._on_dice_click
                )
                dice2.original_position = dice2.pos
                dice2.original_size = dice2.dice_size
                dice2.opacity = 1

                dice1.set_random_frame()
                dice2.set_random_frame()
                self.layout.add_widget(dice1)
                self.layout.add_widget(dice2)
                self.dice_list.append(dice1)
                self.dice_list.append(dice2)
                Clock.schedule_once(lambda dt: dice1._create_glow(), 0)
                Clock.schedule_once(lambda dt: dice2._create_glow(), 0)

            if self.glass and self.glass.parent:
                self.layout.remove_widget(self.glass)
                self.layout.add_widget(self.glass)
            if self.drop_zone:
                Clock.schedule_once(lambda dt: self._create_magnetic_field(), 0.1)
            Clock.schedule_once(lambda dt: self._update_dice_z_order(), 0)
            self._dump_z_state("create_dice_for_mode:END_STATIC", extra=f"mode={mode}", schedule_after_frame=True)
            return

        center = self._get_dice_center()
        if mode == 1:
            target_x = center[0] - self.single_dice_size / 2
            target_y = center[1] - self.single_dice_size / 2
            start_pos = (target_x, target_y)
            dice = DiceWidget(
                sprite_sheet_path=self.sprite_sheet_path,
                dice_size=self.single_dice_size,
                rows=self.DICE_ROWS,
                cols=self.DICE_COLS,
                frame_index=0,
                rotation_angle=0,
                size_hint=(None, None),
                size=(self.single_dice_size, self.single_dice_size),
                pos=start_pos,
                on_dice_click=self._on_dice_click
            )
            dice.set_random_frame()
            dice.opacity = 1
            self.is_animating = True
            self.layout.add_widget(dice)
            self.dice_list.append(dice)
            Clock.schedule_once(lambda dt: dice._create_glow(), 0)

            def on_single_appear_complete(completed_dice):
                self.is_animating = False
                if self.drop_zone and self.is_at_target and not self.dice_hidden and not self.is_dice_enlarged:
                    Clock.schedule_once(lambda dt: self._create_magnetic_field(), 0.1)

            dice.animate_appearance_from_center(
                (target_x, target_y), start_pos, self.appear_duration,
                on_single_appear_complete, sound_delay=sound_delay)
        elif mode == 2:
            distance_between = self.double_dice_size * 0.3
            x_left = center[0] - distance_between - self.double_dice_size / 2
            x_right = center[0] + distance_between - self.double_dice_size / 2
            dice_y = center[1] - self.double_dice_size / 2
            start_pos = (center[0] - self.double_dice_size / 2, center[1] - self.double_dice_size / 2)

            dice1 = DiceWidget(
                sprite_sheet_path=self.sprite_sheet_path,
                dice_size=self.double_dice_size,
                rows=self.DICE_ROWS,
                cols=self.DICE_COLS,
                frame_index=0,
                rotation_angle=0,
                size_hint=(None, None),
                size=(self.double_dice_size, self.double_dice_size),
                pos=start_pos,
                on_dice_click=self._on_dice_click
            )
            dice2 = DiceWidget(
                sprite_sheet_path=self.sprite_sheet_path,
                dice_size=self.double_dice_size,
                rows=self.DICE_ROWS,
                cols=self.DICE_COLS,
                frame_index=0,
                rotation_angle=0,
                size_hint=(None, None),
                size=(self.double_dice_size, self.double_dice_size),
                pos=start_pos,
                on_dice_click=self._on_dice_click
            )
            self.layout.add_widget(dice1)
            self.layout.add_widget(dice2)
            self.dice_list.append(dice1)
            self.dice_list.append(dice2)
            self.is_animating = True
            self.animation_counter = 0
            Clock.schedule_once(lambda dt: dice1._create_glow(), 0)
            Clock.schedule_once(lambda dt: dice2._create_glow(), 0)

            def on_both_appear_complete(dice):
                self._on_appearance_complete(dice)
                if self.drop_zone and self.is_at_target and not self.dice_hidden:
                    Clock.schedule_once(lambda dt: self._create_magnetic_field(), 0.1)

            dice1.animate_appearance_from_center(
                (x_left, dice_y), start_pos, self.appear_duration,
                on_both_appear_complete, sound_delay=sound_delay)
            dice2.animate_appearance_from_center(
                (x_right, dice_y), start_pos, self.appear_duration,
                on_both_appear_complete, sound_delay=sound_delay)

        if self.glass and self.glass.parent:
            self.layout.remove_widget(self.glass)
            self.layout.add_widget(self.glass)
        Clock.schedule_once(lambda dt: self._update_dice_z_order(), 0)
        self._dump_z_state("create_dice_for_mode:END_ANIM", extra=f"mode={mode}", schedule_after_frame=True)

    def _start_switch_animation(self):
        self._dump_z_state("switch_anim:START", extra=f"mode={self.current_mode}")
        if self.is_animating:
            return
        if self.is_dice_enlarged:
            self._shrink_all_dice()
            return
        if self.particle_system:
            self.particle_system.set_glow_mode(True)
        if self.magnetic_field:
            self.magnetic_field.stop()
        self.is_animating = True
        self._get_dice_center()
        if self.current_mode == 1:
            self._animate_one_to_two()
        else:
            self._animate_two_to_one()
        Clock.schedule_once(lambda dt: self.particle_system.set_glow_mode(False) if self.particle_system else None, 1.5)

    def _animate_one_to_two(self, sound_delay=0.4):
        self._dump_z_state("one_to_two:START")
        if not self.dice_list:
            self.is_animating = False
            return
        self._ensure_dice_above_glass_for_animation()
        self.sound_manager.vibrate_short()
        old_dice = self.dice_list[0]
        old_dice.animate_disappear_in_place(self.disappear_duration, None, sound_delay=sound_delay)
        appear_delay = self.disappear_duration - self.overlap_time
        Clock.schedule_once(lambda dt: self._create_small_dice(sound_delay=sound_delay), appear_delay)

    def _create_small_dice(self, sound_delay=0.15):
        self._clear_all_dice()
        self.current_mode = 2
        self._create_dice_for_mode(2, animate=True, sound_delay=sound_delay)
        Clock.schedule_once(lambda dt: self._ensure_dice_above_glass_for_animation(), 0.05)
        self._start_hint_sequence_for('double')
        self._dump_z_state("create_small_dice:DONE", schedule_after_frame=True)

    def _animate_two_to_one(self, sound_delay=0.4):
        self._dump_z_state("two_to_one:START")
        if len(self.dice_list) < 2:
            self.is_animating = False
            return
        self._ensure_dice_above_glass_for_animation()
        self.sound_manager.vibrate_short()
        dice_left = self.dice_list[0]
        dice_right = self.dice_list[1]
        center = self._get_dice_center()
        center_pos = (center[0] - self.single_dice_size / 2, center[1] - self.single_dice_size / 2)
        dice_left.animate_disappear_to_center(center_pos, self.disappear_duration, None, sound_delay=sound_delay)
        dice_right.animate_disappear_to_center(center_pos, self.disappear_duration, None, sound_delay=sound_delay)
        appear_delay = self.disappear_duration - self.overlap_time
        Clock.schedule_once(lambda dt: self._create_big_dice(sound_delay=sound_delay), appear_delay)

    def _create_big_dice(self, sound_delay=0.15):
        self._clear_all_dice()
        self.current_mode = 1
        self._create_dice_for_mode(1, animate=True, sound_delay=sound_delay)
        Clock.schedule_once(lambda dt: self._ensure_dice_above_glass_for_animation(), 0.05)
        self._dump_z_state("create_big_dice:DONE", schedule_after_frame=True)

    def _clear_all_dice(self):
        self._dump_z_state("clear_all_dice:BEFORE")
        for dice in self.dice_list:
            if dice.parent:
                self.layout.remove_widget(dice)
        self.dice_list.clear()
        self._dump_z_state("clear_all_dice:AFTER")

    def go_to_menu(self):
        self._dump_z_state("go_to_menu:START")
        self._menu_exit_pending = False
        if getattr(self, "_menu_exit_ev", None) is not None:
            try:
                self._menu_exit_ev.cancel()
            except Exception:
                pass
            self._menu_exit_ev = None
        self._cleanup_screen_resources()
        if getattr(self, "sound_manager", None) is not None:
            self.sound_manager.fade_to(1.0, duration=0.5)
        from main import switch_screen
        switch_screen("menu")