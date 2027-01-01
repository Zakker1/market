import 'package:lucide_icons_flutter/lucide_icons.dart';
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
    // Bright tile in the listing's own hue with the category icon, as the cards on the website
    final placeholder = Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(radius),
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [HSLColor.fromAHSL(1, h, .72, .56).toColor(), HSLColor.fromAHSL(1, (h + 45) % 360, .70, .36).toColor()],
        ),
      ),
      alignment: Alignment.center,
      child: Icon(categoryIcons[cat?.icon] ?? LucideIcons.package, color: Colors.white.withValues(alpha: .92), size: iconSize),
    );
    if (listing.photos.isNotEmpty) {
      final ph = listing.photos.first;
      return ClipRRect(
        borderRadius: BorderRadius.circular(radius),
        child: Image.network(full ? ph.url : ph.thumbUrl, fit: BoxFit.cover, width: double.infinity, height: double.infinity,
            excludeFromSemantics: true, // the card reads out the title next to the photo
            errorBuilder: (_, _, _) => placeholder),
      );
    }
    return placeholder;
  }
}

/// The Sauda mark: a rounded square with an S and a dot, as in the website's sprite.
class SaudaMark extends StatelessWidget {
  const SaudaMark({super.key, this.size = 28, this.fill, this.on});
  final double size;
  final Color? fill, on;

  @override
  Widget build(BuildContext context) {
    final p = context.pal;
    return Semantics(
      label: 'Sauda',
      child: CustomPaint(size: Size.square(size), painter: _MarkPainter(fill ?? p.text, on ?? p.bg)),
    );
  }
}

class _MarkPainter extends CustomPainter {
  _MarkPainter(this.fill, this.on);
  final Color fill, on;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 32);
    canvas.drawRRect(RRect.fromLTRBR(1, 1, 31, 31, const Radius.circular(8)), Paint()..color = fill);
    final s = Path()
      ..moveTo(20.4, 11.2)
      ..cubicTo(19.5, 9.7, 17.9, 8.9, 16, 8.9)
      ..cubicTo(13.5, 8.9, 11.7, 10.3, 11.7, 12.2)
      ..cubicTo(11.7, 16.7, 20.7, 14.5, 20.7, 19.4)
      ..cubicTo(20.7, 21.5, 18.7, 23.1, 16, 23.1)
      ..cubicTo(13.9, 23.1, 12.1, 22.2, 11.1, 20.6);
    canvas.drawPath(s, Paint()
      ..color = on
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.4
      ..strokeCap = StrokeCap.round);
    canvas.drawCircle(const Offset(25, 7), 2.2, Paint()..color = on);
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.fill != fill || old.on != on;
}

class DirectionBadge extends StatelessWidget {
  const DirectionBadge(this.direction, {super.key});
  final String direction;

  @override
  Widget build(BuildContext context) {
    // Always on a white pill over the bright thumbnail, so the light-theme colours are used in both themes
    const p = Palette.light;
    final color = switch (direction) { 'buy' => p.violet, 'exchange' => p.amber, _ => p.accent };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(color: Colors.white.withValues(alpha: .94), borderRadius: BorderRadius.circular(99)),
      child: Text(directionLabels[direction] ?? direction, style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w800)),
    );
  }
}

String priceLabel(Listing x) => switch (x.direction) {
      'exchange' => tr('Обмен'),
      'buy' => trf('до {price}', {'price': money(x.price)}),
      _ => x.price > 0 && priceUnit(x).isNotEmpty ? '${money(x.price)} ${priceUnit(x)}' : money(x.price),
    };

// Real estate (core/realty.py): sale, rent by the month or by the night; no field means a sale.
const realtyCategories = {'apartments', 'houses', 'commercial', 'garages', 'land'};

String realtyDeal(Listing x) {
  final v = x.attributes['Тип сделки'] ?? '';
  return realtyCategories.contains(x.category) && (v == 'Аренда помесячно' || v == 'Посуточно') ? v : 'Продажа';
}

bool isDailyRental(Listing x) => {'apartments', 'houses'}.contains(x.category) && realtyDeal(x) == 'Посуточно';

bool hasMortgage(Listing x) =>
    realtyCategories.contains(x.category) && realtyDeal(x) == 'Продажа' && x.direction == 'sale' && x.price > 0;

