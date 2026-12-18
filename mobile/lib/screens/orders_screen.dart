import 'dart:async';

import 'package:flutter/services.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../api.dart';
import '../i18n.dart';
import '../theme.dart';

/// Safe deal in the app: «Купить» in one tap, the seller's QR, an SMS invoice, «Отправлено» and the receipt code.

/// Whether a listing can be bought through Sauda: an active sale with a price and a seller.
bool canPayInApp(Listing x) => x.direction == 'sale' && x.status == 'active' && x.price > 0 && x.ownerId != null;

void _snack(BuildContext context, String text) =>
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));

bool _signedIn(BuildContext context) {
  if (Api.instance.account.value != null) return true;
  _snack(context, tr('Войдите, чтобы купить'));
  return false;
}

/// Pays an order and opens its page. Until Kaspi Pay is connected the checkout is the test cashier:
/// one confirmation, as a Kaspi push would be.
Future<void> payOrder(BuildContext context, Order order) async {
  final messenger = ScaffoldMessenger.of(context);
  final nav = Navigator.of(context);
  var o = order;
  try {
    if (o.paymentId == null || o.status != 'awaiting') o = await Api.instance.orderAction(o.id, 'pay');
    if (!context.mounted) return;
    final ok = await showModalBottomSheet<bool>(
      context: context,
      showDragHandle: true,
      builder: (d) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(o.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: TextStyle(color: AppColors.muted)),
            const SizedBox(height: 4),
            Text(money(o.amount), style: const TextStyle(fontSize: 30, fontWeight: FontWeight.w800)),
            const SizedBox(height: 6),
            Row(children: [
              Icon(LucideIcons.shieldCheck, size: 16, color: AppColors.green),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  o.method == 'qr'
                      ? tr('Вы рядом с продавцом: после оплаты сделка сразу завершится.')
                      : tr('Деньги дойдут продавцу, только когда вы подтвердите получение кодом.'),
                  style: TextStyle(color: AppColors.muted, fontSize: 13),
                ),
              ),
            ]),
            const SizedBox(height: 6),
            Text(tr('Тестовая касса, деньги не списываются.'), style: TextStyle(color: AppColors.muted, fontSize: 12)),
            const SizedBox(height: 14),
            FilledButton.icon(
              onPressed: () => Navigator.pop(d, true),
              icon: const Icon(LucideIcons.check, size: 18),
              label: Text('${tr('Оплатить')} ${money(o.amount)}'),
            ),
            TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('Отказ банка'))),
          ]),
        ),
      ),
    );
    if (ok == null) return;
    await Api.instance.testPaymentAnswer(o.paymentId!, ok);
    HapticFeedback.mediumImpact();
    messenger.showSnackBar(SnackBar(content: Text(ok ? tr('Оплата прошла') : tr('Оплата не прошла'))));
    if (ok) await nav.push(MaterialPageRoute(builder: (_) => OrderScreen(id: o.id)));
  } on ApiException catch (e) {
    messenger.showSnackBar(SnackBar(content: Text(e.message)));
  }
}

/// «Купить» on a listing: one tap creates the order and opens the payment.
Future<void> buyNow(BuildContext context, Listing x, {String method = 'button', String qr = ''}) async {
  if (!_signedIn(context)) return;
  try {
    final o = await Api.instance.buy(x.id, method: method, qr: qr);
    if (context.mounted) await payOrder(context, o);
  } on ApiException catch (e) {
    if (context.mounted) _snack(context, e.message);
  }
}

/// The seller types the buyer's number; the buyer gets an SMS with a link and pays in one tap.
Future<void> showInvoiceSheet(BuildContext context, Listing x) async {
  final phone = TextEditingController(text: '+7');
  var remote = x.delivery;
  final messenger = ScaffoldMessenger.of(context);
  final nav = Navigator.of(context);
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (d) => StatefulBuilder(
      builder: (d, set) => Padding(
        padding: EdgeInsets.fromLTRB(20, 0, 20, 16 + MediaQuery.of(d).viewInsets.bottom),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(tr('Счёт по номеру телефона'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
          const SizedBox(height: 12),
          TextField(
            controller: phone,
            autofocus: true,
            keyboardType: TextInputType.phone,
            decoration: InputDecoration(labelText: tr('Номер покупателя'), hintText: '+7 7__ ___ __ __'),
          ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            value: remote,
            onChanged: (v) => set(() => remote = v),
            title: Text(tr('Отправлю доставкой')),
          ),
          FilledButton(
            onPressed: () async {
              try {
                final o = await Api.instance.invoice(x.id, phone.text.trim(), remote);
                if (d.mounted) Navigator.pop(d);
                messenger.showSnackBar(SnackBar(content: Text(tr('Счёт отправлен по SMS'))));
                await nav.push(MaterialPageRoute(builder: (_) => OrderScreen(id: o.id)));
              } on ApiException catch (e) {
                messenger.showSnackBar(SnackBar(content: Text(e.message)));
              }
            },
            child: Text('${tr('Отправить счёт')} · ${money(x.price)}'),
          ),
          const SizedBox(height: 6),
          Text(tr('Покупатель получит SMS со ссылкой и оплатит в одно нажатие.'),
              textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted, fontSize: 13)),
        ]),
      ),
    ),
  );
}

