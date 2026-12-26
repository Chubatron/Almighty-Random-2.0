# rewarded_ads.py
from kivy.app import App
from kivy.clock import Clock
from kivy.core.audio import Sound
from kivy.core.window import Window
from kivy.logger import Logger
from kivy.utils import platform
from kivy.uix.label import Label
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp

if platform == "android":
    from jnius import autoclass

TEST_REWARDED_UNIT_ID = "ca-app-pub-3940256099942544/5224354917"
PROD_REWARDED_UNIT_ID = TEST_REWARDED_UNIT_ID

# Флаг включения/отключения отладочного виджета статуса ролика
SHOW_REWARDED_DEBUG_WIDGET = False

# Ориентации экранов для временного переключения в landscape при показе ролика
SCREEN_ORIENTATIONS = {
    "menu": "portrait",
    "coin": "landscape",
    "dice": "landscape",
    "roulette": "portrait",
    "rus_roulette": "portrait",
    "rsp": "portrait",
    "magic_ball": "portrait",
    "random": "landscape",
    "random_number": "landscape",
    "quiz": "landscape",
}


def get_screen_orientation(screen_name):
    """Возвращает целевую ориентацию ролика ('portrait' или 'landscape') из словаря."""
    if not screen_name:
        return "portrait"
    return SCREEN_ORIENTATIONS.get(screen_name, "portrait")


def orientation_to_tag(orientation):
    """Оставлена для обратной совместимости импортов."""
    return "L" if orientation == "landscape" else "P"


def get_screen_tag(screen_name):
    """Оставлена для обратной совместимости импортов."""
    return orientation_to_tag(get_screen_orientation(screen_name))


