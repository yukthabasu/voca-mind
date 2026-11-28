import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voca_mind/design/voca_theme.dart';
import 'package:voca_mind/design/voca_widgets.dart';

void main() {
  for (final dark in [false, true]) {
    testWidgets('Brand and banner render in dark=$dark', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: dark ? VocaTheme.dark : VocaTheme.light,
          home: const Scaffold(
            body: SingleChildScrollView(
              child: Column(
                children: [
                  VocaBrand(),
                  VocaBanner(
                    title: 'Welcome',
                    subtitle: 'Your personal space.',
                  ),
                  VocaPrivacyNotice(message: 'Sharing requires your consent.'),
                ],
              ),
            ),
          ),
        ),
      );

      expect(find.text('voca mind'), findsOneWidget);
      expect(find.text('Welcome'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('Feature navigation works in dark=$dark', (tester) async {
      var tapped = false;

      await tester.pumpWidget(
        MaterialApp(
          theme: dark ? VocaTheme.dark : VocaTheme.light,
          home: Scaffold(
            body: VocaFeatureCard(
              title: 'Start conversation',
              subtitle: 'Share what is on your mind.',
              icon: Icons.chat_outlined,
              onTap: () => tapped = true,
            ),
          ),
        ),
      );

      await tester.tap(find.text('Start conversation'));
      await tester.pump();

      expect(tapped, isTrue);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('Empty state displays information', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: VocaTheme.light,
        home: const Scaffold(
          body: VocaEmptyState(
            title: 'No conversations yet',
            message: 'Start whenever you feel ready.',
          ),
        ),
      ),
    );

    expect(find.text('No conversations yet'), findsOneWidget);

    expect(tester.takeException(), isNull);
  });
}
