import 'package:flutter/material.dart';
import 'pages/index_page.dart';
import 'service/engine_manager.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await EngineManager.instance.init();
  runApp(const Lab7VoiceApp());
}

class Lab7VoiceApp extends StatelessWidget {
  const Lab7VoiceApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Lab 7 AIoT 语音助手',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorSchemeSeed: Colors.indigo,
        fontFamilyFallback: const ['Microsoft YaHei', 'PingFang SC', 'Noto Sans SC', 'sans-serif'],
      ),
      home: const IndexPage(),
    );
  }
}
