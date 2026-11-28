import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voca_mind/design/voca_theme.dart';

double contrast(Color first, Color second) {
  final a = first.computeLuminance();
  final b = second.computeLuminance();

  final lighter = a > b ? a : b;
  final darker = a > b ? b : a;

  return (lighter + 0.05) / (darker + 0.05);
}

void main() {
  test('Light theme uses Material 3', () {
    expect(VocaTheme.light.useMaterial3, isTrue);
    expect(VocaTheme.light.brightness, Brightness.light);
  });

  test('Dark theme uses Material 3', () {
    expect(VocaTheme.dark.useMaterial3, isTrue);
    expect(VocaTheme.dark.brightness, Brightness.dark);
  });

  for (final theme in [VocaTheme.light, VocaTheme.dark]) {
    test('${theme.brightness} primary contrast', () {
      expect(
        contrast(theme.colorScheme.primary, theme.colorScheme.onPrimary),
        greaterThanOrEqualTo(4.5),
      );
    });

    test('${theme.brightness} surface contrast', () {
      expect(
        contrast(theme.colorScheme.surface, theme.colorScheme.onSurface),
        greaterThanOrEqualTo(4.5),
      );
    });
  }
}
