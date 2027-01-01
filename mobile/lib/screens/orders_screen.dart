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
// Same rules as can_buy on the server: flats, houses and cars change owner at a notary or registration office.
const _noButton = {'realty', 'apartments', 'houses', 'land', 'commercial', 'garages', 'transport', 'cars', 'moto', 'trucks'};
// Live animals are not taken back.
const _noReturn = {'pets', 'dogs', 'cats', 'farm', 'other-pets'};

bool canPayInApp(Listing x) =>
    x.direction == 'sale' && x.status == 'active' && x.price > 0 && x.ownerId != null && !_noButton.contains(x.category);

bool noReturn(Listing x) => _noReturn.contains(x.category);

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
      'refunded' => AppColors.muted,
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
      onRefresh: () async => setState(() { _future = Api.instance.orders(); }),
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
              setState(() { _future = Api.instance.orders(); });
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
      setState(() { _future = Future.value(o); });
      if (done != null) _snack(context, done);
    } on ApiException catch (e) {
      if (mounted) _snack(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  static const _reasons = {
    'not_received': 'Товар не пришёл',
    'not_as_described': 'Не соответствует описанию',
    'damaged': 'Товар повреждён',
    'incomplete': 'Не хватает комплектации',
    'other': 'Другое',
  };

  Future<void> _dispute() async {
    final text = TextEditingController();
    var reason = 'not_received';
    final ok = await showDialog<bool>(
      context: context,
      builder: (d) => StatefulBuilder(
        builder: (d, setD) => AlertDialog(
          title: Text(tr('Проблема с заказом')),
          content: Column(mainAxisSize: MainAxisSize.min, children: [
            DropdownButtonFormField<String>(
              initialValue: reason,
              isExpanded: true,
              decoration: InputDecoration(labelText: tr('Причина')),
              items: [for (final e in _reasons.entries) DropdownMenuItem(value: e.key, child: Text(tr(e.value)))],
              onChanged: (v) => setD(() => reason = v ?? reason),
            ),
            TextField(controller: text, maxLines: 3, maxLength: 1000, decoration: InputDecoration(hintText: tr('Что случилось'))),
            Text(tr('Деньги не уйдут продавцу, пока поддержка не разберётся.'),
                style: TextStyle(color: AppColors.muted, fontSize: 12)),
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('Отмена'))),
            FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('Сообщить'))),
          ],
        ),
      ),
    );
    if (ok == true) {
      await _do('dispute', {'text': text.text.trim(), 'reason': reason}, tr('Мы разберёмся. Деньги заморожены до решения'));
    }
  }

  void _reload() => setState(() { _future = Api.instance.order(widget.id); });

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
            onRefresh: () async => setState(() { _future = Api.instance.order(widget.id); }),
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
              if (o.delivery != null) _DeliveryBox(order: o, onChanged: _reload),
              if (o.tracking.isNotEmpty) Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text('${tr('Трек-номер')}: ${o.tracking}'),
              ),
              if (o.note.isNotEmpty && o.disputeId == null) Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text('${tr('Проблема')}: ${o.note}', style: TextStyle(color: AppColors.amber)),
              ),
              const SizedBox(height: 20),
              if (o.actions.contains('pay'))
                FilledButton.icon(
                  onPressed: _busy ? null : () async {
                    await payOrder(context, o);
                    if (mounted) setState(() { _future = Api.instance.order(widget.id); });
                  },
                  icon: const Icon(LucideIcons.check, size: 18),
                  label: Text('${tr('Оплатить')} ${money(o.amount)}'),
                ),
              if (o.actions.contains('ship')) ...[
                if (o.remote && !(o.delivery?.registered ?? false))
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
                  onPressed: _busy
                      ? null
                      : () => _code.text.trim().length < 6
                          ? _snack(context, tr('Введите 6 цифр кода получения'))
                          : _do('receive', {'code': _code.text}, tr('Сделка завершена')),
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
              if (o.canReview) _ReviewBox(order: o, onSaved: _reload),
              if (!o.canReview && o.status == 'completed' && !o.isSeller)
                Text(tr('Отзыв оставляют по коду получения. Эта сделка закрыта без кода.'),
                    style: TextStyle(color: AppColors.muted, fontSize: 13)),
              if (o.disputeId != null) _DisputeBox(orderId: o.id, onChanged: _reload),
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


/// The parcel goes by a delivery company: the buyer picks an office, the seller makes the request.
class _DeliveryBox extends StatefulWidget {
  const _DeliveryBox({required this.order, required this.onChanged});
  final Order order;
  final VoidCallback onChanged;

  @override
  State<_DeliveryBox> createState() => _DeliveryBoxState();
}

class _DeliveryBoxState extends State<_DeliveryBox> {
  final _name = TextEditingController();
  final _weight = TextEditingController(text: '1');
  List<String> _cities = const [];
  DeliveryPoints? _points;
  String? _point;
  bool _busy = false;

  OrderDelivery get _d => widget.order.delivery!;

  @override
  void initState() {
    super.initState();
    if (_d.canSend) _load();
    if (_d.canChoose) {
      Api.instance.cities().then((c) => mounted ? setState(() => _cities = c) : null, onError: (_) => null);
    }
  }

  @override
  void dispose() {
    _name.dispose();
    _weight.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() work) async {
    setState(() => _busy = true);
    try {
      await work();
    } on ApiException catch (e) {
      if (mounted) _snack(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _load([String city = '']) => _run(() async {
        final p = await Api.instance.deliveryPoints(widget.order.id, city);
        if (mounted) setState(() { _points = p; _point = null; });
      });

  Future<void> _save(String action, Map<String, dynamic> body, String done) => _run(() async {
        await Api.instance.orderAction(widget.order.id, action, body);
        if (mounted) _snack(context, done);
        widget.onChanged();
      });

  void _choose() {
    if (_point == null) return _snack(context, tr('Выберите пункт из списка'));
    if (_name.text.trim().length < 3) return _snack(context, tr('Укажите имя и фамилию получателя'));
    _save('point', {'city': _points!.city, 'code': _point, 'name': _name.text.trim()}, tr('Пункт выдачи сохранён'));
  }

  void _send() {
    final kg = double.tryParse(_weight.text.trim().replaceAll(',', '.')) ?? 0;
    if (_point == null) return _snack(context, tr('Выберите пункт из списка'));
    if (kg <= 0 || kg > 30) return _snack(context, tr('Укажите вес посылки до 30 кг'));
    _save('parcel', {'point': _point, 'weight_kg': kg},
        tr('Отправка оформлена. Отнесите посылку в пункт и назовите номер'));
  }

  Widget _pointField(String label) => DropdownButtonFormField<String>(
        key: ValueKey(_points!.city),
        isExpanded: true,
        decoration: InputDecoration(labelText: label),
        items: [
          for (final p in _points!.points)
            DropdownMenuItem(
              value: p.code,
              child: Text(p.hours.isEmpty ? p.address : '${p.address} · ${p.hours}', overflow: TextOverflow.ellipsis),
            ),
        ],
        onChanged: (v) => setState(() => _point = v),
      );

  @override
  Widget build(BuildContext context) {
    final muted = TextStyle(color: AppColors.muted, fontSize: 13);
    const gap = SizedBox(height: 10);
    return Card(
      margin: const EdgeInsets.only(top: 14),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Icon(LucideIcons.truck, size: 18, color: AppColors.accent),
            const SizedBox(width: 8),
            Expanded(child: Text(_d.city.isEmpty ? tr(_d.company) : '${tr(_d.company)}: ${tr(_d.city)}',
                style: const TextStyle(fontWeight: FontWeight.w700))),
          ]),
          if (_d.point.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(_d.point)),
          if (_d.status.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(tr(_d.status))),
          if (_d.cost > 0)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                  '${_d.registered ? '${tr('Доставка')} ${money(_d.cost)}' : trf('Доставка от {sum}', {'sum': money(_d.cost)})}. ${tr('Покупатель платит её компании при получении.')}',
                  style: muted),
            ),
          if (widget.order.isSeller && widget.order.status == 'paid' && !_d.canSend && !_d.registered)
            Text(tr('Покупатель ещё не выбрал пункт выдачи. Напишите ему в чат или отправьте сами.'), style: muted),
          if (_d.canChoose) ...[
            gap,
            DropdownButtonFormField<String>(
              isExpanded: true,
              decoration: InputDecoration(labelText: _d.city.isEmpty ? tr('Куда отправить') : tr('Другой город или пункт')),
              items: [for (final c in _cities) DropdownMenuItem(value: c, child: Text(tr(c)))],
              onChanged: _busy ? null : (v) => v == null ? null : _load(v),
            ),
            if (_points != null) ...[
              gap,
              _pointField(tr('Пункт выдачи')),
              gap,
              TextField(
                controller: _name,
                maxLength: 80,
                decoration: InputDecoration(labelText: tr('Имя и фамилия получателя, как в удостоверении'), counterText: ''),
              ),
              gap,
              Text('${trf('Доставка от {sum}', {'sum': money(_points!.cost)})}, ${tr('дней в пути:')} ${_points!.daysMin}–${_points!.daysMax}. ${tr('Оплата компании при получении.')}',
                  style: muted),
              gap,
              FilledButton(onPressed: _busy ? null : _choose, child: Text(tr('Получить здесь'))),
            ],
          ],
          if (_d.canSend && _points != null) ...[
            gap,
            _pointField(tr('Куда вы отнесёте посылку')),
            gap,
            TextField(
              controller: _weight,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(labelText: tr('Вес с упаковкой, кг')),
            ),
            gap,
            FilledButton(onPressed: _busy ? null : _send, child: Text(tr('Оформить отправку'))),
            gap,
            Text(tr('Передадим компании ваше имя и телефон. Когда пункт примет посылку, заказ сам станет «Отправлено», а покупатель получит код.'),
                style: muted),
          ],
          if (_busy) const Padding(padding: EdgeInsets.only(top: 10), child: LinearProgressIndicator()),
        ]),
      ),
    );
  }
}

