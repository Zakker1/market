import 'package:flutter/material.dart';

import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import 'tasks_screen.dart';

/// Smart search: free text -> parameters to confirm -> classified matches.
class BotScreen extends StatefulWidget {
  const BotScreen({super.key});

  @override
  State<BotScreen> createState() => BotScreenState();
}

class BotScreenState extends State<BotScreen> {
  final _text = TextEditingController();
  Map<String, dynamic>? _params;
  List<Match>? _matches;
  Object? _error;
  bool _busy = false;

  static const _examples = [
    'Куплю 15 ноутбуков Lenovo ThinkPad до 2,7 млн',
    'Ищу iPhone 15 Pro до 470 000',
    'PlayStation 5 сатып аламын 270 000 дейін',
  ];

  Future<void> run([String? text]) async {
    if (text != null) _text.text = text;
    if (_text.text.trim().isEmpty) return;
    FocusScope.of(context).unfocus();
    setState(() { _busy = true; _error = null; });
    try {
      await Api.instance.categories();
      final params = await Api.instance.botParse(_text.text);
      final matches = await Api.instance.botMatches(params);
      setState(() { _params = params; _matches = matches; });
    } catch (e) {
      setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final top = MediaQuery.paddingOf(context).top;
    return CustomScrollView(slivers: [
      SliverToBoxAdapter(
        child: Container(
          padding: EdgeInsets.fromLTRB(20, top + 20, 20, 24),
          decoration: const BoxDecoration(
            borderRadius: BorderRadius.vertical(bottom: Radius.circular(32)),
            gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
                colors: [AppColors.ink, Color(0xFF1D1A5C)]),
          ),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Row(children: [
              Icon(Icons.smart_toy, color: AppColors.sky2),
              SizedBox(width: 8),
              Text('Умный поиск', style: TextStyle(color: Color(0xFFD8F6FF), fontWeight: FontWeight.w700)),
            ]),
            const SizedBox(height: 12),
            const Text('Опишите, что нужно,\nа бот найдёт',
                style: TextStyle(color: Colors.white, fontSize: 28, height: 1.15, fontWeight: FontWeight.w900)),
            const SizedBox(height: 18),
            TextField(
              controller: _text,
              minLines: 2,
              maxLines: 4,
              decoration: const InputDecoration(hintText: 'Например: куплю 15 ноутбуков ThinkPad до 2,7 млн в Алматы'),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _busy ? null : run,
              icon: _busy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2.5, color: AppColors.ink))
                  : const Icon(Icons.auto_awesome),
              label: const Text('Найти'),
            ),
            const SizedBox(height: 12),
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final e in _examples)
                GlassChip(label: e, fontSize: 12, onTap: () => run(e)),
            ]),
          ]),
        ),
      ),
      if (_error != null) SliverToBoxAdapter(child: ErrorView(error: _error!, onRetry: run)),
      if (_params != null) SliverToBoxAdapter(child: _ParamsCard(_params!)),
      if (_matches != null) ...[
        SliverToBoxAdapter(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 20, 16, 8),
            child: Text('Совпадения: ${_matches!.length}', style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
          ),
        ),
        if (_matches!.isEmpty)
          const SliverToBoxAdapter(
            child: EmptyView(icon: Icons.search, title: 'Пока ничего',
                text: 'Включите слежение: бот пришлёт уведомление, когда появится подходящее объявление.'),
          ),
        SliverList.builder(
          itemCount: _matches!.length,
          itemBuilder: (context, i) => _MatchCard(_matches![i], index: i),
        ),
      ],
      const SliverToBoxAdapter(child: SizedBox(height: 40)),
    ]);
  }
}

class _ParamsCard extends StatelessWidget {
  const _ParamsCard(this.p);
  final Map<String, dynamic> p;

