import 'dart:typed_data';

enum EngineKind { app, server }

class AsrCallbacks {
  final void Function()? onReady;
  final void Function(String text)? onPartial;
  final void Function(String text, double ms)? onSegment;
  final void Function(String text, double ms)? onFinal;
  final void Function(String message)? onError;

  const AsrCallbacks({
    this.onReady,
    this.onPartial,
    this.onSegment,
    this.onFinal,
    this.onError,
  });
}

class AsrResult {
  final String text;
  final double firstMs;
  final double totalMs;
  final double audioMs;
  final int bytes;
  final String engine;

  const AsrResult({
    required this.text,
    required this.firstMs,
    required this.totalMs,
    required this.audioMs,
    required this.bytes,
    required this.engine,
  });
}

class TtsResult {
  final double firstMs;
  final double totalMs;
  final double audioMs;
  final int bytes;
  final String engine;

  const TtsResult({
    required this.firstMs,
    required this.totalMs,
    required this.audioMs,
    required this.bytes,
    required this.engine,
  });
}

abstract class SpeechEngine {
  EngineKind get kind;
  String get name;

  Future<bool> isAvailable();
  Future<bool> isTtsAvailable() => isAvailable();
  bool get supportsPcmInput;

  Future<void> startAsr({required AsrCallbacks callbacks});
  Future<void> feedPcm(Uint8List frame);
  Future<AsrResult> stopAsr();

  Future<TtsResult> speak(String text, {double rate = 1.0});
  Future<void> stopSpeak();
  Future<void> dispose();
}
