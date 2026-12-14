# components/ad_button.py
# Переиспользуемый UI-компонент кнопки просмотра рекламы.

from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.image import Image
from kivy.graphics import PushMatrix, PopMatrix, Rotate
from kivy.properties import NumericProperty, StringProperty
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp


AD_BUTTON_IMAGE = 'assets/images/buttons/AD_button.png'


class AdButton(ButtonBehavior, Image):
    """Кнопка просмотра рекламы с настройкой позиции, угла поворота и параметров показа рекламы."""

    DEFAULT_SIZE_HINT = (None, None)
    DEFAULT_GAP_RATIO = -0.2
    DEFAULT_VERTICAL_OFFSET_RATIO = 0.15
    DEFAULT_HEIGHT_RATIO = 0.30
    DEFAULT_ASPECT_RATIO = 1.40
    DEFAULT_ROTATION = 0.0
    DEFAULT_SCREEN_ORIENTATION = 'landscape'
    DEFAULT_AD_ROTATION = 0.0
    DEFAULT_HIT_PAD_X = dp(18)
    DEFAULT_HIT_PAD_Y = dp(18)

    rotation = NumericProperty(DEFAULT_ROTATION)
    screen_orientation = StringProperty(DEFAULT_SCREEN_ORIENTATION)
    ad_rotation = NumericProperty(DEFAULT_AD_ROTATION)
    hit_pad_x = NumericProperty(DEFAULT_HIT_PAD_X)
    hit_pad_y = NumericProperty(DEFAULT_HIT_PAD_Y)

    def __init__(
        self,
        on_ad_click=None,
        rotation=DEFAULT_ROTATION,
        screen_orientation=DEFAULT_SCREEN_ORIENTATION,
        ad_rotation=DEFAULT_AD_ROTATION,
        hit_pad_x=DEFAULT_HIT_PAD_X,
        hit_pad_y=DEFAULT_HIT_PAD_Y,
        **kwargs,
    ):
        kwargs.setdefault('source', AD_BUTTON_IMAGE)
        kwargs.setdefault('fit_mode', 'contain')
        kwargs.setdefault('size_hint', self.DEFAULT_SIZE_HINT)
        kwargs.setdefault('mipmap', True)

        super().__init__(**kwargs)

        self.rotation = rotation
        self.screen_orientation = screen_orientation
        self.ad_rotation = ad_rotation
        self.hit_pad_x = hit_pad_x
        self.hit_pad_y = hit_pad_y
        self._on_ad_click = on_ad_click
        self._anchor_widget = None
        self._gap_ratio = self.DEFAULT_GAP_RATIO
        self._vertical_offset_ratio = self.DEFAULT_VERTICAL_OFFSET_RATIO
        self._height_ratio = self.DEFAULT_HEIGHT_RATIO
        self._aspect_ratio = self.DEFAULT_ASPECT_RATIO

        self._rotate = None
        self._setup_rotation()

        self.bind(texture=self._smooth_texture)
        self.bind(on_release=self._handle_release)
        self.bind(pos=self._update_rotation_origin, size=self._update_rotation_origin)
        self.bind(rotation=self._on_rotation_change)
        Window.bind(size=self._on_window_resize)

    def collide_point(self, x, y):
        if self.disabled or self.opacity <= 0.05:
            return False
        if super().collide_point(x, y):
            return True
        pad_x = max(0.0, float(self.hit_pad_x))
        pad_y = max(0.0, float(self.hit_pad_y))
        return (
            (self.x - pad_x) <= x <= (self.right + pad_x) and
            (self.y - pad_y) <= y <= (self.top + pad_y)
        )

    def _setup_rotation(self):
        with self.canvas.before:
            PushMatrix()
            self._rotate = Rotate(angle=self.rotation, origin=self.center)
        with self.canvas.after:
            PopMatrix()

    def _update_rotation_origin(self, *args):
        if self._rotate is not None:
            self._rotate.origin = self.center

    def _on_rotation_change(self, instance, value):
        if self._rotate is not None:
            self._rotate.angle = value
            self._rotate.origin = self.center
        if self._anchor_widget is not None:
            self.sync_to_token_widget(self._anchor_widget)

    def _smooth_texture(self, *args):
        tex = self.texture
        if tex:
            tex.mag_filter = 'linear'
            tex.min_filter = 'linear_mipmap_linear'
            tex.mipmap = True

    def _handle_release(self, instance):
        if callable(self._on_ad_click):
            self._on_ad_click(instance)

    def _on_window_resize(self, *args):
        if self._anchor_widget is not None:
            Clock.schedule_once(lambda dt: self.sync_to_token_widget(self._anchor_widget), 0)

    def attach_to_token_widget(
        self,
        token_widget,
        gap_ratio=DEFAULT_GAP_RATIO,
        vertical_offset_ratio=DEFAULT_VERTICAL_OFFSET_RATIO,
        height_ratio=DEFAULT_HEIGHT_RATIO,
        aspect_ratio=DEFAULT_ASPECT_RATIO,
        rotation=None,
    ):
        """Привязывает кнопку к TokenWidget, чтобы она следовала за ним при изменении размеров."""
        if self._anchor_widget is not None:
            try:
                self._anchor_widget.unbind(pos=self._on_anchor_change, size=self._on_anchor_change)
            except Exception:
                pass

        self._anchor_widget = token_widget
        self._gap_ratio = gap_ratio
        self._vertical_offset_ratio = vertical_offset_ratio
        self._height_ratio = height_ratio
        self._aspect_ratio = aspect_ratio

        if rotation is not None:
            self.rotation = rotation
        elif token_widget is not None and hasattr(token_widget, 'rotation'):
            self.rotation = token_widget.rotation

        if token_widget is not None:
            token_widget.bind(pos=self._on_anchor_change, size=self._on_anchor_change)
            Clock.schedule_once(lambda dt: self.sync_to_token_widget(token_widget), 0)

    def _on_anchor_change(self, *args):
        if self._anchor_widget is not None:
            self.sync_to_token_widget(self._anchor_widget)

    def _rotated_xy_offsets(self, dx, dy):
        norm = self.rotation % 360
        if abs(norm - 270) < 1e-3:  # -90°
            return dy, -dx
        if abs(norm - 90) < 1e-3:   # +90°
            return -dy, dx
        if abs(norm - 180) < 1e-3:  # 180°
            return -dx, -dy
        return dx, dy

    def sync_to_token_widget(self, token_widget):
        """Ставит кнопку рядом с жетоном внутри TokenWidget с учётом угла поворота и осей X/Y."""
        if token_widget is None or token_widget.width <= 0 or token_widget.height <= 0:
            return

        w, h = token_widget.width, token_widget.height
        frac = getattr(token_widget, 'BUTTON_WIDTH_FRACTION', 1.0)
        token_size = min(w * frac, h)
        token_center_x = token_widget.x + w / 2
        token_center_y = token_widget.y + h / 2

        btn_h = max(24.0, token_size * self._height_ratio)
        btn_w = btn_h * self._aspect_ratio

        local_dx = token_size / 2 + max(-60.0, token_size * self._gap_ratio) + btn_w / 2
        local_dy = token_size * self._vertical_offset_ratio

        offset_x, offset_y = self._rotated_xy_offsets(local_dx, local_dy)

        cx = token_center_x + offset_x
        cy = token_center_y + offset_y

        x = max(0.0, min(Window.width - btn_w, cx - btn_w / 2))
        y = max(0.0, min(Window.height - btn_h, cy - btn_h / 2))

        self.size = (btn_w, btn_h)
        self.pos = (x, y)
        self._update_rotation_origin()