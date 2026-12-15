import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n.dart';

/// Brand palette, the same as the website (backend/app/static/css/app.css, ADR 0008):
/// graphite text on light paper and one accent, the deep turquoise of tiled domes.
/// Every text colour passes WCAG AA on [card] and [bg] in its theme.
@immutable
class Palette extends ThemeExtension<Palette> {
  const Palette({
    required this.bg,
    required this.card,
    required this.text,
    required this.muted,
    required this.line,
    required this.line2,
    required this.accent,
    required this.accentTint,
    required this.onAccent,
    required this.strong,
    required this.onStrong,
    required this.green,
    required this.greenTint,
    required this.amber,
    required this.amberTint,
    required this.violet,
    required this.violetTint,
    required this.red,
    required this.redTint,
    required this.gray,
  });

  final Color bg, card, text, muted, line, line2;
  final Color accent, accentTint, onAccent;

  /// Selected chips, own chat bubbles: the text colour used as a fill.
  final Color strong, onStrong;
  final Color green, greenTint, amber, amberTint, violet, violetTint, red, redTint, gray;

  static const light = Palette(
    bg: Color(0xFFF4F5F2),
    card: Color(0xFFFFFFFF),
    text: Color(0xFF1B1E1C),
    muted: Color(0xFF5B625E),
    line: Color(0xFFDFE2DC),
    line2: Color(0xFFC4C9C2),
    accent: Color(0xFF0B6E69), // 6.1:1 on white
    accentTint: Color(0xFFE3EFEC),
    onAccent: Color(0xFFFFFFFF),
    strong: Color(0xFF1B1E1C),
    onStrong: Color(0xFFFFFFFF),
    green: Color(0xFF0A7A45),
    greenTint: Color(0xFFE3F2EA),
    amber: Color(0xFFA05A00),
    amberTint: Color(0xFFFBF0DE),
    violet: Color(0xFF3F557F),
    violetTint: Color(0xFFE8ECF4),
    red: Color(0xFFC5362B),
    redTint: Color(0xFFFBE7E4),
    gray: Color(0xFF6E7571),
  );

  static const dark = Palette(
    bg: Color(0xFF141716),
    card: Color(0xFF1C201F),
    text: Color(0xFFE9ECE9),
    muted: Color(0xFFA2AAA6),
    line: Color(0xFF2D3330),
    line2: Color(0xFF414945),
    accent: Color(0xFF5EC4B9),
    accentTint: Color(0xFF17302D),
    onAccent: Color(0xFF0E1312),
    strong: Color(0xFFE9ECE9),
    onStrong: Color(0xFF141716),
    green: Color(0xFF63D09B),
    greenTint: Color(0xFF16302A),
    amber: Color(0xFFE7AA55),
    amberTint: Color(0xFF362A16),
    violet: Color(0xFFA9B8DA),
    violetTint: Color(0xFF242C3D),
    red: Color(0xFFF2857A),
    redTint: Color(0xFF3A201D),
    gray: Color(0xFF8E9692),
  );

  @override
  Palette copyWith() => this;

  @override
  Palette lerp(Palette? other, double t) => t < .5 || other == null ? this : other;
}

extension PaletteOf on BuildContext {
  Palette get pal => Theme.of(this).extension<Palette>() ?? Palette.light;
}

/// Colours of the active theme for code that has no BuildContext at hand.
/// The app rebuilds from the top when the theme changes (see SaudaApp), so these stay current.
abstract final class AppColors {
  static Palette current = Palette.light;

  static Color get bg => current.bg;
  static Color get card => current.card;
  static Color get text => current.text;
  static Color get muted => current.muted;
  static Color get line => current.line;
  static Color get accent => current.accent;
  static Color get accentTint => current.accentTint;
  static Color get onAccent => current.onAccent;
  static Color get strong => current.strong;
  static Color get onStrong => current.onStrong;
  static Color get green => current.green;
  static Color get greenTint => current.greenTint;
  static Color get amber => current.amber;
  static Color get amberTint => current.amberTint;
  static Color get violet => current.violet;
  static Color get violetTint => current.violetTint;
  static Color get red => current.red;
  static Color get redTint => current.redTint;
  static Color get gray => current.gray;
}

/// Light, dark or follow the system. Saved between launches.
final appThemeMode = ValueNotifier<ThemeMode>(ThemeMode.system);

Future<void> loadThemeMode() async {
  final saved = (await SharedPreferences.getInstance()).getString('theme');
  appThemeMode.value = ThemeMode.values.firstWhere((m) => m.name == saved, orElse: () => ThemeMode.system);
}

Future<void> setThemeMode(ThemeMode mode) async {
  appThemeMode.value = mode;
  (await SharedPreferences.getInstance()).setString('theme', mode.name);
}

const headingFont = 'Literata';

/// Heading style: Literata, as on the website.
TextStyle heading(double size, {Color? color}) =>
    TextStyle(fontFamily: headingFont, fontSize: size, height: 1.15, fontWeight: FontWeight.w600, letterSpacing: -.2, color: color);

