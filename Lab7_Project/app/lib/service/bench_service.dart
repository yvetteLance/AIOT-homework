import 'dart:typed_data';
import '../common/config.dart';
import '../common/logger.dart';
import '../common/wav.dart';
import '../model/types.dart';
import 'api_client.dart';
import 'audio_recorder.dart';
import 'engine_manager.dart';
import 'speech_engine.dart';

class BenchComparePair {
  final String itemId;
  final String refText;
  final AsrResult? appAsr;
  final AsrResult? serverAsr;
  final double? appCer;
  final double? serverCer;
  final String note;

  BenchComparePair({
    required this.itemId,
    required this.refText,
    this.appAsr,
    this.serverAsr,
    this.appCer,
    this.serverCer,
    this.note = '',
  });
}

class BenchService {
  final PcmRecorder _rec = PcmRecorder();

  Future<List<CorpusItem>> loadCorpus() => ApiClient.benchCorpus();

  Future<void> startReadCompare({required void Function(String partial) onPartial}) async {
    final em = EngineManager.instance;
    final appOk = await em.appEngine.isAvailable();
    if (!appOk) {
      throw Exception('当前平台（${AppConfig.currentPlatform}）端侧 ASR 不可用，请使用「仅服务端跑语料」或换移动真机');
    }
    await em.appEngine.startAsr(callbacks: AsrCallbacks(onPartial: onPartial));
    await _rec.start((frame) {
      em.appEngine.feedPcm(frame);
    });
  }

  Future<BenchComparePair> stopReadCompare({
    required String itemId,
    required String refText,
  }) async {
    final em = EngineManager.instance;
    final appRes = await em.appEngine.stopAsr();
    final pcm = await _rec.stop();
    final wav = WavUtil.pcmToWav(pcm);
    final t0 = DateTime.now();
    final srvJson = await ApiClient.asrOnce(wav);
    final srvTot = DateTime.now().difference(t0).inMilliseconds.toDouble();
    final srvRes = AsrResult(
      text: '${srvJson['text'] ?? ''}',
      firstMs: (srvJson['ms'] as num?)?.toDouble() ?? 0,
      totalMs: srvTot,
      audioMs: (srvJson['audio_ms'] as num?)?.toDouble() ?? 0,
      bytes: wav.length,
      engine: 'server',
    );

    final aSub = await ApiClient.submitBench({
      'device': AppConfig.deviceName,
      'platform': AppConfig.currentPlatform,
      'engine': 'app',
      'kind': 'asr',
      'item_id': itemId,
      'ref_text': refText,
      'text': appRes.text,
      'first_ms': appRes.firstMs,
      'total_ms': appRes.totalMs,
      'audio_ms': srvRes.audioMs,
      'bytes': 0,
      'notes': '朗读对比（端侧同时录音）',
    });
    final sSub = await ApiClient.submitBench({
      'device': AppConfig.deviceName,
      'platform': AppConfig.currentPlatform,
      'engine': 'server',
      'kind': 'asr',
      'item_id': itemId,
      'ref_text': refText,
      'text': srvRes.text,
      'first_ms': srvRes.firstMs,
      'total_ms': srvRes.totalMs,
      'audio_ms': srvRes.audioMs,
      'bytes': wav.length,
      'notes': '同段录音回传服务器',
    });
    return BenchComparePair(
      itemId: itemId,
      refText: refText,
      appAsr: appRes,
      serverAsr: srvRes,
      appCer: (aSub['cer'] as num?)?.toDouble(),
      serverCer: (sSub['cer'] as num?)?.toDouble(),
    );
  }

  /// 仅服务端跑语料（下载内置 WAV 并逐条评测并提交 bench_runs）
  Future<List<BenchRunItem>> runServerCorpus({
    void Function(int done, int total, String status)? onProgress,
  }) async {
    final corpus = await loadCorpus();
    for (int i = 0; i < corpus.length; i++) {
      final item = corpus[i];
      onProgress?.call(i, corpus.length, 'ASR 评测 ${item.id}...');
      final Uint8List wav = await ApiClient.downloadCorpusWav(item.id);
      final t0 = DateTime.now();
      final res = await ApiClient.asrOnce(wav);
      final totMs = DateTime.now().difference(t0).inMilliseconds.toDouble();
      await ApiClient.submitBench({
        'device': AppConfig.deviceName,
        'platform': AppConfig.currentPlatform,
        'engine': 'server',
        'kind': 'asr',
        'item_id': item.id,
        'ref_text': item.text,
        'text': '${res['text'] ?? ''}',
        'first_ms': (res['ms'] as num?)?.toDouble() ?? 0,
        'total_ms': totMs,
        'audio_ms': (res['audio_ms'] as num?)?.toDouble() ?? item.audioMs.toDouble(),
        'bytes': wav.length,
        'notes': '${AppConfig.currentPlatform} APP 仅服务端跑语料',
      });
    }
    onProgress?.call(corpus.length, corpus.length, '服务端语料评测完成');
    AppLogger.instance.log('Bench', '完成 ${corpus.length} 条语料服务端评测（platform=${AppConfig.currentPlatform}）');
    return ApiClient.listBenchRuns();
  }

  /// TTS 对比（对可用端分别合成并上报）
  Future<String> runTtsCompare(CorpusItem item) async {
    final em = EngineManager.instance;
    final notes = <String>[];
    if (await em.appEngine.isTtsAvailable()) {
      final appTts = await em.appEngine.speak(item.text, rate: em.ttsRate);
      await ApiClient.submitBench({
        'device': AppConfig.deviceName,
        'platform': AppConfig.currentPlatform,
        'engine': 'app',
        'kind': 'tts',
        'item_id': item.id,
        'ref_text': item.text,
        'text': item.text,
        'first_ms': appTts.firstMs,
        'total_ms': appTts.totalMs,
        'audio_ms': appTts.audioMs,
        'bytes': 0,
        'notes': '端侧系统 TTS (${AppConfig.currentPlatform})',
      });
      notes.add('端侧TTS first=${appTts.firstMs.toStringAsFixed(0)}ms total=${appTts.totalMs.toStringAsFixed(0)}ms');
    } else {
      notes.add('端侧TTS不可用(已跳过)');
    }

    final srvTts = await em.serverEngine.speak(item.text, rate: em.ttsRate);
    await ApiClient.submitBench({
      'device': AppConfig.deviceName,
      'platform': AppConfig.currentPlatform,
      'engine': 'server',
      'kind': 'tts',
      'item_id': item.id,
      'ref_text': item.text,
      'text': item.text,
      'first_ms': srvTts.firstMs,
      'total_ms': srvTts.totalMs,
      'audio_ms': srvTts.audioMs,
      'bytes': srvTts.bytes,
      'notes': '服务器端 Piper TTS (${AppConfig.currentPlatform})',
    });
    notes.add('服务TTS first=${srvTts.firstMs.toStringAsFixed(0)}ms audio=${srvTts.audioMs.toStringAsFixed(0)}ms ${srvTts.bytes}B');
    return notes.join(' | ');
  }

  Future<Map<String, dynamic>> exportReport() => ApiClient.exportBenchReport();
}