class RewardedDebugWidget(Label):
    """Компактный дебаг-виджет: показывает статус ролика, экран и камеру (TC/TL)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("size_hint", (None, None))
        kwargs.setdefault("size", (dp(210), dp(72)))
        kwargs.setdefault("pos_hint", {"center_x": 0.5, "center_y": 0.5})
        kwargs.setdefault("halign", "center")
        kwargs.setdefault("valign", "middle")
        kwargs.setdefault("font_size", "13sp")
        kwargs.setdefault("bold", True)
        kwargs.setdefault("color", (1, 1, 0.2, 1))
        kwargs.setdefault("disabled", True)
        super().__init__(**kwargs)

        self.camera_position = "TC"
        self._last_status_args = (False, False, "menu")

        self.bind(size=self._sync_text_size_and_bg, pos=self._sync_bg)
        with self.canvas.before:
            Color(0, 0, 0, 0.72)
            self._bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(8)])
        self._sync_text_size_and_bg()

    def _sync_bg(self, *args):
        if hasattr(self, "_bg"):
            self._bg.pos = self.pos
            self._bg.size = self.size

    def _sync_text_size_and_bg(self, *args):
        self.text_size = self.size
        self._sync_bg()

    def set_camera_position(self, cam_pos):
        """Устанавливает позицию камеры ('TC' или 'TL') и обновляет текст."""
        normalized = "TL" if cam_pos == "TL" else "TC"
        if normalized != self.camera_position:
            self.camera_position = normalized
        loaded, loading, screen_name = self._last_status_args
        self.update_status(
            loaded_tag=loaded,
            loading_tag=loading,
            screen_name=screen_name,
            camera_position=self.camera_position,
        )

    def update_status(
        self,
        loaded_tag,
        loading_tag,
        screen_name,
        needed_tag=None,
        camera_position=None,
    ):
        if camera_position is not None:
            self.camera_position = "TL" if camera_position == "TL" else "TC"

        loaded = bool(loaded_tag)
        loading = bool(loading_tag)
        self._last_status_args = (loaded, loading, screen_name)

        if loading:
            ad_line = "AD: LOAD..."
        elif loaded:
            ad_line = "AD: READY"
        else:
            ad_line = "AD: NONE"

        scr = screen_name or "menu"
        cam = self.camera_position or "TC"
        self.text = f"{ad_line}\nSCR: {scr}\nCAM: {cam}"


class RewardedAdsManager:
    """Управляет загрузкой rewarded-ролика заново через 4 сек после каждого входа на экран."""

    SCREEN_ENTER_PRELOAD_DELAY = 2.0
    PRELOAD_AFTER_CLOSE_DELAY = 0.6
    RETRY_DELAY = 10.0

    REWARD_ANIMATION_DELAY = 0.3
    RESUME_REWARD_ANIMATION_DELAY = 0.35
    AD_REWARD_ANIMATION_AMOUNT = 10

    # Громкость во время воспроизведения рекламы (0.0..1.0) и длительность плавного перехода
    AD_DUCK_VOLUME = 0.0
    GAME_BG_MUSIC_VOLUME = 0.05
    AUDIO_FADE_DURATION = 0.2

    def __init__(self, ads_bridge, unit_id=PROD_REWARDED_UNIT_ID):
        self._ads = ads_bridge
        self._unit_id = unit_id or TEST_REWARDED_UNIT_ID
        self._loaded = False
        self._loading = False
        self._current_screen = "menu"
        self._active_request = None
        self._earned_in_current = False
        self._preload_event = None
        self._show_delay_event = None
        self._reward_anim_event = None
        self._pending_reward_animation_amount = None
        self._app_paused = False
        self._window_focused = True
        self._previous_orientation = None
        self._orientation_retry_events = []

        # Поколение цикла загрузки при смене экранов (отсекает запоздалые ответы старой загрузки)
        self._load_generation = 0
        self._inflight_generation = 0
        self._discard_inflight_load = False

        # Состояние приглушения звука на время рекламы
        self._audio_ducked = False
        self._saved_volume = None
        self._saved_game_bg_music = False
        self._audio_fade_event = None

        if self._ads is not None and hasattr(self._ads, "set_rewarded_ad_listener"):
            self._ads.set_rewarded_ad_listener(self)

        self._bind_window_focus()

    def _bind_window_focus(self):
        try:
            Window.bind(on_focus=self._on_window_focus_event)
        except Exception:
            pass

    def _on_window_focus_event(self, _window, focused):
        self.on_window_focus(bool(focused))

    def _is_game_returned_and_ready(self):
        if self._app_paused or not self._window_focused:
            return False
        if self._active_request is not None:
            return False
        app = App.get_running_app()
        if app is not None and bool(getattr(app, "_is_paused", False)):
            return False
        return True

    def on_app_pause(self):
        """Вызывается при уходе приложения в фон/паузу."""
        self._app_paused = True
        if self._reward_anim_event is not None:
            self._cancel_reward_animation()
            if self._pending_reward_animation_amount is None:
                self._pending_reward_animation_amount = self.AD_REWARD_ANIMATION_AMOUNT

    def on_app_resume(self):
        """Вызывается при возврате приложения из фона."""
        self._app_paused = False
        self._flush_pending_reward_animation(delay=self.RESUME_REWARD_ANIMATION_DELAY)

    def on_window_focus(self, focused):
        """Вызывается при изменении фокуса окна."""
        self._window_focused = bool(focused)
        if self._window_focused and not self._app_paused:
            self._flush_pending_reward_animation(delay=self.RESUME_REWARD_ANIMATION_DELAY)

    def _flush_pending_reward_animation(self, delay=None):
        if self._pending_reward_animation_amount is None:
            return
        if not self._is_game_returned_and_ready():
            return
        amount = self._pending_reward_animation_amount
        self._pending_reward_animation_amount = None
        wait = self.REWARD_ANIMATION_DELAY if delay is None else float(delay)
        self._schedule_reward_animation(amount=amount, delay=wait)

    # ==================== ПРИГЛУШЕНИЕ И ВОССТАНОВЛЕНИЕ ЗВУКА ====================

    def _get_sound_manager(self):
        app = App.get_running_app()
        if app is not None:
            for attr in ("sound_manager", "audio_manager", "sounds"):
                mgr = getattr(app, attr, None)
                if mgr is not None:
                    return mgr
        try:
            from sound_manager import SoundManager
            return SoundManager()
        except Exception:
            return None

    def _get_current_screen(self):
        app = App.get_running_app()
        return getattr(getattr(app, "root", None), "current_screen", None)

    def _is_game_screen_active(self):
        screen = self._get_current_screen()
        if screen is not None and bool(getattr(screen, "is_game_screen", False)):
            return True
        req_screen = (self._active_request or {}).get("screen_name") or self._current_screen
        return bool(req_screen and req_screen != "menu")

    def _get_game_bg_sound(self):
        screen = self._get_current_screen()
        if screen is not None and bool(getattr(screen, "is_game_screen", False)):
            bg_sound = getattr(screen, "sound", None)
            if isinstance(bg_sound, Sound):
                return bg_sound
        return None

    def _is_sound_muted(self, sound_mgr):
        if sound_mgr is None:
            return False
        if callable(getattr(sound_mgr, "is_muted", None)):
            try:
                return bool(sound_mgr.is_muted())
            except Exception:
                pass
        return bool(getattr(sound_mgr, "_is_muted", False))

    def _is_shutting_down(self, sound_mgr):
        if sound_mgr is None:
            return False
        return bool(getattr(sound_mgr, "_is_shutting_down", False))

    def _read_current_volume(self, sound_mgr):
        if sound_mgr is not None:
            if callable(getattr(sound_mgr, "get_volume", None)):
                try:
                    val = sound_mgr.get_volume()
                    if isinstance(val, (int, float)):
                        return max(0.0, min(1.0, float(val)))
                except Exception:
                    pass
            sound = getattr(sound_mgr, "_sound", None)
            if sound is not None and isinstance(getattr(sound, "volume", None), (int, float)):
                return max(0.0, min(1.0, float(sound.volume)))
        return 0.5

    def _apply_volume_direct(self, sound_mgr, target_vol, bg_music_vol=None):
        target_vol = max(0.0, min(1.0, float(target_vol)))
        bg_target = target_vol if bg_music_vol is None else max(0.0, min(1.0, float(bg_music_vol)))
        applied = False
        bg_sound = self._get_game_bg_sound()

        if sound_mgr is not None:
            if hasattr(sound_mgr, "_target_volume"):
                try:
                    sound_mgr._target_volume = bg_target if bg_music_vol is not None else target_vol
                except Exception:
                    pass
            sound = getattr(sound_mgr, "_sound", None)
            if sound is not None:
                try:
                    sound.volume = bg_target if bg_music_vol is not None else target_vol
                    applied = True
                except Exception:
                    pass
            if not applied and callable(getattr(sound_mgr, "set_volume", None)):
                try:
                    sound_mgr.set_volume(bg_target if bg_music_vol is not None else target_vol)
                    applied = True
                except Exception:
                    pass

        current_screen = self._get_current_screen()
        if current_screen is not None:
            for val in current_screen.__dict__.values():
                if isinstance(val, Sound):
                    try:
                        val.volume = bg_target if val is bg_sound else target_vol
                    except Exception:
                        pass

    def _cancel_audio_fade(self):
        if self._audio_fade_event is not None:
            try:
                self._audio_fade_event.cancel()
            except Exception:
                pass
            self._audio_fade_event = None
        sound_mgr = self._get_sound_manager()
        if sound_mgr is not None and getattr(sound_mgr, "_fade_clock", None):
            try:
                sound_mgr._fade_clock.cancel()
                sound_mgr._fade_clock = None
            except Exception:
                pass

    def _fade_volume_to(self, target_vol, duration=None, bg_music_vol=None):
        self._cancel_audio_fade()
        sound_mgr = self._get_sound_manager()
        if self._is_shutting_down(sound_mgr):
            return

        target_vol = max(0.0, min(1.0, float(target_vol)))
        bg_target = target_vol if bg_music_vol is None else max(0.0, min(1.0, float(bg_music_vol)))
        fade_dur = self.AUDIO_FADE_DURATION if duration is None else float(duration)

        if (
            bg_music_vol is None
            and sound_mgr is not None
            and getattr(sound_mgr, "_sound", None) is not None
            and callable(getattr(sound_mgr, "fade_to", None))
        ):
            try:
                sound_mgr.fade_to(target_vol, duration=fade_dur)
                current_screen = self._get_current_screen()
                if current_screen is not None:
                    for val in current_screen.__dict__.values():
                        if isinstance(val, Sound):
                            try:
                                val.volume = target_vol
                            except Exception:
                                pass
                return
            except Exception:
                pass

        start_vol = self._read_current_volume(sound_mgr)
        bg_sound = self._get_game_bg_sound()
        start_bg_vol = (
            float(bg_sound.volume)
            if bg_sound is not None and isinstance(getattr(bg_sound, "volume", None), (int, float))
            else start_vol
        )

        if fade_dur <= 0.0 or (abs(target_vol - start_vol) < 1e-4 and abs(bg_target - start_bg_vol) < 1e-4):
            self._apply_volume_direct(sound_mgr, target_vol, bg_music_vol=bg_target)
            return

        steps = 8
        step_dt = max(0.015, fade_dur / steps)
        current_step = [0]

        def _step(_dt):
            if self._is_shutting_down(sound_mgr):
                self._audio_fade_event = None
                return False
            current_step[0] += 1
            progress = min(1.0, current_step[0] / steps)
            vol = start_vol + (target_vol - start_vol) * progress
            cur_bg = start_bg_vol + (bg_target - start_bg_vol) * progress
            self._apply_volume_direct(sound_mgr, vol, bg_music_vol=cur_bg)
            if current_step[0] >= steps:
                self._audio_fade_event = None
                return False
            return True

        self._audio_fade_event = Clock.schedule_interval(_step, step_dt)

    def _duck_audio_for_ad(self):
        """Приглушает звук приложения перед/во время показа ролика."""
        sound_mgr = self._get_sound_manager()
        if self._is_shutting_down(sound_mgr) or self._is_sound_muted(sound_mgr):
            return

        current_vol = self._read_current_volume(sound_mgr)
        if self._saved_volume is None:
            self._saved_volume = current_vol
        if self._is_game_screen_active():
            self._saved_game_bg_music = True

        duck_target = min(current_vol, self.AD_DUCK_VOLUME)
        if not self._audio_ducked:
            self._audio_ducked = True
            Logger.info(
                "RewardedAds: ducking audio %.3f -> %.3f (mgr=%s)"
                % (current_vol, duck_target, type(sound_mgr).__name__ if sound_mgr else None)
            )
        self._fade_volume_to(duck_target, duration=self.AUDIO_FADE_DURATION, bg_music_vol=duck_target)

    def _restore_audio_after_ad(self):
        """Восстанавливает громкость после закрытия/ошибки/отмены ролика, а фоновую мелодию — на 5%."""
        if not self._audio_ducked and self._saved_volume is None and not self._saved_game_bg_music:
            return

        sound_mgr = self._get_sound_manager()
        restore_vol = self._saved_volume
        keep_game_bg_low = self._saved_game_bg_music or self._is_game_screen_active()
        self._audio_ducked = False
        self._saved_volume = None
        self._saved_game_bg_music = False

        if restore_vol is not None and not self._is_shutting_down(sound_mgr) and not self._is_sound_muted(sound_mgr):
            bg_restore_vol = (
                min(restore_vol, self.GAME_BG_MUSIC_VOLUME) if keep_game_bg_low else restore_vol
            )
            Logger.info(
                "RewardedAds: restoring audio volume -> %.3f (bg_music -> %.3f)"
                % (restore_vol, bg_restore_vol)
            )
            self._fade_volume_to(restore_vol, duration=self.AUDIO_FADE_DURATION, bg_music_vol=bg_restore_vol)

    # ==================== АНИМАЦИЯ НАГРАДЫ ПОСЛЕ РЕКЛАМЫ ====================

    def _cancel_reward_animation(self):
        if self._reward_anim_event is not None:
            try:
                self._reward_anim_event.cancel()
            except Exception:
                pass
            self._reward_anim_event = None

    def _play_reward_animation(self, amount):
        self._reward_anim_event = None

        if not self._is_game_returned_and_ready():
            self._pending_reward_animation_amount = int(amount)
            Logger.info(
                "RewardedAds: game not returned yet -> deferring reward animation +%d"
                % self._pending_reward_animation_amount
            )
            return

        screen = self._get_current_screen()
        app = App.get_running_app()

        if screen is not None and callable(getattr(screen, "play_reward", None)):
            try:
                screen.play_reward(amount=amount)
                return
            except Exception as exc:
                Logger.warning("RewardedAds: screen.play_reward error: %s" % exc)

        if screen is not None and callable(getattr(screen, "show_reward", None)):
            try:
                screen.show_reward(amount=amount)
                return
            except Exception as exc:
                Logger.warning("RewardedAds: screen.show_reward error: %s" % exc)

        if app is not None and hasattr(app, "on_rewarded_ad_reward_animation"):
            try:
                app.on_rewarded_ad_reward_animation(amount)
            except Exception as exc:
                Logger.warning("RewardedAds: app reward animation error: %s" % exc)

    def _schedule_reward_animation(self, amount=None, delay=None):
        self._cancel_reward_animation()
        reward_amount = self.AD_REWARD_ANIMATION_AMOUNT if amount is None else int(amount)
        wait = self.REWARD_ANIMATION_DELAY if delay is None else float(delay)

        if not self._is_game_returned_and_ready():
            self._pending_reward_animation_amount = reward_amount
            Logger.info(
                "RewardedAds: pending reward animation +%d until game returns"
                % reward_amount
            )
            return

        Logger.info(
            "RewardedAds: scheduling reward animation +%d in %.1fs"
            % (reward_amount, wait)
        )
        self._reward_anim_event = Clock.schedule_once(
            lambda _dt, amt=reward_amount: self._play_reward_animation(amt),
            wait,
        )

    # ==================== ОСНОВНАЯ ЛОГИКА МЕНЕДЖЕРА ====================

    def _notify_app(self, method_name, *args):
        def _call(_dt):
            app = App.get_running_app()
            if app is not None and hasattr(app, method_name):
                try:
                    getattr(app, method_name)(*args)
                except Exception as exc:
                    Logger.warning("RewardedAds: notify %s error: %s" % (method_name, exc))

        Clock.schedule_once(_call, 0)

    def _cancel_show_delay(self):
        if self._show_delay_event is not None:
            try:
                self._show_delay_event.cancel()
            except Exception:
                pass
            self._show_delay_event = None

    def _cancel_scheduled_preload(self):
        if self._preload_event is not None:
            try:
                self._preload_event.cancel()
            except Exception:
                pass
            self._preload_event = None

    def _schedule_preload(self, delay, force=True, gen=None):
        self._cancel_scheduled_preload()
        if self._ads is None or not self._unit_id:
            return
        expected_gen = self._load_generation if gen is None else gen

        def _run(_dt):
            self._preload_event = None
            if expected_gen != self._load_generation:
                return
            self.preload(force=force, gen=expected_gen)

        self._preload_event = Clock.schedule_once(_run, delay)

    def _cancel_orientation_retries(self):
        for ev in self._orientation_retry_events:
            try:
                ev.cancel()
            except Exception:
                pass
        self._orientation_retry_events = []

    def _schedule_landscape_reinforcement(self):
        """Повторно закрепляет ландшафтную ориентацию во время открытия AdActivity."""
        self._cancel_orientation_retries()
        if platform != "android":
            return
        for delay in (0.15, 0.45, 0.9):
            def _reinforce(_dt):
                req = self._active_request
                if req and req.get("restore_orientation"):
                    self._set_android_landscape_for_ad(True, capture_previous=False)

            self._orientation_retry_events.append(Clock.schedule_once(_reinforce, delay))

    def _set_android_landscape_for_ad(self, enable, capture_previous=True):
        """Временно переводит Activity в landscape на время показа ролика и возвращает обратно."""
        if platform != "android":
            return
        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            ActivityInfo = autoclass("android.content.pm.ActivityInfo")
            activity = PythonActivity.mActivity
            if activity is None:
                Logger.warning("RewardedAds: orient skipped — activity is None")
                return

            if enable:
                if capture_previous and self._previous_orientation is None:
                    self._previous_orientation = activity.getRequestedOrientation()
                activity.setRequestedOrientation(
                    ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
                )
            else:
                self._cancel_orientation_retries()
                if self._previous_orientation is not None:
                    activity.setRequestedOrientation(self._previous_orientation)
                    self._previous_orientation = None

            Logger.info(
                "RewardedAds: ad orient enable=%s prev=%s req=%s"
                % (enable, self._previous_orientation, activity.getRequestedOrientation())
            )
        except Exception as exc:
            Logger.warning("RewardedAds: orientation switch error: %s" % exc)

    def get_debug_info(self, screen_name=None):
        """Возвращает данные для дебаг-виджета."""
        target = screen_name or self._current_screen
        ready = self.is_ready(target)
        return {
            "loaded_tag": "AD" if self._loaded else None,
            "loading_tag": "AD" if self._loading else None,
            "screen_name": target,
            "needed_tag": None,
            "ready": ready,
        }

    def is_ready(self, screen_name=None):
        """Ролик готов, если он загружен, не идёт загрузка и не ожидается новый цикл."""
        if self._loading or self._preload_event is not None:
            return False
        if self._ads is None:
            self._loaded = False
            return False
        try:
            bridge_ready = bool(self._ads.is_rewarded_loaded())
            if not bridge_ready:
                self._loaded = False
                return False
            return bool(self._loaded)
        except Exception as exc:
            Logger.warning("RewardedAds: is_ready error: %s" % exc)
            return bool(self._loaded)

    def preload(self, force=False, screen_name=None, gen=None):
        """Загружает rewarded-ролик из сети заново."""
        if screen_name:
            self._current_screen = screen_name

        if gen is None:
            self._load_generation += 1
            gen = self._load_generation
        elif gen != self._load_generation:
            return

        if self._ads is None or not self._unit_id:
            self._notify_app("sync_ad_button")
            self._notify_app("sync_rewarded_debug_widget")
            return

        self._cancel_scheduled_preload()
        self._loaded = False
        self._loading = True
        self._inflight_generation = gen
        self._discard_inflight_load = False
        self._notify_app("sync_ad_button")
        self._notify_app("sync_rewarded_debug_widget")

        try:
            Logger.info(
                "RewardedAds: loading unit=(%s) on screen='%s' (gen=%d)..."
                % (self._unit_id, self._current_screen, gen)
            )
            self._ads.load_rewarded_ad(self._unit_id)
        except Exception as exc:
            if gen == self._load_generation:
                self._loading = False
                self._loaded = False
            Logger.warning("RewardedAds: preload error: %s" % exc)
            self._notify_app("on_rewarded_ad_failed", exc)
            self._notify_app("sync_ad_button")
            self._notify_app("sync_rewarded_debug_widget")
            if gen == self._load_generation:
                self._schedule_preload(self.RETRY_DELAY, force=True, gen=gen)

    def on_screen_entered(self, screen_name):
        """При входе на экран прекращает текущую загрузку и начинает новую через 4 сек."""
        self._current_screen = screen_name or "menu"
        self._cancel_scheduled_preload()

        if self._active_request is None:
            self._load_generation += 1
            if self._loading:
                self._discard_inflight_load = True
            self._loaded = False
            self._loading = False

        next_gen = self._load_generation
        Logger.info(
            "RewardedAds: screen='%s' entered -> cancel previous & reload in %.1fs (gen=%d)"
            % (self._current_screen, self.SCREEN_ENTER_PRELOAD_DELAY, next_gen)
        )
        self._notify_app("sync_ad_button")
        self._notify_app("sync_rewarded_debug_widget")
        self._schedule_preload(self.SCREEN_ENTER_PRELOAD_DELAY, force=True, gen=next_gen)
        self._flush_pending_reward_animation(delay=self.RESUME_REWARD_ANIMATION_DELAY)

    def start_deferred_preload(self, screen_name=None):
        """Запускает загрузку заново с задержкой 4 сек после входа на экран."""
        target = screen_name or self._current_screen
        self.on_screen_entered(target)

    def _show_ad_now(self, req, play_in_landscape):
        self._show_delay_event = None
        try:
            self._ads.show_rewarded_ad()
            if play_in_landscape:
                self._schedule_landscape_reinforcement()
        except Exception as exc:
            Logger.warning("RewardedAds: show error: %s" % exc)
            if play_in_landscape:
                self._set_android_landscape_for_ad(False)
            self._restore_audio_after_ad()
            self._active_request = None
            self._earned_in_current = False
            self._notify_app("on_rewarded_ad_failed", exc)
            self._notify_app("sync_ad_button")
            self._notify_app("sync_rewarded_debug_widget")
            self._schedule_preload(self.PRELOAD_AFTER_CLOSE_DELAY, force=True)
            on_not_ready = (req or {}).get("on_not_ready")
            if callable(on_not_ready):
                on_not_ready()

    def request_reward(
        self,
        screen_name,
        on_reward,
        on_not_ready=None,
        on_closed=None,
        **kwargs,
    ):
        """Запускает rewarded-ролик; при ландшафтном экране временно переводит Activity в landscape."""
        target_screen = screen_name or self._current_screen
        if not self.is_ready(target_screen):
            if not self._loading and not self._loaded:
                self.preload(force=True, screen_name=target_screen)
            self._notify_app("on_rewarded_ad_failed", "not_ready")
            self._notify_app("sync_ad_button")
            self._notify_app("sync_rewarded_debug_widget")
            if callable(on_not_ready):
                on_not_ready()
            return False

        play_in_landscape = get_screen_orientation(target_screen) == "landscape"
        Logger.info(
            "RewardedAds: request_reward screen='%s' play_in_landscape=%s"
            % (target_screen, play_in_landscape)
        )

        self._cancel_show_delay()
        self._cancel_scheduled_preload()
        self._cancel_reward_animation()
        self._pending_reward_animation_amount = None
        self._earned_in_current = False
        self._loaded = False
        self._loading = False
        req = {
            "screen_name": target_screen,
            "on_reward": on_reward,
            "on_not_ready": on_not_ready,
            "on_closed": on_closed,
            "restore_orientation": play_in_landscape,
        }
        self._active_request = req
        self._duck_audio_for_ad()
        self._notify_app("sync_ad_button")
        self._notify_app("sync_rewarded_debug_widget")

        if play_in_landscape:
            self._set_android_landscape_for_ad(True, capture_previous=True)
            self._show_delay_event = Clock.schedule_once(
                lambda _dt: self._show_ad_now(req, play_in_landscape=True),
                0.2,
            )
        else:
            self._show_ad_now(req, play_in_landscape=False)

        return True

    def cancel_for_screen(self, screen_name):
        self._cancel_show_delay()
        if self._active_request and self._active_request.get("screen_name") == screen_name:
            self._cancel_reward_animation()
            self._pending_reward_animation_amount = None
            if self._active_request.get("restore_orientation"):
                self._set_android_landscape_for_ad(False)
            self._restore_audio_after_ad()
            self._active_request = None

    def on_rewarded_video_ad_loaded(self):
        if self._discard_inflight_load or self._inflight_generation != self._load_generation:
            Logger.info(
                "RewardedAds: ignoring stale ad loaded (inflight=%d, current=%d, discard=%s)"
                % (self._inflight_generation, self._load_generation, self._discard_inflight_load)
            )
            return

        self._loaded = True
        self._loading = False
        self._cancel_scheduled_preload()
        Logger.info("RewardedAds: ad loaded on screen='%s'." % self._current_screen)
        self._notify_app("on_rewarded_ad_loaded")
        self._notify_app("sync_ad_button")
        self._notify_app("sync_rewarded_debug_widget")

    def on_rewarded_video_ad_opened(self):
        Logger.info("RewardedAds: ad opened.")
        self._app_paused = True
        self._duck_audio_for_ad()
        if self._active_request and self._active_request.get("restore_orientation"):
            self._set_android_landscape_for_ad(True, capture_previous=False)
            self._schedule_landscape_reinforcement()
        self._notify_app("sync_ad_button")
        self._notify_app("sync_rewarded_debug_widget")

    def on_rewarded_video_ad_started(self):
        Logger.info("RewardedAds: ad started.")
        self._app_paused = True
        self._duck_audio_for_ad()
        if self._active_request and self._active_request.get("restore_orientation"):
            self._set_android_landscape_for_ad(True, capture_previous=False)

    def on_rewarded_video_ad_completed(self):
        Logger.info("RewardedAds: ad completed.")
        self._earned_in_current = True

    def on_rewarded(self, reward_type, reward_amount):
        self._earned_in_current = True
        req = self._active_request
        if req and callable(req.get("on_reward")):
            callback = req["on_reward"]
            Clock.schedule_once(lambda _dt: callback(reward_type, reward_amount), 0)

    def on_rewarded_video_ad_closed(self):
        Logger.info("RewardedAds: ad closed -> scheduling next preload.")
        self._cancel_show_delay()
        req = self._active_request
        self._active_request = None
        earned = self._earned_in_current
        self._earned_in_current = False
        self._loaded = False
        self._loading = False
        self._discard_inflight_load = False

        if req and req.get("restore_orientation"):
            self._set_android_landscape_for_ad(False)

        self._restore_audio_after_ad()
        self._notify_app("on_rewarded_ad_closed")
        self._notify_app("sync_ad_button")
        self._notify_app("sync_rewarded_debug_widget")
        self._schedule_preload(self.PRELOAD_AFTER_CLOSE_DELAY, force=True)

        if earned:
            if self._app_paused or not self._window_focused:
                self._pending_reward_animation_amount = self.AD_REWARD_ANIMATION_AMOUNT
                Logger.info(
                    "RewardedAds: deferred reward animation +%d until resume/focus"
                    % self.AD_REWARD_ANIMATION_AMOUNT
                )
            else:
                self._schedule_reward_animation(self.AD_REWARD_ANIMATION_AMOUNT)

        if req and callable(req.get("on_closed")):
            callback = req["on_closed"]
            Clock.schedule_once(lambda _dt: callback(earned), 0)

    def on_rewarded_video_ad_failed_to_load(self, error_code):
        if self._discard_inflight_load or self._inflight_generation != self._load_generation:
            Logger.info(
                "RewardedAds: ignoring stale ad failed (inflight=%d, current=%d, discard=%s)"
                % (self._inflight_generation, self._load_generation, self._discard_inflight_load)
            )
            return

        self._cancel_show_delay()
        self._cancel_reward_animation()
        self._pending_reward_animation_amount = None
        Logger.warning(
            "RewardedAds: failed to load (code=%s) -> retry in %.1fs."
            % (error_code, self.RETRY_DELAY)
        )
        self._loaded = False
        self._loading = False
        if self._active_request and self._active_request.get("restore_orientation"):
            self._set_android_landscape_for_ad(False)
        self._restore_audio_after_ad()
        self._active_request = None
        self._earned_in_current = False
        self._notify_app("on_rewarded_ad_failed", error_code)
        self._notify_app("sync_ad_button")
        self._notify_app("sync_rewarded_debug_widget")
        self._schedule_preload(self.RETRY_DELAY, force=True)