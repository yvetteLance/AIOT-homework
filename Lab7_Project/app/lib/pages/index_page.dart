import 'package:flutter/material.dart';
import '../components/engine_bar.dart';
import 'bench_page.dart';
import 'lifelog_page.dart';
import 'meeting_page.dart';
import 'settings_page.dart';
import 'translate_page.dart';

class IndexPage extends StatefulWidget {
  const IndexPage({super.key});

  @override
  State<IndexPage> createState() => _IndexPageState();
}

class _IndexPageState extends State<IndexPage> {
  int _idx = 0;

  static const _titles = ['会议记录', '双语翻译', '生活记录', '端云对比', '系统设置'];
  static const _pages = <Widget>[
    MeetingPage(),
    TranslatePage(),
    LifelogPage(),
    BenchPage(),
    SettingsPage(),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text('Lab 7 · ${_titles[_idx]}'),
        bottom: const PreferredSize(
          preferredSize: Size.fromHeight(76),
          child: EngineBar(),
        ),
      ),
      body: IndexedStack(index: _idx, children: _pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _idx,
        onDestinationSelected: (i) => setState(() => _idx = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.meeting_room_outlined), label: '会议'),
          NavigationDestination(icon: Icon(Icons.translate), label: '翻译'),
          NavigationDestination(icon: Icon(Icons.event_note_outlined), label: '生活'),
          NavigationDestination(icon: Icon(Icons.analytics_outlined), label: '对比'),
          NavigationDestination(icon: Icon(Icons.settings_outlined), label: '设置'),
        ],
      ),
    );
  }
}
