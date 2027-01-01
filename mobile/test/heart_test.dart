import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sauda/api.dart';
import 'package:sauda/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  testWidgets('The heart on a card is really saved, and every copy of it agrees', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final x = Listing.fromJson({
      'id': 'L7', 'direction': 'sale', 'title': 'Стул', 'category': 'furniture', 'price': '5000', 'city': 'Астана',
      'created_at': '2026-12-11T10:00:00Z',
    });
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: Row(children: [HeartButton(listing: x), HeartButton(listing: x)]))));
    await tester.tap(find.byType(HeartButton).first);
    await tester.pumpAndSettle();
    expect(await Api.instance.guestFavoriteIds(), ['L7']);
    expect(find.byTooltip('Убрать из избранного'), findsNWidgets(2));
    await tester.tap(find.byType(HeartButton).last);
    await tester.pumpAndSettle();
    expect(await Api.instance.guestFavoriteIds(), isEmpty);
  });
}
