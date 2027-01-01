// Colours and small parts used by more than one page.

import 'dart:math';

import 'package:fl_chart/fl_chart.dart';
import 'package:material_ui/material_ui.dart';

const Color textColor = Color(0xFF222222);
const Color mutedColor = Color(0xFF5C5C5C);
const Color pageColor = Color(0xFFF3F4F6); // light grey behind the sections
const Color borderColor = Color(0xFFD9D9D9);
const Color controlBorderColor = Color(0xFF9A9A9A);
const Color gridColor = Color(0xFFE4E4E4);
const Color linkColor = Color(0xFF1B5FAE);
const Color alertColor = Color(0xFFB71C1C);
const Color zoneAColor = Color(0xFF1F5FD0); // blue
const Color zoneBColor = Color(0xFFE06A00); // orange
const Color goodColor = Color(0xFF2E7D32); // online
const Color alertLight = Color(0xFFFDECEC); // light red, for the track
const Color yellowZoneColor = Color(0xFFF2B600);
const Color yellowZoneLight = Color(0xFFFFF6DA);

const TextStyle titleStyle = TextStyle(fontSize: 20, fontWeight: FontWeight.bold, color: textColor);
const TextStyle subtitleStyle = TextStyle(fontSize: 16, fontWeight: FontWeight.bold, color: textColor);
const TextStyle normalStyle = TextStyle(fontSize: 15, color: textColor);
const TextStyle mutedStyle = TextStyle(fontSize: 14, color: mutedColor);
const TextStyle boldStyle = TextStyle(fontSize: 18, fontWeight: FontWeight.bold, color: textColor);

/// "at_platform" -> "At platform"
String nice(String? word) {
  if (word == null || word.isEmpty) return '–';
  final text = word.replaceAll('_', ' ');
  return text[0].toUpperCase() + text.substring(1);
}

String percent(num? value) => value == null ? '–' : '${value.round()}%';

String people(num? count) {
  if (count == null) return '–';
  return count == 1 ? '1 person' : '$count people';
}

String dayCount(num? count) {
  if (count == null) return 'days';
  return count == 1 ? '1 day' : '$count days';
}

/// Header and content of a page.
class PageFrame extends StatelessWidget {
  const PageFrame({
    super.key,
    required this.title,
    required this.links,
    required this.children,
    this.maxWidth = 1100,
  });

  final String title;
  final List<Widget> links;
  final List<Widget> children;
  final double maxWidth;

  Widget _centre(Widget child, {double vertical = 0}) {
    return Center(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: maxWidth),
        child: Padding(
          padding: EdgeInsets.symmetric(horizontal: 24, vertical: vertical),
          child: child,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Container(
          decoration: const BoxDecoration(
            color: Colors.white,
            border: Border(bottom: BorderSide(color: borderColor)),
          ),
          child: _centre(
            Row(children: [Expanded(child: Text(title, style: boldStyle)), ...links]),
            vertical: 8,
          ),
        ),
        Expanded(
          child: SingleChildScrollView(
            child: _centre(
              Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
              vertical: 24,
            ),
          ),
        ),
      ],
    );
  }
}

class LinkText extends StatelessWidget {
  const LinkText(this.text, {super.key, required this.onPressed});

  final String text;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return TextButton(
      onPressed: onPressed,
      style: TextButton.styleFrom(foregroundColor: linkColor, textStyle: const TextStyle(fontSize: 15)),
      child: Text(text),
    );
  }
}

class PlainButton extends StatelessWidget {
  const PlainButton(this.text, {super.key, required this.onPressed});

  final String text;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    return OutlinedButton(
      onPressed: onPressed,
      style: OutlinedButton.styleFrom(
        foregroundColor: textColor,
        minimumSize: const Size(64, 44),
        side: const BorderSide(color: controlBorderColor),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
        textStyle: const TextStyle(fontSize: 15),
      ),
      child: Text(text),
    );
  }
}

/// Title on the left, filters or a legend on the right. They go under each other on a small screen.
class TitleRow extends StatelessWidget {
  const TitleRow(this.title, {super.key, this.right, this.style = titleStyle});

  final String title;
  final Widget? right;
  final TextStyle style;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      alignment: WrapAlignment.spaceBetween,
      crossAxisAlignment: WrapCrossAlignment.center,
      spacing: 24,
      runSpacing: 8,
      children: [Text(title, style: style), if (right != null) right!],
    );
  }
}

/// One section of a page: a white panel with a title, its filter, and one or more parts below.
/// The parts are separated by a thin line.
class Section extends StatelessWidget {
  const Section({super.key, required this.title, this.right, this.note, required this.parts});

  final String title;
  final Widget? right;
  final String? note;
  final List<Widget> parts;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 24),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: borderColor),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(
            constraints: const BoxConstraints(minHeight: 68),
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                TitleRow(title, right: right),
                if (note != null) Text(note!, style: mutedStyle),
              ],
            ),
          ),
          for (final part in parts) ...[
            const Divider(height: 1, thickness: 1, color: borderColor),
            Padding(padding: const EdgeInsets.all(20), child: part),
          ],
        ],
      ),
    );
  }
}

