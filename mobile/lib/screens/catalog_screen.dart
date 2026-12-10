import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart';
import '../theme.dart';
import '../widgets.dart';

class CatalogScreen extends StatefulWidget {
  const CatalogScreen({super.key});

  @override
  State<CatalogScreen> createState() => CatalogScreenState();
}

class CatalogScreenState extends State<CatalogScreen> {
  final _q = TextEditingController();
  String? _direction, _category, _city;
  String _sort = 'new';
  late Future<List<Listing>> _items = _load();

  Future<List<Listing>> _load() {
    return Api.instance.categories().then((_) => Api.instance.search(
        q: _q.text, direction: _direction, category: _category, city: _city, sort: _sort));
  }

  void _reload() => setState(() => _items = _load());

  /// Called from other tabs (home search, category tiles).
  void apply({String? q, String? category, String? direction}) {
    _q.text = q ?? '';
    _category = category;
    _direction = direction;
    _city = null;
    _reload();
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _openFilters() async {
    final cats = await Api.instance.categories();
    final cities = await Api.instance.cities();
    if (!mounted) return;
    await showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      backgroundColor: Colors.white,
      builder: (context) => StatefulBuilder(builder: (context, setSheet) {
        return Padding(
          padding: EdgeInsets.fromLTRB(20, 0, 20, 20 + MediaQuery.viewInsetsOf(context).bottom),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Фильтры', style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
            const SizedBox(height: 16),
            DropdownButtonFormField<String?>(
              initialValue: _category,
              decoration: const InputDecoration(labelText: 'Категория'),
              items: [
                const DropdownMenuItem(value: null, child: Text('Все категории')),
                for (final c in cats)
                  DropdownMenuItem(value: c.slug, child: Text('${c.parent != null ? '— ' : ''}${c.name}')),
              ],
              onChanged: (v) => setSheet(() => _category = v),
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String?>(
              initialValue: _city,
              decoration: const InputDecoration(labelText: 'Город'),
              items: [
                const DropdownMenuItem(value: null, child: Text('Весь Казахстан')),
                for (final c in cities) DropdownMenuItem(value: c, child: Text(c)),
              ],
              onChanged: (v) => setSheet(() => _city = v),
            ),
            const SizedBox(height: 12),
            SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: 'new', label: Text('Новые')),
                ButtonSegment(value: 'cheap', label: Text('Дешевле')),
                ButtonSegment(value: 'expensive', label: Text('Дороже')),
              ],
              selected: {_sort},
              onSelectionChanged: (s) => setSheet(() => _sort = s.first),
            ),
            const SizedBox(height: 20),
            FilledButton(
              onPressed: () {
                Navigator.pop(context);
                _reload();
              },
              child: const Text('Показать'),
            ),
            TextButton(
              onPressed: () {
                Navigator.pop(context);
                apply();
              },
              child: const Text('Сбросить'),
            ),
          ]),
        );
      }),
    );
  }

  @override
  Widget build(BuildContext context) {
    final cat = _category == null ? null : Api.instance.categoryBySlug(_category!);
    return SafeArea(
      bottom: false,
      child: RefreshIndicator(
        onRefresh: () async => _reload(),
        child: CustomScrollView(slivers: [
          SliverAppBar(
            pinned: true,
            title: Text(cat?.name ?? 'Каталог'),
            actions: [
              IconButton(onPressed: _openFilters, icon: const Icon(Icons.tune_rounded), tooltip: 'Фильтры'),
            ],
            bottom: PreferredSize(
              preferredSize: const Size.fromHeight(116),
              child: Column(children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
                  child: TextField(
                    controller: _q,
                    textInputAction: TextInputAction.search,
                    onSubmitted: (_) => _reload(),
                    decoration: InputDecoration(
                      hintText: 'Поиск по объявлениям',
                      prefixIcon: const Icon(Icons.search),
                      suffixIcon: _q.text.isEmpty
                          ? null
                          : IconButton(icon: const Icon(Icons.close), onPressed: () { _q.clear(); _reload(); }),
                    ),
                  ),
                ),
                SizedBox(
                  height: 44,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    children: [
                      for (final (value, label) in [(null, 'Все'), ('sale', 'Продажа'), ('buy', 'Покупка'), ('exchange', 'Обмен')])
                        Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: ChoiceChip(
                            label: Text(label),
                            selected: _direction == value,
                            onSelected: (_) { _direction = value; _reload(); },
                            labelStyle: TextStyle(fontWeight: FontWeight.w700, color: _direction == value ? Colors.white : AppColors.text),
                          ),
                        ),
                    ],
                  ),
                ),
              ]),
            ),
          ),
          FutureBuilder(
            future: _items,
            builder: (context, snap) {
              if (snap.hasError) {
                return SliverToBoxAdapter(child: ErrorView(error: snap.error!, onRetry: _reload));
              }
              if (!snap.hasData) {
                return const SliverToBoxAdapter(child: Padding(padding: EdgeInsets.all(40), child: Center(child: CircularProgressIndicator())));
              }
              final items = snap.data!;
              if (items.isEmpty) {
                return SliverToBoxAdapter(
                  child: EmptyView(
                    icon: Icons.search_off_rounded,
                    title: 'Ничего не нашлось',
                    text: 'Измените фильтры или поручите поиск боту: он сообщит, когда появится подходящее объявление.',
                    action: FilledButton.icon(
                      style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
                      onPressed: () => Shell.openBot(context, _q.text.isEmpty ? null : _q.text),
                      icon: const Icon(Icons.smart_toy_outlined),
                      label: const Text('Поручить боту'),
                    ),
                  ),
                );
              }
              return SliverMainAxisGroup(slivers: [
                SliverToBoxAdapter(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                    child: Text('Найдено: ${items.length}', style: const TextStyle(color: AppColors.muted)),
                  ),
                ),
                ListingGrid(items: items, padding: const EdgeInsets.fromLTRB(16, 10, 16, 32)),
              ]);
            },
          ),
        ]),
      ),
    );
  }
}
