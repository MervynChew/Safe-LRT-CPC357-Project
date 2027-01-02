// Get the data from FastAPI on the VM

import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

// Change this to the external IP of your VM
const String serverUrl = 'http://TODO_VM_EXTERNAL_IP:8000';

const Duration _timeLimit = Duration(seconds: 20);

String? _token; // get this after login, then send it with every staff request

bool get isLoggedIn => _token != null;

// Need to login again, such as after FastAPI is restarted
class LoginNeeded implements Exception {}

Map<String, String> get _headers => {if (_token != null) 'Authorization': 'Bearer $_token'};

Future<http.Response> _get(String path) async {
  final response = await http.get(Uri.parse('$serverUrl$path'), headers: _headers).timeout(_timeLimit);
  if (response.statusCode == 401) {
    _token = null;
    throw LoginNeeded();
  }
  if (response.statusCode != 200) {
    throw Exception('Server error ${response.statusCode}');
  }
  return response;
}

Future<Map<String, dynamic>> getData(String path) async {
  final response = await _get(path);
  return jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
}

Future<Uint8List> getPhoto(String name) async {
  final response = await _get('/api/admin/photo/$name');
  return response.bodyBytes;
}

// Return false if the user name or password is wrong
Future<bool> login(String username, String password) async {
  final response = await http
      .post(
        Uri.parse('$serverUrl/api/login'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'username': username, 'password': password}),
      )
      .timeout(_timeLimit);
  if (response.statusCode == 401) return false;
  if (response.statusCode != 200) {
    throw Exception('Server error ${response.statusCode}');
  }
  _token = jsonDecode(response.body)['token'] as String;
  return true;
}

void logout() {
  final headers = _headers;
  _token = null;
  http.post(Uri.parse('$serverUrl/api/logout'), headers: headers).ignore();
}