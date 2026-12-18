import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sauda/deep_link.dart';

void main() {
  test('site links map to app screens', () {
    expect(routeForLink(const RouteSettings(name: '/listing/L1')), isA<MaterialPageRoute>());
    expect(routeForLink(const RouteSettings(name: '/user/abc')), isA<MaterialPageRoute>());
    expect(routeForLink(const RouteSettings(name: '/chats/5')), isA<MaterialPageRoute>());
    expect(routeForLink(const RouteSettings(name: '/buy/L1?qr=abc')), isA<MaterialPageRoute>());
    expect(routeForLink(const RouteSettings(name: '/order/a1b2c3')), isA<MaterialPageRoute>());
    expect(routeForLink(const RouteSettings(name: '/admin')), isNull);
  });
}
