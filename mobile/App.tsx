import { useEffect, useState } from "react";
import {
  ActivityIndicator, FlatList, Pressable, SafeAreaView, StatusBar, StyleSheet, Text, TextInput, View,
} from "react-native";
import { api, Listing, Match, money } from "./src/api";
import { colors, hsl, matchColor, matchLabel } from "./src/theme";

type Tab = "home" | "catalog" | "bot" | "profile";

export default function App() {
  const [tab, setTab] = useState<Tab>("home");
  return (
    <SafeAreaView style={s.root}>
      <StatusBar barStyle={tab === "home" || tab === "bot" ? "light-content" : "dark-content"} />
      <View style={{ flex: 1 }}>
        {tab === "home" && <Home onSearch={() => setTab("catalog")} />}
        {tab === "catalog" && <Catalog />}
        {tab === "bot" && <Bot />}
        {tab === "profile" && <Profile />}
      </View>
      <View style={s.tabbar}>
        {([
          ["home", "Главная"], ["catalog", "Каталог"], ["bot", "Бот"], ["profile", "Профиль"],
        ] as [Tab, string][]).map(([key, label]) => (
          <Pressable key={key} onPress={() => setTab(key)} style={s.tab}>
            <View style={[s.tabDot, tab === key && { backgroundColor: colors.sky }]} />
            <Text style={[s.tabText, tab === key && { color: colors.sky }]}>{label}</Text>
          </Pressable>
        ))}
      </View>
    </SafeAreaView>
  );
}

function useListings(params: Record<string, string> = {}) {
  const [items, setItems] = useState<Listing[] | null>(null);
  const [error, setError] = useState("");
  const key = JSON.stringify(params);
  useEffect(() => {
    api.search(params).then(setItems).catch((e) => setError(String(e)));
  }, [key]);
  return { items, error };
}

function Home({ onSearch }: { onSearch: () => void }) {
  const { items, error } = useListings({ direction: "sale" });
  return (
    <FlatList
      data={items ?? []}
      keyExtractor={(x) => x.id}
      numColumns={2}
      columnWrapperStyle={{ gap: 10, paddingHorizontal: 16 }}
      contentContainerStyle={{ gap: 10, paddingBottom: 24 }}
      ListHeaderComponent={
        <View style={s.hero}>
          <Text style={s.brand}>Sauda</Text>
          <Text style={s.heroTitle}>Найдём то, что вы ищете</Text>
          <Pressable style={s.heroSearch} onPress={onSearch}>
            <Text style={{ color: colors.muted }}>iPhone 15 Pro, диван, шины R17…</Text>
          </Pressable>
          <Text style={s.sectionDark}>Свежие объявления</Text>
        </View>
      }
      ListEmptyComponent={<State error={error} loading={!items} />}
      renderItem={({ item }) => <Card item={item} />}
    />
  );
}

function Catalog() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const { items, error } = useListings(query ? { q: query } : {});
  return (
    <View style={{ flex: 1 }}>
      <View style={s.bar}>
        <TextInput
          value={q} onChangeText={setQ} onSubmitEditing={() => setQuery(q)}
          placeholder="Поиск по объявлениям" style={s.input} returnKeyType="search"
        />
      </View>
      <FlatList
        data={items ?? []}
        keyExtractor={(x) => x.id}
        numColumns={2}
        columnWrapperStyle={{ gap: 10, paddingHorizontal: 16 }}
        contentContainerStyle={{ gap: 10, paddingVertical: 12 }}
        ListEmptyComponent={<State error={error} loading={!items} empty="Ничего не нашлось" />}
        renderItem={({ item }) => <Card item={item} />}
      />
    </View>
  );
}

