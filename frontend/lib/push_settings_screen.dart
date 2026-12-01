import 'dart:async';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';

import 'push_api.dart';
import 'push_account_guard.dart';
import 'push_device_service.dart';

class PushSettingsScreen extends StatefulWidget {
  const PushSettingsScreen({super.key});

  @override
  State<PushSettingsScreen> createState() => _PushSettingsScreenState();
}

class _PushSettingsScreenState extends State<PushSettingsScreen> {
  late final PushApi _api;
  late final PushDeviceService _device;

  StreamSubscription<User?>? _authSubscription;

  final String? _uid = FirebaseAuth.instance.currentUser?.uid;

  PushPreferences? _preferences;

  List<PushDeviceInfo> _devices = [];

  bool _busy = true;
  bool _accountChanged = false;
  bool _permission = false;

  String? _error;

  bool get _valid =>
      mounted &&
      !_accountChanged &&
      PushAccountGuard.allowsRegistration(
        expectedUid: _uid,
        currentUid: FirebaseAuth.instance.currentUser?.uid,
      );

  @override
  void initState() {
    super.initState();

    _api = PushApi();
    _device = PushDeviceService(_api);

    _authSubscription = FirebaseAuth.instance.authStateChanges().listen((user) {
      if (user?.uid != _uid && mounted) {
        setState(() {
          _accountChanged = true;
          _preferences = null;
          _devices = [];
          _busy = false;
          _error = 'Your account has changed.';
        });
      }
    });

    _refresh();
  }

  @override
  void dispose() {
    _authSubscription?.cancel();

    super.dispose();
  }

  Future<void> _refresh() async {
    if (!_valid) return;

    setState(() {
      _busy = true;
      _error = null;
      _preferences = null;
      _devices = [];
    });

    try {
      final preferences = await _api.preferences();

      final devices = await _api.devices();

      final permission = await _device.hasPermission();

      final latest = await _api.preferences();

      if (latest.consentVersion != preferences.consentVersion) {
        throw StateError('Settings changed.');
      }

      if (!_valid) return;

      setState(() {
        _preferences = latest;
        _devices = devices;
        _permission = permission;
      });
    } catch (_) {
      if (_valid) {
        setState(() {
          _error = 'Unable to load settings. Please retry.';
        });
      }
    } finally {
      if (_valid) {
        setState(() => _busy = false);
      }
    }
  }

