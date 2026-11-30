import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:voca_mind/logout_coordinator.dart';

void main() {
  test('cleanup occurs before logout', () async {
    final coordinator = LogoutCoordinator();
    final events = <String>[];

    await coordinator.run(
      cleanup: () async {
        events.add('cleanup');
      },
      signOut: () async {
        events.add('logout');
      },
    );

    expect(events, ['cleanup', 'logout']);
  });

  test('cleanup failure prevents unsafe logout', () async {
    final coordinator = LogoutCoordinator();
    var signedOut = false;

    await expectLater(
      coordinator.run(
        cleanup: () async {
          throw StateError('Cleanup unavailable');
        },
        signOut: () async {
          signedOut = true;
        },
      ),
      throwsStateError,
    );

    expect(signedOut, isFalse);
  });

  test('concurrent logout requests are combined', () async {
    final coordinator = LogoutCoordinator();
    final gate = Completer<void>();
    var cleanupCount = 0;
    var logoutCount = 0;

    Future<void> cleanup() async {
      cleanupCount++;
      await gate.future;
    }

    Future<void> logout() async {
      logoutCount++;
    }

    final first = coordinator.run(cleanup: cleanup, signOut: logout);

    final second = coordinator.run(cleanup: cleanup, signOut: logout);

    gate.complete();

    await Future.wait([first, second]);

    expect(cleanupCount, 1);
    expect(logoutCount, 1);
  });

  test('logout can be retried after cleanup failure', () async {
    final coordinator = LogoutCoordinator();
    var signedOut = false;

    await expectLater(
      coordinator.run(
        cleanup: () async {
          throw StateError('Temporary failure');
        },
        signOut: () async {},
      ),
      throwsStateError,
    );

    await coordinator.run(
      cleanup: () async {},
      signOut: () async {
        signedOut = true;
      },
    );

    expect(signedOut, isTrue);
  });

  test('authentication failure is reported', () async {
    final coordinator = LogoutCoordinator();

    await expectLater(
      coordinator.run(
        cleanup: () async {},
        signOut: () async {
          throw StateError('Authentication unavailable');
        },
      ),
      throwsStateError,
    );
  });

  test('logout can run again for another session', () async {
    final coordinator = LogoutCoordinator();
    var count = 0;

    for (var i = 0; i < 2; i++) {
      await coordinator.run(
        cleanup: () async {},
        signOut: () async {
          count++;
        },
      );
    }

    expect(count, 2);
  });
}
