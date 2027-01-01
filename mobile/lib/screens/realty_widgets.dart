import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../i18n.dart';
import '../theme.dart';
import 'chat_screen.dart';

/// Mortgage calculator on real estate for sale (core/realty.py): annuity, presets of the programmes.
class MortgageCard extends StatefulWidget {
  const MortgageCard({super.key, required this.listing});
  final Listing listing;

  @override
  State<MortgageCard> createState() => _MortgageCardState();
}

class _MortgageCardState extends State<MortgageCard> {
  late final price = TextEditingController(text: widget.listing.price.round().toString());
  final down = TextEditingController(text: '20'),
      rate = TextEditingController(text: '19'),
      years = TextEditingController(text: '20');
  List<MortgagePreset> presets = const [];
  int? picked;

  @override
  void initState() {
    super.initState();
    Api.instance
        .mortgagePresets()
        .then((p) {
          if (mounted) setState(() => presets = p);
        })
        .catchError((_) {});
  }

  @override
  void dispose() {
    for (final c in [price, down, rate, years]) {
      c.dispose();
    }
    super.dispose();
  }

  double _n(TextEditingController c) =>
      double.tryParse(c.text.replaceAll(RegExp(r'[^\d.,]'), '').replaceAll(',', '.')) ?? 0;

  Widget _field(TextEditingController c, String label) => TextField(
    controller: c,
    keyboardType: const TextInputType.numberWithOptions(decimal: true),
    decoration: InputDecoration(isDense: true, labelText: label),
    onChanged: (_) => setState(() => picked = null),
  );

  Widget _out(String label, double v, {bool main = false}) => Container(
    padding: const EdgeInsets.all(10),
    decoration: BoxDecoration(color: main ? AppColors.ink : AppColors.bg, borderRadius: BorderRadius.circular(12)),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: TextStyle(fontSize: 12, color: main ? Colors.white70 : AppColors.muted)),
        Text(
          money(v.round()),
          style: TextStyle(fontWeight: FontWeight.w800, fontSize: main ? 22 : 15, color: main ? AppColors.sun : null),
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    final p = _n(price), d = p * _n(down).clamp(0, 95) / 100, r = _n(rate), y = _n(years).round();
    final ok = p > 0 && y >= 1 && y <= 35 && r <= 60;
    final loan = p - d, m = ok ? mortgageMonthly(loan, r, y) : 0.0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(tr('Ипотечный калькулятор'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            for (final (i, x) in presets.indexed)
              ChoiceChip(
                label: Text('${tr(x.name)} · ${x.rate}%'),
                selected: picked == i,
                tooltip: tr(x.note),
                onSelected: (_) => setState(() {
                  picked = i;
                  rate.text = '${x.rate}';
                  down.text = x.down.round().toString();
                  years.text = '${x.years}';
                }),
              ),
          ],
        ),
        const SizedBox(height: 10),
        _field(price, tr('Цена, ₸')),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(child: _field(down, '${tr('Взнос')}, %')),
            const SizedBox(width: 8),
            Expanded(child: _field(rate, '${tr('Ставка годовых')}, %')),
            const SizedBox(width: 8),
            Expanded(child: _field(years, tr('Срок, лет'))),
          ],
        ),
        const SizedBox(height: 12),
        if (ok) ...[
          SizedBox(width: double.infinity, child: _out(tr('Платёж в месяц'), m, main: true)),
          const SizedBox(height: 8),
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 8,
            crossAxisSpacing: 8,
            childAspectRatio: 2.2,
            children: [
              _out(tr('Взнос'), d),
              _out(tr('Сумма кредита'), loan),
              _out(tr('Переплата'), (m * y * 12 - loan).clamp(0, double.infinity).toDouble()),
              _out(tr('Доход для одобрения, от'), m * 2),
            ],
          ),
        ],
        const SizedBox(height: 8),
        Text(
          tr(
            'Расчёт примерный: аннуитетный платёж без страховки и комиссий. Условия программ меняются, точную ставку и одобрение даёт банк.',
          ),
          style: TextStyle(color: AppColors.muted, fontSize: 12),
        ),
      ],
    );
  }
}

/// Daily rental: taken nights for the next two months; a guest picks dates and asks the owner in the chat,
/// the owner taps nights to mark them taken.
class StayCard extends StatefulWidget {
  const StayCard({super.key, required this.listing});
  final Listing listing;

  @override
  State<StayCard> createState() => _StayCardState();
}

class _StayCardState extends State<StayCard> {
  RentalCalendar? cal;
  Set<String> busy = {};
  DateTime? checkIn, checkOut;
  int guests = 1;
  bool saving = false;

  bool get owner => widget.listing.ownerId != null && widget.listing.ownerId == Api.instance.account.value?.id;

  @override
  void initState() {
    super.initState();
    Api.instance
        .calendar(widget.listing.id)
        .then((c) {
          if (!mounted) return;
            setState(() {
              cal = c;
              busy = {...c.busy};
            });
        })
        .catchError((_) {});
  }

  DateTime get today {
    final n = DateTime.now();
    return DateTime(n.year, n.month, n.day);
  }

  List<String> get nights => checkIn == null || checkOut == null
      ? const []
      : [for (var d = checkIn!; d.isBefore(checkOut!); d = d.add(const Duration(days: 1))) isoDay(d)];

  void _tap(DateTime d) => setState(() {
    final key = isoDay(d);
    if (owner) {
      busy.contains(key) ? busy.remove(key) : busy.add(key);
    } else if (checkIn == null || checkOut != null || !d.isAfter(checkIn!)) {
      checkIn = d;
      checkOut = null;
    } else {
      checkOut = d.add(const Duration(days: 1)); // the tapped day is the last night
    }
  });

