import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'logout_coordinator.dart';
import 'push_api.dart';
import 'push_device_service.dart';
import 'push_operation_queue.dart';

class LogoutService {
  static final LogoutCoordinator _coordinator = LogoutCoordinator();

  static Future<bool> signOut(BuildContext context) async {
    final messenger = ScaffoldMessenger.maybeOf(context);

    final uid = FirebaseAuth.instance.currentUser?.uid;

    if (uid == null) return true;

    var cleanupIncomplete = false;

    try {
      await _coordinator.run(
        cleanup: () async {
          await PushOperationQueue.run(() async {
            if (FirebaseAuth.instance.currentUser?.uid != uid) {
              throw StateError('Account changed.');
            }

            final api = PushApi();
            final device = PushDeviceService(api);

            final storage = await SharedPreferences.getInstance();

            final key = 'voca_push_installation_$uid';

            final installation = storage.getString(key);

            if (installation != null) {
              try {
                final preferences = await api.preferences();

                await api.remove(installation, preferences.consentVersion);
              } catch (_) {
                cleanupIncomplete = true;
              }
            }

            if (FirebaseAuth.instance.currentUser?.uid != uid) {
              throw StateError('Account changed.');
            }

            try {
              if (installation != null || device.supported) {
                await device.clearLocalRegistrationUnlocked();
              }
            } catch (_) {
              cleanupIncomplete = true;
            }
            if (FirebaseAuth.instance.currentUser?.uid != uid) {
              throw StateError('Account changed.');
            }

            await FirebaseAuth.instance.signOut();
          });
        },
        signOut: () async {},
      );

      if (cleanupIncomplete && messenger != null && messenger.mounted) {
        messenger.showSnackBar(
          const SnackBar(
            duration: Duration(seconds: 8),
            content: Text(
              'Signed out. Notification cleanup could not be '
              'fully confirmed. Disable VocaMind notifications '
              'in Android settings if this is a shared device.',
            ),
          ),
        );
      }

      return true;
    } catch (_) {
      if (messenger != null && messenger.mounted) {
        messenger.showSnackBar(
          const SnackBar(
            content: Text('Unable to complete logout. Please retry.'),
          ),
        );
      }

      return false;
    }
  }
}
