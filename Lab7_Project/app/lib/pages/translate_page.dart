import 'package:flutter/material.dart';
import '../components/voice_input_button.dart';
import '../model/types.dart';
import '../service/api_client.dart';
import '../service/engine_manager.dart';
import '../service/record_store.dart';

class TranslatePage extends StatefulWidget {
  const TranslatePage({super.key});

  @override
  State<TranslatePage> createState() => _TranslatePageState();
}

class _TranslatePageState extends State<TranslatePage> {
  final TextEditingController _inputCtrl = TextEditingController();
  bool _busy = false;
  bool _speaking = false;
  TranslationRecord? _latest;
  List<TranslationRecord> _history = [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final list = await RecordStoreClient.translations();
      if (mounted) {
        setState(() {
          _history = list;
          if (_latest == null && list.isNotEmpty) _latest = list.first;
        });
      }
    } catch (_) {}
  }

  Future<void> _doTranslate() async {
    final txt = _inputCtrl.text.trim();
    if (txt.isEmpty || _busy) return;
    setState(() => _busy = true);
    try {
      final res = await ApiClient.translate(
        text: txt,
        asrEngine: EngineManager.instance.asrKind.name,
      );
      setState(() => _latest = res);
      await _load();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('翻译失败: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _speakLatest() async {
    if (_latest == null) return;
    if (_speaking) {
      await EngineManager.instance.currentTts.stopSpeak();
      if (mounted) setState(() => _speaking = false);
      return;
    }
    setState(() => _speaking = true);
    try {
      final r = await EngineManager.instance.currentTts.speak(
        _latest!.targetText,
        rate: EngineManager.instance.ttsRate,
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('朗读完成 (${r.engine}): first=${r.firstMs.toStringAsFixed(0)}ms, ${r.bytes} B')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('朗读失败: $e')));
      }
    } finally {
      if (mounted) setState(() => _speaking = false);
    }
  }

  @override
  void dispose() {
    _inputCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Expanded(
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
                        controller: _inputCtrl,
                        maxLines: 3,
                        onChanged: (_) => setState(() {}),
                        decoration: const InputDecoration(
                          labelText: '原文（自动识别中文 / 英文并互译）',
                          hintText: '输入中文或英文，或使用下方语音输入…',
                          border: OutlineInputBorder(),
                        ),
                      ),
                      if (_latest != null) ...[
                        const Divider(height: 20),
                        Row(
                          children: [
                            Chip(
                              label: Text('${_latest!.sourceLang.toUpperCase()} → ${_latest!.targetLang.toUpperCase()}'),
                              visualDensity: VisualDensity.compact,
                            ),
                            const Spacer(),
                            FilledButton.tonalIcon(
                              onPressed: _speakLatest,
                              icon: Icon(_speaking ? Icons.stop : Icons.volume_up),
                              label: Text(_speaking ? '停止' : '朗读译文'),
                            ),
                          ],
                        ),
                        const SizedBox(height: 6),
                        SelectableText(
                          _latest!.targetText,
                          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Text('翻译历史（${_history.length} 条）', style: Theme.of(context).textTheme.titleSmall),
              const SizedBox(height: 6),
              for (final item in _history)
                Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: ListTile(
                    title: Text('${item.sourceLang}→${item.targetLang}: ${item.targetText}'),
                    subtitle: Text(item.sourceText, maxLines: 1, overflow: TextOverflow.ellipsis),
                  ),
                ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
          child: Row(
            children: [
              Expanded(
                child: VoiceInputButton(
                  idleLabel: '语音输入',
                  onComplete: (res) {
                    if (res.text.isNotEmpty) {
                      _inputCtrl.text = res.text;
                      _doTranslate();
                    }
                  },
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: SizedBox(
                  height: 48,
                  child: FilledButton.tonalIcon(
                    onPressed: (_inputCtrl.text.trim().isNotEmpty && !_busy) ? _doTranslate : null,
                    icon: _busy
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.translate),
                    label: Text(_busy ? '翻译中…' : '立即翻译'),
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
