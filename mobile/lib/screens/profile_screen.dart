import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../app_lock.dart';
import '../theme.dart';
import '../widgets.dart';
import 'login_screen.dart';
import 'access_screen.dart';
import 'orders_screen.dart';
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
          return ListView(padding: const EdgeInsets.fromLTRB(16, 80, 16, 32), children: [
            EmptyView(
              icon: LucideIcons.userRound,
              title: tr('Войдите в аккаунт'),
              text: tr('Чтобы подавать объявления, писать продавцам и получать уведомления от бота.'),
              action: FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size(200, 50)),
                onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const LoginScreen())),
                child: Text(tr('Войти по номеру')),
              ),
            ),
            const SizedBox(height: 16),
            FilledButton.tonalIcon(
              onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const FavoritesScreen())),
              icon: const Icon(LucideIcons.heart),
              label: Text(tr('Избранное на этом устройстве')),
            ),
            const SizedBox(height: 16),
            const AppearanceSettings(),
          ]);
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
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('Сохранено'))));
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
            backgroundColor: AppColors.accent,
            child: Text(a.name.isEmpty ? tr('П') : a.name[0], style: TextStyle(color: AppColors.onAccent, fontSize: 34, fontWeight: FontWeight.w700)),
          ),
        ),
        const SizedBox(height: 12),
        Text(a.name.isEmpty ? tr('Новый пользователь') : a.name,
            textAlign: TextAlign.center, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w700)),
        Text('$masked · ${a.city}', textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted)),
        const SizedBox(height: 12),
        VerifiedSellerCard(accountId: a.id),
        const SizedBox(height: 12),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const MyListingsScreen())),
          icon: const Icon(LucideIcons.package),
          label: Text(tr('Мои объявления')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const ChatsScreen())),
          icon: const Icon(LucideIcons.messageCircle),
          label: Text(tr('Сообщения')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const FavoritesScreen())),
          icon: const Icon(LucideIcons.heart),
          label: Text(tr('Избранное')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const TasksScreen())),
          icon: const Icon(LucideIcons.bot),
          label: Text(tr('Мои поиски')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => showFeedbackDialog(context),
          icon: const Icon(LucideIcons.messageSquareWarning),
          label: Text(tr('Обратная связь')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const OrdersScreen())),
          icon: const Icon(LucideIcons.package),
          label: Text(tr('Покупки и продажи')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const AccessScreen())),
          icon: const Icon(LucideIcons.badgeCheck),
          label: Text(tr('Доступ и платежи')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const NotificationsScreen())),
          icon: const Icon(LucideIcons.bell),
          label: Text(tr('Уведомления')),
        ),
        const SizedBox(height: 16),
        TextField(controller: _name, maxLength: 60, decoration: InputDecoration(labelText: tr('Имя'))),
        FutureBuilder(
          future: Api.instance.cities(),
          builder: (context, snap) => DropdownButtonFormField<String>(
            initialValue: _city,
            decoration: InputDecoration(labelText: tr('Город')),
            items: [for (final c in snap.data ?? [_city]) DropdownMenuItem(value: c, child: Text(c))],
            onChanged: (v) => setState(() => _city = v ?? _city),
          ),
        ),
        const SizedBox(height: 16),
        FilledButton(onPressed: _save, child: Text(tr('Сохранить'))),
        const SizedBox(height: 16),
        const LockSettings(),
        const SizedBox(height: 8),
        const AppearanceSettings(),
        const SizedBox(height: 8),
        OutlinedButton(
          style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(50)),
          onPressed: Api.instance.logout,
          child: Text(tr('Выйти')),
        ),
      ]),
    );
  }
}


/// «Проверенный продавец»: free badge for a phone confirmed by SMS (done at sign-in) and an IIN confirmed via eGov.
/// Only the date and the result are kept; the IIN, the name and the address are never stored.
class VerifiedSellerCard extends StatefulWidget {
  const VerifiedSellerCard({super.key, required this.accountId});
  final String accountId;

  @override
  State<VerifiedSellerCard> createState() => _VerifiedSellerCardState();
}

class _VerifiedSellerCardState extends State<VerifiedSellerCard> {
  late Future<(bool, List<IdentityCheck>)> _future = _load();
  bool _busy = false;

  Future<(bool, List<IdentityCheck>)> _load() async {
    final p = await Api.instance.seller(widget.accountId);
    return (p.verifiedSeller, await Api.instance.identityChecks());
  }

