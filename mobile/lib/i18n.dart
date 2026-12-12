import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n_kk.dart';

/// Interface language: Russian (source text is the key) or Kazakh. Missing translations fall back to Russian.
final appLang = ValueNotifier<String>('ru');

const appLangs = {'ru': 'Русский', 'kk': 'Қазақ тілі'};

String tr(String text) => appLang.value == 'kk' ? (kk[text] ?? text) : text;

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
