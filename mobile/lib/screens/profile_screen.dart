import 'package:flutter/material.dart';

import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import 'login_screen.dart';
import 'access_screen.dart';
import 'chat_screen.dart';
import 'favorites_screen.dart';
import 'notifications_screen.dart';
import 'tasks_screen.dart';
import 'my_listings_screen.dart';

class ProfileScreen extends StatelessWidget {
  const ProfileScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<Account?>(
      valueListenable: Api.instance.account,
      builder: (context, account, _) {
        if (account == null) {
          return Center(
            child: EmptyView(
              icon: Icons.person_outline,
              title: 'Войдите в аккаунт',
              text: 'Чтобы подавать объявления, писать продавцам и получать уведомления от бота.',
              action: FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size(200, 50)),
                onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const LoginScreen())),
                child: const Text('Войти по номеру'),
              ),
            ),
          );
        }
        return _ProfileView(account: account);
      },
    );
  }
}

class _ProfileView extends StatefulWidget {
  const _ProfileView({required this.account});
  final Account account;

  @override
  State<_ProfileView> createState() => _ProfileViewState();
}

class _ProfileViewState extends State<_ProfileView> {
  late final _name = TextEditingController(text: widget.account.name);
  late String _city = widget.account.city;

  Future<void> _save() async {
    try {
      await Api.instance.updateProfile(name: _name.text.trim(), city: _city);
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Сохранено')));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
    }
  }

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.account;
    final masked = '${a.phone.substring(0, 5)} ••• •• ${a.phone.substring(a.phone.length - 2)}';
    return SafeArea(
      child: ListView(padding: const EdgeInsets.all(20), children: [
        Center(
          child: CircleAvatar(
            radius: 44,
            backgroundColor: AppColors.sky,
            child: Text(a.name.isEmpty ? 'П' : a.name[0], style: const TextStyle(color: Colors.white, fontSize: 34, fontWeight: FontWeight.w800)),
          ),
        ),
        const SizedBox(height: 12),
        Text(a.name.isEmpty ? 'Новый пользователь' : a.name,
            textAlign: TextAlign.center, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
        Text('$masked · ${a.city}', textAlign: TextAlign.center, style: const TextStyle(color: AppColors.muted)),
        const SizedBox(height: 16),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const MyListingsScreen())),
          icon: const Icon(Icons.inventory_2_outlined),
          label: const Text('Мои объявления'),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const ChatsScreen())),
          icon: const Icon(Icons.chat_bubble_outline),
          label: const Text('Сообщения'),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const FavoritesScreen())),
          icon: const Icon(Icons.favorite_border),
          label: const Text('Избранное'),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const TasksScreen())),
          icon: const Icon(Icons.smart_toy_outlined),
          label: const Text('Мои поиски'),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const AccessScreen())),
          icon: const Icon(Icons.workspace_premium_outlined),
          label: const Text('Доступ и платежи'),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const NotificationsScreen())),
          icon: const Icon(Icons.notifications_none),
          label: const Text('Уведомления'),
        ),
        const SizedBox(height: 16),
        TextField(controller: _name, maxLength: 60, decoration: const InputDecoration(labelText: 'Имя')),
        FutureBuilder(
          future: Api.instance.cities(),
          builder: (context, snap) => DropdownButtonFormField<String>(
            initialValue: _city,
            decoration: const InputDecoration(labelText: 'Город'),
            items: [for (final c in snap.data ?? [_city]) DropdownMenuItem(value: c, child: Text(c))],
            onChanged: (v) => setState(() => _city = v ?? _city),
          ),
        ),
        const SizedBox(height: 16),
        FilledButton(onPressed: _save, child: const Text('Сохранить')),
        const SizedBox(height: 8),
        OutlinedButton(
          style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(50), shape: const StadiumBorder()),
          onPressed: Api.instance.logout,
          child: const Text('Выйти'),
        ),
      ]),
    );
  }
}
