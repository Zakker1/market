import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import '../deep_link.dart';
import 'access_screen.dart';
import 'chat_screen.dart';
import 'favorites_screen.dart';
import 'orders_screen.dart';
import 'profile_screen.dart';
import 'tasks_screen.dart';

const _icons = {
  'chat': LucideIcons.messageCircle,
  'moderation': LucideIcons.shieldCheck,
  'listing': LucideIcons.tag,
  'price': LucideIcons.heart,
  'search': LucideIcons.search,
  'order': LucideIcons.package,
};

/// The notification list; opening it marks everything read. The gear opens channel settings.
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  late final Future<List<AppNotification>> _future = _load();

  Future<List<AppNotification>> _load() async {
    final items = await Api.instance.notifications();
    await Api.instance.readNotifications();
    return items;
  }

  void _open(AppNotification n) {
    final path = Uri.parse(n.link).path; // without «#dispute» and the like
    final chat = RegExp(r'^/chats/(\d+)$').firstMatch(path);
    if (chat != null) {
      Navigator.push(context, MaterialPageRoute(builder: (_) => ChatScreen(id: int.parse(chat.group(1)!))));
      return;
    }
    final order = RegExp(r'^/order/(\w+)$').firstMatch(path);
    if (order != null) {
      Navigator.push(context, MaterialPageRoute(builder: (_) => OrderScreen(id: order.group(1)!)));
      return;
    }
    final listing = RegExp(r'^/listing/(\w+)$').firstMatch(path);
    if (listing != null) {
      Api.instance.listing(listing.group(1)!).then((x) {
        if (mounted) openListing(context, x);
      }).catchError((_) {});
      return;
    }
    final screen = switch (path.split('/').elementAtOrNull(1)) {
      'tasks' => const TasksScreen(),
      'favorites' => const FavoritesScreen(),
      'access' => const AccessScreen(),
      'profile' => Scaffold(appBar: AppBar(), body: const ProfileScreen()),
      _ => null,
    };
    final route = screen != null
        ? MaterialPageRoute<void>(builder: (_) => screen)
        : routeForLink(RouteSettings(name: path));
    if (route != null) Navigator.push(context, route);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Уведомления')), actions: [
        IconButton(
          tooltip: tr('Настройки'),
          icon: const Icon(LucideIcons.slidersHorizontal),
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const NotifySettingsScreen())),
        ),
      ]),
      body: FutureBuilder<List<AppNotification>>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final items = snap.data!;
          if (items.isEmpty) {
            return Center(
              child: Padding(
                padding: EdgeInsets.all(32),
                child: Text(tr('Пока ничего нового'), textAlign: TextAlign.center),
              ),
            );
          }
          return ListView.separated(
            itemCount: items.length,
            separatorBuilder: (_, _) => const Divider(height: 1),
            itemBuilder: (context, i) {
              final n = items[i];
              return ListTile(
                tileColor: n.read ? null : AppColors.accentTint,
                leading: Icon(_icons[n.kind] ?? LucideIcons.bell, color: AppColors.accent),
                title: Text(n.title, style: const TextStyle(fontWeight: FontWeight.w700)),
                subtitle: n.body.isEmpty ? null : Text(n.body, maxLines: 2, overflow: TextOverflow.ellipsis),
                trailing: Text(ago(n.createdAt), style: TextStyle(fontSize: 12, color: AppColors.muted)),
                onTap: () => _open(n),
              );
            },
          );
        },
      ),
    );
  }
}

class NotifySettingsScreen extends StatefulWidget {
  const NotifySettingsScreen({super.key});

  @override
  State<NotifySettingsScreen> createState() => _NotifySettingsScreenState();
}

class _NotifySettingsScreenState extends State<NotifySettingsScreen> {
  NotifySettings? _s;
  final _email = TextEditingController();

  @override
  void initState() {
    super.initState();
    Api.instance.notifySettings().then((s) {
      if (!mounted) return;
      setState(() => _s = s);
      _email.text = s.email;
    });
  }

  @override
  void dispose() {
    _email.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final s = _s!..email = _email.text.trim();
    try {
      final saved = await Api.instance.saveNotifySettings(s);
      if (!mounted) return;
      setState(() => _s = saved);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('Настройки сохранены'))));
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = _s;
    return Scaffold(
      appBar: AppBar(title: Text(tr('Куда присылать'))),
      body: s == null
          ? const Center(child: CircularProgressIndicator())
          : ListView(padding: const EdgeInsets.all(16), children: [
              for (final k in s.kinds.entries) ...[
                Text(k.value, style: const TextStyle(fontWeight: FontWeight.w700)),
                Wrap(spacing: 8, children: [
                  for (final c in s.channels.entries)
                    FilterChip(
                      label: Text(c.value),
                      selected: s.prefs[k.key]![c.key]!,
                      onSelected: (v) => setState(() => s.prefs[k.key]![c.key] = v),
                    ),
                ]),
                const SizedBox(height: 12),
              ],
              TextField(
                controller: _email,
                keyboardType: TextInputType.emailAddress,
                decoration: InputDecoration(labelText: tr('Email для писем')),
              ),
              const SizedBox(height: 16),
              FilledButton(onPressed: _save, child: Text(tr('Сохранить'))),
            ]),
    );
  }
}
