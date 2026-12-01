import 'dart:convert';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:http/http.dart' as http;

import 'api_service.dart';

class PushPreferences {
  final bool enabled;
  final String consentVersion;

  const PushPreferences({required this.enabled, required this.consentVersion});

  factory PushPreferences.fromJson(Map<String, dynamic> json) {
    return PushPreferences(
      enabled: json['enabled'] as bool,
      consentVersion: json['consent_version'] as String,
    );
  }
}

class PushDeviceInfo {
  final String id;
  final String installationId;
  final String platform;
  final bool isActive;

  const PushDeviceInfo({
    required this.id,
    required this.installationId,
    required this.platform,
    required this.isActive,
  });

  factory PushDeviceInfo.fromJson(Map<String, dynamic> json) {
    return PushDeviceInfo(
      id: json['id'] as String,
      installationId: json['installation_id'] as String,
      platform: json['platform'] as String,
      isActive: json['is_active'] as bool,
    );
  }
}

abstract class PushGateway {
  Future<PushPreferences> preferences();

  Future<PushPreferences> setEnabled(bool enabled, String consentVersion);

  Future<List<PushDeviceInfo>> devices();

  Future<PushDeviceInfo> register({
    required String installationId,
    required String token,
    required String consentVersion,
  });

  Future<void> remove(String installationId, String consentVersion);
}

class PushApi implements PushGateway {
  final String? _uid = FirebaseAuth.instance.currentUser?.uid;

  void _checkAccount() {
    if (_uid == null || FirebaseAuth.instance.currentUser?.uid != _uid) {
      throw StateError('Your account has changed.');
    }
  }

  Future<dynamic> _request(
    String method,
    String path, {
    Map<String, dynamic>? body,
    Map<String, String>? query,
  }) async {
    _checkAccount();

    final token = await FirebaseAuth.instance.currentUser!.getIdToken().timeout(
      const Duration(seconds: 15),
    );

    _checkAccount();

    if (token == null) {
      throw StateError('Please sign in again.');
    }

    final uri = Uri.parse('${ApiService.baseUrl}/push$path')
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

    _checkAccount();

    if (response.statusCode == 204) {
      return null;
    }

    if (response.statusCode == 409) {
      throw StateError('Notification settings changed. Refresh and retry.');
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StateError('Notification settings are currently unavailable.');
    }

    return jsonDecode(response.body);
  }

  @override
  Future<PushPreferences> preferences() async {
    final data = await _request('GET', '/preferences');

    return PushPreferences.fromJson(Map<String, dynamic>.from(data as Map));
  }

  @override
  Future<PushPreferences> setEnabled(
    bool enabled,
    String consentVersion,
  ) async {
    final data = await _request(
      'PUT',
      '/preferences',
      body: {'enabled': enabled, 'consent_version': consentVersion},
    );

    return PushPreferences.fromJson(Map<String, dynamic>.from(data as Map));
  }

  @override
  Future<List<PushDeviceInfo>> devices() async {
    final data = await _request('GET', '/devices');

    return (data as List)
        .map(
          (item) =>
              PushDeviceInfo.fromJson(Map<String, dynamic>.from(item as Map)),
        )
        .toList();
  }

  @override
  Future<PushDeviceInfo> register({
    required String installationId,
    required String token,
    required String consentVersion,
  }) async {
    final data = await _request(
      'POST',
      '/devices',
      body: {
        'installation_id': installationId,
        'token': token,
        'platform': 'android',
        'consent_version': consentVersion,
      },
    );

    return PushDeviceInfo.fromJson(Map<String, dynamic>.from(data as Map));
  }

  @override
  Future<void> remove(String installationId, String consentVersion) async {
    await _request(
      'DELETE',
      '/devices/$installationId',
      query: {'consent_version': consentVersion},
    );
  }
}
