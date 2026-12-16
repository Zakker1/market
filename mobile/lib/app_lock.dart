// Local app lock (ТЗ AUTH-006): a PIN of 4-6 digits and/or fingerprint / Face ID.
// - Asked when the app starts and after 5 minutes in the background.
// - Three wrong PINs sign the person out: they come back with an SMS code.
// - Biometric data never leaves the phone: the system checks it and only says yes or no.
// - While the app is in the background its content is covered, so the recent-apps preview shows nothing.
import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';
import 'package:local_auth/local_auth.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'i18n.dart';
import 'secure_store.dart';
import 'theme.dart';

class AppLock {
  AppLock._();
  static final instance = AppLock._();

  static const background = Duration(minutes: 5);
  static const maxTries = 3;
  final _auth = LocalAuthentication();

  Future<SharedPreferences> get _p => SharedPreferences.getInstance();

  SecureStore get _secure => SecureStore.instance;

  Future<bool> get hasPin async => await _secure.read('lock.pin') != null;
  Future<bool> get biometric async => (await _p).getBool('lock.bio') ?? false;

  Future<bool> biometricAvailable() async {
    try {
      return await _auth.isDeviceSupported() && await _auth.canCheckBiometrics;
    } catch (_) {
      return false;
    }
  }

  String _hash(String pin, String salt) {
    List<int> h = utf8.encode('$salt:$pin');
    for (var i = 0; i < 20000; i++) {
      h = sha256.convert(h).bytes; // slows down guessing if the storage leaks
    }
    return base64Encode(h);
  }

  Future<void> setPin(String pin) async {
    final rnd = Random.secure();
    final salt = base64Encode(List<int>.generate(16, (_) => rnd.nextInt(256)));
    await _secure.write('lock.salt', salt);
    await _secure.write('lock.pin', _hash(pin, salt));
  }

  Future<void> clear() async {
    await _secure.delete('lock.pin');
    await _secure.delete('lock.salt');
    await (await _p).remove('lock.bio');
  }

  Future<void> setBiometric(bool on) async => (await _p).setBool('lock.bio', on);

  Future<bool> check(String pin) async {
    final salt = await _secure.read('lock.salt'), stored = await _secure.read('lock.pin');
    return salt != null && stored != null && _hash(pin, salt) == stored;
  }

  Future<bool> askBiometric() async {
    try {
      return await _auth.authenticate(localizedReason: tr('Подтвердите, что это вы'), biometricOnly: true);
    } catch (_) {
      return false;
    }
  }
}

/// Wraps the app: covers it in the background and asks for the PIN when needed.
class LockGate extends StatefulWidget {
  const LockGate({super.key, required this.child});
  final Widget child;

  @override
  State<LockGate> createState() => _LockGateState();
}

class _LockGateState extends State<LockGate> with WidgetsBindingObserver {
  bool _locked = false, _covered = false;
  DateTime? _left;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _maybeLock();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> _maybeLock() async {
    if (Api.instance.account.value != null && await AppLock.instance.hasPin) setState(() => _locked = true);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.inactive || state == AppLifecycleState.paused || state == AppLifecycleState.hidden) {
      _left ??= DateTime.now();
      if (!_covered) setState(() => _covered = true);
    } else if (state == AppLifecycleState.resumed) {
      final away = _left == null ? Duration.zero : DateTime.now().difference(_left!);
      _left = null;
      setState(() => _covered = false);
      if (away >= AppLock.background) _maybeLock();
    }
  }

  @override
  Widget build(BuildContext context) {
    return Stack(children: [
      widget.child,
      if (_covered && !_locked) Positioned.fill(child: ColoredBox(color: AppColors.accent)),
      if (_locked) Positioned.fill(child: LockScreen(onUnlocked: () => setState(() => _locked = false))),
    ]);
  }
}

class LockScreen extends StatefulWidget {
  const LockScreen({super.key, required this.onUnlocked});
  final VoidCallback onUnlocked;

  @override
  State<LockScreen> createState() => _LockScreenState();
}

class _LockScreenState extends State<LockScreen> {
  String _pin = '';
  int _wrong = 0;
  String _error = '';
  bool _bio = false;

  @override
  void initState() {
    super.initState();
    AppLock.instance.biometric.then((on) async {
      if (!on || !await AppLock.instance.biometricAvailable()) return;
      setState(() => _bio = true);
      _tryBio();
    });
  }

  Future<void> _tryBio() async {
    if (await AppLock.instance.askBiometric()) widget.onUnlocked();
  }

  Future<void> _digit(String d) async {
    if (_pin.length >= 6) return;
    setState(() => _pin += d);
  }

