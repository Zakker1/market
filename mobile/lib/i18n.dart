import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n_kk.dart';

/// Interface language: Russian (source text is the key) or Kazakh. Missing translations fall back to Russian.
final appLang = ValueNotifier<String>('ru');

const appLangs = {'ru': 'Русский', 'kk': 'Қазақ тілі'};

String tr(String text) => appLang.value == 'kk' ? (kk[text] ?? text) : text;

/// The bot explains a match in Russian with numbers inside (server side); in Kazakh the same sentence comes from
/// the catalog with the numbers put back.
String reasonTr(String text) {
  if (appLang.value != 'kk') return text;
  final patterns = <RegExp, String>{
    RegExp(r'^Партия собрана из (\d+) объявлений$'): 'Партия собрана из {0} объявлений',
    RegExp(r'^в наличии (\d+) из (\d+)$'): 'в наличии {0} из {1}',
    RegExp(r'^дороже бюджета на ([\d ]+) ₸$'): 'дороже бюджета на {0} ₸',
  };
  String one(String part) {
    for (final e in patterns.entries) {
      final m = e.key.firstMatch(part);
      if (m == null) continue;
      var out = tr(e.value);
      for (var i = 1; i <= m.groupCount; i++) {
        out = out.replaceAll('{${i - 1}}', m.group(i)!);
      }
      return out;
    }
    return tr(part);
  }

  const head = 'Отклонения: ';
  if (text.startsWith(head)) {
    return '${tr('Отклонения:')} ${text.substring(head.length).split(', ').map(one).join(', ')}';
  }
  return one(text);
}

/// A sentence with values inside: `trf('Резерв до {date}', {'date': d})`. Word order differs between the languages,
/// so the whole sentence is one key.
String trf(String text, Map<String, Object?> args) {
  var out = tr(text);
  args.forEach((k, v) => out = out.replaceAll('{$k}', '$v'));
  return out;
}

Future<void> loadLang() async {
  final saved = (await SharedPreferences.getInstance()).getString('lang');
  if (saved != null && appLangs.containsKey(saved)) appLang.value = saved;
}

Future<void> setLang(String code) async {
  appLang.value = code;
  await (await SharedPreferences.getInstance()).setString('lang', code);
}
