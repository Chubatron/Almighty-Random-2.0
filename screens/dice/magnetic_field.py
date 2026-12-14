"""
Эффект магнитного поля - отталкивание кубиков от стакана (КРУГЛЫЕ ПОЛЯ)
"""
import math
from kivy.clock import Clock


class MagneticField:
    """Класс для управления эффектом отталкивания кубиков от стакана"""

    def __init__(self, drop_zone, dice_list, glass_start_pos, glass_size, dice_size):
        """
        Инициализация эффекта магнитного поля

        Параметры:
            drop_zone: зона, в которой могут находиться кубики
            dice_list: список кубиков
            glass_start_pos: позиция стакана (x, y)
            glass_size: размер стакана
            dice_size: размер кубика
        """
        self.drop_zone = drop_zone
        self.dice_list = dice_list
        self.glass_start_pos = glass_start_pos
        self.glass_size = glass_size
        self.dice_size = dice_size

        # Параметры эффекта
        self.REPULSION_RADIUS_MULTIPLIER = 0.3  # Множитель радиуса относительно размера стакана
        self.REPULSION_OFFSET_Y_FACTOR = 0.1    # Коэффициент смещения поля по Y вверх (доля от glass_size)

        # Параметры полей кубиков
        # БОЛЬШОЕ поле кубика (для взаимодействия со стаканом)
        self.DICE_BIG_COLLIDER_RADIUS_MULTIPLIER = 0.3
        # МАЛЕНЬКОЕ поле кубика (для взаимодействия между кубиками)
        self.DICE_SMALL_COLLIDER_RADIUS_MULTIPLIER = 0.25

        # Параметры расстояний между кубиками
        self.MIN_DISTANCE_MULTIPLIER = 0.5    # Минимальное расстояние = размер куба * 0.5
        self.MAX_DISTANCE_MULTIPLIER = 0.35   # Максимальное расстояние = размер куба * 0.35
        self.ATTRACTION_FORCE = 100           # Сила притяжения

        # Круглые поля: коэффициенты масштаба по осям равны 1.0
        self.oval_ratio_x = 1.0
        self.oval_ratio_y = 1.0

        self.is_active = False
        self.update_event = None

        # Сохраняем исходные позиции кубиков
        self.original_positions = []

        # Предыдущая позиция стакана для отслеживания движения
        self.prev_glass_pos = glass_start_pos

        # Вычисляем текущий радиус
        self.current_radius = int(self.glass_size * self.REPULSION_RADIUS_MULTIPLIER)

    def _has_small_dice_field(self):
        """Маленькое поле нужно только когда кубиков больше одного."""
        return bool(self.dice_list and len(self.dice_list) > 1)

    def _update_oval_ratio(self):
        """Сохраняет круглую форму полей (соотношение 1:1)."""
        self.oval_ratio_x = 1.0
        self.oval_ratio_y = 1.0

    def get_repulsion_radius_oval(self, base_radius):
        """Возвращает диаметр круглого поля (width, height) на основе базового радиуса."""
        diameter = base_radius * 2
        return (diameter, diameter)

    def get_repulsion_radius(self):
        """Возвращает актуальный радиус отталкивания стакана (привязан к размеру стакана)."""
        return int(self.glass_size * self.REPULSION_RADIUS_MULTIPLIER)

    def get_dice_big_radius(self):
        """Возвращает радиус БОЛЬШОГО поля кубика (для взаимодействия со стаканом)."""
        return int(self.dice_size * self.DICE_BIG_COLLIDER_RADIUS_MULTIPLIER)

    def get_dice_small_radius(self):
        """Возвращает радиус МАЛЕНЬКОГО поля кубика (для взаимодействия между кубиками)."""
        return int(self.dice_size * self.DICE_SMALL_COLLIDER_RADIUS_MULTIPLIER)

    def get_point_a_position(self):
        """Возвращает позицию магнитного поля стакана (точка А со смещением по Y вверх)."""
        point_a_x = self.glass_start_pos[0] + self.glass_size / 2
        offset_y = self.glass_size * self.REPULSION_OFFSET_Y_FACTOR
        point_a_y = self.glass_start_pos[1] + self.glass_size / 6.5 + offset_y
        return (point_a_x, point_a_y)

    def get_dice_center(self, dice_pos):
        """Возвращает центр кубика."""
        return (dice_pos[0] + self.dice_size / 2, dice_pos[1] + self.dice_size / 2)

    def is_colliding_with_glass(self, dice_pos, point_a_pos, glass_radius):
        """
        Проверяет, сталкивается ли БОЛЬШОЕ круглое поле кубика с круглым полем стакана.

        Возвращает: (colliding, overlap, dx, dy, distance)
        """
        dice_center_x, dice_center_y = self.get_dice_center(dice_pos)
        dice_radius = self.get_dice_big_radius()
        combined_radius = float(glass_radius + dice_radius)

        dx = dice_center_x - point_a_pos[0]
        dy = dice_center_y - point_a_pos[1]
        distance = math.sqrt(dx * dx + dy * dy)

        colliding = distance <= combined_radius
        overlap = max(0.0, combined_radius - distance) if colliding else 0.0

        return colliding, overlap, dx, dy, distance

    def is_colliding_between_dice(self, pos1, pos2):
        """
        Проверяет, сталкиваются ли МАЛЕНЬКИЕ круглые поля двух кубиков.

        Возвращает: (colliding, overlap, dx, dy, distance)
        """
        center1_x, center1_y = self.get_dice_center(pos1)
        center2_x, center2_y = self.get_dice_center(pos2)
        dice_radius = self.get_dice_small_radius()
        combined_radius = float(dice_radius * 2)

        dx = center1_x - center2_x
        dy = center1_y - center2_y
        distance = math.sqrt(dx * dx + dy * dy)

        colliding = distance <= combined_radius
        overlap = max(0.0, combined_radius - distance) if colliding else 0.0

        return colliding, overlap, dx, dy, distance

    def calculate_repulsion_from_glass(self, dice_pos, point_a_pos, glass_radius, dice_index=None):
        """
        Вычисляет смещение кубика от стакана (используя БОЛЬШОЕ круглое поле).

        Возвращает: (offset_x, offset_y) - смещение кубика
        """
        colliding, overlap, dx, dy, distance = self.is_colliding_with_glass(dice_pos, point_a_pos, glass_radius)

        if not colliding:
            return (0, 0)

        dice_radius = self.get_dice_big_radius()
        combined_radius = float(glass_radius + dice_radius)

        if distance > 0.01:
            needed_offset = overlap + 3.0
            direction_x = dx / distance
            direction_y = dy / distance
            offset_x = direction_x * needed_offset
            offset_y = direction_y * needed_offset
        else:
            offset_x = combined_radius + 3.0
            offset_y = 0.0

        return (offset_x, offset_y)

    def calculate_repulsion_between_dice(self, pos1, pos2):
        """
        Вычисляет смещение для двух кубиков при столкновении их МАЛЕНЬКИХ круглых полей.

        Возвращает: (offset1_x, offset1_y, offset2_x, offset2_y) - смещение для обоих кубиков
        """
        colliding, overlap, dx, dy, distance = self.is_colliding_between_dice(pos1, pos2)

        if not colliding:
            return (0, 0, 0, 0)

        dice_radius = self.get_dice_small_radius()

        if distance > 0.01:
            needed_offset = overlap + 2.0
            direction_x = dx / distance
            direction_y = dy / distance
            half_offset = needed_offset / 2.0
            offset1_x = direction_x * half_offset
            offset1_y = direction_y * half_offset
            offset2_x = -direction_x * half_offset
            offset2_y = -direction_y * half_offset
        else:
            offset1_x = float(dice_radius + 2)
            offset1_y = 0.0
            offset2_x = float(-dice_radius - 2)
            offset2_y = 0.0

        return (offset1_x, offset1_y, offset2_x, offset2_y)

    def clamp_to_zone(self, pos, dice):
        """Ограничивает позицию кубика пределами drop_zone."""
        if not self.drop_zone:
            return pos

        zone_left = self.drop_zone.pos[0]
        zone_right = self.drop_zone.pos[0] + self.drop_zone.size[0]
        zone_bottom = self.drop_zone.pos[1]
        zone_top = self.drop_zone.pos[1] + self.drop_zone.size[1]

        new_x = max(zone_left, min(zone_right - dice.width, pos[0]))
        new_y = max(zone_bottom, min(zone_top - dice.height, pos[1]))

        return (new_x, new_y)

    def enforce_min_distance_between_dice(self):
        """Обеспечивает минимальное расстояние между кубиками (отталкивание)."""
        if len(self.dice_list) < 2:
            return

        current_dice_size = self.dice_list[0].width
        min_distance = current_dice_size * self.MIN_DISTANCE_MULTIPLIER

        for _ in range(5):
            for i, dice1 in enumerate(self.dice_list):
                for j, dice2 in enumerate(self.dice_list):
                    if i >= j:
                        continue

                    center1_x = dice1.pos[0] + dice1.width / 2
                    center1_y = dice1.pos[1] + dice1.height / 2
                    center2_x = dice2.pos[0] + dice2.width / 2
                    center2_y = dice2.pos[1] + dice2.height / 2

                    dx = center1_x - center2_x
                    dy = center1_y - center2_y
                    distance = math.sqrt(dx * dx + dy * dy)

                    if distance < min_distance and distance > 0:
                        overlap = min_distance - distance
                        force = overlap * 0.5

                        nx = dx / distance
                        ny = dy / distance

                        half_force = force / 2
                        offset1_x = nx * half_force
                        offset1_y = ny * half_force
                        offset2_x = -nx * half_force
                        offset2_y = -ny * half_force

                        new_pos1 = self.clamp_to_zone((dice1.pos[0] + offset1_x, dice1.pos[1] + offset1_y), dice1)
                        new_pos2 = self.clamp_to_zone((dice2.pos[0] + offset2_x, dice2.pos[1] + offset2_y), dice2)

                        dice1.pos = new_pos1
                        dice2.pos = new_pos2

                        if dice1.glow:
                            dice1.glow.update_position(dice1.pos, dice1.dice_size)
                        if dice2.glow:
                            dice2.glow.update_position(dice2.pos, dice2.dice_size)

    def enforce_max_distance_between_dice(self):
        """Обеспечивает максимальное расстояние между кубиками (притягивание)."""
        if len(self.dice_list) < 2:
            return

        current_dice_size = self.dice_list[0].width
        max_distance = current_dice_size * self.MAX_DISTANCE_MULTIPLIER

        center_x = 0
        center_y = 0
        for dice in self.dice_list:
            center_x += dice.pos[0] + dice.width / 2
            center_y += dice.pos[1] + dice.height / 2
        center_x /= len(self.dice_list)
        center_y /= len(self.dice_list)

        for dice in self.dice_list:
            dice_center_x = dice.pos[0] + dice.width / 2
            dice_center_y = dice.pos[1] + dice.height / 2

            dx = center_x - dice_center_x
            dy = center_y - dice_center_y
            distance = math.sqrt(dx * dx + dy * dy)

            if distance > max_distance and distance > 0:
                force = self.ATTRACTION_FORCE * (distance / max_distance)
                force = min(force, 2.0)

                nx = dx / distance
                ny = dy / distance

                offset_x = nx * force
                offset_y = ny * force

                new_pos = self.clamp_to_zone((dice.pos[0] + offset_x, dice.pos[1] + offset_y), dice)

                if new_pos[0] != dice.pos[0] or new_pos[1] != dice.pos[1]:
                    dice.pos = new_pos

                    if dice.glow:
                        dice.glow.update_position(dice.pos, dice.dice_size)

    def update_repulsion(self, dt):
        """Мгновенно обновляет позиции кубиков при каждом движении стакана."""
        if not self.is_active or not self.dice_list or not self.drop_zone:
            return

        glass_radius = self.get_repulsion_radius()
        point_a_pos = self.get_point_a_position()

        for idx, dice in enumerate(self.dice_list):
            offset_x, offset_y = self.calculate_repulsion_from_glass(
                dice.pos, point_a_pos, glass_radius, dice_index=idx
            )
            if offset_x != 0 or offset_y != 0:
                new_pos = self.clamp_to_zone((dice.pos[0] + offset_x, dice.pos[1] + offset_y), dice)
                dice.pos = new_pos
                if dice.glow:
                    dice.glow.update_position(dice.pos, dice.dice_size)

        self.enforce_min_distance_between_dice()
        self.enforce_max_distance_between_dice()

    def start(self):
        """Запускает эффект магнитного поля."""
        if self.is_active:
            return

        self.is_active = True

        self.original_positions = [dice.pos for dice in self.dice_list]
        self.prev_glass_pos = (self.glass_start_pos[0], self.glass_start_pos[1])
        self.current_radius = self.get_repulsion_radius()
        self.update_event = Clock.schedule_interval(self.update_repulsion, 0.05)

    def stop(self):
        """Останавливает эффект магнитного поля и возвращает кубики на место."""
        if not self.is_active:
            return

        self.is_active = False

        if self.update_event:
            self.update_event.cancel()
            self.update_event = None

        for i, dice in enumerate(self.dice_list):
            if i < len(self.original_positions):
                dice.pos = self.original_positions[i]
                if dice.glow:
                    dice.glow.update_position(dice.pos, dice.dice_size)

    def update_glass_position(self, glass_start_pos):
        """Обновляет позицию стакана."""
        self.glass_start_pos = glass_start_pos

    def set_active(self, active):
        """Включает/выключает эффект."""
        if active and not self.is_active:
            self.start()
        elif not active and self.is_active:
            self.stop()

    def is_magnetic_active(self):
        """Возвращает состояние эффекта."""
        return self.is_active