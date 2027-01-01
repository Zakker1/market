import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sauda/screens/orders_screen.dart';
import 'package:shared_preferences/shared_preferences.dart';

Map<String, dynamic> _order(String role, Map<String, dynamic> delivery) => {
      'id': 'o1', 'listing_id': 'L1', 'title': 'Стул', 'amount': 5000, 'mode': 'remote', 'status': 'paid',
      'status_name': 'Оплачено', 'role': role, 'created_at': '2027-01-02T10:00:00Z', 'paid_at': '2027-01-02T10:01:00Z',
      'actions': role == 'seller' ? ['ship', 'cancel'] : ['dispute'], 'delivery': {'company': 'СДЭК', ...delivery},
    };

void main() {
  Future<Map<String, dynamic>> open(WidgetTester tester, Map<String, dynamic> order, Future<void> Function() act) async {
    SharedPreferences.setMockInitialValues({});
    tester.view.physicalSize = const Size(800, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final sent = <String, dynamic>{};
    final client = MockClient((req) async {
      final path = req.url.path.split('/api/v1').last;
      if (req.method == 'POST') sent[path] = jsonDecode(req.body);
      final body = switch (path) {
        '/catalog/cities' => ['Алматы', 'Астана'],
        '/orders/o1/points' => {
            'city': req.url.queryParameters['city'] ?? 'Алматы', 'cost': 1300, 'days_min': 2, 'days_max': 4,
            'points': [{'code': 'P2', 'address': 'ул. Абая, 2', 'hours': ''}],
          },
        _ => order,
      };
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200);
    });
    await http.runWithClient(() async {
      await tester.pumpWidget(const MaterialApp(home: OrderScreen(id: 'o1')));
      await tester.pumpAndSettle();
      await act();
    }, () => client);
    return sent;
  }

  Future<void> pick(WidgetTester tester, String label, String value) async {
    await tester.tap(find.widgetWithText(DropdownButtonFormField<String>, label));
    await tester.pumpAndSettle();
    await tester.tap(find.text(value).last);
    await tester.pumpAndSettle();
  }

  testWidgets('The buyer picks a city and an office', (tester) async {
    final sent = await open(tester, _order('buyer', {'can_choose': true}), () async {
      await pick(tester, 'Куда отправить', 'Астана');
      await pick(tester, 'Пункт выдачи', 'ул. Абая, 2');
      await tester.enterText(find.byType(TextField).last, 'Айша Серик');
      await tester.tap(find.text('Получить здесь'));
      await tester.pumpAndSettle();
    });
    expect(sent['/orders/o1/point'], {'city': 'Астана', 'code': 'P2', 'name': 'Айша Серик'});
  });

  testWidgets('The seller makes the request with the weight', (tester) async {
    final sent = await open(tester, _order('seller', {'can_send': true, 'city': 'Астана'}), () async {
      await pick(tester, 'Куда вы отнесёте посылку', 'ул. Абая, 2');
      await tester.enterText(find.widgetWithText(TextField, '1'), '2,5');
      await tester.tap(find.text('Оформить отправку'));
      await tester.pumpAndSettle();
    });
    expect(sent['/orders/o1/parcel'], {'point': 'P2', 'weight_kg': 2.5});
  });
}
