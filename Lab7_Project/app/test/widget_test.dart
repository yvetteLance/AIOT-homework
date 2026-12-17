import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:lab7_voice_app/main.dart';
import 'package:lab7_voice_app/service/engine_manager.dart';

void main() {
  testWidgets('Lab7 app renders 5 bottom tabs and EngineBar', (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues({});
    await EngineManager.instance.init();
    await tester.pumpWidget(const Lab7VoiceApp());
    await tester.pumpAndSettle();

    expect(find.text('会议'), findsOneWidget);
    expect(find.text('翻译'), findsOneWidget);
    expect(find.text('生活'), findsOneWidget);
    expect(find.text('对比'), findsOneWidget);
    expect(find.text('设置'), findsOneWidget);
    expect(find.byIcon(Icons.mic), findsOneWidget);
  });
}
