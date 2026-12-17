import 'dart:async';
import 'dart:typed_data';
import 'package:record/record.dart';
import '../common/config.dart';
import '../common/logger.dart';

class PcmRecorder {
  final AudioRecorder _rec = AudioRecorder();
  StreamSubscription<Uint8List>? _sub;
  final BytesBuilder _full = BytesBuilder(copy: false);
  final BytesBuilder _pending = BytesBuilder(copy: false);
  bool _recording = false;

  bool get isRecording => _recording;

  Future<bool> hasPermission() async {
    try {
      return await _rec.hasPermission();
    } catch (e) {
      AppLogger.instance.log('Recorder', 'hasPermission failed: $e');
      return false;
    }
  }

  Future<void> start(void Function(Uint8List frame) onFrame) async {
    final ok = await hasPermission();
    if (!ok) {
      throw Exception('未授予麦克风权限或无可用录音设备');
    }
    _full.clear();
    _pending.clear();
    _recording = true;

    final stream = await _rec.startStream(
      const RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: AppConfig.sampleRate,
        numChannels: 1,
        autoGain: false,
        echoCancel: false,
        noiseSuppress: false,
      ),
    );
    _sub = stream.listen(
      (chunk) {
        if (!_recording || chunk.isEmpty) return;
        _full.add(chunk);
        _pending.add(chunk);
        final buf = _pending.toBytes();
        int offset = 0;
        while (offset + AppConfig.frameBytes <= buf.length) {
          onFrame(Uint8List.sublistView(buf, offset, offset + AppConfig.frameBytes));
          offset += AppConfig.frameBytes;
        }
        _pending.clear();
        if (offset < buf.length) {
          _pending.add(Uint8List.sublistView(buf, offset));
        }
      },
      onError: (e) => AppLogger.instance.log('Recorder', 'stream error: $e'),
    );
  }

  Future<Uint8List> stop() async {
    _recording = false;
    await _sub?.cancel();
    _sub = null;
    try {
      await _rec.stop();
    } catch (_) {}
    _pending.clear();
    return _full.takeBytes();
  }

  Future<void> dispose() async {
    await stop();
    await _rec.dispose();
  }
}