function Bot() {
  const [text, setText] = useState("Куплю 15 ноутбуков ThinkPad до 2,7 млн");
  const [matches, setMatches] = useState<Match[] | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      const params = await api.botParse(text);
      setMatches(await api.botMatches(params));
    } finally {
      setBusy(false);
    }
  };
  return (
    <FlatList
      data={matches ?? []}
      keyExtractor={(m, i) => m.type + i}
      contentContainerStyle={{ gap: 12, paddingBottom: 24 }}
      ListHeaderComponent={
        <View style={s.hero}>
          <Text style={s.heroTitle}>Опишите, что нужно</Text>
          <TextInput value={text} onChangeText={setText} multiline style={[s.input, { minHeight: 70 }]} />
          <Pressable style={s.btn} onPress={run}>
            {busy ? <ActivityIndicator color={colors.ink} /> : <Text style={s.btnText}>Найти</Text>}
          </Pressable>
        </View>
      }
      renderItem={({ item }) => (
        <View style={[s.match, { borderLeftColor: matchColor[item.type] }]}>
          <Text style={{ fontWeight: "800", color: matchColor[item.type] }}>{matchLabel[item.type]}</Text>
          <Text style={{ color: colors.muted, marginVertical: 4 }}>{item.reason}</Text>
          {item.listings.map((x) => (
            <Text key={x.id} style={{ color: colors.text }}>• {x.title} · {x.city} · {money(x.price)}</Text>
          ))}
          <Text style={{ fontWeight: "800", marginTop: 6 }}>Итого {money(item.total_price)}</Text>
        </View>
      )}
    />
  );
}

function Profile() {
  return (
    <View style={[s.center, { padding: 24 }]}>
      <Text style={{ fontSize: 22, fontWeight: "800", color: colors.text }}>Вход по SMS</Text>
      <Text style={{ color: colors.muted, textAlign: "center", marginTop: 8 }}>
        Экран входа подключим к /api/v1/auth на следующем шаге.
      </Text>
    </View>
  );
}

function Card({ item }: { item: Listing }) {
  return (
    <View style={s.card}>
      <View style={[s.thumb, { backgroundColor: hsl(item.hue) }]} />
      <View style={{ padding: 10 }}>
        <Text style={s.price}>{item.direction === "exchange" ? "Обмен" : money(item.price)}</Text>
        <Text numberOfLines={2} style={{ color: colors.text }}>{item.title}</Text>
        <Text style={{ color: colors.muted, fontSize: 12, marginTop: 4 }}>{item.city}</Text>
      </View>
    </View>
  );
}

function State({ loading, error, empty }: { loading: boolean; error?: string; empty?: string }) {
  if (error) return <Text style={s.state}>Нет связи с сервером: {error}</Text>;
  if (loading) return <ActivityIndicator style={{ marginTop: 40 }} color={colors.sky} />;
  return <Text style={s.state}>{empty ?? ""}</Text>;
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  hero: { backgroundColor: colors.ink, padding: 20, paddingTop: 28, gap: 14, marginBottom: 6 },
  brand: { color: colors.sky2, fontWeight: "800", fontSize: 20 },
  heroTitle: { color: "#fff", fontWeight: "800", fontSize: 28, lineHeight: 32 },
  heroSearch: { backgroundColor: "#fff", borderRadius: 16, padding: 14 },
  sectionDark: { color: "#fff", fontWeight: "800", fontSize: 18, marginTop: 8 },
  bar: { padding: 16, paddingBottom: 0 },
  input: { backgroundColor: "#fff", borderRadius: 14, padding: 14, borderWidth: 1, borderColor: colors.line, fontSize: 16 },
  btn: { backgroundColor: colors.sun, borderRadius: 999, padding: 14, alignItems: "center" },
  btnText: { color: colors.ink, fontWeight: "800", fontSize: 16 },
  card: { flex: 1, backgroundColor: colors.card, borderRadius: 16, overflow: "hidden" },
  thumb: { aspectRatio: 4 / 3 },
  price: { fontWeight: "800", fontSize: 16, color: colors.text },
  match: { marginHorizontal: 16, backgroundColor: "#fff", borderRadius: 16, padding: 14, borderLeftWidth: 5 },
  tabbar: { flexDirection: "row", borderTopWidth: 1, borderTopColor: colors.line, backgroundColor: "#fff" },
  tab: { flex: 1, alignItems: "center", paddingVertical: 10, gap: 4 },
  tabDot: { width: 22, height: 4, borderRadius: 2, backgroundColor: colors.line },
  tabText: { fontSize: 12, fontWeight: "600", color: colors.muted },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  state: { textAlign: "center", color: colors.muted, marginTop: 40, paddingHorizontal: 24 },
});
