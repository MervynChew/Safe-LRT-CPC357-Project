import 'package:material_ui/material_ui.dart';

import 'landing_page.dart';
import 'widgets.dart';

void main() {
  runApp(const SafeLrtApp());
}

class SafeLrtApp extends StatelessWidget {
  const SafeLrtApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'SAFE-LRT',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: const ColorScheme.light(primary: linkColor, onSurface: textColor),
        scaffoldBackgroundColor: pageColor,
        visualDensity: VisualDensity.standard,
      ),
      home: const PassengerPage(),
    );
  }
}