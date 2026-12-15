import 'package:material_ui/material_ui.dart';

import 'i18n.dart';
import 'api.dart';
import 'screens/listing_screen.dart';
import 'theme.dart';

/// Coloured placeholder picture with the category icon, until media storage exists.
class ListingThumb extends StatelessWidget {
  const ListingThumb({super.key, required this.listing, this.radius = 0, this.iconSize = 42, this.full = false});
  final Listing listing;
  final double radius, iconSize;
  final bool full;

  @override
  Widget build(BuildContext context) {
    final h = listing.hue.toDouble();
    final cat = Api.instance.categoryBySlug(listing.category);
    if (listing.photos.isNotEmpty) {
      final p = listing.photos.first;
      return ClipRRect(
        borderRadius: BorderRadius.circular(radius),
        child: Image.network(full ? p.url : p.thumbUrl, fit: BoxFit.cover, width: double.infinity, height: double.infinity,
            excludeFromSemantics: true, // the card reads out the title next to the photo
            errorBuilder: (_, _, _) => ColoredBox(color: HSLColor.fromAHSL(1, h, .6, .5).toColor())),
      );
    }
    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(radius),
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [
            HSLColor.fromAHSL(1, h, .72, .56).toColor(),
            HSLColor.fromAHSL(1, (h + 45) % 360, .70, .36).toColor(),
          ],
        ),
      ),
      alignment: Alignment.center,
      child: Icon(categoryIcons[cat?.icon] ?? Icons.inventory_2_outlined, color: Colors.white.withValues(alpha: .92), size: iconSize),
    );
  }
}

class DirectionBadge extends StatelessWidget {
  const DirectionBadge(this.direction, {super.key});
  final String direction;

  @override
  Widget build(BuildContext context) {
    final color = switch (direction) { 'buy' => AppColors.violet, 'exchange' => const Color(0xFFD0601B), _ => const Color(0xFF036C86) };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(color: Colors.white.withValues(alpha: .92), borderRadius: BorderRadius.circular(99)),
      child: Text(directionLabels[direction] ?? direction, style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w800)),
    );
  }
}

String priceLabel(Listing x) => switch (x.direction) {
      'exchange' => tr('Обмен'),
      'buy' => trf('до {price}', {'price': money(x.price)}),
      _ => money(x.price),
    };

/// Listing card used in grids. Pops in with a short fade and slide.
class ListingCard extends StatefulWidget {
  const ListingCard({super.key, required this.listing, this.index = 0});
  final Listing listing;
  final int index;

  @override
  State<ListingCard> createState() => _ListingCardState();
}

