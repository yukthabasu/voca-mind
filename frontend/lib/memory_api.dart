import 'dart:async';
import 'dart:convert';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:http/http.dart' as http;

import 'api_service.dart';

const memoryCategories = <String, String>{
  'preference': 'Preference',
  'personal_context': 'Personal context',
  'ongoing_concern': 'Ongoing concern',
  'goal': 'Goal',
};

class MemorySettings {
  final bool enabled;
  final String consentVersion;

  const MemorySettings({required this.enabled, required this.consentVersion});

  factory MemorySettings.fromJson(Map<String, dynamic> json) {
    return MemorySettings(
      enabled: json['enabled'] as bool,
      consentVersion: json['consent_version'] as String,
    );
  }
}

class SavedMemory {
  final String id;
  final String category;
  final String content;

  const SavedMemory({
    required this.id,
    required this.category,
    required this.content,
  });

  factory SavedMemory.fromJson(Map<String, dynamic> json) {
    return SavedMemory(
      id: json['id'] as String,
      category: json['category'] as String,
      content: json['content'] as String,
    );
  }
}

abstract class MemoryGateway {
  Future<MemorySettings> settings();

  Future<List<SavedMemory>> items();

  Future<void> setEnabled(bool enabled, String version);

  Future<void> save(String category, String content, String version);

  Future<void> remove(String id, String version);

  Future<void> clear(String version);
}

class MemoryApi implements MemoryGateway {
  final String? _uid = FirebaseAuth.instance.currentUser?.uid;

  Future<dynamic> _request(
    String method,
    String path, {
    Map<String, dynamic>? body,
    Map<String, String>? query,
  }) async {
    final user = FirebaseAuth.instance.currentUser;

    if (user == null || user.uid != _uid) {
      throw Exception('Account changed. Please reopen memory settings.');
    }

    final token = await user.getIdToken();

    if (token == null ||
        token.isEmpty ||
        FirebaseAuth.instance.currentUser?.uid != _uid) {
      throw Exception('Please sign in again.');
    }

    final uri = Uri.parse('${ApiService.baseUrl}/memory$path')
        .replace(queryParameters: query);

    final request = http.Request(method, uri);

    request.headers.addAll({
      'Authorization': 'Bearer $token',
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
    });

    if (body != null) {
      request.body = jsonEncode(body);
    }

    final response = await (() async {
      final streamed = await request.send();
      return http.Response.fromStream(streamed);
    })().timeout(const Duration(seconds: 30));

    if (FirebaseAuth.instance.currentUser?.uid != _uid) {
      throw Exception('Account changed.');
    }

    if (response.statusCode == 409) {
      throw Exception(
        'Memory settings changed or the storage limit was reached. '
        'Refresh before trying again.',
      );
    }

    if (response.statusCode == 401 || response.statusCode == 403) {
      throw Exception('Memory access is unavailable.');
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw Exception('Unable to complete the memory request.');
    }

    if (response.statusCode == 204 || response.body.isEmpty) {
      return null;
    }

    return jsonDecode(response.body);
  }

  @override
  Future<MemorySettings> settings() async {
    final data = await _request('GET', '/settings');

    return MemorySettings.fromJson(Map<String, dynamic>.from(data as Map));
  }

  @override
  Future<List<SavedMemory>> items() async {
    final data = await _request('GET', '/items') as List;

    return data
        .map(
          (item) =>
              SavedMemory.fromJson(Map<String, dynamic>.from(item as Map)),
        )
        .toList();
  }

  @override
  Future<void> setEnabled(bool enabled, String version) async {
    await _request(
      'PUT',
      '/settings',
      body: {'enabled': enabled, 'consent_version': version},
    );
  }

  @override
  Future<void> save(String category, String content, String version) async {
    final value = content.trim();

    if (!memoryCategories.containsKey(category) ||
        value.isEmpty ||
        value.runes.length > 1000) {
      throw ArgumentError('Invalid memory information.');
    }

    await _request(
      'POST',
      '/items',
      body: {
        'category': category,
        'content': value,
        'consent': true,
        'consent_version': version,
      },
    );
  }

  @override
  Future<void> remove(String id, String version) async {
    await _request(
      'DELETE',
      '/items/${Uri.encodeComponent(id)}',
      query: {'consent_version': version},
    );
  }

  @override
  Future<void> clear(String version) async {
    await _request('DELETE', '/items', query: {'consent_version': version});
  }
}
