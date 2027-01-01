import 'package:flutter/foundation.dart' show Uint8List;
import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';
import 'package:image_picker/image_picker.dart';

import '../i18n.dart';
import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import 'login_screen.dart';

/// A new listing, or with [editing] the owner's own one: its values, photos and video are already in the form.
class PostScreen extends StatefulWidget {
  const PostScreen({super.key, this.editing});
  final Listing? editing;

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
  String? _category, _city, _district;
  bool _busy = false, _delivery = false;
  final _attrs = <String, String>{}; // characteristics of the category: they become catalogue filters
  Future<FilterSpec>? _spec;

  void _refreshSpec() => _spec = _category == null && _city == null
      ? null
      : Api.instance.filterSpec(category: _category, city: _city);
  final _photos = <(String, Uint8List)>[];
  final _kept = <Photo>[]; // photos already in the edited listing
  bool _keepVideo = false;
  static const _maxPhotos = 10;
  int get _free => _maxPhotos - _photos.length - _kept.length;
  (String, Uint8List)? _video;
  int _fill = 0; // bumps after «Заполнить по фото», so the fields show the new values
  String? _draftNote;
  late final Future<(List<Category>, List<String>)> _refs =
      Future.wait([Api.instance.categories(), Api.instance.cities()]).then((r) => (r[0] as List<Category>, r[1] as List<String>));

