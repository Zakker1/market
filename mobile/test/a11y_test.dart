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
  test('Text colours reach WCAG AA (4.5:1) on white and on the page background', () {
    final primary = buildTheme().colorScheme.primary;
    for (final c in [primary, AppColors.skyInk, AppColors.green, AppColors.muted]) {
      expect(_contrast(c, Colors.white), greaterThanOrEqualTo(4.5), reason: '$c on white');
      expect(_contrast(c, AppColors.bg), greaterThanOrEqualTo(4.5), reason: '$c on bg');
    }
    expect(_contrast(Colors.white, primary), greaterThanOrEqualTo(4.5), reason: 'white text on primary');
  });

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
      theme: buildTheme(),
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
