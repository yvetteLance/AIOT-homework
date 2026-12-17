import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../common/config.dart';
import '../common/logger.dart';
import 'api_client.dart';
import 'device_speech_engine.dart';
import 'server_speech_engine.dart';
import 'speech_engine.dart';

class EngineManager extends ChangeNotifier {
  static final EngineManager instance = EngineManager._();
  EngineManager._();

  final DeviceSpeechEngine appEngine = DeviceSpeechEngine();
  final ServerSpeechEngine serverEngine = ServerSpeechEngine();

  EngineKind _asrKind = EngineKind.server;
  EngineKind _ttsKind = EngineKind.server;
  double _ttsRate = 1.0;
  bool _uploadAudio = true;
  String? _fallbackBanner;
  bool _initialized = false;

  EngineKind get asrKind => _asrKind;
  EngineKind get ttsKind => _ttsKind;
  double get ttsRate => _ttsRate;
  bool get uploadAudio => _uploadAudio;
  String? get fallbackBanner => _fallbackBanner;

  SpeechEngine get currentAsr => _asrKind == EngineKind.app ? appEngine : serverEngine;
  SpeechEngine get currentTts => _ttsKind == EngineKind.app ? appEngine : serverEngine;

  Future<void> init() async {
    if (_initialized) return;
    final prefs = await SharedPreferences.getInstance();
    ApiClient.baseUrl = prefs.getString(AppConfig.keyServerBase) ?? AppConfig.defaultServerBase;
    _asrKind = prefs.getString(AppConfig.keyAsrKind) == 'app' ? EngineKind.app : EngineKind.server;
    _ttsKind = prefs.getString(AppConfig.keyTtsKind) == 'app' ? EngineKind.app : EngineKind.server;
    _ttsRate = prefs.getDouble(AppConfig.keyTtsRate) ?? 1.0;
    _uploadAudio = prefs.getBool(AppConfig.keyUploadAudio) ?? true;

    // 探测持久化的端侧设置是否仍在当前平台可用
    if (_asrKind == EngineKind.app && !(await appEngine.isAvailable())) {
      await _fallbackToServer(isAsr: true);
    }
    if (_ttsKind == EngineKind.app && !(await appEngine.isTtsAvailable())) {
      await _fallbackToServer(isAsr: false);
    }
    _initialized = true;
    AppLogger.instance.log(
      'EngineManager',
      'init(${AppConfig.currentPlatform}): base=${ApiClient.baseUrl} asr=${_asrKind.name} tts=${_ttsKind.name}',
    );
    notifyListeners();
  }

  Future<void> _fallbackToServer({required bool isAsr}) async {
    final prefs = await SharedPreferences.getInstance();
    if (isAsr) {
      _asrKind = EngineKind.server;
      await prefs.setString(AppConfig.keyAsrKind, 'server');
      _fallbackBanner = '端侧系统 ASR 在 ${AppConfig.currentPlatform} 不可用，已自动回退到服务器端';
    } else {
      _ttsKind = EngineKind.server;
      await prefs.setString(AppConfig.keyTtsKind, 'server');
      _fallbackBanner = '端侧系统 TTS 在 ${AppConfig.currentPlatform} 不可用，已自动回退到服务器端';
    }
    AppLogger.instance.log('EngineManager', _fallbackBanner!);
  }

  Future<EngineKind> selectAsr(EngineKind kind) async {
    _fallbackBanner = null;
    final prefs = await SharedPreferences.getInstance();
    if (kind == EngineKind.app) {
      final ok = await appEngine.isAvailable();
      if (!ok) {
        await _fallbackToServer(isAsr: true);
        notifyListeners();
        return EngineKind.server;
      }
    }
    _asrKind = kind;
    await prefs.setString(AppConfig.keyAsrKind, kind.name);
    AppLogger.instance.log('EngineManager', '切换 ASR -> ${kind.name}');
    notifyListeners();
    return kind;
  }

  Future<EngineKind> selectTts(EngineKind kind) async {
    _fallbackBanner = null;
    final prefs = await SharedPreferences.getInstance();
    if (kind == EngineKind.app) {
      final ok = await appEngine.isTtsAvailable();
      if (!ok) {
        await _fallbackToServer(isAsr: false);
        notifyListeners();
        return EngineKind.server;
      }
    }
    _ttsKind = kind;
    await prefs.setString(AppConfig.keyTtsKind, kind.name);
    AppLogger.instance.log('EngineManager', '切换 TTS -> ${kind.name}');
    notifyListeners();
    return kind;
  }

  Future<void> setServerBase(String url) async {
    final clean = url.trim();
    if (clean.isEmpty) return;
    ApiClient.baseUrl = clean;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(AppConfig.keyServerBase, clean);
    AppLogger.instance.log('EngineManager', '保存服务器地址: $clean');
    notifyListeners();
  }

  Future<void> setTtsRate(double rate) async {
    _ttsRate = rate;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble(AppConfig.keyTtsRate, rate);
    notifyListeners();
  }

  Future<void> setUploadAudio(bool upload) async {
    _uploadAudio = upload;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(AppConfig.keyUploadAudio, upload);
    AppLogger.instance.log('EngineManager', '上传音频隐私开关=$upload');
    notifyListeners();
  }

  void dismissBanner() {
    _fallbackBanner = null;
    notifyListeners();
  }
}