  Future<void> _start() async {
    setState(() => _busy = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final c = await Api.instance.startIdentity('egov');
      if (!mounted || c.status != 'pending') return;
      final iin = TextEditingController();
      final ok = await showModalBottomSheet<bool>(
        context: context,
        isScrollControlled: true,
        showDragHandle: true,
        builder: (d) => Padding(
          padding: EdgeInsets.fromLTRB(20, 0, 20, 20 + MediaQuery.of(d).viewInsets.bottom),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(tr('Подтверждение через eGov Mobile'), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
            const SizedBox(height: 6),
            Text(tr('Тестовая страница, есть только в разработке. После договора с eGov здесь будет QR для приложения eGov Mobile, а ИИН придёт из подписанного сертификата.'),
                style: TextStyle(color: AppColors.muted, fontSize: 13)),
            const SizedBox(height: 12),
            TextField(
              controller: iin,
              keyboardType: TextInputType.number,
              maxLength: 12,
              decoration: InputDecoration(labelText: tr('ИИН (тест: так его вернёт eGov)')),
            ),
            FilledButton.icon(
              onPressed: () => Navigator.pop(d, true),
              icon: const Icon(LucideIcons.shieldCheck, size: 18),
              label: Text(tr('Подписать в eGov Mobile')),
            ),
            TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('Отказаться'))),
          ]),
        ),
      );
      if (ok == null) return;
      final res = await Api.instance.egovStub(c.id, iin.text.trim(), ok);
      messenger.showSnackBar(SnackBar(
          content: Text(res.status == 'verified' ? tr('Проверенный продавец: телефон и личность подтверждены') : tr(res.note))));
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() { _busy = false; _future = _load(); });
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<(bool, List<IdentityCheck>)>(
        future: _future,
        builder: (context, snap) {
          final verified = snap.data?.$1 ?? false;
          final checks = snap.data?.$2 ?? const <IdentityCheck>[];
          final pending = checks.any((c) => c.status == 'pending' && c.method == 'manual');
          final last = checks.isEmpty ? null : checks.first;
          return Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Row(children: [
                  Icon(LucideIcons.shieldCheck, color: verified ? AppColors.green : AppColors.muted),
                  const SizedBox(width: 8),
                  Expanded(child: Text(tr('Проверенный продавец'), style: const TextStyle(fontWeight: FontWeight.w700))),
                  if (verified) Icon(LucideIcons.check, color: AppColors.green),
                ]),
                const SizedBox(height: 6),
                Text(
                  verified
                      ? tr('Проверенный продавец: телефон и личность подтверждены')
                      : pending
                          ? tr('Заявка на проверке. Мы пришлём уведомление с результатом.')
                          : tr('Бесплатно. Телефон уже подтверждён по SMS, осталось подтвердить ИИН через eGov. Покупатели увидят значок «Проверенный продавец». Сохраняются только способ, дата и результат проверки.'),
                  style: TextStyle(color: AppColors.muted, fontSize: 13),
                ),
                if (!verified && last != null && last.status == 'rejected' && last.note.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 6),
                    child: Text(tr(last.note), style: TextStyle(color: AppColors.amber, fontSize: 13)),
                  ),
                if (!verified && !pending && snap.hasData) ...[
                  const SizedBox(height: 10),
                  FilledButton.tonal(onPressed: _busy ? null : _start, child: Text(tr('Подтвердить через eGov'))),
                ],
              ]),
            ),
          );
        },
      );
}

/// Pilot feedback: idea, bug or complaint goes to the team (POST /feedback).
Future<void> showFeedbackDialog(BuildContext context) async {
  final text = TextEditingController();
  var kind = 'idea';
  final kinds = {'idea': tr('Идея'), 'bug': tr('Ошибка'), 'complaint': tr('Жалоба'), 'other': tr('Другое')};
  final send = await showDialog<bool>(
    context: context,
    builder: (context) => StatefulBuilder(
      builder: (context, setState) => AlertDialog(
        title: Text(tr('Обратная связь')),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          DropdownButton<String>(
            value: kind,
            isExpanded: true,
            items: [for (final e in kinds.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
            onChanged: (v) => setState(() => kind = v ?? kind),
          ),
          TextField(controller: text, maxLines: 5, maxLength: 2000,
              decoration: InputDecoration(hintText: tr('Сообщение'))),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(tr('Отмена'))),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(tr('Отправить'))),
        ],
      ),
    ),
  );
  if (send != true || text.text.trim().length < 3 || !context.mounted) return;
  final platform = Theme.of(context).platform == TargetPlatform.iOS ? 'ios'
      : Theme.of(context).platform == TargetPlatform.android ? 'android' : 'web';
  try {
    await Api.instance.sendFeedback(kind, text.text.trim(), platform);
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('Спасибо! Мы прочитаем каждое сообщение.'))));
    }
  } catch (e) {
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
  }
}

/// Theme (system, light, dark) and interface language.
class AppearanceSettings extends StatelessWidget {
  const AppearanceSettings({super.key});

  @override
  Widget build(BuildContext context) {
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text(tr('Оформление'), style: TextStyle(color: AppColors.muted, fontSize: 13, fontWeight: FontWeight.w600)),
      const SizedBox(height: 6),
      SegmentedButton<ThemeMode>(
        segments: [
          ButtonSegment(value: ThemeMode.system, icon: const Icon(LucideIcons.sunMoon, size: 16), label: Text(tr('Как в системе'))),
          ButtonSegment(value: ThemeMode.light, icon: const Icon(LucideIcons.sun, size: 16), label: Text(tr('Светлая'))),
          ButtonSegment(value: ThemeMode.dark, icon: const Icon(LucideIcons.moon, size: 16), label: Text(tr('Тёмная'))),
        ],
        showSelectedIcon: false,
        selected: {appThemeMode.value},
        onSelectionChanged: (s) => setThemeMode(s.first),
      ),
      const SizedBox(height: 12),
      Text(tr('Язык'), style: TextStyle(color: AppColors.muted, fontSize: 13, fontWeight: FontWeight.w600)),
      const SizedBox(height: 6),
      SegmentedButton<String>(
        segments: [for (final e in appLangs.entries) ButtonSegment(value: e.key, label: Text(e.value))],
        showSelectedIcon: false,
        selected: {appLang.value},
        onSelectionChanged: (s) => setLang(s.first),
      ),
    ]);
  }
}
