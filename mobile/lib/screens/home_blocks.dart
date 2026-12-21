import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../category_art.dart';
import '../i18n.dart';
import '../main.dart';
import '../theme.dart';
import '../widgets.dart';

/// Top-level category of a listing's category: the key of its animated picture.
String topCategory(String slug) {
  var c = Api.instance.categoryBySlug(slug);
  while (c != null && c.parent != null) {
    c = Api.instance.categoryBySlug(c.parent!);
  }
  return c?.slug ?? 'other';
}

/// Sub-categories with a drawing of their own (as artSlug on the website); the rest use the top category's.
const _artSubcats = {'laptops': 'laptops', 'computers': 'laptops', 'tv': 'tv', 'monitors': 'tv', 'audio': 'audio',
  'gaming': 'gaming', 'photo': 'photo'};

/// Which drawing a listing without photos shows.
String artCategory(String slug) => _artSubcats[slug] ?? topCategory(slug);

/// Colours of the three directions, as the website's cards (light and dark).
({Color tint, Color accent}) _dirColors(BuildContext context, String d) {
  final dark = Theme.of(context).brightness == Brightness.dark;
  return switch (d) {
    'buy' => dark ? (tint: const Color(0xFF1E1A48), accent: const Color(0xFFA89CFF)) : (tint: const Color(0xFFEBE7FF), accent: const Color(0xFF5B45E0)),
    'exchange' => dark ? (tint: const Color(0xFF33240F), accent: const Color(0xFFFFB066)) : (tint: const Color(0xFFFFECD2), accent: const Color(0xFF9C4A0A)),
    _ => dark ? (tint: const Color(0xFF0F2A39), accent: const Color(0xFF5CD3EA)) : (tint: const Color(0xFFDCF3F9), accent: const Color(0xFF00728C)),
  };
}

/// «Три направления на одной площадке»: a wide sale stall, then buy and exchange side by side,
/// each with its animated scene and a live example. A tap plays the scene faster and opens the catalog.
class DirectionsBlock extends StatelessWidget {
  const DirectionsBlock({super.key, this.sale, this.buy, this.exchange});
  final Listing? sale, buy, exchange;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Column(children: [
        _DirCard(dir: 'sale', title: tr('Продажа'), text: tr('Обычные объявления продавцов: частных и бизнеса. История цены видна всем.'),
            label: tr('Сейчас продают'), example: sale, wide: true),
        const SizedBox(height: 12),
        IntrinsicHeight(
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Expanded(child: _DirCard(dir: 'buy', title: tr('Покупка'), text: tr('Продавцы откликаются на запрос сами'), label: tr('Сейчас ищут'), example: buy)),
            const SizedBox(width: 12),
            Expanded(child: _DirCard(dir: 'exchange', title: tr('Обмен'), text: tr('С доплатой или без'), label: tr('Сейчас меняют'), example: exchange)),
          ]),
        ),
      ]),
    );
  }
}

class _DirCard extends StatefulWidget {
  const _DirCard({required this.dir, required this.title, required this.text, required this.label, this.example, this.wide = false});
  final String dir, title, text, label;
  final Listing? example;
  final bool wide;

  @override
  State<_DirCard> createState() => _DirCardState();
}

class _DirCardState extends State<_DirCard> {
  final _art = GlobalKey<CategoryArtState>();

  @override
  Widget build(BuildContext context) {
    final c = _dirColors(context, widget.dir);
    final x = widget.example;
    final detail = x == null
        ? null
        : switch (widget.dir) {
            'buy' => '${tr('до')} ${money(x.price)} · ${x.city}',
            'exchange' => x.exchangeFor != null ? '${tr('Взамен:')} ${x.exchangeFor}' : x.city,
            _ => '${money(x.price)} · ${x.city}',
          };
    final ticket = x == null
        ? null
        : Transform.rotate(
            angle: -.025,
            child: Container(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 9),
              decoration: BoxDecoration(color: context.pal.card, borderRadius: BorderRadius.circular(12),
                  border: Border(left: BorderSide(color: c.accent, width: 3))),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                Text(widget.label, style: TextStyle(color: c.accent, fontSize: 11, fontWeight: FontWeight.w800)),
                Text(x.title, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700)),
                Text(detail!, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 11, color: context.pal.muted)),
              ]),
            ),
          );
    final copy = Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(widget.title, style: heading(widget.wide ? 24 : 19)),
      const SizedBox(height: 4),
      Text(widget.text, style: TextStyle(color: context.pal.muted, fontSize: 13, height: 1.3)),
      if (ticket != null) ...[const SizedBox(height: 10), ticket],
    ]);
    return Material(
      color: c.tint,
      borderRadius: BorderRadius.circular(22),
      child: InkWell(
        borderRadius: BorderRadius.circular(22),
        onTapDown: (_) => _art.currentState?.boost(),
        onTap: () => Shell.openCatalog(context, direction: widget.dir),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: widget.wide
              ? Row(children: [
                  Expanded(child: copy),
                  const SizedBox(width: 8),
                  CategoryArt(key: _art, slug: widget.dir, scene: true, width: 150),
                ])
              : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Center(child: CategoryArt(key: _art, slug: widget.dir, scene: true, width: 130)),
                  const SizedBox(height: 6),
                  copy,
                ]),
        ),
      ),
    );
  }
}

