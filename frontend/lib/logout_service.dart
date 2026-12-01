import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';

import 'push_account_guard.dart';
import 'push_api.dart';
import 'push_cleanup.dart';
import 'push_device_service.dart';
import 'push_operation_queue.dart';

class LogoutService {
  static final Map<String, Future<bool>> _running = {};

  static Future<bool> signOut(BuildContext context) {
    final uid = FirebaseAuth.instance.currentUser?.uid;

    if (uid == null) {
      return Future<bool>.value(true);
    }

    final existing = _running[uid];

    if (existing != null) {
      return existing;
    }

    final messenger = ScaffoldMessenger.maybeOf(context);

    PushAccountGuard.beginLogout(uid);

    final operation = _execute(uid, messenger).whenComplete(() {
      PushAccountGuard.endLogout(uid);
      _running.remove(uid);
    });

    _running[uid] = operation;

    return operation;
  }

  static Future<bool> _execute(
    String uid,
    ScaffoldMessengerState? messenger,
  ) async {
    var cleanupIncomplete = false;

    bool sameAccount() => FirebaseAuth.instance.currentUser?.uid == uid;

    try {
      await PushOperationQueue.run(() async {
        if (!sameAccount()) {
          throw StateError('Account changed.');
        }

        final api = PushApi();
        final device = PushDeviceService(api);

        String? installation;

        final installationRead = await PushCleanup.attempt(() async {
          installation = await device.existingInstallationId();
        });

        if (!installationRead) {
          cleanupIncomplete = true;
        }

        final markerCleared = await PushCleanup.attempt(
          () => device.setLocalRegistration(false),
        );

        if (!markerCleared) {
          cleanupIncomplete = true;
        }

        var remoteRemoved = installationRead && installation == null;

        if (installation != null && sameAccount()) {
          remoteRemoved = await PushCleanup.attempt(() async {
            final preferences = await api.preferences();

            if (!sameAccount()) {
              throw StateError('Account changed.');
            }

            await api.remove(installation!, preferences.consentVersion);
          });

          if (!remoteRemoved && sameAccount()) {
            remoteRemoved = await PushCleanup.attempt(() async {
              final latest = await api.preferences();

              if (!sameAccount()) {
                throw StateError('Account changed.');
              }

              await api.remove(installation!, latest.consentVersion);
            });
          }
        }

        if (!remoteRemoved) {
          cleanupIncomplete = true;
        }

        if (!sameAccount()) {
          throw StateError('Account changed.');
        }

        final localCleared = await PushCleanup.attempt(
          () => device.clearLocalRegistrationUnlocked(
            preserveInstallation: !remoteRemoved,
          ),
        );

        if (!localCleared) {
          cleanupIncomplete = true;
        }

        if (!sameAccount()) {
          throw StateError('Account changed.');
        }

        // Cleanup failure must not trap the user in their account.
        await FirebaseAuth.instance.signOut();
      });

      if (cleanupIncomplete && messenger != null && messenger.mounted) {
        messenger.showSnackBar(
          const SnackBar(
            duration: Duration(seconds: 10),
            content: Text(
              'Signed out. Notification cleanup could not be '
              'fully confirmed. Disable VocaMind notifications '
              'in Android settings on shared devices.',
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
