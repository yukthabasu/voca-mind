import 'dart:convert';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:http/http.dart' as http;

import 'api_service.dart';

class AdminApi {
  final String? _uid = FirebaseAuth.instance.currentUser?.uid;

  Future<dynamic> request(
    String path, {
    String method = 'GET',
    Map<String, dynamic>? body,
    Map<String, String>? query,
    bool identityCheck = false,
  }) async {
    final user = FirebaseAuth.instance.currentUser;

    if (user == null || user.uid != _uid) {
      throw Exception('Account changed. Please sign in again.');
    }

    final token = await user.getIdToken();

    if (token == null || token.isEmpty) {
      throw Exception('Authentication unavailable.');
    }

    if (FirebaseAuth.instance.currentUser?.uid != _uid) {
      throw Exception('Account changed.');
    }

    final uri = Uri.parse('${ApiService.baseUrl}$path')
        .replace(queryParameters: query);

    final headers = {
      'Authorization': 'Bearer $token',
      'Content-Type': 'application/json',
    };

    final http.Response response;

    if (method == 'GET') {
      response = await http
          .get(uri, headers: headers)
          .timeout(const Duration(seconds: 30));
    } else if (method == 'POST') {
      response = await http
          .post(uri, headers: headers, body: jsonEncode(body ?? {}))
          .timeout(const Duration(seconds: 30));
    } else {
      throw Exception('Unsupported request method.');
    }

    if (FirebaseAuth.instance.currentUser?.uid != _uid) {
      throw Exception('Account changed.');
    }

    if (identityCheck && response.statusCode == 403) {
      return null;
    }

    if (response.statusCode == 401 || response.statusCode == 403) {
      throw Exception('Administrator access unavailable.');
    }

    if (response.statusCode == 409) {
      throw Exception('Information changed. Refresh before retrying.');
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw Exception('Request unsuccessful (${response.statusCode}).');
    }

    return jsonDecode(response.body);
  }

  Future<bool> isAdmin() async {
    final result = await request('/admin/me', identityCheck: true);

    if (result == null) return false;

    if (result is Map &&
        result['role'] == 'admin' &&
        result['authorized'] == true) {
      return true;
    }

    throw Exception('Invalid administrator identity response.');
  }

  Future<List<Map<String, dynamic>>> list(
    String path, {
    Map<String, String>? query,
  }) async {
    final result = await request(path, query: query);

    return (result as List)
        .map((item) => Map<String, dynamic>.from(item as Map))
        .toList();
  }

  Future<List<Map<String, dynamic>>> applications() =>
      list('/admin/doctor-applications');

  Future<List<Map<String, dynamic>>> professionals() =>
      list('/admin/eligible-professionals', query: {'limit': '100'});

  Future<List<Map<String, dynamic>>> supportRequests() =>
      list('/support/admin', query: {'status': 'pending', 'limit': '100'});

  Future<dynamic> review(String id, String action, String reason) => request(
    '/admin/doctor-applications/$id/$action',
    method: 'POST',
    body: {'reason': reason.trim()},
  );

  Future<dynamic> proposeAssignment({
    required String clientId,
    required String doctorId,
    required String supportRequestId,
  }) => request(
    '/assignments/propose',
    method: 'POST',
    body: {
      'client_id': clientId,
      'doctor_id': doctorId,
      'support_request_id': supportRequestId,
    },
  );
}
