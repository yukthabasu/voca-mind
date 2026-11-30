import 'push_refresh_service.dart';
import 'logout_service.dart';
import 'memory_screen.dart';
import 'design/voca_widgets.dart';
import 'design/voca_theme.dart';
import 'admin_api.dart';
import 'admin_dashboard_screen.dart';
import 'professional_dashboard_screen.dart';

import 'package:flutter/material.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_auth/firebase_auth.dart';

import 'firebase_options.dart';
import 'auth_screen.dart';
import 'api_service.dart';
import 'registration_screen.dart';
import 'chat_screen.dart';
import 'settings_screen.dart';
import 'guardian_dashboard_screen.dart';
import 'guardian_management_screen.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  await Firebase.initializeApp(options: DefaultFirebaseOptions.currentPlatform);

  PushRefreshService.start();
  runApp(const VocaMindApp());
}

class VocaMindApp extends StatelessWidget {
  const VocaMindApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Voca Mind',
      debugShowCheckedModeBanner: false,
      theme: VocaTheme.light,
      darkTheme: VocaTheme.dark,
      themeMode: ThemeMode.system,
      home: const AuthGate(),
    );
  }
}

class AuthGate extends StatelessWidget {
  const AuthGate({super.key});

  @override
  Widget build(BuildContext context) {
    return StreamBuilder<User?>(
      stream: FirebaseAuth.instance.authStateChanges(),
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting) {
          return const LoadingScreen();
        }

        if (snapshot.hasError) {
          return const Scaffold(
            body: Center(child: Text('Unable to check authentication status.')),
          );
        }

        final user = snapshot.data;

        if (user == null) {
          return const AuthScreen();
        }

        return AccountGate(key: ValueKey(user.uid));
      },
    );
  }
}

class AccountGate extends StatefulWidget {
  const AccountGate({super.key});

  @override
  State<AccountGate> createState() => _AccountGateState();
}

class _AccountGateState extends State<AccountGate> {
  final ApiService _api = ApiService();

  late Future<Map<String, dynamic>?> _accountFuture;

  @override
  void initState() {
    super.initState();
    _refreshAccount();
  }

  Future<Map<String, dynamic>?> _loadAccount() async {
    final uid = FirebaseAuth.instance.currentUser?.uid;

    if (uid == null) {
      throw Exception('Please sign in again.');
    }

    final admin = await AdminApi().isAdmin();

    if (FirebaseAuth.instance.currentUser?.uid != uid) {
      throw Exception('Account changed.');
    }

    if (admin) {
      return {'role': 'admin', 'account_status': 'active', 'is_verified': true};
    }

    final account = await _api.getCurrentAccount();

    if (FirebaseAuth.instance.currentUser?.uid != uid) {
      throw Exception('Account changed.');
    }

    return account;
  }

  void _refreshAccount() {
    _accountFuture = _loadAccount();
  }

  void _retry() {
    setState(_refreshAccount);
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<Map<String, dynamic>?>(
      future: _accountFuture,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const LoadingScreen();
        }

        if (snapshot.hasError) {
          return AccountMessageScreen(
            title: 'Unable to load your account',
            message: snapshot.error.toString(),
            icon: Icons.error_outline,
            onRetry: _retry,
          );
        }

        final account = snapshot.data;

        if (account == null) {
          return RegistrationScreen(onRegistered: _retry);
        }

        final role = account['role']?.toString();
        final status = account['account_status']?.toString();
        final verified = account['is_verified'] == true;

        if (status == 'suspended') {
          return const AccountMessageScreen(
            title: 'Account unavailable',
            message:
                'Your Voca Mind account is currently suspended. '
                'Please contact platform support.',
            icon: Icons.lock_outline,
          );
        }

        if (role == 'admin' && status == 'active') {
          return const AdminDashboardScreen();
        }

        if (role == 'client' && status == 'active') {
          return const HomeScreen();
        }

        if (role == 'doctor') {
          if (status == 'pending') {
            return const AccountMessageScreen(
              title: 'Verification pending',
              message:
                  'Your professional application has been submitted. '
                  'Voca Mind must verify your credentials before '
                  'professional features can be enabled.',
              icon: Icons.verified_user_outlined,
            );
          }

          if (status == 'active' && verified) {
            return const ProfessionalDashboardScreen(role: 'doctor');
          }

          return const AccountMessageScreen(
            title: 'Professional access unavailable',
            message:
                'Professional features require an active, '
                'verified account.',
            icon: Icons.lock_outline,
          );
        }

        if (role == 'guardian' && status == 'active') {
          final guardianId = account['id']?.toString();

          if (guardianId == null || guardianId.isEmpty) {
            return const AccountMessageScreen(
              title: 'Account unavailable',
              message: 'Guardian account identifier is missing.',
              icon: Icons.error_outline,
            );
          }

          return GuardianDashboardScreen(guardianId: guardianId);
        }

        return const AccountMessageScreen(
          title: 'Account access unavailable',
          message:
              'Your account cannot access this area. '
              'Please check your registration status.',
          icon: Icons.info_outline,
        );
      },
    );
  }
}

