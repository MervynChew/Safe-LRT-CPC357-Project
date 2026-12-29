// The page for the station staff: live status, alerts, forecast, daily report, incidents, trends and downtime.

import 'dart:async';

import 'package:fl_chart/fl_chart.dart';
import 'package:material_ui/material_ui.dart';

import 'alert.dart';
import 'fastapi_service.dart' as api;
import 'widgets.dart';

const int firstIncidents = 8; // rows shown before "Show more" is pressed
const int firstDowntimes = 5;
const int moreRows = 10;

const List<String> months = [
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec', //
];

String twoDigits(int number) => '$number'.padLeft(2, '0');

/// 2026-12-29, for the server
String serverDate(DateTime date) => '${date.year}-${twoDigits(date.month)}-${twoDigits(date.day)}';

/// 29 Dec 2026, for the page
String niceDate(DateTime date) => '${date.day} ${months[date.month - 1]} ${date.year}';

class AdminPage extends StatefulWidget {
  const AdminPage({super.key});

  @override
  State<AdminPage> createState() => _AdminPageState();
}

class _AdminPageState extends State<AdminPage> {
  Map<String, dynamic>? _live;
  bool _connected = true;
  bool _loadingLive = false;

  Map<String, dynamic>? _openAlert; // the alert that covers the page now
  String? _seenAlert; // the last alert where "I have seen this" was pressed

  Map<String, dynamic>? _forecastData;
  String _forecastTime = 'Now'; // or a chosen time like 18:00
  Map<String, dynamic>? _trends; // key findings and heatmap of the chosen dates
  DateTime _from = DateUtils.addDaysToDate(DateUtils.dateOnly(DateTime.now()), -5);
  DateTime _to = DateUtils.dateOnly(DateTime.now());
  Map<String, dynamic>? _day; // everything of the chosen date
  DateTime _date = DateUtils.dateOnly(DateTime.now());
  String _severity = 'All';
  int _incidentRows = firstIncidents;
  int _downtimeRows = firstDowntimes;

  late final Timer _liveTimer;
  late final Timer _reportTimer;
  late final Timer _trendTimer;

  @override
  void initState() {
    super.initState();
    _loadLive();
    _loadReports();
    _loadForecast();
    _loadTrends();
    _liveTimer = Timer.periodic(const Duration(seconds: 1), (_) => _loadLive());
    _reportTimer = Timer.periodic(const Duration(seconds: 5), (_) => _loadReports());
    _trendTimer = Timer.periodic(const Duration(seconds: 20), (_) {
      _loadForecast();
      _loadTrends();
    });
  }

  @override
  void dispose() {
    _liveTimer.cancel();
    _reportTimer.cancel();
    _trendTimer.cancel();
    super.dispose();
  }

  // ---------- Load the data ----------

  Future<void> _loadLive() async {
    if (_loadingLive) return;
    _loadingLive = true;
    try {
      final data = await api.getData('/api/admin/live');
      if (mounted) {
        setState(() {
          _live = data;
          _connected = true;
          _checkAlert(data['alert'] as Map<String, dynamic>?);
        });
      }
    } on api.LoginNeeded {
      _leave();
    } catch (error) {
      if (mounted) setState(() => _connected = false);
    } finally {
      _loadingLive = false;
    }
  }

  Future<void> _loadReports() async {
    final date = _date;
    try {
      final day = await api.getData('/api/admin/day?date=${serverDate(date)}');
      if (mounted && date == _date) setState(() => _day = day);
    } on api.LoginNeeded {
      _leave();
    } catch (error) {
      // Keep the old data. The live status already shows when there is no connection.
    }
  }

  Future<void> _loadForecast() async {
    final time = _forecastTime;
    try {
      final data = await api.getData('/api/admin/forecast${time == 'Now' ? '' : '?time=$time'}');
      if (mounted && time == _forecastTime) setState(() => _forecastData = data);
    } on api.LoginNeeded {
      _leave();
    } catch (error) {
      // Keep the old data.
    }
  }

  Future<void> _loadTrends() async {
    final from = _from;
    final to = _to;
    try {
      final trends = await api.getData('/api/admin/trends?start=${serverDate(from)}&end=${serverDate(to)}');
      if (mounted && from == _from && to == _to) setState(() => _trends = trends);
    } on api.LoginNeeded {
      _leave();
    } catch (error) {
      // Keep the old data.
    }
  }

