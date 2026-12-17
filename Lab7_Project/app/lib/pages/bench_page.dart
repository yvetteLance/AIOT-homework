import 'package:flutter/material.dart';
import '../common/format.dart';
import '../model/types.dart';
import '../service/api_client.dart';
import '../service/bench_service.dart';

class BenchPage extends StatefulWidget {
  const BenchPage({super.key});

  @override
  State<BenchPage> createState() => _BenchPageState();
}

class _BenchPageState extends State<BenchPage> {
  final BenchService _svc = BenchService();
  List<CorpusItem> _corpus = [];
  List<BenchRunItem> _runs = [];
  CorpusItem? _selected;
  bool _recording = false;
  bool _busy = false;
  String _status = '可选择「仅服务端跑语料」「TTS 对比」「朗读对比」或「导出报告」';
  String _reportPath = '';
  BenchComparePair? _lastPair;

  @override
  void initState() {
    super.initState();
    _init();
  }

  Future<void> _init() async {
    try {
      final c = await _svc.loadCorpus();
      final r = await ApiClient.listBenchRuns();
      if (mounted) {
        setState(() {
          _corpus = c;
          _selected = c.isNotEmpty ? c.first : null;
          _runs = r;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _status = '加载语料失败: $e');
    }
  }

  Future<void> _toggleReadCompare() async {
    final item = _selected;
    if (item == null || _busy) return;
    if (!_recording) {
      try {
        await _svc.startReadCompare(onPartial: (p) => setState(() => _status = '端侧识别: $p'));
        setState(() {
          _recording = true;
          _status = '正在同时采集麦克风 + 端侧识别，请朗读：${item.text}';
        });
      } catch (e) {
        setState(() => _status = '$e');
      }
    } else {
      setState(() => _busy = true);
      try {
        final pair = await _svc.stopReadCompare(itemId: item.id, refText: item.text);
        final runs = await ApiClient.listBenchRuns();
        setState(() {
          _recording = false;
          _lastPair = pair;
          _runs = runs;
          _status = '朗读对比已提交 (${item.id})';
        });
      } catch (e) {
        setState(() {
          _recording = false;
          _status = '对比提交失败: $e';
        });
      } finally {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _runTtsCompare() async {
    final item = _selected;
    if (item == null || _busy) return;
    setState(() {
      _busy = true;
      _status = '正在执行 TTS 对比 (${item.id})...';
    });
    try {
      final msg = await _svc.runTtsCompare(item);
      final runs = await ApiClient.listBenchRuns();
      setState(() {
        _runs = runs;
        _status = msg;
      });
    } catch (e) {
      setState(() => _status = 'TTS 对比失败: $e');
    } finally {
      setState(() => _busy = false);
    }
  }

  Future<void> _runServerCorpus() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final runs = await _svc.runServerCorpus(
        onProgress: (done, total, msg) => setState(() => _status = '[$done/$total] $msg'),
      );
      setState(() => _runs = runs);
    } catch (e) {
      setState(() => _status = '语料评测失败: $e');
    } finally {
      setState(() => _busy = false);
    }
  }

  Future<void> _exportReport() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final res = await _svc.exportReport();
      setState(() {
        _reportPath = '${res['html_path']}\n${res['csv_path']}';
        _status = '导出成功：共 ${res['count']} 条评测记录';
      });
    } catch (e) {
      setState(() => _status = '导出失败: $e');
    } finally {
      setState(() => _busy = false);
    }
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
                      DropdownButtonFormField<CorpusItem>(
                        initialValue: _selected,
                        isExpanded: true,
                        decoration: const InputDecoration(labelText: '选择标准对比语料', isDense: true),
                        items: _corpus
                            .map((c) => DropdownMenuItem(value: c, child: Text('${c.id}: ${c.text}', overflow: TextOverflow.ellipsis)))
                            .toList(),
                        onChanged: (v) => setState(() => _selected = v),
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          FilledButton.icon(
                            onPressed: _busy ? null : _toggleReadCompare,
                            icon: Icon(_recording ? Icons.stop : Icons.compare),
                            label: Text(_recording ? '结束朗读对比' : '朗读对比 (两端)'),
                          ),
                          FilledButton.tonalIcon(
                            onPressed: _busy ? null : _runTtsCompare,
                            icon: const Icon(Icons.record_voice_over),
                            label: const Text('TTS 对比'),
                          ),
                          FilledButton.tonalIcon(
                            onPressed: _busy ? null : _runServerCorpus,
                            icon: const Icon(Icons.playlist_play),
                            label: const Text('仅服务端跑语料'),
                          ),
                          OutlinedButton.icon(
                            onPressed: _busy ? null : _exportReport,
                            icon: const Icon(Icons.description),
                            label: const Text('导出报告'),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Text(_status, style: TextStyle(color: Theme.of(context).colorScheme.primary, fontSize: 13)),
                      if (_reportPath.isNotEmpty) ...[
                        const SizedBox(height: 6),
                        SelectableText(_reportPath, style: const TextStyle(fontSize: 12, color: Colors.black54)),
                      ],
                    ],
                  ),
                ),
              ),
              if (_lastPair != null)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('同音频对比结果 (${_lastPair!.itemId})', style: const TextStyle(fontWeight: FontWeight.bold)),
                        Text('端侧: ${_lastPair!.appAsr?.text} | CER=${_lastPair!.appCer} | bytes=0'),
                        Text('服务: ${_lastPair!.serverAsr?.text} | CER=${_lastPair!.serverCer} | bytes=${_lastPair!.serverAsr?.bytes}'),
                      ],
                    ),
                  ),
                ),
              const SizedBox(height: 10),
              Text('bench_runs 实测明细（共 ${_runs.length} 条）', style: Theme.of(context).textTheme.titleSmall),
              const SizedBox(height: 6),
              for (final r in _runs.reversed)
                Card(
                  margin: const EdgeInsets.only(bottom: 6),
                  child: ListTile(
                    dense: true,
                    title: Text('[${r.platform}/${r.engine}/${r.kind}] ${r.itemId}  first=${r.firstMs.toStringAsFixed(0)}ms  total=${r.totalMs.toStringAsFixed(0)}ms'),
                    subtitle: Text(
                      'RTF=${r.rtf ?? '-'}  CER=${r.cer ?? '-'}  流量=${formatBytes(r.bytes)}  | ${r.text}',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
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
