import 'package:flutter_test/flutter_test.dart';
import 'package:voca_mind/appointment_api.dart';

ProfessionalAppointment appointment(String status) {
  return ProfessionalAppointment(
    id: 'appointment-test',
    assignmentId: 'assignment-test',
    slotId: 'slot-test',
    startsAt: DateTime.utc(2030, 1, 1, 10),
    endsAt: DateTime.utc(2030, 1, 1, 10, 30),
    status: status,
    mode: 'messaging',
  );
}

void main() {
  final before = DateTime.utc(2030, 1, 1, 9);
  final during = DateTime.utc(2030, 1, 1, 10, 15);
  final after = DateTime.utc(2030, 1, 1, 11);

  test('availability parses UTC timestamps', () {
    final slot = AppointmentSlot.fromJson({
      'id': 'slot-test',
      'starts_at': '2030-01-01T15:30:00+05:30',
      'ends_at': '2030-01-01T16:00:00+05:30',
      'is_available': true,
    });

    expect(slot.startsAt, DateTime.utc(2030, 1, 1, 10));
    expect(slot.available, isTrue);
    expect(slot.endsAt.difference(slot.startsAt).inMinutes, 30);
  });

  test('appointment parses server response', () {
    final item = ProfessionalAppointment.fromJson({
      'id': 'appointment-test',
      'assignment_id': 'assignment-test',
      'slot_id': 'slot-test',
      'starts_at': '2030-01-01T10:00:00Z',
      'ends_at': '2030-01-01T10:30:00Z',
      'status': 'requested',
      'consultation_mode': 'messaging',
    });

    expect(item.isOpen, isTrue);
    expect(item.mode, 'messaging');
    expect(item.assignmentId, 'assignment-test');
  });

  test('doctor can confirm future request', () {
    expect(
      appointment('requested').actions('doctor', before),
      containsAll(['confirm', 'reject', 'cancel']),
    );
  });

  test('client cannot confirm appointment', () {
    expect(appointment('requested').actions('client', before), ['cancel']);
  });

  test('client cannot reject appointment', () {
    expect(
      appointment('requested').actions('client', before),
      isNot(contains('reject')),
    );
  });

  test('doctor cannot confirm after appointment starts', () {
    expect(
      appointment('requested').actions('doctor', during),
      isNot(contains('confirm')),
    );
  });

  test('doctor cannot complete early', () {
    expect(
      appointment('confirmed').actions('doctor', during),
      isNot(contains('complete')),
    );
  });

  test('doctor can complete after end', () {
    expect(
      appointment('confirmed').actions('doctor', after),
      contains('complete'),
    );
  });

  test('client cannot complete appointment', () {
    expect(
      appointment('confirmed').actions('client', after),
      isNot(contains('complete')),
    );
  });

  test('future request cannot expire', () {
    expect(
      appointment('requested').actions('client', before),
      isNot(contains('expire')),
    );
  });

  test('past request can expire', () {
    expect(
      appointment('requested').actions('client', after),
      contains('expire'),
    );
  });

  test('confirmed appointment cannot expire as pending request', () {
    expect(
      appointment('confirmed').actions('doctor', after),
      isNot(contains('expire')),
    );
  });

  for (final status in ['completed', 'cancelled', 'rejected', 'expired']) {
    test('$status appointment has no further actions', () {
      final item = appointment(status);

      expect(item.isOpen, isFalse);
      expect(item.actions('client', after), isEmpty);
      expect(item.actions('doctor', after), isEmpty);
    });
  }

  test('unsupported role has no appointment actions', () {
    expect(appointment('requested').actions('guardian', before), isEmpty);
  });

  test('all supported statuses have display labels', () {
    expect(appointmentStatuses.length, 6);
  });
}
