import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';
import 'package:video_player/video_player.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chat_screen.dart';
import 'compare_screen.dart';
import 'realty_widgets.dart';
import 'favorites_screen.dart';
import 'orders_screen.dart';
import 'post_screen.dart';
import 'seller_screen.dart';

class ListingScreen extends StatefulWidget {
  const ListingScreen({super.key, required this.listing});
  final Listing listing;

  @override
  State<ListingScreen> createState() => _ListingScreenState();
}

class _ListingScreenState extends State<ListingScreen> {
  @override
  void initState() {
    super.initState();
    // «Для вас» learns only from what the person opens: the server history when signed in, the phone otherwise
    Api.instance.opened(widget.listing.id);
  }

  @override
  Widget build(BuildContext context) => _ListingView(listing: widget.listing);
}

class _ListingView extends StatelessWidget {
  const _ListingView({required this.listing});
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
              tooltip: tr('Назад'),
              style: IconButton.styleFrom(backgroundColor: AppColors.card, foregroundColor: AppColors.text),
              onPressed: () => Navigator.pop(context),
              icon: const Icon(LucideIcons.arrowLeft),
            ),
          ),
          actions: [
            if (x.ownerId != null && x.ownerId == Api.instance.account.value?.id && x.status != 'archived')
              Padding(
                padding: const EdgeInsets.all(6),
                child: IconButton.filled(
                  tooltip: tr('Редактировать'),
                  style: IconButton.styleFrom(backgroundColor: AppColors.card, foregroundColor: AppColors.text),
                  onPressed: () async {
                    final saved = await Navigator.push<Listing>(
                        context, MaterialPageRoute(builder: (_) => PostScreen(editing: x)));
                    if (saved != null && context.mounted) {
                      Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => ListingScreen(listing: saved)));
                    }
                  },
                  icon: const Icon(LucideIcons.pencil),
                ),
              ),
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
            if (x.videoUrl != null) _card(_VideoBox(url: x.videoUrl!, poster: x.photos.firstOrNull?.url)),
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
                  if (x.ownerId != null) _ReplyTime(ownerId: x.ownerId!),
                ]),
              ),
              Icon(LucideIcons.chevronRight, color: AppColors.muted),
            ])),
            ),
            if (x.direction != 'buy' && x.ownerId != Api.instance.account.value?.id &&
                (x.status == 'active' || x.status == 'reserved'))
              _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(tr('Быстрый вопрос'), style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final q in [
                    'Здравствуйте! Ещё актуально?', 'Можно посмотреть сегодня?', 'Какой минимальный торг?',
                    if (x.delivery) 'Отправите в другой город?',
                  ])
                    ActionChip(label: Text(tr(q)), onPressed: () => openChatAbout(context, x, text: tr(q))),
                ]),
                const SizedBox(height: 14),
                Text(tr('Как купить безопасно'), style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                const SizedBox(height: 6),
                for (final t in [
                  'Точный адрес не показывается: продавец сообщит его в чате, когда договоритесь о встрече.',
                  'Не вносите предоплату и не переводите деньги до встречи.',
                  'Встречайтесь в людном месте и проверяйте товар до оплаты.',
                ])
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text('• ${tr(t)}', style: TextStyle(color: AppColors.muted, fontSize: 13, height: 1.35)),
                  ),
              ])),
            _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tr('Характеристики'), style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              _spec(tr('Категория'), cat?.name ?? x.category),
              _spec(tr('Состояние'), x.condition == 'new' ? tr('Новое') : tr('Б/у')),
              _spec(tr('Количество'), '${x.quantity} ${tr('шт.')}'),
              for (final e in x.attributes.entries) _spec(e.key, e.value),
              if (x.exchangeFor != null) _spec(tr('Хочу взамен'), x.exchangeFor!),
            ])),
            if (hasMortgage(x)) _card(MortgageCard(listing: x)),
            if (isDailyRental(x)) _card(StayCard(listing: x)),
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
            if (canPayInApp(x) && x.ownerId == Api.instance.account.value?.id) ...[
              Row(children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => SellerQrScreen(listing: x))),
                    icon: const Icon(LucideIcons.qrCode, size: 18),
                    label: Text(tr('QR для оплаты')),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () => showInvoiceSheet(context, x),
                    icon: const Icon(LucideIcons.smartphone, size: 18),
                    label: Text(tr('Счёт по SMS')),
                  ),
                ),
              ]),
              const SizedBox(height: 8),
            ],
            if (canPayInApp(x) && x.ownerId != Api.instance.account.value?.id) ...[
              FilledButton.icon(
                onPressed: () => buyNow(context, x),
                icon: const Icon(LucideIcons.shoppingBag, size: 18),
                label: Text('${tr('Купить')} · ${money(x.price)}'),
              ),
              if (noReturn(x))
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text(tr('Животных не возвращают. Деньги вернём, только если животное вам не передали.'),
                      style: Theme.of(context).textTheme.bodySmall),
                ),
              const SizedBox(height: 8),
            ],
            if (!canPayInApp(x) && x.direction == 'sale' && x.price > 0 && x.ownerId != Api.instance.account.value?.id &&
                (x.status == 'active' || x.status == 'reserved')) ...[
              OutlinedButton.icon(
                onPressed: () => showOfferSheet(context, x),
                icon: const Icon(LucideIcons.tag, size: 18),
                label: Text(tr('Предложить цену')),
              ),
              const SizedBox(height: 8),
            ],
            if (canPayInApp(x) && x.ownerId != Api.instance.account.value?.id)
              // With «Купить» on top, the offer and the chat share one row: fewer rows, the main button stays first.
              Row(children: [
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () => showOfferSheet(context, x),
                    icon: const Icon(LucideIcons.tag, size: 18),
                    label: Text(tr('Торг'), maxLines: 1),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () => openChatAbout(context, x),
                    icon: const Icon(LucideIcons.messageCircle, size: 18),
                    label: Text(tr('Написать'), maxLines: 1),
                  ),
                ),
              ])
            else if (!canPayInApp(x))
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


