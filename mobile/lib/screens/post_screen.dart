import 'package:flutter/material.dart';

import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import 'login_screen.dart';

class PostScreen extends StatefulWidget {
  const PostScreen({super.key});

  @override
  State<PostScreen> createState() => _PostScreenState();
}

class _PostScreenState extends State<PostScreen> {
  final _form = GlobalKey<FormState>();
  final _title = TextEditingController();
  final _price = TextEditingController();
  final _qty = TextEditingController(text: '1');
  final _desc = TextEditingController();
  final _exchange = TextEditingController();
  String _direction = 'sale', _condition = 'used';
  String? _category, _city;
  bool _busy = false;
  late final Future<(List<Category>, List<String>)> _refs =
      Future.wait([Api.instance.categories(), Api.instance.cities()]).then((r) => (r[0] as List<Category>, r[1] as List<String>));

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _ensureLogin());
  }

  Future<void> _ensureLogin() async {
    if (Api.instance.account.value != null) return;
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => const LoginScreen()));
    if (ok != true && mounted) Navigator.pop(context);
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() => _busy = true);
    try {
      final listing = await Api.instance.createListing({
        'direction': _direction,
        'title': _title.text.trim(),
        'description': _desc.text.trim(),
        'category': _category,
        'price': _price.text.replaceAll(' ', '').isEmpty ? '0' : _price.text.replaceAll(' ', ''),
        'quantity': int.tryParse(_qty.text) ?? 1,
        'condition': _condition,
        'city': _city,
        if (_direction == 'exchange') 'exchange_for': _exchange.text.trim(),
      });
      if (!mounted) return;
      Navigator.pop(context);
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Объявление опубликовано')));
      openListing(context, listing);
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    for (final c in [_title, _price, _qty, _desc, _exchange]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Новое объявление')),
      body: FutureBuilder(
        future: _refs,
        builder: (context, snap) {
          if (snap.hasError) return ErrorView(error: snap.error!, onRetry: () => setState(() {}));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final (cats, cities) = snap.data!;
          _city ??= Api.instance.account.value?.city ?? cities.first;
          return Form(
            key: _form,
            child: ListView(padding: const EdgeInsets.all(16), children: [
              SegmentedButton<String>(
                segments: const [
                  ButtonSegment(value: 'sale', label: Text('Продать'), icon: Icon(Icons.sell_outlined)),
                  ButtonSegment(value: 'buy', label: Text('Купить'), icon: Icon(Icons.shopping_bag_outlined)),
                  ButtonSegment(value: 'exchange', label: Text('Обмен'), icon: Icon(Icons.swap_horiz)),
                ],
                selected: {_direction},
                onSelectionChanged: (s) => setState(() => _direction = s.first),
              ),
              const SizedBox(height: 16),
              TextFormField(
                controller: _title,
                maxLength: 120,
                decoration: const InputDecoration(labelText: 'Название', hintText: 'Например, iPhone 15 Pro 256 ГБ'),
                validator: (v) => (v ?? '').trim().length < 3 ? 'Минимум 3 символа' : null,
              ),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _category,
                decoration: const InputDecoration(labelText: 'Категория'),
                items: [for (final c in cats) DropdownMenuItem(value: c.slug, child: Text('${c.parent != null ? '— ' : ''}${c.name}'))],
                onChanged: (v) => setState(() => _category = v),
                validator: (v) => v == null ? 'Выберите категорию' : null,
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _city,
                decoration: const InputDecoration(labelText: 'Город'),
                items: [for (final c in cities) DropdownMenuItem(value: c, child: Text(c))],
                onChanged: (v) => setState(() => _city = v),
              ),
              const SizedBox(height: 12),
              Row(children: [
                Expanded(
                  flex: 2,
                  child: TextFormField(
                    controller: _price,
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(
                      labelText: switch (_direction) { 'buy' => 'Бюджет до, ₸', 'exchange' => 'Доплата, ₸', _ => 'Цена, ₸' },
                      hintText: '0 — бесплатно',
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextFormField(
                    controller: _qty,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Кол-во'),
                    validator: (v) => (int.tryParse(v ?? '') ?? 0) < 1 ? 'От 1' : null,
                  ),
                ),
              ]),
              AnimatedSize(
                duration: const Duration(milliseconds: 250),
                child: _direction == 'exchange'
                    ? Padding(
                        padding: const EdgeInsets.only(top: 12),
                        child: TextFormField(
                          controller: _exchange,
                          decoration: const InputDecoration(labelText: 'Что хотите взамен'),
                        ),
                      )
                    : const SizedBox(width: double.infinity),
              ),
              const SizedBox(height: 12),
              SegmentedButton<String>(
                segments: const [ButtonSegment(value: 'used', label: Text('Б/у')), ButtonSegment(value: 'new', label: Text('Новое'))],
                selected: {_condition},
                onSelectionChanged: (s) => setState(() => _condition = s.first),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _desc,
                minLines: 4,
                maxLines: 8,
                maxLength: 4000,
                decoration: const InputDecoration(labelText: 'Описание', alignLabelWithHint: true),
              ),
              Container(
                padding: const EdgeInsets.all(20),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: AppColors.line, width: 2),
                ),
                child: const Column(children: [
                  Icon(Icons.add_a_photo_outlined, color: AppColors.sky, size: 30),
                  SizedBox(height: 6),
                  Text('Добавить фото', style: TextStyle(fontWeight: FontWeight.w700)),
                  Text('Появится вместе с хранилищем медиа', style: TextStyle(color: AppColors.muted, fontSize: 12)),
                ]),
              ),
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _busy ? null : _submit,
                child: _busy ? const CircularProgressIndicator() : const Text('Опубликовать'),
              ),
              const SizedBox(height: 24),
            ]),
          );
        },
      ),
    );
  }
}
