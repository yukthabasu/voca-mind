/// Attempts every cleanup operation independently.
/// A failure must not prevent subsequent cleanup attempts.
class PushCleanup {
  static Future<bool> attempt(Future<void> Function() operation) async {
    try {
      await operation();
      return true;
    } catch (_) {
      return false;
    }
  }

  static Future<bool> runAll(List<Future<void> Function()> operations) async {
    var complete = true;

    for (final operation in operations) {
      final succeeded = await attempt(operation);

      if (!succeeded) {
        complete = false;
      }
    }

    return complete;
  }
}