/// «Свежие объявления»: the newest listing large, the rest in two columns. Order is by freshness only.
class FreshFeed extends StatelessWidget {
  const FreshFeed({super.key, required this.items});
  final List<Listing> items;

  @override
  Widget build(BuildContext context) {
    if (items.isEmpty) return const SliverToBoxAdapter(child: SizedBox.shrink());
    return SliverPadding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
      // 18.12.2026: all cards the same size, as on the website; the big lead card pushed the rest a screen down
      sliver: SliverGrid(
        gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(
            maxCrossAxisExtent: 240, mainAxisSpacing: 12, crossAxisSpacing: 12, mainAxisExtent: 262),
        delegate: SliverChildBuilderDelegate((context, i) => FreshCard(listing: items[i], index: i), childCount: items.length),
      ),
    );
  }
}

/// «Для вас»: from the person's own views and hearts; every card says why it is here. No paid promotion.
class ForYouFeed extends StatelessWidget {
  const ForYouFeed({super.key, required this.items});
  final List<FeedItem> items;

  static String why(FeedItem f) {
    if (f.reason == 'fresh' || f.category == null) return tr('свежие объявления');
    final c = Api.instance.categoryBySlug(f.category!);
    final name = c == null ? f.category! : (appLang.value == 'kk' ? c.nameKk : c.name);
    final base = '${tr(f.reason == 'fav' ? 'похоже на ваше избранное' : 'вы смотрели')} «$name»';
    return f.samePrice ? '$base, ${tr('в той же цене')}' : base;
  }

  @override
  Widget build(BuildContext context) {
    if (items.isEmpty) return const SliverToBoxAdapter(child: SizedBox.shrink());
    return SliverPadding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
      sliver: SliverGrid(
        gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(
            maxCrossAxisExtent: 240, mainAxisSpacing: 12, crossAxisSpacing: 12, mainAxisExtent: 300),
        delegate: SliverChildBuilderDelegate(
          (context, i) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SizedBox(height: 262, child: FreshCard(listing: items[i].listing, index: i)),
            const SizedBox(height: 6),
            Text(why(items[i]), maxLines: 2, overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 12, height: 1.25, color: Theme.of(context).hintColor)),
          ]),
          childCount: items.length,
        ),
      ),
    );
  }
}

/// «Вы недавно смотрели»: a row of small cards, scrolled sideways.
class RecentRow extends StatelessWidget {
  const RecentRow({super.key, required this.items});
  final List<Listing> items;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 168,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        itemCount: items.length,
        separatorBuilder: (_, _) => const SizedBox(width: 10),
        itemBuilder: (context, i) {
          final x = items[i];
          return Semantics(
            button: true,
            label: '${x.title}, ${money(x.price)}',
            child: InkWell(
              borderRadius: BorderRadius.circular(12),
              onTap: () => openListing(context, x),
              child: SizedBox(
                width: 140,
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  ClipRRect(
                    borderRadius: BorderRadius.circular(12),
                    child: SizedBox(height: 100, width: 140, child: ListingThumb(listing: x, iconSize: 32)),
                  ),
                  const SizedBox(height: 4),
                  Text(money(x.price), style: const TextStyle(fontWeight: FontWeight.w700)),
                  Text(x.title, maxLines: 2, overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12, color: Theme.of(context).hintColor)),
                ]),
              ),
            ),
          );
        },
      ),
    );
  }
}

