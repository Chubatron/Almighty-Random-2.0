import os
import random

from kivy.uix.image import Image
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.widget import Widget
from kivy.clock import Clock
from kivy.animation import Animation
from kivy.uix.image import Image as KivyImage
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.modalview import ModalView
from kivy.graphics import Color, Line, Rectangle, Rotate, PushMatrix, PopMatrix
from kivy.vector import Vector
from kivy.core.window import Window
from kivy.core.audio import SoundLoader
from kivy.properties import NumericProperty
from kivy.utils import platform
from kivy.logger import Logger
from kivy.app import App
from sound_manager import SoundManager
from screens.base_game_screen import BaseGameScreen
from kivy.metrics import dp
from components.token_widget import TokenWidget
from components.ad_button import AdButton
from lucky_token import LuckyToken


# ==================== ВСПЫШКА НА ЭКРАНЕ ====================

class FlashOverlay(Widget):
    """Полноэкранная жёлто-красная вспышка при выстреле.

    До выстрела полностью прозрачен (в canvas нет инструкций).
    При flash() создаётся Rectangle, который плавно затухает
    и удаляется после завершения анимации.
    """

    flash_alpha = NumericProperty(0.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (1, 1)
        self.pos_hint = {'x': 0, 'y': 0}
        self._color = (1, 0.75, 0.1)
        self._color_instruction = None
        self._rect = None
        self.bind(pos=self._update_rect, size=self._update_rect)
        self.bind(flash_alpha=self._on_alpha_changed)
        print(f"💡 [FlashOverlay] создан (прозрачный): "
              f"pos={self.pos}, size={self.size}")

    def _update_rect(self, *args):
        if self._rect is not None:
            self._rect.pos = self.pos
            self._rect.size = self.size

    def _on_alpha_changed(self, instance, value):
        if self._color_instruction is not None:
            r, g, b = self._color
            self._color_instruction.rgba = (r, g, b, max(0.0, min(1.0, value)))

    def _create_rect(self):
        if self._rect is not None:
            return
        with self.canvas:
            self._color_instruction = Color(
                self._color[0], self._color[1], self._color[2], 0.0
            )
            self._rect = Rectangle(pos=self.pos, size=self.size)

    def _destroy_rect(self):
        try:
            self.canvas.clear()
        except Exception:
            pass
        self._rect = None
        self._color_instruction = None
        self.flash_alpha = 0.0

    def flash(self, color=(1, 0.75, 0.1, 1), duration=0.35):
        print(f"💡 [FlashOverlay.flash] CALLED: color={color}, "
              f"duration={duration}, size={self.size}, pos={self.pos}, "
              f"parent={self.parent}")

        self._color = (color[0], color[1], color[2])
        self._create_rect()

        self.flash_alpha = 1.0
        Animation.cancel_all(self, 'flash_alpha')

        def _on_fade_done(*args):
            print(f"💡 [FlashOverlay.flash] fade complete, alpha={self.flash_alpha}")
            self._destroy_rect()

        anim = Animation(flash_alpha=0.0, duration=duration, t='out_quad')
        anim.bind(on_complete=_on_fade_done)
        anim.start(self)


# ==================== ФОНАРИК УСТРОЙСТВА ====================

class FlashController:
    """Управление вспышкой камеры (фонариком) на Android.

    Выбирает API в зависимости от версии Android:
    - API < 23 (Android 5.x и ниже)  → android.hardware.Camera (старый API)
    - API >= 23 (Android 6.0+)       → CameraManager.setTorchMode() (новый API)

    На других платформах — no-op.
    """

    def __init__(self):
        self.camera = None          # для старого API
        self.camera_manager = None  # для нового API
        self.camera_id = None       # для нового API
        self.available = False
        self._permission_requested = False
        self._use_new_api = False
        # Состояние фонарика: True если горит (установлено пользователем или нами)
        self._is_torch_on = False
        self._torch_callback = None  # держим ссылку, чтобы не собрался GC
        self._check_available()

    def _check_available(self):
        if platform != 'android':
            print(f"🔦 [FLASH] платформа={platform}, фонарик не проверяется")
            return
        try:
            from jnius import autoclass
            from android import api_version
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            PackageManager = autoclass('android.content.pm.PackageManager')
            pm = PythonActivity.mActivity.getPackageManager()
            self.available = pm.hasSystemFeature(
                PackageManager.FEATURE_CAMERA_FLASH
            )
            self._use_new_api = (api_version >= 23)
            print(f"🔦 [FLASH] доступен={self.available}, "
                  f"api_version={api_version}, use_new_api={self._use_new_api}")
        except Exception as e:
            print(f"⚠️ [FLASH] проверка доступности не удалась: {e}")
            self.available = False

    def request_permission(self, callback=None):
        if platform != 'android':
            if callback:
                callback(True)
            return
        if self._permission_requested:
            if callback:
                callback(True)
            return
        self._permission_requested = True
        try:
            # noinspection PyUnresolvedReferences
            from android.permissions import request_permissions, Permission

            def _cb(perms, grants):
                granted = all(grants)
                print(f"🔦 [FLASH] CAMERA permission granted: {granted}")
                if callback:
                    callback(granted)

            request_permissions([Permission.CAMERA], _cb)
        except Exception as e:
            print(f"⚠️ [FLASH] request_permission error: {e}")
            if callback:
                callback(False)

    def _get_camera_manager(self):
        """Ленивая инициализация CameraManager (новый API)."""
        if self.camera_manager is not None:
            return self.camera_manager
        # noinspection PyUnresolvedReferences
        from jnius import autoclass, cast
        Context = autoclass('android.content.Context')
        PythonActivity = autoclass('org.kivy.android.PythonActivity')
        service = PythonActivity.mActivity.getSystemService(
            Context.CAMERA_SERVICE
        )
        self.camera_manager = cast(
            'android.hardware.camera2.CameraManager', service
        )
        return self.camera_manager

    def _find_flash_camera_id(self):
        """Перебирает все ID камер и возвращает ту, у которой есть вспышка.

        Приоритет — задняя камера (LENS_FACING_BACK). Если не удалось
        определить facing, возвращает первую камеру с вспышкой.
        """
        try:
            from jnius import autoclass
            CameraCharacteristics = autoclass(
                'android.hardware.camera2.CameraCharacteristics'
            )
            cm = self._get_camera_manager()
            id_list = cm.getCameraIdList()
            print(f"🔦 [FLASH] список камер: {list(id_list)}")

            flash_ids = []
            back_flash_id = None

            for cam_id in id_list:
                try:
                    chars = cm.getCameraCharacteristics(cam_id)
                    has_flash = chars.get(
                        CameraCharacteristics.FLASH_INFO_AVAILABLE
                    )
                    facing = chars.get(CameraCharacteristics.LENS_FACING)
                    is_back = (facing == 1)
                    print(f"🔦 [FLASH] камера id={cam_id}, "
                          f"flash={has_flash}, facing={facing}, "
                          f"is_back={is_back}")
                    if has_flash:
                        flash_ids.append(cam_id)
                        if is_back and back_flash_id is None:
                            back_flash_id = cam_id
                except Exception as e:
                    print(f"⚠️ [FLASH] характеристики камеры {cam_id} "
                          f"не получены: {e}")

            if back_flash_id is not None:
                print(f"🔦 [FLASH] выбрана задняя камера со вспышкой: "
                      f"id={back_flash_id}")
                return back_flash_id
            if flash_ids:
                print(f"🔦 [FLASH] выбрана первая камера со вспышкой: "
                      f"id={flash_ids[0]}")
                return flash_ids[0]

            print("⚠️ [FLASH] камер со вспышкой не найдено")
        except Exception as e:
            print(f"⚠️ [FLASH] _find_flash_camera_id error: {e}")
        return None

    # ---------- Проверка текущего состояния фонарика ----------

    def _ensure_torch_callback_registered(self):
        """Регистрирует TorchCallback, чтобы отслеживать состояние фонарика.

        Без этого мы не сможем узнать, включён ли фонарик пользователем
        до нашего выстрела. Callback обновляет self._is_torch_on.
        """
        if platform != 'android' or not self.available or not self._use_new_api:
            return
        if self._torch_callback is not None:
            return
        try:
            from jnius import autoclass, PythonJavaClass, java_method

            if self.camera_manager is None:
                self._get_camera_manager()
            if self.camera_id is None:
                self.camera_id = self._find_flash_camera_id()
            if self.camera_id is None:
                return

            outer = self

            class _TorchCallback(PythonJavaClass):
                __javainterfaces__ = [
                    'android.hardware.camera2.CameraManager$TorchCallback'
                ]
                __javacontext__ = 'app'

                @java_method('(Ljava/lang/String;Z)V')
                def onTorchModeChanged(self, camera_id, enabled):
                    try:
                        outer._is_torch_on = bool(enabled)
                        print(f"🔦 [FLASH] onTorchModeChanged: "
                              f"id={camera_id}, enabled={enabled}")
                    except Exception as e:
                        print(f"⚠️ [FLASH] onTorchModeChanged error: {e}")

                @java_method('(Ljava/lang/String;)V')
                def onTorchModeUnavailable(self, camera_id):
                    try:
                        outer._is_torch_on = False
                        print(f"🔦 [FLASH] onTorchModeUnavailable: "
                              f"id={camera_id}")
                    except Exception as e:
                        print(f"⚠️ [FLASH] onTorchModeUnavailable error: {e}")

            self._torch_callback = _TorchCallback()
            self.camera_manager.registerTorchCallback(
                self._torch_callback, None
            )
            print("🔦 [FLASH] TorchCallback зарегистрирован")
        except Exception as e:
            print(f"⚠️ [FLASH] регистрация TorchCallback не удалась: {e}")
            self._torch_callback = None

    def is_on(self):
        """Возвращает True, если фонарик сейчас горит."""
        if platform != 'android' or not self.available:
            return False
        if self._use_new_api:
            self._ensure_torch_callback_registered()
            return bool(self._is_torch_on)
        return bool(self.camera is not None)

    # ---------- Включение / выключение ----------

    def on(self):
        print(f"🔦 [FLASH.on] platform={platform}, available={self.available}, "
              f"use_new_api={self._use_new_api}")
        if platform != 'android' or not self.available:
            return
        if self._use_new_api:
            self._on_new_api()
        else:
            self._on_old_api()

    def off(self):
        print(f"🔦 [FLASH.off] use_new_api={self._use_new_api}")
        if platform != 'android' or not self.available:
            return
        if self._use_new_api:
            self._off_new_api()
        else:
            self._off_old_api()

    # ===== Новый API (Android 6.0+) =====

    def _on_new_api(self):
        try:
            if self.camera_manager is None:
                self._get_camera_manager()

            if self.camera_id is None:
                self.camera_id = self._find_flash_camera_id()

            if self.camera_id is None:
                print("⚠️ [FLASH] _on_new_api: не найден camera_id со вспышкой")
                return

            self.camera_manager.setTorchMode(self.camera_id, True)
            self._is_torch_on = True
            print(f"🔦 [FLASH] ON (CameraManager), id={self.camera_id}")
        except Exception as e:
            print(f"⚠️ [FLASH] _on_new_api error: {e}")

    def _off_new_api(self):
        try:
            if self.camera_manager is None or self.camera_id is None:
                return
            self.camera_manager.setTorchMode(self.camera_id, False)
            self._is_torch_on = False
            print(f"🔦 [FLASH] OFF (CameraManager), id={self.camera_id}")
        except Exception as e:
            print(f"⚠️ [FLASH] _off_new_api error: {e}")

    # ===== Старый API (Android 5.x и ниже) =====

    def _on_old_api(self):
        try:
            from jnius import autoclass
            Camera = autoclass('android.hardware.Camera')
            SurfaceTexture = autoclass('android.graphics.SurfaceTexture')

            if self.camera is None:
                self.camera = Camera.open()

            params = self.camera.getParameters()
            supported = params.getSupportedFlashModes()
            if supported and 'torch' in supported:
                params.setFlashMode('torch')
            elif supported and 'on' in supported:
                params.setFlashMode('on')
            else:
                params.setFlashMode('torch')

            self.camera.setParameters(params)
            try:
                self.camera.setPreviewTexture(SurfaceTexture(0))
            except Exception:
                pass
            self.camera.startPreview()
            self._is_torch_on = True
            print("🔦 [FLASH] ON (old Camera API)")
        except Exception as e:
            print(f"⚠️ [FLASH] _on_old_api error: {e}")
            self._off_old_api()

    def _off_old_api(self):
        if self.camera is None:
            return
        try:
            from jnius import autoclass
            params = self.camera.getParameters()
            params.setFlashMode('off')
            self.camera.setParameters(params)
            self.camera.stopPreview()
            self.camera.release()
            self.camera = None
            self._is_torch_on = False
            print("🔦 [FLASH] OFF (old Camera API)")
        except Exception as e:
            print(f"⚠️ [FLASH] _off_old_api error: {e}")
            self.camera = None
            self._is_torch_on = False

    # ---------- Публичный сценарий для выстрела ----------

    def pulse_for_shot(self, on_duration=0.3, off_duration=0.1):
        """Мигание фонарика при выстреле.

        - Если фонарик уже горит (включён пользователем) — кратко гасим
          его на off_duration секунд и включаем обратно.
        - Если фонарик не горит — включаем на on_duration и гасим.
        """
        if platform != 'android' or not self.available:
            return

        self._ensure_torch_callback_registered()
        was_on = self.is_on()
        print(f"🔦 [FLASH.pulse_for_shot] was_on={was_on}, "
              f"on={on_duration}s, off={off_duration}s")

        if was_on:
            self.off()
            Clock.schedule_once(lambda dt: self.on(), off_duration)
        else:
            self.on()
            Clock.schedule_once(lambda dt: self.off(), on_duration)


# ==================== ОСТАЛЬНЫЕ КЛАССЫ ====================

class BulletSprite(KivyImage):
    def __init__(self, slot_number=0, bullet_size=(100, 100), **kwargs):
        super().__init__(mipmap=True, **kwargs)
        self.slot_number = slot_number
        random_index = random.randint(0, 10)
        self.source = f'assets/images/guns/Bullet_back_{random_index}.png'
        self.size_hint = (None, None)
        self.size = bullet_size
        self.allow_stretch = True
        self.keep_ratio = True
        self.opacity = 0
        self.rotation = random.uniform(0, 360)
        self.is_loaded = False
        self.chamber_sound = None
        self._debug_rect = None
        self.bind(texture=self._smooth_texture)

    def _smooth_texture(self, *args):
        tex = self.texture
        if tex:
            tex.mag_filter = 'linear'
            tex.min_filter = 'linear_mipmap_linear'
            tex.mipmap = True

    def set_loaded(self, loaded):
        self.is_loaded = loaded
        self.opacity = 1 if loaded else 0


class BulletIcon(ButtonBehavior, Image):
    """Иконка «барабан». Размер — от ширины экрана."""

    SIZE_COEFF = 0.09

    def __init__(self, screen_width=None, **kwargs):
        super().__init__(mipmap=True, **kwargs)
        self.source = 'assets/images/guns/Drum_1024x1024.png'
        self.size_hint = (None, None)

        if screen_width is None:
            screen_width = Window.width
        size = screen_width * self.SIZE_COEFF
        self.size = (size, size)

        self.allow_stretch = True
        self.keep_ratio = True
        self._debug_rect = None
        self.bind(texture=self._smooth_texture)

    def _smooth_texture(self, *args):
        tex = self.texture
        if tex:
            tex.mag_filter = 'linear'
            tex.min_filter = 'linear_mipmap_linear'
            tex.mipmap = True


class ArrowIcon(ButtonBehavior, Image):
    """Иконка «стрелка». Размер — от ширины экрана."""

    SIZE_COEFF = 0.09

    def __init__(self, screen_width=None, **kwargs):
        super().__init__(mipmap=True, **kwargs)
        self.source = 'assets/images/guns/Arrow_button.png'
        self.size_hint = (None, None)

        if screen_width is None:
            screen_width = Window.width
        size = screen_width * self.SIZE_COEFF
        self.size = (size, size)

        self.allow_stretch = True
        self.keep_ratio = True
        self.bind(texture=self._smooth_texture)

    def _smooth_texture(self, *args):
        tex = self.texture
        if tex:
            tex.mag_filter = 'linear'
            tex.min_filter = 'linear_mipmap_linear'
            tex.mipmap = True


class BulletSlot(Button):
    def __init__(self, slot_number=0, **kwargs):
        super().__init__(**kwargs)
        self.slot_number = slot_number
        self.has_bullet = False
        self.is_current = False
        self.background_normal = ''
        self.background_color = (0.2, 0.2, 0.2, 0.8)
        self.color = (1, 1, 1, 1)
        self.font_size = '24sp'
        self.bold = True
        self._debug_rect = None
        self.update_appearance()

    def update_appearance(self):
        if self.has_bullet:
            self.text = "💀"
            self.background_color = (0.8, 0.1, 0.1, 0.9)
        else:
            self.text = "○"
            self.background_color = (0.3, 0.3, 0.3, 0.6)

    def update_current_indicator(self):
        self.canvas.after.clear()
        if self.is_current:
            with self.canvas.after:
                Color(1, 1, 0, 0.8)
                Line(width=3, rectangle=(self.x + 2, self.y + 2,
                                          self.width - 4, self.height - 4))

    def set_current(self, is_current):
        self.is_current = is_current
        self.update_current_indicator()

    def toggle_bullet(self):
        self.has_bullet = not self.has_bullet
        self.update_appearance()

    def on_pos(self, *args):
        Clock.schedule_once(lambda dt: self.update_current_indicator(), 0.01)
        if hasattr(self, '_debug_rect') and self._debug_rect:
            self._debug_rect.pos = self.pos

    def on_size(self, *args):
        Clock.schedule_once(lambda dt: self.update_current_indicator(), 0.01)
        if hasattr(self, '_debug_rect') and self._debug_rect:
            self._debug_rect.size = self.size


# ==================== МОДАЛКА: БАРАБАН ====================

class ChamberModal(ModalView):
    reject_sound_path = 'assets/sounds/reject.ogg'

    CLOSE_BTN_WIDTH_COEFF = 0.5
    CLOSE_BTN_Y_BASE = 0.05
    TABLET_MIN_SHORT_SIDE_DP = 600.0

    def __init__(self, main_screen, **kwargs):
        super().__init__(**kwargs)
        self.main_screen = main_screen
        self.background_color = (0, 0, 0, 0)
        self.auto_dismiss = True
        self.size_hint = (1.0, 1.0)
        self.pos_hint = {'center_x': 0.5, 'center_y': 0.5}

        self.layout = FloatLayout()
        self.add_widget(self.layout)

        self.bullet_sprites = []
        self.slot_buttons = []
        self.drum_img = None
        self._debug_drum_rect = None
        self.token_widget = None
        self.ad_button = None
        self._ad_pulse_anim = None
        self._ad_base_size = None
        self._pending_ad_reward_amount = 0
        self._pending_ad_reward_earned = False
        self.reject_sound = None
        self._load_reject_sound()
        self.bind(size=self._on_modal_resize, pos=self._on_modal_resize)
        Clock.schedule_once(self.create_chamber_ui, 0.1)

    def _load_reject_sound(self):
        if os.path.exists(self.reject_sound_path):
            self.reject_sound = SoundLoader.load(self.reject_sound_path)
            if self.reject_sound:
                self.reject_sound.volume = 0.8

    def _play_reject_sound(self):
        sm = SoundManager()
        if sm.is_muted():
            return
        if self.reject_sound:
            try:
                if self.reject_sound.state == 'play':
                    self.reject_sound.stop()
                self.reject_sound.play()
            except Exception:
                pass

    def _sync_ad_button_state(self):
        if not self.ad_button:
            return
        app = App.get_running_app()
        if app and hasattr(app, 'sync_ad_button'):
            app.sync_ad_button(self.main_screen)
        self.ad_button.disabled = False
        self.ad_button.opacity = 1.0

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
        """Пульсирует кнопку рекламы в модалке барабана (2 раза до 1.3x)."""
        if not self.ad_button or not self.ad_button.parent:
            return
        self._sync_ad_button_state()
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

    def _clear_pending_ad_reward(self):
        self._pending_ad_reward_amount = 0
        self._pending_ad_reward_earned = False

    def on_ad_button_click(self, instance):
        """Запускает rewarded-рекламу из модалки барабана и начисляет 10 жетонов."""
        app = App.get_running_app()
        if app is None or not hasattr(app, 'show_rewarded_ad'):
            Logger.warning("[CHAMBER] show_rewarded_ad недоступен")
            return

        self._clear_pending_ad_reward()
        if hasattr(self.main_screen, '_cancel_pending_reward_animation'):
            self.main_screen._cancel_pending_reward_animation()

        def _on_reward(reward_type=None, reward_amount=10, **kwargs):
            raw_amount = kwargs.get('reward_amount', kwargs.get('amount', reward_amount))
            try:
                amount = int(raw_amount)
            except Exception:
                amount = 10
            if amount <= 0:
                amount = 10
            self._pending_ad_reward_amount = amount
            self._pending_ad_reward_earned = True

        def _on_not_ready(*args, **kwargs):
            self._clear_pending_ad_reward()
            if hasattr(self.main_screen, '_cancel_pending_reward_animation'):
                self.main_screen._cancel_pending_reward_animation()
            Clock.schedule_once(lambda dt: self._sync_ad_button_state(), 0.05)

        def _on_closed(earned=False, *args, **kwargs):
            was_earned = bool(earned) or self._pending_ad_reward_earned
            amount = self._pending_ad_reward_amount if self._pending_ad_reward_amount > 0 else 10
            self._clear_pending_ad_reward()

            if was_earned:
                try:
                    self.main_screen.tokens.add(amount, reason="rewarded_ad")
                    Logger.info(
                        f"[CHAMBER] Начислено {amount} жетонов за рекламу, "
                        f"баланс={self.main_screen.tokens.get_balance()}"
                    )
                except Exception as e:
                    Logger.warning(f"[CHAMBER] Ошибка начисления жетонов за рекламу: {e}")
                if hasattr(self.main_screen, '_schedule_reward_animation_after_ad_close'):
                    self.main_screen._schedule_reward_animation_after_ad_close(amount)

            Clock.schedule_once(lambda dt: self._sync_ad_button_state(), 0.05)

        started = app.show_rewarded_ad(
            screen_name=getattr(self.main_screen, 'name', 'rus_roulette'),
            on_reward=_on_reward,
            on_not_ready=_on_not_ready,
            on_closed=_on_closed,
            screen_orientation=getattr(instance, 'screen_orientation', 'landscape'),
            ad_rotation=getattr(instance, 'ad_rotation', 0.0),
        )

        if not started and platform != 'android':
            _on_reward("lucky_token", 10)
            _on_closed(True)

    def _on_modal_resize(self, *args):
        if self.token_widget and self.ad_button:
            self._stop_ad_pulse()
            self.ad_button.sync_to_token_widget(self.token_widget)

    def _create_token_widget(self):
        if not (self.token_widget and self.token_widget.parent):
            self.token_widget = TokenWidget()
            self.token_widget.set_value(self.main_screen.tokens.get_balance())
            self.token_widget.set_state(self.main_screen.tokens.get_balance() > 0)
            self.layout.add_widget(self.token_widget)
            self.main_screen.tokens.bind(on_balance_changed=self._on_balance_changed)

        if not (self.ad_button and self.ad_button.parent):
            self.ad_button = AdButton(on_ad_click=self.on_ad_button_click)
            self.ad_button.attach_to_token_widget(self.token_widget)
            self.layout.add_widget(self.ad_button)
        elif self.token_widget:
            self._stop_ad_pulse()
            self.ad_button.sync_to_token_widget(self.token_widget)

        self._sync_ad_button_state()
        Clock.schedule_once(lambda dt: self._on_modal_resize(), 0.05)

    def _on_balance_changed(self, instance, new_balance):
        if self.token_widget:
            self.token_widget.set_value(int(new_balance))
            self.token_widget.set_state(int(new_balance) > 0)

    def _remove_token_widget(self):
        self._stop_ad_pulse()
        try:
            self.main_screen.tokens.unbind(on_balance_changed=self._on_balance_changed)
        except Exception:
            pass
        if self.ad_button and self.ad_button.parent:
            self.layout.remove_widget(self.ad_button)
        self.ad_button = None
        if self.token_widget and self.token_widget.parent:
            self.layout.remove_widget(self.token_widget)
        self.token_widget = None

    def _flash_token_widget(self):
        if not self.token_widget:
            return
        label = self.token_widget.value_label
        if not label:
            return
        self._play_reject_sound()
        self._pulse_ad_button()
        yellow = (1, 0.9, 0.2, 1)
        red = (1, 0, 0, 1)
        original_font_size = label.font_size
        label.font_size = original_font_size * 1.15
        schedule = [(0.00, red), (0.25, yellow), (0.50, red),
                    (0.75, yellow), (1.00, red), (1.25, yellow)]

        def make_apply(color, is_last=False):
            def _apply(dt):
                if not (self.token_widget and self.token_widget.value_label):
                    return
                self.token_widget.value_label.color = color
                if is_last:
                    self.token_widget._update_layout()
            return _apply

        for delay, color in schedule:
            is_last = (delay == schedule[-1][0])
            Clock.schedule_once(make_apply(color, is_last), delay)

    def _is_tablet(self):
        short_side_px = min(Window.width, Window.height)
        short_side_dp = short_side_px / dp(1.0)
        return short_side_dp >= self.TABLET_MIN_SHORT_SIDE_DP

    def _get_close_button_y(self):
        if self._is_tablet():
            return self.CLOSE_BTN_Y_BASE / 2.0
        return self.CLOSE_BTN_Y_BASE

    def _get_close_button_size_coeff(self):
        if self._is_tablet():
            return self.CLOSE_BTN_WIDTH_COEFF / 2.0
        return self.CLOSE_BTN_WIDTH_COEFF

    def create_chamber_ui(self, dt=None):
        if hasattr(self.main_screen, 'get_screen_width'):
            screen_width = self.main_screen.get_screen_width()
        else:
            screen_width = Window.width
        drum_size = screen_width * 0.8

        try:
            self.drum_img = KivyImage(
                source='assets/images/guns/Drum_1024x1024.png',
                size_hint=(None, None),
                size=(drum_size, drum_size),
                pos_hint={'center_x': 0.5, 'center_y': 0.5},
                allow_stretch=True,
                keep_ratio=True,
                mipmap=True,
            )
            self.layout.add_widget(self.drum_img)
        except:
            pass

        bullet_size_percent = 0.325
        bullet_size = int(drum_size * bullet_size_percent)
        charge_zone_size = int(bullet_size * 1.1)
        drum_x = self.layout.width / 2
        drum_y = self.layout.height / 2

        slot_offsets = [
            (-0.0, 0.32), (0.277, 0.165), (0.291, -0.151),
            (0.018, -0.315), (-0.265, -0.152), (-0.275, 0.175),
        ]

        slot_positions = []
        for i, (offset_x, offset_y) in enumerate(slot_offsets):
            x = drum_x + (drum_size * offset_x)
            y = drum_y + (drum_size * offset_y)
            slot_positions.append((x, y))

        for i, (x, y) in enumerate(slot_positions):
            bullet = BulletSprite(
                slot_number=i,
                bullet_size=(bullet_size, bullet_size),
                pos=(x - bullet_size // 2, y - bullet_size // 2)
            )
            bullet.set_loaded(self.main_screen.drum[i])
            self.bullet_sprites.append(bullet)
            self.layout.add_widget(bullet)

            charge_zone = Button(
                size_hint=(None, None),
                size=(charge_zone_size, charge_zone_size),
                pos=(x - charge_zone_size // 2, y - charge_zone_size // 2),
                background_normal='',
                background_color=(0, 0, 0, 0),
                opacity=0
            )
            charge_zone.bind(on_release=lambda instance, idx=i: self.toggle_slot(idx))
            self.slot_buttons.append(charge_zone)
            self.layout.add_widget(charge_zone)

        self.create_close_image()
        self._create_token_widget()

        Clock.schedule_once(self._play_chamber_sound_on_open, 0)

    def _play_chamber_sound_on_open(self, dt=None):
        """Играет chamber_out.ogg после отрисовки барабана."""
        if hasattr(self.main_screen, 'play_chamber_sound'):
            self.main_screen.play_chamber_sound()

    def create_close_image(self):
        close_image_path = 'assets/images/guns/load_button.png'

        if hasattr(self.main_screen, 'get_screen_width'):
            screen_width = self.main_screen.get_screen_width()
        else:
            screen_width = Window.width
        close_size = screen_width * self._get_close_button_size_coeff()
        close_y = self._get_close_button_y()

        if os.path.exists(close_image_path):
            class ImageButton(ButtonBehavior, KivyImage):
                pass
            close_btn = ImageButton(
                source=close_image_path,
                size_hint=(None, None),
                size=(close_size, close_size),
                pos_hint={'center_x': 0.5, 'y': close_y},
                allow_stretch=True,
                keep_ratio=True
            )
        else:
            close_btn = Button(
                text='ЗАКРЫТЬ',
                font_size='20sp',
                bold=True,
                size_hint=(None, None),
                size=(close_size, close_size),
                pos_hint={'center_x': 0.5, 'y': close_y},
                background_color=(0.3, 0.3, 0.3, 0.8),
                background_normal='',
                color=(1, 1, 1, 1)
            )
        close_btn.bind(on_release=self.close_modal_with_sound)
        self.layout.add_widget(close_btn)

    def toggle_slot(self, slot_index):
        bullet = self.bullet_sprites[slot_index]
        was_loaded = bullet.is_loaded
        new_state = not was_loaded
        tokens = self.main_screen.tokens

        if new_state and not was_loaded:
            if tokens.get_balance() <= 0:
                print(f"🔍 [CHAMBER] Слот {slot_index}: зарядка отклонена (нет жетонов)")
                self._flash_token_widget()
                return
            tokens.spend(1, reason="load_bullet")
            print(f"🔍 [CHAMBER] Слот {slot_index}: ЗАРЯЖЕН")
        elif was_loaded and not new_state:
            tokens.add(1, reason="unload_bullet")
            print(f"🔍 [CHAMBER] Слот {slot_index}: РАЗРЯЖЕН")

        bullet.set_loaded(new_state)
        self.main_screen.drum[slot_index] = new_state
        print(f"🔍 [CHAMBER] Барабан: {self.main_screen.drum}")

        if hasattr(self.main_screen, 'vibrate_short'):
            self.main_screen.vibrate_short()
        if hasattr(self.main_screen, 'play_bullet_load_sound'):
            self.main_screen.play_bullet_load_sound()

    def close_modal(self, instance):
        self.main_screen.total_bullets = sum(1 for b in self.main_screen.drum if b)
        self.main_screen.update_bullet_counter()
        self.main_screen.current_slot = 0
        self.main_screen.update_current_slot()
        print(f"🔍 [CHAMBER] Закрытие. Барабан: {self.main_screen.drum}, "
              f"заряжено: {self.main_screen.total_bullets}, current_slot=0")
        self.dismiss()

    def close_modal_with_sound(self, instance):
        if hasattr(self.main_screen, 'play_chamber_sound'):
            self.main_screen.play_chamber_sound()
        self.close_modal(instance)

    def dismiss(self, *args, **kwargs):
        self._clear_pending_ad_reward()
        self._remove_token_widget()
        super().dismiss(*args, **kwargs)


# ==================== МОДАЛКА: СТРЕЛКА ====================

class RotatingArrow(KivyImage):
    angle = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(mipmap=True, **kwargs)
        self.allow_stretch = True
        self.keep_ratio = True
        self._rotate = None
        self._setup_graphics()
        self.bind(
            pos=self._update_rotate_origin,
            size=self._update_rotate_origin,
            center=self._update_rotate_origin,
            angle=self._update_rotate_angle,
        )

    def _setup_graphics(self):
        with self.canvas.before:
            PushMatrix()
            self._rotate = Rotate(angle=self.angle, origin=(0, 0))
        with self.canvas.after:
            PopMatrix()
        Clock.schedule_once(lambda dt: self._update_rotate_origin(), 0)

    def _update_rotate_angle(self, instance, value):
        if self._rotate:
            self._rotate.angle = value

    def _update_rotate_origin(self, *args):
        if not self._rotate:
            return
        if self.width <= 0 or self.height <= 0:
            return
        self._rotate.origin = (self.center_x, self.center_y)


class ArrowModal(ModalView):
    ARROW_IMAGE_PATH = 'assets/images/guns/Arrow.png'
    CLOSE_IMAGE_PATH = 'assets/images/guns/load_button.png'

    CLOSE_BTN_WIDTH_COEFF = 0.5
    CLOSE_BTN_Y_BASE = 0.05
    TABLET_MIN_SHORT_SIDE_DP = 600.0

    def __init__(self, main_screen, **kwargs):
        super().__init__(**kwargs)
        self.main_screen = main_screen
        self.background_color = (0, 0, 0, 0)
        self.auto_dismiss = True
        self.size_hint = (1.0, 1.0)
        self.pos_hint = {'center_x': 0.5, 'center_y': 0.5}
        self.layout = FloatLayout()
        self.add_widget(self.layout)
        self.arrow = None
        self._spin_animation = None
        self.is_spinning = False
        Clock.schedule_once(self.create_arrow_ui, 0.1)

    def _is_tablet(self):
        short_side_px = min(Window.width, Window.height)
        short_side_dp = short_side_px / dp(1.0)
        return short_side_dp >= self.TABLET_MIN_SHORT_SIDE_DP

    def _get_close_button_y(self):
        if self._is_tablet():
            return self.CLOSE_BTN_Y_BASE / 2.0
        return self.CLOSE_BTN_Y_BASE

    def _get_close_button_size_coeff(self):
        if self._is_tablet():
            return self.CLOSE_BTN_WIDTH_COEFF / 2.0
        return self.CLOSE_BTN_WIDTH_COEFF

    def create_arrow_ui(self, dt=None):
        if hasattr(self.main_screen, 'get_screen_width'):
            screen_width = self.main_screen.get_screen_width()
        else:
            screen_width = Window.width
        arrow_size = screen_width * 1.0
        self.arrow = RotatingArrow(
            source=self.ARROW_IMAGE_PATH,
            size_hint=(None, None),
            size=(arrow_size, arrow_size),
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
        )
        self.arrow.bind(on_touch_down=self.on_arrow_touch_down)
        self.layout.add_widget(self.arrow)
        self.create_close_button()

        Clock.schedule_once(self._play_chamber_sound_on_open, 0)

    def _play_chamber_sound_on_open(self, dt=None):
        """Играет chamber_out.ogg после отрисовки стрелки."""
        if hasattr(self.main_screen, 'play_chamber_sound'):
            self.main_screen.play_chamber_sound()

    def create_close_button(self):
        if hasattr(self.main_screen, 'get_screen_width'):
            screen_width = self.main_screen.get_screen_width()
        else:
            screen_width = Window.width
        close_size = screen_width * self._get_close_button_size_coeff()
        close_y = self._get_close_button_y()

        if os.path.exists(self.CLOSE_IMAGE_PATH):
            class ImageButton(ButtonBehavior, KivyImage):
                pass
            close_btn = ImageButton(
                source=self.CLOSE_IMAGE_PATH,
                size_hint=(None, None),
                size=(close_size, close_size),
                pos_hint={'center_x': 0.5, 'y': close_y},
                allow_stretch=True,
                keep_ratio=True,
            )
        else:
            close_btn = Button(
                text='ЗАКРЫТЬ',
                font_size='20sp',
                bold=True,
                size_hint=(None, None),
                size=(close_size, close_size),
                pos_hint={'center_x': 0.5, 'y': close_y},
                background_color=(0.3, 0.3, 0.3, 0.8),
                background_normal='',
                color=(1, 1, 1, 1),
            )
        close_btn.bind(on_release=self.close_modal_with_sound)
        self.layout.add_widget(close_btn)

    def on_arrow_touch_down(self, instance, touch):
        if not self.arrow.collide_point(*touch.pos):
            return False
        self.spin_arrow()
        return True

    def spin_arrow(self):
        if not self.arrow:
            return
        if self._spin_animation:
            self._spin_animation.stop(self.arrow)
        if hasattr(self.main_screen, 'vibrate_short'):
            self.main_screen.vibrate_short()
        self.arrow._update_rotate_origin()
        current_angle = self.arrow.angle % 360
        self.arrow.angle = current_angle
        full_rotations = random.randint(3, 6)
        additional_angle = random.randint(0, 360)
        target_angle = current_angle + 360 * full_rotations + additional_angle
        self._spin_animation = Animation(angle=target_angle, duration=4.0, t='out_quad')

        def _on_spin_complete(*args):
            if hasattr(self.main_screen, 'vibrate_long'):
                self.main_screen.vibrate_long()
                print("📳 [ARROW] vibrate_long в конце вращения стрелки")
            self._spin_animation = None

        self._spin_animation.bind(on_complete=_on_spin_complete)
        self._spin_animation.start(self.arrow)

    def close_modal_with_sound(self, instance):
        if hasattr(self.main_screen, 'play_chamber_sound'):
            self.main_screen.play_chamber_sound()
        self.dismiss()

    def dismiss(self, *args, **kwargs):
        if self._spin_animation and self.arrow:
            self._spin_animation.stop(self.arrow)
            self._spin_animation = None
        super().dismiss(*args, **kwargs)


# ==================== ЭКРАН ====================

class RusRouletteScreen(BaseGameScreen):
    """Реалистичная русская рулетка с жестовым управлением"""

    background_image = 'assets/backgrounds/rus_roulette_bg_1024x1024.jpg'
    GUN_WIDTH_COEFF = 1.1

    GUN_SHADOW_OFFSET_X_COEF = 0.05
    GUN_SHADOW_OFFSET_Y_COEF = 0.05
    GUN_SHADOW_ALPHA = 0.4
    GUN_SHADOW_SCALE = 0.92

    CHAMBER_HIGHLIGHT_WIDTH_COEFF = 0.2
    CHAMBER_HIGHLIGHT_HEIGHT_COEFF = 0.15
    CHAMBER_HIGHLIGHT_POS_X_COEFF = 0.65
    CHAMBER_HIGHLIGHT_POS_Y_COEFF = 0.55

    reject_sound_path = 'assets/sounds/reject.ogg'
    AD_REWARD_AMOUNT = 10
    AD_REWARD_ANIM_DELAY = 0.5

    FLASH_COLOR = (1, 0.75, 0.1, 1)
    FLASH_DURATION = 0.35
    FLASHLIGHT_DURATION = 0.3
    FLASHLIGHT_OFF_DURATION = 0.1  # короткое гашение, если фонарик уже горит

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.name = 'rus_roulette'

        self.gun_image = None
        self.drum = [False] * 6
        self.current_slot = 0
        self.bullet_slots = []
        self.gun_shadow = None

        self.result_label = None
        self.shot_counter = None
        self.shots_fired = 0
        self.total_bullets = 0
        self.gun_rotation = 0
        self.bullet_icon = None
        self.arrow_icon = None
        self.touch_start_pos = None
        self.touch_start_time = None
        self.is_dragging = False
        self.drag_start_pos = None
        self.chamber_modal = None
        self.arrow_modal = None
        self.chamber_highlight = None
        self.sound_manager = SoundManager()
        self._tap_timer = None

        self.is_processing_shot = False

        self.chamber_sound = None
        self.gun_shot_sound = None
        self.misfire_sound = None
        self.bullet_load_sound = None
        self.revolve_sound = None

        self.tokens = LuckyToken()
        self.token_widget = None
        self.ad_button = None
        self._ad_pulse_anim = None
        self._ad_base_size = None
        self._pending_ad_reward_amount = 0
        self._pending_ad_reward_earned = False
        self._pending_reward_anim_ev = None

        self.reject_sound = None
        self._load_reject_sound()

        self.flash_overlay = None
        self.flash_controller = FlashController()

        self.bind(size=self._update_positions)

    def get_screen_width(self):
        return super().get_screen_width()

    def get_screen_height(self):
        return super().get_screen_height()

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

    # ==================== НАГРАДА: ЯКОРЯ И ОТЛОЖЕННАЯ АНИМАЦИЯ ====================

    def _get_real_layout_size(self):
        if self.layout and self.layout.width > 1 and self.layout.height > 1:
            return self.layout.width, self.layout.height
        return Window.width, Window.height

    def get_reward_start_hint(self):
        return {'center_x': 0.5, 'center_y': 0.5}

    def get_reward_target_hint(self):
        layout_w, layout_h = self._get_real_layout_size()
        if self.token_widget and self.token_widget.parent and layout_w > 0 and layout_h > 0:
            return {
                'center_x': self.token_widget.center_x / layout_w,
                'center_y': self.token_widget.center_y / layout_h,
            }
        return {'center_x': 0.5, 'center_y': 0.92}

    def on_reward_arrived(self):
        if not self.token_widget:
            return
        try:
            base = tuple(self.token_widget.size)
            if base[0] <= 1 or base[1] <= 1:
                return
            Animation.cancel_all(self.token_widget, 'size')
            big = (base[0] * 1.15, base[1] * 1.15)
            anim = (
                Animation(size=big, duration=0.12, t='out_quad') +
                Animation(size=base, duration=0.18, t='in_quad')
            )
            anim.start(self.token_widget)
        except Exception:
            pass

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

    # ==================== ЗВУКИ ====================

    def play_revolve_sound(self):
        if self.sound_manager.is_muted():
            return
        try:
            if not self.revolve_sound:
                self.revolve_sound = SoundLoader.load('assets/sounds/Roulette/revolve.ogg')
            if self.revolve_sound:
                if self.revolve_sound.state == 'play':
                    self.revolve_sound.stop()
                self.revolve_sound.play()
        except:
            pass

    def play_bullet_load_sound(self):
        if self.sound_manager.is_muted():
            return
        try:
            if not self.bullet_load_sound:
                self.bullet_load_sound = SoundLoader.load('assets/sounds/Roulette/bullet_load.ogg')
            if self.bullet_load_sound:
                if self.bullet_load_sound.state == 'play':
                    self.bullet_load_sound.stop()
                self.bullet_load_sound.play()
        except:
            pass

    def play_chamber_sound(self):
        if self.sound_manager.is_muted():
            return
        try:
            if not self.chamber_sound:
                self.chamber_sound = SoundLoader.load('assets/sounds/Roulette/chamber_out.ogg')
            if self.chamber_sound:
                if self.chamber_sound.state == 'play':
                    self.chamber_sound.stop()
                self.chamber_sound.play()
        except:
            pass

    def play_gun_shot_sound(self):
        if self.sound_manager.is_muted():
            return
        try:
            if not self.gun_shot_sound:
                self.gun_shot_sound = SoundLoader.load('assets/sounds/Roulette/gun_shot.ogg')
            if self.gun_shot_sound:
                if self.gun_shot_sound.state == 'play':
                    self.gun_shot_sound.stop()
                self.gun_shot_sound.play()
        except:
            pass

    def play_misfire_sound(self):
        if self.sound_manager.is_muted():
            return
        try:
            if not self.misfire_sound:
                self.misfire_sound = SoundLoader.load('assets/sounds/Roulette/misfire.ogg')
            if self.misfire_sound:
                if self.misfire_sound.state == 'play':
                    self.misfire_sound.stop()
                self.misfire_sound.play()
        except:
            pass

    # ==================== ВСПЫШКА ====================

    def _create_flash_overlay(self):
        if self.flash_overlay is not None:
            if self.flash_overlay.parent is None and self.layout is not None:
                self.layout.add_widget(self.flash_overlay)
            return
        self.flash_overlay = FlashOverlay()
        self.layout.add_widget(self.flash_overlay)
        try:
            idx = self.layout.children.index(self.flash_overlay)
            print(f"💡 [_create_flash_overlay] создан: idx={idx} "
                  f"(0=верх, {len(self.layout.children)-1}=низ)")
        except ValueError:
            print(f"⚠️ [_create_flash_overlay] НЕ в layout.children!")

    def _raise_flash_overlay(self):
        if self.flash_overlay is None or self.layout is None:
            return
        try:
            if self.flash_overlay.parent is not None:
                self.layout.remove_widget(self.flash_overlay)
            self.layout.add_widget(self.flash_overlay)
            idx = self.layout.children.index(self.flash_overlay)
            print(f"💡 [_raise_flash_overlay] overlay на idx={idx} "
                  f"(0=верх, {len(self.layout.children)-1}=низ)")
        except Exception as e:
            print(f"⚠️ [_raise_flash_overlay] error: {e}")

    def _send_background_to_bottom(self):
        if not self.layout:
            return
        candidates = []
        if hasattr(self, 'bg_image') and self.bg_image is not None:
            candidates.append(self.bg_image)
        if hasattr(self, 'adaptive_bg') and self.adaptive_bg is not None:
            candidates.append(self.adaptive_bg)
        for bg in candidates:
            try:
                if bg.parent is not None:
                    self.layout.remove_widget(bg)
                self.layout.add_widget(bg, index=len(self.layout.children))
                idx = self.layout.children.index(bg)
                print(f"💡 [_send_background_to_bottom] "
                      f"{type(bg).__name__} idx={idx}")
            except Exception as e:
                print(f"⚠️ [_send_background_to_bottom] error: {e}")

    def trigger_flash(self):
        print(f"💡 [trigger_flash] CALLED: platform={platform}, "
              f"flash_overlay={self.flash_overlay}")

        if self.flash_overlay is None:
            self._create_flash_overlay()
        elif self.flash_overlay.parent is None:
            self.layout.add_widget(self.flash_overlay)

        if self.flash_overlay is not None:
            self._raise_flash_overlay()
            self.flash_overlay.flash(color=self.FLASH_COLOR,
                                     duration=self.FLASH_DURATION)

        if platform == 'android' and self.flash_controller.available:
            self.flash_controller.pulse_for_shot(
                on_duration=self.FLASHLIGHT_DURATION,
                off_duration=self.FLASHLIGHT_OFF_DURATION,
            )

    # ==================== ЖИЗНЕННЫЙ ЦИКЛ ====================

    def on_enter(self):
        print(f"🎬 [RusRouletteScreen] Вход на экран")
        if not self.sound_manager.is_muted():
            self.sound_manager.fade_to(0.05, duration=1.0)

        super().on_enter()

        if platform == 'android':
            self.flash_controller.request_permission()
            self.flash_controller._ensure_torch_callback_registered()

        self.start_game()

        Clock.schedule_once(lambda dt: self._send_background_to_bottom(), 0.05)
        Clock.schedule_once(lambda dt: self._raise_flash_overlay(), 0.1)

        # ✅ RELAYOUT: первый расчёт после входа.
        self._layout_ready = True
        w, h = Window.size
        self.relayout(w, h)

        self.notify_ready(delay=0.3)

    # ==================== ✅ RELAYOUT ====================

    def relayout(self, w, h):
        """Пересчёт позиций RusRoulette под актуальный Window.size.

        НЕ создаёт виджеты — только двигает/масштабирует существующие.
        Вызывается базой при: on_enter, стабильном resize, on_wake.
        """
        self._update_positions(self, None)

        if getattr(self, 'back_button', None):
            self._update_button_position()

        if self.token_widget:
            self.token_widget.canvas.ask_update()
            if self.ad_button:
                self._stop_ad_pulse()
                self.ad_button.sync_to_token_widget(self.token_widget)
                self.ad_button.canvas.ask_update()

    # ====================================================

    def _remove_game_widgets(self):
        widgets = [
            self.gun_image, self.gun_shadow, self.bullet_icon,
            self.arrow_icon, self.token_widget, self.ad_button,
            self.flash_overlay, self.result_label, self.chamber_highlight,
        ]
        for w in widgets:
            if w is not None and w.parent is not None:
                try:
                    w.parent.remove_widget(w)
                except Exception:
                    pass

        for slot in self.bullet_slots:
            if slot is not None and slot.parent is not None:
                try:
                    slot.parent.remove_widget(slot)
                except Exception:
                    pass

        self.gun_image = None
        self.gun_shadow = None
        self.bullet_icon = None
        self.arrow_icon = None
        self.token_widget = None
        self.ad_button = None
        self.flash_overlay = None
        self.result_label = None
        self.chamber_highlight = None
        self.bullet_slots = []

    def start_game(self):
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()
        self.drum = [False] * 6
        self.current_slot = 0
        self.shots_fired = 0
        self.total_bullets = 0
        self.gun_rotation = 0
        self.is_processing_shot = False

        self._remove_game_widgets()

        self.create_game_screen()

    def create_game_screen(self, dt=None):
        self.create_gun()
        self.create_bullet_chamber()
        self.create_info_labels()
        self.create_bullet_icon()
        self.create_arrow_icon()
        self.initialize_empty_chamber()
        self.update_bullet_counter()
        self.update_current_slot()

        self._create_token_widget()
        self._create_flash_overlay()

        Clock.schedule_once(lambda dt: self.create_chamber_highlight(), 0.2)
        Clock.schedule_once(lambda dt: self._raise_flash_overlay(), 0.5)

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

    def _sync_ad_button_state(self):
        btn = self.ad_button
        if not btn:
            return
        app = App.get_running_app()
        if app and hasattr(app, 'sync_ad_button'):
            app.sync_ad_button(self)
        else:
            btn.disabled = False
            btn.opacity = 1.0

    def _create_token_widget(self):
        if not (self.token_widget and self.token_widget.parent):
            self.token_widget = TokenWidget()
            self.token_widget.set_value(self.tokens.get_balance())
            self.token_widget.set_state(self.tokens.get_balance() > 0)
            self.layout.add_widget(self.token_widget)
            self.tokens.bind(on_balance_changed=self._on_balance_changed)

        if not (self.ad_button and self.ad_button.parent):
            self.ad_button = AdButton(on_ad_click=self.on_ad_button_click)
            self.ad_button.attach_to_token_widget(self.token_widget)
            self.layout.add_widget(self.ad_button)
        elif self.token_widget:
            self.ad_button.sync_to_token_widget(self.token_widget)

        self._sync_ad_button_state()

    def on_ad_button_click(self, instance):
        """Запускает rewarded-рекламу и начисляет 10 жетонов за просмотр."""
        if self.is_processing_shot:
            Logger.info("[RUS_ROULETTE] AdButton нажата во время обработки выстрела — игнорируем")
            return
        if (self.chamber_modal and getattr(self.chamber_modal, '_window', None) is not None) or (
            self.arrow_modal and getattr(self.arrow_modal, '_window', None) is not None
        ):
            Logger.info("[RUS_ROULETTE] AdButton нажата при открытом модальном окне — игнорируем")
            return

        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()

        app = App.get_running_app()
        started = False
        if app is not None and hasattr(app, 'show_rewarded_ad'):
            started = app.show_rewarded_ad(
                screen_name=self.name,
                on_reward=self._on_ad_reward_earned,
                on_not_ready=self._on_ad_not_ready,
                on_closed=self._on_ad_closed,
                screen_orientation=getattr(instance, 'screen_orientation', 'landscape'),
                ad_rotation=getattr(instance, 'ad_rotation', 0.0),
            )
        else:
            Logger.warning("[RUS_ROULETTE] show_rewarded_ad недоступен")

        if not started and platform != 'android':
            self._on_ad_reward_earned("lucky_token", self.AD_REWARD_AMOUNT)
            self._on_ad_closed(True)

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

    def _on_ad_not_ready(self, *args, **kwargs):
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()
        Clock.schedule_once(lambda dt: self._sync_ad_button_state(), 0.05)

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
                    f"[RUS_ROULETTE] Начислено {amount} жетонов за рекламу, "
                    f"баланс={self.tokens.get_balance()}"
                )
            except Exception as e:
                Logger.warning(f"[RUS_ROULETTE] Ошибка начисления жетонов за рекламу: {e}")
            self._schedule_reward_animation_after_ad_close(amount)

        Clock.schedule_once(lambda dt: self._sync_ad_button_state(), 0.05)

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

    def _flash_token_widget(self):
        if not self.token_widget:
            return
        label = self.token_widget.value_label
        if not label:
            return
        self._play_reject_sound()
        self._pulse_ad_button()
        yellow = (1, 0.9, 0.2, 1)
        red = (1, 0, 0, 1)
        original_font_size = label.font_size
        label.font_size = original_font_size * 1.15
        schedule = [(0.00, red), (0.25, yellow), (0.50, red),
                    (0.75, yellow), (1.00, red), (1.25, yellow)]

        def make_apply(color, is_last=False):
            def _apply(dt):
                if not (self.token_widget and self.token_widget.value_label):
                    return
                self.token_widget.value_label.color = color
                if is_last:
                    self.token_widget._update_layout()
            return _apply

        for delay, color in schedule:
            is_last = (delay == schedule[-1][0])
            Clock.schedule_once(make_apply(color, is_last), delay)

    def _return_unfired_bullets(self):
        unfired = sum(1 for b in self.drum if b)
        if unfired > 0:
            self.tokens.add(unfired, reason="return_unfired")
            for i in range(6):
                self.drum[i] = False
            self.total_bullets = 0
            self.update_bullet_counter()
            print(f"🔍 [RUS] Возврат {unfired} патронов в жетоны при выходе")

    # ==================== БАРАБАН / HIGHLIGHT ====================

    def update_chamber_highlight_position(self):
        if not self.chamber_highlight or not self.gun_image:
            return
        gun_pos = self.gun_image.pos
        gun_size = self.gun_image.size
        zone_width = gun_size[0] * self.CHAMBER_HIGHLIGHT_WIDTH_COEFF
        zone_height = gun_size[1] * self.CHAMBER_HIGHLIGHT_HEIGHT_COEFF
        pos_x = gun_pos[0] + gun_size[0] * self.CHAMBER_HIGHLIGHT_POS_X_COEFF - zone_width / 2
        pos_y = gun_pos[1] + gun_size[1] * self.CHAMBER_HIGHLIGHT_POS_Y_COEFF - zone_height / 2
        self.chamber_highlight.size = (zone_width, zone_height)
        self.chamber_highlight.pos = (pos_x, pos_y)
        if hasattr(self, 'highlight_rect'):
            self.highlight_rect.pos = self.chamber_highlight.pos
            self.highlight_rect.size = self.chamber_highlight.size

    def create_chamber_highlight(self):
        from kivy.uix.widget import Widget
        if not self.gun_image:
            Clock.schedule_once(lambda dt: self.create_chamber_highlight(), 0.2)
            return
        self.chamber_highlight = Widget()
        self.chamber_highlight.size_hint = (None, None)
        self.update_chamber_highlight_position()
        with self.chamber_highlight.canvas:
            Color(0.5, 0.5, 0.5, 0.5)
            self.highlight_rect = Rectangle(pos=self.chamber_highlight.pos,
                                            size=self.chamber_highlight.size)
        self.chamber_highlight.opacity = 0
        self.layout.add_widget(self.chamber_highlight)
        Clock.schedule_once(lambda dt: self._raise_flash_overlay(), 0.05)

    def spin_chamber(self):
        self.play_revolve_sound()
        self.vibrate_custom(600)
        shift = random.randint(1, 5)
        self.drum = self.drum[-shift:] + self.drum[:-shift]
        self.current_slot = 0
        print(f"🔍 [RUS] Барабан прокручен на {shift}. Новый барабан: {self.drum}")
        self._sync_visual_slots()
        self.update_chamber_highlight_position()
        self.animate_chamber_highlight()

    def _rotate_drum_one_step(self):
        self.drum = self.drum[-1:] + self.drum[:-1]
        self.current_slot = 0
        self._sync_visual_slots()

    def _sync_visual_slots(self):
        for i, slot in enumerate(self.bullet_slots):
            if i < len(self.drum):
                slot.has_bullet = self.drum[i]
                slot.update_appearance()

    def animate_chamber_highlight(self):
        if not self.chamber_highlight:
            return
        if hasattr(self, 'gun_image') and self.gun_image:
            Animation.cancel_all(self.gun_image)
            self.gun_image.opacity = 1
        self.chamber_highlight.opacity = 1
        anim = Animation(opacity=0.2, duration=0.1) + Animation(opacity=0.9, duration=0.1)
        anim.repeat = True
        anim.start(self.chamber_highlight)
        Clock.schedule_once(lambda dt: self.stop_chamber_animation(anim), 0.5)

    def stop_chamber_animation(self, anim):
        if self.chamber_highlight:
            anim.stop(self.chamber_highlight)
            self.chamber_highlight.opacity = 0
        self.finish_spin(0)

    def finish_spin(self, dt):
        self.result_label.color = (1, 1, 1, 1)
        self.update_current_slot()

    def initialize_empty_chamber(self):
        self.drum = [False] * 6
        self.current_slot = 0
        self.total_bullets = 0
        for slot in self.bullet_slots:
            slot.has_bullet = False
            slot.update_appearance()

    # ==================== ИКОНКИ ====================

    def create_bullet_icon(self):
        if self.bullet_icon and self.bullet_icon.parent:
            self.layout.remove_widget(self.bullet_icon)
        self.bullet_icon = BulletIcon(
            screen_width=self.get_screen_width(),
            pos_hint={'right': 0.95, 'top': 0.95}
        )
        self.bullet_icon.bind(on_release=self.show_chamber_modal)
        self.layout.add_widget(self.bullet_icon)

    def create_arrow_icon(self):
        if self.arrow_icon and self.arrow_icon.parent:
            self.layout.remove_widget(self.arrow_icon)
        self.arrow_icon = ArrowIcon(
            screen_width=self.get_screen_width(),
            pos_hint={'x': 0.05, 'top': 0.95}
        )
        self.arrow_icon.bind(on_release=self.show_arrow_modal)
        self.layout.add_widget(self.arrow_icon)

    # ==================== ПИСТОЛЕТ ====================

    def _create_gun_shadow(self):
        if self.gun_shadow:
            self.layout.remove_widget(self.gun_shadow)
            self.gun_shadow = None
        if not self.gun_image:
            return
        try:
            self.gun_shadow = KivyImage(
                source='assets/images/guns/revolver.png',
                size_hint=(None, None),
                size=(self.gun_image.width * self.GUN_SHADOW_SCALE,
                      self.gun_image.height * self.GUN_SHADOW_SCALE),
                pos_hint=dict(self.gun_image.pos_hint),
                allow_stretch=True,
                keep_ratio=True,
                color=(0, 0, 0, 1),
                opacity=self.GUN_SHADOW_ALPHA,
            )
            self.layout.add_widget(self.gun_shadow)
            self.layout.remove_widget(self.gun_image)
            self.layout.add_widget(self.gun_image)
            self.gun_image.bind(pos_hint=self._sync_shadow_pos_hint)
            self.gun_image.bind(size=self._sync_shadow_size)
            self._update_gun_shadow_position()
        except Exception as e:
            print(f"⚠️ [RUS] Не удалось создать тень: {e}")
            self.gun_shadow = None

    def _sync_shadow_pos_hint(self, instance, value):
        if not self.gun_shadow:
            return
        self.gun_shadow.pos_hint = dict(value)
        self._apply_shadow_offset()
        try:
            children = self.layout.children
            if children and self.gun_shadow in children and self.gun_image in children:
                shadow_idx = children.index(self.gun_shadow)
                gun_idx = children.index(self.gun_image)
                if shadow_idx < gun_idx:
                    self.layout.remove_widget(self.gun_shadow)
                    self.layout.add_widget(self.gun_shadow)
        except Exception:
            pass

    def _sync_shadow_size(self, instance, value):
        if not self.gun_shadow:
            return
        self.gun_shadow.size = (value[0] * self.GUN_SHADOW_SCALE,
                                value[1] * self.GUN_SHADOW_SCALE)

    def _apply_shadow_offset(self):
        if not self.gun_shadow or not self.gun_image:
            return
        layout_w = self.layout.width if self.layout and self.layout.width > 1 else Window.width
        layout_h = self.layout.height if self.layout and self.layout.height > 1 else Window.height
        if layout_w <= 0 or layout_h <= 0:
            return
        screen_h = self.get_screen_height()
        offset_x_px = screen_h * self.GUN_SHADOW_OFFSET_X_COEF
        offset_y_px = screen_h * self.GUN_SHADOW_OFFSET_Y_COEF
        offset_x_hint = offset_x_px / layout_w
        offset_y_hint = offset_y_px / layout_h
        base = dict(self.gun_image.pos_hint)
        cx = base.get('center_x', 0.5)
        cy = base.get('center_y', 0.5)
        base['center_x'] = cx - offset_x_hint
        base['center_y'] = cy - offset_y_hint
        self.gun_shadow.pos_hint = base

    def _update_gun_shadow_position(self):
        if not self.gun_shadow or not self.gun_image:
            return
        self._sync_shadow_size(self.gun_image, self.gun_image.size)
        self._apply_shadow_offset()

    def create_gun(self):
        if self.gun_shadow:
            self.layout.remove_widget(self.gun_shadow)
            self.gun_shadow = None
        if self.gun_image:
            self.layout.remove_widget(self.gun_image)
            self.gun_image = None
        screen_width = self.get_screen_width()
        gun_width = screen_width * self.GUN_WIDTH_COEFF
        try:
            from kivy.core.image import Image as CoreImage
            core_image = CoreImage.load('assets/images/guns/revolver.png')
            orig_width, orig_height = core_image.texture.size
            aspect_ratio = orig_height / orig_width
            gun_height = gun_width * aspect_ratio
        except:
            gun_height = gun_width
        self.gun_image = KivyImage(
            source='assets/images/guns/revolver.png',
            size_hint=(None, None),
            size=(gun_width, gun_height),
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
            allow_stretch=True,
            keep_ratio=True
        )
        self.layout.add_widget(self.gun_image)
        self._create_gun_shadow()
        self.gun_image.multitouch_on_box = True
        self.gun_image.bind(on_touch_down=self.on_gun_touch_down)
        self.gun_image.bind(on_touch_move=self.on_gun_touch_move)
        self.gun_image.bind(on_touch_up=self.on_gun_touch_up)
        self._update_gun_shadow_position()

    # ==================== СЛОТЫ ====================

    def create_bullet_chamber(self):
        for slot in self.bullet_slots:
            if slot.parent:
                self.layout.remove_widget(slot)
        self.bullet_slots = []
        for i in range(6):
            slot = BulletSlot(slot_number=i, size_hint=(None, None),
                              size=(1, 1), pos=(-100, -100), opacity=1)
            self.bullet_slots.append(slot)
            self.layout.add_widget(slot)

    def create_info_labels(self):
        self.result_label = Label(text='', font_size='14sp',
                                  color=(1, 1, 1, 1), halign='center',
                                  pos_hint={'center_x': 0.5, 'top': 0.85},
                                  size_hint=(None, None), size=(500, 60))
        self.layout.add_widget(self.result_label)

    def update_current_slot(self):
        for i, slot in enumerate(self.bullet_slots):
            slot.set_current(i == 0)

    def check_shot_result(self):
        if not self.drum:
            self.result_label.text = 'Ошибка: нет данных о патронах'
            self.result_label.color = (1, 0, 0, 1)
            Clock.schedule_once(self.reset_result_text, 2.0)
            return
        has_bullet = self.drum[0]
        drum_before = list(self.drum)
        if has_bullet:
            self.drum[0] = False
            self.total_bullets -= 1
            self.update_bullet_counter()
        self.shots_fired += 1
        self._rotate_drum_one_step()
        print(f"🔍 [RUS] Барабан был {drum_before} → стал {self.drum} "
              f"(выстрел: {has_bullet})")

    def show_chamber_modal(self, instance):
        self.chamber_modal = ChamberModal(self)
        self.chamber_modal.open()

    def show_arrow_modal(self, instance):
        self.arrow_modal = ArrowModal(self)
        self.arrow_modal.open()

    def on_chamber_tap(self):
        if self.is_dragging and self.drag_start_pos:
            self.spin_chamber()
            self.is_dragging = False
            self.drag_start_pos = None

    def on_gun_touch_down(self, instance, touch):
        if not self.gun_image.collide_point(*touch.pos):
            return False
        gun_pos = self.gun_image.pos
        gun_size = self.gun_image.size
        trigger_zone = (gun_pos[0] + gun_size[0] * 0.1,
                        gun_pos[1] + gun_size[1] * 0.05,
                        gun_size[0] * 0.8,
                        gun_size[1] * 0.35)
        chamber_zone = (gun_pos[0] + gun_size[0] * 0.15,
                        gun_pos[1] + gun_size[1] * 0.45,
                        gun_size[0] * 0.7,
                        gun_size[1] * 0.35)
        tx, ty = touch.pos
        if (trigger_zone[0] <= tx <= trigger_zone[0] + trigger_zone[2] and
                trigger_zone[1] <= ty <= trigger_zone[1] + trigger_zone[3]):
            self.pull_trigger()
            return True
        elif (chamber_zone[0] <= tx <= chamber_zone[0] + chamber_zone[2] and
              chamber_zone[1] <= ty <= chamber_zone[1] + chamber_zone[3]):
            self.drag_start_pos = touch.pos
            self.is_dragging = True
            self._tap_timer = Clock.schedule_once(lambda dt: self.on_chamber_tap(), 0.1)
            return True
        return True

    def on_gun_touch_move(self, instance, touch):
        if not self.is_dragging or not self.drag_start_pos:
            return False
        dx = touch.pos[0] - self.drag_start_pos[0]
        dy = touch.pos[1] - self.drag_start_pos[1]
        distance = Vector(dx, dy).length()
        if distance > 30:
            if self._tap_timer:
                self._tap_timer.cancel()
                self._tap_timer = None
            self.spin_chamber()
            self.is_dragging = False
            self.drag_start_pos = None
        return True

    def on_gun_touch_up(self, instance, touch):
        if self._tap_timer:
            self._tap_timer.cancel()
            self._tap_timer = None
        self.is_dragging = False
        self.drag_start_pos = None
        return True

    def toggle_slot_bullet(self, slot_index):
        self.drum[slot_index] = not self.drum[slot_index]
        self.total_bullets = sum(1 for b in self.drum if b)
        self.update_bullet_counter()
        self._sync_visual_slots()
        self.result_label.text = f'Слот {slot_index + 1}: ' \
                                 f'{"заряжен" if self.drum[slot_index] else "разряжен"}'
        self.result_label.color = (0.8, 0.8, 0.8, 1)
        Clock.schedule_once(self.reset_result_text, 1.5)

    def update_bullet_counter(self):
        self.total_bullets = sum(1 for b in self.drum if b)

    # ==================== ВЫСТРЕЛ ====================

    def pull_trigger(self):
        if self.is_processing_shot:
            print("⚠️ Выстрел уже обрабатывается, игнорирую")
            return
        self.is_processing_shot = True
        has_bullet = self.drum[0]
        print(f"🔍 [RUS] ВЫСТРЕЛ из слота 0 (под бойком). "
              f"Патрон: {'ДА' if has_bullet else 'НЕТ'}. Барабан: {self.drum}")
        if has_bullet:
            self.play_gun_shot_sound()
            self.vibrate_long()
            self.trigger_flash()
            anim = Animation(pos_hint={'center_x': 0.5, 'center_y': 0.46}, duration=0.04)
            anim += Animation(pos_hint={'center_x': 0.5, 'center_y': 0.51}, duration=0.04)
            anim += Animation(pos_hint={'center_x': 0.5, 'center_y': 0.5}, duration=0.04)
            anim.start(self.gun_image)
            Clock.schedule_once(lambda dt: self._finish_shot(), 0.3)
        else:
            self.play_misfire_sound()
            self.vibrate_medium()
            anim = Animation(pos_hint={'center_x': 0.5, 'center_y': 0.48}, duration=0.03)
            anim += Animation(pos_hint={'center_x': 0.5, 'center_y': 0.5}, duration=0.03)
            anim.start(self.gun_image)
            Clock.schedule_once(lambda dt: self._finish_shot(), 0.15)

    def _finish_shot(self):
        self.check_shot_result()
        self.is_processing_shot = False
        print(f"🔍 [RUS] После нажатия: барабан = {self.drum}, "
              f"патронов = {self.total_bullets}")

    def reset_result_text(self, dt):
        self.result_label.text = ''

    def _update_positions(self, instance, value):
        if self.gun_image:
            screen_width = self.get_screen_width()
            gun_width = screen_width * self.GUN_WIDTH_COEFF
            if hasattr(self.gun_image, 'texture') and self.gun_image.texture:
                orig_width, orig_height = self.gun_image.texture.size
                aspect_ratio = orig_height / orig_width
                gun_height = gun_width * aspect_ratio
            else:
                gun_height = gun_width
            self.gun_image.size = (gun_width, gun_height)
            self.update_chamber_highlight_position()
        self._update_gun_shadow_position()
        if self.bullet_slots:
            Clock.schedule_once(lambda dt: self.create_bullet_chamber(), 0.1)
        if self.ad_button and self.token_widget:
            Clock.schedule_once(
                lambda dt: self.ad_button.sync_to_token_widget(self.token_widget),
                0.05,
            )

    # ==================== ВЫХОД ====================

    def on_leave(self):
        print(f"🎬 [RusRouletteScreen] Выход с экрана")
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()
        if not self.sound_manager.is_muted():
            self.sound_manager.fade_to(1.0, duration=0.5)

        for sound in [self.chamber_sound, self.gun_shot_sound, self.misfire_sound,
                      self.bullet_load_sound, self.revolve_sound]:
            if sound:
                sound.stop()

        self._return_unfired_bullets()
        self._remove_token_widget()
        super().on_leave()

    def go_to_menu(self):
        print(f"🏠 [RusRouletteScreen] Возврат в меню")
        self._cancel_pending_reward_animation()
        self._clear_pending_ad_reward()
        if not self.sound_manager.is_muted():
            self.sound_manager.fade_to(1.0, duration=0.5)
        self._return_unfired_bullets()
        self._remove_token_widget()

        from main import switch_screen
        switch_screen('menu')