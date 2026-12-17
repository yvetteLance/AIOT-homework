import 'package:flutter/material.dart';
import '../components/voice_input_button.dart';
import '../model/types.dart';
import '../service/api_client.dart';
import '../service/engine_manager.dart';
import '../service/record_store.dart';

class MeetingPage extends StatefulWidget {
  const MeetingPage({super.key});

  @override
  State<MeetingPage> createState() => _MeetingPageState();
}

class _MeetingPageState extends State<MeetingPage> {
  final TextEditingController _titleCtrl = TextEditingController(text: '实验室联调会议');
  final TextEditingController _transcriptCtrl = TextEditingController();
  bool _summarizing = false;
  String _partial = '';
  int _lastDurationMs = 0;
  List<MeetingRecord> _records = [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final list = await RecordStoreClient.meetings();
      if (mounted) setState(() => _records = list);
    } catch (_) {}
  }

  Future<void> _summarize() async {
    final text = _transcriptCtrl.text.trim();
    if (text.isEmpty || _summarizing) return;
    setState(() => _summarizing = true);
    try {
      final em = EngineManager.instance;
      final rec = await ApiClient.summarizeMeeting(
        title: _titleCtrl.text.trim().isEmpty ? '语音会议记录' : _titleCtrl.text.trim(),
        transcript: text,
        asrEngine: em.asrKind.name,
        durationMs: _lastDurationMs,
      );
      await _load();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(rec.degraded ? '已降级生成纯文本摘要' : '会议纪要已生成并落库 (#${rec.id})')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('生成纪要失败: $e')));
      }
    } finally {
      if (mounted) setState(() => _summarizing = false);
    }
  }

  Future<void> _confirmDelete(MeetingRecord rec) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('删除会议记录'),
        content: Text('确定删除「${rec.title}」吗？此操作不可撤销。'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('删除')),
        ],
      ),
    );
    if (ok == true) {
      await RecordStoreClient.removeMeeting(rec.id);
      await _load();
    }
  }

  Future<void> _speakOrPush(MeetingRecord rec, {bool pushEsp32 = false}) async {
    try {
      if (pushEsp32) {
        final r = await ApiClient.deviceSay(rec.summary);
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text('已向 ${r['delivered']} 台 ESP32 设备推送播报')),
          );
        }
      } else {
        await EngineManager.instance.currentTts.speak(
          rec.summary,
          rate: EngineManager.instance.ttsRate,
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('播报失败: $e')));
      }
    }
  }

  @override
  void dispose() {
    _titleCtrl.dispose();
    _transcriptCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final canSummarize = _transcriptCtrl.text.trim().isNotEmpty && !_summarizing;
    return Column(
      children: [
        Expanded(
          child: RefreshIndicator(
            onRefresh: _load,
            child: ListView(
              padding: const EdgeInsets.all(14),
              children: [
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        TextField(
                          controller: _titleCtrl,
                          decoration: const InputDecoration(labelText: '会议标题', isDense: true),
                        ),
                        const SizedBox(height: 8),
                        TextField(
                          controller: _transcriptCtrl,
                          maxLines: 3,
                          onChanged: (_) => setState(() {}),
                          decoration: InputDecoration(
                            labelText: '实时转写 / 会议文本',
                            hintText: '点击下方录音或直接输入会议内容…',
                            helperText: _partial.isNotEmpty ? '流式识别中: $_partial' : null,
                            border: const OutlineInputBorder(),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                Text('历史纪要（SQLite 持久化：${_records.length} 条）',
                    style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 6),
                if (_records.isEmpty)
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 24),
                    child: Center(child: Text('暂无会议纪要，请录音或输入文本后点击「生成纪要」')),
                  ),
                for (final rec in _records)
                  Card(
                    margin: const EdgeInsets.only(bottom: 10),
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Expanded(
                                child: Text('${rec.title} (#${rec.id})',
                                    style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 15)),
                              ),
                              Chip(
                                label: Text(rec.asrEngine, style: const TextStyle(fontSize: 11)),
                                visualDensity: VisualDensity.compact,
                              ),
                              if (rec.degraded)
                                const Padding(
                                  padding: EdgeInsets.only(left: 4),
                                  child: Chip(label: Text('降级', style: TextStyle(fontSize: 11))),
                                ),
                              IconButton(
                                icon: const Icon(Icons.volume_up_outlined, size: 20),
                                tooltip: '朗读摘要',
                                onPressed: () => _speakOrPush(rec),
                              ),
                              IconButton(
                                icon: const Icon(Icons.cast_outlined, size: 20),
                                tooltip: '推送 ESP32 播报',
                                onPressed: () => _speakOrPush(rec, pushEsp32: true),
                              ),
                              IconButton(
                                icon: const Icon(Icons.delete_outline, size: 20),
                                onPressed: () => _confirmDelete(rec),
                              ),
                            ],
                          ),
                          Text('摘要：${rec.summary}'),
                          if (rec.decisions.isNotEmpty) ...[
                            const SizedBox(height: 4),
                            Text('决议：${rec.decisions.join("；")}', style: const TextStyle(fontSize: 13)),
                          ],
                          if (rec.actions.isNotEmpty) ...[
                            const SizedBox(height: 4),
                            Text('待办：${rec.actions.map((a) => a.task).join("；")}',
                                style: const TextStyle(fontSize: 13)),
                          ],
                          if (rec.keywords.isNotEmpty) ...[
                            const SizedBox(height: 6),
                            Wrap(
                              spacing: 6,
                              children: rec.keywords
                                  .map((k) => Chip(label: Text(k, style: const TextStyle(fontSize: 11)), visualDensity: VisualDensity.compact))
                                  .toList(),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
          child: Row(
            children: [
              Expanded(
                child: VoiceInputButton(
                  idleLabel: '录音转写',
                  onPartial: (p) => setState(() => _partial = p),
                  onComplete: (res) {
                    setState(() {
                      _partial = '';
                      _lastDurationMs = res.audioMs.toInt();
                      if (res.text.isNotEmpty) {
                        _transcriptCtrl.text =
                            _transcriptCtrl.text.isEmpty ? res.text : '${_transcriptCtrl.text}\n${res.text}';
                      }
                    });
                  },
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: SizedBox(
                  height: 48,
                  child: FilledButton.tonalIcon(
                    onPressed: canSummarize ? _summarize : null,
                    icon: _summarizing
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.auto_awesome),
                    label: Text(_summarizing ? '提炼中…' : '生成纪要'),
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
