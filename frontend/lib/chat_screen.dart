import 'design/voca_widgets.dart';
import 'professional_dashboard_screen.dart';
import 'professional_consent.dart';
import 'professional_api.dart';
import 'support_offer.dart';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';
import 'package:speech_to_text/speech_to_text.dart' as stt;
import 'package:flutter_tts/flutter_tts.dart';

import 'api_service.dart';
import 'chat_history_screen.dart';
import 'voice_preferences.dart';

class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key});

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final TextEditingController _controller = TextEditingController();
  final ScrollController _scrollController = ScrollController();

  final ApiService _api = ApiService();
  final stt.SpeechToText _speech = stt.SpeechToText();
  final FlutterTts _flutterTts = FlutterTts();

  final List<Map<String, String>> _messages = [];

  String? _conversationId;
  bool _isLoading = false;
  bool _isInitializing = true;
  bool _isListening = false;
  bool _isSpeaking = false;
  bool _speechReady = false;
  bool _voiceEnabled = true;
  double _speechSpeed = 0.48;
  String _voiceLanguage = 'en-IN';

  String? _error;

  @override
  void initState() {
    super.initState();

    _initializeVoice();
    _initializeConversation();
  }

  // ==========================================
  // TEXT TO SPEECH INITIALIZATION
  // ==========================================

  Future<void> _initializeVoice() async {
    try {
      final enabled = await VoicePreferences.getVoiceEnabled();
      final speed = await VoicePreferences.getSpeechSpeed();
      final language = await VoicePreferences.getLanguage();
      if (!mounted) return;
      setState(() {
        _voiceEnabled = enabled;
        _speechSpeed = speed;
        _voiceLanguage = language;
      });
    } catch (e) {
      debugPrint('Unable to load voice preferences: $e');
    }
    await _initializeTts();
  }

  Future<void> _initializeTts() async {
    try {
      await _flutterTts.setLanguage(_voiceLanguage);
      await _flutterTts.setSpeechRate(_speechSpeed);
      await _flutterTts.setPitch(1.0);
      await _flutterTts.setVolume(1.0);

      _flutterTts.setStartHandler(() {
        if (mounted) {
          setState(() => _isSpeaking = true);
        }
      });

      _flutterTts.setCompletionHandler(() {
        if (mounted) {
          setState(() => _isSpeaking = false);
        }
      });

      _flutterTts.setCancelHandler(() {
        if (mounted) {
          setState(() => _isSpeaking = false);
        }
      });

      _flutterTts.setErrorHandler((message) {
        if (mounted) {
          setState(() => _isSpeaking = false);
        }
      });
    } catch (e) {
      debugPrint('TTS initialization error: $e');
    }
  }

  Future<void> _speakText(String text) async {
    if (text.trim().isEmpty) return;

    try {
      await _flutterTts.stop();

      if (!mounted) return;
      await _flutterTts.setLanguage(_voiceLanguage);
      await _flutterTts.setSpeechRate(_speechSpeed);
      await _flutterTts.speak(text);
    } catch (e) {
      debugPrint('Speech error: $e');
    }
  }

  Future<void> _stopSpeaking() async {
    try {
      await _flutterTts.stop();
    } catch (e) {
      debugPrint('Unable to stop speech: $e');
    }

    if (mounted) {
      setState(() => _isSpeaking = false);
    }
  }

  Future<void> _toggleVoice() async {
    final enabled = !_voiceEnabled;
    if (!enabled) await _stopSpeaking();
    if (!mounted) return;
    setState(() => _voiceEnabled = enabled);
    try {
      await VoicePreferences.setVoiceEnabled(enabled);
    } catch (e) {
      debugPrint('Unable to save voice preference: $e');
    }
  }

  // ==========================================
  // CONVERSATION MANAGEMENT
  // ==========================================

  Future<void> _initializeConversation() async {
    if (_isInitializing && _conversationId != null) return;

    await _stopListening();
    await _stopSpeaking();

    if (!mounted) return;

    setState(() {
      _supportOffer = null;
      _humanTakeover = false;
      _isInitializing = true;
      _error = null;
      _conversationId = null;
      _messages.clear();
      _controller.clear();
    });

    try {
      final id = await _api.createConversation();

      if (!mounted) return;

      setState(() {
        _conversationId = id;
        _isInitializing = false;
      });
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _isInitializing = false;
        _error = e.toString();
      });
    }
  }

  // Refresh the current conversation after a failed request.
  // Fetches saved messages instead of resending the previous POST.
  Future<void> _refreshConversation() async {
    final id = _conversationId;
    if (id == null || _isLoading || _isInitializing) return;

    setState(() {
      _supportOffer = null;
      _humanTakeover = false;
      _isInitializing = true;
      _error = null;
    });

    try {
      final savedMessages = await _api.getMessages(id);
      if (!mounted || _conversationId != id) return;

      setState(() {
        _messages
          ..clear()
          ..addAll(
            savedMessages.map(
              (item) => {
                'role': item['role']?.toString() ?? '',
                'content': item['content']?.toString() ?? '',
              },
            ),
          );
        _isInitializing = false;
      });
      _scrollToBottom();

      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Chat refreshed from saved history. '
            'If your last message is missing, it may not have been saved.',
          ),
          duration: Duration(seconds: 5),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _isInitializing = false;
        _error = e.toString();
      });
    }
  }

  // Load an existing conversation.
  Future<void> _loadConversation(String conversationId) async {
    await _stopListening();
    await _stopSpeaking();

    if (!mounted) return;

    setState(() {
      _supportOffer = null;
      _humanTakeover = false;
      _isInitializing = true;
      _error = null;
    });

    try {
      final savedMessages = await _api.getMessages(conversationId);

      if (!mounted) return;

      setState(() {
        _conversationId = conversationId;
        _controller.clear();

        _messages
          ..clear()
          ..addAll(
            savedMessages.map(
              (message) => {
                'role': message['role']?.toString() ?? '',
                'content': message['content']?.toString() ?? '',
              },
            ),
          );

        _isInitializing = false;
      });

      _scrollToBottom();
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _isInitializing = false;
        _error = e.toString();
      });
    }
  }

  // Open chat history.
  Future<void> _openHistory() async {
    if (_isLoading || _isInitializing) return;

    await _stopListening();
    await _stopSpeaking();

    if (!mounted) return;

    final selectedId = await Navigator.push<String>(
      context,
      MaterialPageRoute(builder: (context) => const ChatHistoryScreen()),
    );

    if (!mounted || selectedId == null) return;

    await _loadConversation(selectedId);
  }

  // ==========================================
  // SPEECH TO TEXT
  // ==========================================

  Future<void> _startListening() async {
    if (_isLoading || _isInitializing || _conversationId == null) {
      return;
    }

    try {
      if (_isSpeaking) {
        await _stopSpeaking();
      }

      if (!_speechReady) {
        final available = await _speech.initialize(
          onStatus: (status) {
            if (!mounted) return;

            if (status == 'done' || status == 'notListening') {
              setState(() => _isListening = false);
            }
          },
          onError: (error) {
            if (!mounted) return;

            setState(() => _isListening = false);

            ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(
                content: Text('Speech recognition error: ${error.errorMsg}'),
              ),
            );
          },
        );

        if (!mounted) return;

        if (!available) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text(
                'Speech recognition is unavailable. '
                'Check microphone permission and Google speech services.',
              ),
            ),
          );
          return;
        }

        _speechReady = true;
      }

      await _speech.listen(
        onResult: (result) {
          if (!mounted) return;

          _controller.text = result.recognizedWords;

          _controller.selection = TextSelection.collapsed(
            offset: _controller.text.length,
          );

          if (result.finalResult) {
            setState(() => _isListening = false);
          }
        },
        listenOptions: stt.SpeechListenOptions(
          partialResults: true,
          cancelOnError: true,
        ),
      );

      if (!mounted) return;

      setState(() {
        _isListening = _speech.isListening;
      });
    } catch (e) {
      if (!mounted) return;

      setState(() => _isListening = false);

      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text('Unable to start microphone: $e')));
    }
  }

  Future<void> _stopListening() async {
    if (_speech.isListening) {
      await _speech.stop();
    }

    if (mounted) {
      setState(() => _isListening = false);
    }
  }

  Future<void> _toggleListening() async {
    if (_isListening) {
      await _stopListening();
    } else {
      await _startListening();
    }
  }

  // ==========================================
  // SEND MESSAGE
  // ==========================================

  SupportOffer? _supportOffer;
  bool _supportBusy = false;
  bool _humanTakeover = false;

  Future<void> _requestSuggestedSupport() async {
    if (_supportBusy || _supportOffer == null) return;

    final uid = FirebaseAuth.instance.currentUser?.uid;
    final conversationId = _conversationId;
    final offer = _supportOffer;

    if (uid == null) return;

    setState(() => _supportBusy = true);

    try {
      final confirmed = await confirmProfessionalAction(
        context,
        'Request professional support',
        'This creates a support request for platform review. '
            'Your private AI conversations will not be forwarded. '
            'This is not an emergency service or a guarantee of an immediate reply.',
      );

      if (!mounted ||
          !confirmed ||
          FirebaseAuth.instance.currentUser?.uid != uid ||
          _conversationId != conversationId ||
          _supportOffer != offer) {
        return;
      }

      await ProfessionalApi().requestSupport(source: 'ai_suggestion');

      if (!mounted || FirebaseAuth.instance.currentUser?.uid != uid) return;

      setState(() => _supportOffer = null);

      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Support request submitted.')),
      );
    } catch (_) {
      if (!mounted) return;

      setState(() => _supportOffer = null);

      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Request status uncertain. Check Professional Support before retrying.',
          ),
        ),
      );
    } finally {
      if (mounted) {
        setState(() => _supportBusy = false);
      }
    }
  }

  Future<void> _sendMessage() async {
    if (_isListening) {
      await _stopListening();
    }

    final message = _controller.text.trim();

    if (message.isEmpty ||
        _isLoading ||
        _isInitializing ||
        _conversationId == null) {
      return;
    }

    await _stopSpeaking();

    if (!mounted) return;

    setState(() {
      _supportOffer = null;
      _messages.add({'role': 'user', 'content': message});

      _isLoading = true;
      _error = null;
    });

    _controller.clear();
    _scrollToBottom();

    try {
      final result = await _api.sendMessageDetailed(
        conversationId: _conversationId!,
        message: message,
      );

      final reply = result['reply'] as String;

      if (!mounted) return;

      setState(() {
        _supportOffer = SupportOffer.fromJson(result['support_offer']);
        _humanTakeover = result['is_human_takeover'] == true;
        _messages.add({'role': 'assistant', 'content': reply});

        _isLoading = false;
      });

      _scrollToBottom();

      // Automatically speak the assistant response.
      if (_voiceEnabled) {
        await _speakText(reply);
      }
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _isLoading = false;
        _error = e.toString();
      });

      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Message status is uncertain. '
            'Use Refresh Chat to check saved messages before sending again.',
          ),
          duration: Duration(seconds: 6),
        ),
      );
    }
  }

  // ==========================================
  // SCROLL MANAGEMENT
  // ==========================================

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scrollController.hasClients) return;

      _scrollController.animateTo(
        _scrollController.position.maxScrollExtent,
        duration: const Duration(milliseconds: 250),
        curve: Curves.easeOut,
      );
    });
  }

  // ==========================================
  // DISPOSE
  // ==========================================

  @override
  void dispose() {
    _speech.cancel();
    _flutterTts.stop();

    _controller.dispose();
    _scrollController.dispose();

    super.dispose();
  }

  // ==========================================
  // USER INTERFACE
  // ==========================================

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;

    final canInteract =
        !_isLoading && !_isInitializing && _conversationId != null;

    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: [
            const VocaLogo(size: 34),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'voca mind',
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.titleMedium,
                  ),
                  Text(
                    'AI companion',
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodySmall,
                  ),
                ],
              ),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: _voiceEnabled ? 'Disable voice' : 'Enable voice',
            onPressed: _toggleVoice,
            icon: Icon(
              _voiceEnabled
                  ? Icons.volume_up_outlined
                  : Icons.volume_off_outlined,
            ),
          ),
          if (_isSpeaking)
            IconButton(
              tooltip: 'Stop speaking',
              onPressed: _stopSpeaking,
              icon: const Icon(Icons.stop_circle_outlined),
            ),
          PopupMenuButton<String>(
            tooltip: 'Conversation options',
            onSelected: (value) {
              if (!canInteract) return;
              if (value == 'history') {
                _openHistory();
              } else if (value == 'new') {
                _initializeConversation();
              }
            },
            itemBuilder: (_) => [
              PopupMenuItem(
                value: 'history',
                enabled: canInteract,
                child: const ListTile(
                  leading: Icon(Icons.history),
                  title: Text('Chat history'),
                  contentPadding: EdgeInsets.zero,
                ),
              ),
              PopupMenuItem(
                value: 'new',
                enabled: canInteract,
                child: const ListTile(
                  leading: Icon(Icons.add_comment_outlined),
                  title: Text('New conversation'),
                  contentPadding: EdgeInsets.zero,
                ),
              ),
            ],
          ),
        ],
      ),
      body: Column(
        children: [
          if (_isInitializing) const LinearProgressIndicator(),

          Expanded(
            child: Column(
              children: [
                if (_error != null || _supportOffer != null || _humanTakeover)
                  Flexible(
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 16,
                        vertical: 8,
                      ),
                      child: Column(
                        children: [
                          if (_error != null)
                            Container(
                              width: double.infinity,
                              padding: const EdgeInsets.all(16),
                              decoration: BoxDecoration(
                                color: colors.errorContainer,
                                borderRadius: BorderRadius.circular(18),
                              ),
                              child: Column(
                                children: [
                                  Text(
                                    _error!,
                                    style: TextStyle(
                                      color: colors.onErrorContainer,
                                    ),
                                  ),
                                  if (_conversationId == null)
                                    TextButton(
                                      onPressed: _isInitializing
                                          ? null
                                          : _initializeConversation,
                                      child: const Text('Retry'),
                                    )
                                  else
                                    TextButton.icon(
                                      onPressed: (_isInitializing || _isLoading)
                                          ? null
                                          : _refreshConversation,
                                      icon: const Icon(Icons.refresh),
                                      label: const Text('Refresh chat'),
                                    ),
                                ],
                              ),
                            ),

                          if (_supportOffer != null)
                            Card(
                              child: Padding(
                                padding: const EdgeInsets.all(18),
                                child: Column(
                                  crossAxisAlignment:
                                      CrossAxisAlignment.stretch,
                                  children: [
                                    const VocaSectionHeading(
                                      title: 'Additional support',
                                    ),
                                    const SizedBox(height: 10),
                                    Text(_supportOffer!.message),
                                    const SizedBox(height: 14),
                                    FilledButton(
                                      onPressed:
                                          (_supportBusy ||
                                              _isLoading ||
                                              _isInitializing)
                                          ? null
                                          : _requestSuggestedSupport,
                                      child: const Text(
                                        'Request professional support',
                                      ),
                                    ),
                                    TextButton(
                                      onPressed: _supportBusy
                                          ? null
                                          : () => setState(
                                              () => _supportOffer = null,
                                            ),
                                      child: const Text('Not now'),
                                    ),
                                  ],
                                ),
                              ),
                            ),

                          if (_humanTakeover)
                            VocaFeatureCard(
                              title: 'Professional support',
                              subtitle:
                                  'Open your professional conversation. '
                                  'An accepted session does not guarantee '
                                  'an immediate response.',
                              icon: Icons.medical_services_outlined,
                              secondary: true,
                              onTap: () => Navigator.push(
                                context,
                                MaterialPageRoute(
                                  builder: (_) =>
                                      const ProfessionalDashboardScreen(
                                        role: 'client',
                                      ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),

                Expanded(
                  flex: 2,
                  child: _messages.isEmpty
                      ? Center(
                          child: SingleChildScrollView(
                            child: Padding(
                              padding: const EdgeInsets.all(28),
                              child: Column(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  const VocaLogo(size: 78),
                                  const SizedBox(height: 26),
                                  Text(
                                    _isInitializing
                                        ? 'Preparing your conversation'
                                        : 'What is on your mind?',
                                    textAlign: TextAlign.center,
                                    style: theme.textTheme.headlineMedium,
                                  ),
                                  const SizedBox(height: 12),
                                  Text(
                                    'Share as much or as little as you '
                                    'feel comfortable with.',
                                    textAlign: TextAlign.center,
                                    style: theme.textTheme.bodyLarge,
                                  ),
                                  const SizedBox(height: 16),
                                  Text(
                                    'Type a message or use your voice.',
                                    textAlign: TextAlign.center,
                                    style: theme.textTheme.bodySmall,
                                  ),
                                ],
                              ),
                            ),
                          ),
                        )
                      : ListView.builder(
                          controller: _scrollController,
                          padding: const EdgeInsets.fromLTRB(16, 20, 16, 16),
                          itemCount: _messages.length,
                          itemBuilder: (context, index) {
                            final message = _messages[index];
                            final isUser = message['role'] == 'user';
                            final content = message['content'] ?? '';

                            final bubbleColor = isUser
                                ? colors.primary
                                : colors.surface;

                            final textColor = isUser
                                ? colors.onPrimary
                                : colors.onSurface;

                            return Padding(
                              padding: const EdgeInsets.symmetric(vertical: 8),
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                mainAxisAlignment: isUser
                                    ? MainAxisAlignment.end
                                    : MainAxisAlignment.start,
                                children: [
                                  if (!isUser) ...[
                                    CircleAvatar(
                                      radius: 16,
                                      backgroundColor: colors.primaryContainer,
                                      child: Icon(
                                        Icons.favorite_rounded,
                                        size: 16,
                                        color: colors.onPrimaryContainer,
                                      ),
                                    ),
                                    const SizedBox(width: 9),
                                  ],
                                  Flexible(
                                    child: Container(
                                      constraints: BoxConstraints(
                                        maxWidth:
                                            MediaQuery.sizeOf(context).width *
                                            0.76,
                                      ),
                                      padding: const EdgeInsets.all(16),
                                      decoration: BoxDecoration(
                                        color: bubbleColor,
                                        border: isUser
                                            ? null
                                            : Border.all(
                                                color: colors.outlineVariant,
                                              ),
                                        borderRadius: BorderRadius.only(
                                          topLeft: Radius.circular(
                                            isUser ? 22 : 6,
                                          ),
                                          topRight: Radius.circular(
                                            isUser ? 6 : 22,
                                          ),
                                          bottomLeft: const Radius.circular(22),
                                          bottomRight: const Radius.circular(
                                            22,
                                          ),
                                        ),
                                      ),
                                      child: Column(
                                        mainAxisSize: MainAxisSize.min,
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: [
                                          SelectableText(
                                            content,
                                            style: TextStyle(
                                              fontSize: 15.5,
                                              height: 1.55,
                                              color: textColor,
                                            ),
                                          ),
                                          if (!isUser && content.isNotEmpty)
                                            Align(
                                              alignment: Alignment.centerRight,
                                              child: IconButton(
                                                tooltip: 'Read aloud',
                                                onPressed: () =>
                                                    _speakText(content),
                                                icon: Icon(
                                                  Icons.volume_up_outlined,
                                                  color: colors.primary,
                                                  size: 21,
                                                ),
                                              ),
                                            ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                            );
                          },
                        ),
                ),
              ],
            ),
          ),

          if (_isLoading)
            const Padding(
              padding: EdgeInsets.all(10),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  SizedBox(
                    width: 15,
                    height: 15,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                  SizedBox(width: 10),
                  Text('Preparing a response...'),
                ],
              ),
            ),

          if (_isListening)
            _voiceStatus(
              context,
              icon: Icons.mic,
              message: 'Listening... Speak now',
              color: colors.error,
            ),

          if (_isSpeaking)
            _voiceStatus(
              context,
              icon: Icons.volume_up_outlined,
              message: 'Reading the response aloud...',
              color: colors.primary,
            ),

          SafeArea(
            top: false,
            child: Container(
              padding: const EdgeInsets.fromLTRB(12, 10, 12, 8),
              decoration: BoxDecoration(
                color: colors.surface,
                border: Border(top: BorderSide(color: colors.outlineVariant)),
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _controller,
                          enabled: canInteract && !_isListening,
                          minLines: 1,
                          maxLines: 4,
                          decoration: InputDecoration(
                            hintText: _isListening
                                ? 'Listening...'
                                : 'Share what is on your mind...',
                            contentPadding: const EdgeInsets.symmetric(
                              horizontal: 16,
                              vertical: 14,
                            ),
                          ),
                          onSubmitted: (_) {
                            if (canInteract && !_isListening) {
                              _sendMessage();
                            }
                          },
                        ),
                      ),
                      const SizedBox(width: 5),
                      IconButton.filledTonal(
                        tooltip: _isListening
                            ? 'Stop listening'
                            : 'Start voice input',
                        onPressed: canInteract ? _toggleListening : null,
                        icon: Icon(
                          _isListening
                              ? Icons.stop_circle
                              : Icons.mic_none_rounded,
                          color: _isListening ? colors.error : null,
                        ),
                      ),
                      const SizedBox(width: 4),
                      IconButton.filled(
                        tooltip: 'Send message',
                        onPressed: canInteract && !_isListening
                            ? _sendMessage
                            : null,
                        icon: const Icon(Icons.send_rounded),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'AI companion · Not an emergency service',
                    textAlign: TextAlign.center,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: colors.onSurfaceVariant,
                      fontSize: 11,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _voiceStatus(
    BuildContext context, {
    required IconData icon,
    required String message,
    required Color color,
  }) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 7),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(icon, color: color, size: 18),
          const SizedBox(width: 8),
          Flexible(
            child: Text(
              message,
              style: TextStyle(color: color, fontWeight: FontWeight.w500),
            ),
          ),
        ],
      ),
    );
  }
}
