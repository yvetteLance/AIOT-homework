import '../model/types.dart';
import 'api_client.dart';

class RecordStoreClient {
  static Future<List<MeetingRecord>> meetings({String q = ''}) => ApiClient.listMeetings(q: q);
  static Future<void> removeMeeting(int id) => ApiClient.deleteMeeting(id);
  static Future<List<TranslationRecord>> translations() => ApiClient.listTranslations();
  static Future<(List<LifelogRecord>, Map<String, int>)> lifelogs({
    String q = '',
    String category = '',
  }) =>
      ApiClient.listLifelogs(q: q, category: category);
}
