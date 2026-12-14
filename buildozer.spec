[app]

title = Almighty Random
package.name = almightyrandom
package.domain = org.almighty
source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,ttf,wav,ogg,mp3,json,glsl,txt,zip,aar
source.include_patterns = assets/*, screens/*, components/*, locales/*, libs/*.aar
source.exclude_dirs = .buildozer,.venv,__pycache__,bin
version = 1.0.1
orientation = portrait

# ========== ИКОНКА ПРИЛОЖЕНИЯ ==========
icon.filename = assets/app_icon.png

# ========== ЗАВИСИМОСТИ (без внешнего KivMob — используется локальный AAR) ==========
requirements = python3,kivy==2.3.0,requests,numpy,chardet,charset_normalizer,pillow,android,sdl2,pyjnius,plyer

# ========== РАЗРЕШЕНИЯ ==========
android.permissions = INTERNET, ACCESS_NETWORK_STATE, WRITE_EXTERNAL_STORAGE, READ_EXTERNAL_STORAGE, VIBRATE, CAMERA, FLASHLIGHT

android.api = 35
android.minapi = 23
android.ndk = 25b
android.ndk_api = 23
android.accept_sdk_license = True
android.enable_androidx = True

# ========== СБОРКА AAB И ПОДПИСЬ ==========
android.release_artifact = aab
android.keystore = almighty_random_release.keystore
android.keystore_alias = almighty_random_key

# ========== ИСПОЛЬЗОВАНИЕ ЛОКАЛЬНОГО .AAR ==========
# Стандартный SDL2 bootstrap (внутри собирает через Gradle)
android.bootstrap = sdl2

# Подключаем локальный .aar
android.add_aars = libs/kivmob-android-bridge-release.aar

# КЛЮЧЕВОЕ: flatDir, чтобы Gradle искал .aar в папке libs
android.add_gradle_repositories = flatDir { dirs 'libs' }

# ========== KIVMOB / ADMOB ==========
android.gradle_dependencies = com.google.android.gms:play-services-ads:25.2.0
android.meta_data = com.google.android.gms.ads.APPLICATION_ID=ca-app-pub-3940256099942544~3347511713

[buildozer]
log_level = 2
warn_on_root = 1