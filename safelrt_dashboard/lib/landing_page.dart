// The page for passengers. No login needed.

import 'dart:async';

import 'package:fl_chart/fl_chart.dart';
import 'package:material_ui/material_ui.dart';

import 'admin_page.dart';
import 'fastapi_service.dart' as api;
import 'login_page.dart';
import 'widgets.dart';

class PassengerPage extends StatefulWidget {
  const PassengerPage({super.key});

  @override
  State<PassengerPage> createState() => _PassengerPageState();
}

class _PassengerPageState extends State<PassengerPage> {
  Map<String, dynamic>? _now; // the crowd at this moment
  Map<String, dynamic>? _usual; // the average of the last days
  bool _connected = true;
  bool _loadingNow = false;
  bool _loadingUsual = false;
  late final Timer _nowTimer;
  late final Timer _usualTimer;

  @override
  void initState() {
    super.initState();
    _loadNow();
    _loadUsual();
    _nowTimer = Timer.periodic(const Duration(seconds: 1), (_) => _loadNow());
    _usualTimer = Timer.periodic(const Duration(minutes: 1), (_) => _loadUsual());
  }

  @override
  void dispose() {
    _nowTimer.cancel();
    _usualTimer.cancel();
    super.dispose();
  }

  Future<void> _loadNow() async {
    if (_loadingNow) return;
    _loadingNow = true;
    try {
      final data = await api.getData('/api/public/now');
      if (mounted) {
        setState(() {
          _now = data;
          _connected = true;
        });
        if (_usual == null) _loadUsual();
      }
    } catch (error) {
      if (mounted) setState(() => _connected = false);
    } finally {
      _loadingNow = false;
    }
  }

  Future<void> _loadUsual() async {
    if (_loadingUsual) return;
    _loadingUsual = true;
    try {
      final data = await api.getData('/api/public/usual');
      if (mounted) setState(() => _usual = data);
    } catch (error) {
      // Keep the old chart. The headline already shows when there is no connection.
    } finally {
      _loadingUsual = false;
    }
  }

  void _openStaffPage() {
    Navigator.push(
      context,
      MaterialPageRoute<void>(builder: (context) => api.isLoggedIn ? const AdminPage() : const LoginPage()),
    );
  }

  List<FlSpot> _spots(String zone) {
    final points = (_usual?['points'] as List<dynamic>?) ?? [];
    return [
      for (final point in points)
        if ((point['hour'] as num) >= 6)
          FlSpot((point['hour'] as num).toDouble(), (point[zone] as num).toDouble()),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final live = _connected && _now?['available'] == true ? _now : null;
    final message = !_connected
        ? 'Cannot connect to the server.'
        : _now == null
        ? 'Loading...'
        : _now!['message'] as String;
    final zoneA = _spots('a');

    return Scaffold(
      body: PageFrame(
        title: 'SAFE-LRT',
        links: [LinkText('Staff login', onPressed: _openStaffPage)],
        children: [
          Section(
            title: message,
            right: live == null ? null : Text('Updated ${live['updated']}', style: mutedStyle),
            parts: [
              BoxGrid(
                minWidth: 280,
                children: [
                  ZoneCard('Zone A', zone: live?['a'] as Map<String, dynamic>?, color: zoneAColor),
                  ZoneCard('Zone B', zone: live?['b'] as Map<String, dynamic>?, color: zoneBColor),
                ],
              ),
            ],
          ),
          Section(
            title: 'How crowded each zone usually is',
            note: 'Average of the last ${dayCount(_usual?['days'] as num?)}, by time of day',
            right: zoneLegend,
            parts: [
              if (zoneA.isEmpty)
                Text(_usual == null ? 'Loading...' : 'No data yet', style: normalStyle)
              else
                CrowdChart(
                  zoneA: zoneA,
                  zoneB: _spots('b'),
                  fromHour: 6,
                  percentStep: 25,
                  height: 300,
                  nowHour: (_usual!['now'] as num).toDouble(),
                ),
            ],
          ),
        ],
      ),
    );
  }
}