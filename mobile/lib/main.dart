import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'app_lock.dart';
import 'crash_report.dart';
import 'deep_link.dart';
import 'i18n.dart';
import 'screens/bot_screen.dart';
import 'screens/catalog_screen.dart';
import 'screens/home_screen.dart';
import 'screens/post_screen.dart';
import 'screens/profile_screen.dart';
import 'theme.dart';
import 'widgets.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  CrashReport.install();
  await Api.instance.restore();
  await Api.instance.loadListView();
  await loadLang();
  await loadThemeMode();
  LucideIcons.forceCompileTimeTreeShaking();
  runApp(const SaudaApp());
}

class SaudaApp extends StatefulWidget {
  const SaudaApp({super.key});

  @override
  State<SaudaApp> createState() => _SaudaAppState();
}

class _SaudaAppState extends State<SaudaApp> with WidgetsBindingObserver {
  final _light = buildTheme(Palette.light, Brightness.light);
  final _dark = buildTheme(Palette.dark, Brightness.dark);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  // The system switched between light and dark: rebuild with the other palette.
  @override
  void didChangePlatformBrightness() => setState(() {});

  @override
  Widget build(BuildContext context) {
    // A language or theme switch rebuilds the whole tree, so every tr() call and AppColors read is current.
    return ListenableBuilder(
      listenable: Listenable.merge([appLang, appThemeMode]),
      builder: (context, _) {
        final mode = appThemeMode.value;
        final system = WidgetsBinding.instance.platformDispatcher.platformBrightness;
        final dark = mode == ThemeMode.dark || (mode == ThemeMode.system && system == Brightness.dark);
        AppColors.current = dark ? Palette.dark : Palette.light;
        return MaterialApp(
          key: ValueKey(dark),
          title: 'Sauda',
          // «Закрыть», «Назад», the date picker and the week that starts on Monday
          locale: Locale(appLang.value),
          supportedLocales: [for (final code in appLangs.keys) Locale(code)],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          debugShowCheckedModeBanner: false,
          theme: _light,
          darkTheme: _dark,
          themeMode: dark ? ThemeMode.dark : ThemeMode.light,
          home: Shell(key: ValueKey(appLang.value)),
          builder: (context, child) => LockGate(child: child ?? const SizedBox()),
          onGenerateRoute: routeForLink,
        );
      },
    );
  }
}

/// Bottom navigation shell: Home, Catalog, [+ Post], Bot, Profile.
class Shell extends StatefulWidget {
  const Shell({super.key});

  static void openCatalog(BuildContext context, {String? q, String? category, String? direction}) {
    context.findAncestorStateOfType<_ShellState>()?.showCatalog(q: q, category: category, direction: direction);
  }

  static void openBot(BuildContext context, [String? text]) {
    context.findAncestorStateOfType<_ShellState>()?.showBot(text);
  }

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  int _index = 0;
  final _catalogKey = GlobalKey<CatalogScreenState>();
  final _botKey = GlobalKey<BotScreenState>();

  void showCatalog({String? q, String? category, String? direction}) {
    setState(() => _index = 1);
    WidgetsBinding.instance.addPostFrameCallback(
        (_) => _catalogKey.currentState?.apply(q: q, category: category, direction: direction));
  }

  void showBot(String? text) {
    setState(() => _index = 2);
    if (text != null) WidgetsBinding.instance.addPostFrameCallback((_) => _botKey.currentState?.run(text));
  }

  void _openPost() {
    Navigator.of(context).push(MaterialPageRoute(fullscreenDialog: true, builder: (_) => const PostScreen()));
  }

  @override
  Widget build(BuildContext context) {
    final pages = [
      const HomeScreen(),
      CatalogScreen(key: _catalogKey),
      BotScreen(key: _botKey),
      const ProfileScreen(),
    ];
    return Scaffold(
      body: IndexedStack(index: _index, children: pages),
      floatingActionButtonLocation: FloatingActionButtonLocation.centerDocked,
      floatingActionButton: FloatingActionButton(
        onPressed: _openPost,
        backgroundColor: AppColors.sun,
        foregroundColor: AppColors.onSun,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
        tooltip: tr('Подать объявление'),
        child: const Icon(LucideIcons.plus, size: 26),
      ),
      bottomNavigationBar: BottomAppBar(
        color: AppColors.card,
        surfaceTintColor: Colors.transparent,
        shape: const CircularNotchedRectangle(),
        notchMargin: 8,
        padding: EdgeInsets.zero,
        height: 68,
        child: Row(children: [
          _tab(0, LucideIcons.house, tr('Главная')),
          _tab(1, LucideIcons.layoutGrid, tr('Каталог')),
          const SizedBox(width: 64),
          _tab(2, LucideIcons.bot, tr('Бот')),
          _tab(3, LucideIcons.userRound, tr('Профиль')),
        ]),
      ),
    );
  }

  Widget _tab(int i, IconData icon, String label) {
    final on = _index == i;
    return Expanded(
      child: Semantics(
        selected: on,
        button: true,
        child: InkWell(
        onTap: () => setState(() => _index = i),
        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          AnimatedScale(
            scale: on ? 1.12 : 1,
            duration: reduceMotion(context) ? Duration.zero : const Duration(milliseconds: 200),
            child: Icon(icon, size: 22, color: on ? AppColors.accent : AppColors.muted),
          ),
          const SizedBox(height: 2),
          Text(label, style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: on ? AppColors.accent : AppColors.muted)),
        ]),
      ),
      ),
    );
  }
}