/// The seller's screen with the listing's QR; it waits for the payment and says «Оплачено».
class SellerQrScreen extends StatefulWidget {
  const SellerQrScreen({super.key, required this.listing});
  final Listing listing;

  @override
  State<SellerQrScreen> createState() => _SellerQrScreenState();
}

class _SellerQrScreenState extends State<SellerQrScreen> {
  final _since = DateTime.now().subtract(const Duration(seconds: 5));
  String? _url, _error;
  Order? _paid;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _poll();
    _timer = Timer.periodic(const Duration(milliseconds: 2500), (_) => _poll());
  }

  Future<void> _poll() async {
    try {
      final (url, paid) = await Api.instance.sellerQr(widget.listing.id, _since);
      if (!mounted) return;
      setState(() {
        _url = url;
        if (paid != null && _paid == null) {
          _paid = paid;
          _timer?.cancel();
          HapticFeedback.heavyImpact();
        }
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
      _timer?.cancel();
    } catch (_) {/* offline for a moment: the next tick tries again */}
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final x = widget.listing;
    return Scaffold(
      appBar: AppBar(title: Text(tr('QR для оплаты'))),
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Text(money(x.price), style: const TextStyle(fontSize: 36, fontWeight: FontWeight.w800)),
            Text(x.title, textAlign: TextAlign.center, maxLines: 2, overflow: TextOverflow.ellipsis,
                style: TextStyle(color: AppColors.muted)),
            const SizedBox(height: 20),
            if (_error != null)
              Text(_error!, textAlign: TextAlign.center)
            else if (_paid != null) ...[
              Icon(LucideIcons.circleCheck, size: 96, color: AppColors.green),
              const SizedBox(height: 8),
              Text(tr('Оплачено'), style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800)),
              Text(tr('Деньги поступили. Можно отдавать товар.'), textAlign: TextAlign.center),
              const SizedBox(height: 16),
              FilledButton(
                onPressed: () => Navigator.pushReplacement(
                    context, MaterialPageRoute(builder: (_) => OrderScreen(id: _paid!.id))),
                child: Text(tr('Открыть заказ')),
              ),
            ] else if (_url == null)
              const CircularProgressIndicator()
            else ...[
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(16)),
                child: Semantics(
                  label: tr('QR-код для оплаты'),
                  child: QrImageView(data: _url!, size: 260, backgroundColor: Colors.white),
                ),
              ),
              const SizedBox(height: 16),
              Text(tr('Покажите экран покупателю. Он наведёт камеру телефона и оплатит в одно нажатие.'),
                  textAlign: TextAlign.center),
              const SizedBox(height: 10),
              Row(mainAxisSize: MainAxisSize.min, children: [
                const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
                const SizedBox(width: 8),
                Text(tr('Ждём оплату…'), style: TextStyle(color: AppColors.muted)),
              ]),
              const SizedBox(height: 10),
              Text(tr('QR привязан к цене. Если измените цену, покажите новый.'),
                  textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted, fontSize: 12)),
            ],
          ]),
        ),
      ),
    );
  }
}

/// Opened from a scanned QR link (/buy/{id}?qr=...): the item and one «Оплатить» button.
class BuyQrScreen extends StatelessWidget {
  const BuyQrScreen({super.key, required this.listingId, required this.qr});
  final String listingId, qr;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Оплата'))),
      body: FutureBuilder<Listing>(
        future: Api.instance.listing(listingId),
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text(tr('Объявление не найдено')));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final x = snap.data!;
          return Padding(
            padding: const EdgeInsets.all(24),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text(x.title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
              Text('${x.sellerName} · ${x.city}', style: TextStyle(color: AppColors.muted)),
              const SizedBox(height: 16),
              Text(money(x.price), style: const TextStyle(fontSize: 36, fontWeight: FontWeight.w800)),
              const Spacer(),
              FilledButton.icon(
                onPressed: x.status == 'active' ? () => buyNow(context, x, method: 'qr', qr: qr) : null,
                icon: const Icon(LucideIcons.check, size: 18),
                label: Text('${tr('Оплатить')} ${money(x.price)}'),
              ),
              if (x.status != 'active')
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(tr('Товар уже зарезервирован или продан.'), textAlign: TextAlign.center),
                ),
            ]),
          );
        },
      ),
    );
  }
}

