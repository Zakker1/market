import '../i18n.dart';
import 'dart:async';

import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../theme.dart';

/// All dialogs of the signed-in person, newest first.
class ChatsScreen extends StatefulWidget {
  const ChatsScreen({super.key});

  @override
  State<ChatsScreen> createState() => _ChatsScreenState();
}

class _ChatsScreenState extends State<ChatsScreen> {
  late Future<List<Conversation>> _future = Api.instance.chats();

  Future<void> _reload() async {
    setState(() { _future = Api.instance.chats(); });
    await _future;
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('Сообщения'))),
      body: FutureBuilder<List<Conversation>>(
        future: _future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final items = snap.data!;
          if (items.isEmpty) {
            return Center(
              child: Padding(
                padding: EdgeInsets.all(32),
                child: Text(tr('Пока нет переписки. Откройте объявление и нажмите «Написать продавцу».'),
                    textAlign: TextAlign.center),
              ),
            );
          }
          return RefreshIndicator(
            onRefresh: _reload,
            child: ListView.separated(
              itemCount: items.length,
              separatorBuilder: (_, _) => const Divider(height: 1),
              itemBuilder: (context, i) {
                final c = items[i];
                return ListTile(
                  leading: CircleAvatar(
                    backgroundColor: AppColors.accent,
                    foregroundColor: AppColors.onAccent,
                    child: Text(c.otherName.isEmpty ? '?' : c.otherName[0]),
                  ),
                  title: Text(c.otherName, style: const TextStyle(fontWeight: FontWeight.w700)),
                  subtitle: Text('${c.listingTitle}\n${c.lastMessage.isEmpty ? tr('Нет сообщений') : c.lastMessage}',
                      maxLines: 2, overflow: TextOverflow.ellipsis),
                  isThreeLine: true,
                  trailing: c.unread > 0
                      ? Badge(label: Text('${c.unread}'))
                      : Text(c.lastMessageAt == null ? '' : shortDate(c.lastMessageAt!),
                          style: TextStyle(fontSize: 12, color: AppColors.muted)),
                  onTap: () async {
                    await Navigator.push(context, MaterialPageRoute(builder: (_) => ChatScreen(id: c.id)));
                    _reload();
                  },
                );
              },
            ),
          );
        },
      ),
    );
  }
}

