import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';
import '../widgets.dart';

Map<String, String> get _labels => {'full': tr('полное'), 'aggregate': tr('совокупное'), 'partial': tr('частичное'), 'undetermined': tr('неопределённое')};

/// Saved bot searches that keep looking for new listings in the background.
class TasksScreen extends StatefulWidget {
  const TasksScreen({super.key});

  @override
  State<TasksScreen> createState() => _TasksScreenState();
}

class _TasksScreenState extends State<TasksScreen> {
  late Future<List<SearchTask>> _future = Api.instance.tasks();

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Мои поиски'))),
      body: FutureBuilder<List<SearchTask>>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final list = snap.data!;
          if (list.isEmpty) {
            return EmptyView(icon: LucideIcons.bot, title: tr('Заданий пока нет'),
                text: tr('Опишите в умном поиске, что ищете, и нажмите «Следить».'));
          }
          return RefreshIndicator(
            onRefresh: () async => setState(() { _future = Api.instance.tasks(); }),
            child: ListView(children: [
              for (final t in list)
                ListTile(
                  leading: Icon(LucideIcons.circle, size: 12,
                      color: t.active && !t.pausedNoAccess ? AppColors.green : AppColors.muted),
                  title: Text(t.name, maxLines: 2, overflow: TextOverflow.ellipsis),
                  subtitle: Text('${t.results} ${tr('совпад.')} · ${t.pausedNoAccess ? tr('нет доступа') : t.active ? tr('ищет') : tr('на паузе')}'),
                  onTap: () async {
                    await Navigator.push(context, MaterialPageRoute(builder: (_) => TaskScreen(task: t)));
                    setState(() { _future = Api.instance.tasks(); });
                  },
                ),
            ]),
          );
        },
      ),
    );
  }
}

class TaskScreen extends StatefulWidget {
  const TaskScreen({super.key, required this.task});
  final SearchTask task;

  @override
  State<TaskScreen> createState() => _TaskScreenState();
}

class _TaskScreenState extends State<TaskScreen> {
  late SearchTask _task = widget.task;
  late Future<List<TaskResult>> _future = Api.instance.taskResults(_task.id);

  void _reload() => setState(() { _future = Api.instance.taskResults(_task.id); });

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(_task.name, overflow: TextOverflow.ellipsis), actions: [
        IconButton(
          tooltip: _task.active ? tr('Пауза') : tr('Возобновить'),
          icon: Icon(_task.active ? LucideIcons.pause : LucideIcons.play),
          onPressed: () async {
            final t = await Api.instance.setTaskActive(_task.id, !_task.active);
            setState(() => _task = t);
          },
        ),
        IconButton(
          tooltip: tr('Удалить'),
          icon: const Icon(LucideIcons.trash2),
          onPressed: () async {
            await Api.instance.deleteTask(_task.id);
            if (context.mounted) Navigator.pop(context);
          },
        ),
      ]),
      body: FutureBuilder<List<TaskResult>>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final list = snap.data!;
          return ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
            if (_task.pausedNoAccess)
              Padding(
                padding: EdgeInsets.all(16),
                child: Text(tr('Поиск приостановлен: платный доступ закончился. Задание и результаты сохранены.')),
              ),
            if (list.isEmpty)
              EmptyView(icon: LucideIcons.search, title: tr('Пока ничего'),
                  text: tr('Бот пришлёт уведомление, когда появится подходящее объявление.')),
            for (final r in list)
              ListTile(
                leading: SizedBox(width: 56, height: 56, child: ListingThumb(listing: r.listing)),
                title: Text(r.listing.title, maxLines: 2, overflow: TextOverflow.ellipsis),
                subtitle: Text('${money(r.listing.price)} · ${r.isNew ? tr('новое · ') : ''}${_labels[r.matchType] ?? r.matchType}'),
                trailing: IconButton(
                  tooltip: tr('Скрыть из всех поисков'),
                  icon: const Icon(LucideIcons.eyeOff),
                  onPressed: () async {
                    await Api.instance.hideFromSearches(r.listing.id);
                    _reload();
                  },
                ),
                onTap: () => openListing(context, r.listing),
              ),
          ]);
        },
      ),
    );
  }
}
