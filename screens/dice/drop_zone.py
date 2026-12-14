"""
Зона для сброса стакана
"""
import math
from kivy.uix.widget import Widget
from kivy.graphics import Color, Ellipse, Line


class DropZone(Widget):
    """Зона для сброса стакана в левой части экрана в виде эллипса"""

    def __init__(self, screen_width, screen_height, debug_mode=False, **kwargs):
        super().__init__(**kwargs)

        self.debug_mode = debug_mode
        self._last_in_zone_state = None

        # Отключаем растягивание
        self.size_hint = (None, None)

        self.zone_width = screen_width * 1.0
        self.zone_height = screen_height * 0.5

        self.zone_x = (screen_width - self.zone_width) / 2
        self.zone_y = screen_height * 0.03

        self.size = (self.zone_width, self.zone_height)
        self.pos = (self.zone_x, self.zone_y)

        # Рисуем зону только если включен режим отладки
        if self.debug_mode:
            self.draw_zone()
        else:
            self.canvas.clear()

    def draw_zone(self):
        """Рисует желтую подсветку зоны сброса"""
        self.canvas.clear()
        with self.canvas:
            # Полупрозрачная заливка
            Color(1, 0.8, 0, 0.35)
            Ellipse(pos=self.pos, size=self.size)
            # Контур
            Color(1, 0.6, 0, 1.0)
            Line(ellipse=(self.pos[0], self.pos[1], self.size[0], self.size[1]), width=4)
            # Внутренний контур
            Color(1, 1, 0, 0.2)
            inner_pos = (self.pos[0] + 10, self.pos[1] + 10)
            inner_size = (self.size[0] - 20, self.size[1] - 20)
            Ellipse(pos=inner_pos, size=inner_size)

    def update_zone_visibility(self):
        """Обновляет видимость зоны (вызывается извне)"""
        if self.debug_mode:
            self.draw_zone()
        else:
            self.canvas.clear()

    def check_point_in_zone(self, point_x, point_y):
        """Проверяет, находится ли точка внутри эллипса"""
        ellipse_center_x = self.pos[0] + self.size[0] / 2
        ellipse_center_y = self.pos[1] + self.size[1] / 2

        nx = (point_x - ellipse_center_x) / (self.size[0] / 2)
        ny = (point_y - ellipse_center_y) / (self.size[1] / 2)

        dist_sq = nx * nx + ny * ny
        in_zone = dist_sq <= 1

        if in_zone != self._last_in_zone_state:
            self._last_in_zone_state = in_zone
            status = "IN ZONE" if in_zone else "OUT OF ZONE"
            print(
                f"[DEBUG][DROP_ZONE] {status} | point=({point_x:.1f}, {point_y:.1f}) | "
                f"center=({ellipse_center_x:.1f}, {ellipse_center_y:.1f}) | "
                f"dist_sq={dist_sq:.3f} (<= 1.0)"
            )

        return in_zone

    def clamp_point_to_zone(self, point_x, point_y):
        """Возвращает ближайшую точку на границе эллипса"""
        ellipse_center_x = self.pos[0] + self.size[0] / 2
        ellipse_center_y = self.pos[1] + self.size[1] / 2

        dx = point_x - ellipse_center_x
        dy = point_y - ellipse_center_y

        nx = dx / (self.size[0] / 2)
        ny = dy / (self.size[1] / 2)

        if (nx * nx + ny * ny) <= 1:
            return (point_x, point_y)

        length = math.sqrt(nx * nx + ny * ny)
        nx /= length
        ny /= length

        clamped_x = ellipse_center_x + nx * (self.size[0] / 2)
        clamped_y = ellipse_center_y + ny * (self.size[1] / 2)

        return (clamped_x, clamped_y)