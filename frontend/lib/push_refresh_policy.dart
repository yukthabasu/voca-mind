class PushRefreshPolicy {
  static bool allows({
    required bool supported,
    required bool sameAccount,
    required bool enabled,
    required bool permission,
    required bool registered,
    required bool active,
    required bool sameVersion,
    required String token,
  }) {
    return supported &&
        sameAccount &&
        enabled &&
        permission &&
        registered &&
        active &&
        sameVersion &&
        token.trim().isNotEmpty;
  }
}