Color _statusColor(String s) => switch (s) {
      'completed' => AppColors.green,
      'paid' || 'shipped' => AppColors.accent,
      'awaiting' || 'disputed' => AppColors.amber,
      _ => AppColors.muted,
    };

class OrdersScreen extends StatefulWidget {
  const OrdersScreen({super.key});

  @override
  State<OrdersScreen> createState() => _OrdersScreenState();
}

class _OrdersScreenState extends State<OrdersScreen> {
  late Future<List<Order>> _future = Api.instance.orders();

  Widget _list(List<Order> items, String empty) {
    if (items.isEmpty) {
      return Center(child: Padding(padding: const EdgeInsets.all(32), child: Text(empty, textAlign: TextAlign.center)));
    }
    return RefreshIndicator(
      onRefresh: () async => setState(() => _future = Api.instance.orders()),
      child: ListView.separated(
        itemCount: items.length,
        separatorBuilder: (_, _) => Divider(height: 1, color: AppColors.line),
        itemBuilder: (context, i) {
          final o = items[i];
          return ListTile(
            title: Text(o.title, maxLines: 1, overflow: TextOverflow.ellipsis),
            subtitle: Text(shortDate(o.createdAt)),
            trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
              Text(money(o.amount), style: const TextStyle(fontWeight: FontWeight.w700)),
              Text(tr(o.statusName), style: TextStyle(color: _statusColor(o.status), fontSize: 12)),
            ]),
            onTap: () async {
              await Navigator.push(context, MaterialPageRoute(builder: (_) => OrderScreen(id: o.id)));
              setState(() => _future = Api.instance.orders());
            },
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: Text(tr('Покупки и продажи')),
          bottom: TabBar(tabs: [Tab(text: tr('Покупаю')), Tab(text: tr('Продаю'))]),
        ),
        body: FutureBuilder<List<Order>>(
          future: _future,
          builder: (context, snap) {
            if (snap.hasError) return Center(child: Text('${snap.error}'));
            if (!snap.hasData) return const Center(child: CircularProgressIndicator());
            final all = snap.data!;
            return TabBarView(children: [
              _list([for (final o in all) if (!o.isSeller) o],
                  tr('Покупок пока нет. Нажмите «Купить» в объявлении или отсканируйте QR продавца.')),
              _list([for (final o in all) if (o.isSeller) o],
                  tr('Продаж через Sauda пока нет. В своём объявлении можно показать QR или выставить счёт по SMS.')),
            ]);
          },
        ),
      ),
    );
  }
}

class OrderScreen extends StatefulWidget {
  const OrderScreen({super.key, required this.id});
  final String id;

  @override
  State<OrderScreen> createState() => _OrderScreenState();
}

class _OrderScreenState extends State<OrderScreen> {
  late Future<Order> _future = Api.instance.order(widget.id);
  final _code = TextEditingController();
  final _tracking = TextEditingController();
  bool _busy = false;