  /// Back to the passenger page.
  void _leave() {
    if (mounted) Navigator.popUntil(context, (route) => route.isFirst);
  }

  // ---------- Alerts ----------

  void _checkAlert(Map<String, dynamic>? alert) {
    final collisionIsOpen = _openAlert?['type'] == 'collision';
    if (alert != null && alert['id'] != _seenAlert) {
      if (!collisionIsOpen || alert['type'] == 'collision') _openAlert = alert;
    } else if (!collisionIsOpen) {
      _openAlert = null; // nobody is on the track any more. A possible collision stays until the button is pressed
    }
  }

  void _seen() {
    setState(() {
      _seenAlert = _openAlert?['id'] as String?;
      _openAlert = null;
    });
  }

  Widget _alertOverPage(Map<String, dynamic> alert) {
    if (alert['type'] == 'collision') {
      return CollisionAlert(time: alert['time'] as String, onSeen: _seen);
    }
    return TrackAlert(
      trainState: nice(_live?['train_state'] as String?),
      peopleOnTrack: (_live?['track_count'] as num? ?? 1).toInt(),
      seconds: (alert['seconds'] as num).toInt(),
      onSeen: _seen,
    );
  }

  Widget _banner(Map<String, dynamic> alert) {
    if (alert['type'] == 'collision') {
      return AlertBanner(
        title: 'Possible collision at ${alert['time']}',
        text: 'A person was on the track when the train arrived. Check immediately.',
      );
    }
    return AlertBanner(
      title: 'Person on the track since ${alert['time']}',
      text: 'Tell the control centre to stop the train.',
    );
  }

  // ---------- Live status ----------

