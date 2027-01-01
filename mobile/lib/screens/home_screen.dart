import '../i18n.dart';
import 'dart:async';
import 'dart:math' as math;

import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../category_art.dart';
import 'home_blocks.dart';
import '../main.dart';
import '../theme.dart';
import '../widgets.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late Future<(List<Listing>, List<Listing>, List<Category>, List<Listing>)> _data = _load();
  List<FeedItem> _forYou = const [];
  List<Listing> _recent = const [];

  Future<(List<Listing>, List<Listing>, List<Category>, List<Listing>)> _load() async {
    final cats = await Api.instance.categories();
    final fresh = await Api.instance.search(direction: 'sale');
    final wants = await Api.instance.search(direction: 'buy');
    final swaps = await Api.instance.search(direction: 'exchange');
    // «Для вас» from the person's own views and hearts; no history yet: the block is not shown
    try {
      final (items, recent, personal) = await Api.instance.forYou(limit: 8);
      _forYou = personal ? items : const [];
      _recent = recent;
    } catch (_) {
      _forYou = const [];
      _recent = const [];
    }
    // fresh listings only by freshness (no VIP or promotion), all the same size
    return (fresh.take(8).toList(), wants.take(3).toList(), cats, swaps.take(1).toList());
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder(
      future: _data,
      builder: (context, snap) {
        return RefreshIndicator(
          onRefresh: () async => setState(() { _data = _load(); }),
          child: CustomScrollView(slivers: [
            const SliverToBoxAdapter(child: _Hero()),
            if (snap.hasError)
              SliverToBoxAdapter(child: ErrorView(error: snap.error!, onRetry: () => setState(() { _data = _load(); })))
            else if (!snap.hasData)
              const SliverToBoxAdapter(child: Padding(padding: EdgeInsets.all(40), child: Center(child: CircularProgressIndicator())))
            else ...[
              const SliverToBoxAdapter(child: SizedBox(height: 14)),
              SliverToBoxAdapter(child: _Categories(snap.data!.$3.where((c) => c.parent == null).toList())),
              // 18.12.2026: listings right after the categories, the explanation blocks below them
              if (_forYou.isNotEmpty || _recent.isNotEmpty) ...[
                _title(tr('Для вас')),
                SliverToBoxAdapter(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
                    child: Text(tr('По вашим просмотрам и избранному. Платного продвижения нет.'),
                        style: TextStyle(fontSize: 13, color: Theme.of(context).hintColor)),
                  ),
                ),
                if (_recent.isNotEmpty) ...[
                  _sub(tr('Вы недавно смотрели')),
                  SliverToBoxAdapter(child: RecentRow(items: _recent)),
                ],
                if (_forYou.isNotEmpty) ...[
                  _sub(tr('Может понравиться')),
                  ForYouFeed(items: _forYou),
                ],
              ],
              _title(tr('Свежие объявления'), action: () => Shell.openCatalog(context, direction: 'sale')),
              FreshFeed(items: snap.data!.$1),
              _title(tr('Покупатели ищут'), action: () => Shell.openCatalog(context, direction: 'buy')),
              SliverList.list(children: [for (final w in snap.data!.$2) _WantTile(w)]),
              _title(tr('Три направления на одной площадке')),
              SliverToBoxAdapter(
                child: DirectionsBlock(
                  sale: _example(snap.data!.$1),
                  buy: _example(snap.data!.$2),
                  exchange: snap.data!.$4.firstOrNull,
                ),
              ),
              const SliverToBoxAdapter(child: _BotPromo()),
              const SliverToBoxAdapter(child: SizedBox(height: 32)),
            ],
          ]),
        );
      },
    );
  }

  /// A live example for a direction card: the newest one with a price and a real title.
  static Listing? _example(List<Listing> items) =>
      items.where((x) => x.price > 0 && x.title.length > 6).firstOrNull ?? items.firstOrNull;

  Widget _sub(String text) => SliverToBoxAdapter(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
          child: Text(text, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
        ),
      );

  Widget _title(String text, {VoidCallback? action}) => SliverToBoxAdapter(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 24, 8, 12),
          child: Row(children: [
            Expanded(child: Text(text, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800))),
            if (action != null) TextButton(onPressed: action, child: Text(tr('Все →'))),
          ]),
        ),
      );
}

/// Dark animated header: drifting colour blobs, a rotating word and a search field.
class _Hero extends StatefulWidget {
  const _Hero();

  @override
  State<_Hero> createState() => _HeroState();
}

