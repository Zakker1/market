import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';

/// SMS login in two steps. Returns true when signed in.
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _phone = TextEditingController(text: '+7 ');
  final _code = TextEditingController();
  String? _sentTo, _error;
  bool _busy = false;

  Future<void> _submit() async {
    setState(() { _busy = true; _error = null; });
    try {
      if (_sentTo == null) {
        final phone = await Api.instance.startLogin(_phone.text);
        setState(() => _sentTo = phone);
      } else {
        await Api.instance.verify(_sentTo!, _code.text.trim());
        if (mounted) Navigator.pop(context, true);
      }
    } on ApiException catch (e) {
      setState(() => _error = e.status == 422 ? tr('Введите номер в формате +7 7XX XXX XX XX') : e.message);
    } catch (e) {
      setState(() => _error = tr('Нет связи с сервером'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _phone.dispose();
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final codeStep = _sentTo != null;
    return Scaffold(
      appBar: AppBar(),
      body: ListView(padding: const EdgeInsets.all(24), children: [
        const Icon(Icons.hexagon_rounded, size: 52, color: AppColors.sky),
        const SizedBox(height: 16),
        Text(codeStep ? tr('Введите код') : tr('Вход и регистрация'),
            style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w900)),
        const SizedBox(height: 6),
        Text(codeStep ? trf('Код отправлен на {to}', {'to': _sentTo}) : tr('Пришлём код в Telegram, WhatsApp или SMS. Пароль не нужен.'),
            style: const TextStyle(color: AppColors.muted)),
        const SizedBox(height: 24),
        AnimatedSwitcher(
          duration: const Duration(milliseconds: 300),
          child: codeStep
              ? TextField(
                  key: const ValueKey('code'),
                  controller: _code,
                  autofocus: true,
                  keyboardType: TextInputType.number,
                  maxLength: 6,
                  textAlign: TextAlign.center,
                  style: const TextStyle(fontSize: 26, letterSpacing: 12, fontWeight: FontWeight.w800),
                  decoration: const InputDecoration(counterText: '', hintText: '••••'),
                  onSubmitted: (_) => _submit(),
                )
              : TextField(
                  key: const ValueKey('phone'),
                  controller: _phone,
                  keyboardType: TextInputType.phone,
                  autofillHints: const [AutofillHints.telephoneNumber],
                  decoration: InputDecoration(labelText: tr('Номер телефона')),
                  onSubmitted: (_) => _submit(),
                ),
        ),
        if (codeStep) ...[
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(color: const Color(0xFFFFF7DC), borderRadius: BorderRadius.circular(12)),
            child: Text(tr('Режим разработки: SMS не отправляется, код 1234'), style: TextStyle(color: Color(0xFF7A5600))),
          ),
          TextButton(onPressed: () => setState(() { _sentTo = null; _code.clear(); }), child: Text(tr('Изменить номер'))),
        ],
        if (_error != null) ...[
          const SizedBox(height: 12),
          Text(_error!, style: const TextStyle(color: Color(0xFFB4233C), fontWeight: FontWeight.w600)),
        ],
        const SizedBox(height: 20),
        FilledButton(
          onPressed: _busy ? null : _submit,
          child: _busy
              ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5))
              : Text(codeStep ? tr('Войти') : tr('Получить код')),
        ),
      ]),
    );
  }
}
