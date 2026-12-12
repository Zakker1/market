import 'package:flutter/foundation.dart' show Uint8List;
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../i18n.dart';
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
  final _photos = <(String, Uint8List)>[];
  static const _maxPhotos = 10;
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

  Future<void> _pickPhotos() async {
    // Resize on the device first: uploads stay small on mobile networks.
    final files = await ImagePicker().pickMultiImage(maxWidth: 2000, maxHeight: 2000, imageQuality: 85,
        limit: _maxPhotos - _photos.length);
    final picked = <(String, Uint8List)>[];
    for (final f in files.take(_maxPhotos - _photos.length)) {
      picked.add((f.name, await f.readAsBytes()));
    }
    if (mounted) setState(() => _photos.addAll(picked));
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
      var result = listing;
      var failed = 0;
      for (final (name, bytes) in _photos) {
        try {
          result = await Api.instance.uploadPhoto(listing.id, bytes, name);
        } on ApiException {
          failed++;
        }
      }
      if (!mounted) return;
      Navigator.pop(context);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text(failed == 0 ? tr('Объявление опубликовано') : trf('Опубликовано, но {n} фото не подошли', {'n': failed}))));
      openListing(context, result);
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
      appBar: AppBar(title: Text(tr('Новое объявление'))),
      body: FutureBuilder(
        future: _refs,
        builder: (context, snap) {
          if (snap.hasError) return ErrorView(error: snap.error!, onRetry: () => setState(() {}));
          if (!snap.hasData) return Center(child: CircularProgressIndicator());
          final (cats, cities) = snap.data!;
          _city ??= Api.instance.account.value?.city ?? cities.first;
          return Form(
            key: _form,
            child: ListView(padding: EdgeInsets.all(16), children: [
              SegmentedButton<String>(
                segments: [
                  ButtonSegment(value: 'sale', label: Text(tr('Продать')), icon: Icon(Icons.sell_outlined)),
                  ButtonSegment(value: 'buy', label: Text(tr('Купить')), icon: Icon(Icons.shopping_bag_outlined)),
                  ButtonSegment(value: 'exchange', label: Text(tr('Обмен')), icon: Icon(Icons.swap_horiz)),
                ],
                selected: {_direction},
                onSelectionChanged: (s) => setState(() => _direction = s.first),
              ),
              const SizedBox(height: 16),
              TextFormField(
                controller: _title,
                maxLength: 120,
                decoration: InputDecoration(labelText: tr('Название'), hintText: tr('Например, iPhone 15 Pro 256 ГБ')),
                validator: (v) => (v ?? '').trim().length < 3 ? tr('Минимум 3 символа') : null,
              ),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: _category,
                decoration: InputDecoration(labelText: tr('Категория')),
                items: [for (final c in cats) DropdownMenuItem(value: c.slug, child: Text('${c.parent != null ? '— ' : ''}${c.name}'))],
                onChanged: (v) => setState(() => _category = v),
                validator: (v) => v == null ? tr('Выберите категорию') : null,
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _city,
                decoration: InputDecoration(labelText: tr('Город')),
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
                      labelText: switch (_direction) { 'buy' => tr('Бюджет до, ₸'), 'exchange' => tr('Доплата, ₸'), _ => tr('Цена, ₸') },
                      hintText: tr('0 — бесплатно'),
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextFormField(
                    controller: _qty,
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(labelText: tr('Кол-во')),
                    validator: (v) => (int.tryParse(v ?? '') ?? 0) < 1 ? tr('От 1') : null,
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
                          decoration: InputDecoration(labelText: tr('Что хотите взамен')),
                        ),
                      )
                    : const SizedBox(width: double.infinity),
              ),
              const SizedBox(height: 12),
              SegmentedButton<String>(
                segments: [ButtonSegment(value: 'used', label: Text(tr('Б/у'))), ButtonSegment(value: 'new', label: Text(tr('Новое')))],
                selected: {_condition},
                onSelectionChanged: (s) => setState(() => _condition = s.first),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _desc,
                minLines: 4,
                maxLines: 8,
                maxLength: 4000,
                decoration: InputDecoration(labelText: tr('Описание'), alignLabelWithHint: true),
              ),
              InkWell(
                borderRadius: BorderRadius.circular(18),
                onTap: _busy || _photos.length >= _maxPhotos ? null : _pickPhotos,
                child: Container(
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(18),
                    border: Border.all(color: AppColors.line, width: 2),
                  ),
                  child: Column(children: [
                    const Icon(Icons.add_a_photo_outlined, color: AppColors.sky, size: 30),
                    const SizedBox(height: 6),
                    Text(tr('Добавить фото'), style: TextStyle(fontWeight: FontWeight.w700)),
                    Text(trf('{a} из {b}', {'a': _photos.length, 'b': _maxPhotos}), style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                    if (_photos.isNotEmpty) ...[
                      const SizedBox(height: 12),
                      Wrap(spacing: 8, runSpacing: 8, alignment: WrapAlignment.center, children: [
                        for (var i = 0; i < _photos.length; i++)
                          Stack(children: [
                            ClipRRect(
                              borderRadius: BorderRadius.circular(12),
                              child: Image.memory(_photos[i].$2, width: 72, height: 72, fit: BoxFit.cover),
                            ),
                            Positioned(
                              right: 2,
                              top: 2,
                              child: GestureDetector(
                                onTap: () => setState(() => _photos.removeAt(i)),
                                child: const CircleAvatar(radius: 11, backgroundColor: Colors.black54,
                                    child: Icon(Icons.close, size: 14, color: Colors.white)),
                              ),
                            ),
                          ]),
                      ]),
                    ],
                  ]),
                ),
              ),
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _busy ? null : _submit,
                child: _busy ? const CircularProgressIndicator() : Text(tr('Опубликовать')),
              ),
              const SizedBox(height: 24),
            ]),
          );
        },
      ),
    );
  }
}
