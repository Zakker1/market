import 'dart:math' as math;

import 'package:flutter/scheduler.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:material_ui/material_ui.dart';

import 'category_art_data.dart';
import 'theme.dart';
import 'widgets.dart';

/// Animated illustration of a top-level category: the same drawings and motion as the website
/// (tools/gen_category_art.py). A still base plus moving parts; a tap makes everything move twice as fast
/// for a moment and the picture hops. With the system's "remove animations" setting the picture stands still.
class CategoryArt extends StatefulWidget {
  const CategoryArt({super.key, required this.slug, this.width = 96, this.playing = true, this.scene = false});
  final String slug;

  /// True takes the drawing from the scenes of the home page blocks (sale, buy, exchange, fair, ...).
  final bool scene;
  final double width;

  /// False keeps the picture still (for example while its list is not on screen).
  final bool playing;

  static bool has(String slug) => categoryArt.containsKey(slug);

  @override
  State<CategoryArt> createState() => CategoryArtState();
}

class CategoryArtState extends State<CategoryArt> with SingleTickerProviderStateMixin {
  late final Ticker _ticker = createTicker(_tick);
  final _time = ValueNotifier<double>(0);
  Duration _last = Duration.zero;
  double _speed = 1;
  double _boostLeft = 0;
  bool _still = false;

  ArtSpec get _spec => widget.scene ? sceneArt[widget.slug]! : categoryArt[widget.slug] ?? categoryArt['other']!;

  void _tick(Duration now) {
    final dt = (now - _last).inMicroseconds / 1e6;
    _last = now;
    if (_boostLeft > 0) {
      _boostLeft -= dt;
      _speed = _boostLeft > 0 ? 2.2 : 1;
    }
    _time.value += dt * _speed;
  }

  /// Called by the tile on tap: a short burst of faster motion.
  void boost() {
    if (_still) return;
    _boostLeft = 1.4;
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _still = reduceMotion(context);
    _sync();
  }

  @override
  void didUpdateWidget(CategoryArt oldWidget) {
    super.didUpdateWidget(oldWidget);
    _sync();
  }

  void _sync() {
    final run = widget.playing && !_still;
    if (run && !_ticker.isActive) {
      _last = Duration.zero;
      _ticker.start();
    } else if (!run && _ticker.isActive) {
      _ticker.stop();
    }
  }

  @override
  void dispose() {
    _ticker.dispose();
    _time.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final spec = _spec;
    final w = widget.width, h = w * spec.height / spec.width, k = w / spec.width;
    // Outlines and the ground shadow follow the text colour, as on the website (currentColor)
    final theme = SvgTheme(currentColor: context.pal.text);
    Widget layer(String body) => SvgPicture.string(artSvg(body, spec.width, spec.height, spec.x, spec.y), width: w, height: h, theme: theme, allowDrawingOutsideViewBox: true);
    return ExcludeSemantics(
      child: SizedBox(
        width: w,
        height: h,
        child: Stack(clipBehavior: Clip.none, children: [
          layer(spec.base),
          for (final p in spec.parts)
            RepaintBoundary(
              child: ValueListenableBuilder<double>(
                valueListenable: _time,
                child: layer(p.svg),
                builder: (context, t, child) => _moved(p, t, k, child!),
              ),
            ),
        ]),
      ),
    );
  }

  Widget _moved(ArtPart p, double t, double k, Widget child) {
    if (p.kind == 'still') return child;
    if (_still) {
      return child; // drawn in its resting place, fully visible
    }
    final f = (((t - p.delay) / p.dur) % 1 + 1) % 1;
    final m = _Motion.of(p.kind, f, p.amp, p.dx);
    final ox = (p.ox - _spec.x) * k, oy = (p.oy - _spec.y) * k; // pivot inside the fitted view box
    final matrix = Matrix4.identity()
      ..translateByDouble(ox + m.dx * k, oy + m.dy * k, 0, 1)
      ..rotateZ(m.angle * math.pi / 180)
      ..scaleByDouble(m.sx, m.sy, 1, 1)
      ..translateByDouble(-ox, -oy, 0, 1);
    final moved = Transform(transform: matrix, child: child);
    return m.opacity >= 1 ? moved : Opacity(opacity: m.opacity.clamp(0, 1), child: moved);
  }
}