ThemeData buildTheme(Palette p, Brightness brightness) {
  final scheme = ColorScheme.fromSeed(
    seedColor: p.accent,
    brightness: brightness,
    primary: p.accent,
    onPrimary: p.onAccent,
    surface: p.card,
    onSurface: p.text,
    onSurfaceVariant: p.muted,
    outline: p.line2,
    outlineVariant: p.line,
    error: p.red,
  );
  final base = ThemeData(
    useMaterial3: true,
    brightness: brightness,
    colorScheme: scheme,
    fontFamily: 'Golos',
    scaffoldBackgroundColor: p.bg,
    dividerColor: p.line,
    extensions: [p],
  );
  final radius = BorderRadius.circular(10);
  OutlineInputBorder border(Color c, [double w = 1]) => OutlineInputBorder(borderRadius: radius, borderSide: BorderSide(color: c, width: w));
  return base.copyWith(
    textTheme: base.textTheme.apply(bodyColor: p.text, displayColor: p.text),
    appBarTheme: AppBarTheme(
      backgroundColor: p.bg,
      foregroundColor: p.text,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      shape: Border(bottom: BorderSide(color: p.line)),
      titleTextStyle: heading(22, color: p.text),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: p.card,
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      hintStyle: TextStyle(color: p.muted),
      border: border(p.line2),
      enabledBorder: border(p.line2),
      focusedBorder: border(p.accent, 2),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: p.accent,
        foregroundColor: p.onAccent,
        minimumSize: const Size.fromHeight(50),
        textStyle: const TextStyle(fontFamily: 'Golos', fontWeight: FontWeight.w600, fontSize: 16),
        shape: RoundedRectangleBorder(borderRadius: radius),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: p.text,
        side: BorderSide(color: p.line2),
        minimumSize: const Size(0, 46),
        textStyle: const TextStyle(fontFamily: 'Golos', fontWeight: FontWeight.w600, fontSize: 15),
        shape: RoundedRectangleBorder(borderRadius: radius),
      ),
    ),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(foregroundColor: p.accent)),
    chipTheme: base.chipTheme.copyWith(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8), side: BorderSide(color: p.line2)),
      backgroundColor: p.card,
      selectedColor: p.strong,
      labelStyle: TextStyle(fontWeight: FontWeight.w600, color: p.text),
      secondaryLabelStyle: TextStyle(color: p.onStrong, fontWeight: FontWeight.w600),
      showCheckmark: false,
    ),
    cardTheme: CardThemeData(
      color: p.card,
      elevation: 0,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: BorderSide(color: p.line)),
    ),
    listTileTheme: ListTileThemeData(iconColor: p.muted, textColor: p.text),
    dividerTheme: DividerThemeData(color: p.line, thickness: 1, space: 1),
    snackBarTheme: SnackBarThemeData(backgroundColor: p.strong, contentTextStyle: TextStyle(color: p.onStrong)),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: p.card,
      indicatorColor: p.accentTint,
      labelTextStyle: WidgetStateProperty.all(const TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
    ),
  );
}

Map<String, Color> get matchColors => {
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

/// Category icons: Lucide, the same set as the website (ISC licence).
const categoryIcons = <String, IconData>{
  'cpu': LucideIcons.cpu,
  'phone': LucideIcons.smartphone,
  'laptop': LucideIcons.laptop,
  'tv': LucideIcons.tv,
  'washer': LucideIcons.washingMachine,
  'gamepad': LucideIcons.gamepad2,
  'headphones': LucideIcons.headphones,
  'sofa': LucideIcons.sofa,
  'shirt': LucideIcons.shirt,
  'baby': LucideIcons.baby,
  'paw': LucideIcons.pawPrint,
  'wrench': LucideIcons.wrench,
  'gift': LucideIcons.gift,
  'box': LucideIcons.package,
  'bag': LucideIcons.shoppingBag,
  'ball': LucideIcons.volleyball,
  'bed': LucideIcons.bed,
  'bike': LucideIcons.bike,
  'book': LucideIcons.book,
  'briefcase': LucideIcons.briefcase,
  'building': LucideIcons.building,
  'camera': LucideIcons.camera,
  'car': LucideIcons.car,
  'chart': LucideIcons.chartLine,
  'diamond': LucideIcons.gem,
  'door': LucideIcons.doorOpen,
  'drop': LucideIcons.droplet,
  'dumbbell': LucideIcons.dumbbell,
  'fan': LucideIcons.fan,
  'fridge': LucideIcons.refrigerator,
  'hammer': LucideIcons.hammer,
  'heartpulse': LucideIcons.heartPulse,
  'home': LucideIcons.house,
  'kettle': LucideIcons.cookingPot,
  'lamp': LucideIcons.lamp,
  'layers': LucideIcons.layers,
  'leaf': LucideIcons.leaf,
  'monitor': LucideIcons.monitor,
  'music': LucideIcons.music,
  'pin': LucideIcons.mapPin,
  'plug': LucideIcons.plug,
  'shoe': LucideIcons.footprints,
  'snow': LucideIcons.snowflake,
  'spark': LucideIcons.sparkles,
  'store': LucideIcons.store,
  'table': LucideIcons.armchair,
  'tent': LucideIcons.tent,
  'ticket': LucideIcons.ticket,
  'tools': LucideIcons.paintRoller,
  'truck': LucideIcons.truck,
  'watch': LucideIcons.watch,
  'wheel': LucideIcons.disc3,
};

Map<String, String> get matchLabels => {for (final e in _matchLabels.entries) e.key: tr(e.value)};

Map<String, String> get directionLabels => {for (final e in _directionLabels.entries) e.key: tr(e.value)};

Map<String, String> get statusLabels => {for (final e in _statusLabels.entries) e.key: tr(e.value)};
