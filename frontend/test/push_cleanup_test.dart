import 'package:flutter_test/flutter_test.dart';

import 'package:voca_mind/push_cleanup.dart';

void main() {
  test('successful operation returns true', () async {
    expect(await PushCleanup.attempt(() async {}), isTrue);
  });

  test('failed operation returns false', () async {
    expect(
      await PushCleanup.attempt(() async {
        throw StateError('Synthetic failure');
      }),
      isFalse,
    );
  });

  test('all cleanup operations execute in order', () async {
    final calls = <int>[];

    final result = await PushCleanup.runAll([
      () async {
        calls.add(1);
      },
      () async {
        calls.add(2);
      },
      () async {
        calls.add(3);
      },
    ]);

    expect(result, isTrue);
    expect(calls, [1, 2, 3]);
  });

  test('first failure does not prevent token cleanup', () async {
    final calls = <String>[];

    final result = await PushCleanup.runAll([
      () async {
        calls.add('disable');
        throw StateError('Synthetic failure');
      },
      () async {
        calls.add('delete');
      },
    ]);

    expect(result, isFalse);
    expect(calls, ['disable', 'delete']);
  });

  test('multiple failures do not prevent later cleanup', () async {
    var finalOperationRan = false;

    final result = await PushCleanup.runAll([
      () async {
        throw StateError('Failure one');
      },
      () async {
        throw StateError('Failure two');
      },
      () async {
        finalOperationRan = true;
      },
    ]);

    expect(result, isFalse);
    expect(finalOperationRan, isTrue);
  });

  test('empty cleanup sequence succeeds', () async {
    expect(await PushCleanup.runAll([]), isTrue);
  });

  test('cleanup awaits asynchronous operations', () async {
    final calls = <int>[];

    final result = await PushCleanup.runAll([
      () async {
        await Future<void>.delayed(const Duration(milliseconds: 5));
        calls.add(1);
      },
      () async {
        calls.add(2);
      },
    ]);

    expect(result, isTrue);
    expect(calls, [1, 2]);
  });
}
