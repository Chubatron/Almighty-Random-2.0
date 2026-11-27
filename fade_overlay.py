# fade_overlay.py
"""
Глобальный оверлей затемнения переходов между экранами.

Использование:
    from fade_overlay import ScreenFader
    fader = ScreenFader()           # синглтон, создаётся один раз
    fader.attach(root_layout)       # добавляет FadeOverlay поверх ScreenManager
    fader.fade_in()                 # затемнить
    fader.wait_ready(name)          # ждать notify_ready от экрана (с таймаутом)
    fader.fade_out()                # плавно убрать (вызывается экраном)
"""

from kivy.uix.widget import Widget
from kivy.graphics import Color, Rectangle
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.properties import NumericProperty, BooleanProperty


class FadeOverlay(Widget):
    """Чёрный прямоугольник на весь экран. opacity 0..1."""

    opacity = NumericProperty(0.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (1, 1)
        self.pos_hint = {'x': 0, 'y': 0}
        with self.canvas:
            self._color = Color(0, 0, 0, 1)
            self._rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_rect, size=self._update_rect,
                  opacity=self._update_alpha)

    def _update_rect(self, *args):
        self._rect.pos = self.pos
        self._rect.size = self.size

    def _update_alpha(self, *args):
        self._color.a = self.opacity

    def on_touch_down(self, touch):
        # Пока затемнение видно — глотаем все касания,
        # чтобы нельзя было кликнуть дважды / провалиться в экран.
        if self.opacity > 0.05 and self.collide_point(*touch.pos):
            return True
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if self.opacity > 0.05:
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if self.opacity > 0.05:
            return True
        return super().on_touch_up(touch)


class ScreenFader:
    """Синглтон-менеджер оверлея. Управляет fade_in / fade_out / ready-таймаутом."""

    _instance = None

    # ✅ FADE: увеличены длительности, чтобы затемнение было заметным
    # и покрывало все перерисовки (поворот, layout, AnimatedBackground).
    # Было 0.15 / 0.25 / 2.5.
    FADE_IN_DURATION = 0.3
    FADE_OUT_DURATION = 0.4
    READY_TIMEOUT = 3.0

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self.overlay = None
        self._timeout_event = None
        self._pending_screen = None
        self._fade_anim = None
        self._transitioning = False

    # ==================== ПОДКЛЮЧЕНИЕ ====================

    def attach(self, root_layout):
        """Добавляет FadeOverlay поверх всего в корневом layout."""
        if self.overlay is not None:
            return
        self.overlay = FadeOverlay()
        root_layout.add_widget(self.overlay)

    # ==================== СОСТОЯНИЕ ====================

    @property
    def is_transitioning(self):
        return self._transitioning

    # ==================== FADE IN ====================

    def fade_in(self, target_screen_name):
        """Затемнить экран и запомнить, какой экран ждём."""
        if self.overlay is None:
            return
        self._pending_screen = target_screen_name
        self._transitioning = True

        if self._fade_anim:
            self._fade_anim.cancel(self.overlay)

        self.overlay.opacity = max(self.overlay.opacity, 0.0)
        self._fade_anim = Animation(
            opacity=1.0,
            duration=self.FADE_IN_DURATION,
            t='out_quad',
        )
        self._fade_anim.start(self.overlay)

    # ==================== WAIT READY ====================

    def wait_ready(self):
        """Запускает страховочный таймер: если экран не позвал notify_ready()
        за READY_TIMEOUT — принудительно гасим оверлей."""
        self._cancel_timeout()
        self._timeout_event = Clock.schedule_once(
            lambda dt: self._force_ready("timeout"), self.READY_TIMEOUT
        )

    def _cancel_timeout(self):
        if self._timeout_event is not None:
            try:
                self._timeout_event.cancel()
            except Exception:
                pass
            self._timeout_event = None

    # ==================== FADE OUT ====================

    def notify_ready(self, screen_name=None):
        """Экран готов. Гасим оверлей. Если screen_name передан и не совпадает
        с ожидаемым — игнорируем (защита от запоздавших вызовов старого экрана)."""
        if not self._transitioning:
            return
        if screen_name is not None and self._pending_screen is not None:
            if screen_name != self._pending_screen:
                print(f"⚠️ [ScreenFader] notify_ready от '{screen_name}', "
                      f"ждём '{self._pending_screen}' — игнор")
                return
        self._cancel_timeout()
        self._do_fade_out()

    def _force_ready(self, reason):
        if not self._transitioning:
            return
        print(f"⚠️ [ScreenFader] принудительный fade_out ({reason}). "
              f"Экран '{self._pending_screen}' не прислал notify_ready.")
        self._cancel_timeout()
        self._do_fade_out()

    def _do_fade_out(self):
        if self.overlay is None:
            self._transitioning = False
            self._pending_screen = None
            return

        if self._fade_anim:
            self._fade_anim.cancel(self.overlay)

        self._fade_anim = Animation(
            opacity=0.0,
            duration=self.FADE_OUT_DURATION,
            t='in_quad',
        )
        self._fade_anim.bind(on_complete=self._on_fade_out_done)
        self._fade_anim.start(self.overlay)

    def _on_fade_out_done(self, *args):
        self._transitioning = False
        self._pending_screen = None
        print("✅ [ScreenFader] переход завершён")

    # ==================== СБРОС ====================

    def reset(self):
        """Аварийный сброс (например, при on_stop)."""
        self._cancel_timeout()
        if self._fade_anim and self.overlay:
            try:
                self._fade_anim.cancel(self.overlay)
            except Exception:
                pass
        if self.overlay:
            self.overlay.opacity = 0.0
        self._transitioning = False
        self._pending_screen = None
