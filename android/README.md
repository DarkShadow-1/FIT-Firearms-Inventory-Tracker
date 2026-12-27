# FIT on Android

The Android app runs the same FIT code as the other editions, entirely on the tablet: FIT's own
server starts inside the app on 127.0.0.1 and the app shows it full screen. The database is
encrypted with SQLCipher (AES-256) and photos and documents are encrypted, as in the desktop apps.

- `build-wheels.sh` – builds FIT's compiled Python libraries for Android (cffi, argon2-cffi-bindings,
  cryptography, Pillow, pi-heif, pydantic-core, sqlcipher3) with cibuildwheel (`build-rust-wheel.sh`
  for the Rust ones); OpenSSL, libffi, zlib, libjpeg-turbo, libwebp, libde265 and libheif are built in
  statically.
- `app/` – the Android app (Chaquopy, Python 3.13):
  - `MainActivity.java` – the full-screen view, file picker (with the camera for photos), downloads
  - `Host.java` – Save / folder dialogs, Android printing, the PDF engine (`android/print/FitPdfWriter.java`)
  - `SecretBox.java` – FIT's keys sealed with an Android Keystore key
  - `CaptureProvider.java` – camera photos go to FIT's private cache, never the Gallery
  - `fit_android.py` – starts FIT, and answers the pages' Save / Export / Print / folder buttons
    (the same `window.pywebview.api` bridge the desktop apps use)
- `emulator_test.sh` – runs FIT's full self-test inside the app in an Android emulator.
- `fit-test.keystore` – signs every *test* build ("FIT (test)", app id `com.darkshadow1.fit.test`) with the
  same key, so each one installs over the last and keeps its data. Releases (`com.darkshadow1.fit`) are
  signed with FIT's private release key, kept only in the repository secrets `ANDROID_RELEASE_KEYSTORE`
  (base64) and `ANDROID_RELEASE_PASSWORD`. Keep a copy of that key safe: Android only accepts an update
  signed with the same key.
- GitHub workflow: `.github/workflows/android.yml`, called by `desktop.yml`, which publishes
  `FIT-<version>-android.apk` with the other editions.

Backups go to the tablet's **Documents/FIT Backups** folder, so they survive uninstalling the app.
