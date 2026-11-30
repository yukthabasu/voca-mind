import 'package:flutter_test/flutter_test.dart';
import 'package:voca_mind/push_api.dart';
import 'package:voca_mind/push_device_service.dart';

void main() {
  test('parses disabled push preferences', () {
    final result = PushPreferences.fromJson({
      'enabled': false,
      'consent_version': 'version-one',
    });

    expect(result.enabled, isFalse);
    expect(result.consentVersion, 'version-one');
  });

  test('parses enabled push preferences', () {
    final result = PushPreferences.fromJson({
      'enabled': true,
      'consent_version': 'version-two',
    });

    expect(result.enabled, isTrue);
    expect(result.consentVersion, 'version-two');
  });

  test('parses registered device', () {
    final result = PushDeviceInfo.fromJson({
      'id': 'device-id',
      'installation_id': 'installation-id',
      'platform': 'android',
      'is_active': true,
    });

    expect(result.id, 'device-id');
    expect(result.platform, 'android');
    expect(result.isActive, isTrue);
  });

  test('parses inactive device', () {
    final result = PushDeviceInfo.fromJson({
      'id': 'device-id',
      'installation_id': 'installation-id',
      'platform': 'android',
      'is_active': false,
    });

    expect(result.isActive, isFalse);
  });

  test('installation identifier uses UUID v4 format', () {
    final pattern = RegExp(
      r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-'
      r'[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
    );

    expect(
      pattern.hasMatch(PushDeviceService.generateInstallationId()),
      isTrue,
    );
  });

  test('installation identifiers are unique', () {
    final ids = List.generate(
      1000,
      (_) => PushDeviceService.generateInstallationId(),
    );

    expect(ids.toSet().length, 1000);
  });
}
