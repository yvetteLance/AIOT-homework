import 'package:flutter/material.dart';
import '../components/voice_input_button.dart';
import '../model/types.dart';
import '../service/api_client.dart';
import '../service/engine_manager.dart';
import '../service/record_store.dart';

class LifelogPage extends StatefulWidget {
  const LifelogPage({super.key});

  @override
  State<LifelogPage> createState() => _LifelogPageState();
}

class _LifelogPageState extends State<LifelogPage> {
  static const List<String> categories = ['全部', '工作', '学习', '健康', '家庭', '财务', '旅行', '其他'];
  final TextEditingController _inputCtrl = TextEditingController();
  final TextEditingController _searchCtrl = TextEditingController();
  String _selectedCat = '全部';
  bool _busy = false;
  List<LifelogRecord> _items = [];
  Map<String, int> _stats = {};

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final (items, stats) = await RecordStoreClient.lifelogs(
        q: _searchCtrl.text.trim(),
        category: _selectedCat == '全部' ? '' : _selectedCat,
      );
      if (mounted) {
        setState(() {
          _items = items;
          _stats = stats;
        });
      }
    } catch (_) {}
  }

  Future<void> _submit() async {
    final txt = _inputCtrl.text.trim();
    if (txt.isEmpty || _busy) return;
    setState(() => _busy = true);
    try {
      await ApiClient.parseLifelog(
        text: txt,
        asrEngine: EngineManager.instance.asrKind.name,
      );
      _inputCtrl.clear();
      await _load();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('结构化解析失败: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _inputCtrl.dispose();
    _searchCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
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
                    child: TextField(
                      controller: _inputCtrl,
                      maxLines: 2,
                      onChanged: (_) => setState(() {}),
                      decoration: const InputDecoration(
                        labelText: '一句话生活记录（AI 自动归类 / 标签 / 情绪 / 待办）',
                        hintText: '例：今晚跑了五公里，明天早起整理实验报告',
                        border: OutlineInputBorder(),
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _searchCtrl,
                  onSubmitted: (_) => _load(),
                  decoration: InputDecoration(
                    prefixIcon: const Icon(Icons.search),
                    hintText: '关键词检索（回车筛选）',
                    isDense: true,
                    border: const OutlineInputBorder(),
                    suffixIcon: IconButton(icon: const Icon(Icons.refresh), onPressed: _load),
                  ),
                ),
                const SizedBox(height: 8),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: categories.map((cat) {
                      final cnt = cat == '全部' ? _stats.values.fold<int>(0, (a, b) => a + b) : (_stats[cat] ?? 0);
                      return Padding(
                        padding: const EdgeInsets.only(right: 6),
                        child: FilterChip(
                          label: Text('$cat ($cnt)'),
                          selected: _selectedCat == cat,
                          onSelected: (_) {
                            setState(() => _selectedCat = cat);
                            _load();
                          },
                        ),
                      );
                    }).toList(),
                  ),
                ),
                const SizedBox(height: 8),
                for (final item in _items)
                  Card(
                    margin: const EdgeInsets.only(bottom: 8),
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Chip(label: Text(item.category), visualDensity: VisualDensity.compact),
                              const SizedBox(width: 6),
                              Expanded(
                                child: Text(item.title, style: const TextStyle(fontWeight: FontWeight.bold)),
                              ),
                              Text('情绪:${item.mood}', style: const TextStyle(fontSize: 12)),
                            ],
                          ),
                          const SizedBox(height: 4),
                          Text(item.rawText),
                          const SizedBox(height: 6),
                          Wrap(
                            spacing: 6,
                            children: item.tags
                                .map((t) => Chip(label: Text('#$t', style: const TextStyle(fontSize: 11)), visualDensity: VisualDensity.compact))
                                .toList(),
                          ),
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
                  idleLabel: '语音记录',
                  onComplete: (res) {
                    if (res.text.isNotEmpty) {
                      _inputCtrl.text = res.text;
                      _submit();
                    }
                  },
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: SizedBox(
                  height: 48,
                  child: FilledButton.tonalIcon(
                    onPressed: (_inputCtrl.text.trim().isNotEmpty && !_busy) ? _submit : null,
                    icon: _busy
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.note_add),
                    label: Text(_busy ? '解析中…' : '记一条'),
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