  Widget _month(int k) {
    final first = DateTime(today.year, today.month + k, 1);
    final days = DateTime(first.year, first.month + 1, 0).day;
    final months = tr('Январь,Февраль,Март,Апрель,Май,Июнь,Июль,Август,Сентябрь,Октябрь,Ноябрь,Декабрь').split(',');
    final wd = tr('Пн,Вт,Ср,Чт,Пт,Сб,Вс').split(',');
    final pick = nights.toSet();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 6),
          child: Text('${months[first.month - 1]} ${first.year}', style: const TextStyle(fontWeight: FontWeight.w700)),
        ),
        GridView.count(
          crossAxisCount: 7,
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          mainAxisSpacing: 4,
          crossAxisSpacing: 4,
          children: [
            for (final w in wd)
              Center(
                child: Text(w, style: TextStyle(fontSize: 11, color: AppColors.muted)),
              ),
            for (var i = 0; i < first.weekday - 1; i++) const SizedBox(),
            for (var i = 1; i <= days; i++)
              Builder(
                builder: (_) {
                  final d = DateTime(first.year, first.month, i), key = isoDay(d);
                  final past = d.isBefore(today), taken = busy.contains(key), mine = pick.contains(key);
                  final enabled = !past && (owner || !taken);
                  return Semantics(
                    button: true,
                    selected: taken || mine,
                    child: InkWell(
                      borderRadius: BorderRadius.circular(10),
                      onTap: enabled ? () => _tap(d) : null,
                      child: Container(
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          color: mine
                              ? AppColors.sun
                              : taken
                              ? const Color(0xFFF3C4C4)
                              : AppColors.bg,
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: Text(
                          '$i',
                          style: TextStyle(
                            fontWeight: mine ? FontWeight.w800 : FontWeight.w500,
                            color: past
                                ? AppColors.muted.withValues(alpha: .5)
                                : taken
                                ? const Color(0xFF7A1D1D)
                                : null,
                            decoration: taken ? TextDecoration.lineThrough : null,
                          ),
                        ),
                      ),
                    ),
                  );
                },
              ),
          ],
        ),
      ],
    );
  }

  Future<void> _save() async {
    final messenger = ScaffoldMessenger.of(context);
    setState(() => saving = true);
    try {
      final c = await Api.instance.setCalendar(widget.listing.id, busy);
      if (!mounted) return;
        setState(() {
          cal = c;
          busy = {...c.busy};
        });
      messenger.showSnackBar(SnackBar(content: Text(tr('Календарь сохранён. Гости видят занятые даты.'))));
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  Future<void> _ask() async {
    final messenger = ScaffoldMessenger.of(context);
    if (Api.instance.account.value == null) {
      messenger.showSnackBar(SnackBar(content: Text(tr('Войдите, чтобы написать'))));
      return;
    }
    try {
      final conv = await Api.instance.booking(widget.listing.id, checkIn!, checkOut!, guests);
      if (mounted) await Navigator.push(context, MaterialPageRoute(builder: (_) => ChatScreen(id: conv.id)));
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final n = nights, clash = n.any(busy.contains), price = widget.listing.price;
    final beds = cal?.beds ?? 0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(tr('Свободные даты'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
        const SizedBox(height: 4),
        Text(
          owner
              ? tr(
                  'Нажимайте на дни, чтобы отметить их занятыми или снова свободными. Договорились с гостем в чате: отметьте его ночи здесь.',
                )
              : tr('Выберите день заезда, затем последнюю ночь.'),
          style: TextStyle(color: AppColors.muted, fontSize: 12),
        ),
        if (cal == null)
          const Padding(
            padding: EdgeInsets.all(16),
            child: Center(child: CircularProgressIndicator()),
          )
        else ...[
          _month(0),
          _month(1),
        ],
        const SizedBox(height: 10),
        if (owner)
          FilledButton(onPressed: saving || cal == null ? null : _save, child: Text(tr('Сохранить календарь')))
        else if (widget.listing.status == 'active' || widget.listing.status == 'reserved') ...[
          if (n.isNotEmpty)
            Text(
              clash
                  ? tr('В эти даты есть занятые ночи')
                  : '${tr('Ночей')}: ${n.length} · ${tr('Итого')}: ${money(price * n.length)}',
              style: TextStyle(fontWeight: FontWeight.w700, color: clash ? Colors.red.shade700 : null),
            ),
          Row(
            children: [
              Text(tr('Гостей')),
              IconButton(
                tooltip: tr('Меньше гостей'),
                onPressed: guests > 1 ? () => setState(() => guests--) : null,
                icon: const Icon(LucideIcons.minus),
              ),
              Text('$guests', style: const TextStyle(fontWeight: FontWeight.w700)),
              IconButton(
                tooltip: tr('Больше гостей'),
                onPressed: beds == 0 || guests < beds ? () => setState(() => guests++) : null,
                icon: const Icon(LucideIcons.plus),
              ),
            ],
          ),
          FilledButton.icon(
            onPressed: n.isEmpty || clash ? null : _ask,
            icon: const Icon(LucideIcons.messageCircle, size: 18),
            label: Text(tr('Спросить хозяина о датах')),
          ),
          const SizedBox(height: 6),
          Text(
            tr(
              'Запрос придёт хозяину в чат. Оплата и заселение по договорённости с ним; бронь появится, когда он отметит даты.',
            ),
            style: TextStyle(color: AppColors.muted, fontSize: 12),
          ),
        ],
      ],
    );
  }
}
