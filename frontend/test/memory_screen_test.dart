import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:voca_mind/memory_api.dart';
import 'package:voca_mind/memory_screen.dart';

class FakeMemoryGateway implements MemoryGateway {
  bool enabled = false;
  int revision = 0;
  int nextId = 0;
  bool fail = false;

  final List<SavedMemory> records = [];

  String get version => 'version-$revision';

  void check(String supplied) {
    if (supplied != version) {
      throw StateError('Stale consent');
    }
  }

  @override
  Future<MemorySettings> settings() async {
    if (fail) throw StateError('Unavailable');

    return MemorySettings(enabled: enabled, consentVersion: version);
  }

  @override
  Future<List<SavedMemory>> items() async {
    return List.of(records);
  }

  @override
  Future<void> setEnabled(bool value, String supplied) async {
    check(supplied);
    enabled = value;
    revision++;

    if (!value) records.clear();
  }

  @override
  Future<void> save(String category, String content, String supplied) async {
    check(supplied);

    if (!enabled) throw StateError('Disabled');

    records.add(
      SavedMemory(id: '${nextId++}', category: category, content: content),
    );
  }

  @override
  Future<void> remove(String id, String supplied) async {
    check(supplied);
    records.removeWhere((item) => item.id == id);
    revision++;
  }

  @override
  Future<void> clear(String supplied) async {
    check(supplied);
    records.clear();
    revision++;
  }
}

Future<void> openScreen(WidgetTester tester, FakeMemoryGateway api) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(MaterialApp(home: MemoryScreen(gateway: api)));
  await tester.pumpAndSettle();
}

void main() {
  test('Memory settings JSON parsing', () {
    final settings = MemorySettings.fromJson({
      'enabled': false,
      'consent_version': 'test-version',
    });

    expect(settings.enabled, isFalse);
    expect(settings.consentVersion, 'test-version');
  });

  test('Saved memory JSON parsing', () {
    final item = SavedMemory.fromJson({
      'id': 'test-id',
      'category': 'goal',
      'content': 'Synthetic goal',
    });

    expect(item.category, 'goal');
    expect(item.content, 'Synthetic goal');
  });

  testWidgets('Memory starts disabled', (tester) async {
    final api = FakeMemoryGateway();

    await openScreen(tester, api);

    expect(
      tester.widget<SwitchListTile>(find.byType(SwitchListTile)).value,
      isFalse,
    );
  });

  testWidgets('Enable requires confirmation', (tester) async {
    final api = FakeMemoryGateway();

    await openScreen(tester, api);

    await tester.tap(find.byType(SwitchListTile));
    await tester.pumpAndSettle();

    expect(api.enabled, isFalse);

    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();

    expect(api.enabled, isFalse);

    await tester.tap(find.byType(SwitchListTile));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Enable memory'));
    await tester.pumpAndSettle();

    expect(api.enabled, isTrue);
  });

  testWidgets('Disable deletes saved memories', (tester) async {
    final api = FakeMemoryGateway()..enabled = true;

    await api.save('goal', 'Synthetic goal', api.version);

    await openScreen(tester, api);

    await tester.tap(find.byType(SwitchListTile));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Disable and delete'));
    await tester.pumpAndSettle();

    expect(api.enabled, isFalse);
    expect(api.records, isEmpty);
  });

  testWidgets('Save requires explicit consent', (tester) async {
    final api = FakeMemoryGateway()..enabled = true;

    await openScreen(tester, api);

    await tester.scrollUntilVisible(find.text('Add a memory'), 250);

    await tester.tap(find.text('Add a memory'));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField), 'Synthetic preference');

    await tester.pumpAndSettle();

    final save = find.widgetWithText(FilledButton, 'Save memory');

    expect(tester.widget<FilledButton>(save).onPressed, isNull);

    await tester.ensureVisible(find.byType(CheckboxListTile));

    await tester.tap(find.byType(CheckboxListTile));
    await tester.pumpAndSettle();

    expect(tester.widget<FilledButton>(save).onPressed, isNotNull);

    await tester.tap(save);
    await tester.pumpAndSettle();

    expect(api.records.length, 1);
    expect(api.records.single.content, 'Synthetic preference');
  });

  testWidgets('Clear all preserves enabled setting', (tester) async {
    final api = FakeMemoryGateway()..enabled = true;

    await api.save('goal', 'Synthetic goal', api.version);

    await openScreen(tester, api);

    await tester.scrollUntilVisible(find.text('Clear all memories'), 250);

    await tester.tap(find.text('Clear all memories'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Clear all'));
    await tester.pumpAndSettle();

    expect(api.records, isEmpty);
    expect(api.enabled, isTrue);
  });

  testWidgets('Failed loading hides memory controls', (tester) async {
    final api = FakeMemoryGateway()..fail = true;

    await openScreen(tester, api);

    expect(find.text('Memory unavailable'), findsOneWidget);
    expect(find.byType(SwitchListTile), findsNothing);
    expect(find.text('Add a memory'), findsNothing);
  });
}