  Future<void> _submit() async {
    if (_pin.length < 4) return;
    if (await AppLock.instance.check(_pin)) {
      widget.onUnlocked();
      return;
    }
    _wrong++;
    if (_wrong >= AppLock.maxTries) {
      await AppLock.instance.clear();
      await Api.instance.logout(); // AUTH-006: three wrong PINs -> sign in again with an SMS code
      widget.onUnlocked();
      return;
    }
    setState(() {
      _pin = '';
      _error = '${tr('Неверный PIN. Осталось попыток:')} ${AppLock.maxTries - _wrong}';
    });
  }

  Widget _key(String label, {VoidCallback? onTap, IconData? icon}) => SizedBox(
        width: 76,
        height: 76,
        child: TextButton(
          style: TextButton.styleFrom(shape: const CircleBorder(), foregroundColor: AppColors.text),
          onPressed: onTap ?? () => _digit(label),
          child: icon != null ? Icon(icon, size: 28) : Text(label, style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w600)),
        ),
      );

  @override
  Widget build(BuildContext context) {
    return Material(
      color: AppColors.card,
      child: SafeArea(
        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          Icon(LucideIcons.lock, size: 40, color: AppColors.accent),
          const SizedBox(height: 12),
          Text(tr('Введите PIN-код'), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
          const SizedBox(height: 16),
          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            for (var i = 0; i < 6; i++)
              Container(
                margin: const EdgeInsets.all(6),
                width: 14,
                height: 14,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: i < _pin.length ? AppColors.accent : Colors.transparent,
                  border: Border.all(color: AppColors.muted),
                ),
              ),
          ]),
          SizedBox(height: 24, child: Text(_error, style: TextStyle(color: AppColors.red))),
          for (final row in const [['1', '2', '3'], ['4', '5', '6'], ['7', '8', '9']])
            Row(mainAxisAlignment: MainAxisAlignment.center, children: [for (final d in row) _key(d)]),
          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            _bio ? _key('', icon: LucideIcons.fingerprint, onTap: _tryBio) : const SizedBox(width: 76),
            _key('0'),
            _key('', icon: LucideIcons.delete, onTap: () {
              if (_pin.isNotEmpty) setState(() => _pin = _pin.substring(0, _pin.length - 1));
            }),
          ]),
          const SizedBox(height: 12),
          FilledButton(onPressed: _pin.length >= 4 ? _submit : null, child: Text(tr('Войти'))),
        ]),
      ),
    );
  }
}

/// Profile section: turn the PIN and the fingerprint on or off.
class LockSettings extends StatefulWidget {
  const LockSettings({super.key});

  @override
  State<LockSettings> createState() => _LockSettingsState();
}

class _LockSettingsState extends State<LockSettings> {
  bool _pin = false, _bio = false, _bioAvailable = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final a = AppLock.instance;
    final pin = await a.hasPin, bio = await a.biometric, avail = await a.biometricAvailable();
    if (!mounted) return;
    setState(() {
      _pin = pin;
      _bio = bio;
      _bioAvailable = avail;
    });
  }

  Future<String?> _ask(String title) {
    final c = TextEditingController();
    return showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: TextField(
          controller: c,
          autofocus: true,
          obscureText: true,
          keyboardType: TextInputType.number,
          maxLength: 6,
          decoration: InputDecoration(hintText: tr('4–6 цифр')),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text(tr('Отмена'))),
          FilledButton(onPressed: () => Navigator.pop(ctx, c.text), child: Text(tr('Готово'))),
        ],
      ),
    );
  }

  Future<void> _togglePin(bool on) async {
    final messenger = ScaffoldMessenger.of(context);
    if (!on) {
      await AppLock.instance.clear();
      return _load();
    }
    final first = await _ask(tr('Придумайте PIN-код'));
    if (first == null || !RegExp(r'^\d{4,6}$').hasMatch(first)) {
      if (first != null) messenger.showSnackBar(SnackBar(content: Text(tr('PIN — от 4 до 6 цифр'))));
      return;
    }
    final again = await _ask(tr('Повторите PIN-код'));
    if (again != first) {
      messenger.showSnackBar(SnackBar(content: Text(tr('PIN-коды не совпали'))));
      return;
    }
    await AppLock.instance.setPin(first);
    _load();
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      SwitchListTile(
        value: _pin,
        onChanged: _togglePin,
        title: Text(tr('Вход по PIN-коду')),
        subtitle: Text(tr('Спросим PIN при запуске и после 5 минут в фоне')),
      ),
      if (_pin && _bioAvailable)
        SwitchListTile(
          value: _bio,
          onChanged: (v) async {
            await AppLock.instance.setBiometric(v);
            _load();
          },
          title: Text(tr('Отпечаток или Face ID')),
          subtitle: Text(tr('Данные отпечатка остаются в телефоне')),
        ),
    ]);
  }
}
