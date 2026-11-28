import 'design/voca_widgets.dart';

import 'package:flutter/material.dart';
import 'package:firebase_auth/firebase_auth.dart';

import 'admin_api.dart';

class AdminDashboardScreen extends StatefulWidget {
  const AdminDashboardScreen({super.key});

  @override
  State<AdminDashboardScreen> createState() => _AdminDashboardScreenState();
}

class _AdminDashboardScreenState extends State<AdminDashboardScreen> {
  final AdminApi _api = AdminApi();

  List<Map<String, dynamic>> _applications = [];
  List<Map<String, dynamic>> _professionals = [];
  List<Map<String, dynamic>> _requests = [];

  bool _loading = true;
  bool _busy = false;
  String? _error;
  int _selected = 0;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _refresh() async {
    if (!mounted) return;

    setState(() {
      _loading = true;
      _error = null;
      _applications = [];
      _professionals = [];
      _requests = [];
    });

    try {
      if (!await _api.isAdmin()) {
        throw Exception('Administrator access withdrawn.');
      }

      final results = await Future.wait([
        _api.applications(),
        _api.professionals(),
        _api.supportRequests(),
      ]);

      if (!mounted) return;

      setState(() {
        _applications = results[0];
        _professionals = results[1];
        _requests = results[2];
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;

      setState(() {
        _loading = false;
        _error =
            'Unable to load administrator information. '
            'Check your access and refresh.';
      });
    }
  }

  void _notify(String message) {
    if (!mounted) return;

    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> _perform(Future<dynamic> Function() action) async {
    if (_busy || _loading || _error != null) return;

    setState(() => _busy = true);

    try {
      await action();
      _notify('Administrative action completed.');
    } catch (_) {
      _notify(
        'Action could not be confirmed. '
        'Review refreshed information before retrying.',
      );
    } finally {
      if (mounted) {
        await _refresh();
        if (mounted) {
          setState(() => _busy = false);
        }
      }
    }
  }

  Future<void> _review(Map<String, dynamic> item, String action) async {
    if (_busy || _loading) return;

    String reason = '';

    final result = await showDialog<String>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          title: Text('$action professional'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${item['display_name'] ?? 'Professional'}',
                  style: const TextStyle(fontWeight: FontWeight.bold),
                ),
                Text('Registration: ${item['registration_number']}'),
                const SizedBox(height: 12),
                Text(
                  action == 'approve'
                      ? 'Approve only after independently verifying '
                            'the professional credentials.'
                      : 'This action restricts professional access.',
                ),
                const SizedBox(height: 12),
                TextField(
                  maxLength: 1000,
                  maxLines: 3,
                  onChanged: (value) {
                    update(() => reason = value);
                  },
                  decoration: const InputDecoration(
                    labelText: 'Review reason',
                    helperText: 'Minimum 10 characters',
                    border: OutlineInputBorder(),
                  ),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: reason.trim().length < 10
                  ? null
                  : () => Navigator.pop(dialogContext, reason.trim()),
              child: const Text('Confirm'),
            ),
          ],
        ),
      ),
    );

    if (!mounted || result == null) return;

