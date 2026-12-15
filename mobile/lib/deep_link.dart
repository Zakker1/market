import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'i18n.dart';
import 'screens/chat_screen.dart';
import 'screens/listing_screen.dart';
import 'screens/seller_screen.dart';

/// Opens site links in the app: /listing/{id}, /user/{id}, /chats. Unknown paths open the home screen.
Route<dynamic>? routeForLink(RouteSettings settings) {
  final parts = Uri.parse(settings.name ?? '/').pathSegments;
  if (parts.length == 2 && parts[0] == 'listing') {
    return MaterialPageRoute(settings: settings, builder: (_) => _LinkedListing(id: parts[1]));
  }
  if (parts.length == 2 && parts[0] == 'user') {
    return MaterialPageRoute(settings: settings, builder: (_) => SellerScreen(accountId: parts[1]));
  }
  if (parts.isNotEmpty && parts[0] == 'chats') {
    return MaterialPageRoute(settings: settings, builder: (_) => const ChatsScreen());
  }
  return null;
}

class _LinkedListing extends StatelessWidget {
  const _LinkedListing({required this.id});
  final String id;

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<Listing>(
      future: Api.instance.listing(id),
      builder: (context, snap) {
        if (snap.hasData) return ListingScreen(listing: snap.data!);
        return Scaffold(
          appBar: AppBar(),
          body: Center(
            child: snap.hasError ? Text(tr('Объявление не найдено')) : const CircularProgressIndicator(),
          ),
        );
      },
    );
  }
}