class _ListingCardState extends State<ListingCard> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 500));
  bool _fav = false;
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    // With the system's reduce-motion setting the card is shown at once, without the slide-in.
    if (reduceMotion(context)) {
      _c.value = 1;
      return;
    }
    Future.delayed(Duration(milliseconds: 60 * (widget.index % 8)), () {
      if (mounted) _c.forward();
    });
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final x = widget.listing;
    final anim = CurvedAnimation(parent: _c, curve: Curves.easeOutCubic);
    return FadeTransition(
      opacity: anim,
      child: SlideTransition(
        position: Tween(begin: const Offset(0, .12), end: Offset.zero).animate(anim),
        child: Material(
          color: Colors.white,
          borderRadius: BorderRadius.circular(18),
          clipBehavior: Clip.antiAlias,
          elevation: 0,
          child: InkWell(
            onTap: () => openListing(context, x),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                AspectRatio(
                  aspectRatio: 4 / 3,
                  child: Stack(children: [
                    Positioned.fill(child: Hero(tag: 'thumb-${x.id}', child: ListingThumb(listing: x))),
                    Positioned(left: 8, top: 8, child: DirectionBadge(x.direction)),
                    Positioned(
                      right: 4,
                      top: 4,
                      child: IconButton(
                        style: IconButton.styleFrom(backgroundColor: Colors.white.withValues(alpha: .92)),
                        iconSize: 18,
                        onPressed: () => setState(() => _fav = !_fav),
                        icon: AnimatedSwitcher(
                          duration: const Duration(milliseconds: 250),
                          transitionBuilder: (c, a) => ScaleTransition(scale: a, child: c),
                          child: Icon(_fav ? Icons.favorite : Icons.favorite_border,
                              key: ValueKey(_fav), color: _fav ? const Color(0xFFFF4D6D) : AppColors.text),
                        ),
                      ),
                    ),
                  ]),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(priceLabel(x), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
                    if (x.priceDropped)
                      Container(
                        margin: const EdgeInsets.only(top: 4),
                        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                        decoration: BoxDecoration(color: const Color(0xFFE3F6EE), borderRadius: BorderRadius.circular(99)),
                        child: Text(tr('↓ цена снижена'), style: TextStyle(color: AppColors.green, fontSize: 11, fontWeight: FontWeight.w700)),
                      ),
                    const SizedBox(height: 4),
                    Text(x.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 14, height: 1.3)),
                    const SizedBox(height: 6),
                    Row(children: [
                      const Icon(Icons.place_outlined, size: 14, color: AppColors.muted),
                      const SizedBox(width: 2),
                      Expanded(child: Text(x.city, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12, color: AppColors.muted))),
                      Text(ago(x.createdAt), style: const TextStyle(fontSize: 12, color: AppColors.muted)),
                    ]),
                  ]),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Responsive grid: 2 columns on phones, more on tablets and the web.
class ListingGrid extends StatelessWidget {
  const ListingGrid({super.key, required this.items, this.padding = const EdgeInsets.all(16)});
  final List<Listing> items;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) {
    return SliverPadding(
      padding: padding,
      sliver: SliverGrid(
        gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(
          maxCrossAxisExtent: 240,
          mainAxisSpacing: 12,
          crossAxisSpacing: 12,
          mainAxisExtent: 285,
        ),
        delegate: SliverChildBuilderDelegate(
          (context, i) => ListingCard(listing: items[i], index: i),
          childCount: items.length,
        ),
      ),
    );
  }
}

void openListing(BuildContext context, Listing x) {
  Navigator.of(context).push(PageRouteBuilder(
    transitionDuration: const Duration(milliseconds: 420),
    pageBuilder: (_, a, _) => FadeTransition(opacity: a, child: ListingScreen(listing: x)),
  ));
}

class ErrorView extends StatelessWidget {
  const ErrorView({super.key, required this.error, required this.onRetry});
  final Object error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(32),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        const Icon(Icons.wifi_off_rounded, size: 48, color: AppColors.muted),
        const SizedBox(height: 12),
        Text(tr('Нет связи с сервером'), style: TextStyle(fontWeight: FontWeight.w800, fontSize: 18)),
        const SizedBox(height: 6),
        Text('${tr('Нет связи с сервером. Попробуйте ещё раз.')}\n$error', textAlign: TextAlign.center, style: const TextStyle(color: AppColors.muted)),
        const SizedBox(height: 16),
        OutlinedButton(onPressed: onRetry, child: Text(tr('Повторить'))),
      ]),
    );
  }
}

class EmptyView extends StatelessWidget {
  const EmptyView({super.key, required this.icon, required this.title, required this.text, this.action});
  final IconData icon;
  final String title, text;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(32),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Container(
          width: 64, height: 64,
          decoration: BoxDecoration(color: const Color(0xFFE8F7FB), borderRadius: BorderRadius.circular(20)),
          child: Icon(icon, color: AppColors.sky, size: 30),
        ),
        const SizedBox(height: 14),
        Text(title, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 20)),
        const SizedBox(height: 6),
        Text(text, textAlign: TextAlign.center, style: const TextStyle(color: AppColors.muted)),
        if (action != null) ...[const SizedBox(height: 16), action!],
      ]),
    );
  }
}

/// Translucent pill button for dark headers.
class GlassChip extends StatelessWidget {
  const GlassChip({super.key, required this.label, required this.onTap, this.fontSize = 14});
  final String label;
  final VoidCallback onTap;
  final double fontSize;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.white.withValues(alpha: .1),
      shape: StadiumBorder(side: BorderSide(color: Colors.white.withValues(alpha: .22))),
      child: InkWell(
        customBorder: const StadiumBorder(),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
          child: Text(label, style: TextStyle(color: Colors.white, fontSize: fontSize, fontWeight: FontWeight.w700)),
        ),
      ),
    );
  }
}

/// True when the system asks for less motion (Android "Remove animations", iOS "Reduce Motion").
bool reduceMotion(BuildContext context) => MediaQuery.disableAnimationsOf(context) || MediaQuery.reduceMotionOf(context);
