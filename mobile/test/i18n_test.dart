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
    expect(trf('Резерв до {date}', {'date': '14.12'}), 'Бронь 14.12 дейін');
    expect(reasonTr('Отклонения: в наличии 3 из 5, дороже бюджета на 10 000 ₸'),
        'Айырмашылықтар: 5 данадан 3 бар, бюджеттен 10 000 ₸ қымбат');
    appLang.value = 'ru';
    expect(reasonTr('Партия собрана из 2 объявлений'), 'Партия собрана из 2 объявлений');
    expect(tr('Войти'), 'Войти');
    expect(statusLabels['sold'], 'Продано');
  });
}
