class HealthInfo {
  final bool ok;
  final String mode;
  final String asrEngine;
  final String ttsEngine;
  final String protocolVersion;
  final int devicePort;
  final int appPort;
  final List<String> connectedDevices;
  final double uptime;

  HealthInfo({
    required this.ok,
    required this.mode,
    required this.asrEngine,
    required this.ttsEngine,
    required this.protocolVersion,
    required this.devicePort,
    required this.appPort,
    required this.connectedDevices,
    required this.uptime,
  });

  factory HealthInfo.fromJson(Map<String, dynamic> j) => HealthInfo(
        ok: j['ok'] == true,
        mode: '${j['mode'] ?? 'real'}',
        asrEngine: '${j['asr_engine'] ?? ''}',
        ttsEngine: '${j['tts_engine'] ?? ''}',
        protocolVersion: '${j['protocol_version'] ?? '1.1'}',
        devicePort: (j['device_port'] as num?)?.toInt() ?? 8775,
        appPort: (j['app_port'] as num?)?.toInt() ?? 8776,
        connectedDevices: (j['connected_devices'] as List? ?? []).map((e) => '$e').toList(),
        uptime: (j['uptime'] as num?)?.toDouble() ?? 0,
      );
}

class MeetingAction {
  final String task;
  final String owner;
  final String due;

  MeetingAction({required this.task, required this.owner, required this.due});

  factory MeetingAction.fromJson(Map<String, dynamic> j) => MeetingAction(
        task: '${j['task'] ?? ''}',
        owner: '${j['owner'] ?? ''}',
        due: '${j['due'] ?? ''}',
      );
}

class MeetingRecord {
  final int id;
  final String title;
  final String createdAt;
  final int durationMs;
  final String asrEngine;
  final String transcript;
  final String summary;
  final List<String> decisions;
  final List<MeetingAction> actions;
  final List<String> keywords;
  final bool degraded;

  MeetingRecord({
    required this.id,
    required this.title,
    required this.createdAt,
    required this.durationMs,
    required this.asrEngine,
    required this.transcript,
    required this.summary,
    required this.decisions,
    required this.actions,
    required this.keywords,
    required this.degraded,
  });

  factory MeetingRecord.fromJson(Map<String, dynamic> j) => MeetingRecord(
        id: (j['id'] as num?)?.toInt() ?? 0,
        title: '${j['title'] ?? ''}',
        createdAt: '${j['created_at'] ?? ''}',
        durationMs: (j['duration_ms'] as num?)?.toInt() ?? 0,
        asrEngine: '${j['asr_engine'] ?? ''}',
        transcript: '${j['transcript'] ?? ''}',
        summary: '${j['summary'] ?? ''}',
        decisions: (j['decisions'] as List? ?? []).map((e) => '$e').toList(),
        actions: (j['actions'] as List? ?? [])
            .whereType<Map>()
            .map((e) => MeetingAction.fromJson(Map<String, dynamic>.from(e)))
            .toList(),
        keywords: (j['keywords'] as List? ?? []).map((e) => '$e').toList(),
        degraded: j['degraded'] == true,
      );
}

class TranslationRecord {
  final int id;
  final String createdAt;
  final String sourceLang;
  final String targetLang;
  final String sourceText;
  final String targetText;
  final String asrEngine;
  final bool sameLanguage;

  TranslationRecord({
    required this.id,
    required this.createdAt,
    required this.sourceLang,
    required this.targetLang,
    required this.sourceText,
    required this.targetText,
    required this.asrEngine,
    this.sameLanguage = false,
  });

  factory TranslationRecord.fromJson(Map<String, dynamic> j) => TranslationRecord(
        id: (j['id'] as num?)?.toInt() ?? 0,
        createdAt: '${j['created_at'] ?? ''}',
        sourceLang: '${j['source_lang'] ?? ''}',
        targetLang: '${j['target_lang'] ?? ''}',
        sourceText: '${j['source_text'] ?? ''}',
        targetText: '${j['target_text'] ?? ''}',
        asrEngine: '${j['asr_engine'] ?? ''}',
        sameLanguage: j['same_language'] == true,
      );
}

class LifelogRecord {
  final int id;
  final String createdAt;
  final String rawText;
  final String title;
  final String category;
  final List<String> tags;
  final String mood;
  final List<String> actions;
  final String asrEngine;
  final bool degraded;

  LifelogRecord({
    required this.id,
    required this.createdAt,
    required this.rawText,
    required this.title,
    required this.category,
    required this.tags,
    required this.mood,
    required this.actions,
    required this.asrEngine,
    required this.degraded,
  });

  factory LifelogRecord.fromJson(Map<String, dynamic> j) => LifelogRecord(
        id: (j['id'] as num?)?.toInt() ?? 0,
        createdAt: '${j['created_at'] ?? ''}',
        rawText: '${j['raw_text'] ?? ''}',
        title: '${j['title'] ?? ''}',
        category: '${j['category'] ?? '其他'}',
        tags: (j['tags'] as List? ?? []).map((e) => '$e').toList(),
        mood: '${j['mood'] ?? ''}',
        actions: (j['actions'] as List? ?? []).map((e) => '$e').toList(),
        asrEngine: '${j['asr_engine'] ?? ''}',
        degraded: j['degraded'] == true,
      );
}

class CorpusItem {
  final String id;
  final String text;
  final String lang;
  final int audioMs;

  CorpusItem({
    required this.id,
    required this.text,
    required this.lang,
    required this.audioMs,
  });

  factory CorpusItem.fromJson(Map<String, dynamic> j) => CorpusItem(
        id: '${j['id'] ?? ''}',
        text: '${j['text'] ?? ''}',
        lang: '${j['lang'] ?? 'zh'}',
        audioMs: (j['audio_ms'] as num?)?.toInt() ?? 0,
      );
}

class BenchRunItem {
  final int id;
  final String platform;
  final String device;
  final String engine;
  final String kind;
  final String itemId;
  final String text;
  final double firstMs;
  final double totalMs;
  final double audioMs;
  final int bytes;
  final double? cer;
  final double? rtf;
  final String notes;

  BenchRunItem({
    required this.id,
    required this.platform,
    required this.device,
    required this.engine,
    required this.kind,
    required this.itemId,
    required this.text,
    required this.firstMs,
    required this.totalMs,
    required this.audioMs,
    required this.bytes,
    this.cer,
    this.rtf,
    required this.notes,
  });

  factory BenchRunItem.fromJson(Map<String, dynamic> j) => BenchRunItem(
        id: (j['id'] as num?)?.toInt() ?? 0,
        platform: '${j['platform'] ?? ''}',
        device: '${j['device'] ?? ''}',
        engine: '${j['engine'] ?? ''}',
        kind: '${j['kind'] ?? ''}',
        itemId: '${j['item_id'] ?? ''}',
        text: '${j['text'] ?? ''}',
        firstMs: (j['first_ms'] as num?)?.toDouble() ?? 0,
        totalMs: (j['total_ms'] as num?)?.toDouble() ?? 0,
        audioMs: (j['audio_ms'] as num?)?.toDouble() ?? 0,
        bytes: (j['bytes'] as num?)?.toInt() ?? 0,
        cer: (j['cer'] as num?)?.toDouble(),
        rtf: (j['rtf'] as num?)?.toDouble(),
        notes: '${j['notes'] ?? ''}',
      );
}
