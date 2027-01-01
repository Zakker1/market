import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n.dart';
import 'secure_store.dart';

/// Base URL of the backend API (backend/app/modules).
/// Override with: flutter run --dart-define=API_URL=http://192.168.1.10:8010/api/v1
String get apiUrl {
  const fromEnv = String.fromEnvironment('API_URL');
  if (fromEnv.isNotEmpty) return fromEnv;
  // The Android emulator reaches the host computer at 10.0.2.2.
  if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) return 'http://10.0.2.2:8010/api/v1';
  return 'http://localhost:8010/api/v1';
}

/// Photos stored locally come as "/media/..." paths: they live on the API host.
String mediaUrl(String url) =>
    url.startsWith('http') ? url : Uri.parse(apiUrl).replace(path: url, query: null).toString();

class Photo {
  Photo(this.id, this.url, this.thumbUrl);
  final int id;
  final String url, thumbUrl;
}

class ApiException implements Exception {
  ApiException(this.status, this.message);
  final int status;
  final String message;
  @override
  String toString() => message;
}

num _num(dynamic v) => v is num ? v : num.tryParse('$v') ?? 0;

class PricePoint {
  PricePoint(this.price, this.changedAt);
  final num price;
  final DateTime changedAt;
}

class Listing {
  Listing.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        direction = j['direction'],
        title = j['title'],
        description = j['description'] ?? '',
        category = j['category'],
        price = _num(j['price']),
        quantity = j['quantity'] ?? 1,
        condition = j['condition'] ?? 'used',
        city = j['city'],
        sellerName = j['seller_name'] ?? '',
        sellerType = j['seller_type'] ?? 'private',
        district = j['district'],
        delivery = j['delivery'] ?? false,
        status = j['status'] ?? 'active',
        attributes = Map<String, String>.from(j['attributes'] ?? {}),
        hue = j['hue'] ?? 210,
        createdAt = DateTime.parse(j['created_at']),
        exchangeFor = j['exchange_for'],
        ownerId = j['owner_id'],
        reservedUntil = _date(j['reserved_until']),
        reserveExtended = j['reserve_extended'] ?? false,
        staleStage = j['stale_stage'] ?? 0,
        expiresAt = _date(j['expires_at']),
        photos = [
          for (final p in (j['photos'] as List? ?? []))
            Photo(p['id'], mediaUrl(p['url']), mediaUrl(p['thumb_url'])),
        ],
        videoUrl = j['video_url'] == null ? null : mediaUrl(j['video_url']),
        priceHistory = [
          for (final p in (j['price_history'] as List? ?? []))
            PricePoint(_num(p['price']), DateTime.parse(p['changed_at'])),
        ];

  final String id, direction, title, description, category, condition, city, sellerName, sellerType, status;
  final num price;
  final int quantity, hue;
  final Map<String, String> attributes;
  final DateTime createdAt;
  final String? exchangeFor, district;
  final bool delivery;
  final List<PricePoint> priceHistory;
  final List<Photo> photos;
  final String? videoUrl; // one short clip, shown after the photos
  final String? ownerId;
  final DateTime? reservedUntil, expiresAt;
  final bool reserveExtended;
  final int staleStage; // 30 and 45 days without an answer: reminded, 60: shown lower

  bool get priceDropped => priceHistory.length > 1 && priceHistory.last.price < priceHistory.first.price;
}

/// A card of «Для вас»: why it is there comes from the person's own views and hearts, never from payment.
class FeedItem {
  FeedItem.fromJson(Map<String, dynamic> j)
      : listing = Listing.fromJson(j['listing']),
        reason = j['reason'] ?? 'fresh',
        category = j['category'],
        samePrice = j['same_price'] ?? false;
  final Listing listing;
  final String reason; // view | fav | fresh
  final String? category;
  final bool samePrice;
}

/// «Заполнить по фото»: a draft the seller checks; only empty fields are filled.
class PhotoDraft {
  PhotoDraft.fromJson(Map<String, dynamic> j)
      : title = j['title'] ?? '',
        description = j['description'] ?? '',
        category = j['category'],
        attributes = Map<String, String>.from(j['attributes'] ?? {}),
        priceHint = j['price_hint'],
        source = j['source'] ?? 'local';
  final String title, description, source;
  final String? category;
  final Map<String, String> attributes;
  final int? priceHint;
}

class Category {
  Category.fromJson(Map<String, dynamic> j)
      : slug = j['slug'],
        name = j['name'],
        nameKk = j['name_kk'],
        icon = j['icon'],
        parent = j['parent'];
  final String slug, name, nameKk, icon;
  final String? parent;
}

/// One option of a filter: the stored value (Russian) and its label in the interface language.
class FilterOption {
  FilterOption.fromJson(Map<String, dynamic> j)
      : value = j['value'],
        label = j['label'];
  final String value, label;
}

/// A characteristic of a category as a filter: `select` (any of the options), `range` (from–to) or `text`.
class FilterAttr {
  FilterAttr.fromJson(Map<String, dynamic> j)
      : name = j['name'],
        label = j['label'],
        type = j['type'],
        options = [for (final o in j['options'] as List) FilterOption.fromJson(o)],
        dependsOn = j['depends_on'] as String?,
        filter = j['filter'] as bool? ?? true,
        suggest = {
          for (final e in ((j['suggest'] as Map?) ?? const {}).entries)
            e.key as String: List<String>.from(e.value as List)
        };
  final String name, label, type;
  final List<FilterOption> options;

  /// false: only entered in the listing form (VIN), not offered as a catalogue filter.
  final bool filter;

