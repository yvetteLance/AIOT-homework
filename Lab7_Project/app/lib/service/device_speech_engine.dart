import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:speech_to_text/speech_to_text.dart' as stt;
import '../common/config.dart';
import '../common/logger.dart';
import 'speech_engine.dart';

class DeviceSpeechEngine implements SpeechEngine {
  final stt.SpeechToText _stt = stt.SpeechToText();
  final FlutterTts _tts = FlutterTts();

  bool _sttInitialized = false;
  DateTime? _asrStart;
  double _asrFirstMs = -1;
  String _lastText = '';
  AsrCallbacks? _callbacks;

  @override
  EngineKind get kind => EngineKind.app;

  @override
  String get name => '端侧系统语音';

  @override
  bool get supportsPcmInput => false;

  @override
  Future<bool> isAvailable() async {
    // 指南第 4 页：桌面端与无系统语音插件的环境无端侧 ASR，探测不可用并自动回退
    if (!kIsWeb &&
        (defaultTargetPlatform == TargetPlatform.windows ||
            defaultTargetPlatform == TargetPlatform.linux)) {
      AppLogger.instance.log('DeviceASR', '平台 ${AppConfig.currentPlatform} 不支持 speech_to_text，返回不可用');
      return false;
    }
    try {
      if (!_sttInitialized) {
        _sttInitialized = await _stt.initialize(
          onError: (e) => AppLogger.instance.log('DeviceASR', 'stt err: ${e.errorMsg}'),
        );
      }
      return _sttInitialized;
    } catch (e) {
      AppLogger.instance.log('DeviceASR', 'isAvailable=false ($e)');
      return false;
    }
  }

  @override
  Future<bool> isTtsAvailable() async {
    if (kIsWeb || defaultTargetPlatform == TargetPlatform.linux) {
      AppLogger.instance.log('DeviceTTS', '平台 ${AppConfig.currentPlatform} 离线系统 TTS 受限，返回不可用');
      return false;
    }
    try {
      final langs = await _tts.getLanguages;
      final ok = langs is List && langs.isNotEmpty;
      AppLogger.instance.log('DeviceTTS', 'isTtsAvailable=$ok (voices/langs=${langs is List ? langs.length : 0})');
      return ok;
    } catch (e) {
      AppLogger.instance.log('DeviceTTS', 'isTtsAvailable=false ($e)');
      return false;
    }
  }

  @override
  Future<void> startAsr({required AsrCallbacks callbacks}) async {
    final ok = await isAvailable();
    if (!ok) {
      throw Exception('端侧系统 ASR 在 ${AppConfig.currentPlatform} 上不可用');
    }
    _callbacks = callbacks;
    _asrStart = DateTime.now();
    _asrFirstMs = -1;
    _lastText = '';
    callbacks.onReady?.call();

    await _stt.listen(
      onResult: (res) {
        final txt = res.recognizedWords.trim();
        if (txt.isNotEmpty && _asrFirstMs < 0) {
          _asrFirstMs = DateTime.now().difference(_asrStart!).inMilliseconds.toDouble();
        }
        _lastText = txt;
        if (res.finalResult) {
          final tot = DateTime.now().difference(_asrStart!).inMilliseconds.toDouble();
          callbacks.onFinal?.call(txt, tot);
        } else {
          callbacks.onPartial?.call(txt);
        }
      },
      listenOptions: stt.SpeechListenOptions(
        listenMode: stt.ListenMode.dictation,
        partialResults: true,
        localeId: 'zh_CN',
      ),
    );
  }

  @override
  Future<void> feedPcm(Uint8List frame) async {
    // 端侧 speech_to_text 直接读系统麦克风，不接收外部 PCM
  }

  @override
  Future<AsrResult> stopAsr() async {
    try {
      await _stt.stop();
    } catch (_) {}
    final total = _asrStart == null
        ? 0.0
        : DateTime.now().difference(_asrStart!).inMilliseconds.toDouble();
    final first = _asrFirstMs >= 0 ? _asrFirstMs : total;
    _callbacks?.onFinal?.call(_lastText, total);
    return AsrResult(
      text: _lastText,
      firstMs: first,
      totalMs: total,
      audioMs: 0,
      bytes: 0,
      engine: 'app',
    );
  }

  @override
  Future<TtsResult> speak(String text, {double rate = 1.0}) async {
    final t0 = DateTime.now();
    double firstMs = -1;
    final comp = Completer<void>();

    try {
      await _tts.setLanguage('zh-CN');
      await _tts.setSpeechRate((0.5 * rate).clamp(0.2, 1.0));
      await _tts.awaitSpeakCompletion(true);
      _tts.setStartHandler(() {
        if (firstMs < 0) {
          firstMs = DateTime.now().difference(t0).inMilliseconds.toDouble();
        }
      });
      _tts.setCompletionHandler(() {
        if (!comp.isCompleted) comp.complete();
      });
      _tts.setErrorHandler((msg) {
        if (!comp.isCompleted) comp.completeError(Exception('$msg'));
      });

      await _tts.speak(text);
      if (!comp.isCompleted) {
        await comp.future.timeout(const Duration(seconds: 25), onTimeout: () {});
      }
      final totalMs = DateTime.now().difference(t0).inMilliseconds.toDouble();
      return TtsResult(
        firstMs: firstMs >= 0 ? firstMs : totalMs,
        totalMs: totalMs,
        audioMs: 0,
        bytes: 0,
        engine: 'app',
      );
    } catch (e) {
      throw Exception('端侧 TTS 失败: $e');
    }
  }

  @override
  Future<void> stopSpeak() async {
    try {
      await _tts.stop();
    } catch (_) {}
  }

  @override
  Future<void> dispose() async {
    await stopSpeak();
  }
}
