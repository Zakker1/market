import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sauda/secure_store.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('a token left in SharedPreferences by an old build moves to secure storage', () async {
    SharedPreferences.setMockInitialValues({'token': 'old-session'});
    FlutterSecureStorage.setMockInitialValues({});

    expect(await SecureStore.instance.read('token'), 'old-session');
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getString('token'), isNull, reason: 'the plain copy is removed');
    expect(await const FlutterSecureStorage().read(key: 'token'), 'old-session');
  });

  test('delete removes the value from both stores', () async {
    SharedPreferences.setMockInitialValues({'lock.pin': 'x'});
    FlutterSecureStorage.setMockInitialValues({'lock.pin': 'x'});

    await SecureStore.instance.delete('lock.pin');
    expect(await SecureStore.instance.read('lock.pin'), isNull);
  });
}
