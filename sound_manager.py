import os
from kivy.core.audio import SoundLoader
from kivy.clock import Clock
from kivy.utils import platform


class SoundManager:
    """Глобальный менеджер звука и вибрации для всего приложения"""
    _instance = None
    _sound = None
    _current_volume = 0.5
    _is_muted = False
    _target_volume = 0.5
    _fade_clock = None
    _is_vibration_enabled = True   # Флаг для вибрации
    _is_shutting_down = False      # Флаг: приложение завершается

    # Единые уровни громкости фоновой музыки (редактируй здесь)
    MENU_MUSIC_VOLUME = 0.3
    GAME_MUSIC_VOLUME = 0.05
    MAX_MUSIC_VOLUME = 1.0

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance


    def __init__(self):
        # Инициализация только один раз
        if not hasattr(self, '_initialized'):
            self._initialized = True
            self._vibrator = None
            self._current_volume = float(self.MENU_MUSIC_VOLUME)
            self._target_volume = float(self.MENU_MUSIC_VOLUME)
            self._init_vibrator()
            print("🔊 [SoundManager] Инициализация")

    def _init_vibrator(self):
        """Инициализация вибратора для Android"""
        if platform == 'android':
            try:
                from jnius import autoclass
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity
                self._vibrator = activity.getSystemService('vibrator')
                if self._vibrator is not None:
                    print("✅ [SoundManager] Вибратор инициализирован")
                else:
                    print("⚠️ [SoundManager] Вибратор не доступен")
            except Exception as e:
                print(f"⚠️ [SoundManager] Ошибка инициализации вибратора: {e}")
                self._vibrator = None
        else:
            print("📱 [SoundManager] Вибрация доступна только на Android")

    def initialize(self, sound_file="assets/sounds/background.ogg"):
        """Инициализация звука при старте приложения"""
        if self._sound:
            print("🔊 [SoundManager] Звук уже инициализирован")
            return

        if os.path.exists(sound_file):
            self._sound = SoundLoader.load(sound_file)
            if self._sound:
                self._sound.loop = True
                self._sound.volume = 0.0 if self._is_muted else self._current_volume
                print(f"🔊 [SoundManager] Фоновая музыка загружена: {sound_file}")
            else:
                print(f"❌ [SoundManager] Не удалось загрузить звук: {sound_file}")
        else:
            print(f"❌ [SoundManager] Файл не найден: {sound_file}")

    def play(self):
        """Начать воспроизведение (без сброса позиции, если уже играет)"""
        if self._is_shutting_down:
            print("🔊 [SoundManager] play() пропущен - приложение завершается")
            return

        if not self._sound:
            print("🔊 [SoundManager] Не могу запустить: sound_exists=False")
            return

        if self._is_muted:
            self._sound.volume = 0.0

        if self._sound.state != 'play':
            self._sound.play()
            print("🔊 [SoundManager] Воспроизведение запущено")
        else:
            print("🔊 [SoundManager] Звук уже играет")

    def pause(self):
        """Пауза"""
        if self._sound and self._sound.state == 'play':
            self._sound.stop()
            print("🔊 [SoundManager] Воспроизведение остановлено")

    def resume(self):
        """Продолжить"""
        print("🔊 [SoundManager] resume()")
        self.play()

    def stop(self):
        """Остановить"""
        if self._sound:
            self._sound.stop()
            if self._fade_clock:
                self._fade_clock.cancel()
                self._fade_clock = None
            print("🔊 [SoundManager] Звук остановлен")

    def hard_stop(self):
        """Жёсткая остановка звука без fade при выходе из приложения."""
        self._is_shutting_down = True

        if self._fade_clock:
            self._fade_clock.cancel()
            self._fade_clock = None

        if self._sound:
            try:
                self._sound.stop()
            except Exception:
                pass

        print("🔊 [SoundManager] hard_stop — звук выключен окончательно")

    def get_volume(self):
        """Получить текущую рабочую громкость"""
        return self._current_volume

    def set_volume(self, volume):
        """Установить рабочую громкость (0.0 - MAX_MUSIC_VOLUME)"""
        clamped = max(0.0, min(float(self.MAX_MUSIC_VOLUME), float(volume)))
        self._current_volume = clamped
        self._target_volume = clamped
        if self._sound and not self._is_muted:
            self._sound.volume = clamped
        print(f"🔊 [SoundManager] Установлена громкость: {self._current_volume}, is_muted={self._is_muted}")

    def set_menu_volume(self, duration=0.5):
        """Ставит/возвращает громкость меню, если звук не замучен."""
        menu_vol = max(0.0, min(float(self.MAX_MUSIC_VOLUME), float(self.MENU_MUSIC_VOLUME)))
        self._current_volume = menu_vol
        self._target_volume = menu_vol

        if self._is_muted or self._is_shutting_down or not self._sound:
            return

        if self._sound.state != 'play':
            self._sound.volume = 0.0
            self._sound.play()

        if duration and duration > 0:
            self._run_fade(menu_vol, duration=duration, respect_mute=True)
        else:
            if self._fade_clock:
                self._fade_clock.cancel()
                self._fade_clock = None
            self._sound.volume = menu_vol

    def set_game_volume(self, duration=1.0):
        """Приглушает музыку на игровом экране, если звук не замучен."""
        game_vol = max(0.0, min(float(self.MAX_MUSIC_VOLUME), float(self.GAME_MUSIC_VOLUME)))
        self._target_volume = game_vol

        if self._is_muted or self._is_shutting_down or not self._sound:
            return

        if self._sound.state != 'play':
            self._sound.volume = 0.0
            self._sound.play()

        if duration and duration > 0:
            self._run_fade(game_vol, duration=duration, respect_mute=True)
        else:
            if self._fade_clock:
                self._fade_clock.cancel()
                self._fade_clock = None
            self._sound.volume = game_vol

    def mute(self, fade_duration=0.15):
        """Приглушить фоновую музыку в 0 без остановки и выключить вибрацию"""
        self._is_muted = True
        self._is_vibration_enabled = False
        if self._sound:
            if self._sound.state != 'play' and not self._is_shutting_down:
                self._sound.volume = 0.0
                self._sound.play()
            if fade_duration and fade_duration > 0:
                self._run_fade(0.0, duration=fade_duration, respect_mute=False)
            else:
                if self._fade_clock:
                    self._fade_clock.cancel()
                    self._fade_clock = None
                self._sound.volume = 0.0
        print(
            f"🔊 [SoundManager] Звук и вибрация ВЫКЛЮЧЕНЫ (mute), "
            f"is_muted={self._is_muted}, vibration={self._is_vibration_enabled}"
        )

    def unmute(self, fade_duration=0.15):
        """Вернуть громкость фоновой музыки без перезапуска с начала и включить вибрацию"""
        if self._is_shutting_down:
            print("🔊 [SoundManager] unmute() пропущен - приложение завершается")
            return

        self._is_muted = False
        self._is_vibration_enabled = True
        fallback = float(self.MENU_MUSIC_VOLUME)
        target = self._current_volume if self._current_volume > 0 else fallback
        target = max(0.0, min(float(self.MAX_MUSIC_VOLUME), target))
        self._current_volume = target
        self._target_volume = target

        if self._sound:
            if self._sound.state != 'play':
                self._sound.volume = 0.0
                self._sound.play()
            if fade_duration and fade_duration > 0:
                self._run_fade(target, duration=fade_duration, respect_mute=True)
            else:
                if self._fade_clock:
                    self._fade_clock.cancel()
                    self._fade_clock = None
                self._sound.volume = target

        print(
            f"🔊 [SoundManager] Звук и вибрация ВКЛЮЧЕНЫ (unmute), "
            f"громкость={self._current_volume}, is_muted={self._is_muted}, vibration={self._is_vibration_enabled}"
        )

    def is_muted(self):
        """Проверка, выключен ли звук"""
        return self._is_muted

    @property
    def is_playing(self):
        return self._sound and self._sound.state == 'play'

    def _run_fade(self, target_volume, duration=0.5, callback=None, respect_mute=True):
        """Внутренний плавный fade громкости"""
        if self._is_shutting_down or not self._sound:
            if callback:
                callback()
            return

        if self._fade_clock:
            self._fade_clock.cancel()
            self._fade_clock = None

        target_volume = max(0.0, min(float(self.MAX_MUSIC_VOLUME), float(target_volume)))
        start_volume = float(self._sound.volume)
        step_count = max(1, int(duration * 20))
        step_duration = duration / step_count
        volume_step = (target_volume - start_volume) / step_count

        def update_volume(step):
            if self._is_shutting_down or not self._sound:
                self._fade_clock = None
                if callback:
                    callback()
                return

            if respect_mute and self._is_muted:
                self._sound.volume = 0.0
                self._fade_clock = None
                if callback:
                    callback()
                return

            if step <= step_count:
                new_volume = start_volume + volume_step * step
                self._sound.volume = max(0.0, min(float(self.MAX_MUSIC_VOLUME), new_volume))
                self._fade_clock = Clock.schedule_once(lambda dt: update_volume(step + 1), step_duration)
            else:
                if respect_mute and self._is_muted:
                    self._sound.volume = 0.0
                else:
                    self._sound.volume = target_volume
                self._fade_clock = None
                if callback:
                    callback()

        update_volume(1)

    def fade_to(self, target_volume, duration=1.0, callback=None):
        """Плавно изменяет громкость до target_volume за duration секунд."""
        if self._is_shutting_down:
            print("🔊 [SoundManager] fade_to пропущен - приложение завершается")
            if callback:
                callback()
            return

        clamped = max(0.0, min(float(self.MAX_MUSIC_VOLUME), float(target_volume)))
        self._target_volume = clamped
        print(f"🔊 [SoundManager] fade_to({target_volume}, {duration}) - is_muted={self._is_muted}")

        if self._is_muted:
            print("🔊 [SoundManager] fade_to пропущен - звук выключен")
            if callback:
                callback()
            return

        if not self._sound:
            print("🔊 [SoundManager] fade_to пропущен - звук не загружен")
            if callback:
                callback()
            return

        self._run_fade(clamped, duration=duration, callback=callback, respect_mute=True)

    def get_current_volume(self):
        """Возвращает целевую громкость"""
        return self._target_volume if hasattr(self, '_target_volume') else self._current_volume

    # ==================== МЕТОДЫ ВИБРАЦИИ ====================

    def set_vibration_enabled(self, enabled):
        """Включить/выключить вибрацию"""
        self._is_vibration_enabled = enabled
        print(f"📳 [SoundManager] Вибрация {'ВКЛЮЧЕНА' if enabled else 'ВЫКЛЮЧЕНА'}")

    def is_vibration_enabled(self):
        """Проверка, включена ли вибрация"""
        return self._is_vibration_enabled

    def vibrate(self, duration=0.05):
        """Воспроизводит вибрацию на Android"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        if platform == 'android' and self._vibrator is not None:
            try:
                self._vibrator.vibrate(int(duration * 1000))
                print(f"📳 [SoundManager] Вибрация {duration}с")
            except Exception as e:
                print(f"⚠️ [SoundManager] Ошибка вибрации: {e}")

    def vibrate_short(self):
        """Короткая вибрация (30 мс)"""
        self.vibrate(0.03)

    def vibrate_medium(self):
        """Средняя вибрация (60 мс)"""
        self.vibrate(0.06)

    def vibrate_long(self):
        """Длинная вибрация (120 мс)"""
        self.vibrate(0.12)

    def vibrate_pattern(self, pattern=None, repeat=-1):
        """Вибрация с паттерном"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        if platform == 'android' and self._vibrator is not None:
            try:
                if pattern:
                    pattern_ms = [int(p * 1000) for p in pattern]
                    self._vibrator.vibrate(pattern_ms, repeat)
                    print(f"📳 [SoundManager] Вибрация с паттерном: {pattern}")
            except Exception as e:
                print(f"⚠️ [SoundManager] Ошибка вибрации с паттерном: {e}")

    # ==================== МЕТОДЫ ДЛЯ ИГРЫ ====================

    def vibrate_glass_raise(self):
        """Вибрация при поднятии стакана (короткая, однократная)"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        self.vibrate_pattern([0.03, 0.02, 0.03], 0)
        print("📳 [SoundManager] Вибрация при поднятии стакана")

    def vibrate_glass_lower(self):
        """Вибрация при опускании стакана"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        self.vibrate_short()
        print("📳 [SoundManager] Вибрация при опускании стакана")

    def vibrate_full_charge(self):
        """Вибрация при достижении 100% заряда"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        self.vibrate_pattern([0.05, 0.03, 0.08, 0.03, 0.1], 0)
        print("📳 [SoundManager] Вибрация при достижении 100% заряда")

    def vibrate_dice_switch(self):
        """Вибрация при анимации перехода кубиков (1<->2)"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        self.vibrate_medium()
        print("📳 [SoundManager] Вибрация при переходе кубиков")

    def vibrate_dice_appear(self):
        """Вибрация при появлении кубиков"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        self.vibrate_pattern([0.02, 0.02, 0.03], 0)
        print("📳 [SoundManager] Вибрация при появлении кубиков")

    def vibrate_dice_disappear(self):
        """Вибрация при исчезновении кубиков"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        self.vibrate_short()
        print("📳 [SoundManager] Вибрация при исчезновении кубиков")

    def vibrate_dice_roll(self):
        """Вибрация при броске кубиков"""
        if self._is_muted or not self._is_vibration_enabled:
            return
        self.vibrate_pattern([0.02, 0.02, 0.02, 0.02, 0.02], 0)
        print("📳 [SoundManager] Вибрация при броске кубиков")

    def cancel_vibration(self):
        """Отменить текущую вибрацию"""
        if platform == 'android' and self._vibrator is not None:
            try:
                self._vibrator.cancel()
                print("📳 [SoundManager] Вибрация отменена")
            except Exception as e:
                print(f"⚠️ [SoundManager] Ошибка отмены вибрации: {e}")