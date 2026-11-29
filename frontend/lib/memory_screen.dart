import 'dart:async';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';

import 'design/voca_widgets.dart';
import 'memory_api.dart';

class MemoryScreen extends StatefulWidget {
  final MemoryGateway? gateway;

  const MemoryScreen({super.key, this.gateway});

  @override
  State<MemoryScreen> createState() => _MemoryScreenState();
}

class _MemoryScreenState extends State<MemoryScreen> {
  late final MemoryGateway _api;

  StreamSubscription<User?>? _authSubscription;

  MemorySettings? _settings;

  List<SavedMemory> _items = [];

  bool _busy = true;
  bool _accountChanged = false;

  String? _error;

  @override
  void initState() {
    super.initState();

    _api = widget.gateway ?? MemoryApi();

    if (widget.gateway == null) {
      final uid = FirebaseAuth.instance.currentUser?.uid;

      _authSubscription = FirebaseAuth.instance.authStateChanges().listen((
        user,
      ) {
        if (user?.uid != uid && mounted) {
          setState(() {
            _accountChanged = true;
            _settings = null;
            _items = [];
            _busy = false;
          });
        }
      });
    }

    _refresh();
  }

  @override
  void dispose() {
    _authSubscription?.cancel();
    super.dispose();
  }

  bool get _available => mounted && !_accountChanged;

  Future<void> _refresh() async {
    if (!_available) return;

    setState(() {
      _busy = true;
      _error = null;
      _settings = null;
      _items = [];
    });

    try {
      final settings = await _api.settings();

      final items = settings.enabled ? await _api.items() : <SavedMemory>[];

      final latest = await _api.settings();

      if (latest.consentVersion != settings.consentVersion ||
          latest.enabled != settings.enabled) {
        throw Exception('Memory settings changed.');
      }

      if (!_available) return;

      setState(() {
        _settings = latest;
        _items = items;
        _busy = false;
      });
    } catch (_) {
      if (!_available) return;

      setState(() {
        _busy = false;
        _error = 'Unable to load memory settings. Please refresh.';
      });
    }
  }

