import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';
import '../widgets.dart';

/// Heart and price-watch buttons for a listing. A signed-out person's heart stays on the device;
/// watching a price needs an account, since the drop is sent as a notification.
class FavoriteButtons extends StatefulWidget {
  const FavoriteButtons({super.key, required this.listing});
  final Listing listing;

  @override
  State<FavoriteButtons> createState() => _FavoriteButtonsState();
}

class _FavoriteButtonsState extends State<FavoriteButtons> {
  bool _fav = false, _watch = false, _busy = false;

  @override
  void initState() {
    super.initState();
    if (Api.instance.account.value == null) {
      Api.instance.guestFavoriteIds().then((ids) {
        if (mounted && ids.contains(widget.listing.id)) setState(() => _fav = true);
      });
    } else {
      Api.instance.favorites().then((items) {
        final f = items.where((f) => f.listing.id == widget.listing.id).firstOrNull;
        if (mounted && f != null) {
          setState(() {
          _fav = true;
          _watch = f.watch;
        });
        }
      }).catchError((_) {});
    }
  }

  Future<void> _toggle({required bool watch}) async {
    final messenger = ScaffoldMessenger.of(context);
    if (Api.instance.account.value == null) {
      if (watch) {
        messenger.showSnackBar(SnackBar(content: Text(tr('Войдите, чтобы следить за ценой'))));
        return;
      }
      final on = await Api.instance.toggleGuestFavorite(widget.listing.id);
      setState(() => _fav = on);
      if (on) messenger.showSnackBar(SnackBar(content: Text(tr('Сохранено на этом устройстве. Войдите, чтобы не потерять'))));
      return;
    }
    setState(() => _busy = true);
    try {
      final id = widget.listing.id;
      if (watch) {
        final f = await Api.instance.saveFavorite(id, watch: !_watch);
        setState(() {
          _fav = true;
          _watch = f.watch;
        });
        messenger.showSnackBar(SnackBar(
            content: Text(f.watch ? tr('Сообщим, когда цена снизится') : tr('Больше не следим за ценой'))));
      } else if (_fav) {
        await Api.instance.removeFavorite(id);
        setState(() {
          _fav = false;
          _watch = false;
        });
      } else {
        await Api.instance.saveFavorite(id);
        setState(() => _fav = true);
      }
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Row(mainAxisSize: MainAxisSize.min, children: [
      IconButton.outlined(
        tooltip: _fav ? tr('Убрать из избранного') : tr('В избранное'),
        onPressed: _busy ? null : () => _toggle(watch: false),
        icon: Icon(_fav ? LucideIcons.heart : LucideIcons.heart, color: _fav ? AppColors.red : null),
      ),
      const SizedBox(width: 8),
      IconButton.outlined(
        tooltip: _watch ? tr('Не следить за ценой') : tr('Следить за ценой'),
        onPressed: _busy ? null : () => _toggle(watch: true),
        icon: Icon(_watch ? LucideIcons.bellRing : LucideIcons.bell,
            color: _watch ? AppColors.accent : null),
      ),
    ]);
  }
}

class FavoritesScreen extends StatefulWidget {
  const FavoritesScreen({super.key});

  @override
  State<FavoritesScreen> createState() => _FavoritesScreenState();
}

class _FavoritesScreenState extends State<FavoritesScreen> {
  late Future<List<Favorite>> _future = Api.instance.favorites();

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Избранное'))),
      body: FutureBuilder<List<Favorite>>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final items = snap.data!;
          if (items.isEmpty) {
            return Center(
              child: Padding(
                padding: EdgeInsets.all(32),
                child: Text(tr('Нажмите на сердечко в объявлении, и оно появится здесь'), textAlign: TextAlign.center),
              ),
            );
          }
          return RefreshIndicator(
            onRefresh: () async => setState(() { _future = Api.instance.favorites(); }),
            child: ListView.separated(
              padding: const EdgeInsets.all(12),
              itemCount: items.length,
              separatorBuilder: (_, _) => const SizedBox(height: 8),
              itemBuilder: (context, i) {
                final f = items[i];
                final x = f.listing;
                final drop = f.priceAtAdd - x.price;
                return Card(
                  child: ListTile(
                    leading: SizedBox(width: 56, height: 56, child: ListingThumb(listing: x)),
                    title: Text(x.title, maxLines: 2, overflow: TextOverflow.ellipsis),
                    subtitle: Text(money(x.price) + (drop > 0 ? '  ↓ ${money(drop)}' : '') +
                        (f.watch ? tr('\nСлежу за ценой') : '')),
                    isThreeLine: f.watch,
                    onTap: () => openListing(context, x),
                  ),
                );
              },
            ),
          );
        },
      ),
    );
  }
}
