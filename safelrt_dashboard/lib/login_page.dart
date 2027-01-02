// Login page for the station staff

import 'package:material_ui/material_ui.dart';

import 'admin_page.dart';
import 'fastapi_service.dart' as api;
import 'widgets.dart';

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final _username = TextEditingController();
  final _password = TextEditingController();
  final _passwordBox = FocusNode();
  String _message = '';
  bool _busy = false;

  @override
  void dispose() {
    _username.dispose();
    _password.dispose();
    _passwordBox.dispose();
    super.dispose();
  }

  Future<void> _login() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _message = '';
    });
    String message;
    try {
      if (await api.login(_username.text.trim(), _password.text)) {
        if (mounted) {
          Navigator.pushReplacement(context, MaterialPageRoute<void>(builder: (context) => const AdminPage()));
        }
        return;
      }
      message = 'Wrong user name or password.';
    } catch (error) {
      message = 'Cannot connect to the server.';
    }
    if (mounted) {
      setState(() {
        _busy = false;
        _message = message;
      });
      _passwordBox.requestFocus();
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: PageFrame(
        title: 'SAFE-LRT',
        links: [LinkText('Passenger page', onPressed: () => Navigator.pop(context))],
        children: [
          Center(
            child: SizedBox(
              width: 360,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const SizedBox(height: 40),
                  const Text('Staff login', style: titleStyle),
                  const SizedBox(height: 20),
                  TextField(
                    controller: _username,
                    autofocus: true,
                    textInputAction: TextInputAction.next,
                    decoration: const InputDecoration(labelText: 'User name', border: OutlineInputBorder()),
                  ),
                  const SizedBox(height: 16),
                  TextField(
                    controller: _password,
                    focusNode: _passwordBox,
                    obscureText: true,
                    onSubmitted: (_) => _login(),
                    decoration: const InputDecoration(labelText: 'Password', border: OutlineInputBorder()),
                  ),
                  const SizedBox(height: 12),
                  Text(_message, style: const TextStyle(fontSize: 15, color: alertColor)),
                  const SizedBox(height: 12),
                  PlainButton(_busy ? 'Please wait...' : 'Log in', onPressed: _busy ? null : _login),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}