class LoadingScreen extends StatelessWidget {
  const LoadingScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return const Scaffold(body: Center(child: CircularProgressIndicator()));
  }
}

class AccountMessageScreen extends StatelessWidget {
  final String title;
  final String message;
  final IconData icon;
  final VoidCallback? onRetry;

  const AccountMessageScreen({
    super.key,
    required this.title,
    required this.message,
    required this.icon,
    this.onRetry,
  });

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Voca Mind'),
        actions: [
          IconButton(
            tooltip: 'Logout',
            icon: const Icon(Icons.logout),
            onPressed: () async {
              await LogoutService.signOut(context);
            },
          ),
        ],
      ),
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(28),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                icon,
                size: 76,
                color: Theme.of(context).colorScheme.primary,
              ),
              const SizedBox(height: 24),
              Text(
                title,
                textAlign: TextAlign.center,
                style: const TextStyle(
                  fontSize: 25,
                  fontWeight: FontWeight.bold,
                ),
              ),
              const SizedBox(height: 14),
              Text(
                message,
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 16),
              ),
              if (onRetry != null) ...[
                const SizedBox(height: 28),
                FilledButton.icon(
                  onPressed: onRetry,
                  icon: const Icon(Icons.refresh),
                  label: const Text('Try again'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  Future<void> _signOut(BuildContext context) async {
    await LogoutService.signOut(context);
  }

  void _openSettings(BuildContext context) {
    Navigator.push(
      context,
      MaterialPageRoute(builder: (_) => const SettingsScreen()),
    );
  }

  void _openChat(BuildContext context) {
    Navigator.push(
      context,
      MaterialPageRoute(builder: (_) => const ChatScreen()),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final user = FirebaseAuth.instance.currentUser;

    return Scaffold(
      appBar: AppBar(
        title: const Row(
          children: [
            VocaLogo(size: 36),
            SizedBox(width: 12),
            Text('voca mind'),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Profile & Settings',
            icon: const Icon(Icons.settings_outlined),
            onPressed: () => _openSettings(context),
          ),
          IconButton(
            tooltip: 'Logout',
            icon: const Icon(Icons.logout_rounded),
            onPressed: () => _signOut(context),
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: ListView(
              padding: const EdgeInsets.fromLTRB(22, 18, 22, 32),
              children: [
                Text(
                  'Your personal space',
                  style: theme.textTheme.headlineMedium,
                ),
                const SizedBox(height: 6),
                Text(
                  user?.email ?? 'Welcome to Voca Mind',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: colors.onSurfaceVariant,
                  ),
                ),
                const SizedBox(height: 24),
                VocaBanner(
                  title: 'How are you feeling today?',
                  subtitle:
                      'Share what is on your mind, at your own pace. '
                      'You do not need to have the right words.',
                  action: SizedBox(
                    width: double.infinity,
                    child: FilledButton.icon(
                      style: FilledButton.styleFrom(
                        backgroundColor: Colors.white,
                        foregroundColor: const Color(0xFF51416F),
                      ),
                      onPressed: () => _openChat(context),
                      icon: const Icon(Icons.chat_bubble_outline),
                      label: const Text('Start a conversation'),
                    ),
                  ),
                ),
                const SizedBox(height: 28),
                const VocaSectionHeading(
                  title: 'Your space',
                  subtitle: 'Choose what feels right for you today.',
                ),
                const SizedBox(height: 12),
                VocaFeatureCard(
                  title: 'Professional support',
                  subtitle:
                      'Request support from a platform-verified '
                      'mental health professional.',
                  icon: Icons.medical_services_outlined,
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) =>
                          const ProfessionalDashboardScreen(role: 'client'),
                    ),
                  ),
                ),
                VocaFeatureCard(
                  title: 'Guardian management',
                  subtitle: 'Choose who can receive your wellbeing updates.',
                  icon: Icons.shield_outlined,
                  secondary: true,
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const GuardianManagementScreen(),
                    ),
                  ),
                ),
                VocaFeatureCard(
                  title: 'Personal memory',
                  subtitle: 'Choose what Voca Mind remembers about you.',
                  icon: Icons.psychology_outlined,
                  secondary: true,
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(builder: (_) => const MemoryScreen()),
                  ),
                ),
                VocaFeatureCard(
                  title: 'Profile & settings',
                  subtitle: 'Personalize your account and voice preferences.',
                  icon: Icons.person_outline,
                  onTap: () => _openSettings(context),
                ),
                const SizedBox(height: 24),
                const VocaPrivacyNotice(
                  message:
                      'Guardian updates require your consent. '
                      'Your AI conversations are not automatically '
                      'shared with guardians or professionals.',
                ),
                const SizedBox(height: 18),
                Text(
                  'Voca Mind provides AI-based emotional support. '
                  'It is not an emergency service or a replacement '
                  'for professional care.',
                  textAlign: TextAlign.center,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: colors.onSurfaceVariant,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
