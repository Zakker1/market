import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sauda/category_art.dart';
import 'package:sauda/category_art_data.dart';
import 'package:sauda/theme.dart';

Widget _app(Widget child, {bool still = false}) => MaterialApp(
      theme: buildTheme(Palette.light, Brightness.light),
      home: MediaQuery(
        data: MediaQueryData(disableAnimations: still),
        child: Scaffold(body: Wrap(children: [child])),
      ),
    );

void main() {
  testWidgets('Every category illustration draws and moves without errors', (tester) async {
    await tester.pumpWidget(_app(Wrap(children: [for (final s in categoryArt.keys) CategoryArt(slug: s, width: 80)])));
    for (var i = 0; i < 12; i++) {
      await tester.pump(const Duration(milliseconds: 160));
    }
    expect(find.byType(CategoryArt), findsNWidgets(categoryArt.length));
    expect(tester.takeException(), isNull);
  });

  testWidgets('Every home block scene draws and moves without errors', (tester) async {
    await tester.pumpWidget(_app(Wrap(children: [for (final s in sceneArt.keys) CategoryArt(slug: s, scene: true, width: 120)])));
    for (var i = 0; i < 30; i++) {
      await tester.pump(const Duration(milliseconds: 160));
    }
    expect(find.byType(CategoryArt), findsNWidgets(sceneArt.length));
    expect(tester.takeException(), isNull);
  });

  testWidgets('With "remove animations" the picture stands still (no ticker running)', (tester) async {
    await tester.pumpWidget(_app(const CategoryArt(slug: 'transport'), still: true));
    // pumpAndSettle times out while a ticker keeps scheduling frames
    await tester.pumpAndSettle();
    expect(find.byType(CategoryArt), findsOneWidget);
  });
}
