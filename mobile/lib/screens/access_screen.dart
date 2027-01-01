import '../i18n.dart';
import 'dart:math';

import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../theme.dart';

/// Paid access to the bot, "Покупка" and "Обмен": status, plans and "Мои платежи".
class AccessScreen extends StatefulWidget {
  const AccessScreen({super.key});

  @override
  State<AccessScreen> createState() => _AccessScreenState();
}

class _AccessScreenState extends State<AccessScreen> {
  late Future<_Data> _future = _load();

  Future<_Data> _load() async {
    final (paywall, plans) = await Api.instance.paymentPlans();
    final (active, until) = await Api.instance.access();
    return _Data(paywall, plans, active, until, await Api.instance.payments());
  }

  Future<void> _buy(PaymentPlan plan) async {
    final key = '${DateTime.now().microsecondsSinceEpoch}${Random.secure().nextInt(1 << 30)}';
    final messenger = ScaffoldMessenger.of(context);
    try {
      final p = await Api.instance.createPayment(plan.id, key);
      if (!mounted) return;
      // Test checkout until a real provider is connected (Kaspi Pay, cards).
      final pay = await showDialog<bool>(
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
      if (pay == null) return;
      final done = await Api.instance.testPaymentAnswer(p.id, pay);
      messenger.showSnackBar(SnackBar(content: Text(done.status == 'paid' ? tr('Оплата прошла') : tr('Оплата не прошла'))));
      setState(() { _future = _load(); });
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Доступ и платежи'))),
      body: FutureBuilder<_Data>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final d = snap.data!;
          return ListView(padding: const EdgeInsets.all(16), children: [
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text(
                  !d.paywall
                      ? tr('Сейчас умный поиск, «Покупка» и «Обмен» бесплатны для всех.')
                      : d.active
                          ? trf('Доступ открыт до {date}', {'date': shortDate(d.until!)})
                          : tr('Доступ не оплачен. Продажа и просмотр объявлений бесплатны.'),
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
              ),
            ),
            const SizedBox(height: 8),
            for (final p in d.plans)
              Card(
                child: ListTile(
                  title: Text(p.name),
                  subtitle: Text('${money(p.price)} · ${tr('без автопродления')}'
                      '${p.kind == 'pack' ? '\n${trf('До {n} публикаций в сутки, выдача и модерация не меняются', {'n': '${p.daily}'})}' : ''}'),
                  isThreeLine: p.kind == 'pack',
                  trailing: FilledButton(onPressed: () => _buy(p), child: Text(tr('Оплатить'))),
                ),
              ),
            const SizedBox(height: 16),
            Text(tr('Мои платежи'), style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
            if (d.payments.isEmpty)
              Padding(padding: EdgeInsets.all(8), child: Text(tr('Платежей пока нет'))),
            for (final p in d.payments)
              ListTile(
                title: Text('${p.name} · ${money(p.amount)}'),
                subtitle: Text(shortDate(p.createdAt)),
                trailing: Text(_statuses[p.status] ?? p.status,
                    style: TextStyle(color: p.status == 'paid' ? AppColors.green : AppColors.muted)),
              ),
          ]);
        },
      ),
    );
  }
}

Map<String, String> get _statuses => {'pending': tr('ожидает'), 'paid': tr('оплачен'), 'failed': tr('не прошёл'), 'refunded': tr('возвращён')};

class _Data {
  _Data(this.paywall, this.plans, this.active, this.until, this.payments);
  final bool paywall, active;
  final List<PaymentPlan> plans;
  final DateTime? until;
  final List<Payment> payments;
}
