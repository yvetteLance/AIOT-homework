import 'package:flutter/material.dart';
import '../common/config.dart';
import '../service/engine_manager.dart';
import '../service/speech_engine.dart';

class EngineBar extends StatelessWidget {
  const EngineBar({super.key});

  @override
  Widget build(BuildContext context) {
    final em = EngineManager.instance;
    return ListenableBuilder(
      listenable: em,
      builder: (context, _) {
        final cs = Theme.of(context).colorScheme;
        return Material(
          color: cs.surfaceContainerHighest.withValues(alpha: 0.65),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                child: Row(
                  children: [
                    Chip(
                      avatar: const Icon(Icons.devices, size: 16),
                      label: Text(AppConfig.currentPlatform.toUpperCase(), style: const TextStyle(fontSize: 12)),
                      visualDensity: VisualDensity.compact,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Row(
                        children: [
                          const Text('ASR:', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
                          const SizedBox(width: 4),
                          SegmentedButton<EngineKind>(
                            segments: const [
                              ButtonSegment(value: EngineKind.app, label: Text('端侧', maxLines: 1, softWrap: false, style: TextStyle(fontSize: 12))),
                              ButtonSegment(value: EngineKind.server, label: Text('服务端', maxLines: 1, softWrap: false, style: TextStyle(fontSize: 12))),
                            ],
                            selected: {em.asrKind},
                            onSelectionChanged: (s) => em.selectAsr(s.first),
                            showSelectedIcon: false,
                            style: const ButtonStyle(
                              visualDensity: VisualDensity.compact,
                              padding: WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 10)),
                              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            ),
                          ),
                          const SizedBox(width: 8),
                          const Text('TTS:', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
                          const SizedBox(width: 4),
                          SegmentedButton<EngineKind>(
                            segments: const [
                              ButtonSegment(value: EngineKind.app, label: Text('端侧', maxLines: 1, softWrap: false, style: TextStyle(fontSize: 12))),
                              ButtonSegment(value: EngineKind.server, label: Text('服务端', maxLines: 1, softWrap: false, style: TextStyle(fontSize: 12))),
                            ],
                            selected: {em.ttsKind},
                            onSelectionChanged: (s) => em.selectTts(s.first),
                            showSelectedIcon: false,
                            style: const ButtonStyle(
                              visualDensity: VisualDensity.compact,
                              padding: WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 10)),
                              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              if (em.fallbackBanner != null)
                Container(
                  width: double.infinity,
                  color: cs.errorContainer,
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                  child: Row(
                    children: [
                      Icon(Icons.info_outline, size: 16, color: cs.onErrorContainer),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          em.fallbackBanner!,
                          style: TextStyle(fontSize: 12, color: cs.onErrorContainer),
                        ),
                      ),
                      InkWell(
                        onTap: em.dismissBanner,
                        child: Icon(Icons.close, size: 16, color: cs.onErrorContainer),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        );
      },
    );
  }
}
