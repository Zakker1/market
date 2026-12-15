import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chat_screen.dart';
import 'compare_screen.dart';
import 'favorites_screen.dart';
import 'seller_screen.dart';

class ListingScreen extends StatelessWidget {
  const ListingScreen({super.key, required this.listing});
  final Listing listing;

  @override
  Widget build(BuildContext context) {
    final x = listing;
    final cat = Api.instance.categoryBySlug(x.category);
    final statusText = (statusLabels[x.status] ?? x.status) +
        (x.status == 'reserved' && x.reservedUntil != null ? ' ${trf('до {date}', {'date': shortDate(x.reservedUntil!)})}' : '');
    return Scaffold(
      body: CustomScrollView(slivers: [
        SliverAppBar(
          expandedHeight: 300,
          pinned: true,
          backgroundColor: AppColors.card,
          leading: Padding(
            padding: const EdgeInsets.all(6),
            child: IconButton.filled(
              style: IconButton.styleFrom(backgroundColor: AppColors.card, foregroundColor: AppColors.text),
              onPressed: () => Navigator.pop(context),
              icon: const Icon(LucideIcons.arrowLeft),
            ),
          ),
          actions: [
            if (Api.instance.account.value != null &&
                Api.instance.account.value!.id != x.ownerId &&
                (x.status == 'active' || x.status == 'reserved'))
              Padding(
                padding: const EdgeInsets.all(6),
                child: IconButton.filled(
                  tooltip: tr('Пожаловаться'),
                  style: IconButton.styleFrom(backgroundColor: AppColors.card, foregroundColor: AppColors.text),
                  onPressed: () => showReportSheet(context, x),
                  icon: const Icon(LucideIcons.flag),
                ),
              ),
          ],
          flexibleSpace: FlexibleSpaceBar(
            background: Stack(fit: StackFit.expand, children: [
              Hero(tag: 'thumb-${x.id}', child: ListingThumb(listing: x, iconSize: 96, full: true)),
              Positioned(left: 16, bottom: 16, child: DirectionBadge(x.direction)),
            ]),
          ),
        ),
        SliverPadding(
          padding: const EdgeInsets.all(16),
          sliver: SliverList.list(children: [
            _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(x.direction == 'buy' ? trf('Бюджет до {price}', {'price': money(x.price)}) : priceLabel(x),
                  style: heading(28)),
              const SizedBox(height: 6),
              Text(x.title, style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              Wrap(spacing: 12, runSpacing: 4, children: [
                _meta(LucideIcons.mapPin, x.city),
                _meta(LucideIcons.clock, ago(x.createdAt)),
                _meta(LucideIcons.tag, x.id),
              ]),
              const SizedBox(height: 12),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
                decoration: BoxDecoration(color: AppColors.greenTint, borderRadius: BorderRadius.circular(6)),
                child: Text(statusText, style: TextStyle(color: AppColors.green, fontWeight: FontWeight.w700, fontSize: 13)),
              ),
            ])),
            InkWell(
              borderRadius: BorderRadius.circular(12),
              onTap: x.ownerId == null
                  ? null
                  : () => Navigator.push(
                      context, MaterialPageRoute(builder: (_) => SellerScreen(accountId: x.ownerId!))),
              child: _card(Row(children: [
              CircleAvatar(
                radius: 24,
                backgroundColor: AppColors.accentTint,
                child: Text(x.sellerName.isEmpty ? '?' : x.sellerName[0],
                    style: TextStyle(color: AppColors.accent, fontWeight: FontWeight.w700, fontSize: 20)),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(x.sellerName, style: const TextStyle(fontWeight: FontWeight.w700)),
                  Text(x.sellerType == 'business' ? tr('Бизнес-продавец') : tr('Частное лицо'),
                      style: TextStyle(color: AppColors.muted, fontSize: 13)),
                ]),
              ),
              Icon(LucideIcons.chevronRight, color: AppColors.muted),
            ])),
            ),
            _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tr('Характеристики'), style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              _spec(tr('Категория'), cat?.name ?? x.category),
              _spec(tr('Состояние'), x.condition == 'new' ? tr('Новое') : tr('Б/у')),
              _spec(tr('Количество'), '${x.quantity} ${tr('шт.')}'),
              for (final e in x.attributes.entries) _spec(e.key, e.value),
              if (x.exchangeFor != null) _spec(tr('Хочу взамен'), x.exchangeFor!),
            ])),
            _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tr('Описание'), style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              Text(x.description, style: const TextStyle(height: 1.45)),
            ])),
            if (x.direction == 'sale' && x.priceHistory.isNotEmpty)
              _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(tr('История цены'), style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                const SizedBox(height: 8),
                for (final p in x.priceHistory.reversed)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 6),
                    child: Row(children: [
                      Text('${p.changedAt.day.toString().padLeft(2, '0')}.${p.changedAt.month.toString().padLeft(2, '0')}.${p.changedAt.year}',
                          style: TextStyle(color: AppColors.muted)),
                      const Spacer(),
                      Text(money(p.price), style: const TextStyle(fontWeight: FontWeight.w700)),
                    ]),
                  ),
              ])),
            const SizedBox(height: 90),
          ]),
        ),
      ]),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          // Two rows: on a narrow phone one row squeezed the main button until its label wrapped letter by letter.
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Row(children: [
              FavoriteButtons(listing: x),
              const SizedBox(width: 8),
              Expanded(child: CompareButton(listing: x)),
            ]),
            const SizedBox(height: 8),
            FilledButton.icon(
              onPressed: x.ownerId != null && x.ownerId == Api.instance.account.value?.id
                  ? null
                  : () => openChatAbout(context, x),
              icon: const Icon(LucideIcons.messageCircle, size: 18),
              label: Text(x.direction == 'buy' ? tr('Написать покупателю') : tr('Написать продавцу')),
            ),
          ]),
        ),
      ),
    );
  }

  Widget _card(Widget child) => Container(
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(color: AppColors.card, borderRadius: BorderRadius.circular(12), border: Border.all(color: AppColors.line)),
        child: child,
      );

  Widget _meta(IconData icon, String text) => Row(mainAxisSize: MainAxisSize.min, children: [
        Icon(icon, size: 15, color: AppColors.muted),
        const SizedBox(width: 3),
        Text(text, style: TextStyle(color: AppColors.muted, fontSize: 13)),
      ]);

  Widget _spec(String k, String v) => Container(
        padding: const EdgeInsets.symmetric(vertical: 9),
        decoration: BoxDecoration(border: Border(bottom: BorderSide(color: AppColors.line))),
        child: Row(children: [
          Text(k, style: TextStyle(color: AppColors.muted)),
          const SizedBox(width: 16),
          Expanded(child: Text(v, textAlign: TextAlign.right, style: const TextStyle(fontWeight: FontWeight.w700))),
        ]),
      );
}


