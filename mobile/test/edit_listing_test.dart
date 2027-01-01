import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sauda/api.dart';
import 'package:sauda/screens/post_screen.dart';
import 'package:shared_preferences/shared_preferences.dart';

Map<String, dynamic> _json({String title = 'Стул дубовый', String price = '5000.00'}) => {
      'id': 'L1', 'direction': 'sale', 'title': title, 'description': 'Крепкий', 'category': 'furniture', 'price': price,
      'quantity': 1, 'condition': 'new', 'city': 'Астана', 'created_at': '2026-12-11T10:00:00Z', 'owner_id': 'u1',
      'status': 'active', 'attributes': {'Материал': 'Дуб'},
    };

void main() {
  testWidgets('The owner changes the title and the price of a listing', (tester) async {
    SharedPreferences.setMockInitialValues({});
    tester.view.physicalSize = const Size(800, 3000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final sent = <String, Map<String, dynamic>>{};
    final client = MockClient((req) async {
      final path = req.url.path.split('/api/v1').last;
      if (req.method == 'PATCH') sent[path] = jsonDecode(req.body);
      final body = switch (path) {
        '/catalog/categories' => [{'slug': 'furniture', 'name': 'Мебель', 'name_kk': 'Жиһаз', 'icon': 'sofa', 'parent': null}],
        '/catalog/cities' => ['Алматы', 'Астана'],
        '/listings/L1' => _json(title: 'Стол'),
        '/listings/L1/price' => _json(title: 'Стол', price: '4500.00'),
        '/search/filters' => {'attributes': [], 'districts': []},
        _ => null,
      };
      return http.Response.bytes(utf8.encode(jsonEncode(body ?? {'detail': path})), body == null ? 404 : 200);
    });
    await http.runWithClient(() async {
      Api.instance.account.value = Account.fromJson({'id': 'u1', 'phone': '+77010000001', 'name': 'Дана', 'city': 'Алматы'});
      await tester.pumpWidget(MaterialApp(home: PostScreen(editing: Listing.fromJson(_json()))));
      await tester.pumpAndSettle();
      expect(find.text('Редактировать объявление'), findsOneWidget);
      expect(find.text('Астана'), findsOneWidget); // the listing's city, not the account's
      await tester.enterText(find.widgetWithText(TextFormField, 'Стул дубовый'), 'Стол');
      await tester.enterText(find.widgetWithText(TextFormField, '5000'), '4500');
      await tester.tap(find.text('Сохранить'));
      await tester.pumpAndSettle();
    }, () => client);
    expect(sent['/listings/L1']!['title'], 'Стол');
    expect(sent['/listings/L1']!['condition'], 'new');
    expect(sent['/listings/L1']!['attributes'], {'Материал': 'Дуб'});
    expect(sent['/listings/L1']!.containsKey('price'), isFalse);
    expect(sent['/listings/L1/price']!['price'], '4500');
  });
}
