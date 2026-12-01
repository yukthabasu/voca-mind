import 'dart:math';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'push_api.dart';
import 'push_account_guard.dart';
import 'push_cleanup.dart';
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

  String get _registrationKey => 'voca_push_registered_$_uid';

  void _checkRegistrationAllowed() {
    _checkAccount();

    if (!PushAccountGuard.allowsRegistration(
      expectedUid: _uid,
      currentUid: FirebaseAuth.instance.currentUser?.uid,
    )) {
      throw StateError('Account logout is in progress.');
    }
  }

  Future<String?> existingInstallationId() async {
    _checkAccount();

    final storage = await SharedPreferences.getInstance();

    _checkAccount();

    return storage.getString(_installationKey);
  }

  Future<void> setLocalRegistration(bool enabled) async {
    _checkAccount();

    final storage = await SharedPreferences.getInstance();

    _checkAccount();

    final saved = await storage.setBool(_registrationKey, enabled);

    if (!saved) {
      throw StateError('Notification state could not be saved.');
    }

    _checkAccount();
  }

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

    final saved = await storage.setString(_installationKey, created);

    if (!saved) {
      throw StateError('Installation state could not be saved.');
    }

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
    _checkRegistrationAllowed();

    if (!supported || !preferences.enabled) {
      throw StateError('Push notifications are not enabled.');
    }

    if (!await hasPermission()) {
      throw StateError('Android notification permission is required.');
    }

    _checkRegistrationAllowed();

    final id = await installationId();

    _checkRegistrationAllowed();

    await setLocalRegistration(false);

    try {
      _checkRegistrationAllowed();

      await FirebaseMessaging.instance
          .setAutoInitEnabled(true)
          .timeout(const Duration(seconds: 10));

      _checkRegistrationAllowed();

      // ignore: deprecated_member_use
      final token = await FirebaseMessaging.instance.getToken().timeout(
        const Duration(seconds: 30),
      );

      _checkRegistrationAllowed();

      if (token == null || token.isEmpty) {
        throw StateError('Device registration is unavailable.');
      }

      await api.register(
        installationId: id,
        token: token,
        consentVersion: preferences.consentVersion,
      );

      _checkRegistrationAllowed();

      await setLocalRegistration(true);
    } catch (_) {
      if (FirebaseAuth.instance.currentUser?.uid == _uid) {
        await PushCleanup.attempt(
          () => clearLocalRegistrationUnlocked(preserveInstallation: true),
        );
      }

      rethrow;
    }
  }

  Future<void> clearLocalRegistration() {
    return PushOperationQueue.run(() => clearLocalRegistrationUnlocked());
  }

  Future<void> clearLocalRegistrationUnlocked({
    bool preserveInstallation = false,
  }) async {
    _checkAccount();

    final operations = <Future<void> Function()>[
      () => setLocalRegistration(false),
    ];

    if (supported) {
      operations.addAll([
        () async {
          _checkAccount();

          await FirebaseMessaging.instance
              .setAutoInitEnabled(false)
              .timeout(const Duration(seconds: 10));
        },
        () async {
          _checkAccount();

          // ignore: deprecated_member_use
          await FirebaseMessaging.instance.deleteToken().timeout(
            const Duration(seconds: 15),
          );
        },
      ]);
    }

    final complete = await PushCleanup.runAll(operations);

    _checkAccount();

    if (complete && !preserveInstallation) {
      final storage = await SharedPreferences.getInstance();

      _checkAccount();

      final removed = await storage.remove(_installationKey);

      if (!removed) {
        throw StateError('Installation cleanup was incomplete.');
      }
    }

    if (!complete) {
      throw StateError('Notification cleanup was incomplete.');
    }
  }
}
