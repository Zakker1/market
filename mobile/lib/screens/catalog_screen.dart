import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../main.dart';
import '../theme.dart';
import '../widgets.dart';
import 'tasks_screen.dart';

class CatalogScreen extends StatefulWidget {
  const CatalogScreen({super.key});

  @override
  State<CatalogScreen> createState() => CatalogScreenState();
}

class CatalogScreenState extends State<CatalogScreen> {
  final _q = TextEditingController();
  String? _direction, _category;
  String _sort = 'new';
  var _f = SearchFilters();
  late Future<List<Listing>> _items = _load();

  Future<List<Listing>> _load() {
    return Api.instance.categories().then((_) => Api.instance.search(
        q: _q.text, direction: _direction, category: _category, sort: _sort, filters: _f));
  }

  void _reload() => setState(() { _items = _load(); });

  /// «Сохранить поиск»: the query becomes a search task; the bot reports new matches.
  Future<void> _saveSearch() async {
    final messenger = ScaffoldMessenger.of(context);
    if (Api.instance.account.value == null) {
      messenger.showSnackBar(SnackBar(content: Text(tr('Войдите, чтобы сохранить поиск'))));
      return;
    }
    try {
      final q = _q.text.trim();
      final p = q.isEmpty ? <String, dynamic>{'text': ''} : await Api.instance.botParse(q);
      if (_category != null) p['category'] = _category;
      if (_f.city != null) p['city'] = _f.city;
      final max = (_f.priceMax ?? '').replaceAll(' ', '');
      if (max.isNotEmpty) p['budget_max'] = max;
      final t = await Api.instance.createTask(p);
      if (mounted) Navigator.push(context, MaterialPageRoute(builder: (_) => TaskScreen(task: t)));
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  /// Called from other tabs (home search, category tiles).
  void apply({String? q, String? category, String? direction}) {
    _q.text = q ?? '';
    _category = category;
    _direction = direction;
    _f = SearchFilters();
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
    var spec = Api.instance.filterSpec(category: _category, city: _f.city);
    var gen = 0; // a reset rebuilds the text fields with empty values
    await showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      useSafeArea: true,
      backgroundColor: AppColors.card,
      builder: (context) => StatefulBuilder(builder: (context, setSheet) {
        void refreshSpec() => spec = Api.instance.filterSpec(category: _category, city: _f.city);
        return DraggableScrollableSheet(
          expand: false,
          initialChildSize: .92,
          minChildSize: .5,
          maxChildSize: .96,
          builder: (context, scroll) => Column(children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 8, 8),
              child: Row(children: [
                Expanded(child: Text(tr('Фильтры'), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w700))),
                if (_f.count > 0)
                  TextButton(
                    onPressed: () => setSheet(() {
                      _f = SearchFilters();
                      gen++;
                      refreshSpec();
                    }),
                    child: Text(tr('Сбросить')),
                  ),
              ]),
            ),
            Expanded(
              child: FutureBuilder<FilterSpec>(
                future: spec,
                builder: (context, snap) {
                  final sp = snap.data;
                  return ListView(key: ValueKey(gen), controller: scroll, padding: const EdgeInsets.fromLTRB(20, 8, 20, 20), children: [
                    DropdownButtonFormField<String?>(
                      initialValue: _category,
                      isExpanded: true,
                      decoration: InputDecoration(labelText: tr('Категория')),
                      items: [
                        DropdownMenuItem(value: null, child: Text(tr('Все категории'))),
                        for (final c in cats)
                          DropdownMenuItem(
                              value: c.slug,
                              child: Text('${c.parent != null ? '— ' : ''}${appLang.value == 'kk' ? c.nameKk : c.name}',
                                  overflow: TextOverflow.ellipsis)),
                      ],
                      onChanged: (v) => setSheet(() {
                        _category = v;
                        _f.clearAttributes();
                        refreshSpec();
                      }),
                    ),
                    const SizedBox(height: 12),
                    Row(children: [
                      Expanded(
                        child: DropdownButtonFormField<String?>(
                          initialValue: _f.city,
                          isExpanded: true,
                          decoration: InputDecoration(labelText: tr('Город')),
                          items: [
                            DropdownMenuItem(value: null, child: Text(tr('Весь Казахстан'))),
                            for (final c in cities) DropdownMenuItem(value: c, child: Text(tr(c))),
                          ],
                          onChanged: (v) => setSheet(() {
                            _f.city = v;
                            _f.district = null;
                            refreshSpec();
                          }),
                        ),
                      ),
                      if (sp != null && sp.districts.isNotEmpty) ...[
                        const SizedBox(width: 10),
                        Expanded(
                          child: DropdownButtonFormField<String?>(
                            key: ValueKey('district-${_f.city}'),
                            initialValue: _f.district,
                            isExpanded: true,
                            decoration: InputDecoration(labelText: tr('Район')),
                            items: [
                              DropdownMenuItem(value: null, child: Text(tr('Все районы'))),
                              for (final d in sp.districts) DropdownMenuItem(value: d.value, child: Text(d.label)),
                            ],
                            onChanged: (v) => setSheet(() => _f.district = v),
                          ),
                        ),
                      ],
                    ]),
                    _head(tr('Цена, ₸')),
                    _range(_f.priceMin, _f.priceMax, (lo, hi) {
                      _f.priceMin = lo;
                      _f.priceMax = hi;
                    }),
                    if (sp == null && snap.connectionState == ConnectionState.waiting)
                      const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator()))
                    else if (sp != null)
                      for (final a in sp.attributes.where((a) => a.filter)) ..._attr(a, setSheet),
                    if (sp != null && sp.stay) ...[
                      _head(tr('Посуточно: свободно')),
                      OutlinedButton.icon(
                        icon: const Icon(LucideIcons.calendarDays, size: 18),
                        label: Text(_f.checkIn == null || _f.checkOut == null
                            ? tr('Выбрать даты заезда и выезда')
                            : '${_day(_f.checkIn!)} – ${_day(_f.checkOut!)}'),
                        onPressed: () async {
                          final now = DateTime.now();
                          final r = await showDateRangePicker(
                            context: context,
                            firstDate: DateTime(now.year, now.month, now.day),
                            lastDate: now.add(const Duration(days: 365)),
                            initialDateRange: _f.checkIn != null && _f.checkOut != null
                                ? DateTimeRange(start: _f.checkIn!, end: _f.checkOut!)
                                : null,
                          );
                          if (r != null && r.end.isAfter(r.start)) {
                            setSheet(() {
                              _f.checkIn = r.start;
                              _f.checkOut = r.end;
                            });
                          }
                        },
                      ),
                      if (_f.checkIn != null)
                        TextButton(
                            onPressed: () => setSheet(() => _f.checkIn = _f.checkOut = null),
                            child: Text(tr('Любые даты'))),
                    ],
                    _head(tr('Состояние')),
                    _choices({null: tr('Любое'), 'new': tr('Новое'), 'used': tr('Б/у')}, _f.condition,
                        (v) => setSheet(() => _f.condition = v)),
                    _head(tr('Продавец')),
                    _choices({null: tr('Любой'), 'private': tr('Частное лицо'), 'business': tr('Магазин или компания')},
                        _f.sellerType, (v) => setSheet(() => _f.sellerType = v)),
                    _head(tr('Дата публикации')),
                    _choices({
                      null: tr('За всё время'),
                      for (final o in sp?.posted ?? const <FilterOption>[]) o.value: o.label,
                    }, _f.posted, (v) => setSheet(() => _f.posted = v)),
                    const SizedBox(height: 8),
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text(tr('Только с фото')),
                      value: _f.withPhoto,
                      onChanged: (v) => setSheet(() => _f.withPhoto = v),
                    ),
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text(tr('С доставкой в другой город')),
                      value: _f.delivery,
                      onChanged: (v) => setSheet(() => _f.delivery = v),
                    ),
                    _head(tr('Сортировка')),
                    _choices({
                      'new': tr('Сначала новые'),
                      'cheap': tr('Сначала дешёвые'),
                      'expensive': tr('Сначала дорогие'),
                      if (_q.text.trim().isNotEmpty) 'relevant': tr('По совпадению'),
                    }, _sort, (v) => setSheet(() => _sort = v ?? 'new')),
                  ]);
                },
              ),
            ),
            SafeArea(
              top: false,
              child: Padding(
                padding: EdgeInsets.fromLTRB(20, 8, 20, 12 + MediaQuery.viewInsetsOf(context).bottom),
                child: FilledButton(
                  style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
                  onPressed: () => Navigator.pop(context),
                  child: Text(tr('Показать')),
                ),
              ),
            ),
          ]),
        );
      }),
    );
    if (mounted) _reload();
  }

  Widget _head(String text) => Padding(
        padding: const EdgeInsets.only(top: 18, bottom: 8),
        child: Text(text, style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
      );

  /// One choice of several, as chips; null is «any».
  Widget _choices(Map<String?, String> options, String? selected, void Function(String?) onPick) => Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          for (final e in options.entries)
            ChoiceChip(
              label: Text(e.value),
              selected: selected == e.key,
              onSelected: (_) => onPick(e.key),
              labelStyle: TextStyle(fontWeight: FontWeight.w700, color: selected == e.key ? AppColors.onStrong : AppColors.text),
            ),
        ],
      );

  Widget _range(String? lo, String? hi, void Function(String, String) onChange, {String key = 'price'}) {
    var a = lo ?? '', b = hi ?? '';
    InputDecoration deco(String hint) => InputDecoration(hintText: hint, isDense: true);
    return Row(children: [
      Expanded(
        child: TextFormField(
          key: ValueKey('$key-min'),
          initialValue: a,
          keyboardType: TextInputType.number,
          decoration: deco(tr('от')),
          onChanged: (v) => onChange(a = v.trim(), b),
        ),
      ),
      const SizedBox(width: 10),
      Expanded(
        child: TextFormField(
          key: ValueKey('$key-max'),
          initialValue: b,
          keyboardType: TextInputType.number,
          decoration: deco(tr('до')),
          onChanged: (v) => onChange(a, b = v.trim()),
        ),
      ),
    ]);
  }

  String _day(DateTime d) => '${d.day.toString().padLeft(2, '0')}.${d.month.toString().padLeft(2, '0')}';

  /// A characteristic of the category: options as chips (any of), a from–to range, or free text.
  List<Widget> _attr(FilterAttr a, StateSetter setSheet) {
    if (a.type == 'range') {
      final r = _f.ranges[a.name] ?? ('', '');
      return [
        _head(a.label),
        _range(r.$1, r.$2, (lo, hi) => _f.ranges[a.name] = (lo, hi), key: '$_category-${a.name}'),
      ];
    }
    if (a.type == 'text' && a.dependsOn != null) {
      // «Модель» after «Марка»: the chosen makes' models as chips, typing any other model stays possible
      final makes = _f.attrs[a.dependsOn] ?? const <String>{};
      final models = {for (final m in makes) ...?a.suggest[m]}.toList();
      final picked = _f.attrs[a.name] ?? {};
      return [
        _head(a.label),
        if (models.isEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Text(tr('Сначала выберите марку или введите модель'),
                style: TextStyle(color: AppColors.muted, fontSize: 13)),
          )
        else
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final m in models)
              FilterChip(
                label: Text(m),
                selected: picked.contains(m),
                labelStyle: TextStyle(
                    fontWeight: FontWeight.w700, color: picked.contains(m) ? AppColors.onStrong : AppColors.text),
                onSelected: (on) => setSheet(() {
                  final set = _f.attrs.putIfAbsent(a.name, () => <String>{});
                  on ? set.add(m) : set.remove(m);
                }),
              ),
          ]),
        const SizedBox(height: 8),
        TextFormField(
          key: ValueKey('$_category-${a.name}'),
          initialValue: _f.texts[a.name] ?? '',
          decoration: InputDecoration(isDense: true, hintText: tr('Другая модель')),
          onChanged: (v) => _f.texts[a.name] = v,
        ),
      ];
    }
    if (a.type == 'text') {
      return [
        _head(a.label),
        TextFormField(
          key: ValueKey('$_category-${a.name}'),
          initialValue: _f.texts[a.name] ?? '',
          decoration: const InputDecoration(isDense: true),
          onChanged: (v) => _f.texts[a.name] = v,
        ),
      ];
    }
    final picked = _f.attrs[a.name] ?? {};
    return [
      _head(a.label),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final o in a.options)
          FilterChip(
            label: Text(o.label),
            selected: picked.contains(o.value),
            labelStyle: TextStyle(
                fontWeight: FontWeight.w700, color: picked.contains(o.value) ? AppColors.onStrong : AppColors.text),
            onSelected: (on) => setSheet(() {
              final set = _f.attrs.putIfAbsent(a.name, () => <String>{});
              on ? set.add(o.value) : set.remove(o.value);
            }),
          ),
      ]),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final cat = _category == null ? null : Api.instance.categoryBySlug(_category!);
    // One hand on a tall phone: the filters also sit at the bottom, under the thumb (the app bar icon stays)
    return Stack(children: [
      SafeArea(
      bottom: false,
      child: RefreshIndicator(
        onRefresh: () async => _reload(),
        child: CustomScrollView(slivers: [
          SliverAppBar(
            pinned: true,
            title: Text(cat == null ? tr('Каталог') : (appLang.value == 'kk' ? cat.nameKk : cat.name)),
            actions: [
              IconButton(
                onPressed: _openFilters,
                tooltip: tr('Фильтры'),
                icon: Badge(
                  isLabelVisible: _f.count > 0,
                  label: Text('${_f.count}'),
                  child: const Icon(LucideIcons.slidersHorizontal),
                ),
              ),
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
                      hintText: tr('Поиск по объявлениям'),
                      prefixIcon: const Icon(LucideIcons.search),
                      suffixIcon: _q.text.isEmpty
                          ? null
                          : IconButton(tooltip: tr('Очистить'), icon: const Icon(LucideIcons.x), onPressed: () { _q.clear(); _reload(); }),
                    ),
                  ),
                ),
                SizedBox(
                  height: 44,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    children: [
                      for (final (value, label) in [(null, tr('Все')), ('sale', tr('Продажа')), ('buy', tr('Покупка')), ('exchange', tr('Обмен'))])
                        Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: ChoiceChip(
                            label: Text(label),
                            selected: _direction == value,
                            onSelected: (_) { _direction = value; _reload(); },
                            labelStyle: TextStyle(fontWeight: FontWeight.w700, color: _direction == value ? AppColors.onStrong : AppColors.text),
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
                    icon: LucideIcons.searchX,
                    title: tr('Ничего не нашлось'),
                    text: tr('Измените фильтры или поручите поиск боту: он сообщит, когда появится подходящее объявление.'),
                    action: FilledButton.icon(
                      style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
                      onPressed: () => Shell.openBot(context, _q.text.isEmpty ? null : _q.text),
                      icon: const Icon(LucideIcons.bot),
                      label: Text(tr('Поручить боту')),
                    ),
                  ),
                );
              }
              return ValueListenableBuilder<bool>(
                valueListenable: Api.instance.listView,
                builder: (context, list, _) => SliverMainAxisGroup(slivers: [
                  SliverToBoxAdapter(
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(16, 6, 8, 0),
                      child: Row(children: [
                        Expanded(child: Text('${tr('Найдено:')} ${items.length}', style: TextStyle(color: AppColors.muted))),
                        if (_q.text.trim().isNotEmpty || _category != null)
                          TextButton.icon(
                            onPressed: _saveSearch,
                            icon: const Icon(LucideIcons.bell, size: 18),
                            label: Text(tr('Сохранить поиск')),
                          ),
                        IconButton(
                          tooltip: list ? tr('Плиткой') : tr('Списком'),
                          onPressed: () => Api.instance.setListView(!list),
                          icon: Icon(list ? LucideIcons.layoutGrid : LucideIcons.list),
                        ),
                      ]),
                    ),
                  ),
                  ListingGrid(items: items, list: list, padding: const EdgeInsets.fromLTRB(16, 6, 16, 104)),
                ]),
              );
            },
          ),
        ]),
      ),
    ),
      Positioned(
        left: 0,
        right: 0,
        bottom: 40,
        child: Center(
          child: FilledButton.icon(
            onPressed: _openFilters,
            style: FilledButton.styleFrom(minimumSize: const Size(0, 48), shape: const StadiumBorder(), elevation: 4),
            icon: const Icon(LucideIcons.slidersHorizontal, size: 18),
            label: Text(_f.count > 0 ? '${tr('Фильтры')} · ${_f.count}' : tr('Фильтры')),
          ),
        ),
      ),
    ]);
  }
}