  @override
  void initState() {
    super.initState();
    final x = widget.editing;
    if (x != null) {
      _title.text = x.title;
      _price.text = x.price.toStringAsFixed(0);
      _qty.text = '${x.quantity}';
      _desc.text = x.description;
      _exchange.text = x.exchangeFor ?? '';
      _direction = x.direction;
      _condition = x.condition;
      _category = x.category;
      _city = x.city;
      _district = x.district;
      _delivery = x.delivery;
      _attrs.addAll(x.attributes);
      _kept.addAll(x.photos);
      _keepVideo = x.videoUrl != null;
      _refreshSpec();
    }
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
        limit: _free);
    final picked = <(String, Uint8List)>[];
    for (final f in files.take(_free)) {
      picked.add((f.name, await f.readAsBytes()));
    }
    if (mounted) setState(() => _photos.addAll(picked));
  }

  /// «Заполнить по фото»: a draft from the first photo; only empty fields are filled, the seller checks it all.
  Future<void> _describe() async {
    if (_photos.isEmpty) return;
    setState(() {
      _busy = true;
      _draftNote = tr('Смотрим на фото…');
    });
    try {
      final d = await Api.instance.describePhoto(_photos.first.$2, _photos.first.$1);
      setState(() {
        if (_title.text.trim().isEmpty) _title.text = d.title;
        if (_desc.text.trim().isEmpty) _desc.text = d.description;
        if (_category == null && d.category != null && Api.instance.categoryBySlug(d.category!) != null) {
          _category = d.category;
          _refreshSpec();
        }
        d.attributes.forEach((k, v) => _attrs.putIfAbsent(k, () => v));
        _fill++;
        _draftNote = [
          d.source == 'ai' ? tr('Черновик составлен по фото автоматически.') : tr('Черновик по похожим объявлениям и цвету на фото.'),
          if (d.priceHint != null) '${tr('Похожие продаются примерно за')} ${money(d.priceHint!)}.',
          tr('Проверьте и поправьте: заполнены только пустые поля.'),
        ].join(' ');
      });
    } catch (e) {
      if (mounted) setState(() => _draftNote = e is ApiException ? e.message : tr('Не получилось. Заполните поля вручную.'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pickVideo() async {
    final f = await ImagePicker().pickVideo(source: ImageSource.gallery, maxDuration: const Duration(seconds: 60));
    if (f == null) return;
    final bytes = await f.readAsBytes();
    if (mounted) setState(() => _video = (f.name, bytes));
  }

  /// Saves the changes. The price goes its own way: buyers see its history.
  Future<Listing> _saveEdited(Listing old, Map<String, dynamic> fields) async {
    final api = Api.instance;
    final price = num.tryParse('${fields.remove('price')}'.replaceAll(',', '.'));
    if (price == null || price < 0) throw ApiException(0, tr('Проверьте цену'));
    fields.remove('direction');
    var x = await api.editListing(old.id, fields..['district'] = _district);
    if (price != old.price) x = await api.changePrice(old.id, price);
    for (final p in old.photos) {
      if (!_kept.contains(p)) x = await api.deletePhoto(old.id, p.id);
    }
    if (old.videoUrl != null && !_keepVideo && _video == null) x = await api.deleteVideo(old.id);
    return x;
  }

  Future<void> _submit({bool draft = false}) async {
    if (!_form.currentState!.validate()) return;
    setState(() => _busy = true);
    final old = widget.editing;
    try {
      final fields = <String, dynamic>{
        'direction': _direction,
        'title': _title.text.trim(),
        'description': _desc.text.trim(),
        'category': _category,
        'price': _price.text.replaceAll(' ', '').isEmpty ? '0' : _price.text.replaceAll(' ', ''),
        'quantity': int.tryParse(_qty.text) ?? 1,
        'condition': _condition,
        'city': _city,
        if (_district != null) 'district': _district,
        'delivery': _delivery,
        'attributes': {for (final e in _attrs.entries) if (e.value.trim().isNotEmpty) e.key: e.value.trim()},
        if (_direction == 'exchange') 'exchange_for': _exchange.text.trim(),
      };
      final listing = old != null
          ? await _saveEdited(old, fields)
          : await Api.instance.createListing({...fields, if (draft) 'draft': true});
      var result = listing;
      var failed = 0;
      for (final (name, bytes) in _photos) {
        try {
          result = await Api.instance.uploadPhoto(listing.id, bytes, name);
        } on ApiException {
          failed++;
        }
      }
      var videoFailed = false;
      if (_video != null) {
        try {
          result = await Api.instance.uploadVideo(listing.id, _video!.$2, _video!.$1);
        } on ApiException {
          videoFailed = true;
        }
      }
      if (!mounted) return;
      Navigator.pop(context, result);
      final done = switch (result.status) {
        'draft' => tr('Черновик сохранён'),
        'pending' => tr('Объявление на проверке у модератора'),
        'rejected' => tr('Объявление отклонено: проверьте текст'),
        _ => old != null ? tr('Изменения сохранены') : tr('Объявление опубликовано'),
      };
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text([
        done,
        if (videoFailed) tr('Видео не подошло: до минуты, MP4, MOV или WebM'),
        if (failed > 0) trf('Не подошло фото: {n}', {'n': failed}),
      ].join('. '))));
      if (old == null) openListing(context, result);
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

  Widget _thumb(Widget image, VoidCallback remove) => Stack(children: [
        ClipRRect(borderRadius: BorderRadius.circular(12), child: image),
        Positioned(
          right: 0,
          top: 0,
          // A real button: reachable by TalkBack, VoiceOver and the keyboard, 40 dp to tap
          child: IconButton(
            tooltip: tr('Удалить фото'),
            onPressed: () => setState(remove),
            constraints: const BoxConstraints.tightFor(width: 40, height: 40),
            padding: EdgeInsets.zero,
            icon: const CircleAvatar(radius: 11, backgroundColor: Colors.black54,
                child: Icon(LucideIcons.x, size: 14, color: Colors.white)),
          ),
        ),
      ]);

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(widget.editing == null ? tr('Новое объявление') : tr('Редактировать объявление'))),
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
              if (widget.editing == null) SegmentedButton<String>(
                segments: [
                  ButtonSegment(value: 'sale', label: Text(tr('Продать')), icon: Icon(LucideIcons.tag)),
                  ButtonSegment(value: 'buy', label: Text(tr('Купить')), icon: Icon(LucideIcons.shoppingBag)),
                  ButtonSegment(value: 'exchange', label: Text(tr('Обмен')), icon: Icon(LucideIcons.arrowLeftRight)),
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
                key: ValueKey('cat-$_fill'),
                initialValue: _category,
                decoration: InputDecoration(labelText: tr('Категория')),
                isExpanded: true,
                items: [
                  for (final c in cats)
                    DropdownMenuItem(
                        value: c.slug,
                        child: Text('${c.parent != null ? '— ' : ''}${appLang.value == 'kk' ? c.nameKk : c.name}',
                            overflow: TextOverflow.ellipsis)),
                ],
                onChanged: (v) => setState(() {
                  _category = v;
                  _attrs.clear();
                  _refreshSpec();
                }),
                validator: (v) => v == null ? tr('Выберите категорию') : null,
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _city,
                decoration: InputDecoration(labelText: tr('Город')),
                items: [for (final c in cities) DropdownMenuItem(value: c, child: Text(tr(c)))],
                onChanged: (v) => setState(() {
                  _city = v;
                  _district = null;
                  _refreshSpec();
                }),
              ),
              FutureBuilder<FilterSpec>(
                future: _spec,
                builder: (context, snap) {
                  final sp = snap.data;
                  if (sp == null) return const SizedBox.shrink();
                  return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    if (sp.districts.isNotEmpty) ...[
                      const SizedBox(height: 12),
                      DropdownButtonFormField<String?>(
                        key: ValueKey('district-$_city'),
                        initialValue: _district,
                        decoration: InputDecoration(
                            labelText: tr('Район'), helperText: tr('Необязательно; точный адрес не показываем никому')),
                        items: [
                          DropdownMenuItem(value: null, child: Text(tr('Не указан'))),
                          for (final d in sp.districts) DropdownMenuItem(value: d.value, child: Text(d.label)),
                        ],
                        onChanged: (v) => setState(() => _district = v),
                      ),
                    ],
                    for (final a in sp.attributes) ...[
                      const SizedBox(height: 12),
                      if (a.type == 'select')
                        DropdownButtonFormField<String?>(
                          key: ValueKey('attr-$_category-${a.name}-$_fill'),
                          initialValue: a.options.any((o) => o.value == _attrs[a.name]) ? _attrs[a.name] : null,
                          isExpanded: true,
                          decoration: InputDecoration(labelText: a.label),
                          items: [
                            DropdownMenuItem(value: null, child: Text(tr('Не указано'))),
                            for (final o in a.options) DropdownMenuItem(value: o.value, child: Text(o.label)),
                          ],
                          onChanged: (v) => setState(() => v == null ? _attrs.remove(a.name) : _attrs[a.name] = v),
                        )
                      else
                        TextFormField(
                          key: ValueKey('attr-$_category-${a.name}-$_fill'),
                          initialValue: _attrs[a.name],
                          maxLength: 80,
                          keyboardType: a.type == 'range' ? TextInputType.number : TextInputType.text,
                          decoration: InputDecoration(labelText: a.label, counterText: ''),
                          onChanged: (v) => _attrs[a.name] = v,
                        ),
                      // «Модель» after «Марка»: the make's popular models in one tap, any other can be typed
                      if (a.dependsOn != null && (a.suggest[_attrs[a.dependsOn]] ?? const []).isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Wrap(spacing: 6, runSpacing: 6, children: [
                            for (final m in a.suggest[_attrs[a.dependsOn]]!)
                              ChoiceChip(
                                label: Text(m),
                                selected: _attrs[a.name] == m,
                                onSelected: (_) => setState(() {
                                  _attrs[a.name] = m;
                                  _fill++;
                                }),
                              ),
                          ]),
                        ),
                    ],
                  ]);
                },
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
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(tr('Могу отправить в другой город')),
                value: _delivery,
                onChanged: (v) => setState(() => _delivery = v),
              ),
              const SizedBox(height: 4),
              TextFormField(
                controller: _desc,
                minLines: 4,
                maxLines: 8,
                maxLength: 4000,
                decoration: InputDecoration(labelText: tr('Описание'), alignLabelWithHint: true),
              ),
              InkWell(
                borderRadius: BorderRadius.circular(12),
                onTap: _busy || _free <= 0 ? null : _pickPhotos,
                child: Container(
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: AppColors.line, width: 2),
                  ),
                  child: Column(children: [
                    Icon(LucideIcons.imagePlus, color: AppColors.accent, size: 30),
                    const SizedBox(height: 6),
                    Text(tr('Добавить фото'), style: TextStyle(fontWeight: FontWeight.w700)),
                    Text(trf('{a} из {b}', {'a': _photos.length + _kept.length, 'b': _maxPhotos}), style: TextStyle(color: AppColors.muted, fontSize: 12)),
                    if (_photos.isNotEmpty || _kept.isNotEmpty) ...[
                      const SizedBox(height: 12),
                      Wrap(spacing: 8, runSpacing: 8, alignment: WrapAlignment.center, children: [
                        for (final p in _kept)
                          _thumb(Image.network(p.thumbUrl, width: 72, height: 72, fit: BoxFit.cover), () => _kept.remove(p)),
                        for (var i = 0; i < _photos.length; i++)
                          _thumb(Image.memory(_photos[i].$2, width: 72, height: 72, fit: BoxFit.cover),
                              () => _photos.removeAt(i)),
                      ]),
                    ],
                  ]),
                ),
              ),
              if (_photos.isNotEmpty) ...[
                const SizedBox(height: 10),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _describe,
                  icon: const Icon(LucideIcons.sparkles),
                  label: Text(tr('Заполнить по фото')),
                ),
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text(_draftNote ?? tr('Подскажем заголовок, категорию и описание по первому фото. Проверьте и поправьте перед публикацией.'),
                      style: TextStyle(color: AppColors.muted, fontSize: 12)),
                ),
              ],
              const SizedBox(height: 12),
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(LucideIcons.video, color: AppColors.accent),
                title: Text(_video?.$1 ?? (_keepVideo ? tr('Видео в объявлении') : tr('Добавить видео')), maxLines: 1, overflow: TextOverflow.ellipsis),
                subtitle: Text(tr('Необязательно, до минуты: MP4, MOV или WebM')),
                trailing: _video == null && !_keepVideo
                    ? null
                    : IconButton(tooltip: tr('Удалить видео'), icon: const Icon(LucideIcons.x),
                        onPressed: () => setState(() => _video != null ? _video = null : _keepVideo = false)),
                onTap: _busy ? null : _pickVideo,
              ),
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _busy ? null : _submit,
                child: _busy ? const CircularProgressIndicator() : Text(widget.editing == null ? tr('Опубликовать') : tr('Сохранить')),
              ),
              if (widget.editing == null) ...[
                const SizedBox(height: 10),
                OutlinedButton(onPressed: _busy ? null : () => _submit(draft: true), child: Text(tr('Сохранить черновик'))),
              ] else
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(tr('Если поменять название, описание или категорию, объявление проверится снова.'),
                      textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted, fontSize: 12)),
                ),
              const SizedBox(height: 24),
            ]),
          );
        },
      ),
    );
  }
}