/// A part of a section with its own smaller title.
class Part extends StatelessWidget {
  const Part({super.key, required this.title, this.right, required this.children});

  final String title;
  final Widget? right;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TitleRow(title, right: right, style: subtitleStyle),
        const SizedBox(height: 14),
        ...children,
      ],
    );
  }
}

/// White box with a thin border.
class BorderBox extends StatelessWidget {
  const BorderBox({
    super.key,
    required this.child,
    this.color = borderColor,
    this.background = Colors.white,
    this.padding = 16,
  });

  final Widget child;
  final Color color;
  final Color background;
  final double padding;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.all(padding),
      decoration: BoxDecoration(
        color: background,
        border: Border.all(color: color),
        borderRadius: BorderRadius.circular(8),
      ),
      child: child,
    );
  }
}

/// Zone A or Zone B with a progress bar. zone is null when there is no live data.
class ZoneCard extends StatelessWidget {
  const ZoneCard(this.name, {super.key, required this.zone, required this.color, this.showPeople = false});

  final String name;
  final Map<String, dynamic>? zone;
  final Color color;
  final bool showPeople;

  @override
  Widget build(BuildContext context) {
    final density = zone?['density'] as num?;
    String text = 'No live data';
    if (density != null) {
      text = '${percent(density)} full';
      if (showPeople) text = '${people(zone?['count'] as num?)}, $text';
    }
    return BorderBox(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(child: Text(name, style: boldStyle)),
              Text(nice(zone?['level'] as String?), style: boldStyle),
            ],
          ),
          const SizedBox(height: 10),
          PercentBar(density ?? 0, color: color, height: 12),
          const SizedBox(height: 10),
          Text(text, style: normalStyle),
        ],
      ),
    );
  }
}

/// Bar from 0 to 100%.
class PercentBar extends StatelessWidget {
  const PercentBar(this.value, {super.key, required this.color, this.height = 10});

  final num value;
  final Color color;
  final double height;

  @override
  Widget build(BuildContext context) {
    return LinearProgressIndicator(
      value: value / 100,
      minHeight: height,
      color: color,
      backgroundColor: const Color(0xFFE9E9E9),
      borderRadius: BorderRadius.circular(height / 2),
    );
  }
}

/// Card of the forecast and the key findings: icon and title, a large value and details.
/// color is red or yellow when staff should look at it, and null when everything is fine.
class InfoCard extends StatelessWidget {
  const InfoCard({
    super.key,
    required this.icon,
    required this.title,
    this.value,
    this.text,
    this.color,
    this.badge,
    this.details = const [],
  });

  final IconData icon;
  final String title;
  final String? value;
  final String? text;
  final Color? color;
  final String? badge;
  final List<Widget> details;

  @override
  Widget build(BuildContext context) {
    final red = color == alertColor;
    final light = color == null ? const Color(0xFFF5F5F5) : (red ? alertLight : yellowZoneLight);
    return Container(
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: borderColor),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(height: 4, color: color ?? borderColor),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Container(
                      padding: const EdgeInsets.all(7),
                      decoration: BoxDecoration(color: light, borderRadius: BorderRadius.circular(6)),
                      child: Icon(icon, size: 20, color: red ? alertColor : textColor),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(title, style: normalStyle.copyWith(fontWeight: FontWeight.bold)),
                    ),
                    if (badge != null)
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                        decoration: BoxDecoration(
                          color: color ?? const Color(0xFFE9E9E9),
                          borderRadius: BorderRadius.circular(14),
                        ),
                        child: Text(
                          badge!,
                          style: TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.bold,
                            color: red ? Colors.white : textColor,
                          ),
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 12),
                if (value != null)
                  Text(value!, style: const TextStyle(fontSize: 28, fontWeight: FontWeight.bold, color: textColor)),
                if (text != null) Text(text!, style: mutedStyle),
                if (value != null && details.isNotEmpty) const SizedBox(height: 12),
                ...details,
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Puts boxes next to each other, and in more rows when the window is small.
class BoxGrid extends StatelessWidget {
  const BoxGrid({super.key, required this.minWidth, required this.children, this.gap = 12});

  final double minWidth;
  final double gap;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, space) {
        final columns = ((space.maxWidth + gap) / (minWidth + gap)).floor().clamp(1, children.length);
        return Column(
          children: [
            for (int start = 0; start < children.length; start += columns)
              Padding(
                padding: EdgeInsets.only(top: start == 0 ? 0 : gap),
                child: IntrinsicHeight(
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      for (int i = start; i < start + columns; i++) ...[
                        if (i > start) SizedBox(width: gap),
                        Expanded(child: i < children.length ? children[i] : const SizedBox()),
                      ],
                    ],
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}

/// Keeps a table readable on a small screen: it can be scrolled sideways.
class WideContent extends StatelessWidget {
  const WideContent({super.key, required this.minWidth, required this.child});

  final double minWidth;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, space) => SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: SizedBox(width: max(space.maxWidth, minWidth), child: child),
      ),
    );
  }
}

