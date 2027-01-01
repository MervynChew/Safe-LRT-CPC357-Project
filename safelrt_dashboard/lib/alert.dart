// The two alerts of the admin page: person on the track, and possible collision.

import 'package:material_ui/material_ui.dart';

import 'widgets.dart';

Widget _steps(List<String> steps, double fontSize) {
  final style = TextStyle(fontSize: fontSize, height: 1.5, color: textColor);
  return Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text('Do this now', style: style.copyWith(fontWeight: FontWeight.bold)),
      for (int i = 0; i < steps.length; i++) Text('${i + 1}. ${steps[i]}', style: style),
    ],
  );
}

/// Large pop-up over the admin page.
class TrackAlert extends StatelessWidget {
  const TrackAlert({
    super.key,
    required this.trainState,
    required this.peopleOnTrack,
    required this.seconds,
    required this.onSeen,
  });

  final String trainState;
  final int peopleOnTrack;
  final int seconds;
  final VoidCallback onSeen;

  Widget _fact(String name, String value, {Color color = textColor}) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(name, style: const TextStyle(fontSize: 15, color: mutedColor)),
        Text(value, style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: color)),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    return Material(
      color: const Color(0xA6000000),
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Container(
            constraints: const BoxConstraints(maxWidth: 680),
            padding: const EdgeInsets.all(6),
            decoration: BoxDecoration(color: alertColor, borderRadius: BorderRadius.circular(6)),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 28, vertical: 16),
                  child: Text(
                    'Person on the track',
                    style: TextStyle(fontSize: 36, fontWeight: FontWeight.bold, color: Colors.white),
                  ),
                ),
                Container(
                  color: Colors.white,
                  padding: const EdgeInsets.all(28),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      BoxGrid(
                        minWidth: 170,
                        children: [
                          _fact('Train', trainState, color: alertColor),
                          _fact('People on the track', '$peopleOnTrack'),
                          _fact('On the track for', '$seconds s'),
                        ],
                      ),
                      const SizedBox(height: 22),
                      _steps(const [
                        'Tell the control centre to stop the train.',
                        'Send staff to the track.',
                      ], 20),
                      const SizedBox(height: 22),
                      FilledButton(
                        onPressed: onSeen,
                        style: FilledButton.styleFrom(
                          backgroundColor: alertColor,
                          foregroundColor: Colors.white,
                          minimumSize: const Size(64, 52),
                          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
                          textStyle: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
                        ),
                        child: const Text('I have seen this'),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The whole screen becomes red.
class CollisionAlert extends StatelessWidget {
  const CollisionAlert({super.key, required this.time, required this.onSeen});

  final String time;
  final VoidCallback onSeen;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: alertColor,
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 40),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 900),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Possible collision',
                  style: TextStyle(fontSize: 72, height: 1.1, fontWeight: FontWeight.bold, color: Colors.white),
                ),
                const SizedBox(height: 10),
                Text(
                  '$time. A person was on the track when the train arrived.',
                  style: const TextStyle(fontSize: 28, color: Colors.white),
                ),
                const SizedBox(height: 32),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 24),
                  decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(6)),
                  child: _steps(const [
                    'Tell the control centre: do not move the train.',
                    'Call 999.',
                    'Send staff to the track.',
                  ], 26),
                ),
                const SizedBox(height: 32),
                OutlinedButton(
                  onPressed: onSeen,
                  style: OutlinedButton.styleFrom(
                    foregroundColor: Colors.white,
                    minimumSize: const Size(64, 60),
                    padding: const EdgeInsets.symmetric(horizontal: 36),
                    side: const BorderSide(color: Colors.white, width: 3),
                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
                    textStyle: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
                  ),
                  child: const Text('I have seen this'),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Red line on top of the admin page after "I have seen this" was pressed.
class AlertBanner extends StatelessWidget {
  const AlertBanner({super.key, required this.title, required this.text});

  final String title;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 24),
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
      decoration: BoxDecoration(color: alertColor, borderRadius: BorderRadius.circular(4)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.bold, color: Colors.white)),
          Text(text, style: const TextStyle(fontSize: 16, color: Colors.white)),
        ],
      ),
    );
  }
}