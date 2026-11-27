from kivy.clock import Clock
from kivy.logger import Logger
from kivy.utils import platform

if platform == "android":
    from android.runnable import run_on_ui_thread
    from jnius import PythonJavaClass, autoclass, cast
else:
    def run_on_ui_thread(func):
        return func


class TestIds:
    APP = "ca-app-pub-3940256099942544~3347511713"
    BANNER = "ca-app-pub-3940256099942544/6300978111"
    INTERSTITIAL = "ca-app-pub-3940256099942544/1033173712"
    REWARDED = "ca-app-pub-3940256099942544/5224354917"


class BannerListenerInterface:
    def on_banner_loaded(self):
        pass

    def on_banner_failed(self, message, error_code):
        pass


if platform == "android":
    class _AndroidBannerListener(PythonJavaClass):
        __javainterfaces__ = ["org/kivmob/kivmob/KivMobBannerListener"]
        __javacontext__ = "app"

        def __init__(self, callback):
            super().__init__()
            self._callback = callback

        def onBannerLoaded(self):
            cb = self._callback
            if cb and hasattr(cb, "on_banner_loaded"):
                Clock.schedule_once(lambda dt: cb.on_banner_loaded(), 0)

        def onBannerFailed(self, error):
            msg = str(error) if error is not None else "Unknown error"
            cb = self._callback
            if cb and hasattr(cb, "on_banner_failed"):
                Clock.schedule_once(lambda dt, m=msg: cb.on_banner_failed(m, -1), 0)
else:
    class _AndroidBannerListener:
        def __init__(self, callback):
            self._callback = callback


class KivMob:
    def __init__(self, app_id):
        self.app_id = app_id
        self._banner_unit_id = None
        self._top_pos = False
        self._listener_iface = None
        self._java_listener = None
        self._bridge = None
        self._ad_view = None
        self._added_to_layout = False

        if platform == "android":
            self._init_android()

    @run_on_ui_thread
    def _init_android(self):
        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            MobileAds = autoclass("com.google.android.gms.ads.MobileAds")
            KivMobAdsBridge = autoclass("org.kivmob.kivmob.KivMobAdsBridge")

            activity = PythonActivity.mActivity
            MobileAds.initialize(activity)
            self._bridge = KivMobAdsBridge()
            Logger.info("[KIVMOB_BRIDGE] MobileAds и KivMobAdsBridge инициализированы")
        except Exception as e:
            Logger.error(f"[KIVMOB_BRIDGE] Ошибка инициализации: {e}")

    def new_banner(self, unit_id, top_pos=False):
        self._banner_unit_id = unit_id
        self._top_pos = bool(top_pos)
        if platform == "android":
            self._create_banner_view()

    @run_on_ui_thread
    def _create_banner_view(self):
        try:
            if not self._banner_unit_id:
                return

            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            AdView = autoclass("com.google.android.gms.ads.AdView")
            AdSize = autoclass("com.google.android.gms.ads.AdSize")
            ViewGroup = autoclass("android.view.ViewGroup")
            View = autoclass("android.view.View")
            Gravity = autoclass("android.view.Gravity")
            FrameLayoutLayoutParams = autoclass("android.widget.FrameLayout$LayoutParams")

            activity = PythonActivity.mActivity
            ad_view = AdView(activity)
            ad_view.setAdUnitId(self._banner_unit_id)
            ad_view.setAdSize(AdSize.BANNER)
            ad_view.setVisibility(View.GONE)

            lp = FrameLayoutLayoutParams(
                FrameLayoutLayoutParams.WRAP_CONTENT,
                FrameLayoutLayoutParams.WRAP_CONTENT,
                Gravity.TOP | Gravity.CENTER_HORIZONTAL if self._top_pos else Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL,
            )

            root_view = activity.getWindow().getDecorView().findViewById(0x01020002)  # android.R.id.content
            if root_view is not None and not self._added_to_layout:
                root_view.addView(ad_view, lp)
                self._added_to_layout = True

            self._ad_view = ad_view
            self._attach_listener_locked()
            Logger.info("[KIVMOB_BRIDGE] AdView создан и добавлен в layout")
        except Exception as e:
            Logger.error(f"[KIVMOB_BRIDGE] Ошибка создания баннера: {e}")
            if self._listener_iface:
                Clock.schedule_once(lambda dt, err=str(e): self._listener_iface.on_banner_failed(err, -1), 0)

    def set_banner_ad_listener(self, listener):
        self._listener_iface = listener
        if platform == "android":
            self._bind_listener_ui()

    @run_on_ui_thread
    def _bind_listener_ui(self):
        self._attach_listener_locked()

    def _attach_listener_locked(self):
        if self._bridge is None or self._ad_view is None or self._listener_iface is None:
            return
        try:
            self._java_listener = _AndroidBannerListener(self._listener_iface)
            self._bridge.setBannerListener(self._ad_view, self._java_listener)
            Logger.info("[KIVMOB_BRIDGE] KivMobBannerListener привязан")
        except Exception as e:
            Logger.error(f"[KIVMOB_BRIDGE] Ошибка привязки listener: {e}")

    @run_on_ui_thread
    def request_banner(self):
        try:
            if self._ad_view is None:
                self._create_banner_view()
            if self._ad_view is None:
                return
            AdRequestBuilder = autoclass("com.google.android.gms.ads.AdRequest$Builder")
            request = AdRequestBuilder().build()
            self._ad_view.loadAd(request)
            Logger.info("[KIVMOB_BRIDGE] Запрос баннера отправлен")
        except Exception as e:
            Logger.error(f"[KIVMOB_BRIDGE] Ошибка запроса баннера: {e}")

    @run_on_ui_thread
    def show_banner(self):
        try:
            if self._ad_view is not None:
                View = autoclass("android.view.View")
                self._ad_view.setVisibility(View.VISIBLE)
                self._ad_view.bringToFront()
        except Exception as e:
            Logger.warning(f"[KIVMOB_BRIDGE] Ошибка показа баннера: {e}")

    @run_on_ui_thread
    def hide_banner(self):
        try:
            if self._ad_view is not None:
                View = autoclass("android.view.View")
                self._ad_view.setVisibility(View.GONE)
        except Exception as e:
            Logger.warning(f"[KIVMOB_BRIDGE] Ошибка скрытия баннера: {e}")