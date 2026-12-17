import 'dart:async';
import 'package:flutter/material.dart';
import '../common/format.dart';
import '../common/logger.dart';
import '../service/audio_recorder.dart';
import '../service/engine_manager.dart';
import '../service/speech_engine.dart';

class VoiceInputButton extends StatefulWidget {
  final String idleLabel;
  final void Function(String partial)? onPartial;
  final void Function(AsrResult result) onComplete;

  const VoiceInputButton({
    super.key,
    this.idleLabel = '开始语音输入',
    this.onPartial,
    required this.onComplete,
  });

  @override
  State<VoiceInputButton> createState() => _VoiceInputButtonState();
}

class _VoiceInputButtonState extends State<VoiceInputButton> {
  final PcmRecorder _rec = PcmRecorder();
  bool _recording = false;
  bool _busy = false;
  int _elapsedMs = 0;
  Timer? _timer;

  Future<void> _toggle() async {
    if (_busy) return;
    final em = EngineManager.instance;
    if (!_recording) {
      if (em.asrKind == EngineKind.server && !em.uploadAudio) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('隐私开关已关闭音频上传，请开启或切换端侧 ASR')),
        );
        return;
      }
      setState(() {
        _recording = true;
        _elapsedMs = 0;
      });
      _timer = Timer.periodic(const Duration(milliseconds: 200), (_) {
        if (mounted) setState(() => _elapsedMs += 200);
      });
      try {
        final eng = em.currentAsr;
        await eng.startAsr(
          callbacks: AsrCallbacks(
            onPartial: widget.onPartial,
            onSegment: (seg, _) => widget.onPartial?.call(seg),
            onError: (msg) => AppLogger.instance.log('VoiceBtn', 'ASR err: $msg'),
          ),
        );
        await _rec.start((frame) => eng.feedPcm(frame));
      } catch (e) {
        _timer?.cancel();
        if (mounted) {
          setState(() => _recording = false);
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('录音启动失败：$e')));
        }
      }
    } else {
      _timer?.cancel();
      setState(() => _busy = true);
      try {
        await _rec.stop();
        final res = await em.currentAsr.stopAsr();
        if (mounted) widget.onComplete(res);
      } catch (e) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('识别结束失败：$e')));
        }
      } finally {
        if (mounted) {
          setState(() {
            _recording = false;
            _busy = false;
          });
        }
      }
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _rec.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 48,
      child: FilledButton.icon(
        onPressed: _busy ? null : _toggle,
        style: FilledButton.styleFrom(
          backgroundColor: _recording ? Theme.of(context).colorScheme.error : null,
        ),
        icon: _busy
            ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
            : Icon(_recording ? Icons.stop : Icons.mic),
        label: Text(_recording ? '停止录音 (${formatDurationMs(_elapsedMs)})' : widget.idleLabel),
      ),
    );
  }
}