class FreshCard extends StatefulWidget {
  const FreshCard({super.key, required this.listing, this.lead = false, this.index = 0});
  final Listing listing;
  final bool lead;
  final int index;

  @override
  State<FreshCard> createState() => _FreshCardState();
}

class _FreshCardState extends State<FreshCard> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 520));
  final _art = GlobalKey<CategoryArtState>();
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    if (reduceMotion(context)) {
      _c.value = 1;
      return;
    }
    Future.delayed(Duration(milliseconds: 70 * (widget.index % 8)), () {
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
    final x = widget.listing, lead = widget.lead, pal = context.pal;
    final top = artCategory(x.category);
    final cat = Api.instance.categoryBySlug(x.category);
    final fresh = DateTime.now().difference(x.createdAt).inMinutes < 60;
    final dark = Theme.of(context).brightness == Brightness.dark;
    final tint = HSLColor.fromAHSL(1, x.hue.toDouble() % 360, dark ? .32 : .7, dark ? .2 : .92).toColor();
    final pic = x.photos.isNotEmpty
        ? Hero(tag: 'thumb-${x.id}', child: ListingThumb(listing: x))
        : ColoredBox(color: tint, child: Center(child: CategoryArt(key: _art, slug: top, width: lead ? 170 : 104)));
    final anim = CurvedAnimation(parent: _c, curve: Curves.easeOutCubic);
    return FadeTransition(
      opacity: anim,
      child: SlideTransition(
        position: Tween(begin: const Offset(0, .1), end: Offset.zero).animate(anim),
        child: Material(
          color: pal.card,
          borderRadius: BorderRadius.circular(20),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTapDown: (_) => _art.currentState?.boost(),
            onTap: () => openListing(context, x),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              AspectRatio(
                aspectRatio: lead ? 16 / 10 : 4 / 3,
                child: Stack(children: [
                  Positioned.fill(child: pic),
                  Positioned(
                    left: 8,
                    bottom: 8,
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
                      decoration: BoxDecoration(
                          color: fresh ? pal.sun : const Color(0xB80B1530), borderRadius: BorderRadius.circular(99)),
                      child: Text(fresh ? tr('только что') : ago(x.createdAt),
                          style: TextStyle(color: fresh ? pal.onSun : Colors.white, fontSize: 11, fontWeight: FontWeight.w700)),
                    ),
                  ),
                ]),
              ),
              Padding(
                padding: EdgeInsets.fromLTRB(12, 10, 12, lead ? 14 : 10),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(children: [
                    Flexible(child: Text(priceLabel(x), overflow: TextOverflow.ellipsis,
                        style: heading(lead ? 22 : 16).copyWith(fontFeatures: const [FontFeature.tabularFigures()]))),
                    if (x.priceDropped) ...[
                      const SizedBox(width: 6),
                      Text(money(x.priceHistory.first.price),
                          style: TextStyle(fontSize: 12, color: pal.muted, decoration: TextDecoration.lineThrough)),
                    ],
                  ]),
                  if (x.priceDropped)
                    Container(
                      margin: const EdgeInsets.only(top: 3),
                      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                      decoration: BoxDecoration(color: pal.greenTint, borderRadius: BorderRadius.circular(99)),
                      child: Row(mainAxisSize: MainAxisSize.min, children: [
                        Icon(LucideIcons.trendingDown, size: 12, color: pal.green),
                        const SizedBox(width: 3),
                        Text(tr('цена снизилась'), style: TextStyle(color: pal.green, fontSize: 11, fontWeight: FontWeight.w700)),
                      ]),
                    ),
                  const SizedBox(height: 3),
                  Text(x.title, maxLines: lead ? 2 : 1, overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: lead ? 16 : 14, fontWeight: lead ? FontWeight.w700 : FontWeight.w400, height: 1.3)),
                  const SizedBox(height: 5),
                  Row(children: [
                    CategoryArt(slug: top, width: 24, playing: false),
                    const SizedBox(width: 4),
                    Flexible(child: Text(cat?.name ?? '', overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: pal.muted))),
                  ]),
                  const SizedBox(height: 2),
                  Row(children: [
                    Icon(LucideIcons.mapPin, size: 12, color: pal.muted),
                    const SizedBox(width: 3),
                    Expanded(
                      child: Text([if (x.district != null) x.district!, x.city].join(', '),
                          overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: pal.muted)),
                    ),
                  ]),
                ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}
