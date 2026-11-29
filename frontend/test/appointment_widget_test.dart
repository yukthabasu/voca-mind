import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voca_mind/appointment_api.dart';
import 'package:voca_mind/appointment_screen.dart';

class FakeAppointmentGateway implements AppointmentGateway {
  bool fail = false;
  int bookings = 0;
  int withdrawals = 0;
  int refreshes = 0;

  final actions = <String>[];
  final slotList = <AppointmentSlot>[];
  final appointmentList = <ProfessionalAppointment>[];

  @override
  Future<List<AppointmentSlot>> slots(String role, String? assignmentId) async {
    if (fail) throw Exception('Synthetic failure');
    return List.of(slotList);
  }

  @override
  Future<List<ProfessionalAppointment>> appointments(String role) async {
    refreshes++;
    if (fail) throw Exception('Synthetic failure');
    return List.of(appointmentList);
  }

  @override
  Future<void> publish(DateTime startsAt) async {}

  @override
  Future<void> withdraw(String slotId) async {
    withdrawals++;
    slotList.removeWhere((slot) => slot.id == slotId);
  }

  @override
  Future<void> book(String assignmentId, String slotId) async {
    bookings++;

    final slot = slotList.firstWhere((item) => item.id == slotId);

    appointmentList.add(
      ProfessionalAppointment(
        id: 'appointment-test',
        assignmentId: assignmentId,
        slotId: slotId,
        startsAt: slot.startsAt,
        endsAt: slot.endsAt,
        status: 'requested',
        mode: 'messaging',
      ),
    );

    slotList.removeWhere((item) => item.id == slotId);
  }

  @override
  Future<void> action(String id, String role, String action) async {
    actions.add(action);
  }
}

AppointmentSlot futureSlot() {
  final start = DateTime.now().toUtc().add(const Duration(days: 2));

  return AppointmentSlot(
    id: 'slot-test',
    startsAt: start,
    endsAt: start.add(const Duration(minutes: 30)),
    available: true,
  );
}

Future<void> openScreen(
  WidgetTester tester,
  FakeAppointmentGateway api, {
  String role = 'client',
  String? assignmentId,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      home: AppointmentScreen(
        role: role,
        assignmentId: assignmentId,
        gateway: api,
      ),
    ),
  );

  await tester.pumpAndSettle();
}

void main() {
  testWidgets('client appointment screen loads', (tester) async {
    final api = FakeAppointmentGateway();

    await openScreen(tester, api);

    expect(find.text('Appointments'), findsOneWidget);
    expect(find.text('Make time for yourself'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('doctor availability controls load', (tester) async {
    final api = FakeAppointmentGateway();

    await openScreen(tester, api, role: 'doctor');

    expect(find.text('Your consultation schedule'), findsOneWidget);

    expect(find.text('Publish availability'), findsOneWidget);

    expect(tester.takeException(), isNull);
  });

  testWidgets('client cannot publish availability', (tester) async {
    final api = FakeAppointmentGateway();

    await openScreen(tester, api);

    expect(find.text('Publish availability'), findsNothing);
  });

  testWidgets('client booking requires confirmation', (tester) async {
    final api = FakeAppointmentGateway();
    api.slotList.add(futureSlot());

    await openScreen(tester, api, assignmentId: 'assignment-test');

    final button = find.widgetWithText(FilledButton, 'Request appointment');

    await tester.scrollUntilVisible(
      button,
      150,
      scrollable: find.byType(Scrollable).first,
    );

    await tester.ensureVisible(button);
    await tester.pumpAndSettle();

    expect(button.hitTestable(), findsOneWidget);

    await tester.tap(button);
    await tester.pumpAndSettle();

    expect(find.byType(AlertDialog), findsOneWidget);
    expect(api.bookings, 0);
    expect(find.textContaining('I consent to requesting'), findsOneWidget);
  });

  testWidgets('loading failure hides private appointment data', (tester) async {
    final api = FakeAppointmentGateway()..fail = true;

    await openScreen(tester, api);

    expect(
      find.text('Unable to load appointments. Please refresh.'),
      findsOneWidget,
    );

    expect(find.text('Make time for yourself'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('refresh recovers after loading failure', (tester) async {
    final api = FakeAppointmentGateway()..fail = true;

    await openScreen(tester, api);

    api.fail = false;

    await tester.tap(find.byTooltip('Refresh appointments'));

    await tester.pumpAndSettle();

    expect(find.text('Make time for yourself'), findsOneWidget);
    expect(api.refreshes, 2);
    expect(tester.takeException(), isNull);
  });

  testWidgets('client history does not expose availability controls', (
    tester,
  ) async {
    final api = FakeAppointmentGateway();

    await openScreen(tester, api);

    expect(find.text('Available time slots'), findsNothing);
    expect(find.text('Filter by date'), findsNothing);
  });

  testWidgets('assigned client can browse available slots', (tester) async {
    final api = FakeAppointmentGateway();
    api.slotList.add(futureSlot());

    await openScreen(tester, api, assignmentId: 'assignment-test');

    expect(find.text('Available time slots'), findsOneWidget);
    expect(find.text('Filter by date'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