  Future<bool> _confirm(bool enabled) async {
    return await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: Text(
              enabled ? 'Enable notifications?' : 'Disable notifications?',
            ),
            content: Text(
              enabled
                  ? 'VocaMind can send generic updates '
                        'to this device. Notifications may '
                        'reveal that you use VocaMind. '
                        'They do not contain conversations '
                        'or appointment details.'
                  : 'This will disable push notifications '
                        'for your account and remove all '
                        'registered devices. In-app updates '
                        'will remain available.',
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: Text(enabled ? 'Enable' : 'Disable'),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _toggle(bool enabled) async {
    final current = _preferences;

    if (current == null || _busy || !_valid) return;

    if (!await _confirm(enabled) || !_valid || _busy) return;

    setState(() {
      _busy = true;
      _error = null;
    });

    String? failure;

    try {
      if (enabled) {
        final allowed = await _device.requestPermission();

        if (!allowed) {
          throw StateError('Notification permission was not granted.');
        }
      }

      if (!_valid) return;

      final updated = await _api.setEnabled(enabled, current.consentVersion);

      if (!_valid) return;

      if (enabled) {
        await _device.registerCurrentDevice(updated);
      } else {
        await _device.clearLocalRegistration();
      }
    } catch (_) {
      failure =
          'The change may be incomplete. Check the '
          'current settings and retry if needed.';
    }

    if (!_valid) return;

    await _refresh();

    if (_valid && failure != null) {
      setState(() => _error = failure);
    }
  }

  Future<void> _registerDevice() async {
    final current = _preferences;

    if (current == null || _busy || !_valid) return;

    setState(() {
      _busy = true;
      _error = null;
    });

    String? failure;

    try {
      if (!await _device.requestPermission()) {
        throw StateError('Permission unavailable.');
      }

      await _device.registerCurrentDevice(current);
    } catch (_) {
      failure = 'Unable to register this device. Please retry.';
    }

    if (!_valid) return;

    await _refresh();

    if (_valid && failure != null) {
      setState(() => _error = failure);
    }
  }

  Future<void> _removeDevice(PushDeviceInfo device) async {
    final current = _preferences;

    if (current == null || _busy || !_valid) return;

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Remove device?'),
        content: const Text(
          'This installation will stop receiving '
          'new push notifications from your account.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Remove'),
          ),
        ],
      ),
    );

    if (confirmed != true || !_valid || _busy) return;

    setState(() => _busy = true);

    String? failure;

    try {
      await _api.remove(device.installationId, current.consentVersion);

      if (!_valid) return;

      final localId = await _device.existingInstallationId();

      if (localId == device.installationId) {
        await _device.clearLocalRegistration();
      }
    } catch (_) {
      failure =
          'Device removal may be incomplete. '
          'Refresh and check your registered devices.';
    }

    if (!_valid) return;

    await _refresh();

    if (_valid && failure != null) {
      setState(() => _error = failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final preferences = _preferences;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          IconButton(
            tooltip: 'Refresh',
            onPressed: _busy || !_valid ? null : _refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(
                    Icons.notifications_outlined,
                    size: 36,
                    color: Theme.of(context).colorScheme.primary,
                  ),
                  const SizedBox(height: 16),
                  Text(
                    'Stay updated, privately',
                    style: Theme.of(context).textTheme.headlineSmall,
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    'Choose whether VocaMind sends '
                    'generic updates to your devices.',
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          if (_busy) const LinearProgressIndicator(),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 12),
              child: Text(
                _error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          if (preferences != null) ...[
            Card(
              child: SwitchListTile(
                title: const Text('Push notifications'),
                subtitle: const Text('Optional account-wide preference'),
                value: preferences.enabled,
                onChanged:
                    _busy ||
                        !_valid ||
                        (!preferences.enabled && !_device.supported)
                    ? null
                    : _toggle,
              ),
            ),
            ListTile(
              leading: const Icon(Icons.security),
              title: const Text('Device permission'),
              subtitle: Text(
                _permission ? 'Allowed' : 'Not granted or unavailable',
              ),
            ),
            if (preferences.enabled && _device.supported)
              FilledButton.tonalIcon(
                onPressed: _busy ? null : _registerDevice,
                icon: const Icon(Icons.phone_android),
                label: const Text('Register this device'),
              ),
            const SizedBox(height: 24),
            Text(
              'Registered devices (${_devices.length})',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 12),
            if (_devices.isEmpty)
              const Card(
                child: Padding(
                  padding: EdgeInsets.all(20),
                  child: Text('No devices registered.'),
                ),
              ),
            for (final device in _devices)
              Card(
                child: ListTile(
                  leading: const Icon(Icons.smartphone),
                  title: Text(
                    device.platform == 'android'
                        ? 'Android device'
                        : 'Mobile device',
                  ),
                  subtitle: Text(
                    'Installation '
                    '${device.installationId.substring(0, 8)}',
                  ),
                  trailing: IconButton(
                    tooltip: 'Remove device',
                    onPressed: _busy ? null : () => _removeDevice(device),
                    icon: const Icon(Icons.remove_circle_outline),
                  ),
                ),
              ),
          ],
          const SizedBox(height: 24),
          const Card(
            child: Padding(
              padding: EdgeInsets.all(16),
              child: Text(
                'Privacy notice: push notifications '
                'contain generic update text, not private '
                'conversations or clinical information. '
                'Delivery is not guaranteed and must not '
                'be relied on for emergencies.',
              ),
            ),
          ),
        ],
      ),
    );
  }
}
