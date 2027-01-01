import 'dart:math';

import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import 'post_screen.dart';

/// "My listings": every status in tabs, with the actions the backend allows
/// (reserve for 72 h with one extension, sold, archive, restore, publish a draft, copy).
class MyListingsScreen extends StatefulWidget {
  const MyListingsScreen({super.key});

  @override
  State<MyListingsScreen> createState() => _MyListingsScreenState();
}

class _MyListingsScreenState extends State<MyListingsScreen> {
  static const _tabs = ['active', 'reserved', 'sold', 'pending', 'rejected', 'draft', 'archived'];
  late Future<List<Listing>> _future = Api.instance.myListings();
  String _tab = 'active';

  void _reload() => setState(() { _future = Api.instance.myListings(); });

  Future<void> _run(Future<Listing> Function() action, String done) async {
    try {
      final result = await action();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(done)));
      if (result.status != _tab) setState(() => _tab = result.status);
      _reload();
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  /// Archiving a live sale listing without a sale costs a fee (ТЗ 12); «Продано» is free, so it is offered first.
  Future<Listing> _archive(Listing x) async {
    final api = Api.instance;
    try {
      return await api.setStatus(x.id, 'archived');
    } on ApiException catch (e) {
      if (e.status != 402 || !mounted) rethrow;
      final (plan, price) = await api.closing(x.id);
      if (plan == null) return api.setStatus(x.id, 'archived');
      if (!mounted) rethrow;
      final choice = await showDialog<String>(
        context: context,
        builder: (d) => AlertDialog(
          title: Text(trf('Закрыть за {price} ₸?', {'price': '$price'})),
          content: Text(tr('Если товар продан, отметьте «Продано»: это бесплатно, и потом объявление уходит в архив без оплаты.')),
          actions: [
            TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('Отмена'))),
            TextButton(onPressed: () => Navigator.pop(d, 'sold'), child: Text(tr('Продано'))),
            FilledButton(onPressed: () => Navigator.pop(d, 'pay'), child: Text(tr('Оплатить'))),
          ],
        ),
      );
      if (choice == 'sold') return api.setStatus(x.id, 'sold');
      if (choice != 'pay' || !mounted) throw ApiException(0, tr('Объявление не закрыто'));
      final key = '${DateTime.now().microsecondsSinceEpoch}${Random.secure().nextInt(1 << 30)}';
      final p = await api.createPayment(plan, key, listingId: x.id);
      if (!mounted) throw ApiException(0, tr('Объявление не закрыто'));
      // Test checkout until a real provider is connected (Kaspi Pay, cards).
      final ok = await showDialog<bool>(
        context: context,
        builder: (d) => AlertDialog(
          title: Text('${p.name}: ${money(p.amount)}'),
          content: Text(tr('Тестовая касса, деньги не списываются.')),
          actions: [
            TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('Отказ банка'))),
            FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('Оплатить'))),
          ],
        ),
      );
      if (ok == null) throw ApiException(0, tr('Объявление не закрыто'));
      final done = await api.testPaymentAnswer(p.id, ok);
      if (done.status != 'paid') throw ApiException(0, tr('Оплата не прошла'));
      return api.listing(x.id);
    }
  }

  List<(String, String, Future<Listing> Function())> _actions(Listing x) {
    final api = Api.instance;
    return [
      if (x.status == 'active' && x.staleStage > 0) (tr('Да, актуально'), tr('Объявление подтверждено'), () => api.confirmRelevant(x.id)),
      if (x.status == 'draft') (tr('Опубликовать'), tr('Опубликовано'), () => api.setStatus(x.id, 'active')),
      if (x.status == 'active' && x.direction == 'sale')
        (tr('Зарезервировать на 72 ч'), tr('Зарезервировано'), () => api.setStatus(x.id, 'reserved')),
      if (x.status == 'reserved' && !x.reserveExtended)
        (tr('Продлить резерв на 72 ч'), tr('Резерв продлён'), () => api.extendReserve(x.id)),
      if (x.status == 'reserved') (tr('Снять резерв'), tr('Резерв снят'), () => api.setStatus(x.id, 'active')),
      if (x.status == 'active' || x.status == 'reserved') (tr('Продано'), tr('Отмечено как продано'), () => api.setStatus(x.id, 'sold')),
      if (x.status == 'sold') (tr('Вернуть в продажу'), tr('Снова активно'), () => api.setStatus(x.id, 'active')),
      if (x.status == 'archived') (tr('Восстановить'), tr('Восстановлено'), () => api.setStatus(x.id, 'active')),
      if (x.status != 'archived') (tr('В архив'), tr('Перенесено в архив'), () => _archive(x)),
      (tr('Копировать в черновик'), tr('Копия сохранена в черновиках'), () => api.copyListing(x.id)),
    ];
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Мои объявления'))),
      body: FutureBuilder<List<Listing>>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return ErrorView(error: snap.error!, onRetry: _reload);
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final all = snap.data!;
          final shown = all.where((x) => x.status == _tab).toList();
          return Column(children: [
            SizedBox(
              height: 56,
              child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8), children: [
                for (final t in _tabs)
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: ChoiceChip(
                      label: Text('${statusLabels[t]} ${all.where((x) => x.status == t).length}'),
                      selected: _tab == t,
                      onSelected: (_) => setState(() => _tab = t),
                    ),
                  ),
              ]),
            ),
            Expanded(
              child: shown.isEmpty
                  ? EmptyView(icon: LucideIcons.package, title: tr('Здесь пусто'), text: trf('Объявлений со статусом «{status}» нет.', {'status': statusLabels[_tab]}))
                  : RefreshIndicator(
                      onRefresh: () async => _reload(),
                      child: ListView.separated(
                        padding: const EdgeInsets.all(12),
                        itemCount: shown.length,
                        separatorBuilder: (_, _) => const SizedBox(height: 10),
                        itemBuilder: (context, i) => _tile(shown[i]),
                      ),
                    ),
            ),
          ]);
        },
      ),
    );
  }

  Widget _tile(Listing x) {
    final note = switch (x.status) {
      'reserved' when x.reservedUntil != null => '${trf('Резерв до {date}', {'date': shortDate(x.reservedUntil!)})}${x.reserveExtended ? tr(' (продлён)') : ''}',
      'active' when x.expiresAt != null => trf('Запрос активен до {date}', {'date': shortDate(x.expiresAt!)}),
      _ => ago(x.createdAt),
    };
    return Material(
      color: AppColors.card,
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => openListing(context, x),
        child: Padding(
          padding: const EdgeInsets.all(10),
          child: Row(children: [
            SizedBox(width: 84, height: 64, child: ListingThumb(listing: x, radius: 12, iconSize: 26)),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(x.title, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700)),
                Text(priceLabel(x), style: const TextStyle(fontWeight: FontWeight.w700)),
                Text(note, style: TextStyle(color: AppColors.muted, fontSize: 12)),
              ]),
            ),
            PopupMenuButton<int>(
              tooltip: tr('Действия'),
              itemBuilder: (_) => [
                if (x.status != 'archived') PopupMenuItem(value: -1, child: Text(tr('Редактировать'))),
                for (final (i, a) in _actions(x).indexed) PopupMenuItem(value: i, child: Text(a.$1)),
              ],
              onSelected: (i) async {
                if (i < 0) {
                  final saved = await Navigator.push<Listing>(context, MaterialPageRoute(builder: (_) => PostScreen(editing: x)));
                  if (saved == null || !mounted) return;
                  setState(() => _tab = saved.status);
                  return _reload();
                }
                final a = _actions(x)[i];
                _run(a.$3, a.$2);
              },
            ),
          ]),
        ),
      ),
    );
  }
}
