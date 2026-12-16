import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Secrets of this device: the session token and the PIN hash with its salt.
///
/// They live in the Keychain (iOS) or the Keystore (Android), not in SharedPreferences, which is a plain file
/// (skill static-security). Earlier builds kept them in SharedPreferences, so the first read moves an old value
/// over and removes the plain copy.
class SecureStore {
  SecureStore._();
  static final instance = SecureStore._();

  final _storage = const FlutterSecureStorage();

  Future<String?> read(String key) async {
    final value = await _storage.read(key: key);
    if (value != null) return value;
    final prefs = await SharedPreferences.getInstance();
    final legacy = prefs.getString(key);
    if (legacy != null) {
      await _storage.write(key: key, value: legacy);
      await prefs.remove(key);
    }
    return legacy;
  }

  Future<void> write(String key, String value) => _storage.write(key: key, value: value);

  Future<void> delete(String key) async {
    await _storage.delete(key: key);
    await (await SharedPreferences.getInstance()).remove(key);
  }
}
