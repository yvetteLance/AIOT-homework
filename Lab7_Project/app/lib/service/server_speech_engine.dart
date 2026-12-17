import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'package:web_socket_channel/web_socket_channel.dart';
import '../common/config.dart';
import '../common/logger.dart';
import 'api_client.dart';
import 'audio_player.dart';
import 'speech_engine.dart';

class ServerSpeechEngine implements SpeechEngine {
  final PcmPlayer _player = PcmPlayer();
  WebSocketChannel? _ch;
  StreamSubscription? _sub;
  Completer<AsrResult>? _finalComp;
  DateTime? _t0;
  double _firstMs = -1;
  int _txBytes = 0;

  @override
  EngineKind get kind => EngineKind.server;

  @override
  String get name => '服务器端 (lab6)';

  @override
  bool get supportsPcmInput => true;

  @override
  Future<bool> isAvailable() async {
    try {
      final h = await ApiClient.health();
      return h.ok;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<bool> isTtsAvailable() => isAvailable();

  @override
  Future<void> startAsr({required AsrCallbacks callbacks}) async {
    _t0 = DateTime.now();
    _firstMs = -1;
    _txBytes = 0;
    _finalComp = Completer<AsrResult>();

    final uri = Uri.parse(ApiClient.wsAsrUrl);
    _ch = WebSocketChannel.connect(uri);
    await _ch!.ready;

    _sub = _ch!.stream.listen(
      (raw) {
        if (raw is! String) return;
        final ev = jsonDecode(raw) as Map<String, dynamic>;
        final type = ev['type'];
        if (type == 'ready') {
          callbacks.onReady?.call();
        } else if (type == 'partial') {
          final txt = '${ev['text'] ?? ''}'.trim();
          if (txt.isNotEmpty && _firstMs < 0) {
            _firstMs = DateTime.now().difference(_t0!).inMilliseconds.toDouble();
          }
          callbacks.onPartial?.call(txt);
        } else if (type == 'segment') {
          final txt = '${ev['text'] ?? ''}'.trim();
          final ms = (ev['ms'] as num?)?.toDouble() ?? 0;
          if (txt.isNotEmpty && _firstMs < 0) _firstMs = ms;
          callbacks.onSegment?.call(txt, ms);
        } else if (type == 'final') {
          final txt = '${ev['text'] ?? ''}'.trim();
          final tot = (ev['ms'] as num?)?.toDouble() ??
              DateTime.now().difference(_t0!).inMilliseconds.toDouble();
          final audioMs = (ev['audio_ms'] as num?)?.toDouble() ?? 0;
          final bytes = (ev['bytes'] as num?)?.toInt() ?? _txBytes;
          if (_firstMs < 0) _firstMs = tot;
          callbacks.onFinal?.call(txt, tot);
          if (!(_finalComp?.isCompleted ?? true)) {
            _finalComp!.complete(AsrResult(
              text: txt,
              firstMs: _firstMs,
              totalMs: tot,
              audioMs: audioMs,
              bytes: bytes,
              engine: 'server',
            ));
          }
        } else if (type == 'error') {
          callbacks.onError?.call('${ev['message'] ?? 'WS error'}');
        }
      },
      onError: (e) {
        AppLogger.instance.log('ServerASR', 'WS error: $e');
        if (!(_finalComp?.isCompleted ?? true)) {
          _finalComp!.completeError(e);
        }
      },
    );

    _ch!.sink.add(jsonEncode({'type': 'start', 'sample_rate': AppConfig.sampleRate}));
  }

  @override
  Future<void> feedPcm(Uint8List frame) async {
    if (_ch == null || frame.isEmpty) return;
    _txBytes += frame.length;
    _ch!.sink.add(frame);
  }

  @override
  Future<AsrResult> stopAsr() async {
    if (_ch == null) {
      return const AsrResult(text: '', firstMs: 0, totalMs: 0, audioMs: 0, bytes: 0, engine: 'server');
    }
    _ch!.sink.add(jsonEncode({'type': 'stop'}));
    try {
      return await _finalComp!.future.timeout(const Duration(seconds: 15));
    } finally {
      await _sub?.cancel();
      await _ch?.sink.close();
      _ch = null;
      _sub = null;
    }
  }

  @override
  Future<TtsResult> speak(String text, {double rate = 1.0}) async {
    final t0 = DateTime.now();
    final resp = await ApiClient.ttsRaw(text, rate: rate);
    final firstMs = double.tryParse(resp.headers['x-tts-first-ms'] ?? '') ?? 0;
    final audioMs = double.tryParse(resp.headers['x-audio-ms'] ?? '') ?? 0;
    final pcm = resp.bodyBytes;
    await _player.playPcm(pcm);
    final totalMs = DateTime.now().difference(t0).inMilliseconds.toDouble();
    return TtsResult(
      firstMs: firstMs,
      totalMs: totalMs,
      audioMs: audioMs,
      bytes: pcm.length,
      engine: 'server',
    );
  }

  @override
  Future<void> stopSpeak() => _player.stop();

  @override
  Future<void> dispose() => _player.dispose();
}
