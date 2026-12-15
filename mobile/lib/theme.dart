import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n.dart';

/// Brand palette, the same as the website (backend/app/static/css/app.css): night ink of the hero,
/// sky turquoise and the sun yellow of the main actions. Light and dark, as on the website.
/// Every text colour passes WCAG AA on [card] and [bg] in its theme (test/a11y_test.dart).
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
    required this.sun,
    required this.onSun,
    required this.ink,
    required this.ink2,
    required this.glow,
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

  /// Sky for text, links and small labels; [onAccent] is the text on an [accent] fill.
  final Color accent, accentTint, onAccent;

  /// Selected chips, own chat bubbles.
  final Color strong, onStrong;

  /// Main actions: sun yellow with ink text, as the website's buttons.
  final Color sun, onSun;

  /// The night band of the hero (both themes) and the light glow on it.
  final Color ink, ink2, glow;
  final Color green, greenTint, amber, amberTint, violet, violetTint, red, redTint, gray;

  static const light = Palette(
    bg: Color(0xFFF4F6FB),
    card: Color(0xFFFFFFFF),
    text: Color(0xFF121A2E),
    muted: Color(0xFF5F6B85),
    line: Color(0xFFE2E7F1),
    line2: Color(0xFFC9D1E0),
    accent: Color(0xFF00728C), // 5.5:1 on white
    accentTint: Color(0xFFE8F7FB),
    onAccent: Color(0xFFFFFFFF),
    strong: Color(0xFF0B1530),
    onStrong: Color(0xFFFFFFFF),
    sun: Color(0xFFFFC83D),
    onSun: Color(0xFF0B1530),
    ink: Color(0xFF0B1530),
    ink2: Color(0xFF1D1A5C),
    glow: Color(0xFF00C2E0),
    green: Color(0xFF087A4B),
    greenTint: Color(0xFFE3F6EE),
    amber: Color(0xFF8F5600),
    amberTint: Color(0xFFFFF4DC),
    violet: Color(0xFF5B45E0),
    violetTint: Color(0xFFEFECFF),
    red: Color(0xFFC22D48),
    redTint: Color(0xFFFDE8EC),
    gray: Color(0xFF6B7690),
  );

  static const dark = Palette(
    bg: Color(0xFF0A1122),
    card: Color(0xFF121B30),
    text: Color(0xFFE6EBF6),
    muted: Color(0xFF9AA6C2),
    line: Color(0xFF24314F),
    line2: Color(0xFF33415F),
    accent: Color(0xFF5CD3EA),
    accentTint: Color(0xFF0F2A3A),
    onAccent: Color(0xFF0A1122),
    strong: Color(0xFFE6EBF6),
    onStrong: Color(0xFF0A1122),
    sun: Color(0xFFFFC83D),
    onSun: Color(0xFF0B1530),
    ink: Color(0xFF070D1C),
    ink2: Color(0xFF17134A),
    glow: Color(0xFF00C2E0),
    green: Color(0xFF3FCF8E),
    greenTint: Color(0xFF10302A),
    amber: Color(0xFFFFBF47),
    amberTint: Color(0xFF33280F),
    violet: Color(0xFFA597FF),
    violetTint: Color(0xFF221F45),
    red: Color(0xFFFF8597),
    redTint: Color(0xFF3A1F26),
    gray: Color(0xFF8A96B0),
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
  static Color get sun => current.sun;
  static Color get onSun => current.onSun;
  static Color get ink => current.ink;
  static Color get ink2 => current.ink2;
  static Color get glow => current.glow;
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

/// Heading style: Onest extra bold with tight tracking, as the website's headings.
TextStyle heading(double size, {Color? color}) =>
    TextStyle(fontSize: size, height: 1.15, fontWeight: FontWeight.w800, letterSpacing: size >= 28 ? -.8 : -.3, color: color);

ThemeData buildTheme(Palette p, Brightness brightness) {
  final scheme = ColorScheme.fromSeed(
    seedColor: p.accent,
    brightness: brightness,
    primary: p.accent,
    onPrimary: p.onAccent,
    secondary: p.sun,
    onSecondary: p.onSun,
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
    fontFamily: 'Onest',
    scaffoldBackgroundColor: p.bg,
    dividerColor: p.line,
    extensions: [p],
  );
  OutlineInputBorder border(Color c, [double w = 1]) =>
      OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide(color: c, width: w));
  return base.copyWith(
    textTheme: base.textTheme.apply(bodyColor: p.text, displayColor: p.text),
    appBarTheme: AppBarTheme(
      backgroundColor: p.bg,
      foregroundColor: p.text,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      titleTextStyle: heading(22, color: p.text),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: p.card,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      hintStyle: TextStyle(color: p.muted),
      border: border(p.line),
      enabledBorder: border(p.line),
      focusedBorder: border(p.glow, 2),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: p.sun,
        foregroundColor: p.onSun,
        minimumSize: const Size.fromHeight(52),
        textStyle: const TextStyle(fontFamily: 'Onest', fontWeight: FontWeight.w800, fontSize: 16),
        shape: const StadiumBorder(),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: p.text,
        side: BorderSide(color: p.line2),
        minimumSize: const Size(0, 46),
        textStyle: const TextStyle(fontFamily: 'Onest', fontWeight: FontWeight.w700, fontSize: 15),
        shape: const StadiumBorder(),
      ),
    ),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(foregroundColor: p.accent)),
    chipTheme: base.chipTheme.copyWith(
      shape: StadiumBorder(side: BorderSide(color: p.line)),
      backgroundColor: p.card,
      selectedColor: p.strong,
      labelStyle: TextStyle(fontWeight: FontWeight.w700, color: p.text),
      secondaryLabelStyle: TextStyle(color: p.onStrong, fontWeight: FontWeight.w700),
      showCheckmark: false,
    ),
    cardTheme: CardThemeData(
      color: p.card,
      elevation: 0,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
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