String priceUnit(Listing x) => switch (realtyDeal(x)) {
      'Посуточно' => tr('за сутки'),
      'Аренда помесячно' => tr('в месяц'),
      _ => '',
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
          color: AppColors.card,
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
                    if (x.ownerId == null || x.ownerId != Api.instance.account.value?.id) // nobody saves their own listing
                      Positioned(right: 4, top: 4, child: HeartButton(listing: x)),
                  ]),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(priceLabel(x), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16, fontFeatures: [FontFeature.tabularFigures()])),
                    if (x.priceDropped)
                      Container(
                        margin: const EdgeInsets.only(top: 4),
                        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                        decoration: BoxDecoration(color: AppColors.greenTint, borderRadius: BorderRadius.circular(99)),
                        child: Text(tr('↓ цена снижена'), style: TextStyle(color: AppColors.green, fontSize: 11, fontWeight: FontWeight.w700)),
                      ),
                    const SizedBox(height: 4),
                    Text(x.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 14, height: 1.3)),
                    const SizedBox(height: 6),
                    Row(children: [
                      Icon(LucideIcons.mapPin, size: 13, color: AppColors.muted),
                      const SizedBox(width: 2),
                      Expanded(child: Text(x.city, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: AppColors.muted))),
                      Text(ago(x.createdAt), style: TextStyle(fontSize: 12, color: AppColors.muted)),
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
  const ListingGrid({super.key, required this.items, this.padding = const EdgeInsets.all(16), this.list = false});
  final List<Listing> items;
  final EdgeInsets padding;
  final bool list; // one listing per row: photo on the left, text on the right

  @override
  Widget build(BuildContext context) {
    if (list) {
      return SliverPadding(
        padding: padding,
        sliver: SliverList.separated(
          itemCount: items.length,
          separatorBuilder: (_, _) => const SizedBox(height: 10),
          itemBuilder: (context, i) => ListingRow(listing: items[i]),
        ),
      );
    }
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

/// A listing as one row of the list view.
class ListingRow extends StatelessWidget {
  const ListingRow({super.key, required this.listing});
  final Listing listing;

  @override
  Widget build(BuildContext context) {
    final x = listing;
    return Material(
      color: AppColors.card,
      borderRadius: BorderRadius.circular(16),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => openListing(context, x),
        child: SizedBox(
          height: 112,
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SizedBox(
              width: 136,
              child: Stack(children: [
                Positioned.fill(child: Hero(tag: 'thumb-${x.id}', child: ListingThumb(listing: x))),
                Positioned(left: 6, top: 6, child: DirectionBadge(x.direction)),
              ]),
            ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(priceLabel(x), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16, fontFeatures: [FontFeature.tabularFigures()])),
                  const SizedBox(height: 2),
                  Text(x.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 14, height: 1.3)),
                  const Spacer(),
                  Row(children: [
                    Icon(LucideIcons.mapPin, size: 13, color: AppColors.muted),
                    const SizedBox(width: 2),
                    Expanded(child: Text(x.city, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: AppColors.muted))),
                    Text(ago(x.createdAt), style: TextStyle(fontSize: 12, color: AppColors.muted)),
                  ]),
                ]),
              ),
            ),
          ]),
        ),
      ),
    );
  }
}

/// The heart on a card: saved at once, the same everywhere in the app.
class HeartButton extends StatelessWidget {
  const HeartButton({super.key, required this.listing});
  final Listing listing;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<Set<String>>(
        valueListenable: Api.instance.hearts,
        builder: (context, hearts, _) {
          final on = hearts.contains(listing.id);
          return IconButton(
            tooltip: on ? tr('Убрать из избранного') : tr('В избранное'),
            style: IconButton.styleFrom(backgroundColor: Colors.white.withValues(alpha: .92)),
            iconSize: 18,
            onPressed: () async {
              final messenger = ScaffoldMessenger.of(context);
              try {
                await Api.instance.toggleHeart(listing.id);
              } catch (e) {
                messenger.showSnackBar(SnackBar(content: Text(e is ApiException ? e.message : tr('Нет связи с сервером'))));
              }
            },
            icon: AnimatedSwitcher(
              duration: const Duration(milliseconds: 250),
              transitionBuilder: (c, a) => ScaleTransition(scale: a, child: c),
              child: Icon(LucideIcons.heart, key: ValueKey(on), color: on ? Palette.light.red : Palette.light.text),
            ),
          );
        },
      );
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
        Icon(LucideIcons.wifiOff, size: 44, color: AppColors.muted),
        const SizedBox(height: 12),
        Text(tr('Нет связи с сервером'), style: heading(18)),
        const SizedBox(height: 6),
        Text('${tr('Нет связи с сервером. Попробуйте ещё раз.')}\n$error', textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted)),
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
          decoration: BoxDecoration(color: AppColors.accentTint, borderRadius: BorderRadius.circular(12)),
          child: Icon(icon, color: AppColors.accent, size: 28),
        ),
        const SizedBox(height: 14),
        Text(title, style: heading(20)),
        const SizedBox(height: 6),
        Text(text, textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted)),
        if (action != null) ...[const SizedBox(height: 16), action!],
      ]),
    );
  }
}

/// Translucent pill button for the night hero.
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
