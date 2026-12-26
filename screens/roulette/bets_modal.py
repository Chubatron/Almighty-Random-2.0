"""
BetsModal — модальное окно со ставками на весь экран.
Открывается из RouletteScreen по кнопке Chips.png.

Поддерживает европейскую и американскую рулетку.
  • европейская: фон bets_table.png, ячейки 3,4,5 — ZERO
  • американская: фон bets_table000.png,
      ячейка 3            — ZERO
      ячейка 4 (половинки) — левая половина → ZERO,
                             правая половина → DOUBLE ZERO
      ячейка 5            — DOUBLE ZERO

Поверх таблицы в американской рулетке рисуются белые «0» и «00»:
  • «0»  — в центре объединённой области «ячейка 3 + левая половина 4»;
  • «00» — в центре объединённой области «правая половина 4 + ячейка 5».
Размер шрифта «0»/«00» пропорционален ШИРИНЕ ячейки 4
(коэффициент SPLIT_LABEL_FONT_SCALE).

Бейдж ставки на DOUBLE ZERO в американской рулетке отображается
в ЛЕВОМ ВЕРХНЕМ углу ПРАВОЙ ПОЛОВИНЫ ячейки 4.

При попытке сделать ставку при недостатке жетонов:
  • играет reject.ogg
  • мигает ТОЛЬКО цифра счётчика (value_label) 3 цикла красный↔жёлтый,
    причём мерцает ЛОКАЛЬНЫЙ счётчик внутри BetsModal (виден поверх модалки).

При успешной ставке (списание жетонов прошло):
  • играет set_value2.ogg (звук подтверждения)
  • срабатывает средняя вибрация (~60 мс)

Бейдж ставки:
  • Фон бейджа имеет фиксированную ширину под 2 символа.
  • Цифра отрисовывается по логике TokenWidget.value_label:
    один Label, text_size = size = квадрат, шрифт с автоподгонкой по ширине.

CLEAR:
  • Очищает локальные ставки, возвращает монеты (если не в режиме просмотра).
  • Синхронизирует очистку с RouletteScreen через
    main_screen.clear_saved_bets(), чтобы ставки не возвращались
    при повторном открытии модалки.
"""
import os
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.widget import Widget
from kivy.uix.modalview import ModalView
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.animation import Animation
from kivy.core.audio import SoundLoader
from kivy.core.text import Label as CoreLabel

from components.token_widget import TokenWidget


COIN_ICON_PATH = 'assets/images/buttons/coin.png'
LONG_PRESS_SECONDS = 0.6
LOCKED_OPACITY = 0.4

BETS_CLOSED_OVERLAY_COLOR = (0, 0, 0, 0.55)
BETS_CLOSED_AUTO_HIDE_SECONDS = 1.5

WINNING_PULSE_MIN_ALPHA = 0.10
WINNING_PULSE_MAX_ALPHA = 0.45
WINNING_PULSE_DURATION  = 0.55
WINNING_CELL_RGB        = (0.15, 0.95, 0.25)
WINNING_CELL_RADIUS_DP  = 6

RESULT_CELL_RGB         = (0.20, 0.45, 1.00)
RESULT_CELL_ALPHA       = 0.55
RESULT_CELL_RADIUS_DP   = 6

RESULT_PULSE_MIN_ALPHA  = 0.10
RESULT_PULSE_MAX_ALPHA  = 0.55

SPLIT_LABEL_COLOR       = (1, 1, 1, 1)
SPLIT_LABEL_FONT_SCALE  = 0.2

REJECT_SOUND_PATH       = 'assets/sounds/reject.ogg'
SET_VALUE_SOUND_PATH    = 'assets/sounds/r_number/set_value2.ogg'   # ✅ NEW


# ✅ Пул звуков подтверждения ставки: 3 объекта, играем по кругу.
# Это защищает от пропадания звука при быстром спаме кликов.
_SET_VALUE_SOUND_POOL = []


def _get_set_value_sound_pool(size=3):
    global _SET_VALUE_SOUND_POOL
    while len(_SET_VALUE_SOUND_POOL) < size:
        if not os.path.exists(SET_VALUE_SOUND_PATH):
            print(f"⚠️ [BetsModal] set_value sound not found: {SET_VALUE_SOUND_PATH}")
            break
        try:
            s = SoundLoader.load(SET_VALUE_SOUND_PATH)
        except Exception as e:
            print(f"⚠️ [BetsModal] pool load error: {e}")
            break
        if not s:
            break
        s.volume = 0.8
        _SET_VALUE_SOUND_POOL.append(s)
    return _SET_VALUE_SOUND_POOL


class ImageButton(ButtonBehavior, Image):
    pass


