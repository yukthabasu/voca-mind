import 'dart:math';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'push_api.dart';
import 'push_operation_queue.dart';

class PushDeviceService {
  final PushGateway api;

  PushDeviceService(this.api);

  final String? _uid = FirebaseAuth.instance.currentUser?.uid;

  void _checkAccount() {
    if (_uid == null || FirebaseAuth.instance.currentUser?.uid != _uid) {
      throw StateError('Your account has changed.');
    }
  }

  bool get supported =>
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

  String get _installationKey => 'voca_push_installation_$_uid';

  static String generateInstallationId() {
    final random = Random.secure();

    final bytes = List<int>.generate(16, (_) => random.nextInt(256));

    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;

    final hex = bytes
        .map((value) => value.toRadixString(16).padLeft(2, '0'))
        .join();

    return '${hex.substring(0, 8)}-'
        '${hex.substring(8, 12)}-'
        '${hex.substring(12, 16)}-'
        '${hex.substring(16, 20)}-'
        '${hex.substring(20)}';
  }

  Future<String> installationId() async {
    _checkAccount();

    final storage = await SharedPreferences.getInstance();

    _checkAccount();

    final existing = storage.getString(_installationKey);

    if (existing != null) {
      return existing;
    }

    final created = generateInstallationId();

    await storage.setString(_installationKey, created);

    _checkAccount();

    return created;
  }

  Future<bool> hasPermission() async {
    if (!supported) {
      return false;
    }

    final settings = await FirebaseMessaging.instance.getNotificationSettings();

    return settings.authorizationStatus == AuthorizationStatus.authorized;
  }

  Future<bool> requestPermission() async {
    _checkAccount();

    if (!supported) {
      return false;
    }

    final settings = await FirebaseMessaging.instance.requestPermission(
      alert: true,
      badge: true,
      sound: true,
    );

    _checkAccount();

    return settings.authorizationStatus == AuthorizationStatus.authorized;
  }

  Future<void> registerCurrentDevice(PushPreferences preferences) {
    return PushOperationQueue.run(() => _registerCurrentDevice(preferences));
  }

  Future<void> _registerCurrentDevice(PushPreferences preferences) async {
    _checkAccount();

    if (!supported || !preferences.enabled) {
      throw StateError('Push notifications are not enabled.');
    }

    if (!await hasPermission()) {
      throw StateError('Android notification permission is required.');
    }

    _checkAccount();

    final id = await installationId();

    await FirebaseMessaging.instance
        .setAutoInitEnabled(true)
        .timeout(const Duration(seconds: 10));

    _checkAccount();

    // Retain FCM token compatibility with the backend.
    // ignore: deprecated_member_use
    final token = await FirebaseMessaging.instance.getToken().timeout(
      const Duration(seconds: 30),
    );

    _checkAccount();

    if (token == null || token.isEmpty) {
      throw StateError('Device registration is unavailable.');
    }

    await api.register(
      installationId: id,
      token: token,
      consentVersion: preferences.consentVersion,
    );

    _checkAccount();
  }

  Future<void> clearLocalRegistration() {
    return PushOperationQueue.run(clearLocalRegistrationUnlocked);
  }

  Future<void> clearLocalRegistrationUnlocked() async {
    _checkAccount();

    if (supported) {
      await FirebaseMessaging.instance
          .setAutoInitEnabled(false)
          .timeout(const Duration(seconds: 10));

      _checkAccount();

      // Retain FCM token compatibility with the backend.
      // ignore: deprecated_member_use
      await FirebaseMessaging.instance.deleteToken().timeout(
        const Duration(seconds: 15),
      );
    }

    _checkAccount();

    final storage = await SharedPreferences.getInstance();

    await storage.remove(_installationKey);
  }
}
