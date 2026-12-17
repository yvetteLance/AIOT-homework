import 'package:flutter/foundation.dart';

class AppConfig {
  static const String keyServerBase = 'lab7_server_base';
  static const String keyAsrKind = 'lab7_asr_kind';
  static const String keyTtsKind = 'lab7_tts_kind';
  static const String keyTtsRate = 'lab7_tts_rate';
  static const String keyUploadAudio = 'lab7_upload_audio';

  static const String defaultServerBase = 'http://127.0.0.1:8776';
  static const int sampleRate = 16000;
  static const int frameBytes = 640; // 20 ms @ 16kHz s16le mono
  static const String deviceName = 'flutter-app';

  static String get currentPlatform {
    if (kIsWeb) return 'web';
    switch (defaultTargetPlatform) {
      case TargetPlatform.android:
        return 'android';
      case TargetPlatform.iOS:
        return 'ios';
      case TargetPlatform.windows:
        return 'windows';
      case TargetPlatform.macOS:
        return 'macos';
      case TargetPlatform.linux:
        return 'linux';
      case TargetPlatform.fuchsia:
        return 'fuchsia';
    }
  }
}
