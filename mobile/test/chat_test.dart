import 'package:flutter_test/flutter_test.dart';
import 'package:sauda/api.dart';

void main() {
  test('Conversation and ChatMessage read the chat API', () {
    final c = Conversation.fromJson({
      'id': 7, 'listing_id': 'L1', 'listing_title': 'iPhone 14', 'listing_price': '310000.00',
      'other_name': 'Айгерим', 'last_message': 'Да', 'last_message_at': '2026-12-11T10:00:00Z', 'unread': 2,
      'blocked_by_me': false, 'blocked_me': true,
    });
    expect(c.unread, 2);
    expect(c.listingPrice, 310000);
    expect(c.blockedMe, isTrue);
    final m = ChatMessage.fromJson({
      'id': 1, 'body': 'Нужна предоплата', 'mine': false, 'warning': true, 'created_at': '2026-12-11T10:00:00Z',
    });
    expect(m.warning, isTrue);
    expect(m.readAt, isNull);
  });
}
