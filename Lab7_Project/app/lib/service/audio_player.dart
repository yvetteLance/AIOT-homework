import 'dart:async';
import 'dart:typed_data';
import 'package:audioplayers/audioplayers.dart';
import '../common/logger.dart';
import '../common/wav.dart';

class PcmPlayer {
  final AudioPlayer _player = AudioPlayer();

  Future<void> playPcm(Uint8List pcm) async {
    if (pcm.isEmpty) return;
    final wav = WavUtil.pcmToWav(pcm);
    final comp = Completer<void>();
    late final StreamSubscription<void> sub;
    sub = _player.onPlayerComplete.listen((_) {
      if (!comp.isCompleted) comp.complete();
      sub.cancel();
    });
    try {
      await _player.play(BytesSource(wav));
      await comp.future.timeout(const Duration(seconds: 30), onTimeout: () {
        sub.cancel();
      });
    } catch (e) {
      sub.cancel();
      AppLogger.instance.log('Player', 'play error: $e');
    }
  }

  Future<void> stop() async {
    try {
      await _player.stop();
    } catch (_) {}
  }

  Future<void> dispose() async {
    await _player.dispose();
  }
}
