import 'package:flutter/foundation.dart';

class AppLogger extends ChangeNotifier {
  static final AppLogger instance = AppLogger._();
  AppLogger._();

  final List<String> _lines = [];
  List<String> get lines => List.unmodifiable(_lines);

  void log(String tag, String msg) {
    final now = DateTime.now();
    final ts =
        '${now.hour.toString().padLeft(2, '0')}:${now.minute.toString().padLeft(2, '0')}:${now.second.toString().padLeft(2, '0')}';
    final line = '[$ts][$tag] $msg';
    _lines.insert(0, line);
    if (_lines.length > 200) {
      _lines.removeLast();
    }
    debugPrint(line);
    notifyListeners();
  }

  void clear() {
    _lines.clear();
    notifyListeners();
  }
}
