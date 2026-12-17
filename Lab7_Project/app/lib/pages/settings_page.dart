import 'package:flutter/material.dart';
import '../common/config.dart';
import '../common/logger.dart';
import '../service/api_client.dart';
import '../service/engine_manager.dart';
import '../service/speech_engine.dart';

class SettingsPage extends StatefulWidget {
  const SettingsPage({super.key});

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  final TextEditingController _urlCtrl = TextEditingController();
  String _healthResult = '尚未检测';
  bool _checking = false;

  @override
  void initState() {
    super.initState();
    _urlCtrl.text = ApiClient.baseUrl;
  }

  Future<void> _testConnection() async {
    setState(() {
      _checking = true;
      _healthResult = '连接检测中…';
    });
    await EngineManager.instance.setServerBase(_urlCtrl.text);
    try {
      final h = await ApiClient.health();
      setState(() {
        _healthResult =
            '连接成功！mode=${h.mode} | ASR=${h.asrEngine} | TTS=${h.ttsEngine} | 设备端口=${h.devicePort} | 在线ESP32=${h.connectedDevices.length}';
      });
      AppLogger.instance.log('Health', _healthResult);
    } catch (e) {
      setState(() => _healthResult = '连接失败：$e');
      AppLogger.instance.log('Health', _healthResult);
    } finally {
      if (mounted) setState(() => _checking = false);
    }
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final em = EngineManager.instance;
    final logger = AppLogger.instance;
    return ListenableBuilder(
      listenable: Listenable.merge([em, logger]),
      builder: (context, _) {
        return ListView(
          padding: const EdgeInsets.all(14),
          children: [
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('服务端连接（当前运行平台：${AppConfig.currentPlatform}）',
                        style: const TextStyle(fontWeight: FontWeight.bold)),
                    const SizedBox(height: 8),
                    TextField(
                      controller: _urlCtrl,
                      decoration: const InputDecoration(
                        labelText: '服务端地址',
                        hintText: 'http://192.168.x.x:8776',
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        FilledButton.icon(
                          onPressed: _checking ? null : _testConnection,
                          icon: const Icon(Icons.wifi_tethering),
                          label: const Text('检测连接'),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Text(_healthResult, style: const TextStyle(fontSize: 13)),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('语音引擎与隐私开关（持久化）', style: TextStyle(fontWeight: FontWeight.bold)),
                    const SizedBox(height: 8),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text('默认 ASR 引擎'),
                        SegmentedButton<EngineKind>(
                          showSelectedIcon: false,
                          segments: const [
                            ButtonSegment(value: EngineKind.app, label: Text('端侧', maxLines: 1, softWrap: false)),
                            ButtonSegment(value: EngineKind.server, label: Text('服务端', maxLines: 1, softWrap: false)),
                          ],
                          selected: {em.asrKind},
                          onSelectionChanged: (s) => em.selectAsr(s.first),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text('默认 TTS 引擎'),
                        SegmentedButton<EngineKind>(
                          showSelectedIcon: false,
                          segments: const [
                            ButtonSegment(value: EngineKind.app, label: Text('端侧', maxLines: 1, softWrap: false)),
                            ButtonSegment(value: EngineKind.server, label: Text('服务端', maxLines: 1, softWrap: false)),
                          ],
                          selected: {em.ttsKind},
                          onSelectionChanged: (s) => em.selectTts(s.first),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Text('TTS 语速: ${em.ttsRate.toStringAsFixed(1)}x'),
                        Expanded(
                          child: Slider(
                            value: em.ttsRate,
                            min: 0.7,
                            max: 1.5,
                            divisions: 8,
                            onChanged: em.setTtsRate,
                          ),
                        ),
                      ],
                    ),
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('允许上传音频至局域网服务端'),
                      subtitle: const Text('关闭后仅使用本地端侧语音（bytes = 0），音频不出设备'),
                      value: em.uploadAudio,
                      onChanged: em.setUploadAudio,
                    ),
                  ],
                ),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const Text('运行日志（探测 / 回退 / 联调）', style: TextStyle(fontWeight: FontWeight.bold)),
                        const Spacer(),
                        TextButton(onPressed: logger.clear, child: const Text('清空')),
                      ],
                    ),
                    const Divider(),
                    Container(
                      constraints: const BoxConstraints(maxHeight: 220),
                      child: ListView.builder(
                        shrinkWrap: true,
                        itemCount: logger.lines.length,
                        itemBuilder: (_, i) => Text(
                          logger.lines[i],
                          style: const TextStyle(fontFamily: 'monospace', fontSize: 11.5),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}
