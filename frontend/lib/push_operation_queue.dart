class PushOperationQueue {
  static Future<void> _tail = Future<void>.value();

  static Future<T> run<T>(Future<T> Function() operation) {
    final result = _tail.then((_) => operation());

    _tail = result.then<void>(
      (_) {},
      onError: (Object error, StackTrace stack) {},
    );

    return result;
  }
}
