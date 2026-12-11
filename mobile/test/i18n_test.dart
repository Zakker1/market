import 'package:flutter_test/flutter_test.dart';
import 'package:sauda/i18n.dart';
import 'package:sauda/theme.dart';

void main() {
  test('Kazakh texts with Russian fallback', () {
    appLang.value = 'kk';
    expect(tr('Каталог'), 'Каталог');
    expect(tr('Войти'), 'Кіру');
    expect(tr('Строка без перевода'), 'Строка без перевода');
    expect(statusLabels['sold'], 'Сатылды');
    appLang.value = 'ru';
    expect(tr('Войти'), 'Войти');
    expect(statusLabels['sold'], 'Продано');
  });
}