  /// «Модель» after «Марка»: suggested values per value of [dependsOn] (free text stays allowed).
  final String? dependsOn;
  final Map<String, List<String>> suggest;
}

/// What the catalogue can be filtered by for a category and city (GET /search/filters).
class FilterSpec {
  FilterSpec.fromJson(Map<String, dynamic> j)
      : attributes = [for (final a in j['attributes'] as List) FilterAttr.fromJson(a)],
        districts = _opts(j['districts']),
        sorts = _opts(j['sorts']),
        posted = _opts(j['posted']),
        conditions = _opts(j['conditions']),
        sellerTypes = _opts(j['seller_types']),
        stay = j['stay'] == true;
  static List<FilterOption> _opts(dynamic l) => [for (final o in (l as List? ?? const [])) FilterOption.fromJson(o)];
  final List<FilterAttr> attributes;
  final List<FilterOption> districts, sorts, posted, conditions, sellerTypes;

  /// Daily rentals can be listed here: the panel offers check-in and check-out dates.
  final bool stay;
}

String isoDay(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

class RentalCalendar {
  RentalCalendar.fromJson(Map<String, dynamic> j)
      : daily = j['daily'] == true,
        price = double.tryParse('${j['price']}') ?? 0,
        busy = {for (final d in (j['busy'] as List? ?? const [])) '$d'},
        maxNights = j['max_nights'] as int? ?? 60,
        beds = j['beds'] as int? ?? 0;
  final bool daily;
  final double price;
  final Set<String> busy;
  final int maxNights, beds;
}

class MortgagePreset {
  MortgagePreset.fromJson(Map<String, dynamic> j)
      : name = j['name'],
        note = j['note'] ?? '',
        rate = (j['rate'] as num).toDouble(),
        down = (j['down'] as num).toDouble(),
        years = j['years'] as int;
  final String name, note;
  final double rate, down;
  final int years;
}

/// Monthly annuity payment; the same formula as core/realty.py.
double mortgageMonthly(double loan, double rate, int years) {
  final n = years * 12, r = rate / 1200;
  if (n <= 0) return 0;
  if (r == 0) return loan / n;
  var p = 1.0;
  for (var i = 0; i < n; i++) {
    p *= 1 + r;
  }
  return loan * r / (1 - 1 / p);
}

/// Everything chosen in the filter panel besides the text, category and direction.
class SearchFilters {
  String? city, district, condition, sellerType, posted, priceMin, priceMax;
  DateTime? checkIn, checkOut; // daily rental: free for every night between
  bool withPhoto = false, delivery = false;
  final attrs = <String, Set<String>>{}; // select: any of the values
  final ranges = <String, (String, String)>{}; // from, to
  final texts = <String, String>{}; // free text: contains

  void clearAttributes() {
    attrs.clear();
    ranges.clear();
    texts.clear();
    checkIn = checkOut = null;
  }

  /// How many filters are on: shown as a badge on the filter button.
  int get count => [city, district, condition, sellerType, posted].where((x) => x != null).length +
      ((priceMin ?? '').isNotEmpty || (priceMax ?? '').isNotEmpty ? 1 : 0) +
      (withPhoto ? 1 : 0) + (delivery ? 1 : 0) + (checkIn != null && checkOut != null ? 1 : 0) +
      attrs.values.where((v) => v.isNotEmpty).length +
      ranges.values.where((r) => r.$1.isNotEmpty || r.$2.isNotEmpty).length +
      texts.values.where((t) => t.trim().isNotEmpty).length;

  Map<String, dynamic> toQuery() => {
        if (city != null) 'city': city,
        if (city != null && district != null) 'district': district,
        if (condition != null) 'condition': condition,
        if (sellerType != null) 'seller_type': sellerType,
        if (posted != null) 'posted': posted,
        if ((priceMin ?? '').isNotEmpty) 'price_min': priceMin!.replaceAll(' ', ''),
        if ((priceMax ?? '').isNotEmpty) 'price_max': priceMax!.replaceAll(' ', ''),
        if (withPhoto) 'with_photo': 'true',
        if (delivery) 'delivery': 'true',
        if (checkIn != null && checkOut != null) 'check_in': isoDay(checkIn!),
        if (checkIn != null && checkOut != null) 'check_out': isoDay(checkOut!),
        'attr': [
          for (final e in attrs.entries) for (final v in e.value) '${e.key}:$v',
          for (final e in texts.entries) if (e.value.trim().isNotEmpty) '${e.key}:${e.value.trim()}',
        ],
        'range': [
          for (final e in ranges.entries)
            if (e.value.$1.isNotEmpty || e.value.$2.isNotEmpty)
              '${e.key}:${e.value.$1.replaceAll(' ', '')}-${e.value.$2.replaceAll(' ', '')}',
        ],
      };
}

class Match {
  Match.fromJson(Map<String, dynamic> j)
      : type = j['type'],
        listings = [for (final x in j['listings']) Listing.fromJson(x)],
        totalQuantity = j['total_quantity'],
        totalPrice = _num(j['total_price']),
        reason = j['reason'],
        confidence = _num(j['confidence']).toDouble(),
        take = [for (final n in (j['take'] as List? ?? const [])) n as int],
        unitPrice = _num(j['unit_price'] ?? 0);
  final String type, reason;
  final List<Listing> listings;
  final int totalQuantity;
  final num totalPrice, unitPrice;
  final List<int> take;
  final double confidence;
}

class Account {
  Account.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        phone = j['phone'],
        name = j['name'] ?? '',
        city = j['city'] ?? 'Алматы';
  final String id, phone, name, city;
}

class Conversation {
  Conversation.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        listingId = j['listing_id'],
        listingTitle = j['listing_title'] ?? '',
        listingPrice = j['listing_price'] == null ? null : num.parse('${j['listing_price']}'),
        otherName = j['other_name'] ?? tr('Пользователь'),
        lastMessage = j['last_message'] ?? '',
        lastMessageAt = _date(j['last_message_at']),
        unread = j['unread'] ?? 0,
        blockedByMe = j['blocked_by_me'] ?? false,
        blockedMe = j['blocked_me'] ?? false;
  final int id, unread;
  final String listingId, listingTitle, otherName, lastMessage;
  final num? listingPrice;
  final DateTime? lastMessageAt;
  final bool blockedByMe, blockedMe;
}

class ChatMessage {
  ChatMessage.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        body = j['body'],
        mine = j['mine'] ?? false,
        warning = j['warning'] ?? false,
        createdAt = DateTime.parse(j['created_at']),
        readAt = _date(j['read_at']);
  final int id;
  final String body;
  final bool mine, warning;
  final DateTime createdAt;
  final DateTime? readAt;
}

class AppNotification {
  AppNotification.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        kind = j['kind'],
        title = j['title'],
        body = j['body'] ?? '',
        link = j['link'] ?? '',
        createdAt = DateTime.parse(j['created_at']),
        read = j['read_at'] != null;
  final int id;
  final String kind, title, body, link;
  final DateTime createdAt;
  final bool read;
}

class NotifySettings {
  NotifySettings.fromJson(Map<String, dynamic> j)
      : prefs = {
          for (final e in (j['prefs'] as Map).entries)
            e.key as String: Map<String, bool>.from(e.value as Map),
        },
        email = j['email'] ?? '',
        kinds = Map<String, String>.from(j['kinds']),
        channels = Map<String, String>.from(j['channels']);
  final Map<String, Map<String, bool>> prefs;
  String email;
  final Map<String, String> kinds, channels;
}

class Favorite {
  Favorite.fromJson(Map<String, dynamic> j)
      : listing = Listing.fromJson(j['listing']),
        priceAtAdd = num.parse('${j['price_at_add']}'),
        watch = j['watch'] ?? false;

  /// A heart kept on the device by a signed-out person (USER-001).
  Favorite.guest(this.listing)
      : priceAtAdd = listing.price,
        watch = false;
  final Listing listing;
  final num priceAtAdd;
  final bool watch;
}

class PaymentPlan {
  PaymentPlan.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'],
        price = j['price'],
        kind = j['kind'] ?? 'access',
        daily = j['daily'];
  final String id, name, kind;
  final int price;
  final int? daily; // seller package: publications a day
}

class Payment {
  Payment.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'],
        amount = j['amount'],
        status = j['status'],
        createdAt = DateTime.parse(j['created_at']),
        periodEnd = _date(j['period_end']);
  final String id, name, status;
  final int amount;
  final DateTime createdAt;
  final DateTime? periodEnd;
}

class Order {
  Order.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        listingId = j['listing_id'],
        title = j['title'] ?? '',
        amount = j['amount'] ?? 0,
        method = j['method'] ?? 'button',
        mode = j['mode'] ?? 'meet',
        status = j['status'] ?? 'awaiting',
        statusName = j['status_name'] ?? '',
        role = j['role'] ?? 'buyer',
        buyerPhone = j['buyer_phone'] ?? '',
        tracking = j['tracking'] ?? '',
        note = j['note'] ?? '',
        paymentId = j['payment_id'],
        createdAt = DateTime.parse(j['created_at']),
        paidAt = _date(j['paid_at']),
        shippedAt = _date(j['shipped_at']),
        completedAt = _date(j['completed_at']),
        actions = [for (final a in (j['actions'] as List? ?? [])) a as String],
        canReview = j['can_review'] ?? false,
        reviewRating = j['review_rating'],
        disputeId = j['dispute_id'],
        delivery = j['delivery'] == null ? null : OrderDelivery.fromJson(j['delivery']);
  final OrderDelivery? delivery; // a delivery company is connected and the parcel goes by it
  final String id, listingId, title, method, mode, status, statusName, role, buyerPhone, tracking, note;
  final bool canReview; // the buyer closed the order with the receipt code
  final int? reviewRating, disputeId;
  final String? paymentId;
  final int amount;
  final DateTime createdAt;
  final DateTime? paidAt, shippedAt, completedAt;
  final List<String> actions;
  bool get remote => mode == 'remote';
  bool get isSeller => role == 'seller';
}

/// The delivery company inside an order: the buyer picks an office, the seller makes the request.
class OrderDelivery {
  OrderDelivery.fromJson(Map<String, dynamic> j)
      : company = j['company'] ?? '',
        canChoose = j['can_choose'] ?? false,
        canSend = j['can_send'] ?? false,
        city = j['city'] ?? '',
        point = j['point'] ?? '',
        cost = j['cost'] ?? 0,
        registered = j['registered'] ?? false,
        status = j['status'] ?? '';
  final String company, city, point, status;
  final bool canChoose, canSend, registered;
  final int cost;
}

class DeliveryPoint {
  DeliveryPoint.fromJson(Map<String, dynamic> j)
      : code = j['code'],
        address = j['address'] ?? '',
        hours = j['hours'] ?? '';
  final String code, address, hours;
}

class DeliveryPoints {
  DeliveryPoints.fromJson(Map<String, dynamic> j)
      : city = j['city'] ?? '',
        cost = j['cost'] ?? 0,
        daysMin = j['days_min'] ?? 0,
        daysMax = j['days_max'] ?? 0,
        points = [for (final p in (j['points'] as List? ?? [])) DeliveryPoint.fromJson(p)];
  final String city;
  final int cost, daysMin, daysMax;
  final List<DeliveryPoint> points;
}

class DisputeMessage {
  DisputeMessage.fromJson(Map<String, dynamic> j)
      : role = j['role'],
        text = j['text'] ?? '',
        at = DateTime.parse(j['at']);
  final String role, text; // role: buyer | seller | moderator
  final DateTime at;
}

/// «Проблема с заказом»: the money stays frozen until a moderator decides.
class Dispute {
  Dispute.fromJson(Map<String, dynamic> j)
      : reasonName = j['reason_name'] ?? '',
        status = j['status'],
        statusName = j['status_name'] ?? '',
        decision = j['decision'] ?? '',
        decisionName = j['decision_name'] ?? '',
        decisionNote = j['decision_note'] ?? '',
        refundAmount = j['refund_amount'] ?? 0,
        role = j['role'] ?? 'buyer',
        canWrite = j['can_write'] ?? false,
        canWithdraw = j['can_withdraw'] ?? false,
        messages = [for (final m in (j['messages'] as List? ?? [])) DisputeMessage.fromJson(m)];
  final String reasonName, status, statusName, decision, decisionName, decisionNote, role;
  final int refundAmount;
  final bool canWrite, canWithdraw;
  final List<DisputeMessage> messages;
  bool get live => status == 'open' || status == 'answered';
}

class IdentityCheck {
  IdentityCheck.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        method = j['method'],
        status = j['status'],
        note = j['note'] ?? '',
        provider = j['provider'] ?? '';
  final String id, method, status, note, provider; // provider: stub (development) | sigex (a real signature)
}

class SellerReview {
  SellerReview.fromJson(Map<String, dynamic> j)
      : rating = j['rating'],
        text = j['text'] ?? '',
        author = j['author_name'] ?? '',
        reply = j['reply'] ?? '',
        createdAt = DateTime.parse(j['created_at']);
  final int rating;
  final String text, author, reply;
  final DateTime createdAt;
}

class SellerProfile {
  SellerProfile.fromJson(Map<String, dynamic> j)
      : name = j['name'],
        city = j['city'],
        business = j['seller_type'] == 'business',
        verifiedSeller = j['verified_seller'] ?? false,
        since = _date(j['since']),
        level = j['level'],
        sales = j['sales'],
        confirmedSales = j['confirmed_sales'] ?? 0,
        rating = (j['rating'] as num?)?.toDouble(),
        ratingsCount = j['ratings_count'] ?? 0,
        reviews = [for (final r in j['reviews']) SellerReview.fromJson(r)],
        active = [for (final x in j['active']) Listing.fromJson(x)],
        replyTime = j['reply_time'],
        seen = j['seen'];
  final String name, city;
  final String? replyTime;
  final String? seen; // «Был в сети сегодня»: the day only // «Обычно отвечает в течение часа»; null while there are fewer than three dialogs
  final bool business;
  final bool verifiedSeller; // «Проверенный продавец»: phone by SMS + identity via eGov, free
  final DateTime? since;
  final String? level;
  final int? sales;
  final int confirmedSales, ratingsCount;
  final double? rating;
  final List<SellerReview> reviews;
  final List<Listing> active;
}

class SearchTask {
  SearchTask.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'],
        active = j['active'],
        pausedNoAccess = j['paused_no_access'] ?? false,
        results = j['results'] ?? 0,
        lastRunAt = _date(j['last_run_at']);
  final int id, results;
  final String name;
  final bool active, pausedNoAccess;
  final DateTime? lastRunAt;
}

class TaskResult {
  TaskResult.fromJson(Map<String, dynamic> j)
      : listing = Listing.fromJson(j['listing']),
        matchType = j['match_type'],
        isNew = j['is_new'] ?? false;
  final Listing listing;
  final String matchType;
  final bool isNew;
}

/// Thin client over the REST API. The session token is kept in secure storage (Keychain / Keystore).
class Api {
  Api._();
  static final instance = Api._();

  String? _token;
  final ValueNotifier<Account?> account = ValueNotifier(null);

  /// Catalogue as a grid or a list; kept on the device.
  final ValueNotifier<bool> listView = ValueNotifier(false);

  Future<void> loadListView() async =>
      listView.value = (await SharedPreferences.getInstance()).getBool('list_view') ?? false;

  Future<void> setListView(bool on) async {
    listView.value = on;
    await (await SharedPreferences.getInstance()).setBool('list_view', on);
  }
  List<Category>? _categories;
  List<String>? _cities;

  Future<void> restore() async {
    _token = await SecureStore.instance.read('token');
    if (_token != null) {
      try {
        account.value = Account.fromJson(await _send('GET', '/profile/me'));
        await mergeGuestFavorites();
      } catch (_) {
        await logout();
      }
    }
    unawaited(loadHearts()); // the start of the app does not wait for the hearts
  }

  Future<dynamic> _send(String method, String path, {Object? body, Map<String, dynamic>? query}) async {
    final uri = Uri.parse('$apiUrl$path').replace(queryParameters: query);
    final headers = {
      'Content-Type': 'application/json',
      'Accept-Language': appLang.value, // the reason of a refusal comes in the language of the app
      if (_token != null) 'Authorization': 'Bearer $_token',
    };
    final req = http.Request(method, uri)..headers.addAll(headers);
    if (body != null) req.body = jsonEncode(body);
    final res = await http.Response.fromStream(await req.send().timeout(const Duration(seconds: 10)));
    final data = res.body.isEmpty ? null : jsonDecode(utf8.decode(res.bodyBytes));
    if (res.statusCode >= 400) {
      final detail = data is Map ? data['detail'] : null;
      throw ApiException(res.statusCode, detail is String ? detail : '${tr('Ошибка')} ${res.statusCode}');
    }
    return data;
  }

  Future<List<Listing>> search({
    String? q, String? direction, String? category, String? city, String sort = 'new', SearchFilters? filters,
  }) async {
    final query = <String, dynamic>{
      if (q != null && q.isNotEmpty) 'q': q,
      'direction': ?direction,
      'category': ?category,
      'city': ?city,
      ...?filters?.toQuery(),
      'sort': sort,
    };
    final list = await _send('GET', '/search', query: query) as List;
    return [for (final x in list) Listing.fromJson(x)];
  }

  final _specs = <String, FilterSpec>{};

  /// Filter panel for a category and city, labels in the current interface language.
  Future<FilterSpec> filterSpec({String? category, String? city}) async {
    final key = '${appLang.value}|$category|$city';
    return _specs[key] ??= FilterSpec.fromJson(Map<String, dynamic>.from(await _send('GET', '/search/filters', query: {
      'category': ?category,
      'city': ?city,
      'lang': appLang.value,
    })));
  }

  Future<Listing> listing(String id) async => Listing.fromJson(await _send('GET', '/listings/$id'));

  Future<List<Category>> categories() async {
    final list = await _send('GET', '/catalog/categories') as List;
    return _categories ??= [for (final x in list) Category.fromJson(x)];
  }

  Category? categoryBySlug(String slug) => _categories?.where((c) => c.slug == slug).firstOrNull;

  Future<List<String>> cities() async =>
      _cities ??= List<String>.from(await _send('GET', '/catalog/cities') as List);

  Future<Map<String, dynamic>> botParse(String text) async =>
      Map<String, dynamic>.from(await _send('POST', '/bot/parse', body: {'text': text}));

  Future<List<Match>> botMatches(Map<String, dynamic> params) async {
    final list = await _send('POST', '/bot/matches', body: params) as List;
    return [for (final x in list) Match.fromJson(x)];
  }

  Future<String> startLogin(String phone) async =>
      (await _send('POST', '/auth/start', body: {'phone': phone}))['phone'];

  Future<void> verify(String phone, String code) async {
    final data = await _send('POST', '/auth/verify', body: {'phone': phone, 'code': code});
    _token = data['token'];
    account.value = Account.fromJson(data['account']);
    await SecureStore.instance.write('token', _token!);
    await mergeGuestFavorites();
    await loadHearts();
  }

  /// Every heart in the app reads this set, so a card, the listing and «Избранное» always agree.
  final hearts = ValueNotifier<Set<String>>(const {});

  Future<void> loadHearts() async {
    try {
      hearts.value = _token == null ? (await guestFavoriteIds()).toSet() : await favoriteIds();
    } catch (_) {} // offline: the hearts stay as they were
  }

  /// The heart on a card: saved in the account, or on the device before sign-in. Returns whether it is now on.
  Future<bool> toggleHeart(String id) async {
    if (_token == null) return toggleGuestFavorite(id);
    if (hearts.value.contains(id)) {
      await removeFavorite(id);
      return false;
    }
    await saveFavorite(id);
    return true;
  }

  void _heart(String id, bool on) => hearts.value = on ? {...hearts.value, id} : ({...hearts.value}..remove(id));

  // ---- guest favorites (USER-001): kept on the device, joined with the account after sign-in without duplicates.
  // Listing ids are not secrets, so SharedPreferences is enough here.
  static const _guestFavKey = 'guest_favs';

  Future<List<String>> guestFavoriteIds() async =>
      (await SharedPreferences.getInstance()).getStringList(_guestFavKey) ?? const [];

  /// Adds or removes the heart and returns whether it is now on.
  Future<bool> toggleGuestFavorite(String id) async {
    final prefs = await SharedPreferences.getInstance();
    final ids = [...?prefs.getStringList(_guestFavKey)];
    final on = !ids.remove(id);
    if (on) ids.insert(0, id);
    await prefs.setStringList(_guestFavKey, ids.take(200).toList());
    _heart(id, on);
    return on;
  }

  /// Sends the device's hearts to the account; returns how many were new there.
  Future<int> mergeGuestFavorites() async {
    final ids = await guestFavoriteIds();
    if (ids.isEmpty || _token == null) return 0;
    try {
      final r = await _send('POST', '/favorites/merge', body: {'listing_ids': ids});
      await (await SharedPreferences.getInstance()).remove(_guestFavKey);
      return r['added'] as int? ?? 0;
    } catch (_) {
      return 0; // tried again at the next start or sign-in
    }
  }

  Future<List<Favorite>> guestFavorites() async {
    final out = <Favorite>[];
    for (final id in await guestFavoriteIds()) {
      try {
        out.add(Favorite.guest(await listing(id)));
      } catch (_) {} // removed or hidden since: skip it
    }
    return out;
  }

  Future<void> updateProfile({String? name, String? city}) async {
    account.value = Account.fromJson(await _send('PATCH', '/profile/me', body: {
      'name': ?name,
      'city': ?city,
    }));
  }

  Future<void> logout() async {
    if (_token != null) {
      try {
        await _send('POST', '/auth/logout');
      } catch (_) {}
    }
    _token = null;
    account.value = null;
    await SecureStore.instance.delete('token');
    await loadHearts();
  }

  Future<Listing> createListing(Map<String, dynamic> body) async =>
      Listing.fromJson(await _send('POST', '/listings', body: body));

  Future<Map<String, String>> reportReasons() async =>
      Map<String, String>.from(await _send('GET', '/moderation/reasons') as Map);

  Future<void> report(String id, String reason, String text) async =>
      _send('POST', '/listings/$id/report', body: {'reason': reason, 'text': text});

  Future<List<Conversation>> chats() async =>
      [for (final j in await _send('GET', '/chats')) Conversation.fromJson(j)];

  Future<int> unreadChats() async => (await _send('GET', '/chats/unread'))['unread'] as int;

  Future<Conversation> startChat(String listingId, {String text = ''}) async =>
      Conversation.fromJson(await _send('POST', '/chats', body: {'listing_id': listingId, 'text': text}));

  /// The dialog and its messages after [after]; opening it marks the other side's messages read.
  Future<(Conversation, List<ChatMessage>)> chatThread(int id, {int after = 0}) async {
    final data = await _send('GET', '/chats/$id', query: {'after': '$after'});
    return (
      Conversation.fromJson(data['conversation']),
      [for (final m in data['messages']) ChatMessage.fromJson(m)],
    );
  }

  /// «Хочу снять посуточно»: dates, nights and total go to the owner in the chat; the dialog is returned.
  Future<Conversation> booking(String listingId, DateTime checkIn, DateTime checkOut, int guests,
          {String text = ''}) async =>
      Conversation.fromJson(await _send('POST', '/chats/booking', body: {
        'listing_id': listingId, 'check_in': isoDay(checkIn), 'check_out': isoDay(checkOut), 'guests': guests,
        'text': text,
      }));

  /// Daily rental calendar: taken nights from today on, price per night, beds.
  Future<RentalCalendar> calendar(String listingId) async =>
      RentalCalendar.fromJson(await _send('GET', '/listings/$listingId/calendar'));

  Future<RentalCalendar> setCalendar(String listingId, Set<String> days) async => RentalCalendar.fromJson(
      await _send('PUT', '/listings/$listingId/calendar', body: {'days': (days.toList()..sort())}));

  List<MortgagePreset>? _presets;

  /// Mortgage programmes for the calculator (the numbers are a starting point, people can change them).
  Future<List<MortgagePreset>> mortgagePresets() async => _presets ??=
      [for (final j in await _send('GET', '/listings/realty/presets') as List) MortgagePreset.fromJson(j)];

  /// «Предложить цену»: the offer goes to the seller as a chat message; the dialog is returned.
  Future<Conversation> makeOffer(String listingId, int price, String text) async => Conversation.fromJson(
      await _send('POST', '/chats/offer', body: {'listing_id': listingId, 'price': price, 'text': text}));

  Future<ChatMessage> sendMessage(int id, String text) async =>
      ChatMessage.fromJson(await _send('POST', '/chats/$id/messages', body: {'text': text}));

  Future<Conversation> blockChat(int id, bool on) async =>
      Conversation.fromJson(await _send('POST', '/chats/$id/${on ? 'block' : 'unblock'}'));

  Future<List<AppNotification>> notifications() async =>
      [for (final j in await _send('GET', '/notifications')) AppNotification.fromJson(j)];

  Future<int> unreadNotifications() async => (await _send('GET', '/notifications/unread'))['unread'] as int;

  Future<void> readNotifications() async => _send('POST', '/notifications/read', body: {});

  Future<NotifySettings> notifySettings() async =>
      NotifySettings.fromJson(await _send('GET', '/notifications/settings'));

  Future<NotifySettings> saveNotifySettings(NotifySettings s) async =>
      NotifySettings.fromJson(await _send('PUT', '/notifications/settings', body: {
        'prefs': s.prefs,
        if (s.email.isNotEmpty) 'email': s.email,
      }));

  /// Called with the FCM token once Firebase is set up in the app (see README, push).
  Future<void> registerPushDevice(String token, String platform) async =>
      _send('POST', '/notifications/devices', body: {'token': token, 'platform': platform});

  Future<List<Favorite>> favorites() async {
    if (_token == null) return guestFavorites();
    return [for (final j in await _send('GET', '/favorites')) Favorite.fromJson(j)];
  }

  Future<Set<String>> favoriteIds() async => {for (final id in await _send('GET', '/favorites/ids')) id as String};

  Future<Favorite> saveFavorite(String id, {bool? watch}) async {
    final f = Favorite.fromJson(await _send('PUT', '/favorites/$id', body: {'watch': ?watch}));
    _heart(id, true);
    return f;
  }

  Future<void> removeFavorite(String id) async {
    await _send('DELETE', '/favorites/$id');
    _heart(id, false);
  }

  Future<(bool paywall, List<PaymentPlan> plans)> paymentPlans() async {
    final data = await _send('GET', '/payments/plans');
    return (data['paywall'] as bool, [for (final p in data['plans']) PaymentPlan.fromJson(p)]);
  }

  Future<(bool active, DateTime? until)> access() async {
    final data = await _send('GET', '/payments/access');
    return (data['active'] as bool, _date(data['until']));
  }

  Future<List<Payment>> payments() async => [for (final j in await _send('GET', '/payments')) Payment.fromJson(j)];

  /// One key per button press: a retry after a network error never creates a second payment.
  Future<Payment> createPayment(String plan, String key, {String? listingId}) async => Payment.fromJson(
      await _send('POST', '/payments', body: {'plan': plan, 'idempotency_key': key, 'listing_id': ?listingId}));

  /// What closing (archiving) a listing costs (ТЗ 12): (plan, price); plan is null when it is free.
  Future<(String?, int)> closing(String listingId) async {
    final data = await _send('GET', '/payments/closing/$listingId');
    return (data['plan'] as String?, data['price'] as int);
  }

  // ---------- safe deal ----------
  Future<Order> buy(String listingId, {String method = 'button', String qr = ''}) async => Order.fromJson(
      await _send('POST', '/orders', body: {'listing_id': listingId, 'method': method, 'qr': qr}));

  Future<Order> invoice(String listingId, String phone, bool remote) async => Order.fromJson(await _send(
      'POST', '/orders/invoice', body: {'listing_id': listingId, 'phone': phone, 'remote': remote}));

  Future<List<Order>> orders() async => [for (final j in await _send('GET', '/orders')) Order.fromJson(j)];

  Future<Order> order(String id) async => Order.fromJson(await _send('GET', '/orders/$id'));

  Future<Order> orderAction(String id, String action, [Map<String, dynamic> body = const {}]) async =>
      Order.fromJson(await _send('POST', '/orders/$id/$action', body: body));

  /// Offices of the delivery company: for the buyer in [city], for the seller in the listing's city.
  Future<DeliveryPoints> deliveryPoints(String orderId, [String city = '']) async =>
      DeliveryPoints.fromJson(await _send('GET', '/orders/$orderId/points', query: {if (city.isNotEmpty) 'city': city}));

  /// The seller's QR for a listing and the order paid since [since] (polled by the QR screen).
  Future<(String url, Order? paid)> sellerQr(String listingId, DateTime since) async {
    final j = await _send('GET', '/orders/qr/$listingId', query: {'since': since.toUtc().toIso8601String()});
    return (j['url'] as String, j['paid'] == null ? null : Order.fromJson(j['paid']));
  }

  Future<Payment> testPaymentAnswer(String id, bool pay) async =>
      Payment.fromJson(await _send('POST', '/payments/$id/test-answer', body: {'answer': pay ? 'pay' : 'fail'}));

  Future<void> sendFeedback(String kind, String text, String platform) async =>
      _send('POST', '/feedback', body: {'kind': kind, 'text': text, 'platform': platform});

  Future<SellerProfile> seller(String id) async => SellerProfile.fromJson(await _send('GET', '/users/$id'));

  Future<void> confirmDeal(String listingId) async => _send('POST', '/listings/$listingId/deal');

  Future<Order> orderReview(String orderId, int rating, String text) async =>
      Order.fromJson(await _send('PUT', '/orders/$orderId/review', body: {'rating': rating, 'text': text}));

  Future<Dispute> dispute(String orderId) async => Dispute.fromJson(await _send('GET', '/orders/$orderId/dispute'));

  Future<Dispute> disputeMessage(String orderId, String text) async =>
      Dispute.fromJson(await _send('POST', '/orders/$orderId/dispute/messages', body: {'text': text}));

  Future<Dispute> disputeWithdraw(String orderId) async =>
      Dispute.fromJson(await _send('POST', '/orders/$orderId/dispute/withdraw', body: {}));

  Future<List<IdentityCheck>> identityChecks() async =>
      [for (final j in await _send('GET', '/identity')) IdentityCheck.fromJson(j)];

  Future<IdentityCheck> startIdentity(String method) async =>
      IdentityCheck.fromJson(await _send('POST', '/identity', body: {'method': method}));

  /// A one-time request for a signature: the QR picture (base64) and the link that opens eGov Mobile on this phone.
  Future<(String qr, String link)> egovSign(String checkId) async {
    final j = await _send('POST', '/identity/$checkId/egov-sign');
    return (j['qr'] as String, (j['link'] ?? '') as String);
  }

  /// Development stand-in for eGov Mobile (the real one returns the IIN from a signed certificate).
  Future<IdentityCheck> egovStub(String checkId, String iin, bool ok) async =>
      IdentityCheck.fromJson(await _send('POST', '/identity/$checkId/egov-stub', body: {'iin': iin, 'ok': ok}));

  Future<void> review(String listingId, int rating, String text) async =>
      _send('PUT', '/listings/$listingId/review', body: {'rating': rating, 'text': text});

  Future<List<SearchTask>> tasks() async => [for (final j in await _send('GET', '/tasks')) SearchTask.fromJson(j)];

  Future<SearchTask> createTask(Map<String, dynamic> params) async =>
      SearchTask.fromJson(await _send('POST', '/tasks', body: {'params': params}));

  Future<SearchTask> setTaskActive(int id, bool active) async =>
      SearchTask.fromJson(await _send('PATCH', '/tasks/$id', body: {'active': active}));

  Future<void> deleteTask(int id) async => _send('DELETE', '/tasks/$id');

  Future<List<TaskResult>> taskResults(int id) async =>
      [for (final j in await _send('GET', '/tasks/$id/results')) TaskResult.fromJson(j)];

  Future<void> hideFromSearches(String listingId) async => _send('PUT', '/tasks/hidden/$listingId');

  Future<Map<String, dynamic>> compare(List<String> ids) async =>
      Map<String, dynamic>.from(await _send('GET', '/compare?ids=${Uri.encodeQueryComponent(ids.join(','))}'));

  Future<List<Listing>> myListings() async =>
      [for (final j in await _send('GET', '/profile/me/listings') as List) Listing.fromJson(j)];

  Future<Listing> setStatus(String id, String status) async =>
      Listing.fromJson(await _send('PATCH', '/listings/$id/status', body: {'status': status}));

  Future<Listing> extendReserve(String id) async =>
      Listing.fromJson(await _send('POST', '/listings/$id/reserve/extend'));

  Future<Listing> editListing(String id, Map<String, dynamic> body) async =>
      Listing.fromJson(await _send('PATCH', '/listings/$id', body: body));

  Future<Listing> changePrice(String id, num price) async =>
      Listing.fromJson(await _send('PATCH', '/listings/$id/price', body: {'price': '$price'}));

  Future<Listing> deletePhoto(String id, int photoId) async =>
      Listing.fromJson(await _send('DELETE', '/listings/$id/photos/$photoId'));

  /// «Да, актуально»: the listing of a seller who was away is fresh again.
  Future<Listing> confirmRelevant(String id) async => Listing.fromJson(await _send('POST', '/listings/$id/confirm'));

  Future<Listing> copyListing(String id) async => Listing.fromJson(await _send('POST', '/listings/$id/copy'));

  Future<dynamic> _upload(String path, Uint8List bytes, String filename, {int seconds = 60}) async {
    final req = http.MultipartRequest('POST', Uri.parse('$apiUrl$path'))
      ..headers.addAll({'Accept-Language': appLang.value, if (_token != null) 'Authorization': 'Bearer $_token'})
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
    final res = await http.Response.fromStream(await req.send().timeout(Duration(seconds: seconds)));
    final data = res.body.isEmpty ? null : jsonDecode(utf8.decode(res.bodyBytes));
    if (res.statusCode >= 400) {
      final detail = data is Map ? data['detail'] : null;
      throw ApiException(res.statusCode, detail is String ? detail : '${tr('Ошибка')} ${res.statusCode}');
    }
    return data;
  }

  /// The server re-encodes the picture, so any JPEG, PNG or WebP is fine here.
  Future<Listing> uploadPhoto(String listingId, Uint8List bytes, String filename) async =>
      Listing.fromJson(await _upload('/listings/$listingId/photos', bytes, filename));

  /// MP4, MOV or WebM up to a minute; the server blanks the location written by the phone.
  Future<Listing> uploadVideo(String listingId, Uint8List bytes, String filename) async =>
      Listing.fromJson(await _upload('/listings/$listingId/video', bytes, filename, seconds: 180));

  Future<Listing> deleteVideo(String listingId) async =>
      Listing.fromJson(await _send('DELETE', '/listings/$listingId/video'));

  Future<PhotoDraft> describePhoto(Uint8List bytes, String filename) async =>
      PhotoDraft.fromJson(await _upload('/listings/describe-photo', bytes, filename, seconds: 45));

  // ---------- «Для вас» ----------
  static const _seenKey = 'seen_ids';

  /// A guest's last opened listings stay on the phone; only their ids go to the server for «Для вас».
  Future<void> rememberSeen(String id) async {
    if (account.value != null) return; // signed in: the server keeps the history (and lets you clear it)
    final prefs = await SharedPreferences.getInstance();
    final ids = [id, ...(prefs.getStringList(_seenKey) ?? const []).where((x) => x != id)].take(30).toList();
    await prefs.setStringList(_seenKey, ids);
  }

  /// A listing was opened: signed in, the server adds it to the person's history (GET records the view);
  /// a guest keeps it on the phone. Errors are ignored: this must never stop the page from opening.
  Future<void> opened(String id) async {
    try {
      if (account.value != null) {
        await _send('GET', '/listings/$id');
      } else {
        await rememberSeen(id);
      }
    } catch (_) {}
  }

  /// «Может понравиться», «Вы недавно смотрели» and whether there was anything to go on.
  Future<(List<FeedItem>, List<Listing>, bool personal)> forYou({int limit = 10}) async {
    var seed = <String>[], seen = <String>[];
    if (account.value == null) {
      final prefs = await SharedPreferences.getInstance();
      seed = (await guestFavoriteIds()).take(60).toList();
      seen = (prefs.getStringList(_seenKey) ?? const []).take(60).toList();
    }
    final data = await _send('GET', '/feed/for-you',
        query: {'limit': '$limit', if (seed.isNotEmpty) 'seed': seed, if (seen.isNotEmpty) 'seen': seen});
    return (
      [for (final j in data['items']) FeedItem.fromJson(j)],
      [for (final j in (data['recent'] as List? ?? const [])) Listing.fromJson(j)],
      data['personal'] == true,
    );
  }
}

String money(num v) {
  if (v == 0) return tr('Бесплатно');
  final s = v.round().toString();
  final buf = StringBuffer();
  for (var i = 0; i < s.length; i++) {
    if (i > 0 && (s.length - i) % 3 == 0) buf.write(' ');
    buf.write(s[i]);
  }
  return '$buf ₸';
}

DateTime? _date(Object? v) => v is String ? DateTime.parse(v) : null;

/// 12.12 18:40 in the phone's local time.
String shortDate(DateTime dt) {
  final l = dt.toLocal();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(l.day)}.${two(l.month)} ${two(l.hour)}:${two(l.minute)}';
}

String ago(DateTime dt) {
  final m = DateTime.now().toUtc().difference(dt.toUtc()).inMinutes;
  if (m < 60) return '${m < 1 ? 1 : m} ${tr('мин назад')}';
  if (m < 60 * 24) return '${m ~/ 60} ${tr('ч назад')}';
  return '${m ~/ (60 * 24)} ${tr('дн назад')}';
}