class _HeroState extends State<_Hero> with TickerProviderStateMixin {
  late final _bg = AnimationController(vsync: this, duration: const Duration(seconds: 14))..repeat();
  late final _intro = AnimationController(vsync: this, duration: const Duration(milliseconds: 1100))..forward();
  static List<String> get _words => [tr('ищете'), tr('продаёте'), tr('меняете')];
  int _word = 0;
  Timer? _timer;
  final _search = TextEditingController();

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(milliseconds: 2400), (_) => setState(() => _word = (_word + 1) % _words.length));
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Reduce motion: the background stands still, the intro is shown at once and the word does not rotate
    if (reduceMotion(context)) {
      _bg.stop();
      _intro.value = 1;
      _timer?.cancel();
    } else if (!_bg.isAnimating) {
      _bg.repeat();
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _bg.dispose();
    _intro.dispose();
    _search.dispose();
    super.dispose();
  }

  Widget _rise(int step, Widget child) {
    final a = CurvedAnimation(parent: _intro, curve: Interval(step * .12, math.min(1, .5 + step * .12), curve: Curves.easeOutCubic));
    return FadeTransition(
      opacity: a,
      child: SlideTransition(position: Tween(begin: const Offset(0, .25), end: Offset.zero).animate(a), child: child),
    );
  }

  @override
  Widget build(BuildContext context) {
    final top = MediaQuery.paddingOf(context).top;
    return ClipRRect(
      borderRadius: const BorderRadius.vertical(bottom: Radius.circular(32)),
      child: Container(
        color: AppColors.ink,
        child: Stack(children: [
          Positioned.fill(
            child: AnimatedBuilder(animation: _bg, builder: (_, _) => CustomPaint(painter: _BlobPainter(_bg.value))),
          ),
          Padding(
            padding: EdgeInsets.fromLTRB(20, top + 12, 20, 20),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              _rise(0, Row(children: [
                SaudaMark(size: 30, fill: AppColors.glow, on: AppColors.ink),
                const SizedBox(width: 8),
                const Text('Sauda', style: TextStyle(color: Colors.white, fontSize: 22, fontWeight: FontWeight.w900)),
                const Spacer(),
                _pill(tr('Умный поиск')),
              ])),
              const SizedBox(height: 16),
              _rise(1, Text(tr('Найдём то,\nчто вы'),
                  style: TextStyle(color: Colors.white, fontSize: 36, height: 1.08, fontWeight: FontWeight.w900, letterSpacing: -1))),
              _rise(1, ConstrainedBox(
                // minHeight, not height: with large system text the word must not be cut off
                constraints: const BoxConstraints(minHeight: 46),
                child: AnimatedSwitcher(
                  duration: reduceMotion(context) ? Duration.zero : const Duration(milliseconds: 500),
                  transitionBuilder: (child, a) => FadeTransition(
                    opacity: a,
                    child: SlideTransition(position: Tween(begin: const Offset(0, .5), end: Offset.zero).animate(a), child: child),
                  ),
                  layoutBuilder: (cur, prev) => Stack(alignment: Alignment.centerLeft, children: [...prev, ?cur]),
                  child: Text(_words[_word],
                      key: ValueKey(_word),
                      style: TextStyle(color: AppColors.sun, fontSize: 36, height: 1.2, fontWeight: FontWeight.w900, letterSpacing: -1)),
                ),
              )),
              const SizedBox(height: 14),
              _rise(3, TextField(
                controller: _search,
                textInputAction: TextInputAction.search,
                onSubmitted: (q) => Shell.openCatalog(context, q: q),
                decoration: InputDecoration(
                  hintText: tr('iPhone 15 Pro, диван, шины R17…'),
                  prefixIcon: const Icon(LucideIcons.search, size: 20),
                  suffixIcon: Padding(
                    padding: const EdgeInsets.all(6),
                    child: IconButton.filled(
                      tooltip: tr('Найти'),
                      style: IconButton.styleFrom(backgroundColor: AppColors.sun, foregroundColor: AppColors.onSun),
                      onPressed: () => Shell.openCatalog(context, q: _search.text),
                      icon: const Icon(LucideIcons.arrowRight),
                    ),
                  ),
                  border: OutlineInputBorder(borderRadius: BorderRadius.circular(18), borderSide: BorderSide.none),
                  enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(18), borderSide: BorderSide.none),
                ),
              )),
              const SizedBox(height: 14),
              _rise(4, Wrap(spacing: 8, runSpacing: 8, children: [
                for (final (label, dir) in [(tr('Купить'), 'sale'), (tr('Запросы покупателей'), 'buy'), (tr('Обмен'), 'exchange')])
                  GlassChip(label: label, onTap: () => Shell.openCatalog(context, direction: dir)),
              ])),
            ]),
          ),
        ]),
      ),
    );
  }

  Widget _pill(String text) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        decoration: BoxDecoration(
          color: Colors.white.withValues(alpha: .1),
          borderRadius: BorderRadius.circular(99),
          border: Border.all(color: Colors.white.withValues(alpha: .2)),
        ),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Icon(LucideIcons.sparkles, size: 14, color: AppColors.sun),
          const SizedBox(width: 6),
          Text(text, style: const TextStyle(color: Color(0xFFD8F6FF), fontSize: 12, fontWeight: FontWeight.w700)),
        ]),
      );
}

