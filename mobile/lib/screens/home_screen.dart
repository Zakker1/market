import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../i18n.dart';
import '../main.dart';
import '../theme.dart';
import '../widgets.dart';

/// Home, the same structure as the website's: a plain headline with the search,
/// the board of listings posted just now, categories as a list, the three directions,
/// fresh listings and buyer requests.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late Future<(List<Listing>, List<Listing>, List<Category>)> _data = _load();

  Future<(List<Listing>, List<Listing>, List<Category>)> _load() async {
    final cats = await Api.instance.categories();
    final fresh = await Api.instance.search(direction: 'sale');
    final wants = await Api.instance.search(direction: 'buy');
    return (fresh.take(8).toList(), wants.take(3).toList(), cats);
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder(
      future: _data,
      builder: (context, snap) {
        final d = snap.data;
        return RefreshIndicator(
          onRefresh: () async => setState(() => _data = _load()),
          child: CustomScrollView(slivers: [
            const SliverToBoxAdapter(child: _Lead()),
            if (snap.hasError)
              SliverToBoxAdapter(child: ErrorView(error: snap.error!, onRetry: () => setState(() => _data = _load())))
            else if (d == null)
              const SliverToBoxAdapter(child: Padding(padding: EdgeInsets.all(40), child: Center(child: CircularProgressIndicator())))
            else ...[
              SliverToBoxAdapter(child: _Board(d.$1.take(5).toList())),
              _title(tr('Категории'), action: tr('Весь каталог'), onTap: () => Shell.openCatalog(context)),
              SliverToBoxAdapter(child: _CategoryList(d.$3.where((c) => c.parent == null).toList())),
              _title(tr('Три направления на одной площадке')),
              const SliverToBoxAdapter(child: _Ways()),
              _title(tr('Свежие объявления'), action: tr('Все объявления'), onTap: () => Shell.openCatalog(context, direction: 'sale')),
              ListingGrid(items: d.$1, padding: const EdgeInsets.fromLTRB(16, 0, 16, 8)),
              if (d.$2.isNotEmpty) ...[
                _title(tr('Покупатели ищут'), action: tr('Все запросы'), onTap: () => Shell.openCatalog(context, direction: 'buy')),
                SliverToBoxAdapter(child: _Wants(d.$2)),
              ],
              const SliverToBoxAdapter(child: _BotNote()),
              const SliverToBoxAdapter(child: SizedBox(height: 32)),
            ],
          ]),
        );
      },
    );
  }

  Widget _title(String text, {String? action, VoidCallback? onTap}) => SliverToBoxAdapter(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 32, 8, 10),
          child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
            Expanded(child: Text(text, style: heading(22))),
            if (action != null) TextButton(onPressed: onTap, child: Text(action)),
          ]),
        ),
      );
}

class _Lead extends StatefulWidget {
  const _Lead();

  @override
  State<_Lead> createState() => _LeadState();
}

class _LeadState extends State<_Lead> {
  final _search = TextEditingController();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = context.pal;
    final top = MediaQuery.paddingOf(context).top;
    return Padding(
      padding: EdgeInsets.fromLTRB(16, top + 12, 16, 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          const SaudaMark(size: 28),
          const SizedBox(width: 8),
          Text('Sauda', style: heading(20)),
        ]),
        const SizedBox(height: 28),
        Text(tr('Объявления без платных поднятий'), style: heading(34).copyWith(height: 1.08, letterSpacing: -.6)),
        const SizedBox(height: 12),
        Text(
          tr('Продавайте, покупайте и меняйтесь по всему Казахстану. Выше в выдаче то, что ближе к запросу, а не то, за что заплатили.'),
          style: TextStyle(color: p.muted, fontSize: 15, height: 1.45),
        ),
        const SizedBox(height: 20),
        TextField(
          controller: _search,
          textInputAction: TextInputAction.search,
          onSubmitted: (q) => Shell.openCatalog(context, q: q),
          decoration: InputDecoration(
            hintText: tr('iPhone 15 Pro, диван, шины R17…'),
            prefixIcon: Icon(LucideIcons.search, size: 20, color: p.muted),
          ),
        ),
        const SizedBox(height: 10),
        FilledButton(onPressed: () => Shell.openCatalog(context, q: _search.text), child: Text(tr('Найти'))),
        const SizedBox(height: 12),
        Wrap(spacing: 14, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text(tr('Часто ищут:'), style: TextStyle(color: p.muted, fontSize: 13)),
          for (final q in [tr('Смартфоны'), tr('Ноутбуки'), 'PS5', tr('Отдам даром')])
            InkWell(
              onTap: () => Shell.openCatalog(context, q: q),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Text(q, style: TextStyle(fontSize: 13, color: p.text, decoration: TextDecoration.underline, decorationColor: p.line2)),
              ),
            ),
        ]),
      ]),
    );
  }
}

/// "Posted just now": real listings as rows, like a market noticeboard.
class _Board extends StatelessWidget {
  const _Board(this.items);
  final List<Listing> items;