/// Small coloured mark with a text, for the legend of a chart.
class LegendItem extends StatelessWidget {
  const LegendItem(this.text, {super.key, required this.color, this.square = false, this.outlined = false});

  final String text;
  final Color color;
  final bool square;
  final bool outlined;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: square ? 14 : 16,
          height: square ? 14 : 3,
          decoration: BoxDecoration(
            color: outlined ? Colors.white : color,
            border: outlined ? Border.all(color: color, width: 3) : null,
          ),
        ),
        const SizedBox(width: 6),
        Text(text, style: const TextStyle(fontSize: 14, color: textColor)),
      ],
    );
  }
}

const Widget zoneLegend = Wrap(
  spacing: 18,
  children: [
    LegendItem('Zone A', color: zoneAColor),
    LegendItem('Zone B', color: zoneBColor),
  ],
);

/// Line chart of Zone A and Zone B. x is the hour of the day, y is 0 to 100%.
/// Use FlSpot.nullSpot where there is no data, then the line has a gap.
class CrowdChart extends StatelessWidget {
  const CrowdChart({
    super.key,
    required this.zoneA,
    required this.zoneB,
    required this.fromHour,
    required this.percentStep,
    required this.height,
    this.nowHour,
  });

  final List<FlSpot> zoneA;
  final List<FlSpot> zoneB;
  final double fromHour;
  final double percentStep;
  final double height;
  final double? nowHour;

  static String _clock(double hour) {
    final minutes = (hour * 60).round();
    return '${'${minutes ~/ 60}'.padLeft(2, '0')}:${'${minutes % 60}'.padLeft(2, '0')}';
  }

  LineChartBarData _line(List<FlSpot> spots, Color color) {
    return LineChartBarData(
      spots: spots,
      color: color,
      barWidth: 2.5,
      isCurved: true,
      curveSmoothness: 0.2,
      dotData: const FlDotData(show: false),
    );
  }

  AxisTitles _titles(double interval, double size, String Function(double) text) {
    return AxisTitles(
      sideTitles: SideTitles(
        showTitles: true,
        interval: interval,
        reservedSize: size,
        getTitlesWidget: (value, meta) => SideTitleWidget(
          meta: meta,
          child: Text(text(value), style: const TextStyle(fontSize: 13, color: mutedColor)),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final now = nowHour;
    final hourStep = MediaQuery.sizeOf(context).width < 700 ? 6.0 : 3.0; // fewer labels on a phone
    return SizedBox(
      height: height,
      child: Padding(
        padding: const EdgeInsets.only(top: 8, right: 24),
        child: LineChart(
          LineChartData(
            minX: fromHour,
            maxX: 24,
            minY: 0,
            maxY: 100,
            lineBarsData: [_line(zoneA, zoneAColor), _line(zoneB, zoneBColor)],
            titlesData: FlTitlesData(
              topTitles: const AxisTitles(),
              rightTitles: const AxisTitles(),
              leftTitles: _titles(percentStep, 48, percent),
              bottomTitles: _titles(hourStep, 30, _clock),
            ),
            gridData: FlGridData(
              drawVerticalLine: false,
              horizontalInterval: percentStep,
              getDrawingHorizontalLine: (value) => const FlLine(color: gridColor, strokeWidth: 1),
            ),
            borderData: FlBorderData(
              border: const Border(bottom: BorderSide(color: controlBorderColor)),
            ),
            extraLinesData: ExtraLinesData(
              verticalLines: [
                if (now != null && now >= fromHour)
                  VerticalLine(
                    x: now,
                    color: mutedColor,
                    strokeWidth: 1.5,
                    dashArray: [6, 4],
                    label: VerticalLineLabel(
                      show: true,
                      alignment: now > 22 ? Alignment.topLeft : Alignment.topRight,
                      style: const TextStyle(fontSize: 14, fontWeight: FontWeight.bold, color: textColor),
                      labelResolver: (line) => 'Now',
                    ),
                  ),
              ],
            ),
            lineTouchData: LineTouchData(
              touchTooltipData: LineTouchTooltipData(
                fitInsideHorizontally: true,
                fitInsideVertically: true,
                getTooltipColor: (spot) => textColor,
                getTooltipItems: (spots) => [
                  for (int i = 0; i < spots.length; i++)
                    LineTooltipItem(
                      '${i == 0 ? '${_clock(spots[i].x)}\n' : ''}'
                      'Zone ${spots[i].barIndex == 0 ? 'A' : 'B'}  ${percent(spots[i].y)}',
                      const TextStyle(fontSize: 14, color: Colors.white),
                    ),
                ],
              ),
            ),
          ),
          duration: Duration.zero,
        ),
      ),
    );
  }
}