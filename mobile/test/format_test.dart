import 'package:flutter_test/flutter_test.dart';
import 'package:sauda/api.dart';

void main() {
  test('money groups thousands and shows free items', () {
    expect(money(0), 'Бесплатно');
    // money() uses non-breaking spaces so the price never wraps.
    expect(money(1234567).replaceAll(RegExp(r'\s'), ' '), '1 234 567 ₸');
  });

  test('mediaUrl keeps absolute links and resolves /media paths against the API host', () {
    expect(mediaUrl('https://cdn.example/a.webp'), 'https://cdn.example/a.webp');
    expect(mediaUrl('/media/listings/L1/a.webp'), endsWith(':8010/media/listings/L1/a.webp'));
  });

  test('Listing.fromJson reads statuses, reserve and photos', () {
    final x = Listing.fromJson({
      'id': 'L1', 'direction': 'sale', 'title': 'Стол', 'description': '', 'category': 'furniture',
      'price': '15000', 'condition': 'used', 'city': 'Алматы', 'seller_name': 'А', 'status': 'reserved',
      'created_at': '2026-12-10T10:00:00Z', 'reserved_until': '2026-12-13T10:00:00Z', 'reserve_extended': true,
      'photos': [{'id': 1, 'url': '/media/a.webp', 'thumb_url': '/media/a_t.webp'}],
    });
    expect(x.status, 'reserved');
    expect(x.reserveExtended, isTrue);
    expect(x.reservedUntil!.toUtc().day, 13);
    expect(x.photos.single.thumbUrl, endsWith('/media/a_t.webp'));
  });
}
