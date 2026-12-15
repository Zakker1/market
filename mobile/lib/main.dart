import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'app_lock.dart';
import 'deep_link.dart';
import 'i18n.dart';
import 'screens/bot_screen.dart';
import 'screens/catalog_screen.dart';
import 'screens/home_screen.dart';
import 'screens/post_screen.dart';
import 'screens/profile_screen.dart';
import 'theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Api.instance.restore();
  await loadLang();
  runApp(const SaudaApp());
}

class SaudaApp extends StatelessWidget {
  const SaudaApp({super.key});

  @override
  Widget build(BuildContext context) {
    // A language switch rebuilds the whole tree, so every tr() call reads the new language.
    return ValueListenableBuilder<String>(
      valueListenable: appLang,
      builder: (context, lang, _) => MaterialApp(
        title: 'Sauda',
        debugShowCheckedModeBanner: false,
        theme: buildTheme(),
        home: Shell(key: ValueKey(lang)),
        builder: (context, child) => LockGate(child: child ?? const SizedBox()),
        onGenerateRoute: routeForLink,
      ),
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
        foregroundColor: AppColors.ink,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
        tooltip: tr('Подать объявление'),
        child: const Icon(Icons.add_rounded, size: 30),
      ),
      bottomNavigationBar: BottomAppBar(
        color: Colors.white,
        shape: const CircularNotchedRectangle(),
        notchMargin: 8,
        padding: EdgeInsets.zero,
        height: 68,
        child: Row(children: [
          _tab(0, Icons.home_outlined, Icons.home_rounded, tr('Главная')),
          _tab(1, Icons.grid_view_outlined, Icons.grid_view_rounded, tr('Каталог')),
          const SizedBox(width: 64),
          _tab(2, Icons.smart_toy_outlined, Icons.smart_toy, tr('Бот')),
          _tab(3, Icons.person_outline, Icons.person, tr('Профиль')),
        ]),
      ),
    );
  }

  Widget _tab(int i, IconData icon, IconData active, String label) {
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
            duration: const Duration(milliseconds: 200),
            child: Icon(on ? active : icon, color: on ? AppColors.skyInk : AppColors.muted),
          ),
          const SizedBox(height: 2),
          Text(label, style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: on ? AppColors.skyInk : AppColors.muted)),
        ]),
      ),
      ),
    );
  }
}
