import 'dart:convert';
import 'dart:typed_data';
import 'package:http/http.dart' as http;
import '../common/config.dart';
import '../model/types.dart';

class ApiClient {
  static String baseUrl = AppConfig.defaultServerBase;

  static String get wsAsrUrl {
    final u = baseUrl.endsWith('/') ? baseUrl.substring(0, baseUrl.length - 1) : baseUrl;
    if (u.startsWith('https://')) return 'wss://${u.substring(8)}/ws/asr';
    if (u.startsWith('http://')) return 'ws://${u.substring(7)}/ws/asr';
    return 'ws://$u/ws/asr';
  }

  static Uri _uri(String path, [Map<String, String>? q]) {
    final clean = baseUrl.endsWith('/') ? baseUrl.substring(0, baseUrl.length - 1) : baseUrl;
    return Uri.parse('$clean$path').replace(queryParameters: q);
  }

  static Future<Map<String, dynamic>> _jsonResp(http.Response r) async {
    final body = jsonDecode(utf8.decode(r.bodyBytes));
    if (r.statusCode >= 400) {
      final msg = body is Map ? (body['error'] ?? 'HTTP ${r.statusCode}') : 'HTTP ${r.statusCode}';
      throw Exception('$msg (code=${r.statusCode})');
    }
    return Map<String, dynamic>.from(body as Map);
  }

  static Future<HealthInfo> health() async {
    final r = await http.get(_uri('/api/health')).timeout(const Duration(seconds: 5));
    return HealthInfo.fromJson(await _jsonResp(r));
  }

  static Future<Map<String, dynamic>> asrOnce(Uint8List wavBytes) async {
    final r = await http
        .post(_uri('/api/asr', {'format': 'wav'}), body: wavBytes)
        .timeout(const Duration(seconds: 30));
    return _jsonResp(r);
  }

  static Future<http.Response> ttsRaw(String text, {double rate = 1.0}) async {
    final r = await http
        .post(
          _uri('/api/tts'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'text': text, 'rate': rate}),
        )
        .timeout(const Duration(seconds: 30));
    if (r.statusCode >= 400) {
      final body = jsonDecode(utf8.decode(r.bodyBytes));
      throw Exception(body['error'] ?? 'TTS error ${r.statusCode}');
    }
    return r;
  }

  static Future<MeetingRecord> summarizeMeeting({
    required String title,
    required String transcript,
    required String asrEngine,
    int durationMs = 0,
  }) async {
    final r = await http
        .post(
          _uri('/api/meeting/summarize'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'title': title,
            'transcript': transcript,
            'asr_engine': asrEngine,
            'duration_ms': durationMs,
          }),
        )
        .timeout(const Duration(seconds: 45));
    return MeetingRecord.fromJson(await _jsonResp(r));
  }

  static Future<List<MeetingRecord>> listMeetings({String q = ''}) async {
    final r = await http.get(_uri('/api/meetings', q.isEmpty ? null : {'q': q}));
    final m = await _jsonResp(r);
    return (m['items'] as List).map((e) => MeetingRecord.fromJson(Map<String, dynamic>.from(e))).toList();
  }

  static Future<void> deleteMeeting(int id) async {
    final r = await http.delete(_uri('/api/meetings/$id'));
    await _jsonResp(r);
  }

  static Future<TranslationRecord> translate({
    required String text,
    String? target,
    required String asrEngine,
  }) async {
    final r = await http
        .post(
          _uri('/api/translate'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'text': text,
            if (target != null && target.isNotEmpty) 'target': target,
            'asr_engine': asrEngine,
          }),
        )
        .timeout(const Duration(seconds: 30));
    return TranslationRecord.fromJson(await _jsonResp(r));
  }

  static Future<List<TranslationRecord>> listTranslations() async {
    final r = await http.get(_uri('/api/translations'));
    final m = await _jsonResp(r);
    return (m['items'] as List).map((e) => TranslationRecord.fromJson(Map<String, dynamic>.from(e))).toList();
  }

  static Future<LifelogRecord> parseLifelog({
    required String text,
    required String asrEngine,
  }) async {
    final r = await http
        .post(
          _uri('/api/lifelog/parse'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'text': text, 'asr_engine': asrEngine}),
        )
        .timeout(const Duration(seconds: 30));
    return LifelogRecord.fromJson(await _jsonResp(r));
  }

  static Future<(List<LifelogRecord>, Map<String, int>)> listLifelogs({
    String q = '',
    String category = '',
  }) async {
    final qMap = <String, String>{};
    if (q.isNotEmpty) qMap['q'] = q;
    if (category.isNotEmpty) qMap['category'] = category;
    final r1 = await http.get(_uri('/api/lifelogs', qMap.isEmpty ? null : qMap));
    final m1 = await _jsonResp(r1);
    final items = (m1['items'] as List).map((e) => LifelogRecord.fromJson(Map<String, dynamic>.from(e))).toList();

    final r2 = await http.get(_uri('/api/lifelogs/stats'));
    final m2 = await _jsonResp(r2);
    final stats = Map<String, int>.from((m2['stats'] as Map).map((k, v) => MapEntry('$k', (v as num).toInt())));
    return (items, stats);
  }

  static Future<List<CorpusItem>> benchCorpus() async {
    final r = await http.get(_uri('/api/bench/corpus'));
    final m = await _jsonResp(r);
    return (m['items'] as List).map((e) => CorpusItem.fromJson(Map<String, dynamic>.from(e))).toList();
  }

  static Future<Uint8List> downloadCorpusWav(String itemId) async {
    final r = await http.get(_uri('/api/bench/corpus/$itemId.wav')).timeout(const Duration(seconds: 15));
    if (r.statusCode >= 400) throw Exception('HTTP ${r.statusCode}');
    return r.bodyBytes;
  }

  static Future<Map<String, dynamic>> submitBench(Map<String, dynamic> payload) async {
    final r = await http.post(
      _uri('/api/bench/submit'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode(payload),
    );
    return _jsonResp(r);
  }

  static Future<List<BenchRunItem>> listBenchRuns() async {
    final r = await http.get(_uri('/api/bench/runs'));
    final m = await _jsonResp(r);
    return (m['items'] as List).map((e) => BenchRunItem.fromJson(Map<String, dynamic>.from(e))).toList();
  }

  static Future<Map<String, dynamic>> exportBenchReport() async {
    final r = await http.get(_uri('/api/bench/report'));
    return _jsonResp(r);
  }

  static Future<Map<String, dynamic>> deviceSay(String text) async {
    final r = await http.post(
      _uri('/api/device/say'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'text': text}),
    );
    return _jsonResp(r);
  }
}
