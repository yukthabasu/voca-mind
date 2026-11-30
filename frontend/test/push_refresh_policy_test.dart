import 'package:flutter_test/flutter_test.dart';
import 'package:voca_mind/push_refresh_policy.dart';

bool allowed({
  bool supported = true,
  bool sameAccount = true,
  bool enabled = true,
  bool permission = true,
  bool registered = true,
  bool active = true,
  bool sameVersion = true,
  String token = 'synthetic-test-token',
}) {
  return PushRefreshPolicy.allows(
    supported: supported,
    sameAccount: sameAccount,
    enabled: enabled,
    permission: permission,
    registered: registered,
    active: active,
    sameVersion: sameVersion,
    token: token,
  );
}

void main() {
  test('eligible registered device can refresh', () {
    expect(allowed(), isTrue);
  });

  test('unsupported platform cannot refresh', () {
    expect(allowed(supported: false), isFalse);
  });

  test('changed account cannot refresh', () {
    expect(allowed(sameAccount: false), isFalse);
  });

  test('disabled notifications cannot refresh', () {
    expect(allowed(enabled: false), isFalse);
  });

  test('missing permission prevents refresh', () {
    expect(allowed(permission: false), isFalse);
  });

  test('unregistered device cannot refresh', () {
    expect(allowed(registered: false), isFalse);
  });

  test('inactive device cannot refresh', () {
    expect(allowed(active: false), isFalse);
  });

  test('stale consent cannot refresh', () {
    expect(allowed(sameVersion: false), isFalse);
  });

  test('empty token is rejected', () {
    expect(allowed(token: ''), isFalse);
  });

  test('whitespace token is rejected', () {
    expect(allowed(token: '   '), isFalse);
  });
}