class HalfSplitButton(Button):
    """Кнопка, запоминающая X последнего касания (для деления ячейки)."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._last_touch_x = None

    def on_touch_down(self, touch):
        self._last_touch_x = touch.x
        return super().on_touch_down(touch)


class BetsModal(ModalView):
    """Полноэкранное модальное окно со ставками."""

    BACKGROUND_PATH_EUROPEAN = 'assets/backgrounds/bets_table.png'
    BACKGROUND_PATH_AMERICAN = 'assets/backgrounds/bets_table000.png'

    CONFIRM_TEXT = 'PLACE BETS'
    CONFIRM_TEXT_LOCKED = 'BACK'
    CONFIRM_CELL = 66

    CLEAR_TEXT = 'CLEAR'
    CLEAR_CELL = 67

    TOKEN_CELL = 1
    TIMER_CELL = 2

    SPLIT_CELL = 4

    TABLE_COLS = 5
    TABLE_ROWS = 14

    TABLE_LEFT_RATIO   = 0.0
    TABLE_RIGHT_RATIO  = 0.0
    TABLE_TOP_RATIO    = 0.0
    TABLE_BOTTOM_RATIO = 0.0

    # ✅ Стоимость одного клика на группу.
    # Все ставки (внутренние и внешние) стоят 1 фишку.
    # Множители выигрыша считаются отдельно в RouletteScreen._calculate_group_payout:
    #   число / ZERO / 00 ...... ×36
    #   RED / BLACK / EVEN / ODD / half ... ×2
    #   дюжина / колонка ....... ×3
    CELL_COST_BY_TYPE = {
        'number': 1,
        'zero':   1,
        'dozen':  1,
        'column': 1,
        'parity': 1,
        'color':  1,
        'half':   1,
        'other':  1,
    }

    CELL_VALUES_COMMON = {
        6:  {'label': '1-18',     'type': 'half'},
        11: {'label': '1-18',     'type': 'half'},

        7:  {'label': '1st 12',   'type': 'dozen'},
        12: {'label': '1st 12',   'type': 'dozen'},
        17: {'label': '1st 12',   'type': 'dozen'},
        22: {'label': '1st 12',   'type': 'dozen'},

        8:  {'label': '1',        'type': 'number'},
        9:  {'label': '2',        'type': 'number'},
        10: {'label': '3',        'type': 'number'},
        13: {'label': '4',        'type': 'number'},
        14: {'label': '5',        'type': 'number'},
        15: {'label': '6',        'type': 'number'},

        16: {'label': 'EVEN',     'type': 'parity'},
        21: {'label': 'EVEN',     'type': 'parity'},

        18: {'label': '7',        'type': 'number'},
        19: {'label': '8',        'type': 'number'},
        20: {'label': '9',        'type': 'number'},

        23: {'label': '10',       'type': 'number'},
        24: {'label': '11',       'type': 'number'},
        25: {'label': '12',       'type': 'number'},

        26: {'label': 'RED',      'type': 'color'},
        31: {'label': 'RED',      'type': 'color'},

        27: {'label': '2nd 12',   'type': 'dozen'},
        32: {'label': '2nd 12',   'type': 'dozen'},
        37: {'label': '2nd 12',   'type': 'dozen'},
        42: {'label': '2nd 12',   'type': 'dozen'},

        28: {'label': '13',       'type': 'number'},
        29: {'label': '14',       'type': 'number'},
        30: {'label': '15',       'type': 'number'},

        33: {'label': '16',       'type': 'number'},
        34: {'label': '17',       'type': 'number'},
        35: {'label': '18',       'type': 'number'},

        36: {'label': 'BLACK',    'type': 'color'},
        41: {'label': 'BLACK',    'type': 'color'},

        38: {'label': '19',       'type': 'number'},
        39: {'label': '20',       'type': 'number'},
        40: {'label': '21',       'type': 'number'},

        43: {'label': '22',       'type': 'number'},
        44: {'label': '23',       'type': 'number'},
        45: {'label': '24',       'type': 'number'},

        46: {'label': 'ODD',      'type': 'parity'},
        51: {'label': 'ODD',      'type': 'parity'},

        47: {'label': '3rd 12',   'type': 'dozen'},
        52: {'label': '3rd 12',   'type': 'dozen'},
        57: {'label': '3rd 12',   'type': 'dozen'},
        62: {'label': '3rd 12',   'type': 'dozen'},

        48: {'label': '25',       'type': 'number'},
        49: {'label': '26',       'type': 'number'},
        50: {'label': '27',       'type': 'number'},

        53: {'label': '28',       'type': 'number'},
        54: {'label': '29',       'type': 'number'},
        55: {'label': '30',       'type': 'number'},

        56: {'label': '19-36',    'type': 'half'},
        61: {'label': '19-36',    'type': 'half'},

        58: {'label': '31',       'type': 'number'},
        59: {'label': '32',       'type': 'number'},
        60: {'label': '33',       'type': 'number'},

        63: {'label': '34',       'type': 'number'},
        64: {'label': '35',       'type': 'number'},
        65: {'label': '36',       'type': 'number'},

        68: {'label': '2-1',      'type': 'column', 'column': 1},
        69: {'label': '2-1',      'type': 'column', 'column': 2},
        70: {'label': '2-1',      'type': 'column', 'column': 3},
    }

    CELL_VALUES_ZERO_EUROPEAN = {
        3:  {'label': 'ZERO',     'type': 'zero'},
        4:  {'label': 'ZERO',     'type': 'zero'},
        5:  {'label': 'ZERO',     'type': 'zero'},
    }

    CELL_VALUES_ZERO_AMERICAN = {
        3:  {'label': 'ZERO',        'type': 'zero'},
        5:  {'label': 'DOUBLE ZERO', 'type': 'zero'},
    }

    def __init__(self, main_screen,
                 bets_timer_seconds_left=None,
                 saved_bets=None,
                 locked=False,
                 winning_number=None,
                 roulette_type='european',
                 **kwargs):
        super().__init__(**kwargs)
        self.main_screen = main_screen

        self._displayed_seconds_left = bets_timer_seconds_left
        self._locked = bool(locked)
        self._winning_number = winning_number
        self._roulette_type = (roulette_type or 'european').lower()

        if self._roulette_type == 'american':
            self.background_path = self.BACKGROUND_PATH_AMERICAN
            self.CELL_VALUES = dict(self.CELL_VALUES_COMMON)
            self.CELL_VALUES.update(self.CELL_VALUES_ZERO_AMERICAN)
        else:
            self.background_path = self.BACKGROUND_PATH_EUROPEAN
            self.CELL_VALUES = dict(self.CELL_VALUES_COMMON)
            self.CELL_VALUES.update(self.CELL_VALUES_ZERO_EUROPEAN)

        print(f"🎰 [BetsModal] roulette_type={self._roulette_type}, "
              f"background={self.background_path}")

        self.background_color = (0, 0, 0, 0)
        self.auto_dismiss = True
        self.size_hint = (1.0, 1.0)
        self.pos_hint = {'center_x': 0.5, 'center_y': 0.5}

        self.layout = FloatLayout()
        self.add_widget(self.layout)

        self.bg_image = None
        self.cell_buttons = {}

        self.confirm_label = None
        self.clear_label = None
        self.token_widget = None
        self.timer_label = None

        self.split_zero_label_left = None
        self.split_zero_label_right = None

        self.bets_closed_overlay = None
        self.bets_closed_label = None
        self.bets_closed_tap_zone = None
        self._bets_closed_auto_hide_event = None

        self.bets = dict(saved_bets) if saved_bets else {}

        self.last_pressed = None
        self.bet_badges = {}

        self._long_press_events = {}
        self._long_press_fired = {}

        self._pending_split_group = None

        self._group_anchor = {}
        self._pos_group = {}
        self._group_cost = {}
        self._build_group_maps()

        self._pulse_items = []
        self._pulse_anims = {}
        self._pulse_running = False
        self._pulse_prev_opacity = {}

        self._result_static_items = []
        self._result_static_prev_opacity = {}

        self._reject_sound = None
        self._load_reject_sound()

        # ✅ NEW: пул звуков подтверждения ставки
        self._set_value_sound_pool = _get_set_value_sound_pool()
        self._set_value_sound_idx = 0

        Window.bind(on_resize=self._on_window_resize)

        Clock.schedule_once(self.create_bets_ui, 0.1)

    # ==================== ЗВУК ОТКАЗА ====================

    def _load_reject_sound(self):
        if os.path.exists(REJECT_SOUND_PATH):
            try:
                self._reject_sound = SoundLoader.load(REJECT_SOUND_PATH)
                if self._reject_sound:
                    self._reject_sound.volume = 0.8
                else:
                    print(f"⚠️ [BetsModal] SoundLoader.load({REJECT_SOUND_PATH}) вернул None")
            except Exception as e:
                print(f"⚠️ [BetsModal] load reject sound error: {e}")
        else:
            print(f"⚠️ [BetsModal] reject sound file not found: {REJECT_SOUND_PATH}")

    def _is_muted(self):
        sm = getattr(self.main_screen, 'sound_manager', None)
        if sm is not None and hasattr(sm, 'is_muted'):
            try:
                return bool(sm.is_muted())
            except Exception:
                return False
        return False

    def _play_reject_sound(self):
        if self._is_muted():
            return
        if not self._reject_sound:
            self._load_reject_sound()
        if self._reject_sound:
            try:
                if self._reject_sound.state == 'play':
                    self._reject_sound.stop()
                self._reject_sound.play()
            except Exception as e:
                print(f"⚠️ [BetsModal] play reject sound error: {e}")

    # ==================== ЗВУК ПОДТВЕРЖДЕНИЯ СТАВКИ + ВИБРАЦИЯ ====================

    def _play_set_value_sound(self):
        """✅ Играет set_value2.ogg при успешной ставке."""
        if self._is_muted():
            return
        pool = self._set_value_sound_pool
        if not pool:
            return
        s = pool[self._set_value_sound_idx % len(pool)]
        self._set_value_sound_idx += 1
        try:
            if s.state == 'play':
                s.stop()
            s.play()
        except Exception as e:
            print(f"⚠️ [BetsModal] play set_value sound error: {e}")

    def _vibrate_medium_on_bet(self):
        """✅ Средняя вибрация при успешной ставке — делегирует в main_screen."""
        main = getattr(self, 'main_screen', None)
        if main is None:
            return
        fn = getattr(main, 'vibrate_medium', None)
        if callable(fn):
            try:
                fn()
            except Exception as e:
                print(f"⚠️ [BetsModal] vibrate_medium error: {e}")

    # ==================== ГРУППЫ / СТОИМОСТЬ ====================

    def _build_group_maps(self):
        self._group_anchor = {}
        self._pos_group = {}
        self._group_cost = {}

        for pos, data in self.CELL_VALUES.items():
            if pos in (self.TOKEN_CELL, self.TIMER_CELL,
                       self.CONFIRM_CELL, self.CLEAR_CELL):
                continue
            key = self._make_group_key_from_data(data)
            self._pos_group[pos] = key

            if key not in self._group_anchor or pos < self._group_anchor[key]:
                self._group_anchor[key] = pos

            if key not in self._group_cost:
                ctype = data.get('type', 'other')
                self._group_cost[key] = int(
                    self.CELL_COST_BY_TYPE.get(ctype, 1)
                )

    @staticmethod
    def _make_group_key_from_data(data):
        return (
            data.get('label', ''),
            data.get('type', ''),
            data.get('column', None),
        )

    def _group_key(self, pos):
        return self._pos_group.get(pos)

    def _anchor_pos(self, group_key):
        return self._group_anchor.get(group_key)

    def _group_cost_for(self, group_key):
        return int(self._group_cost.get(group_key, 1))

    def _cell_cost(self, pos):
        group_key = self._group_key(pos)
        if group_key is None:
            return 1
        return self._group_cost_for(group_key)

    # ==================== SPLIT (ячейка 4) ====================

    def _is_split_cell(self, pos):
        return self._roulette_type == 'american' and pos == self.SPLIT_CELL

    def _resolve_split_group(self, btn):
        touch_x = getattr(btn, '_last_touch_x', None)
        if touch_x is None:
            return ('ZERO', 'zero', None)
        if touch_x < btn.center_x:
            return ('ZERO', 'zero', None)
        return ('DOUBLE ZERO', 'zero', None)

    def _create_split_labels(self):
        if self._roulette_type != 'american':
            return

        if self.split_zero_label_left is None:
            self.split_zero_label_left = Label(
                text='0',
                font_size='18sp',
                bold=True,
                color=SPLIT_LABEL_COLOR,
                halign='center',
                valign='middle',
                size_hint=(None, None),
            )
            self.split_zero_label_left.bind(
                size=lambda lbl, _: setattr(lbl, 'text_size', lbl.size)
            )
            self.layout.add_widget(self.split_zero_label_left)

        if self.split_zero_label_right is None:
            self.split_zero_label_right = Label(
                text='00',
                font_size='18sp',
                bold=True,
                color=SPLIT_LABEL_COLOR,
                halign='center',
                valign='middle',
                size_hint=(None, None),
            )
            self.split_zero_label_right.bind(
                size=lambda lbl, _: setattr(lbl, 'text_size', lbl.size)
            )
            self.layout.add_widget(self.split_zero_label_right)

        self._update_split_labels_geometry()

    def _update_split_labels_geometry(self):
        if self._roulette_type != 'american':
            return

        data3 = self.cell_buttons.get(3)
        data4 = self.cell_buttons.get(self.SPLIT_CELL)
        data5 = self.cell_buttons.get(5)
        if not (data3 and data4 and data5):
            return

        btn3 = data3['button']
        btn4 = data4['button']
        btn5 = data5['button']

        if btn4.width <= 0 or btn4.height <= 0:
            return

        w = btn4.width
        h = btn4.height

        font_size = max(dp(12), w * SPLIT_LABEL_FONT_SCALE)
        font_size_str = f"{font_size:.1f}sp"

        left_area_x0 = btn3.x
        left_area_x1 = btn4.x + btn4.width / 2
        cx_left = (left_area_x0 + left_area_x1) / 2

        right_area_x0 = btn4.x + btn4.width / 2
        right_area_x1 = btn5.x + btn5.width
        cx_right = (right_area_x0 + right_area_x1) / 2

        cy = btn4.y + h / 2

        if self.split_zero_label_left is not None:
            self.split_zero_label_left.font_size = font_size_str
            self.split_zero_label_left.size = (w, h)
            self.split_zero_label_left.pos  = (cx_left - w / 2, cy - h / 2)

        if self.split_zero_label_right is not None:
            self.split_zero_label_right.font_size = font_size_str
            self.split_zero_label_right.size = (w, h)
            self.split_zero_label_right.pos  = (cx_right - w / 2, cy - h / 2)

    # ==================== mm:ss ====================

    @staticmethod
    def _format_mm_ss(total_seconds):
        total_seconds = max(0, int(total_seconds))
        return f"{total_seconds // 60:02d}:{total_seconds % 60:02d}"

    # ==================== RESIZE ====================

    def _on_window_resize(self, *args):
        Clock.schedule_once(lambda dt: self._update_bg_size(), 0.05)
        Clock.schedule_once(lambda dt: self._update_table_geometry(), 0.05)
        Clock.schedule_once(lambda dt: self._update_confirm_label(), 0.07)
        Clock.schedule_once(lambda dt: self._update_clear_label(), 0.07)
        Clock.schedule_once(lambda dt: self._update_token_widget(), 0.07)
        Clock.schedule_once(lambda dt: self._update_timer_label(), 0.07)
        Clock.schedule_once(lambda dt: self._update_split_labels_geometry(), 0.08)
        Clock.schedule_once(lambda dt: self._update_all_badges(), 0.09)
        Clock.schedule_once(lambda dt: self._update_bets_closed_geometry(), 0.1)

    def _update_bg_size(self, *args):
        if not self.bg_image:
            return
        self.bg_image.size = (Window.width, Window.height)
        self.bg_image.pos = (0, 0)

    def _table_area(self):
        left   = Window.width  * self.TABLE_LEFT_RATIO
        right  = Window.width  * self.TABLE_RIGHT_RATIO
        bottom = Window.height * self.TABLE_BOTTOM_RATIO
        top    = Window.height * self.TABLE_TOP_RATIO

        table_w = Window.width  - left - right
        table_h = Window.height - bottom - top
        return left, bottom, table_w, table_h

    def _update_table_geometry(self):
        if not self.cell_buttons:
            return

        left, bottom, table_w, table_h = self._table_area()
        cell_w = table_w / self.TABLE_COLS
        cell_h = table_h / self.TABLE_ROWS

        for position, data in self.cell_buttons.items():
            btn = data['button']

            idx = position - 1
            row_from_top = idx // self.TABLE_COLS
            col          = idx %  self.TABLE_COLS

            x = left + col * cell_w
            y = bottom + (self.TABLE_ROWS - 1 - row_from_top) * cell_h

            btn.pos  = (x, y)
            btn.size = (cell_w, cell_h)

        self._update_split_labels_geometry()

    def _create_fullscreen_background(self):
        if not os.path.exists(self.background_path):
            return
        self.bg_image = Image(
            source=self.background_path,
            allow_stretch=True,
            keep_ratio=False,
            size_hint=(None, None),
            size=(Window.width, Window.height),
            pos=(0, 0),
        )
        self.layout.add_widget(self.bg_image)

    def create_bets_ui(self, dt=None):
        self._create_fullscreen_background()
        self.create_bets_table()
        self.create_confirm_label()
        self.create_clear_label()
        self.create_token_widget()

        self._create_split_labels()

        if (not self._locked) and (self._displayed_seconds_left is not None):
            self.create_timer_label()

        Clock.schedule_once(lambda dt: self._update_confirm_label(), 0.1)
        Clock.schedule_once(lambda dt: self._update_clear_label(), 0.1)
        Clock.schedule_once(lambda dt: self._update_token_widget(), 0.1)
        Clock.schedule_once(lambda dt: self._update_token_widget(), 0.5)
        Clock.schedule_once(lambda dt: self._update_split_labels_geometry(), 0.1)

        if (not self._locked) and (self._displayed_seconds_left is not None):
            Clock.schedule_once(lambda dt: self._update_timer_label(), 0.1)

        if self.bets:
            Clock.schedule_once(lambda dt: self._render_saved_bets(), 0.15)

        if self._locked:
            Clock.schedule_once(lambda dt: self._apply_locked_visual(), 0.2)

        if self._locked and self._winning_number is not None:
            Clock.schedule_once(lambda dt: self._apply_all_highlights(), 0.35)

    # ==================== СЕТКА ====================

    def create_bets_table(self):
        total_cells = self.TABLE_COLS * self.TABLE_ROWS

        for position in range(1, total_cells + 1):
            idx = position - 1
            row_from_top = idx // self.TABLE_COLS
            col          = idx %  self.TABLE_COLS

            btn = HalfSplitButton(
                text='',
                background_normal='',
                background_color=(0, 0, 0, 0),
                opacity=1,
                size_hint=(None, None),
            )
            btn.position_index = position

            btn.bind(on_press=lambda inst: self._on_cell_press(inst))
            btn.bind(on_release=lambda inst: self._on_cell_release(inst))

            self.layout.add_widget(btn)

            self.cell_buttons[position] = {
                'button': btn,
                'row': row_from_top,
                'col': col,
            }

        self._update_table_geometry()

    # ==================== PLACE BETS / BACK ====================

    def create_confirm_label(self):
        if self.CONFIRM_CELL not in self.cell_buttons:
            return
        text = self.CONFIRM_TEXT_LOCKED if self._locked else self.CONFIRM_TEXT
        self.confirm_label = Label(
            text=text,
            font_size='18sp',
            bold=True,
            color=(1, 1, 1, 1),
            halign='center',
            valign='middle',
            size_hint=(None, None),
        )
        self.confirm_label.bind(size=lambda lbl, _: setattr(lbl, 'text_size', lbl.size))
        self.layout.add_widget(self.confirm_label)

    def _update_confirm_label(self):
        if not self.confirm_label:
            return
        data = self.cell_buttons.get(self.CONFIRM_CELL)
        if not data:
            return
        btn = data['button']
        self.confirm_label.pos  = btn.pos
        self.confirm_label.size = btn.size

    # ==================== CLEAR ====================

    def create_clear_label(self):
        if self.CLEAR_CELL not in self.cell_buttons:
            return
        self.clear_label = Label(
            text=self.CLEAR_TEXT,
            font_size='18sp',
            bold=True,
            color=(1, 1, 1, 1),
            halign='center',
            valign='middle',
            size_hint=(None, None),
        )
        self.clear_label.bind(size=lambda lbl, _: setattr(lbl, 'text_size', lbl.size))
        self.layout.add_widget(self.clear_label)

    def _update_clear_label(self):
        if not self.clear_label:
            return
        data = self.cell_buttons.get(self.CLEAR_CELL)
        if not data:
            return
        btn = data['button']
        self.clear_label.pos  = btn.pos
        self.clear_label.size = btn.size

    # ==================== ЖЕТОН ====================

    def create_token_widget(self):
        if self.TOKEN_CELL not in self.cell_buttons:
            return
        self.token_widget = TokenWidget()
        self.token_widget.size_hint = (None, None)
        self.token_widget.pos_hint = {}

        tokens = getattr(self.main_screen, 'tokens', None)
        if tokens is not None:
            try:
                self.token_widget.set_value(int(tokens.get_balance()))
                self.token_widget.set_state(int(tokens.get_balance()) > 0)
                tokens.bind(on_balance_changed=self._on_token_balance_changed)
            except Exception as e:
                print(f"⚠️ [BetsModal] token sync error: {e}")

        self.layout.add_widget(self.token_widget)

    def _on_token_balance_changed(self, instance, new_balance):
        if self.token_widget:
            try:
                self.token_widget.set_value(int(new_balance))
                self.token_widget.set_state(int(new_balance) > 0)
            except Exception:
                pass

    def _update_token_widget(self):
        if not self.token_widget:
            return
        data = self.cell_buttons.get(self.TOKEN_CELL)
        if not data:
            return
        btn = data['button']

        w = btn.width
        h = btn.height
        cx = btn.x + btn.width  / 2
        cy = btn.y + btn.height / 2

        self.token_widget.size = (w, h)
        self.token_widget.pos  = (cx - w / 2, cy - h / 2)

    # ==================== ТАЙМЕР ====================

    def create_timer_label(self):
        if self._locked:
            return
        if self.TIMER_CELL not in self.cell_buttons:
            return
        if self.timer_label is not None:
            return

        seconds = self._displayed_seconds_left or 0
        self.timer_label = Label(
            text=self._format_mm_ss(seconds),
            font_size='20sp',
            bold=True,
            color=((1, 0.3, 0.3, 1) if seconds <= 5 else (1, 1, 1, 1)),
            halign='center',
            valign='middle',
            size_hint=(None, None),
        )
        self.timer_label.bind(size=lambda lbl, _: setattr(lbl, 'text_size', lbl.size))
        self.layout.add_widget(self.timer_label)
        self._update_timer_label()

    def _update_timer_label(self):
        if not self.timer_label:
            return
        data = self.cell_buttons.get(self.TIMER_CELL)
        if not data:
            return
        btn = data['button']
        self.timer_label.pos  = btn.pos
        self.timer_label.size = btn.size

    def on_bets_timer_tick(self, seconds_left):
        if self._locked:
            return

        self._displayed_seconds_left = int(seconds_left)

        if self.timer_label is None:
            self.create_timer_label()

        if self.timer_label is not None:
            self.timer_label.text = self._format_mm_ss(self._displayed_seconds_left)
            self.timer_label.color = (
                (1, 0.3, 0.3, 1)
                if self._displayed_seconds_left <= 5
                else (1, 1, 1, 1)
            )

    # ==================== РЕЖИМ ПРОСМОТРА + BETS ARE CLOSED ====================

    def lock(self):
        if self._locked:
            return
        self._locked = True

        self._apply_locked_visual()

        if self.timer_label is not None:
            try:
                self.timer_label.opacity = 0
                self.timer_label.text = ''
            except Exception:
                pass

        self.show_bets_closed_overlay()

    def _apply_locked_visual(self):
        for pos, data in self.cell_buttons.items():
            if pos in (self.TOKEN_CELL, self.TIMER_CELL,
                       self.CONFIRM_CELL, self.CLEAR_CELL):
                continue
            btn = data['button']
            try:
                btn.opacity = LOCKED_OPACITY
                btn.disabled = False
            except Exception:
                pass

        if self.confirm_label is not None:
            self.confirm_label.opacity = 1.0
            self.confirm_label.text = self.CONFIRM_TEXT_LOCKED
        if self.clear_label is not None:
            self.clear_label.opacity = 1.0

        for badge in self.bet_badges.values():
            box = badge.get('box')
            if box is not None:
                try:
                    box.opacity = LOCKED_OPACITY
                except Exception:
                    pass

    def _render_saved_bets(self):
        for group_key, count in list(self.bets.items()):
            if count > 0:
                self._update_group_badge(group_key)

    def get_current_bets(self):
        return dict(self.bets)

    # ---------- BETS ARE CLOSED overlay ----------

    def show_bets_closed_overlay(self):
        self._cancel_bets_closed_auto_hide()

        if self.bets_closed_overlay is None:
            overlay = Widget(size_hint=(None, None))
            with overlay.canvas.before:
                Color(*BETS_CLOSED_OVERLAY_COLOR)
                rect = Rectangle(pos=overlay.pos, size=overlay.size)

            def _sync(inst, value):
                rect.pos = inst.pos
                rect.size = inst.size

            overlay.bind(pos=_sync, size=_sync)
            overlay._bg_rect = rect

            self.layout.add_widget(overlay)
            self.bets_closed_overlay = overlay

        if self.bets_closed_label is None:
            self.bets_closed_label = Label(
                text='BETS ARE CLOSED',
                font_size='42sp',
                bold=True,
                color=(1, 1, 1, 0.95),
                outline_width=2,
                outline_color=(0, 0, 0, 0.95),
                halign='center',
                valign='middle',
                size_hint=(None, None),
            )
            self.bets_closed_label.bind(
                size=lambda lbl, _: setattr(lbl, 'text_size', lbl.size)
            )
            self.layout.add_widget(self.bets_closed_label)

        if self.bets_closed_tap_zone is None:
            tap_zone = Button(
                text='',
                background_normal='',
                background_color=(0, 0, 0, 0),
                size_hint=(None, None),
            )
            tap_zone.bind(on_release=lambda inst: self.hide_bets_closed_overlay())
            self.layout.add_widget(tap_zone)
            self.bets_closed_tap_zone = tap_zone

        self._update_bets_closed_geometry()

        self._bets_closed_auto_hide_event = Clock.schedule_once(
            lambda dt: self.hide_bets_closed_overlay(),
            BETS_CLOSED_AUTO_HIDE_SECONDS,
        )

    def hide_bets_closed_overlay(self, *args):
        self._cancel_bets_closed_auto_hide()

        if self.bets_closed_tap_zone is not None:
            if self.bets_closed_tap_zone.parent:
                self.bets_closed_tap_zone.parent.remove_widget(self.bets_closed_tap_zone)
            self.bets_closed_tap_zone = None

        if self.bets_closed_overlay is not None and self.bets_closed_overlay.parent:
            self.bets_closed_overlay.parent.remove_widget(self.bets_closed_overlay)
        self.bets_closed_overlay = None

        if self.bets_closed_label is not None and self.bets_closed_label.parent:
            self.bets_closed_label.parent.remove_widget(self.bets_closed_label)
        self.bets_closed_label = None

    def _cancel_bets_closed_auto_hide(self):
        if self._bets_closed_auto_hide_event is not None:
            try:
                self._bets_closed_auto_hide_event.cancel()
            except Exception:
                pass
            self._bets_closed_auto_hide_event = None

    def _update_bets_closed_geometry(self):
        if self.bets_closed_tap_zone is not None:
            self.bets_closed_tap_zone.pos  = (0, 0)
            self.bets_closed_tap_zone.size = (Window.width, Window.height)

        if self.bets_closed_overlay is not None:
            self.bets_closed_overlay.pos  = (0, 0)
            self.bets_closed_overlay.size = (Window.width, Window.height)

        if self.bets_closed_label is not None:
            self.bets_closed_label.text_size = (None, None)
            self.bets_closed_label.texture_update()
            text_w, text_h = self.bets_closed_label.texture_size

            w = max(text_w + dp(40), Window.width * 0.5)
            h = max(text_h + dp(20), Window.height * 0.12)

            self.bets_closed_label.size = (w, h)
            self.bets_closed_label.pos  = (
                (Window.width  - w) / 2,
                (Window.height - h) / 2,
            )

    # ==================== ПРАВИЛА ВЫИГРЫША ====================

    def _is_group_winning(self, group_key, winning_number):
        try:
            label, gtype, column = group_key
        except Exception:
            return False

        wn_str = str(winning_number)

        if gtype == 'zero':
            if label == 'ZERO':
                return wn_str == '0'
            if label == 'DOUBLE ZERO':
                return wn_str == '00'
            return False

        try:
            num = int(winning_number)
        except Exception:
            return False

        if gtype == 'number':
            try:
                target = int(label)
            except Exception:
                target = -1
            return target == num

        if gtype == 'color':
            red_numbers = {
                1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36
            }
            if num == 0:
                return False
            is_red = num in red_numbers
            return (label == 'RED' and is_red) or (label == 'BLACK' and not is_red)

        if gtype == 'parity':
            if num == 0:
                return False
            is_even = (num % 2 == 0)
            return (label == 'EVEN' and is_even) or (label == 'ODD' and not is_even)

        if gtype == 'half':
            if num == 0:
                return False
            return (label == '1-18' and 1 <= num <= 18) or \
                   (label == '19-36' and 19 <= num <= 36)

        if gtype == 'dozen':
            if num == 0:
                return False
            if label == '1st 12' and 1 <= num <= 12:
                return True
            if label == '2nd 12' and 13 <= num <= 24:
                return True
            if label == '3rd 12' and 25 <= num <= 36:
                return True
            return False

        if gtype == 'column':
            if num == 0 or column is None:
                return False
            mapping = {1: 1, 2: 2, 0: 3}
            return mapping.get(num % 3) == column

        return False

    def _positions_for_group(self, group_key):
        return [pos for pos, key in self._pos_group.items() if key == group_key]

    def _positions_for_number(self, winning_number):
        wn_str = str(winning_number)

        if wn_str == '0':
            if self._roulette_type == 'american':
                return [3]
            return [3, 4, 5]
        if wn_str == '00':
            return [5] if self._roulette_type == 'american' else []

        try:
            num = int(winning_number)
        except Exception:
            return []

        result = []
        for pos, data in self.CELL_VALUES.items():
            if data.get('type') == 'number' and data.get('label') == str(num):
                result.append(pos)
        return result

    # ==================== БАЗОВЫЕ ПОДСВЕТКИ ====================

    def _make_cell_highlight(self, btn, rgb, alpha, radius_dp):
        col = Color(rgb[0], rgb[1], rgb[2], alpha)
        rrect = RoundedRectangle(pos=btn.pos, size=btn.size,
                                 radius=[dp(radius_dp)])
        btn.canvas.before.add(col)
        btn.canvas.before.add(rrect)

        def _sync(inst, value):
            rrect.pos = inst.pos
            rrect.size = inst.size

        btn.bind(pos=_sync, size=_sync)

        return {'btn': btn, 'color': col, 'rect': rrect, 'sync': _sync}

    def _remove_cell_highlight(self, item):
        btn = item.get('btn')
        col = item.get('color')
        rrect = item.get('rect')
        sync = item.get('sync')
        if btn is None:
            return
        if sync is not None:
            try:
                btn.unbind(pos=sync, size=sync)
            except Exception:
                pass
        try:
            if rrect is not None:
                btn.canvas.before.remove(rrect)
        except Exception:
            pass
        try:
            if col is not None:
                btn.canvas.before.remove(col)
        except Exception:
            pass

    # ---------- статичная синяя подсветка ----------

    def _apply_result_static_highlight(self, positions):
        self._clear_result_static_highlight()
        if not positions:
            return

        prev = {}
        items = []
        for pos in positions:
            data = self.cell_buttons.get(pos)
            if not data:
                continue
            btn = data['button']
            if btn.width <= 0 or btn.height <= 0:
                continue
            prev[pos] = btn.opacity
            try:
                btn.opacity = 1.0
            except Exception:
                pass
            items.append(
                self._make_cell_highlight(
                    btn, RESULT_CELL_RGB, RESULT_CELL_ALPHA,
                    RESULT_CELL_RADIUS_DP,
                )
            )

        self._result_static_items = items
        self._result_static_prev_opacity = prev

        if items:
            print(
                f"🔵 [BetsModal] статичная синяя подсветка номера: "
                f"позиции {positions}"
            )

    def _clear_result_static_highlight(self):
        for item in self._result_static_items:
            self._remove_cell_highlight(item)
        self._result_static_items = []

        for pos, op in list(self._result_static_prev_opacity.items()):
            data = self.cell_buttons.get(pos)
            if data:
                try:
                    data['button'].opacity = op
                except Exception:
                    pass
        self._result_static_prev_opacity.clear()

    # ---------- пульсации ----------

    def _make_pulse_item(self, btn, rgb, min_a, max_a, kind):
        item = self._make_cell_highlight(btn, rgb, min_a, RESULT_CELL_RADIUS_DP)
        item['kind'] = kind
        item['min_a'] = float(min_a)
        item['max_a'] = float(max_a)
        self._pulse_prev_opacity.setdefault(btn.position_index, btn.opacity)
        try:
            btn.opacity = 1.0
        except Exception:
            pass
        return item

    def _start_pulse_for_item(self, item):
        if item is None:
            return
        col = item.get('color')
        if col is None:
            return

        min_a = item['min_a']
        max_a = item['max_a']
        duration = WINNING_PULSE_DURATION

        col.a = min_a
        anim_up = Animation(a=max_a, duration=duration, t='in_out_sine')
        anim_down = Animation(a=min_a, duration=duration, t='in_out_sine')
        anim = anim_up + anim_down

        def _on_complete(*_args):
            if not self._pulse_running:
                return
            if item not in self._pulse_items:
                return
            self._start_pulse_for_item(item)

        anim.bind(on_complete=_on_complete)
        anim.start(col)
        self._pulse_anims[id(item)] = anim

    def _stop_pulse_for_item(self, item):
        col = item.get('color')
        anim = self._pulse_anims.pop(id(item), None)
        if col is not None:
            if anim is not None:
                try:
                    anim.cancel(col)
                except Exception:
                    pass
            try:
                Animation.cancel_all(col, 'a')
            except Exception:
                pass
            try:
                col.a = 0.0
            except Exception:
                pass

    def _stop_all_pulses(self):
        self._pulse_running = False
        for item in self._pulse_items:
            self._stop_pulse_for_item(item)
            self._remove_cell_highlight(item)
        self._pulse_items = []
        self._pulse_anims.clear()

        for pos, op in list(self._pulse_prev_opacity.items()):
            data = self.cell_buttons.get(pos)
            if data:
                try:
                    data['button'].opacity = op
                except Exception:
                    pass
        self._pulse_prev_opacity.clear()

    # ==================== ПРИМЕНЕНИЕ ВСЕХ ПОДСВЕТОК ====================

    def _apply_all_highlights(self):
        self._stop_all_pulses()
        self._clear_result_static_highlight()

        if not self._locked or self._winning_number is None:
            return

        result_positions = set(self._positions_for_number(self._winning_number))

        winning_positions = set()
        for group_key, count in self.bets.items():
            if count <= 0:
                continue
            if not self._is_group_winning(group_key, self._winning_number):
                continue
            winning_positions.update(self._positions_for_group(group_key))

        overlap = result_positions & winning_positions
        static_blue_positions = result_positions - overlap
        green_positions = winning_positions - overlap
        blue_pulse_positions = overlap

        self._apply_result_static_highlight(list(static_blue_positions))

        pulse_items = []

        for pos in green_positions:
            data = self.cell_buttons.get(pos)
            if not data:
                continue
            btn = data['button']
            if btn.width <= 0 or btn.height <= 0:
                continue
            pulse_items.append(self._make_pulse_item(
                btn, WINNING_CELL_RGB,
                WINNING_PULSE_MIN_ALPHA, WINNING_PULSE_MAX_ALPHA,
                'green',
            ))

        for pos in blue_pulse_positions:
            data = self.cell_buttons.get(pos)
            if not data:
                continue
            btn = data['button']
            if btn.width <= 0 or btn.height <= 0:
                continue
            pulse_items.append(self._make_pulse_item(
                btn, RESULT_CELL_RGB,
                RESULT_PULSE_MIN_ALPHA, RESULT_PULSE_MAX_ALPHA,
                'blue',
            ))

        self._pulse_items = pulse_items
        self._pulse_running = True

        for item in pulse_items:
            self._start_pulse_for_item(item)

        if pulse_items:
            print(
                f"✨ [BetsModal] пульсации: "
                f"зелёных={len(green_positions)}, "
                f"синих={len(blue_pulse_positions)}, "
                f"статичных синих={len(static_blue_positions)}"
            )

    # ==================== СТАВКИ ====================

    def _is_bet_cell(self, pos):
        if pos in (self.TOKEN_CELL, self.TIMER_CELL,
                   self.CONFIRM_CELL, self.CLEAR_CELL):
            return False
        return pos in self._pos_group

    def _on_cell_press(self, instance):
        pos = getattr(instance, 'position_index', None)
        if pos is None:
            return
        if self._locked:
            return
        if pos in (self.TOKEN_CELL, self.TIMER_CELL,
                   self.CONFIRM_CELL, self.CLEAR_CELL):
            return

        if self._is_split_cell(pos):
            group_key = self._resolve_split_group(instance)
            if group_key is None:
                return
            self._pending_split_group = group_key
            self._long_press_fired[pos] = False

            def _fire_long_press(dt):
                self._long_press_fired[pos] = True
                self._on_long_press_group(group_key)

            self._long_press_events[pos] = Clock.schedule_once(
                _fire_long_press, LONG_PRESS_SECONDS
            )
            return

        if not self._is_bet_cell(pos):
            return

        self._long_press_fired[pos] = False

        def _fire_long_press(dt):
            self._long_press_fired[pos] = True
            self._on_long_press(pos)

        self._long_press_events[pos] = Clock.schedule_once(
            _fire_long_press, LONG_PRESS_SECONDS
        )

    def _on_cell_release(self, instance):
        pos = getattr(instance, 'position_index', None)
        if pos is None:
            return

        if pos == self.TOKEN_CELL:
            return
        if pos == self.TIMER_CELL:
            return

        if pos == self.CONFIRM_CELL:
            if self._locked:
                self.on_back_pressed(instance)
            else:
                self.on_confirm_pressed(instance)
            return

        if pos == self.CLEAR_CELL:
            self.on_clear_pressed(instance)
            return

        if self._is_split_cell(pos):
            ev = self._long_press_events.pop(pos, None)
            if ev is not None:
                ev.cancel()
            if self._long_press_fired.pop(pos, False):
                return
            if self._locked:
                return
            group_key = getattr(self, '_pending_split_group', None)
            self._pending_split_group = None
            if group_key is None:
                return
            self._place_bet_on_group(group_key, pos)
            return

        ev = self._long_press_events.pop(pos, None)
        if ev is not None:
            ev.cancel()

        if self._long_press_fired.pop(pos, False):
            return

        if self._locked:
            return

        if not self._is_bet_cell(pos):
            return

        self._on_short_click(pos)

    def _on_short_click(self, pos):
        group_key = self._group_key(pos)
        if group_key is None:
            return
        self._place_bet_on_group(group_key, pos)

    def _place_bet_on_group(self, group_key, pos):
        cost = self._group_cost_for(group_key)

        tokens = getattr(self.main_screen, 'tokens', None)
        if tokens is None:
            print("⚠️ [BetsModal] нет tokens на main_screen")
            return

        balance = int(tokens.get_balance())
        if balance < cost:
            print(
                f"💸 [BetsModal] недостаточно монет: "
                f"нужно {cost}, есть {balance}"
            )
            self._play_reject_sound()
            self._flash_balance_widget()
            return

        if not self._tokens_spend(tokens, cost):
            print("⚠️ [BetsModal] не удалось списать монеты")
            self._play_reject_sound()
            self._flash_balance_widget()
            return

        self.bets[group_key] = self.bets.get(group_key, 0) + 1
        self._update_group_badge(group_key)

        # ✅ NEW: звук подтверждения ставки + средняя вибрация
        self._play_set_value_sound()
        self._vibrate_medium_on_bet()

        print(
            f"🎯 [BetsModal] ставка cell {pos} ({group_key}): "
            f"-{cost} монет, всего ставок {self.bets[group_key]}"
        )

    def _on_long_press(self, pos):
        group_key = self._group_key(pos)
        if group_key is None:
            return
        self._on_long_press_group(group_key)

    def _on_long_press_group(self, group_key):
        count = self.bets.pop(group_key, 0)
        if count <= 0:
            return

        cost = self._group_cost_for(group_key)
        refund = count * cost

        if self._locked:
            print(
                f"🗑️ [BetsModal] long-press (просмотр) {group_key}: "
                f"ставка стёрта (без возврата монет)"
            )
        else:
            tokens = getattr(self.main_screen, 'tokens', None)
            if tokens is not None:
                self._tokens_add(tokens, refund)
            print(
                f"↩️ [BetsModal] long-press {group_key}: "
                f"возвращено {refund} монет"
            )

        self._remove_group_badge(group_key)

        # ✅ Если после long-press не осталось ставок — синхронизируем
        # очистку со «сохранёнными» ставками на RouletteScreen.
        if not self.bets:
            self._sync_clear_to_main_screen()

        if self._locked and self._winning_number is not None:
            self._apply_all_highlights()

    def _on_clear_all(self):
        # ✅ Даже если локально пусто — синхронизируем «сохранённые» ставки,
        # чтобы они не вернулись при повторном открытии модалки.
        if not self.bets:
            print("🧹 [BetsModal] CLEAR: ставок нет")
            self._sync_clear_to_main_screen()
            return

        total = 0
        for group_key, count in self.bets.items():
            cost = self._group_cost_for(group_key)
            total += count * cost

        if self._locked:
            print(
                f"🧹 [BetsModal] CLEAR (просмотр): ставки стёрты, "
                f"монеты не возвращены (было ставок на {total})"
            )
        else:
            tokens = getattr(self.main_screen, 'tokens', None)
            if tokens is not None and total > 0:
                self._tokens_add(tokens, total)
            print(f"🧹 [BetsModal] CLEAR: возвращено {total} монет")

        self.bets.clear()
        for key in list(self.bet_badges.keys()):
            self._remove_group_badge(key)

        # ✅ Синхронизируем очистку со «сохранёнными» ставками
        # на RouletteScreen — иначе они вернутся при повторном входе.
        self._sync_clear_to_main_screen()

        if self._locked and self._winning_number is not None:
            self._apply_all_highlights()
        else:
            self._stop_all_pulses()

    def _sync_clear_to_main_screen(self):
        """Сообщает RouletteScreen, что сохранённые ставки надо сбросить."""
        main = getattr(self, 'main_screen', None)
        if main is None:
            return
        fn = getattr(main, 'clear_saved_bets', None)
        if callable(fn):
            try:
                fn()
                return
            except Exception as e:
                print(f"⚠️ [BetsModal] main_screen.clear_saved_bets error: {e}")
        # Fallback: напрямую обнуляем поля, если метод не добавлен.
        try:
            main.last_bets = {}
            main.current_bets = {}
            print("🧹 [BetsModal] fallback: main_screen.last_bets / current_bets сброшены")
        except Exception as e:
            print(f"⚠️ [BetsModal] fallback clear error: {e}")

    def _flash_balance_widget(self):
        """
        Мерцание ТОЛЬКО цифры счётчика (value_label), а не всего виджета.
        Мерцаем ЛОКАЛЬНЫЙ self.token_widget внутри BetsModal.
        """
        label = None
        if self.token_widget is not None:
            label = getattr(self.token_widget, 'value_label', None)

        if label is None:
            print("⚠️ [BetsModal] _flash_balance_widget: value_label отсутствует")
            return

        yellow = (1, 0.9, 0.2, 1)
        red = (1, 0, 0, 1)

        original_font_size = label.font_size
        try:
            label.font_size = original_font_size * 1.15
        except Exception:
            pass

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
                lbl = getattr(self.token_widget, 'value_label', None) if self.token_widget else None
                if lbl is None:
                    return
                try:
                    lbl.color = color
                except Exception:
                    return
                if is_last:
                    try:
                        lbl.font_size = original_font_size
                    except Exception:
                        pass
                    if hasattr(self.token_widget, '_update_layout'):
                        try:
                            self.token_widget._update_layout()
                        except Exception:
                            pass
            return _apply

        for delay, color in schedule:
            is_last = (delay == schedule[-1][0])
            Clock.schedule_once(make_apply(color, is_last), delay)

    # ---------- LuckyToken ----------

    def _tokens_add(self, tokens, amount):
        amount = int(amount)
        if amount <= 0:
            return True
        for method_name in ('add', 'add_balance', 'add_coins'):
            fn = getattr(tokens, method_name, None)
            if callable(fn):
                try:
                    fn(amount)
                    return True
                except Exception as e:
                    print(f"⚠️ [BetsModal] {method_name}({amount}) error: {e}")
        try:
            current = int(tokens.get_balance())
            tokens.set_balance(current + amount)
            return True
        except Exception as e:
            print(f"⚠️ [BetsModal] fallback add error: {e}")
            return False

    def _tokens_spend(self, tokens, amount):
        amount = int(amount)
        if amount <= 0:
            return True
        for method_name in ('spend', 'spend_balance', 'spend_coins'):
            fn = getattr(tokens, method_name, None)
            if callable(fn):
                try:
                    result = fn(amount)
                    return bool(result) if result is not None else True
                except Exception as e:
                    print(f"⚠️ [BetsModal] {method_name}({amount}) error: {e}")
        try:
            current = int(tokens.get_balance())
            if current < amount:
                return False
            tokens.set_balance(current - amount)
            return True
        except Exception as e:
            print(f"⚠️ [BetsModal] fallback spend error: {e}")
            return False

    # ---------- бейджи ----------

    def _update_group_badge(self, group_key):
        amount = self.bets.get(group_key, 0)
        if amount <= 0:
            self._remove_group_badge(group_key)
            return

        anchor_pos = self._anchor_pos(group_key)
        if anchor_pos is None:
            return

        existing = self.bet_badges.get(group_key)
        if existing:
            existing['label'].text = str(amount)
            self._position_group_badge(group_key)
            return

        data = self.cell_buttons.get(anchor_pos)
        if not data:
            return
        btn = data['button']

        box = FloatLayout(size_hint=(None, None))
        with box.canvas.before:
            Color(0, 0, 0, 0.65)
            bg = RoundedRectangle(pos=box.pos, size=box.size, radius=[dp(4)])

        def _sync_bg(inst, value):
            bg.pos = inst.pos
            bg.size = inst.size

        box.bind(pos=_sync_bg, size=_sync_bg)

        icon = None
        if os.path.exists(COIN_ICON_PATH):
            icon = Image(
                source=COIN_ICON_PATH,
                allow_stretch=True,
                keep_ratio=True,
                size_hint=(None, None),
                pos_hint={'x': 0, 'center_y': 0.5},
            )
            box.add_widget(icon)

        label = Label(
            text=str(amount),
            font_size='12sp',
            bold=True,
            color=(1, 1, 1, 1),
            halign='center',
            valign='middle',
            size_hint=(None, None),
        )
        box.add_widget(label)

        self.layout.add_widget(box)

        self.bet_badges[group_key] = {
            'box': box,
            'label': label,
            'icon': icon,
            'bg': bg,
            'anchor_pos': anchor_pos,
        }

        self._position_group_badge(group_key)

        if self._locked:
            try:
                box.opacity = LOCKED_OPACITY
            except Exception:
                pass

    def _position_group_badge(self, group_key):
        badge = self.bet_badges.get(group_key)
        if not badge:
            return

        if (self._roulette_type == 'american'
                and group_key == ('DOUBLE ZERO', 'zero', None)):
            data4 = self.cell_buttons.get(self.SPLIT_CELL)
            if data4:
                btn4 = data4['button']
                self._position_badge_at(
                    btn4, badge,
                    custom_x=btn4.x + btn4.width / 2 + dp(1),
                )
                return

        anchor_pos = badge.get('anchor_pos')
        data = self.cell_buttons.get(anchor_pos)
        if not data:
            return
        btn = data['button']
        self._position_badge_at(btn, badge)

    def _position_badge_at(self, btn, badge, custom_x=None):
        """
        Логика отрисовки цифры — как в TokenWidget._update_layout:
          • один Label;
          • text_size = size = квадрат;
          • шрифт подбирается по ширине текста.
        Фон (box) фиксированной ширины под 2 символа (образец через CoreLabel).
        """
        box = badge['box']
        icon = badge['icon']
        label = badge['label']

        badge_h = max(dp(18), btn.height * 0.28)
        icon_size = badge_h * 0.8
        label_font = max(dp(9), badge_h * 0.55)

        # ✅ Фон: фиксированная ширина под 2 символа (через CoreLabel).
        try:
            sample = CoreLabel(
                text='00',
                font_size=label_font,
                bold=True,
            )
            sample.refresh()
            text_w = max(dp(8), sample.texture.size[0])
        except Exception:
            text_w = max(dp(8), label_font * 1.4)

        if icon is not None:
            pad = dp(2)
            badge_w = icon_size + pad + text_w + pad * 2
        else:
            pad = dp(3)
            badge_w = text_w + pad * 2

        if custom_x is not None:
            bx = custom_x
        else:
            bx = btn.x + dp(2)

        by = btn.top - badge_h - dp(2)

        box.size = (badge_w, badge_h)
        box.pos  = (bx, by)

        if icon is not None:
            icon.size = (icon_size, icon_size)
            icon.pos  = (box.x + dp(2),
                         box.y + (badge_h - icon_size) / 2)

        # ============================================================
        # ✅ Логика как в TokenWidget._update_layout:
        #    1) Label.size = Label.text_size = (token_size, token_size);
        #    2) font_size = token_size * 0.2, автоподгонка по ширине.
        # ============================================================
        label_x = box.x + (icon_size if icon is not None else 0) + dp(2)
        label_area_w = badge_w - (label_x - box.x)
        label_area_h = badge_h

        token_size = min(label_area_w, label_area_h)

        label.size = (token_size, token_size)
        label.center = (label_x + token_size / 2,
                        box.y + badge_h / 2)

        label.text_size = (token_size, token_size)

        font_size = token_size * 0.2

        text = str(label.text)
        needed_width = len(text) * font_size * 0.62
        if needed_width > token_size and token_size > 0:
            font_size = font_size * (token_size / needed_width)

        font_size = max(dp(9), font_size)

        label.font_size = font_size
        label.color = (1, 1, 1, 1)
        label.halign = 'center'
        label.valign = 'middle'

    def _remove_group_badge(self, group_key):
        badge = self.bet_badges.pop(group_key, None)
        if badge:
            box = badge.get('box')
            if box is not None and box.parent:
                box.parent.remove_widget(box)

    def _update_all_badges(self):
        for key in list(self.bet_badges.keys()):
            self._position_group_badge(key)

    # ==================== ОПИСАНИЕ ЯЧЕЙКИ ====================

    def _describe_cell(self, position):
        data = self.CELL_VALUES.get(position, None)
        if data is None:
            return {
                'position': position,
                'label': '(не назначено)',
                'type': 'none',
                'column': None,
                'assigned': False,
            }

        return {
            'position': position,
            'label': data.get('label', f'#{position}'),
            'type': data.get('type', 'unknown'),
            'column': data.get('column', None),
            'assigned': True,
        }

    # ==================== ПОДТВЕРЖДЕНИЕ / BACK ====================

    def on_confirm_pressed(self, instance=None):
        print(f"✅ [BetsModal] PLACE BETS pressed, bets={dict(self.bets)}")

        if hasattr(self.main_screen, 'on_bets_confirmed'):
            try:
                self.main_screen.on_bets_confirmed(dict(self.bets))
            except Exception as e:
                print(f"⚠️ [BetsModal] on_bets_confirmed error: {e}")

        if hasattr(self.main_screen, 'play_chamber_sound'):
            self.main_screen.play_chamber_sound()

        self.dismiss()

    def on_back_pressed(self, instance=None):
        print("↩️ [BetsModal] BACK — закрываем модалку без сохранения")
        self.dismiss()

    def on_clear_pressed(self, instance=None):
        print("🧹 [BetsModal] CLEAR pressed")
        self._on_clear_all()

    # ==================== DISMISS ====================

    def dismiss(self, *args, **kwargs):
        for ev in list(self._long_press_events.values()):
            try:
                ev.cancel()
            except Exception:
                pass
        self._long_press_events.clear()
        self._long_press_fired.clear()

        self._stop_all_pulses()
        self._clear_result_static_highlight()

        for key in list(self.bet_badges.keys()):
            self._remove_group_badge(key)

        self.hide_bets_closed_overlay()

        tokens = getattr(self.main_screen, 'tokens', None)
        if tokens is not None:
            try:
                tokens.unbind(on_balance_changed=self._on_token_balance_changed)
            except Exception:
                pass

        try:
            Window.unbind(on_resize=self._on_window_resize)
        except Exception:
            pass
        super().dismiss(*args, **kwargs)
