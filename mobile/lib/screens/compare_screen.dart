import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';

/// Listings picked for comparison in this app session (up to five).
final compareIds = ValueNotifier<List<String>>([]);

class CompareButton extends StatelessWidget {
  const CompareButton({super.key, required this.listing});
  final Listing listing;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<List<String>>(
      valueListenable: compareIds,
      builder: (context, ids, _) {
        final on = ids.contains(listing.id);
        return Row(children: [
          Expanded(
            child: OutlinedButton.icon(
              icon: Icon(on ? LucideIcons.squareCheck : LucideIcons.square),
              label: Text(on ? tr('В сравнении') : tr('Сравнить')),
              onPressed: () {
                if (on) {
                  compareIds.value = [...ids]..remove(listing.id);
                } else if (ids.length >= 5) {
                  ScaffoldMessenger.of(context)
                      .showSnackBar(SnackBar(content: Text(tr('Сравнить можно до пяти объявлений'))));
                } else {
                  compareIds.value = [...ids, listing.id];
                }
              },
            ),
          ),
          if (ids.length >= 2) ...[
            const SizedBox(width: 8),
            FilledButton(
              onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const CompareScreen())),
              child: Text('${tr('Открыть')} (${ids.length})'),
            ),
          ],
        ]);
      },
    );
  }
}

class CompareScreen extends StatelessWidget {
  const CompareScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Сравнение')), actions: [
        TextButton(
          onPressed: () {
            compareIds.value = [];
            Navigator.pop(context);
          },
          child: Text(tr('Очистить')),
        ),
      ]),
      body: FutureBuilder<Map<String, dynamic>>(
        future: Api.instance.compare(compareIds.value),
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final cols = (snap.data!['columns'] as List).cast<Map<String, dynamic>>();
          final rows = (snap.data!['rows'] as List).cast<Map<String, dynamic>>();
          return SingleChildScrollView(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tr('Только то, что указали продавцы. Лучший вариант система не выбирает.'),
                  style: TextStyle(color: AppColors.muted)),
              const SizedBox(height: 8),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: DataTable(
                  columns: [
                    const DataColumn(label: Text('')),
                    for (final c in cols)
                      DataColumn(
                        label: SizedBox(
                          width: 140,
                          child: Text(
                            '${c['listing']['title']}${c['cheapest'] == true ? tr('\n(самая низкая цена)') : ''}',
                            maxLines: 3,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                        ),
                      ),
                  ],
                  dataRowMaxHeight: 64,
                  rows: [
                    for (final r in rows)
                      DataRow(
                        color: r['differs'] == true ? WidgetStatePropertyAll(AppColors.accent.withValues(alpha: .05)) : null,
                        cells: [
                          DataCell(Text('${r['label']}', style: TextStyle(color: AppColors.muted))),
                          for (final v in r['values'] as List) DataCell(Text('$v')),
                        ],
                      ),
                  ],
                ),
              ),
            ]),
          );
        },
      ),
    );
  }
}
