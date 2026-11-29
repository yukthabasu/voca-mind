import 'dart:async';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';

import 'appointment_api.dart';
import 'design/voca_widgets.dart';
import 'professional_chat_screen.dart';
import 'professional_consent.dart';

class AppointmentScreen extends StatefulWidget {
  final String role;
  final String? assignmentId;
  final AppointmentGateway? gateway;

  const AppointmentScreen({
    super.key,
    required this.role,
    this.assignmentId,
    this.gateway,
  });

  @override
  State<AppointmentScreen> createState() => _AppointmentScreenState();
}

class _AppointmentScreenState extends State<AppointmentScreen> {
  late final AppointmentGateway api;
  StreamSubscription<User?>? authSubscription;

  List<AppointmentSlot> slots = [];
  List<ProfessionalAppointment> appointments = [];

  bool busy = false;
  bool loaded = false;
  bool accountChanged = false;
  String? error;

  DateTime? selectedDate;

  bool get isDoctor => widget.role == 'doctor';

  @override
  void initState() {
    super.initState();

    api = widget.gateway ?? AppointmentApi();

    if (widget.gateway == null) {
      final uid = FirebaseAuth.instance.currentUser?.uid;

      authSubscription = FirebaseAuth.instance.authStateChanges().listen((
        user,
      ) {
        if (user?.uid != uid && mounted) {
          setState(() {
            accountChanged = true;
            loaded = false;
            slots = [];
            appointments = [];
            error = 'Account changed. Please reopen appointments.';
          });
        }
      });
    }

    refresh();
  }

  @override
  void dispose() {
    authSubscription?.cancel();
    super.dispose();
  }

  Future<void> refresh() async {
    if (busy || accountChanged) return;

    setState(() {
      busy = true;
      loaded = false;
      error = null;
      slots = [];
      appointments = [];
    });

    try {
      final history = await api.appointments(widget.role);
      final availability = await api.slots(widget.role, widget.assignmentId);

      if (!mounted || accountChanged) return;

      setState(() {
        appointments = history;
        slots = availability;
        loaded = true;
      });
    } catch (_) {
      if (mounted && !accountChanged) {
        setState(() {
          error = 'Unable to load appointments. Please refresh.';
        });
      }
    } finally {
      if (mounted) {
        setState(() => busy = false);
      }
    }
  }

  String formatDate(DateTime value) {
    final local = value.toLocal();
    return MaterialLocalizations.of(context).formatFullDate(local);
  }

  String formatTime(DateTime value) {
    return MaterialLocalizations.of(context)
        .formatTimeOfDay(TimeOfDay.fromDateTime(value.toLocal()));
  }

  String formatSlot(DateTime start, DateTime end) {
    return '${formatDate(start)}\n'
        '${formatTime(start)} – ${formatTime(end)}';
  }