  /// The box becomes red or yellow when something is wrong there.
  Widget _statusBox(String name, String value, {Color? alert, Color? background, Color? light}) {
    return BorderBox(
      padding: 14,
      color: alert ?? borderColor,
      background: background ?? Colors.white,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(name, style: mutedStyle),
          const SizedBox(height: 2),
          Row(
            children: [
              if (light != null) ...[Icon(Icons.circle, size: 16, color: light), const SizedBox(width: 8)],
              Flexible(child: Text(value, style: boldStyle)),
            ],
          ),
        ],
      ),
    );
  }

  /// Small mark: green = online, red = offline.
  Widget _device(String name, bool? online) {
    final offline = online == false;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
      decoration: BoxDecoration(
        color: offline ? alertColor : Colors.white,
        border: Border.all(color: offline ? alertColor : borderColor),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            Icons.circle,
            size: 11,
            color: offline ? Colors.white : (online == null ? controlBorderColor : goodColor),
          ),
          const SizedBox(width: 8),
          Text(
            '$name ${online == null ? '–' : (online ? 'online' : 'offline')}',
            style: normalStyle.copyWith(
              color: offline ? Colors.white : textColor,
              fontWeight: offline ? FontWeight.bold : FontWeight.normal,
            ),
          ),
        ],
      ),
    );
  }

  Widget _liveStatus() {
    final running = _connected && _live?['running'] == true;
    final live = running ? _live! : const <String, dynamic>{};
    final cameraOk = live['camera_ok'] == true;
    final esp32Ok = live['esp32_online'] == true;
    final onTrack = cameraOk ? live['track_count'] as num? : null;
    final onYellow = cameraOk ? live['platform_count'] as num? : null;
    final trackAlert = (onTrack ?? 0) > 0;
    // People cross the yellow zone to board, so it is only a warning when no train is at the platform
    final yellowAlert = (onYellow ?? 0) > 0 && live['train_state'] != 'at_platform';
    const lights = {'red': alertColor, 'yellow': yellowZoneColor, 'green': goodColor};

    String status;
    if (!_connected) {
      status = 'Cannot connect to the server';
    } else if (_live == null) {
      status = 'Loading...';
    } else if (running) {
      status = 'Updated ${live['updated']}';
    } else {
      final last = _live!['updated'];
      status = 'VM program offline${last == null ? '' : ', last update $last'}';
    }
    final problem = !_connected || (_live != null && !running);

    return Section(
      title: 'Live status',
      right: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 10,
        runSpacing: 8,
        children: [
          Text(status, style: problem ? subtitleStyle.copyWith(color: alertColor) : mutedStyle),
          _device('Camera', running ? cameraOk : null),
          _device('ESP32', running ? esp32Ok : null),
        ],
      ),
      parts: [
        Column(
          children: [
      BoxGrid(
        minWidth: 300,
        children: [
          ZoneCard(
            'Zone A',
            zone: cameraOk ? live['a'] as Map<String, dynamic>? : null,
            color: zoneAColor,
            showPeople: true,
          ),
          ZoneCard(
            'Zone B',
            zone: cameraOk ? live['b'] as Map<String, dynamic>? : null,
            color: zoneBColor,
            showPeople: true,
          ),
        ],
      ),
      const SizedBox(height: 12),
      BoxGrid(
        minWidth: 230,
        children: [
          _statusBox('Train', nice(live['train_state'] as String?)),
          _statusBox(
            'Yellow zone',
            people(onYellow),
            alert: yellowAlert ? yellowZoneColor : null,
            background: yellowAlert ? yellowZoneLight : null,
          ),
          _statusBox(
            'Track',
            people(onTrack),
            alert: trackAlert ? alertColor : null,
            background: trackAlert ? alertLight : null,
          ),
          _statusBox(
            'LED / buzzer',
            running ? '${nice(live['led'] as String?)} / ${live['buzzer'] ?? '–'}' : '–',
            light: lights[live['led']],
          ),
        ],
      ),
          ],
        ),
      ],
    );
  }

  // ---------- Next hour forecast ----------

  Color? _levelColor(String level) {
    if (level == 'crowded' || level == 'high') return alertColor;
    if (level == 'busy' || level == 'medium') return yellowZoneColor;
    return null;
  }

  /// Low, medium and high risk as three blocks.
  Widget _riskBlocks(String level) {
    final filled = level == 'high' ? 3 : (level == 'medium' ? 2 : 1);
    return Row(
      children: [
        for (int i = 0; i < 3; i++)
          Expanded(
            child: Container(
              height: 10,
              margin: EdgeInsets.only(right: i < 2 ? 4 : 0),
              decoration: BoxDecoration(
                color: i < filled ? (_levelColor(level) ?? goodColor) : const Color(0xFFE9E9E9),
                borderRadius: BorderRadius.circular(5),
              ),
            ),
          ),
      ],
    );
  }

  Widget _forecast() {
    final data = _forecastData;
    final forecast = data?['forecast'] as Map<String, dynamic>?;
    final now = _forecastTime == 'Now';
    return Section(
      title: forecast == null ? 'Next hour forecast' : 'Forecast from ${forecast['from']} to ${forecast['to']}',
      note: data == null
          ? null
          : 'Based on the same time in the last ${dayCount(data['days'] as num)}'
                '${now ? ' and the crowd in the last 30 minutes' : ''}',
      right: _labelled(
        'Start time',
        _dropdown(
          _forecastTime,
          ['Now', for (int hour = 6; hour < 24; hour++) '${twoDigits(hour)}:00'],
          (value) {
            setState(() => _forecastTime = value);
            _loadForecast();
          },
        ),
      ),
      parts: [
        if (forecast == null)
          Text(data == null ? 'Loading...' : 'Not enough data yet', style: normalStyle)
        else
          Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _forecastCards(forecast),
              const SizedBox(height: 12),
              _suggestion(forecast['suggestion'] as Map<String, dynamic>),
            ],
          ),
      ],
    );
  }

  Widget _forecastCards(Map<String, dynamic> forecast) {
    final risk = forecast['risk'] as Map<String, dynamic>;
    return BoxGrid(
      minWidth: 300,
      children: [
        for (final zone in forecast['zones'] as List<dynamic>)
          InfoCard(
            icon: Icons.groups,
            title: '${zone['name']} crowd',
            badge: nice(zone['level'] as String),
            color: _levelColor(zone['level'] as String),
            value: percent(zone['density'] as num),
            text: 'full on average',
            details: [PercentBar(zone['density'] as num, color: zone['name'] == 'Zone A' ? zoneAColor : zoneBColor)],
          ),
        InfoCard(
          icon: Icons.warning_amber,
          title: 'Incident risk',
          badge: nice(risk['level'] as String),
          color: _levelColor(risk['level'] as String),
          value: '${risk['incidents']}',
          text: 'incidents on average at this time',
          details: [_riskBlocks(risk['level'] as String)],
        ),
      ],
    );
  }

  /// One suggestion for the whole forecast: grey = normal, yellow = pay attention, red = very busy.
  Widget _suggestion(Map<String, dynamic> suggestion) {
    final color = _levelColor(suggestion['level'] as String);
    final red = color == alertColor;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      decoration: BoxDecoration(
        color: color == null ? const Color(0xFFF5F5F5) : (red ? alertLight : yellowZoneLight),
        border: Border.all(color: color ?? borderColor),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          Icon(
            color == null ? Icons.check_circle_outline : Icons.campaign,
            size: 26,
            color: color == null ? goodColor : (red ? alertColor : textColor),
          ),
          const SizedBox(width: 14),
          Expanded(child: Text(suggestion['text'] as String, style: subtitleStyle)),
        ],
      ),
    );
  }

  // ---------- Safety trends: key findings and heatmap ----------

  Future<void> _chooseRange({required bool start}) async {
    final chosen = await showDatePicker(
      context: context,
      initialDate: start ? _from : _to,
      firstDate: start ? DateTime(2026, 12) : _from,
      lastDate: start ? _to : DateUtils.dateOnly(DateTime.now()),
    );
    if (chosen == null || !mounted) return;
    setState(() {
      if (start) {
        _from = chosen;
      } else {
        _to = chosen;
      }
      _trends = null;
    });
    _loadTrends();
  }

  Widget _findingCard(dynamic finding, IconData icon, {bool red = false}) {
    final marked = finding['marked'] == true;
    final bars = finding['bars'] as List<dynamic>? ?? [];
    return InfoCard(
      icon: icon,
      title: finding['title'] as String,
      value: finding['value'] as String,
      text: finding['text'] as String,
      color: marked ? (red ? alertColor : yellowZoneColor) : null,
      details: [
        for (final bar in bars)
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Row(
              children: [
                if (bar['name'] != null) SizedBox(width: 56, child: Text(bar['name'] as String, style: mutedStyle)),
                Expanded(
                  child: PercentBar(
                    bar['value'] as num,
                    color: bar['name'] == 'Zone A'
                        ? zoneAColor
                        : (bar['name'] == 'Zone B' ? zoneBColor : (marked ? yellowZoneColor : controlBorderColor)),
                  ),
                ),
                if (bar['name'] != null)
                  SizedBox(
                    width: 44,
                    child: Text(percent(bar['value'] as num), textAlign: TextAlign.right, style: normalStyle),
                  ),
              ],
            ),
          ),
      ],
    );
  }

  Widget _safetyTrends() {
    final trends = _trends;
    final findings = trends?['findings'] as List<dynamic>?;
    return Section(
      title: 'Safety trends',
      note: trends == null
          ? null
          : '${dayCount(_to.difference(_from).inDays + 1)} chosen, ${dayCount(trends['days_with_data'] as num)} with data',
      right: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 10,
        runSpacing: 8,
        children: [
          const Text('From', style: normalStyle),
          PlainButton(niceDate(_from), onPressed: () => _chooseRange(start: true)),
          const Text('to', style: normalStyle),
          PlainButton(niceDate(_to), onPressed: () => _chooseRange(start: false)),
        ],
      ),
      parts: [
        if (trends == null)
          const Text('Loading...', style: normalStyle)
        else ...[
          Part(
            title: 'Key findings',
            children: [
              BoxGrid(
                minWidth: 300,
                children: [
                  _findingCard(findings![0], Icons.directions_walk, red: true),
                  _findingCard(findings[1], Icons.train),
                  _findingCard(findings[2], Icons.schedule),
                ],
              ),
              const SizedBox(height: 12),
              BoxGrid(
                minWidth: 300,
                children: [_findingCard(findings[3], Icons.groups), _findingCard(findings[4], Icons.wifi_off)],
              ),
            ],
          ),
          _heatmapPart(trends),
        ],
      ],
    );
  }

  // ---------- Heatmap ----------

  static Color _heatColor(int count) {
    if (count == 0) return const Color(0xFFF3F3F3);
    if (count == 1) return const Color(0xFFFDE5CF);
    if (count == 2) return const Color(0xFFFAC79B);
    if (count <= 4) return const Color(0xFFF09B55);
    if (count <= 6) return const Color(0xFFB55205);
    return const Color(0xFF7A3600);
  }

  Widget _heatRow(Widget first, List<Widget> hours) {
    return Row(
      children: [
        SizedBox(width: 150, child: first),
        for (final hour in hours) Expanded(child: hour),
      ],
    );
  }

  Widget _heatCell(int count, bool critical, bool future) {
    return Container(
      height: 32,
      margin: const EdgeInsets.only(right: 2, bottom: 2),
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: future ? Colors.white : _heatColor(count),
        border: critical ? Border.all(color: textColor, width: 3) : null,
      ),
      child: Text(
        count == 0 ? '' : '$count',
        style: TextStyle(
          fontSize: 14,
          color: count >= 5 ? Colors.white : textColor,
          fontWeight: critical ? FontWeight.bold : FontWeight.normal,
        ),
      ),
    );
  }

  Widget _heatmapPart(Map<String, dynamic> trends) {
    final days = trends['heatmap'] as List<dynamic>;
    final hourNow = (trends['hour_now'] as num).toInt();
    return Part(
      title: 'When incidents happen',
      right: const Text('Number of incidents in each hour', style: mutedStyle),
      children: [
          Wrap(
            spacing: 18,
            runSpacing: 6,
            children: [
              LegendItem('0', color: _heatColor(0), square: true),
              LegendItem('1', color: _heatColor(1), square: true),
              LegendItem('2', color: _heatColor(2), square: true),
              LegendItem('3 to 4', color: _heatColor(3), square: true),
              LegendItem('5 to 6', color: _heatColor(5), square: true),
              LegendItem('7 or more', color: _heatColor(7), square: true),
              const LegendItem('Has a critical (track) incident', color: textColor, square: true, outlined: true),
            ],
          ),
          const SizedBox(height: 14),
          WideContent(
            minWidth: 860,
            child: Column(
              children: [
                _heatRow(const Text('Date', style: mutedStyle), [
                  for (int hour = 0; hour < 24; hour++)
                    Text(twoDigits(hour), textAlign: TextAlign.center, style: mutedStyle),
                ]),
                const SizedBox(height: 4),
                for (int d = 0; d < days.length; d++)
                  _heatRow(
                    Text(
                      days[d]['has_data'] == true ? days[d]['label'] as String : '${days[d]['label']}, no data',
                      style: days[d]['has_data'] == true ? const TextStyle(fontSize: 14) : mutedStyle,
                    ), [
                    for (int hour = 0; hour < 24; hour++)
                      _heatCell(
                        (days[d]['counts'][hour] as num).toInt(),
                        days[d]['critical'][hour] as bool,
                        days[d]['has_data'] != true || (days[d]['today'] == true && hour > hourNow),
                      ),
                  ]),
              ],
            ),
          ),
      ],
    );
  }

  // ---------- Daily report ----------

  Future<void> _chooseDate() async {
    final today = DateUtils.dateOnly(DateTime.now());
    final chosen = await showDatePicker(
      context: context,
      initialDate: _date,
      firstDate: DateTime(2026, 12),
      lastDate: today,
    );
    if (chosen == null || !mounted) return;
    setState(() {
      _date = chosen;
      _day = null;
      _incidentRows = firstIncidents;
      _downtimeRows = firstDowntimes;
    });
    _loadReports();
  }

  Widget _number(String value, String name, {bool red = false}) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            value,
            style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: red ? alertColor : textColor),
          ),
          Text(name, style: mutedStyle),
        ],
      ),
    );
  }

  Widget _square(Color color) => Container(width: 13, height: 13, color: color);

  String _seconds(dynamic value) => value == null ? '–' : '$value s';

  List<FlSpot> _crowdSpots(Map<String, dynamic> day, String zone) {
    final values = day['crowd'][zone] as List<dynamic>;
    final step = day['crowd']['step'] as num; // minutes between two points
    return [
      for (int i = 0; i < values.length; i++)
        values[i] == null ? FlSpot.nullSpot : FlSpot((i + 0.5) * step / 60, (values[i] as num).toDouble()),
    ];
  }

  Widget _reportCard(IconData icon, String title, Color color, List<Widget> numbers) {
    return InfoCard(
      icon: icon,
      title: title,
      color: color,
      details: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [for (final number in numbers) Expanded(child: number)],
        ),
      ],
    );
  }

  /// Everything of the chosen date.
  Widget _dailyReport(Map<String, dynamic>? day) {
    return Section(
      title: 'Daily report',
      right: _labelled('Date', PlainButton(niceDate(_date), onPressed: _chooseDate)),
      parts: [
        if (day == null)
          const Text('Loading...', style: normalStyle)
        else ...[
          _summary(day),
          _crowdPart(day),
          Part(
            title: 'Incidents',
            right: _labelled(
              'Severity',
              _dropdown(_severity, const ['All', 'Normal', 'Serious', 'Critical'], (value) {
                setState(() {
                  _severity = value;
                  _incidentRows = firstIncidents;
                });
              }),
            ),
            children: _incidents(day),
          ),
          Part(title: 'Device downtime', children: _downtime(day)),
        ],
      ],
    );
  }

  Widget _summary(Map<String, dynamic> day) {
    final yellow = day['yellow'] as Map<String, dynamic>;
    final track = day['track'] as Map<String, dynamic>;
    return Part(
      title: 'Summary',
      children: [
        BoxGrid(
          minWidth: 480,
          children: [
            _reportCard(Icons.directions_walk, 'Yellow zone', yellowZoneColor, [
              _number('${yellow['incidents']}', 'Incidents'),
              _number('${yellow['serious']}', 'Serious (5 s or more)'),
              _number(_seconds(yellow['average_seconds']), 'Average time'),
              _number('${yellow['people']}', 'People'),
            ]),
            _reportCard(Icons.train, 'Track', alertColor, [
              _number('${track['incidents']}', 'Incidents', red: track['incidents'] != 0),
              _number('${track['collisions']}', 'Possible collision', red: track['collisions'] != 0),
              _number(_seconds(track['average_seconds']), 'Average time'),
              _number('${track['people']}', 'People'),
            ]),
          ],
        ),
      ],
    );
  }

  Widget _crowdPart(Map<String, dynamic> day) {
    final zoneA = _crowdSpots(day, 'a');
    return Part(
      title: 'Crowd over the day',
      right: zoneLegend,
      children: [
        if (zoneA.isEmpty)
          const Text('No data for this day yet', style: normalStyle)
        else
          CrowdChart(zoneA: zoneA, zoneB: _crowdSpots(day, 'b'), fromHour: 0, percentStep: 25, height: 280),
      ],
    );
  }

  // ---------- Tables ----------

  Widget _table(
    List<String> titles,
    List<double> widths,
    List<List<Widget>> rows,
    double minWidth, {
    List<Color>? rowColors,
  }) {
    Widget cell(Widget child) => Padding(padding: const EdgeInsets.all(11), child: child);
    return WideContent(
      minWidth: minWidth,
      child: Table(
        columnWidths: {for (int i = 0; i < widths.length; i++) i: FlexColumnWidth(widths[i])},
        defaultVerticalAlignment: TableCellVerticalAlignment.middle,
        children: [
          TableRow(
            decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: controlBorderColor))),
            children: [
              for (final title in titles) cell(Text(title, style: normalStyle.copyWith(fontWeight: FontWeight.bold))),
            ],
          ),
          for (int i = 0; i < rows.length; i++)
            TableRow(
              decoration: BoxDecoration(
                color: rowColors?[i],
                border: const Border(bottom: BorderSide(color: gridColor)),
              ),
              children: [for (final child in rows[i]) cell(child)],
            ),
        ],
      ),
    );
  }

  Widget _showing(int shown, int total, VoidCallback onMore) {
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Row(
        children: [
          Expanded(child: Text('Showing $shown of $total', style: mutedStyle)),
          if (shown < total) PlainButton('Show more', onPressed: onMore),
        ],
      ),
    );
  }

  static Color _rowColor(dynamic incident) {
    if (incident['severity'] == 'critical') return alertLight;
    if (incident['severity'] == 'serious') return yellowZoneLight;
    return Colors.white;
  }

  /// Critical = red, serious = yellow, normal = plain.
  Widget _severityMark(dynamic incident) {
    final severity = nice(incident['severity'] as String);
    if (incident['severity'] == 'normal') return Text(severity, style: normalStyle);
    final critical = incident['severity'] == 'critical';
    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
        decoration: BoxDecoration(
          color: critical ? alertColor : yellowZoneColor,
          borderRadius: BorderRadius.circular(4),
        ),
        child: Text(
          incident['possible_collision'] == true ? '$severity, possible collision' : severity,
          style: normalStyle.copyWith(fontWeight: FontWeight.bold, color: critical ? Colors.white : textColor),
        ),
      ),
    );
  }

  Widget _placeCell(dynamic incident) {
    return Row(
      children: [
        _square(incident['severity'] == 'critical' ? alertColor : yellowZoneColor),
        const SizedBox(width: 8),
        Flexible(child: Text(incident['place'] as String, style: normalStyle)),
      ],
    );
  }

  Widget _photoCell(String? name) {
    if (name == null) return const Text('–', style: mutedStyle);
    return InkWell(
      onTap: () => _showPhoto(name),
      child: Text(
        'View',
        style: normalStyle.copyWith(color: linkColor, decoration: TextDecoration.underline, decorationColor: linkColor),
      ),
    );
  }

  void _showPhoto(String name) {
    final photo = api.getPhoto(name);
    showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        content: FutureBuilder(
          future: photo,
          builder: (context, result) {
            if (result.hasData) return Image.memory(result.data!);
            return Text(result.hasError ? 'Cannot load the photo.' : 'Loading...', style: normalStyle);
          },
        ),
        actions: [PlainButton('Close', onPressed: () => Navigator.pop(context))],
      ),
    );
  }

  List<Widget> _incidents(Map<String, dynamic> day) {
    final all = (day['incidents'] as List<dynamic>)
        .where((incident) => _severity == 'All' || incident['severity'] == _severity.toLowerCase())
        .toList();
    if (all.isEmpty) return [const Text('No incidents', style: normalStyle)];
    final shown = all.take(_incidentRows).toList();
    return [
      _table(
        const ['Time', 'Place', 'Duration', 'People', 'Severity', 'Train', 'Photo'],
        const [13, 15, 12, 11, 25, 15, 9],
        [
          for (final incident in shown)
            [
              Text(incident['time'] as String, style: normalStyle),
              _placeCell(incident),
              Text(incident['duration'] as String, style: normalStyle),
              Text('${incident['people']}', style: normalStyle),
              _severityMark(incident),
              Text(nice(incident['train_state'] as String?), style: normalStyle),
              _photoCell(incident['photo'] as String?),
            ],
        ],
        760,
        rowColors: [for (final incident in shown) _rowColor(incident)],
      ),
      _showing(shown.length, all.length, () => setState(() => _incidentRows += moreRows)),
    ];
  }

  List<Widget> _downtime(Map<String, dynamic> day) {
    final all = day['downtime'] as List<dynamic>;
    if (all.isEmpty) return [const Text('No downtime', style: normalStyle)];
    final shown = all.take(_downtimeRows).toList();
    return [
      _table(
        const ['Device', 'Down', 'Back online', 'Duration'],
        const [28, 24, 24, 24],
        [
          for (final row in shown)
            [
              for (final key in ['device', 'down', 'up', 'duration'])
                Text(
                  row[key] as String,
                  style: row[key] == 'Still down'
                      ? normalStyle.copyWith(fontWeight: FontWeight.bold, color: alertColor)
                      : normalStyle,
                ),
            ],
        ],
        600,
      ),
      if (all.length > firstDowntimes)
        _showing(shown.length, all.length, () => setState(() => _downtimeRows += moreRows)),
    ];
  }

  // ---------- The page ----------

  Widget _labelled(String label, Widget control) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [Text(label, style: normalStyle), const SizedBox(width: 10), control],
    );
  }

  Widget _dropdown(String value, List<String> choices, void Function(String) onChosen) {
    return Container(
      height: 44,
      padding: const EdgeInsets.symmetric(horizontal: 12),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: controlBorderColor),
        borderRadius: BorderRadius.circular(4),
      ),
      child: DropdownButton<String>(
        value: value,
        underline: const SizedBox(),
        menuMaxHeight: 400,
        style: normalStyle,
        items: [for (final choice in choices) DropdownMenuItem(value: choice, child: Text(choice))],
        onChanged: (chosen) => onChosen(chosen ?? value),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final alert = _live?['alert'] as Map<String, dynamic>?;
    final openAlert = _openAlert;

    return Scaffold(
      body: Stack(
        children: [
          PageFrame(
            title: 'SAFE-LRT Admin',
            maxWidth: 1160,
            links: [
              LinkText('Passenger page', onPressed: _leave),
              LinkText(
                'Log out',
                onPressed: () {
                  api.logout();
                  _leave();
                },
              ),
            ],
            children: [
              if (alert != null && openAlert == null) _banner(alert),
              _liveStatus(),
              _forecast(),
              _dailyReport(_day),
              _safetyTrends(),
            ],
          ),
          if (openAlert != null) Positioned.fill(child: _alertOverPage(openAlert)),
        ],
      ),
    );
  }
}