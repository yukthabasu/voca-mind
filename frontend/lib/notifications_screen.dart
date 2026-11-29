import 'design/voca_widgets.dart';

import 'package:flutter/material.dart';

import 'professional_api.dart';

class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  final api = ProfessionalApi();

  List<Map<String, dynamic>> items = [];
  bool busy = false;
  String? error;

  @override
  void initState() {
    super.initState();
    refresh();
  }

  Future<void> refresh() async {
    if (busy) return;

    setState(() {
      busy = true;
      error = null;
    });

    try {
      final result = await api.notifications();
      if (mounted) setState(() => items = result);
    } catch (_) {
      if (mounted) {
        setState(() {
          items = [];
          error = 'Unable to load notifications.';
        });
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> markRead(String id) async {
    if (busy) return;
    setState(() => busy = true);

    try {
      await api.readNotification(id);
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Unable to update notification.')),
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }

    if (mounted) await refresh();
  }

  String eventTitle(String event) {
    const labels = {
      'support_requested': 'Support request submitted',
      'assignment_proposed': 'Professional assignment proposed',
      'assignment_accepted': 'Assignment accepted',
      'assignment_revoked': 'Assignment revoked',
      'assignment_completed': 'Assignment completed',
      'professional_message': 'New professional message',
      'takeover_requested': 'Professional session requested',
      'takeover_accepted': 'Professional session accepted',
      'takeover_cancelled': 'Professional session cancelled',
      'takeover_ended': 'Professional session ended',
      'appointment_requested': 'New appointment request',
      'appointment_confirmed': 'Appointment confirmed',
      'appointment_rejected': 'Appointment declined',
      'appointment_cancelled': 'Appointment cancelled',
      'appointment_completed': 'Appointment completed',
      'appointment_expired': 'Appointment expired',
    };
    return labels[event] ?? 'Account update';
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          IconButton(
            onPressed: busy ? null : refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: Column(
        children: [
          if (busy) const LinearProgressIndicator(),
          if (error != null)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(error!, style: TextStyle(color: colors.error)),
            ),
          if (!busy && error == null && items.isEmpty)
            const VocaEmptyState(
              title: 'No notifications yet',
              message: 'Your account and support updates will appear here.',
              icon: Icons.notifications_none,
            ),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: items.map((item) {
                final unread = item['read_at'] == null;

                return Card(
                  color: unread ? colors.primaryContainer : colors.surface,
                  child: ListTile(
                    contentPadding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 10,
                    ),
                    textColor: unread
                        ? colors.onPrimaryContainer
                        : colors.onSurface,
                    iconColor: unread
                        ? colors.onPrimaryContainer
                        : colors.onSurfaceVariant,
                    leading: Icon(
                      unread
                          ? Icons.notifications_active
                          : Icons.notifications_none,
                    ),
                    title: Text(eventTitle(item['event_type'].toString())),
                    subtitle: Text(item['created_at']?.toString() ?? ''),
                    trailing: unread
                        ? TextButton(
                            onPressed: busy
                                ? null
                                : () => markRead(item['id'].toString()),
                            child: const Text('Mark read'),
                          )
                        : const Icon(Icons.check),
                  ),
                );
              }).toList(),
            ),
          ),
        ],
      ),
    );
  }
}
