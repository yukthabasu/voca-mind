import 'dart:async';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'push_api.dart';
import 'push_account_guard.dart';
import 'push_device_service.dart';
import 'push_operation_queue.dart';
import 'push_refresh_policy.dart';

class PushRefreshService {
  static StreamSubscription<String>? _subscription;

  static bool get supported =>
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

  static void start() {
    if (!supported || _subscription != null) return;

    // ignore: deprecated_member_use
    _subscription = FirebaseMessaging.instance.onTokenRefresh.listen(
      (token) {
        final uid = FirebaseAuth.instance.currentUser?.uid;

        if (uid == null ||
            token.trim().isEmpty ||
            PushAccountGuard.isLoggingOut(uid)) {
          return;
        }

        unawaited(_refresh(uid, token));
      },
      onError: (Object error) {
        // Never log notification tokens or account identifiers.
      },
    );
  }

  static Future<void> _refresh(String uid, String token) async {
    try {
      await PushOperationQueue.run(() async {
        bool sameAccount() => PushAccountGuard.allowsRegistration(
          expectedUid: uid,
          currentUid: FirebaseAuth.instance.currentUser?.uid,
        );

        if (!sameAccount()) return;

        final storage = await SharedPreferences.getInstance();

        final key = 'voca_push_installation_$uid';

        final registrationKey = 'voca_push_registered_$uid';

        if (storage.getBool(registrationKey) != true) return;

        final installation = storage.getString(key);

        if (!sameAccount() || installation == null) return;

        final api = PushApi();

        final device = PushDeviceService(api);

        final preferences = await api.preferences();

        if (!preferences.enabled || !sameAccount()) return;

        final permission = await device.hasPermission();

        if (!permission || !sameAccount()) return;

        final devices = await api.devices();

        final registered = devices.any(
          (item) =>
              item.installationId == installation &&
              item.isActive &&
              item.platform == 'android',
        );

        if (!registered || !sameAccount()) return;

        final latest = await api.preferences();

        final allowed = PushRefreshPolicy.allows(
          supported: supported,
          sameAccount: sameAccount(),
          enabled: latest.enabled,
          permission: permission,
          registered: registered,
          active: registered,
          sameVersion: latest.consentVersion == preferences.consentVersion,
          token: token,
        );

        if (!allowed) return;

        if (!sameAccount() ||
            storage.getBool(registrationKey) != true ||
            storage.getString(key) != installation) {
          return;
        }

        await api.register(
          installationId: installation,
          token: token,
          consentVersion: preferences.consentVersion,
        );
      });
    } catch (_) {
      // Refresh is best effort. Do not recreate removed devices,
      // request permission, expose tokens, or retry stale consent.
    }
  }

  static Future<void> stop() async {
    await _subscription?.cancel();
    _subscription = null;
  }
}
