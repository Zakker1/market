import 'package:material_ui/material_ui.dart';

import 'i18n.dart';

/// Same palette as the website (backend/app/static/css/app.css).
class AppColors {
  static const ink = Color(0xFF0B1530);
  static const ink2 = Color(0xFF16264D);
  static const sky = Color(0xFF0096B8);
  static const sky2 = Color(0xFF00C2E0);
  /// Sky for text, small labels and buttons with white text: 5.5:1 on white (sky itself is 3.5:1).
  static const skyInk = Color(0xFF00728C);
  static const sun = Color(0xFFFFC83D);
  static const bg = Color(0xFFF4F6FB);
  static const line = Color(0xFFE2E7F1);
  static const text = Color(0xFF121A2E);
  static const muted = Color(0xFF5F6B85);
  static const green = Color(0xFF087A4B); // 5.4:1 on white, as on the website
  static const amber = Color(0xFFE09400);
  static const violet = Color(0xFF6C55F5);
  static const gray = Color(0xFF8792A8);
}

ThemeData buildTheme() {
  final base = ThemeData(
    useMaterial3: true,
    colorScheme: ColorScheme.fromSeed(seedColor: AppColors.sky, primary: AppColors.skyInk, surface: Colors.white),
    scaffoldBackgroundColor: AppColors.bg,
  );
  return base.copyWith(
    textTheme: base.textTheme.apply(bodyColor: AppColors.text, displayColor: AppColors.text),
    appBarTheme: const AppBarTheme(
      backgroundColor: AppColors.bg,
      foregroundColor: AppColors.text,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      titleTextStyle: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: AppColors.text),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Colors.white,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: const BorderSide(color: AppColors.line)),
      enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: const BorderSide(color: AppColors.line)),
      focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: const BorderSide(color: AppColors.sky2, width: 2)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: AppColors.sun,
        foregroundColor: AppColors.ink,
        minimumSize: const Size.fromHeight(52),
        textStyle: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16),
        shape: const StadiumBorder(),
      ),
    ),
    chipTheme: base.chipTheme.copyWith(
      shape: const StadiumBorder(side: BorderSide(color: AppColors.line)),
      backgroundColor: Colors.white,
      selectedColor: AppColors.ink,
      labelStyle: const TextStyle(fontWeight: FontWeight.w700),
      secondaryLabelStyle: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700),
      showCheckmark: false,
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: Colors.white,
      indicatorColor: AppColors.sky.withValues(alpha: .12),
      labelTextStyle: WidgetStateProperty.all(const TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
    ),
  );
}

const matchColors = {
  'full': AppColors.green,
  'aggregate': AppColors.violet,
  'partial': AppColors.amber,
  'undetermined': AppColors.gray,
};

const _matchLabels = {
  'full': 'Полное совпадение',
  'aggregate': 'Совокупная партия',
  'partial': 'Частичное совпадение',
  'undetermined': 'Неопределённое',
};

const _directionLabels = {'sale': 'Продажа', 'buy': 'Покупка', 'exchange': 'Обмен'};
const _statusLabels = {
  'active': 'Активно', 'reserved': 'Зарезервировано', 'sold': 'Продано', 'draft': 'Черновик', 'archived': 'В архиве',
  'pending': 'На проверке', 'rejected': 'Отклонено',
};

const categoryIcons = <String, IconData>{
  'cpu': Icons.memory,
  'phone': Icons.smartphone,
  'laptop': Icons.laptop_mac,
  'tv': Icons.tv,
  'washer': Icons.local_laundry_service_outlined,
  'gamepad': Icons.sports_esports_outlined,
  'headphones': Icons.headphones,
  'sofa': Icons.weekend_outlined,
  'shirt': Icons.checkroom,
  'baby': Icons.child_friendly_outlined,
  'paw': Icons.pets,
  'wrench': Icons.build_outlined,
  'gift': Icons.card_giftcard,
  'box': Icons.inventory_2_outlined,
};

Map<String, String> get matchLabels => {for (final e in _matchLabels.entries) e.key: tr(e.value)};

Map<String, String> get directionLabels => {for (final e in _directionLabels.entries) e.key: tr(e.value)};

Map<String, String> get statusLabels => {for (final e in _statusLabels.entries) e.key: tr(e.value)};
