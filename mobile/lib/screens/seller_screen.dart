import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';
import '../widgets.dart';

/// Public seller profile: level by sales, rating from three reviews, active listings. No phone.
class SellerScreen extends StatelessWidget {
  const SellerScreen({super.key, required this.accountId});
  final String accountId;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Продавец'))),
      body: FutureBuilder<SellerProfile>(
        future: Api.instance.seller(accountId),
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final p = snap.data!;
          return ListView(padding: const EdgeInsets.all(16), children: [
            Text(p.name, style: heading(24)),
            Text('${p.business ? tr('Бизнес-продавец') : tr('Частное лицо')} · ${p.city}'
                '${p.since != null ? ' · с ${p.since!.year}' : ''}', style: TextStyle(color: AppColors.muted)),
            const SizedBox(height: 12),
            Wrap(spacing: 8, runSpacing: 8, children: [
              if (p.verifiedSeller)
                Chip(
                  avatar: Icon(LucideIcons.shieldCheck, size: 18, color: AppColors.green),
                  label: Text(tr('Проверенный продавец')),
                ),
              if (p.level != null) Chip(avatar: const Icon(LucideIcons.badgeCheck, size: 18), label: Text(p.level!)),
              if (p.sales != null) Chip(label: Text('${tr('Продаж:')} ${p.sales}')),
              Chip(
                avatar: Icon(LucideIcons.star, size: 18, color: AppColors.amber),
                label: Text(p.rating == null ? tr('Рейтинг после трёх оценок') : '${p.rating} · ${p.ratingsCount}'),
              ),
            ]),
            const SizedBox(height: 16),
            Text('${tr('Объявления')} · ${p.active.length}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
            for (final x in p.active)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: SizedBox(width: 56, height: 56, child: ListingThumb(listing: x)),
                title: Text(x.title, maxLines: 2, overflow: TextOverflow.ellipsis),
                subtitle: Text(money(x.price)),
                onTap: () => openListing(context, x),
              ),
            if (p.reviews.isNotEmpty) ...[
              const SizedBox(height: 16),
              Text(tr('Отзывы'), style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
              for (final r in p.reviews)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text('${'★' * r.rating}${'☆' * (5 - r.rating)}  ${r.author}',
                      style: TextStyle(color: AppColors.amber)),
                  subtitle: Text('${r.text}${r.text.isEmpty ? '' : '\n'}✓ ${tr('получено по коду')}'
                      '${r.reply.isEmpty ? '' : '\n${tr('Ответ продавца:')} ${r.reply}'}'),
                ),
            ],
          ]);
        },
      ),
    );
  }
}