    await _perform(() => _api.review(item['id'].toString(), action, result));
  }

  Future<void> _assign(Map<String, dynamic> request) async {
    if (_busy || _loading) return;

    if (_professionals.isEmpty) {
      _notify('No eligible professionals available.');
      return;
    }

    final selected = await showDialog<String>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => SimpleDialog(
        title: const Text('Select verified professional'),
        children: [
          const Padding(
            padding: EdgeInsets.all(16),
            child: Text(
              'This creates an assignment proposal. '
              'The client must accept before professional '
              'communication becomes available.',
            ),
          ),
          ..._professionals.map(
            (doctor) => SimpleDialogOption(
              onPressed: () =>
                  Navigator.pop(dialogContext, doctor['id'].toString()),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  '${doctor['display_name']}\n'
                  '${doctor['specialization']}\n'
                  '${doctor['licensing_authority']}',
                ),
              ),
            ),
          ),
          TextButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('Cancel'),
          ),
        ],
      ),
    );

    if (!mounted || selected == null) return;

    final doctor = _professionals.firstWhere(
      (item) => item['id'].toString() == selected,
    );

    final confirmed = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Confirm assignment proposal'),
        content: Text(
          'Professional: ${doctor['display_name']}\n'
          'Client: ${request['client_id']}\n\n'
          'Client consent is still required.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Propose'),
          ),
        ],
      ),
    );

    if (!mounted || confirmed != true) return;

    await _perform(
      () => _api.proposeAssignment(
        clientId: request['client_id'].toString(),
        doctorId: selected,
        supportRequestId: request['id'].toString(),
      ),
    );
  }

  Widget _metric(String label, int value, IconData icon) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, color: Theme.of(context).colorScheme.primary),
            const SizedBox(height: 10),
            Text(
              '$value',
              style: const TextStyle(fontSize: 28, fontWeight: FontWeight.bold),
            ),
            Text(label),
          ],
        ),
      ),
    );
  }

  Widget _overview() {
    final pending = _applications
        .where((item) => item['status'] == 'pending')
        .length;

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        const Text(
          'Platform overview',
          style: TextStyle(fontSize: 25, fontWeight: FontWeight.bold),
        ),
        const SizedBox(height: 8),
        const Text('Restricted administration workspace'),
        const SizedBox(height: 20),
        Row(
          children: [
            Expanded(
              child: _metric(
                'Pending reviews',
                pending,
                Icons.assignment_outlined,
              ),
            ),
            Expanded(
              child: _metric(
                'Professionals loaded',
                _professionals.length,
                Icons.verified_user_outlined,
              ),
            ),
          ],
        ),
        Row(
          children: [
            Expanded(
              child: _metric(
                'Pending requests loaded',
                _requests.length,
                Icons.support_agent,
              ),
            ),
            Expanded(
              child: _metric(
                'Applications',
                _applications.length,
                Icons.folder_open,
              ),
            ),
          ],
        ),
        const SizedBox(height: 16),
        const Card(
          child: ListTile(
            leading: Icon(Icons.shield_outlined),
            title: Text('Privacy and consent'),
            subtitle: Text(
              'Private AI conversations are not available here. '
              'Professional assignments require client acceptance.',
            ),
          ),
        ),
        const SizedBox(height: 12),
        const Text('Support and professional lists show up to 100 records.'),
      ],
    );
  }

  Widget _applicationCard(Map<String, dynamic> item) {
    final pending =
        item['status'] == 'pending' && item['account_status'] == 'pending';

    final active =
        item['status'] == 'approved' &&
        item['account_status'] == 'active' &&
        item['is_verified'] == true;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${item['display_name'] ?? 'Unnamed professional'}',
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            Text('Specialization: ${item['specialization']}'),
            Text('Registration: ${item['registration_number']}'),
            Text('Authority: ${item['licensing_authority']}'),
            Text('Application: ${item['status']}'),
            Text('Account: ${item['account_status']}'),
            Text('Verified: ${item['is_verified']}'),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                if (pending)
                  FilledButton(
                    onPressed: _busy ? null : () => _review(item, 'approve'),
                    child: const Text('Approve'),
                  ),
                if (pending)
                  OutlinedButton(
                    onPressed: _busy ? null : () => _review(item, 'reject'),
                    child: const Text('Reject'),
                  ),
                if (active)
                  OutlinedButton(
                    onPressed: _busy ? null : () => _review(item, 'suspend'),
                    child: const Text('Suspend'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _listPage(
    String title,
    List<Map<String, dynamic>> items,
    Widget Function(Map<String, dynamic>) builder,
  ) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text(
          title,
          style: const TextStyle(fontSize: 24, fontWeight: FontWeight.bold),
        ),
        const SizedBox(height: 16),
        if (items.isEmpty)
          const Padding(
            padding: EdgeInsets.all(24),
            child: Center(child: Text('No records available.')),
          ),
        ...items.map(builder),
      ],
    );
  }

  Widget _content() {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }

    if (_error != null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(_error!, textAlign: TextAlign.center),
              const SizedBox(height: 16),
              FilledButton(onPressed: _refresh, child: const Text('Retry')),
            ],
          ),
        ),
      );
    }

    switch (_selected) {
      case 1:
        return _listPage(
          'Professional applications',
          _applications,
          _applicationCard,
        );
      case 2:
        return _listPage(
          'Verified professionals',
          _professionals,
          (item) => Card(
            child: ListTile(
              leading: const Icon(Icons.verified_user),
              title: Text('${item['display_name']}'),
              subtitle: Text(
                '${item['specialization']}\n'
                '${item['licensing_authority']}',
              ),
            ),
          ),
        );
      case 3:
        return _listPage(
          'Pending support requests',
          _requests,
          (item) => Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Professional support requested',
                    style: TextStyle(fontWeight: FontWeight.bold),
                  ),
                  Text('Client: ${item['client_id']}'),
                  Text('Source: ${item['source']}'),
                  Text('Requested: ${item['created_at']}'),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: _busy ? null : () => _assign(item),
                    icon: const Icon(Icons.person_add),
                    label: const Text('Propose assignment'),
                  ),
                ],
              ),
            ),
          ),
        );
      default:
        return _overview();
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Row(
          children: [
            VocaLogo(size: 32),
            SizedBox(width: 10),
            Flexible(
              child: Text('Administration', overflow: TextOverflow.ellipsis),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Refresh',
            onPressed: _busy || _loading ? null : _refresh,
            icon: const Icon(Icons.refresh),
          ),
          IconButton(
            tooltip: 'Logout',
            onPressed: _busy
                ? null
                : () async {
                    await FirebaseAuth.instance.signOut();
                  },
            icon: const Icon(Icons.logout),
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 900),
            child: _content(),
          ),
        ),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _selected,
        onDestinationSelected: (index) {
          setState(() => _selected = index);
        },
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.dashboard_outlined),
            label: 'Overview',
          ),
          NavigationDestination(
            icon: Icon(Icons.assignment_outlined),
            label: 'Reviews',
          ),
          NavigationDestination(
            icon: Icon(Icons.verified_user_outlined),
            label: 'Experts',
          ),
          NavigationDestination(
            icon: Icon(Icons.support_agent),
            label: 'Support',
          ),
        ],
      ),
    );
  }
}