/// The buyer's review of the seller: allowed only for an order closed with the receipt code.
class _ReviewBox extends StatefulWidget {
  const _ReviewBox({required this.order, required this.onSaved});
  final Order order;
  final VoidCallback onSaved;

  @override
  State<_ReviewBox> createState() => _ReviewBoxState();
}

class _ReviewBoxState extends State<_ReviewBox> {
  late int _rating = widget.order.reviewRating ?? 0;
  final _text = TextEditingController();
  bool _busy = false;

  Future<void> _send() async {
    if (_rating == 0) return _snack(context, tr('Поставьте оценку от 1 до 5'));
    setState(() => _busy = true);
    try {
      await Api.instance.orderReview(widget.order.id, _rating, _text.text.trim());
      if (mounted) _snack(context, tr('Спасибо за отзыв'));
      widget.onSaved();
    } on ApiException catch (e) {
      if (mounted) _snack(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Card(
        margin: const EdgeInsets.symmetric(vertical: 12),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(widget.order.reviewRating == null ? tr('Оцените продавца') : tr('Изменить отзыв'),
                style: const TextStyle(fontWeight: FontWeight.w700)),
            Text(tr('Отзыв можно оставить только по заказу, где вы ввели код получения.'),
                style: TextStyle(color: AppColors.muted, fontSize: 12)),
            Row(mainAxisAlignment: MainAxisAlignment.center, children: [
              for (var n = 1; n <= 5; n++)
                IconButton(
                  tooltip: '$n',
                  onPressed: () => setState(() => _rating = n),
                  icon: Icon(LucideIcons.star, color: n <= _rating ? AppColors.amber : AppColors.line, size: 30),
                ),
            ]),
            TextField(controller: _text, maxLines: 3, maxLength: 1000, decoration: InputDecoration(hintText: tr('Как прошла сделка?'))),
            FilledButton(onPressed: _busy ? null : _send, child: Text(tr('Отправить отзыв'))),
          ]),
        ),
      );
}