/// One frame of a motion kind at phase [f] (0..1): the same curves as the CSS keyframes.
class _Motion {
  const _Motion({this.angle = 0, this.dx = 0, this.dy = 0, this.sx = 1, this.sy = 1, this.opacity = 1});
  final double angle, dx, dy, sx, sy, opacity;

  static double _wave(double f) => (1 - math.cos(2 * math.pi * f)) / 2; // 0 → 1 → 0

  /// Piecewise linear through (position, value) stops.
  static double _keys(double f, List<(double, double)> stops) {
    for (var i = 1; i < stops.length; i++) {
      final (x1, v1) = stops[i];
      final (x0, v0) = stops[i - 1];
      if (f <= x1) return x1 == x0 ? v1 : v0 + (v1 - v0) * Curves.easeInOut.transform((f - x0) / (x1 - x0));
    }
    return stops.last.$2;
  }

  static _Motion of(String kind, double f, double amp, double dx) {
    switch (kind) {
      case 'spin':
        return _Motion(angle: 360 * f);
      case 'swing':
        return _Motion(angle: -amp * math.cos(2 * math.pi * f));
      case 'bob':
        return _Motion(dy: amp * _wave(f));
      case 'slide':
        return _Motion(dx: dx * _wave(f), dy: amp * _wave(f));
      case 'swap':
        // Over one arc to the other place, a pause, and back along the opposite arc (as the CSS keyframes)
        if (f < .12 || f >= .94) return const _Motion();
        if (f >= .44 && f < .62) return _Motion(dx: dx);
        final there = f < .44;
        final t = Curves.easeInOut.transform(there ? (f - .12) / .32 : (f - .62) / .32);
        final arc = math.sin(math.pi * t);
        return there ? _Motion(dx: dx * t, dy: amp * arc) : _Motion(dx: dx * (1 - t), dy: -amp * arc);
      case 'hop':
        return _Motion(
          dy: amp * _keys(f, [(0, 0), (.55, 0), (.7, 1), (.85, .3), (1, 0)]),
          angle: _keys(f, [(0, 0), (.55, 0), (.7, -4), (.85, 2), (1, 0)]),
        );
      case 'bounce':
        final up = math.sin(math.pi * f);
        final squash = f < .12 || f > .88 ? 1 - (f < .5 ? f : 1 - f) / .12 : 0.0;
        return _Motion(dy: amp * up * up, sx: 1 + .08 * squash, sy: 1 - .1 * squash);
      case 'pop':
        final s = _keys(f, [(0, .88), (.4, 1.06), (.6, 1), (1, .88)]);
        return _Motion(sx: s, sy: s, opacity: .85 + .15 * _wave(f));
      case 'blink':
        return _Motion(opacity: _keys(f, [(0, .2), (.4, .2), (.5, 1), (.9, 1), (1, .2)]));
      case 'twinkle':
        final w = _wave(f);
        return _Motion(sx: .45 + .65 * w, sy: .45 + .65 * w, opacity: .35 + .65 * w);
      case 'float':
        return _Motion(dy: 6 - 18 * Curves.easeOut.transform(f), opacity: _keys(f, [(0, 0), (.25, 1), (1, 0)]));
      case 'grow':
        return _Motion(sy: .55 + .45 * _wave(f));
      case 'hammer':
        return _Motion(angle: _keys(f, [(0, -22), (.55, -22), (.7, 8), (.76, 2), (.82, 8), (1, -22)]));
    }
    return const _Motion();
  }
}