/// «Обычно отвечает в течение часа»: shown once the seller has answered at least three dialogs.
class _ReplyTime extends StatelessWidget {
  const _ReplyTime({required this.ownerId});
  final String ownerId;

  @override
  Widget build(BuildContext context) => FutureBuilder(
        future: Api.instance.seller(ownerId),
        builder: (context, snap) {
          final t = snap.data?.replyTime, seen = snap.data?.seen;
          final verified = snap.data?.verifiedSeller ?? false;
          if (t == null && seen == null && !verified) return const SizedBox.shrink();
          return Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (verified)
                Row(children: [
                  Icon(LucideIcons.shieldCheck, size: 13, color: AppColors.green),
                  const SizedBox(width: 4),
                  Flexible(child: Text(tr('Проверенный продавец'),
                      style: TextStyle(color: AppColors.green, fontSize: 13, fontWeight: FontWeight.w600))),
                ]),
              if (t != null)
                Row(children: [
                  Icon(LucideIcons.clock, size: 13, color: AppColors.green),
                  const SizedBox(width: 4),
                  Flexible(child: Text(tr(t), style: TextStyle(color: AppColors.green, fontSize: 13))),
                ]),
              if (seen != null) Text(tr(seen), style: TextStyle(color: AppColors.muted, fontSize: 12)),
            ]),
          );
        },
      );
}

