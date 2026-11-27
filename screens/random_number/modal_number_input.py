# modal_number_input.py
from kivy.uix.modalview import ModalView
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.utils import platform
import os

from sound_manager import SoundManager


class ImageButton(Button):
    """Оставлен для обратной совместимости (в попапе не используется)."""

    def __init__(self, image_source='', text='', **kwargs):
        super().__init__(**kwargs)
        self.background_normal = ''
        self.background_down = ''
        self.background_color = (0, 0, 0, 0)

        self.button_text = text
        self.text_font_size = kwargs.get('font_size', 24)
        self.text_color = kwargs.get('color', (1, 1, 1, 1))

        self._click_sound = None
        self._sound_manager = SoundManager()
        self._load_click_sound()

        self.bg_image = Image(
            source=image_source,
            allow_stretch=True,
            keep_ratio=False,
            size=self.size,
            pos=self.pos
        )
        self.add_widget(self.bg_image)

        self.text_label = Label(
            text=text,
            font_size=self.text_font_size,
            color=self.text_color,
            bold=True,
            size=self.size,
            pos=self.pos,
            halign='center',
            valign='middle'
        )
        self.add_widget(self.text_label)

        self.bind(size=self._update_widgets, pos=self._update_widgets)

    def _load_click_sound(self):
        try:
            from kivy.core.audio import SoundLoader
            sound_path = 'assets/sounds/r_number/set_value.ogg'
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

    def _update_widgets(self, instance, value):
        if hasattr(self, 'bg_image'):
            self.bg_image.size = self.size
            self.bg_image.pos = self.pos
        if hasattr(self, 'text_label'):
            self.text_label.size = self.size
            self.text_label.pos = self.pos

    def on_press(self):
        self.play_click_sound()
        super().on_press()