/// A dispute on the order: the buyer, the seller and the moderator write here; the money waits for the decision.
class _DisputeBox extends StatefulWidget {
  const _DisputeBox({required this.orderId, required this.onChanged});
  final String orderId;
  final VoidCallback onChanged;

  @override
  State<_DisputeBox> createState() => _DisputeBoxState();
}

class _DisputeBoxState extends State<_DisputeBox> {
  late Future<Dispute> _future = Api.instance.dispute(widget.orderId);
  final _text = TextEditingController();
  bool _busy = false;

  Future<void> _run(Future<Dispute> Function() call, {bool refreshOrder = false}) async {
    setState(() => _busy = true);
    try {
      final d = await call();
      if (!mounted) return;
      setState(() { _future = Future.value(d); });
      _text.clear();
      if (refreshOrder) widget.onChanged();
    } on ApiException catch (e) {
      if (mounted) _snack(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _who(String role) => switch (role) {
        'buyer' => tr('Покупатель'),
        'seller' => tr('Продавец'),
        _ => tr('Модератор'),
      };

  @override
  Widget build(BuildContext context) => FutureBuilder<Dispute>(
        future: _future,
        builder: (context, snap) {
          if (!snap.hasData) return const SizedBox.shrink();
          final d = snap.data!;
          return Card(
            margin: const EdgeInsets.symmetric(vertical: 12),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Row(children: [
                  Icon(LucideIcons.shieldAlert, color: d.live ? AppColors.amber : AppColors.muted),
                  const SizedBox(width: 8),
                  Expanded(child: Text('${tr('Спор')}: ${tr(d.reasonName)}', style: const TextStyle(fontWeight: FontWeight.w700))),
                ]),
                Text(tr(d.statusName), style: TextStyle(color: AppColors.muted, fontSize: 13)),
                if (d.live)
                  Text(tr('Деньги заморожены. Модератор прочитает переписку и решит: вернуть деньги покупателю, перевести продавцу или вернуть часть.'),
                      style: TextStyle(color: AppColors.muted, fontSize: 12)),
                if (d.status == 'resolved')
                  Padding(
                    padding: const EdgeInsets.only(top: 6),
                    child: Text('${tr(d.decisionName)}${d.decision == 'partial' ? ': ${money(d.refundAmount)}' : ''}'
                        '${d.decisionNote.isEmpty ? '' : '. ${d.decisionNote}'}',
                        style: const TextStyle(fontWeight: FontWeight.w600)),
                  ),
                const SizedBox(height: 8),
                for (final m in d.messages)
                  Container(
                    margin: const EdgeInsets.only(bottom: 6),
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: m.role == d.role ? AppColors.accent.withValues(alpha: .08) : AppColors.line.withValues(alpha: .4),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('${_who(m.role)}${m.role == d.role ? ' (${tr('вы')})' : ''} · ${shortDate(m.at)}',
                          style: TextStyle(color: AppColors.muted, fontSize: 12)),
                      Text(m.text),
                    ]),
                  ),
                if (d.canWrite) ...[
                  TextField(
                    controller: _text,
                    maxLines: 2,
                    maxLength: 1000,
                    decoration: InputDecoration(
                      labelText: d.role == 'seller' ? tr('Ответ продавца') : tr('Сообщение'),
                      hintText: tr('Трек-номер, что произошло, что предлагаете'),
                    ),
                  ),
                  OutlinedButton(
                    onPressed: _busy ? null : () {
                      if (_text.text.trim().length >= 2) _run(() => Api.instance.disputeMessage(widget.orderId, _text.text.trim()));
                    },
                    child: Text(tr('Отправить')),
                  ),
                ],
                if (d.canWithdraw)
                  TextButton(
                    onPressed: _busy ? null : () => _run(() => Api.instance.disputeWithdraw(widget.orderId), refreshOrder: true),
                    child: Text(tr('Отозвать жалобу')),
                  ),
              ]),
            ),
          );
        },
      );
}
