import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'api.dart';

/// Uncaught Dart errors go to the server (POST /client-errors), which masks personal data and forwards them to
/// GlitchTip/Sentry (ADR-0014). No SDK and no key in the app. Debug builds only print. At most 10 reports per run,
/// the same message once.
class CrashReport {
  static const version = String.fromEnvironment('APP_VERSION', defaultValue: '1.0.0');
  static final _seen = <String>{};

  static String get _source {
    if (kIsWeb) return 'app-web';
    return switch (defaultTargetPlatform) {
      TargetPlatform.android => 'android',
      TargetPlatform.iOS => 'ios',
      _ => 'app',
    };
  }

  static void install() {
    final previous = FlutterError.onError;
    FlutterError.onError = (details) {
      previous?.call(details);
      send(details.exceptionAsString(), details.stack, screen: details.library ?? '');
    };
    PlatformDispatcher.instance.onError = (error, stack) {
      send(error.toString(), stack);
      return true; // handled: the app keeps running
    };
  }

  static Future<void> send(String message, StackTrace? stack, {String screen = ''}) async {
    if (kDebugMode || _seen.length >= 10 || !_seen.add(message)) return;
    final trace = stack?.toString() ?? '';
    try {
      await http
          .post(Uri.parse('$apiUrl/client-errors'),
              headers: {'Content-Type': 'application/json'},
              body: jsonEncode({
                'source': _source,
                'message': message.length > 1000 ? message.substring(0, 1000) : message,
                'stack': trace.length > 8000 ? trace.substring(0, 8000) : trace,
                'page': screen.length > 300 ? screen.substring(0, 300) : screen,
                'version': version,
              }))
          .timeout(const Duration(seconds: 10));
    } catch (_) {
      // reporting must never crash the app
    }
  }
}