  Future<void> _do(String action, [Map<String, dynamic> body = const {}, String? done]) async {
    setState(() => _busy = true);
    try {
      final o = await Api.instance.orderAction(widget.id, action, body);
      if (!mounted) return;
      HapticFeedback.selectionClick();
      setState(() => _future = Future.value(o));
      if (done != null) _snack(context, done);
    } on ApiException catch (e) {
      if (mounted) _snack(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _dispute() async {
    final text = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (d) => AlertDialog(
        title: Text(tr('Проблема с заказом')),
        content: TextField(controller: text, maxLines: 3, maxLength: 300, decoration: InputDecoration(hintText: tr('Что случилось'))),
        actions: [
          TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('Отмена'))),
          FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('Сообщить'))),
        ],
      ),
    );
    if (ok == true) await _do('dispute', {'text': text.text.trim()}, tr('Мы разберёмся'));
  }

  Widget _step(String label, DateTime? when) => Expanded(
        child: Column(children: [
          CircleAvatar(
            radius: 16,
            backgroundColor: when != null ? AppColors.green : AppColors.line,
            child: Icon(LucideIcons.check, size: 16, color: when != null ? Colors.white : AppColors.muted),
          ),
          const SizedBox(height: 4),
          Text(label, style: TextStyle(fontWeight: when != null ? FontWeight.w700 : FontWeight.w400)),
          if (when != null) Text(shortDate(when), style: TextStyle(color: AppColors.muted, fontSize: 11)),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Заказ'))),
      body: FutureBuilder<Order>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final o = snap.data!;
          final steps = o.status != 'cancelled' && !(o.method == 'qr' && o.status == 'completed');
          return RefreshIndicator(
            onRefresh: () async => setState(() => _future = Api.instance.order(widget.id)),
            child: ListView(padding: const EdgeInsets.all(20), children: [
              Text(o.title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
              if (o.isSeller && o.buyerPhone.isNotEmpty)
                Text('${tr('покупатель')} ${o.buyerPhone}', style: TextStyle(color: AppColors.muted)),
              const SizedBox(height: 8),
              Row(children: [
                Expanded(child: Text(money(o.amount), style: const TextStyle(fontSize: 30, fontWeight: FontWeight.w800))),
                Chip(
                  label: Text(tr(o.statusName)),
                  labelStyle: TextStyle(color: _statusColor(o.status), fontWeight: FontWeight.w600),
                ),
              ]),
              if (steps) ...[
                const SizedBox(height: 12),
                Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  _step(tr('Оплачено'), o.paidAt),
                  _step(o.remote ? tr('Отправлено') : tr('Передано'), o.shippedAt),
                  _step(tr('Получено'), o.completedAt),
                ]),
              ],
              if (o.tracking.isNotEmpty) Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text('${tr('Трек-номер')}: ${o.tracking}'),
              ),
              if (o.note.isNotEmpty) Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text('${tr('Проблема')}: ${o.note}', style: TextStyle(color: AppColors.amber)),
              ),
              const SizedBox(height: 20),
              if (o.actions.contains('pay'))
                FilledButton.icon(
                  onPressed: _busy ? null : () async {
                    await payOrder(context, o);
                    if (mounted) setState(() => _future = Api.instance.order(widget.id));
                  },
                  icon: const Icon(LucideIcons.check, size: 18),
                  label: Text('${tr('Оплатить')} ${money(o.amount)}'),
                ),
              if (o.actions.contains('ship')) ...[
                if (o.remote)
                  TextField(controller: _tracking, maxLength: 60, decoration: InputDecoration(labelText: tr('Трек-номер (необязательно)'))),
                FilledButton.icon(
                  onPressed: _busy ? null : () => _do('ship', {'tracking': _tracking.text.trim()}, tr('Отмечено. Покупатель получил код')),
                  icon: const Icon(LucideIcons.truck, size: 18),
                  label: Text(o.remote ? tr('Отправлено') : tr('Передал товар')),
                ),
                const SizedBox(height: 6),
                Text(tr('Покупатель получит код по SMS. Деньги придут вам, когда он введёт код.'),
                    textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted, fontSize: 13)),
              ],
              if (o.actions.contains('receive')) ...[
                TextField(
                  controller: _code,
                  keyboardType: TextInputType.number,
                  autofillHints: const [AutofillHints.oneTimeCode],
                  maxLength: 6,
                  textAlign: TextAlign.center,
                  style: const TextStyle(fontSize: 26, letterSpacing: 8),
                  decoration: InputDecoration(labelText: tr('Код из SMS'), counterText: ''),
                  onChanged: (v) {
                    if (v.length == 6 && !_busy) _do('receive', {'code': v}, tr('Сделка завершена'));
                  },
                ),
                const SizedBox(height: 8),
                FilledButton.icon(
                  onPressed: _busy ? null : () => _do('receive', {'code': _code.text}, tr('Сделка завершена')),
                  icon: const Icon(LucideIcons.check, size: 18),
                  label: Text(tr('Товар получен')),
                ),
                Text(tr('Введите код, только когда товар у вас и всё в порядке.'),
                    textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted, fontSize: 13)),
                TextButton(onPressed: _busy ? null : () => _do('resend', {}, tr('Новый код отправлен')), child: Text(tr('Прислать код ещё раз'))),
              ],
              if (o.status == 'shipped' && o.isSeller)
                Text(tr('Ждём, когда покупатель получит товар и введёт код. Без кода и жалоб сделка закроется сама через 14 дней.')),
              if (o.status == 'paid' && !o.isSeller)
                Text(o.remote
                    ? tr('Продавец отправит товар, а вы получите код по SMS.')
                    : tr('При встрече продавец передаст товар, а вы получите код по SMS.')),
              if (o.actions.contains('dispute'))
                TextButton(onPressed: _busy ? null : _dispute, child: Text(tr('Проблема с заказом'))),
              if (o.actions.contains('cancel'))
                TextButton(
                  onPressed: _busy ? null : () => _do('cancel', {}, tr('Заказ отменён')),
                  child: Text(o.status == 'paid' ? '${tr('Отменить заказ')} ${tr('и вернуть деньги')}' : tr('Отменить заказ')),
                ),
            ]),
          );
        },
      ),
    );
  }
}
