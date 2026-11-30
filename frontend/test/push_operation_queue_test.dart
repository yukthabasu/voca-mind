import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:voca_mind/push_operation_queue.dart';

void main() {
  test('device operations execute in order', () async {
    final events = <String>[];
    final gate = Completer<void>();

    final first = PushOperationQueue.run(() async {
      events.add('register-start');
      await gate.future;
      events.add('register-end');
    });

    final second = PushOperationQueue.run(() async {
      events.add('logout');
    });

    await Future<void>.delayed(Duration.zero);

    expect(events, ['register-start']);

    gate.complete();

    await Future.wait([first, second]);

    expect(events, ['register-start', 'register-end', 'logout']);
  });

  test('failed operation does not block later operations', () async {
    await expectLater(
      PushOperationQueue.run<void>(() async {
        throw StateError('Registration failed');
      }),
      throwsStateError,
    );

    final result = await PushOperationQueue.run(() async {
      return 'cleanup-complete';
    });

    expect(result, 'cleanup-complete');
  });

  test('queue preserves return values', () async {
    final result = await PushOperationQueue.run(() async {
      return 42;
    });

    expect(result, 42);
  });

  test('multiple operations are serialized', () async {
    var active = 0;
    var maximum = 0;

    final tasks = List.generate(20, (_) {
      return PushOperationQueue.run(() async {
        active++;

        if (active > maximum) {
          maximum = active;
        }

        await Future<void>.delayed(const Duration(milliseconds: 1));

        active--;
      });
    });

    await Future.wait(tasks);

    expect(maximum, 1);
    expect(active, 0);
  });
}