  Future<bool> _confirm(String title, String message, String action) async {
    return await showDialog<bool>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: Text(title),
            content: Text(message),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(ctx, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(ctx, true),
                child: Text(action),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _mutate(
    String version,
    Future<void> Function() operation,
  ) async {
    if (!_available || _busy || _settings?.consentVersion != version) {
      return;
    }

    setState(() {
      _busy = true;
      _error = null;
      _settings = null;
      _items = [];
    });

    try {
      await operation();

      if (!_available) return;

      await _refresh();
    } catch (_) {
      if (!_available) return;

      setState(() {
        _busy = false;
        _error =
            'The action could not be confirmed. '
            'Refresh to check its result before retrying.';
      });
    }
  }

  Future<void> _toggle(bool enabled) async {
    final settings = _settings;

    if (settings == null || _busy) return;

    final accepted = await _confirm(
      enabled ? 'Enable personal memory?' : 'Disable memory?',
      enabled
          ? 'Allow Voca Mind to use memories you explicitly save '
                'when relevant to future AI conversations. '
                'Nothing is automatically saved by this feature.'
          : 'This deletes all saved memories from the active '
                'memory database and stops future memory retrieval. '
                'Existing conversations and backups are separate.',
      enabled ? 'Enable memory' : 'Disable and delete',
    );

    if (!accepted || !_available) return;

    await _mutate(
      settings.consentVersion,
      () => _api.setEnabled(enabled, settings.consentVersion),
    );
  }

  Future<void> _add() async {
    final settings = _settings;

    if (settings == null || !settings.enabled || _busy) return;

    final result = await showDialog<Map<String, String>>(
      context: context,
      builder: (_) => const _AddMemoryDialog(),
    );

    if (result == null || !_available) return;

    await _mutate(
      settings.consentVersion,
      () => _api.save(
        result['category']!,
        result['content']!,
        settings.consentVersion,
      ),
    );
  }

  Future<void> _delete(SavedMemory item) async {
    final settings = _settings;

    if (settings == null || _busy) return;

    final accepted = await _confirm(
      'Delete this memory?',
      'This removes the saved memory from future retrieval. '
          'It does not delete previous conversations or backups.',
      'Delete memory',
    );

    if (!accepted || !_available) return;

    await _mutate(
      settings.consentVersion,
      () => _api.remove(item.id, settings.consentVersion),
    );
  }

  Future<void> _clear() async {
    final settings = _settings;

    if (settings == null || _busy) return;

    final accepted = await _confirm(
      'Clear all saved memories?',
      'All saved memories will be deleted from the active '
          'memory database. Memory will remain enabled. '
          'Previous conversations and backups are separate.',
      'Clear all',
    );

    if (!accepted || !_available) return;

    await _mutate(
      settings.consentVersion,
      () => _api.clear(settings.consentVersion),
    );
  }

  IconData _categoryIcon(String category) {
    switch (category) {
      case 'preference':
        return Icons.favorite_outline;
      case 'personal_context':
        return Icons.person_outline;
      case 'ongoing_concern':
        return Icons.chat_bubble_outline;
      case 'goal':
        return Icons.flag_outlined;
      default:
        return Icons.bookmark_outline;
    }
  }

  @override
  Widget build(BuildContext context) {
    final settings = _settings;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Personal memory'),
        actions: [
          IconButton(
            tooltip: 'Refresh memory',
            onPressed: _busy || _accountChanged ? null : _refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: SafeArea(
        child: _accountChanged
            ? const Center(
                child: Text('Account changed. Please close this screen.'),
              )
            : _busy
            ? const Center(child: CircularProgressIndicator())
            : _error != null
            ? VocaEmptyState(
                title: 'Memory unavailable',
                message: _error!,
                icon: Icons.sync_problem,
                action: FilledButton(
                  onPressed: _refresh,
                  child: const Text('Refresh'),
                ),
              )
            : settings == null
            ? const SizedBox.shrink()
            : Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 640),
                  child: ListView(
                    padding: const EdgeInsets.all(20),
                    children: [
                      const VocaBanner(
                        title: 'Remember what matters.',
                        subtitle:
                            'Choose what Voca Mind remembers '
                            'about you. You are in control.',
                        icon: Icons.psychology_outlined,
                      ),
                      const SizedBox(height: 20),
                      Card(
                        child: SwitchListTile(
                          secondary: const Icon(Icons.psychology_outlined),
                          title: const Text('Personal memory'),
                          subtitle: Text(
                            settings.enabled ? 'Enabled' : 'Disabled',
                          ),
                          value: settings.enabled,
                          onChanged: _toggle,
                        ),
                      ),
                      const SizedBox(height: 16),
                      const VocaPrivacyNotice(
                        message:
                            'Only memories you explicitly '
                            'save are stored by this feature. '
                            'Guardians and professionals '
                            'cannot access them through '
                            'the memory API.',
                      ),
                      const SizedBox(height: 24),
                      VocaSectionHeading(
                        title: 'Your saved memories',
                        subtitle: '${_items.length} of 100 memories',
                      ),
                      const SizedBox(height: 12),
                      if (_items.isEmpty)
                        VocaEmptyState(
                          title: 'No saved memories yet',
                          message: settings.enabled
                              ? 'Save something you would '
                                    'like Voca Mind to remember.'
                              : 'Enable memory to start saving.',
                          icon: Icons.bookmark_outline,
                        ),
                      for (final item in _items)
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(16),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Row(
                                  children: [
                                    Icon(_categoryIcon(item.category)),
                                    const SizedBox(width: 10),
                                    Expanded(
                                      child: Text(
                                        memoryCategories[item.category] ??
                                            'Memory',
                                        style: Theme.of(context)
                                            .textTheme
                                            .titleMedium,
                                      ),
                                    ),
                                    IconButton(
                                      tooltip: 'Delete memory',
                                      onPressed: () => _delete(item),
                                      icon: const Icon(Icons.delete_outline),
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 8),
                                Text(item.content),
                              ],
                            ),
                          ),
                        ),
                      const SizedBox(height: 16),
                      FilledButton.icon(
                        onPressed: settings.enabled && _items.length < 100
                            ? _add
                            : null,
                        icon: const Icon(Icons.add),
                        label: const Text('Add a memory'),
                      ),
                      if (_items.isNotEmpty) ...[
                        const SizedBox(height: 12),
                        OutlinedButton.icon(
                          onPressed: _clear,
                          icon: const Icon(Icons.delete_sweep_outlined),
                          label: const Text('Clear all memories'),
                        ),
                      ],
                      const SizedBox(height: 20),
                      const Text(
                        'Memory is separate from your chat '
                        'history. Deleting a memory does not '
                        'delete existing conversations, '
                        'backups or responses already generated.',
                        textAlign: TextAlign.center,
                      ),
                    ],
                  ),
                ),
              ),
      ),
    );
  }
}

class _AddMemoryDialog extends StatefulWidget {
  const _AddMemoryDialog();

  @override
  State<_AddMemoryDialog> createState() => _AddMemoryDialogState();
}

class _AddMemoryDialogState extends State<_AddMemoryDialog> {
  final _controller = TextEditingController();

  String _category = 'preference';

  bool _consent = false;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final content = _controller.text.trim();

    return AlertDialog(
      title: const Text('Add a memory'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            DropdownButton<String>(
              isExpanded: true,
              value: _category,
              items: memoryCategories.entries.map((entry) {
                return DropdownMenuItem(
                  value: entry.key,
                  child: Text(entry.value),
                );
              }).toList(),
              onChanged: (value) {
                if (value != null) {
                  setState(() => _category = value);
                }
              },
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _controller,
              minLines: 3,
              maxLines: 5,
              maxLength: 1000,
              onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(
                labelText: 'What should Voca Mind remember?',
                hintText: 'I prefer a listening-first response.',
              ),
            ),
            const Text(
              'Avoid passwords, financial details and '
              'other information you do not want stored.',
            ),
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              value: _consent,
              title: const Text(
                'I agree to save and use this memory '
                'in relevant future AI conversations.',
              ),
              onChanged: (value) {
                setState(() => _consent = value == true);
              },
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed:
              _consent && content.isNotEmpty && content.runes.length <= 1000
              ? () => Navigator.pop(context, {
                  'category': _category,
                  'content': content,
                })
              : null,
          child: const Text('Save memory'),
        ),
      ],
    );
  }
}