  Future<void> perform(
    String title,
    String explanation,
    Future<void> Function() operation,
  ) async {
    if (busy || !loaded || accountChanged) return;

    setState(() => busy = true);

    final confirmed = await confirmProfessionalAction(
      context,
      title,
      explanation,
    );

    if (!mounted) return;

    if (!confirmed || accountChanged) {
      setState(() => busy = false);
      return;
    }

    bool failed = false;

    try {
      await operation();
    } catch (_) {
      failed = true;
    }

    if (!mounted || accountChanged) return;

    setState(() => busy = false);

    await refresh();

    if (!mounted || accountChanged) return;

    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          failed
              ? 'Action could not be confirmed. Check the refreshed status.'
              : 'Appointment updated.',
        ),
      ),
    );
  }

  Future<void> chooseDate() async {
    final now = DateTime.now();

    final value = await showDatePicker(
      context: context,
      initialDate: selectedDate ?? now,
      firstDate: DateUtils.dateOnly(now),
      lastDate: now.add(const Duration(days: 90)),
    );

    if (value != null && mounted && !accountChanged) {
      setState(() => selectedDate = value);
    }
  }

  Future<void> publishSlot() async {
    if (busy || !loaded || accountChanged) return;

    final now = DateTime.now();

    final date = await showDatePicker(
      context: context,
      initialDate: now,
      firstDate: DateUtils.dateOnly(now),
      lastDate: now.add(const Duration(days: 90)),
    );

    if (date == null || !mounted || accountChanged) return;

    final time = await showTimePicker(
      context: context,
      initialTime: const TimeOfDay(hour: 10, minute: 0),
    );

    if (time == null || !mounted || accountChanged) return;

    final start = DateTime(
      date.year,
      date.month,
      date.day,
      time.hour,
      time.minute,
    );

    final utc = start.toUtc();

    if (utc.minute % 30 != 0 ||
        !start.isAfter(DateTime.now()) ||
        start.isAfter(DateTime.now().add(const Duration(days: 90)))) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Choose a future half-hour slot within the next 90 days.',
          ),
        ),
      );
      return;
    }

    await perform(
      'Publish availability',
      'Publish this 30-minute messaging consultation slot?\n\n'
          '${formatSlot(start, start.add(const Duration(minutes: 30)))}',
      () => api.publish(start),
    );
  }

  Widget slotCard(AppointmentSlot slot) {
    final reserved = appointments.any(
      (item) => item.slotId == slot.id && item.isOpen,
    );

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              formatSlot(slot.startsAt, slot.endsAt),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 8),
            Text(
              reserved
                  ? 'Reserved'
                  : slot.available
                  ? 'Available'
                  : 'Withdrawn',
            ),
            if (isDoctor && slot.available && !reserved)
              OutlinedButton(
                onPressed: busy
                    ? null
                    : () => perform(
                        'Withdraw availability',
                        'Remove this unreserved time slot?',
                        () => api.withdraw(slot.id),
                      ),
                child: const Text('Withdraw slot'),
              ),
            if (!isDoctor && slot.available && widget.assignmentId != null)
              FilledButton.icon(
                onPressed: busy
                    ? null
                    : () => perform(
                        'Request appointment',
                        'I consent to requesting a 30-minute messaging '
                            'consultation with my assigned professional.\n\n'
                            '${formatSlot(slot.startsAt, slot.endsAt)}\n\n'
                            'Confirmation is required. My private AI '
                            'conversations will not be shared automatically.',
                        () => api.book(widget.assignmentId!, slot.id),
                      ),
                icon: const Icon(Icons.event_available),
                label: const Text('Request appointment'),
              ),
          ],
        ),
      ),
    );
  }

  Widget appointmentCard(ProfessionalAppointment item) {
    final actions = item.actions(widget.role, DateTime.now());

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.event_note_outlined),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    appointmentStatuses[item.status] ?? 'Unknown status',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Text(formatSlot(item.startsAt, item.endsAt)),
            const SizedBox(height: 6),
            Text(
              item.mode == 'messaging'
                  ? 'Messaging consultation'
                  : 'Consultation mode unavailable',
            ),
            SelectableText('Assignment: ${item.assignmentId}'),
            if (actions.isNotEmpty)
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: actions.map((action) {
                  final label =
                      '${action[0].toUpperCase()}${action.substring(1)}';

                  return OutlinedButton(
                    onPressed: busy
                        ? null
                        : () => perform(
                            '$label appointment',
                            '$label this appointment?\n\n'
                                '${formatSlot(item.startsAt, item.endsAt)}',
                            () => api.action(item.id, widget.role, action),
                          ),
                    child: Text(label),
                  );
                }).toList(),
              ),
            if (item.status == 'confirmed' && item.mode == 'messaging')
              TextButton.icon(
                onPressed: busy
                    ? null
                    : () async {
                        await Navigator.push(
                          context,
                          MaterialPageRoute(
                            builder: (_) => ProfessionalChatScreen(
                              assignmentId: item.assignmentId,
                              role: widget.role,
                            ),
                          ),
                        );
                        if (mounted) await refresh();
                      },
                icon: const Icon(Icons.chat_outlined),
                label: const Text('Open professional messaging'),
              ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final visibleSlots = slots.where((slot) {
      return selectedDate == null ||
          DateUtils.isSameDay(slot.startsAt.toLocal(), selectedDate);
    }).toList();

    final open = appointments.where((item) => item.isOpen).toList()
      ..sort((a, b) => a.startsAt.compareTo(b.startsAt));

    final history = appointments.where((item) => !item.isOpen).toList();

    return Scaffold(
      appBar: AppBar(
        title: const Text('Appointments'),
        actions: [
          IconButton(
            tooltip: 'Refresh appointments',
            onPressed: busy || accountChanged ? null : refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (busy) const LinearProgressIndicator(),
            if (error != null)
              Padding(padding: const EdgeInsets.all(12), child: Text(error!)),
            if (loaded && !accountChanged) ...[
              VocaBanner(
                title: isDoctor
                    ? 'Your consultation schedule'
                    : 'Make time for yourself',
                subtitle: isDoctor
                    ? 'Publish availability and manage consultation requests.'
                    : 'Arrange a messaging consultation with your '
                          'assigned professional.',
                icon: Icons.calendar_month_outlined,
              ),
              const SizedBox(height: 16),
              const VocaPrivacyNotice(
                message:
                    'All times are displayed in your device timezone. '
                    'Appointments require confirmation. Messaging is not '
                    'an emergency service or a guarantee of immediate replies.',
              ),
              const SizedBox(height: 20),
              if (isDoctor)
                FilledButton.icon(
                  onPressed: busy ? null : publishSlot,
                  icon: const Icon(Icons.add),
                  label: const Text('Publish availability'),
                ),
              if (isDoctor || widget.assignmentId != null) ...[
                const SizedBox(height: 20),
                VocaSectionHeading(
                  title: isDoctor
                      ? 'Your availability'
                      : 'Available time slots',
                  subtitle: '30-minute messaging consultations',
                ),
                Wrap(
                  spacing: 8,
                  children: [
                    OutlinedButton.icon(
                      onPressed: busy ? null : chooseDate,
                      icon: const Icon(Icons.calendar_today_outlined),
                      label: Text(
                        selectedDate == null
                            ? 'Filter by date'
                            : formatDate(selectedDate!),
                      ),
                    ),
                    if (selectedDate != null)
                      TextButton(
                        onPressed: busy
                            ? null
                            : () => setState(() => selectedDate = null),
                        child: const Text('Show all dates'),
                      ),
                  ],
                ),
                if (visibleSlots.isEmpty)
                  const VocaEmptyState(
                    title: 'No available slots',
                    message: 'Choose another date or refresh later.',
                    icon: Icons.event_busy_outlined,
                  ),
                ...visibleSlots.map(slotCard),
              ],
              const SizedBox(height: 24),
              VocaSectionHeading(
                title: 'Open appointments (${open.length})',
                subtitle: 'Requested and confirmed consultations',
              ),
              if (open.isEmpty)
                const VocaEmptyState(
                  title: 'No open appointments',
                  message: 'Your scheduled consultations will appear here.',
                ),
              ...open.map(appointmentCard),
              const SizedBox(height: 24),
              VocaSectionHeading(
                title: 'Appointment history (${history.length})',
                subtitle: 'Up to 100 recent appointments',
              ),
              if (history.isEmpty)
                const VocaEmptyState(
                  title: 'No previous appointments',
                  message: 'Closed appointments will appear here.',
                ),
              ...history.map(appointmentCard),
            ],
          ],
        ),
      ),
    );
  }
}