class _BlobPainter extends CustomPainter {
  _BlobPainter(this.t);
  final double t;

  @override
  void paint(Canvas canvas, Size size) {
    final a = t * 2 * math.pi;
    void blob(Color c, double x, double y, double r) {
      canvas.drawCircle(
        Offset(x * size.width, y * size.height),
        r,
        Paint()
          ..color = c
          ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 60),
      );
    }

    blob(const Color(0x990089B0), .1 + .15 * math.sin(a), .15 + .1 * math.cos(a), 160);
    blob(const Color(0x775B3DF5), .9 - .15 * math.cos(a), .35 + .15 * math.sin(a), 150);
    blob(const Color(0x55FFB020), .5 + .2 * math.sin(a + 1), 1.0 - .1 * math.cos(a), 140);
  }

  @override
  bool shouldRepaint(_BlobPainter old) => old.t != t;
}

class _Categories extends StatelessWidget {
  const _Categories(this.cats);
  final List<Category> cats;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 104,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        itemCount: cats.length,
        separatorBuilder: (_, _) => const SizedBox(width: 10),
        itemBuilder: (context, i) => _CategoryTile(cats[i]),
      ),
    );
  }
}

/// Category card with its animated illustration; a tap plays the picture faster, then opens the catalog.
class _CategoryTile extends StatefulWidget {
  const _CategoryTile(this.c);
  final Category c;

  @override
  State<_CategoryTile> createState() => _CategoryTileState();
}

class _CategoryTileState extends State<_CategoryTile> {
  final _art = GlobalKey<CategoryArtState>();

  Category get c => widget.c;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: AppColors.card,
      borderRadius: BorderRadius.circular(18),
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTapDown: (_) => _art.currentState?.boost(),
        onTap: () => Shell.openCatalog(context, category: c.slug),
        child: SizedBox(
          width: 104,
          child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
            if (CategoryArt.has(c.slug))
              CategoryArt(key: _art, slug: c.slug, width: 56)
            else
              SizedBox(height: 42, child: Icon(categoryIcons[c.icon] ?? LucideIcons.package, color: AppColors.accent, size: 28)),
            const SizedBox(height: 4),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 4),
              child: Text(c.name, maxLines: 2, textAlign: TextAlign.center,
                  style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700, height: 1.2)),
            ),
          ]),
        ),
      ),
    );
  }
}

class _WantTile extends StatelessWidget {
  const _WantTile(this.x);
  final Listing x;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
      child: Material(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(18),
        child: ListTile(
          contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
          leading: Container(
            width: 44, height: 44,
            decoration: BoxDecoration(color: AppColors.violetTint, borderRadius: BorderRadius.circular(14)),
            child: Icon(LucideIcons.shoppingBag, color: AppColors.violet),
          ),
          title: Text(x.title, style: const TextStyle(fontWeight: FontWeight.w700)),
          subtitle: Text('${x.city} · ${trf('бюджет до {price}', {'price': money(x.price)})}${x.quantity > 1 ? ' · ${x.quantity} ${tr('шт.')}' : ''}'),
          onTap: () => openListing(context, x),
        ),
      ),
    );
  }
}

class _BotPromo extends StatelessWidget {
  const _BotPromo();

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
      child: Container(
        padding: const EdgeInsets.all(22),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(26),
          gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [AppColors.ink, AppColors.ink2]),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(LucideIcons.bot, color: AppColors.glow, size: 34),
          const SizedBox(height: 10),
          Text(tr('Поручите поиск боту'), style: TextStyle(color: Colors.white, fontSize: 22, fontWeight: FontWeight.w900)),
          const SizedBox(height: 6),
          Text(tr('Он соберёт партию из нескольких продавцов и честно покажет тип совпадения.'),
              style: TextStyle(color: Colors.white.withValues(alpha: .88))),
          const SizedBox(height: 16),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
            onPressed: () => Shell.openBot(context, tr('Куплю 15 ноутбуков ThinkPad до 2,7 млн')),
            child: Text(tr('Попробовать')),
          ),
        ]),
      ),
    );
  }
}
