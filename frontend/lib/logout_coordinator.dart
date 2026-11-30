/// Coordinates notification cleanup before authentication logout.
class LogoutCoordinator {
  Future<void>? _running;

  Future<void> run({
    required Future<void> Function() cleanup,
    required Future<void> Function() signOut,
  }) {
    return _running ??= _execute(cleanup: cleanup, signOut: signOut)
        .whenComplete(() {
          _running = null;
        });
  }

  Future<void> _execute({
    required Future<void> Function() cleanup,
    required Future<void> Function() signOut,
  }) async {
    await cleanup();
    await signOut();
  }
}