/// «Предложить цену»: the buyer's price goes to the seller as a chat message.
Future<void> showOfferSheet(BuildContext context, Listing x) async {
  if (Api.instance.account.value == null) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('Войдите, чтобы написать'))));
    return;
  }
  final price = TextEditingController();
  final note = TextEditingController();
  final base = x.price.toDouble();
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (sheet) => Padding(
      padding: EdgeInsets.fromLTRB(20, 0, 20, 20 + MediaQuery.of(sheet).viewInsets.bottom),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(tr('Предложить цену'), style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
        const SizedBox(height: 4),
        Text(trf('В объявлении {price}', {'price': money(x.price)}), style: TextStyle(color: AppColors.muted)),
        const SizedBox(height: 12),
        TextField(
          controller: price,
          autofocus: true,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(labelText: tr('Ваша цена, ₸')),
        ),
        const SizedBox(height: 8),
        Wrap(spacing: 8, children: [
          for (final k in const [5, 10, 15])
            ActionChip(
              label: Text('−$k%'),
              onPressed: () => price.text = ((base * (100 - k) / 100 / 100).round() * 100).toString(),
            ),
        ]),
        const SizedBox(height: 8),
        TextField(controller: note, maxLength: 500, decoration: InputDecoration(labelText: tr('Комментарий (необязательно)'))),
        FilledButton(
          onPressed: () async {
            final value = int.tryParse(price.text.replaceAll(RegExp(r'\D'), ''));
            final messenger = ScaffoldMessenger.of(context);
            if (value == null) {
              messenger.showSnackBar(SnackBar(content: Text(tr('Укажите цену'))));
              return;
            }
            try {
              final conv = await Api.instance.makeOffer(x.id, value, note.text.trim());
              if (sheet.mounted) Navigator.pop(sheet);
              if (context.mounted) {
                await Navigator.push(context, MaterialPageRoute(builder: (_) => ChatScreen(id: conv.id)));
              }
            } on ApiException catch (e) {
              messenger.showSnackBar(SnackBar(content: Text(e.message)));
            }
          },
          child: Text(tr('Отправить продавцу')),
        ),
        const SizedBox(height: 6),
        Text(tr('Предложение придёт продавцу в чат. Он может согласиться, предложить свою цену или отказаться.'),
            style: TextStyle(color: AppColors.muted, fontSize: 12)),
      ]),
    ),
  );
  price.dispose();
  note.dispose();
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


/// The seller's clip: nothing is downloaded until the person taps play (mobile data).
class _VideoBox extends StatefulWidget {
  const _VideoBox({required this.url, this.poster});
  final String url;
  final String? poster;

  @override
  State<_VideoBox> createState() => _VideoBoxState();
}

class _VideoBoxState extends State<_VideoBox> {
  VideoPlayerController? _c;
  bool _failed = false;

  Future<void> _start() async {
    final c = VideoPlayerController.networkUrl(Uri.parse(widget.url));
    setState(() => _c = c);
    try {
      await c.initialize();
      await c.play();
      c.addListener(() {
        if (mounted) setState(() {});
      });
    } catch (_) {
      if (mounted) setState(() => _failed = true);
    }
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    _c?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = _c;
    final ready = c != null && c.value.isInitialized;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Icon(LucideIcons.play, size: 18, color: AppColors.accent),
        const SizedBox(width: 6),
        Text(tr('Видео от продавца'), style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
      ]),
      const SizedBox(height: 10),
      ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: _failed
            ? Padding(padding: const EdgeInsets.all(16), child: Text(tr('Видео не открылось. Попробуйте позже.')))
            : ready
                ? GestureDetector(
                    onTap: () => setState(() => c.value.isPlaying ? c.pause() : c.play()),
                    child: AspectRatio(
                      aspectRatio: c.value.aspectRatio,
                      child: Stack(alignment: Alignment.bottomCenter, children: [
                        VideoPlayer(c),
                        if (!c.value.isPlaying)
                          const Center(child: Icon(LucideIcons.play, size: 56, color: Colors.white)),
                        VideoProgressIndicator(c, allowScrubbing: true),
                      ]),
                    ),
                  )
                : Semantics(
                    button: true,
                    label: tr('Смотреть видео'),
                    child: InkWell(
                      onTap: c == null ? _start : null,
                      child: AspectRatio(
                        aspectRatio: 16 / 9,
                        child: Stack(fit: StackFit.expand, children: [
                          if (widget.poster != null)
                            Image.network(widget.poster!, fit: BoxFit.cover, errorBuilder: (_, _, _) => const SizedBox())
                          else
                            Container(color: Colors.black),
                          Container(color: Colors.black26),
                          Center(
                            child: c == null
                                ? const Icon(LucideIcons.play, size: 64, color: Colors.white)
                                : const CircularProgressIndicator(color: Colors.white),
                          ),
                        ]),
                      ),
                    ),
                  ),
      ),
    ]);
  }
}