/// One dialog. New messages are fetched every 4 seconds while the screen is open.
class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key, required this.id});
  final int id;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final _messages = <ChatMessage>[];
  final _text = TextEditingController();
  final _scroll = ScrollController();
  Conversation? _conv;
  Timer? _timer;
  bool _sending = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _poll();
    _timer = Timer.periodic(const Duration(seconds: 4), (_) => _poll());
  }

  @override
  void dispose() {
    _timer?.cancel();
    _text.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _poll() async {
    try {
      final after = _messages.isEmpty ? 0 : _messages.last.id;
      final (conv, fresh) = await Api.instance.chatThread(widget.id, after: after);
      if (!mounted) return;
      setState(() {
        _conv = conv;
        _messages.addAll(fresh.where((m) => _messages.every((x) => x.id != m.id)));
        _error = null;
      });
      if (fresh.isNotEmpty) _toEnd();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {/* offline: the next tick retries */}
  }

  void _toEnd() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) _scroll.jumpTo(_scroll.position.maxScrollExtent);
      });

  Future<void> _send() async {
    final text = _text.text.trim();
    if (text.isEmpty || _sending) return;
    setState(() => _sending = true);
    try {
      await Api.instance.sendMessage(widget.id, text);
      _text.clear();
      await _poll();
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _toggleBlock() async {
    final conv = _conv;
    if (conv == null) return;
    final c = await Api.instance.blockChat(widget.id, !conv.blockedByMe);
    if (mounted) setState(() => _conv = c);
  }

  @override
  Widget build(BuildContext context) {
    final c = _conv;
    final closed = c != null && (c.blockedByMe || c.blockedMe);
    return Scaffold(
      appBar: AppBar(
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(c?.otherName ?? '', style: const TextStyle(fontWeight: FontWeight.w700)),
          if (c != null)
            Text('${c.listingTitle}${c.listingPrice == null ? '' : ' · ${money(c.listingPrice!)}'}',
                style: TextStyle(fontSize: 12, color: AppColors.muted), overflow: TextOverflow.ellipsis),
        ]),
        actions: [
          if (c != null)
            PopupMenuButton<String>(
              onSelected: (_) => _toggleBlock(),
              itemBuilder: (_) => [
                PopupMenuItem(value: 'block', child: Text(c.blockedByMe ? tr('Разблокировать') : tr('Заблокировать'))),
              ],
            ),
        ],
      ),
      body: Column(children: [
        Container(
          width: double.infinity,
          color: AppColors.amberTint,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          child: Text(tr('Не переводите деньги продавцу напрямую и не переходите по ссылкам на оплату. Платите только кнопкой «Купить» в объявлении: продавец получит деньги, когда вы получите товар.'), style: TextStyle(fontSize: 12, color: AppColors.amber)),
        ),
        if (_error != null) Padding(padding: const EdgeInsets.all(8), child: Text(_error!)),
        Expanded(
          child: ListView.builder(
            controller: _scroll,
            padding: const EdgeInsets.all(12),
            itemCount: _messages.length,
            itemBuilder: (context, i) => _Bubble(_messages[i]),
          ),
        ),
        if (closed)
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text(c.blockedByMe ? tr('Вы заблокировали собеседника.') : tr('Собеседник ограничил переписку.'),
                style: TextStyle(color: AppColors.muted)),
          )
        else
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 4, 12, 8),
              child: Row(children: [
                Expanded(
                  child: TextField(
                    controller: _text,
                    minLines: 1,
                    maxLines: 5,
                    maxLength: 2000,
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _send(),
                    decoration: InputDecoration(hintText: tr('Сообщение'), counterText: ''),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  tooltip: tr('Отправить'),
                  onPressed: _sending ? null : _send,
                  icon: const Icon(LucideIcons.send),
                ),
              ]),
            ),
          ),
      ]),
    );
  }
}

class _Bubble extends StatelessWidget {
  const _Bubble(this.m);
  final ChatMessage m;

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: m.mine ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * .78),
        decoration: BoxDecoration(
          color: m.mine ? AppColors.strong : AppColors.card,
          borderRadius: BorderRadius.circular(16),
          border: m.warning
              ? Border.all(color: AppColors.amber, width: 2)
              : m.body.startsWith('Предлагаю цену: ') ? Border.all(color: AppColors.sun, width: 2) : null,
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
          Text(m.body, style: TextStyle(color: m.mine ? AppColors.onStrong : AppColors.text)),
          if (m.warning)
            Padding(
              padding: EdgeInsets.only(top: 4),
              child: Text(tr('Похоже на просьбу о предоплате. Будьте осторожны.'),
                  style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: AppColors.amber)),
            ),
          const SizedBox(height: 2),
          Text(shortDate(m.createdAt) + (m.mine && m.readAt != null ? tr(' · прочитано') : ''),
              style: TextStyle(fontSize: 11, color: m.mine ? AppColors.onStrong.withValues(alpha: .75) : AppColors.muted)),
        ]),
      ),
    );
  }
}

/// Opens (or creates) the dialog about a listing; asks to sign in first.
Future<void> openChatAbout(BuildContext context, Listing x, {String text = ''}) async {
  if (Api.instance.account.value == null) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('Войдите, чтобы написать'))));
    return;
  }
  try {
    final conv = await Api.instance.startChat(x.id, text: text);
    if (!context.mounted) return;
    await Navigator.push(context, MaterialPageRoute(builder: (_) => ChatScreen(id: conv.id)));
  } on ApiException catch (e) {
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
  }
}