/// Report a listing to moderators: pick a reason, add an optional comment.
Future<void> showReportSheet(BuildContext context, Listing x) async {
  final reasons = await Api.instance.reportReasons();
  if (!context.mounted) return;
  var reason = reasons.keys.first;
  final text = TextEditingController();
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (sheet) => StatefulBuilder(
      builder: (sheet, setSheet) => Padding(
        padding: EdgeInsets.fromLTRB(20, 0, 20, 20 + MediaQuery.of(sheet).viewInsets.bottom),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(tr('Пожаловаться'), style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
          const SizedBox(height: 8),
          RadioGroup<String>(
            groupValue: reason,
            onChanged: (v) => setSheet(() => reason = v ?? reason),
            child: Column(children: [
              for (final e in reasons.entries)
                RadioListTile<String>(value: e.key, title: Text(e.value), contentPadding: EdgeInsets.zero),
            ]),
          ),
          TextField(controller: text, maxLength: 1000, decoration: InputDecoration(labelText: tr('Подробности (необязательно)'))),
          FilledButton(
            onPressed: () async {
              final messenger = ScaffoldMessenger.of(context);
              Navigator.pop(sheet);
              try {
                await Api.instance.report(x.id, reason, text.text.trim());
                messenger.showSnackBar(SnackBar(content: Text(tr('Спасибо, жалоба отправлена модератору'))));
              } on ApiException catch (e) {
                messenger.showSnackBar(SnackBar(content: Text(e.message)));
              }
            },
            child: Text(tr('Отправить жалобу')),
          ),
        ]),
      ),
    ),
  );
  text.dispose();
}