  @override
  Widget build(BuildContext context) {
    final cat = p['category'] == null ? null : Api.instance.categoryBySlug(p['category']);
    final budget = p['budget_max'] == null ? 'не указан' : 'до ${money(num.parse('${p['budget_max']}'))}';
    final items = [
      ('Категория', cat?.name ?? 'не определена'),
      ('Количество', '${p['quantity']} шт.'),
      ('Бюджет', budget),
      ('Город', p['city'] ?? 'весь Казахстан'),
    ];
    return Container(
      margin: const EdgeInsets.fromLTRB(16, 16, 16, 0),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(22)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Бот понял так', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
        const SizedBox(height: 4),
        const Text('Проверьте параметры перед запуском слежения.', style: TextStyle(color: AppColors.muted)),
        const SizedBox(height: 12),
        GridView.count(
          crossAxisCount: 2,
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          childAspectRatio: 2.6,
          mainAxisSpacing: 8,
          crossAxisSpacing: 8,
          children: [
            for (final (k, v) in items)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                decoration: BoxDecoration(color: AppColors.bg, borderRadius: BorderRadius.circular(14)),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisAlignment: MainAxisAlignment.center, children: [
                  Text(k, style: const TextStyle(fontSize: 12, color: AppColors.muted)),
                  Text(v, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w800)),
                ]),
              ),
          ],
        ),
        const SizedBox(height: 12),
        FilledButton.tonalIcon(
          icon: const Icon(Icons.notifications_active_outlined),
          label: const Text('Следить и уведомлять о новых'),
          onPressed: () async {
            final messenger = ScaffoldMessenger.of(context);
            try {
              final t = await Api.instance.createTask(p);
              if (context.mounted) {
                Navigator.push(context, MaterialPageRoute(builder: (_) => TaskScreen(task: t)));
              }
            } on ApiException catch (e) {
              messenger.showSnackBar(SnackBar(content: Text(e.message)));
            }
          },
        ),
      ]),
    );
  }
}

class _MatchCard extends StatelessWidget {
  const _MatchCard(this.m, {required this.index});
  final Match m;
  final int index;

  @override
  Widget build(BuildContext context) {
    final color = matchColors[m.type] ?? AppColors.gray;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: Duration(milliseconds: 450 + index * 90),
      curve: Curves.easeOutCubic,
      builder: (context, t, child) => Opacity(opacity: t, child: Transform.translate(offset: Offset(0, 24 * (1 - t)), child: child)),
      child: Container(
        margin: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(22),
          border: Border(left: BorderSide(color: color, width: 5)),
        ),
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(matchLabels[m.type] ?? m.type, style: TextStyle(color: color, fontWeight: FontWeight.w800, fontSize: 16))),
            SizedBox(
              width: 60,
              child: TweenAnimationBuilder<double>(
                tween: Tween(begin: 0, end: m.confidence),
                duration: const Duration(milliseconds: 900),
                builder: (_, v, __) => LinearProgressIndicator(
                  value: v, color: color, backgroundColor: AppColors.bg, minHeight: 6, borderRadius: BorderRadius.circular(3)),
              ),
            ),
            const SizedBox(width: 8),
            Text('${(m.confidence * 100).round()}%', style: const TextStyle(color: AppColors.muted, fontWeight: FontWeight.w700)),
          ]),
          const SizedBox(height: 6),
          Text(m.reason, style: const TextStyle(color: AppColors.muted)),
          const SizedBox(height: 10),
          for (final x in m.listings)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Material(
                color: AppColors.bg,
                borderRadius: BorderRadius.circular(14),
                child: InkWell(
                  borderRadius: BorderRadius.circular(14),
                  onTap: () => openListing(context, x),
                  child: Padding(
                    padding: const EdgeInsets.all(8),
                    child: Row(children: [
                      SizedBox(width: 60, height: 46, child: ListingThumb(listing: x, radius: 10, iconSize: 22)),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text(x.title, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700)),
                          Text('${x.city} · ${x.quantity} шт. · ${money(x.price)}${x.quantity > 1 ? ' за шт.' : ''}',
                              style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                        ]),
                      ),
                    ]),
                  ),
                ),
              ),
            ),
          const Divider(color: AppColors.line),
          Row(children: [
            Text('${m.totalQuantity} шт.', style: const TextStyle(color: AppColors.muted)),
            const Spacer(),
            Text('Итого ${money(m.totalPrice)}', style: const TextStyle(fontWeight: FontWeight.w800)),
          ]),
        ]),
      ),
    );
  }
}