class SimpleNumberInputPopup(ModalView):
    """Попап: неоновая картинка — это и есть поле ввода, на весь попап.

    Курсор и текст рисуются поверх картинки благодаря прозрачному
    TextInput, растянутому на весь попап. Отдельных кнопок нет.
    Подтверждение — Enter на клавиатуре.

    ✅ Попап прижат верхним краем к верхнему краю экрана.
    ✅ Поле ввода (текст + курсор) — по центру попапа.
    ✅ Шрифт поля ввода — как у MIN/MAX: голубой, размер от попапа.
    """

    # ✅ Неоновая картинка — та же, что у MIN / MAX
    NEON_IMAGE_PATH = 'assets/images/buttons/neon_button.png'

    # ✅ Цвет шрифта — как у надписей MIN / MAX
    TEXT_COLOR = (0.2, 0.8, 1, 1)

    # ✅ Размер шрифта — как у MIN / MAX (зависит от размера попапа)
    FONT_SIZE_COEFF = 0.25
    FONT_SIZE_MIN = 24
    FONT_SIZE_MAX = 60

    def __init__(self, current_value=0, on_submit=None, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (0.7, 0.4)
        # ✅ Прижимаем попап к верхнему краю экрана
        self.pos_hint = {'center_x': 0.5, 'top': 1.0}
        self.auto_dismiss = True
        self.on_submit = on_submit
        self._sound_manager = SoundManager()

        self._submit_in_progress = False
        self._keyboard_bound = False

        self.layout = FloatLayout()

        # ===== 1. Неоновая картинка — на весь попап =====
        self.neon_image = Image(
            source=self.NEON_IMAGE_PATH,
            allow_stretch=True,
            keep_ratio=False,
            size_hint=(1, 1),
            pos_hint={'x': 0, 'y': 0},
        )
        self.layout.add_widget(self.neon_image)

        # ===== 2. Прозрачный TextInput — на весь попап =====
        # background_color=(0,0,0,0) => виден только текст и курсор.
        # ⚠️ У TextInput НЕТ свойства valign — только halign.
        # Вертикальная центровка — через padding (сверху и снизу одинаково).
        popup_width = Window.width * 0.7
        popup_height = Window.height * 0.4

        # ✅ Размер шрифта — та же формула, что у MIN/MAX
        text_input_font_size = min(popup_width, popup_height) * self.FONT_SIZE_COEFF
        text_input_font_size = max(self.FONT_SIZE_MIN, min(self.FONT_SIZE_MAX, text_input_font_size))

        # ✅ Вертикальная центровка текста и курсора:
        #    верхний и нижний padding = (высота попапа - высота строки) / 2.
        line_height = text_input_font_size * 1.2
        v_pad = max(0, (popup_height - line_height) / 2)

        self.text_input = TextInput(
            text="",
            font_size=text_input_font_size,
            size_hint=(1, 1),
            pos_hint={'x': 0, 'y': 0},
            multiline=False,
            input_filter='int',
            halign='center',
            padding=(10, v_pad, 10, v_pad),
            background_color=(0, 0, 0, 0),
            # ✅ Голубой шрифт — как у MIN / MAX
            foreground_color=self.TEXT_COLOR,
            # ✅ Курсор тоже голубой, чтобы сочетался со шрифтом
            cursor_color=self.TEXT_COLOR,
            cursor_width=2,
            background_normal='',
            background_active='',
        )
        self.text_input.bind(text=self.on_text_change)
        self.text_input.bind(on_text_validate=self._on_text_validate)
        self.layout.add_widget(self.text_input)

        self.add_widget(self.layout)

        self._last_value = ""

        Clock.schedule_once(lambda dt: self._focus_input(), 0.3)
        Clock.schedule_once(lambda dt: self._bind_keyboard(), 0.1)

    # ==================== ВИБРАЦИЯ ====================

    def _vibrate_medium(self):
        try:
            if self._sound_manager:
                self._sound_manager.vibrate(0.06)
        except Exception as e:
            print(f"[VIBRO] Ошибка вибрации: {e}")

    # ==================== ФОКУС / КЛАВИАТУРА ====================

    def _focus_input(self):
        if hasattr(self, 'text_input'):
            self.text_input.focus = True

    def _bind_keyboard(self):
        if self._keyboard_bound:
            return
        try:
            Window.bind(on_keyboard=self._on_window_keyboard)
            self._keyboard_bound = True
            print("[POPUP] Window.on_keyboard привязан")
        except Exception as e:
            print(f"[POPUP] Не удалось привязать on_keyboard: {e}")

    def _unbind_keyboard(self):
        if not self._keyboard_bound:
            return
        try:
            Window.unbind(on_keyboard=self._on_window_keyboard)
        except Exception:
            pass
        self._keyboard_bound = False
        print("[POPUP] Window.on_keyboard отвязан")

    # ==================== ОБРАБОТКА ENTER ====================

    def _on_text_validate(self, instance):
        """Штатный путь: Enter на клавиатуре (multiline=False)."""
        print("[POPUP] on_text_validate (Enter)")
        self._on_submit(instance)

    def _on_window_keyboard(self, window, key, scancode, codepoint, modifiers):
        """Страховка для Android: Enter (13) и numpad Enter (271)."""
        if key not in (13, 271):
            return False
        if not getattr(self, '_is_open', True):
            return False
        if not (hasattr(self, 'text_input') and self.text_input and self.text_input.focus):
            return False

        print(f"[POPUP] on_keyboard перехватил Enter (key={key})")
        self._on_submit(self.text_input)
        return True

    # ==================== ВАЛИДАЦИЯ ====================

    def on_text_change(self, instance, value):
        if value == '' or value == '-':
            self._last_value = value
            return

        if len(value) > 10:
            if hasattr(self, '_last_value'):
                self.text_input.text = self._last_value
            return

        try:
            num = int(value)
            if num > 999999999 or num < -999999999:
                if hasattr(self, '_last_value'):
                    self.text_input.text = self._last_value
                return
            self._last_value = value
        except ValueError:
            if hasattr(self, '_last_value'):
                self.text_input.text = self._last_value

    # ==================== ПОДТВЕРЖДЕНИЕ ====================

    def _on_submit(self, instance):
        if self._submit_in_progress:
            print("[POPUP] _on_submit уже выполняется — пропускаем")
            return
        self._submit_in_progress = True

        self._vibrate_medium()

        try:
            if hasattr(self, 'text_input') and self.text_input:
                self.text_input.focus = False
        except Exception:
            pass

        text_value = self.text_input.text.strip()

        if text_value == '' or text_value == '-':
            print(f"[POPUP] Поле ввода пустое, передаём None")
            if self.on_submit:
                self.on_submit(None)
            self.dismiss()
            return

        try:
            value = int(text_value)
            if value > 999999999:
                value = 999999999
            elif value < -999999999:
                value = -999999999
            if self.on_submit:
                self.on_submit(value)
        except Exception as e:
            print(f"[POPUP] Ошибка преобразования: {e}")
            if self.on_submit:
                self.on_submit(0)
        self.dismiss()

    # ==================== ЖИЗНЕННЫЙ ЦИКЛ ====================

    def on_dismiss(self):
        self._unbind_keyboard()
        self._submit_in_progress = False

        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                InputMethodManager = autoclass('android.view.inputmethod.InputMethodManager')
                Context = autoclass('android.content.Context')

                activity = PythonActivity.mActivity
                imm = activity.getSystemService(Context.INPUT_METHOD_SERVICE)
                current_focus = activity.getCurrentFocus()

                if current_focus:
                    imm.hideSoftInputFromWindow(current_focus.getWindowToken(), 0)
                    print("[KEYBOARD] Клавиатура скрыта")
            except Exception as e:
                print(f"[KEYBOARD] Ошибка скрытия клавиатуры: {e}")
        super().on_dismiss()


class CustomModal(SimpleNumberInputPopup):
    pass