  @override
  Widget build(BuildContext context) {
    final p = context.pal;
    if (items.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 20, 16, 0),
      child: DecoratedBox(
        decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(12), border: Border.all(color: p.line)),
        child: Column(children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 4, 6),
            child: Row(children: [
              Expanded(child: Text(tr('Только что выложили'), style: heading(16))),
              TextButton(onPressed: () => Shell.openCatalog(context, direction: 'sale'), child: Text(tr('Все'))),
            ]),
          ),
          for (final x in items) ...[
            Divider(height: 1, color: p.line),
            InkWell(
              onTap: () => openListing(context, x),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                child: Row(children: [
                  Container(
                    width: 34, height: 34,
                    decoration: BoxDecoration(color: p.bg, borderRadius: BorderRadius.circular(8)),
                    child: Icon(categoryIcons[Api.instance.categoryBySlug(x.category)?.icon] ?? LucideIcons.package, size: 18, color: p.muted),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text(x.title, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14)),
                      Text('${x.city}, ${ago(x.createdAt)}', style: TextStyle(color: p.muted, fontSize: 12)),
                    ]),
                  ),
                  const SizedBox(width: 8),
                  Text(priceLabel(x), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14, fontFeatures: [FontFeature.tabularFigures()])),
                ]),
              ),
            ),
          ],
        ]),
      ),
    );
  }
}

class _CategoryList extends StatelessWidget {
  const _CategoryList(this.cats);
  final List<Category> cats;

  @override
  Widget build(BuildContext context) {
    final p = context.pal;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: LayoutBuilder(builder: (context, c) {
        final w = (c.maxWidth - 16) / 2;
        return Wrap(spacing: 16, children: [
          for (final cat in cats)
            SizedBox(
              width: w,
              child: InkWell(
                onTap: () => Shell.openCatalog(context, category: cat.slug),
                child: Container(
                  constraints: const BoxConstraints(minHeight: 48),
                  decoration: BoxDecoration(border: Border(bottom: BorderSide(color: p.line))),
                  child: Row(children: [
                    Icon(categoryIcons[cat.icon] ?? LucideIcons.package, size: 18, color: p.accent),
                    const SizedBox(width: 10),
                    Expanded(child: Text(cat.name, style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w500))),
                  ]),
                ),
              ),
            ),
        ]);
      }),
    );
  }
}

class _Ways extends StatelessWidget {
  const _Ways();

  @override
  Widget build(BuildContext context) {
    final p = context.pal;
    final ways = [
      (LucideIcons.tag, tr('Продажа'), tr('Обычные объявления продавцов: частных и бизнеса. История цены видна всем.'), tr('Смотреть'), 'sale'),
      (LucideIcons.shoppingBag, tr('Покупка'),
          tr('Покупатель публикует запрос с бюджетом, а продавцы откликаются сами. Запрос живёт 72 часа.'), tr('Запросы покупателей'), 'buy'),
      (LucideIcons.arrowLeftRight, tr('Обмен'), tr('Меняйтесь вещами с доплатой или без. Бот найдёт взаимовыгодные варианты.'),
          tr('Варианты обмена'), 'exchange'),
    ];
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Column(children: [
        for (final (icon, title, text, link, dir) in ways)
          InkWell(
            onTap: () => Shell.openCatalog(context, direction: dir),
            child: Container(
              width: double.infinity,
              padding: const EdgeInsets.only(top: 12, bottom: 18),
              decoration: BoxDecoration(border: Border(top: BorderSide(color: p.text, width: 2))),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Icon(icon, size: 18, color: p.accent),
                  const SizedBox(width: 8),
                  Text(title, style: heading(18)),
                ]),
                const SizedBox(height: 6),
                Text(text, style: TextStyle(color: p.muted, fontSize: 14, height: 1.45)),
                const SizedBox(height: 6),
                Text(link, style: TextStyle(color: p.accent, fontWeight: FontWeight.w600, decoration: TextDecoration.underline, decorationColor: p.accent)),
              ]),
            ),
          ),
      ]),
    );
  }
}

class _Wants extends StatelessWidget {
  const _Wants(this.items);
  final List<Listing> items;

  @override
  Widget build(BuildContext context) {
    final p = context.pal;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Column(children: [
        for (final x in items)
          InkWell(
            onTap: () => openListing(context, x),
            child: Container(
              padding: const EdgeInsets.symmetric(vertical: 12),
              decoration: BoxDecoration(border: Border(bottom: BorderSide(color: p.line))),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(x.title, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14)),
                    const SizedBox(height: 2),
                    Text(x.quantity > 1 ? '${x.city}, ${x.quantity} ${tr('шт.')}' : x.city, style: TextStyle(color: p.muted, fontSize: 12)),
                  ]),
                ),
                const SizedBox(width: 12),
                Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                  Text(priceLabel(x), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
                  const SizedBox(height: 2),
                  Text(tr('Предложить'), style: TextStyle(color: p.accent, fontSize: 12, fontWeight: FontWeight.w600)),
                ]),
              ]),
            ),
          ),
      ]),
    );
  }
}

class _BotNote extends StatelessWidget {
  const _BotNote();

  @override
  Widget build(BuildContext context) {
    final p = context.pal;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 32, 16, 0),
      child: Container(
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(color: p.accentTint, borderRadius: BorderRadius.circular(12)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(tr('Вы описываете, бот ищет. Днём и ночью.'), style: heading(20)),
          const SizedBox(height: 6),
          Text(tr('Он соберёт партию из нескольких продавцов и честно покажет тип совпадения.'),
              style: TextStyle(color: p.text, fontSize: 14, height: 1.45)),
          const SizedBox(height: 14),
          FilledButton.icon(
            style: FilledButton.styleFrom(minimumSize: const Size(0, 46)),
            onPressed: () => Shell.openBot(context, tr('Куплю 15 ноутбуков ThinkPad до 2,7 млн')),
            icon: const Icon(LucideIcons.bot, size: 18),
            label: Text(tr('Попробовать умный поиск')),
          ),
        ]),
      ),
    );
  }
}
