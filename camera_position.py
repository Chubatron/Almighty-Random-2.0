from kivy.utils import platform
from kivy.core.window import Window
from kivy.logger import Logger


class CameraPositionDetector:
    """Определяет положение камеры: 'TL' (сверху слева) или 'TC' (сверху по центру)."""

    CODE_TOP_CENTER = 'TC'
    CODE_TOP_LEFT = 'TL'

    def __init__(self):
        self.position = self.CODE_TOP_CENTER

    def detect(self):
        """Возвращает 'TL' или 'TC' на основе DisplayCutout."""
        self.position = self.CODE_TOP_CENTER

        if platform != 'android':
            return self.position

        try:
            from jnius import autoclass

            BuildVersion = autoclass('android.os.Build$VERSION')
            if BuildVersion.SDK_INT < 28:
                return self.position

            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            activity = PythonActivity.mActivity
            if activity is None:
                return self.position

            decor_view = activity.getWindow().getDecorView()
            root_insets = decor_view.getRootWindowInsets()
            if root_insets is None:
                return self.position

            cutout = root_insets.getDisplayCutout()
            if cutout is None:
                return self.position

            win_w = max(1, int(Window.system_size[0] or Window.width or 1))
            win_h = max(1, int(Window.system_size[1] or Window.height or 1))

            rects = cutout.getBoundingRects()
            if rects is not None and rects.size() > 0:
                for i in range(rects.size()):
                    r = rects.get(i)
                    if r.width() > 0 and r.height() > 0:
                        center_x = (int(r.left) + int(r.right)) / 2.0
                        top = int(r.top)
                        # Вырез/отверстие сверху слева
                        if top <= win_h * 0.25 and center_x < win_w * 0.36:
                            self.position = self.CODE_TOP_LEFT
                            Logger.info(f"[CAM] Определена позиция камеры: {self.position}")
                            return self.position

            Logger.info(f"[CAM] Определена позиция камеры: {self.position}")
        except Exception as e:
            Logger.warning(f"[CAM] Ошибка определения позиции камеры: {e}")

        return self.position

    @property
    def is_tl(self):
        return self.position == self.CODE_TOP_LEFT

    @property
    def is_tc(self):
        return self.position == self.CODE_TOP_CENTER


camera_detector = CameraPositionDetector()
