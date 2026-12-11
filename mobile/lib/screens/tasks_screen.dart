import 'package:flutter/material.dart';

import '../api.dart';
import '../theme.dart';
import '../widgets.dart';

const _labels = {'full': 'полное', 'aggregate': 'совокупное', 'partial': 'частичное', 'undetermined': 'неопределённое'};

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
      appBar: AppBar(title: const Text('Мои поиски')),
      body: FutureBuilder<List<SearchTask>>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final list = snap.data!;
          if (list.isEmpty) {
            return const EmptyView(icon: Icons.smart_toy_outlined, title: 'Заданий пока нет',
                text: 'Опишите в умном поиске, что ищете, и нажмите «Следить».');
          }
          return RefreshIndicator(
            onRefresh: () async => setState(() => _future = Api.instance.tasks()),
            child: ListView(children: [
              for (final t in list)
                ListTile(
                  leading: Icon(Icons.circle, size: 12,
                      color: t.active && !t.pausedNoAccess ? Colors.green : AppColors.muted),
                  title: Text(t.name, maxLines: 2, overflow: TextOverflow.ellipsis),
                  subtitle: Text('${t.results} совпад. · ${t.pausedNoAccess ? 'нет доступа' : t.active ? 'ищет' : 'на паузе'}'),
                  onTap: () async {
                    await Navigator.push(context, MaterialPageRoute(builder: (_) => TaskScreen(task: t)));
                    setState(() => _future = Api.instance.tasks());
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

  void _reload() => setState(() => _future = Api.instance.taskResults(_task.id));

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(_task.name, overflow: TextOverflow.ellipsis), actions: [
        IconButton(
          tooltip: _task.active ? 'Пауза' : 'Возобновить',
          icon: Icon(_task.active ? Icons.pause : Icons.play_arrow),
          onPressed: () async {
            final t = await Api.instance.setTaskActive(_task.id, !_task.active);
            setState(() => _task = t);
          },
        ),
        IconButton(
          tooltip: 'Удалить',
          icon: const Icon(Icons.delete_outline),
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
              const Padding(
                padding: EdgeInsets.all(16),
                child: Text('Поиск приостановлен: платный доступ закончился. Задание и результаты сохранены.'),
              ),
            if (list.isEmpty)
              const EmptyView(icon: Icons.search, title: 'Пока ничего',
                  text: 'Бот пришлёт уведомление, когда появится подходящее объявление.'),
            for (final r in list)
              ListTile(
                leading: SizedBox(width: 56, height: 56, child: ListingThumb(listing: r.listing)),
                title: Text(r.listing.title, maxLines: 2, overflow: TextOverflow.ellipsis),
                subtitle: Text('${money(r.listing.price)} · ${r.isNew ? 'новое · ' : ''}${_labels[r.matchType] ?? r.matchType}'),
                trailing: IconButton(
                  tooltip: 'Скрыть из всех поисков',
                  icon: const Icon(Icons.visibility_off_outlined),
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
