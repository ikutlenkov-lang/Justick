# Justick AI Android — migration scaffold v0.1

This is the first Android-native migration layer based on the Windows source archive
`Justick_AI_Lite_v0.31_source.zip`.

## Included in this scaffold
- Compact Jetpack Compose Android shell.
- First-launch automatic model download with a visible cancel action.
- Resumable partial downloads for the Qwen3 0.6B GGUF and Vosk Russian small model.
- Private app storage for model files.
- Safe ZIP extraction for the Vosk model.
- File picker entry point and browser-based web-search entry point.

## Important: current stage
This is **not yet a feature-complete APK**. The native llama.cpp Android inference bridge is not connected in this scaffold, so the chat screen currently displays a development status instead of generating Qwen answers. Vosk assets are downloaded, but the microphone capture/recognition UI is the next integration step. Chat persistence and full document extraction also remain to be ported.

## Why this is a native port
The v0.31 desktop app uses Tkinter, Windows process launching, Windows paths, `sounddevice`, and `llama-server.exe`. Those components cannot be packaged unchanged for Android. The Android target uses Kotlin/Compose, app-private storage, Android's document picker and runtime permission model, plus an Android-compatible llama.cpp native library.

## Build
Open this folder in Android Studio (JDK 17, Android SDK 35). Or use the repository's Android APK GitHub Actions workflow.

## Model downloads
- Qwen3 0.6B Q4_K_M: approximately 397 MB, GGUF.
- Vosk small Russian: approximately 45 MB compressed.
Downloads start automatically on first launch. The user can cancel and resume later. Models are stored under the app's private `files/models` directory and are not bundled into the APK.
