/// Prevents notification registration during account logout.
class PushAccountGuard {
  static final Set<String> _loggingOut = <String>{};

  static bool beginLogout(String uid) {
    return _loggingOut.add(uid);
  }

  static bool isLoggingOut(String? uid) {
    return uid != null && _loggingOut.contains(uid);
  }

  static void endLogout(String uid) {
    _loggingOut.remove(uid);
  }

  static bool allowsRegistration({
    required String? expectedUid,
    required String? currentUid,
  }) {
    return expectedUid != null &&
        expectedUid == currentUid &&
        !isLoggingOut(expectedUid);
  }
}
