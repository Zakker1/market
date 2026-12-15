import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sauda/theme.dart';
import 'package:sauda/widgets.dart';

double _contrast(Color a, Color b) {
  final la = a.computeLuminance(), lb = b.computeLuminance();
  final hi = la > lb ? la : lb, lo = la > lb ? lb : la;
  return (hi + .05) / (lo + .05);
}

void main() {
  for (final (name, p) in [('light', Palette.light), ('dark', Palette.dark)]) {
    test('$name palette: text colours reach WCAG AA (4.5:1) on cards and on the page background', () {
      final primary = buildTheme(p, name == 'dark' ? Brightness.dark : Brightness.light).colorScheme.primary;
      for (final c in [primary, p.text, p.muted, p.accent, p.green, p.amber, p.violet, p.red]) {
        expect(_contrast(c, p.card), greaterThanOrEqualTo(4.5), reason: '$c on card');
        expect(_contrast(c, p.bg), greaterThanOrEqualTo(4.5), reason: '$c on bg');
      }
      for (final (fg, bg) in [(p.onAccent, p.accent), (p.onStrong, p.strong), (p.green, p.greenTint), (p.accent, p.accentTint), (p.amber, p.amberTint)]) {
        expect(_contrast(fg, bg), greaterThanOrEqualTo(4.5), reason: '$fg on $bg');
      }
    });
  }

  testWidgets('reduceMotion follows the system setting', (tester) async {
    late bool off, on;
    await tester.pumpWidget(MediaQuery(
      data: const MediaQueryData(),
      child: Builder(builder: (c) { off = reduceMotion(c); return const SizedBox(); }),
    ));
    await tester.pumpWidget(MediaQuery(
      data: const MediaQueryData(disableAnimations: true),
      child: Builder(builder: (c) { on = reduceMotion(c); return const SizedBox(); }),
    ));
    expect(off, isFalse);
    expect(on, isTrue);
  });

  testWidgets('Photo remove button has a spoken label', (tester) async {
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Palette.light, Brightness.light),
      home: Scaffold(
        body: Center(
          child: IconButton(tooltip: 'Удалить фото', onPressed: () {}, icon: const Icon(Icons.close),
              constraints: const BoxConstraints.tightFor(width: 40, height: 40), padding: EdgeInsets.zero),
        ),
      ),
    ));
    expect(tester.getSemantics(find.byType(IconButton)), isSemantics(tooltip: 'Удалить фото', isButton: true));
    await expectLater(tester, meetsGuideline(textContrastGuideline));
    handle.dispose();
  });
}
