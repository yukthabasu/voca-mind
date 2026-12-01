import 'package:flutter_test/flutter_test.dart';

import 'package:voca_mind/push_account_guard.dart';

void main() {
  const first = 'synthetic-account-a';
  const second = 'synthetic-account-b';

  tearDown(() {
    PushAccountGuard.endLogout(first);
    PushAccountGuard.endLogout(second);
  });

  test('same account can register', () {
    expect(
      PushAccountGuard.allowsRegistration(
        expectedUid: first,
        currentUid: first,
      ),
      isTrue,
    );
  });

  test('different account cannot register', () {
    expect(
      PushAccountGuard.allowsRegistration(
        expectedUid: first,
        currentUid: second,
      ),
      isFalse,
    );
  });

  test('signed out account cannot register', () {
    expect(
      PushAccountGuard.allowsRegistration(expectedUid: first, currentUid: null),
      isFalse,
    );
  });

  test('missing account cannot register', () {
    expect(
      PushAccountGuard.allowsRegistration(expectedUid: null, currentUid: null),
      isFalse,
    );
  });

  test('logout blocks registration immediately', () {
    PushAccountGuard.beginLogout(first);

    expect(
      PushAccountGuard.allowsRegistration(
        expectedUid: first,
        currentUid: first,
      ),
      isFalse,
    );
  });

  test('duplicate logout is identified', () {
    expect(PushAccountGuard.beginLogout(first), isTrue);
    expect(PushAccountGuard.beginLogout(first), isFalse);
  });

  test('logout state is account scoped', () {
    PushAccountGuard.beginLogout(first);

    expect(PushAccountGuard.isLoggingOut(first), isTrue);
    expect(PushAccountGuard.isLoggingOut(second), isFalse);
  });

  test('ending logout releases account guard', () {
    PushAccountGuard.beginLogout(first);
    PushAccountGuard.endLogout(first);

    expect(PushAccountGuard.isLoggingOut(first), isFalse);
  });

  test('old account remains blocked after account switch', () {
    PushAccountGuard.beginLogout(first);

    expect(
      PushAccountGuard.allowsRegistration(
        expectedUid: first,
        currentUid: second,
      ),
      isFalse,
    );
  });

  test('ending one logout does not release another', () {
    PushAccountGuard.beginLogout(first);
    PushAccountGuard.beginLogout(second);
    PushAccountGuard.endLogout(first);

    expect(PushAccountGuard.isLoggingOut(second), isTrue);
  });
}
