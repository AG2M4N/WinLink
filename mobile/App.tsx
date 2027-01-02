import "./src/polyfills";
import * as DocumentPicker from "expo-document-picker";
import * as Linking from "expo-linking";
import { ShareIntentProvider, useShareIntentContext } from "expo-share-intent";
import * as Sharing from "expo-sharing";
import { StatusBar } from "expo-status-bar";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import {
  ActivityIndicator, Alert, Appearance, GestureResponderEvent, Image, ImageSourcePropType, ImageStyle, LayoutRectangle, NativeScrollEvent,
  NativeSyntheticEvent, PanResponder, Platform, Pressable, ScrollView, StyleProp, StyleSheet, Text, TextInput, TextStyle, View, ViewStyle,
} from "react-native";
import Animated, {
  Easing, FadeIn, FadeInDown, FadeInUp, FadeOut, FadeOutDown, FadeOutUp, FlipInXUp, interpolateColor, LayoutAnimationConfig, LinearTransition,
  SharedValue, SlideInDown, SlideOutDown, useAnimatedStyle, useSharedValue, withSequence, withSpring, withTiming,
} from "react-native-reanimated";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import Native from "./modules/winlink-native";
import * as Clipboard from "expo-clipboard";
import { AutoClipView, ClipItem, controller, DeviceView, PrinterView, RemoteView, Snapshot, TransferView } from "./src/controller";
import { UpdateView } from "./src/updates";

// ---------------------------------------------------------------- look
// Black whatever theme the phone uses, with a few bold colours in flat blocks and one yellow for the thing
// to press: the same look as on the computers (src/webui/index.html).
const c = {
  bg: "#0E0E0E", card: "#161616", raised: "#242424", line: "#2A2A2A", edge: "#505050",
  text: "#FFFFFF", text2: "#A8A8A8", text3: "#8B8B8B", ink: "#0E0E0E",            // ink: text on the light colours
  yellow: "#F7EB67", yellowSide: "#8F8637", indigo: "#564FD6", violet: "#2D1C99", purple: "#7D59BC", plum: "#523786",
  green: "#71A378", pink: "#D58198", mint: "#EDF8F1", mintSide: "#7E8F85", olive: "#656D39", rust: "#703D32",
  good: "#86BF8E", warn: "#F7EB67", bad: "#E592A8",
} as const;
type Tone = "yellow" | "indigo" | "violet" | "purple" | "plum" | "green" | "pink" | "mint" | "olive" | "rust";
const isLight = (tone: Tone) => ["yellow", "green", "pink", "mint"].includes(tone);
// A connected computer's colour: one for its kind, and another for a second one of that kind
const TONES: Record<string, [Tone, Tone]> = { windows: ["indigo", "violet"], mac: ["purple", "plum"], linux: ["rust", "olive"] };
const SERIF = Platform.select({ ios: "ui-serif", default: "serif" });
Appearance.setColorScheme("dark");                 // the keyboard and Android's own dialogs too

// ---------------------------------------------------------------- motion
// The same rules as on the computers: nothing jumps. What's new fades in, what's gone fades out, and everything around
// it glides to its new place and size. It runs on the phone's drawing thread, so it stays smooth while files are being
// encrypted. With the phone's "Remove animations", everything simply is where it should be.
const SOFT = Easing.bezier(0.2, 0.85, 0.25, 1);       // quick off, slow to stop: for colours and what comes in
const EVEN = Easing.bezier(0.3, 0.3, 0.2, 1);         // a soft start too: for what changes place or size (never more than a tenth of the way in one frame)
const GLIDE = LinearTransition.duration(450).easing(EVEN);
const COME = FadeIn.duration(260).delay(50);
const GO = FadeOut.duration(130);
const BOUNCE = { duration: 420, dampingRatio: 0.72 } as const;
const roll = (by: number) => ({ opacity: 0, transform: [{ translateY: by }] as [{ translateY: number }] });
const ROLL_UP = [FadeInDown.duration(280).withInitialValues(roll(13)), FadeOutUp.duration(150).withTargetValues(roll(-13))] as const;
const ROLL_DOWN = [FadeInUp.duration(280).withInitialValues(roll(-13)), FadeOutDown.duration(150).withTargetValues(roll(13))] as const;

const useSnapshot = () => {
  const cache = useRef<Snapshot>(controller.snapshot());
  return useSyncExternalStore(
    (f) => controller.subscribe(() => {
      cache.current = controller.snapshot();
      f();
    }),
    () => cache.current,
  );
};

export default function App() {
  return (
    <SafeAreaProvider>
      <ShareIntentProvider options={{ resetOnBackground: true }}>
        <Main />
      </ShareIntentProvider>
    </SafeAreaProvider>
  );
}

const TABS = ["devices", "trackpad", "files", "clipboard", "sound", "settings"] as const;
type Tab = (typeof TABS)[number];

function Main() {
  const snap = useSnapshot();
  const [tab, setTabNow] = useState<Tab>("devices");
  const from = useRef(1);                       // the side a page comes in from: where its tab is
  const setTab = (t: Tab) => {
    from.current = TABS.indexOf(t) < TABS.indexOf(tab) ? -1 : 1;
    setTabNow(t);
  };
  const [fileTarget, setFileTarget] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const share = useShareIntentContext();
  const url = Linking.useURL();

  useEffect(() => {
    void controller.start();
  }, []);

  useEffect(() => {
    if (!snap.notice) return;
    setNotice(snap.notice.text);
    const t = setTimeout(() => setNotice(null), 5000);
    return () => clearTimeout(t);
  }, [snap.notice?.at]);

  // winlink://send-clipboard (an iPhone Shortcut on Back Tap, or any automation)
  useEffect(() => {
    if (!url || !/send-clipboard/.test(url)) return;
    let tries = 0;
    const t = setInterval(() => {
      tries += 1;
      if (controller.node?.connected().length || tries > 16) {
        clearInterval(t);
        void controller.sendClipboard();
      }
    }, 500);
    return () => clearInterval(t);
  }, [url]);

  const counts = {
    devices: snap.devices.filter((d) => d.state === "pairing").length,
    files: snap.transfers.filter((t) => t.state === "active").length,
  };

  const on = snap.devices.filter((d) => d.state === "on");

  return (
    <SafeAreaView style={st.safe}>
      <StatusBar style="light" />
      <View style={st.header}>
        <View style={st.avatar}><Text style={st.avatarText}>{[...(snap.me.name || "?")][0]}</Text></View>
        <View style={{ flex: 1 }}>
          <Text style={st.headerName} numberOfLines={1}>{snap.me.name || "WinLink"}</Text>
          <Text style={st.headerSub} numberOfLines={1}>{on.length ? `Connected to ${on.map((d) => d.name).join(", ")}` : "Not connected"}</Text>
        </View>
        <View style={st.pill} accessibilityLabel={`${on.length} connected`}>
          <View style={[st.coin, !on.length && { backgroundColor: c.edge }]}><Image source={TAB_ICONS.devices} style={st.coinIcon} /></View>
          <Count n={on.length} style={st.pillText} />
        </View>
      </View>
      {share.hasShareIntent ? <ShareSheet snap={snap} /> : null}
      {snap.ready && tab === "trackpad" ? <Slide key={tab} from={from.current} style={{ flex: 1 }}><TrackpadPage snap={snap} /></Slide> : (
      <Scroll key={tab}>
        {!snap.ready ? <ActivityIndicator color={c.yellow} style={{ marginTop: 40 }} /> : null}
        {snap.ready ? (
          <Slide from={from.current}>
            {tab === "devices" ? <Devices snap={snap} onSend={(id) => { setFileTarget(id); setTab("files"); }} /> : null}
            {tab === "files" ? <Files snap={snap} target={fileTarget} setTarget={setFileTarget} /> : null}
            {tab === "clipboard" ? <ClipboardPage snap={snap} /> : null}
            {tab === "sound" ? <Sound snap={snap} /> : null}
            {tab === "settings" ? <Settings snap={snap} /> : null}
          </Slide>
        ) : null}
      </Scroll>
      )}
      {notice ? (
        <Animated.View style={st.toast} entering={FadeInDown.springify().duration(300).dampingRatio(0.75)} exiting={FadeOutDown.duration(180)}>
          <Pressable onPress={() => setNotice(null)}>
            <View style={[st.behind, { backgroundColor: c.mintSide }]} />
            <Text style={st.toastText}>{notice}</Text>
          </Pressable>
        </Animated.View>
      ) : null}
      <TabBar tab={tab} counts={counts} onTab={setTab} />
    </SafeAreaView>
  );
}

/** The tabs along the bottom: the yellow marker slides to the one that opens, and its icon hops. */
function TabBar({ tab, counts, onTab }: { tab: Tab; counts: Partial<Record<Tab, number>>; onTab: (t: Tab) => void }) {
  const i = TABS.indexOf(tab);
  const [width, setWidth] = useState(0);
  const at = useSharedValue(i);
  useEffect(() => { at.value = withSpring(i, BOUNCE); }, [i]);
  const one = width / TABS.length;
  const mark = useAnimatedStyle(() => ({ transform: [{ translateX: one * (at.value + 0.5) - 15 }] }), [one]);
  const glow = useAnimatedStyle(() => ({ transform: [{ translateX: one * (at.value + 0.5) - 38 }] }), [one]);
  return (
    <View style={st.tabs} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      {width ? <><Animated.Image source={GLOW} style={[st.glow, glow]} /><Animated.View style={[st.tabMark, mark]} /></> : null}
      {TABS.map((t) => (
        <Pressable key={t} onPress={() => onTab(t)} style={st.tab} accessibilityRole="tab" accessibilityState={{ selected: tab === t }}>
          <Hop on={tab === t}>
            <Image source={TAB_ICONS[t]} style={[st.tabIcon, { tintColor: tab === t ? c.text : c.text3 }]} />
            {counts[t] ? <Animated.View style={st.badge} entering={COME} exiting={GO}><Count n={counts[t]} style={st.badgeText} /></Animated.View> : null}
          </Hop>
          <Text style={[st.tabText, tab === t && { color: c.text }]} numberOfLines={1}>{t}</Text>
        </Pressable>
      ))}
    </View>
  );
}
function Hop({ on, children }: { on: boolean; children: React.ReactNode }) {
  const size = useSharedValue(1);
  useEffect(() => { if (on) size.value = withSequence(withTiming(0.78, { duration: 80 }), withSpring(1, BOUNCE)); }, [on]);
  return <Animated.View style={useAnimatedStyle(() => ({ transform: [{ scale: size.value }] }))}>{children}</Animated.View>;
}

const TAB_ICONS = {
  devices: require("./assets/tabs/devices.png"),
  trackpad: require("./assets/tabs/trackpad.png"),
  files: require("./assets/tabs/files.png"),
  clipboard: require("./assets/tabs/clipboard.png"),
  sound: require("./assets/tabs/sound.png"),
  settings: require("./assets/tabs/settings.png"),
} as const;
const ART = {
  pc: require("./assets/art/pc.png"),
  mac: require("./assets/art/mac.png"),
  files: require("./assets/art/files.png"),
  clipboard: require("./assets/art/clipboard.png"),
  sound: require("./assets/art/sound.png"),
} as const;
const GRID = require("./assets/art/grid.png");
const GLOW = require("./assets/art/glow.png");
const LIGHT = require("./assets/art/light.png");

interface PageProps {
  snap: Snapshot;
}

// ---------------------------------------------------------------- pieces
/** "primary" is the page's next step: yellow, on a solid edge it sinks into. On a light block: "ink", and "inkQuiet" beside it. */
function Button({ title, onPress, kind = "plain", disabled }: { title: string; onPress: () => void; kind?: "plain" | "primary" | "ink" | "inkQuiet" | "quiet" | "danger"; disabled?: boolean }) {
  const raised = kind === "primary" || kind === "ink";
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" style={[raised && st.btnRoom, disabled && { opacity: 0.45 }]}>
      {({ pressed }) => (
        <>
          {raised ? <View style={[st.behind, { backgroundColor: kind === "ink" ? "rgba(0,0,0,0.38)" : c.yellowSide, right: 0, bottom: 0 }]} /> : null}
          <View style={[st.btn, kind === "primary" && { backgroundColor: c.yellow, borderWidth: 0 }, kind === "ink" && { backgroundColor: c.ink, borderWidth: 0 },
            (kind === "quiet" || kind === "inkQuiet") && st.btnQuiet, pressed && (raised ? st.sunk : { opacity: 0.6 })]}>
            <Text style={[st.btnText, (kind === "primary" || kind === "inkQuiet") && { color: c.ink }, kind === "quiet" && { color: c.text2 }, kind === "danger" && { color: c.bad }]}>{title}</Text>
          </View>
        </>
      )}
    </Pressable>
  );
}

/** 0 to 1, gliding there when `on` changes. */
function useGlide(on: boolean, ms = 260) {
  const at = useSharedValue(on ? 1 : 0);
  useEffect(() => { at.value = withTiming(on ? 1 : 0, { duration: ms, easing: SOFT }); }, [on]);
  return at;
}

function Toggle({ value, onChange }: { value: boolean; onChange: (v: boolean) => void }) {
  const lit = useGlide(value, 200);
  const at = useSharedValue(value ? 1 : 0);
  useEffect(() => { at.value = withSpring(value ? 1 : 0, BOUNCE); }, [value]);
  const box = useAnimatedStyle(() => ({ backgroundColor: interpolateColor(lit.value, [0, 1], [c.ink, c.yellow]), borderColor: interpolateColor(lit.value, [0, 1], ["#6A6A6A", c.yellow]) }));
  const knob = useAnimatedStyle(() => ({ backgroundColor: interpolateColor(lit.value, [0, 1], ["#9A9A9A", c.ink]), transform: [{ translateX: at.value * 20 }] }));
  return (
    <Pressable onPress={() => onChange(!value)} hitSlop={12} accessibilityRole="switch" accessibilityState={{ checked: value }}>
      <Animated.View style={[st.toggle, box]}><Animated.View style={[st.knob, knob]} /></Animated.View>
    </Pressable>
  );
}

/** A part of a page: it glides when something around it changes, and so does its size when something in it does. What's
 *  below a text that can get another number of lines has to be a part of its own, or it jumps when that happens. */
function Part({ children, style }: { children: React.ReactNode; style?: StyleProp<ViewStyle> }) {
  return <Animated.View layout={GLIDE} entering={COME} exiting={GO} style={style}>{children}</Animated.View>;
}
const Card = ({ children, style }: { children: React.ReactNode; style?: StyleProp<ViewStyle> }) => <Part style={[st.card, style]}>{children}</Part>;

/** A flat block of one colour with a faint grid: the bold part of a page. No tone: switched off, so it's black.
 *  The colour rises into it from below, and drains. */
function Block({ tone, children, style }: { tone: Tone | null; children: React.ReactNode; style?: StyleProp<ViewStyle> }) {
  const last = useRef<Tone>(tone ?? "violet");      // it drains in the colour it had
  if (tone) last.current = tone;
  const full = useGlide(!!tone, 560);
  const light = isLight(last.current);
  return (
    <Part style={[st.block, style]}>
      <Animated.View style={[st.fill, { backgroundColor: c[last.current] }, useAnimatedStyle(() => ({ transform: [{ scaleY: full.value }] }))]} />
      <Animated.Image source={GRID} style={[st.grid, light ? { tintColor: c.ink } : null, useAnimatedStyle(() => ({ opacity: 0.35 + 0.65 * full.value }))]} />
      {children}
    </Part>
  );
}
/** Text on a block that can be switched off: black on a light colour, white without it. */
function Ink({ on, off = c.text, style, children, lines }: { on: boolean; off?: string; style?: StyleProp<TextStyle>; children: React.ReactNode; lines?: number }) {
  const at = useGlide(on);
  return <Animated.Text style={[style, useAnimatedStyle(() => ({ color: interpolateColor(at.value, [0, 1], [off, c.ink]) }))]} numberOfLines={lines}>{children}</Animated.Text>;
}
/** A drawing that dims while what it stands for is off. */
function Art({ source, lit, style }: { source: ImageSourcePropType; lit: boolean; style: StyleProp<ImageStyle> }) {
  const at = useGlide(lit, 420);
  return <Animated.Image source={source} resizeMode="contain" style={[style, useAnimatedStyle(() => ({ opacity: 0.35 + 0.65 * at.value, transform: [{ scale: 0.94 + 0.06 * at.value }] }))]} />;
}
/** A number that rolls over when it changes. */
function Count({ n, style }: { n: number; style: StyleProp<TextStyle> }) {
  const was = useRef(n);
  const [come, go] = n >= was.current ? ROLL_UP : ROLL_DOWN;
  useEffect(() => { was.current = n; }, [n]);
  return <LayoutAnimationConfig skipEntering><Animated.Text key={n} style={style} entering={come} exiting={go}>{n}</Animated.Text></LayoutAnimationConfig>;
}
function Progress({ frac, back, fill = c.yellow }: { frac: number; back?: string; fill?: string }) {
  const at = useSharedValue(frac);
  useEffect(() => { at.value = withTiming(Math.max(0.02, frac), { duration: 500, easing: Easing.linear }); }, [frac]);
  return (
    <View style={[st.bar, back ? { backgroundColor: back } : null]}>
      <Animated.View style={[st.barFill, { backgroundColor: fill }, useAnimatedStyle(() => ({ transform: [{ scaleX: at.value }] }))]} />
    </View>
  );
}

/** A page slides in from the side its tab is on. What it's made of is there already: only later changes animate. */
function Slide({ from, children, style }: { from: number; children: React.ReactNode; style?: StyleProp<ViewStyle> }) {
  const at = useSharedValue(0);
  const side = useRef(from).current;
  useEffect(() => { at.value = withTiming(1, { duration: 320, easing: SOFT }); }, []);
  const move = useAnimatedStyle(() => ({ opacity: at.value, transform: [{ translateX: (1 - at.value) * side * 44 }] }));
  return <LayoutAnimationConfig skipEntering skipExiting><Animated.View style={[style, move]}>{children}</Animated.View></LayoutAnimationConfig>;
}
/** A page that gets shorter keeps its height for as long as you're scrolled down there, so nothing slides away under your finger. */
function Scroll({ children }: { children: React.ReactNode }) {
  const [floor, setFloor] = useState(0);
  const rest = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const { contentOffset, layoutMeasurement } = e.nativeEvent;
    setFloor(contentOffset.y > 0 ? Math.round(contentOffset.y + layoutMeasurement.height) : 0);
  };
  return (
    <ScrollView contentContainerStyle={[st.page, { minHeight: floor }]} keyboardShouldPersistTaps="handled" onScrollEndDrag={rest} onMomentumScrollEnd={rest}>
      {children}
    </ScrollView>
  );
}

/** The white marker behind the one that's chosen: it starts out there, and slides when another one is. */
function ChipMark({ spot }: { spot: LayoutRectangle }) {
  const x = useSharedValue(spot.x);
  const y = useSharedValue(spot.y);
  const w = useSharedValue(spot.width);
  useEffect(() => {
    for (const [v, to] of [[x, spot.x], [y, spot.y], [w, spot.width]] as const) v.value = withTiming(to, { duration: 340, easing: EVEN });
  }, [spot.x, spot.y, spot.width]);
  return <Animated.View style={[st.chipMark, useAnimatedStyle(() => ({ width: w.value, transform: [{ translateX: x.value }, { translateY: y.value }] }))]} />;
}
/** One of several. Where the chosen one is, is only known once it's drawn: until the marker is there, it's white by
 *  itself. (Its text is black from the start, so without that it couldn't be read for a moment.) */
function Chips<T extends string>({ options, value, onChange }: { options: [T, string][]; value: T | null; onChange: (v: T) => void }) {
  const [spots, setSpots] = useState<Record<string, LayoutRectangle>>({});
  const spot = value === null ? undefined : spots[value];
  return (
    <View style={st.chips}>
      {spot ? <ChipMark spot={spot} /> : null}
      {options.map(([v, label]) => (
        <Pressable key={v} onPress={() => onChange(v)} style={[st.chip, v === value && (spot ? st.chipOn : st.chipFull)]} accessibilityState={{ selected: v === value }}
          onLayout={(e) => { const at = e.nativeEvent.layout; setSpots((all) => ({ ...all, [v]: at })); }}>
          <Ink on={v === value} style={st.chipText} lines={1}>{label}</Ink>
        </Pressable>
      ))}
    </View>
  );
}

function Title({ children, lead }: { children: string; lead: string }) {
  return (
    <>
      <Text style={st.h1} accessibilityRole="header">{children}</Text>
      <Text style={st.lead}>{lead}</Text>
    </>
  );
}

function Section({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <Part style={{ marginTop: 24 }}>
      <View style={st.sectionHead}>
        <Text style={st.h2} accessibilityRole="header">{title}</Text>
        {right}
      </View>
      {children}
    </Part>
  );
}

const osLabel = (os: string) => ({ mac: "Mac", windows: "Windows PC", linux: "Linux", android: "Android", ios: "iPhone" } as Record<string, string>)[os] ?? "Computer";
const artOf = (os: string) => (os === "mac" ? ART.mac : ART.pc);
const ago = (ts: number) => {
  const s = (Date.now() - ts) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return new Date(ts).toLocaleDateString([], { day: "numeric", month: "short" });
};
const human = (n: number) => (n >= 2 ** 30 ? `${(n / 2 ** 30).toFixed(1)} GB` : n >= 2 ** 20 ? `${(n / 2 ** 20).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

// ---------------------------------------------------------------- devices
function Devices({ snap, onSend }: PageProps & { onSend: (id: string) => void }) {
  const [addr, setAddr] = useState("");
  const pairing = snap.devices.filter((d) => d.state === "pairing");
  return (
    <View>
      <Title lead="Macs and PCs running WinLink. On the same Wi‑Fi they show up by themselves.">your computers</Title>
      {snap.update && (snap.update.available || snap.update.state === "downloading") ? <UpdateCard u={snap.update} /> : null}
      {pairing.map((d) => (
        <Block key={d.id} tone="yellow" style={st.pad}>
          <Text style={[st.cap, { color: "rgba(0,0,0,0.62)" }]}>Pairing</Text>
          <Text style={[st.big, { color: c.ink }]}>{d.name}</Text>
          <Text style={[st.soft, { color: c.ink }]}>Check that {d.name} shows this code, then press Allow there.</Text>
          <View style={st.code} accessibilityLabel={d.code ?? ""}>
            {[...(d.code ?? "")].map((n, i) => <Animated.View key={i} style={st.digit} entering={FlipInXUp.delay(150 + i * 80).duration(380)}><Text style={st.digitText}>{n}</Text></Animated.View>)}
          </View>
        </Block>
      ))}
      {snap.devices.length === 0 ? (
        <Card style={st.empty}>
          <Image source={ART.mac} style={{ width: 118, height: 120, marginBottom: 14 }} />
          <ActivityIndicator color={c.yellow} />
          <Text style={[st.name, { marginTop: 10 }]}>Looking for your computers…</Text>
          <Text style={[st.sub, { textAlign: "center" }]}>Open WinLink on your Mac or PC, on the same Wi‑Fi as this phone.</Text>
        </Card>
      ) : null}
      {snap.devices.filter((d) => d.state !== "pairing").map((d) => {
        const kin = snap.devices.filter((x) => x.os === d.os).map((x) => x.id).sort();
        return <DeviceCard key={d.id} d={d} tone={(TONES[d.os] ?? TONES.windows)[kin.indexOf(d.id) % 2]} onSend={() => onSend(d.id)}
          screen={snap.screen} touch={snap.screenTouch} pads={snap.screenPads} />;
      })}
      <PrintersCard printers={snap.printers} />
      <Section title="Away from home">
        {snap.anywhere?.available ? <AnywhereCard snap={snap} /> : <TailscaleCard snap={snap} />}
        <Card>
          <Text style={st.sub}>Computers on your Tailscale account show up by themselves. To reach one by hand, enter its Tailscale address.</Text>
          <View style={[st.row, { marginTop: 10 }]}>
            <TextInput value={addr} onChangeText={setAddr} placeholder="100.101.102.103" placeholderTextColor={c.text3}
              autoCapitalize="none" autoCorrect={false} keyboardType="numbers-and-punctuation" style={st.input} />
            <Button title="Connect" kind="primary" disabled={!addr.trim()} onPress={() => { void controller.addByAddress(addr); setAddr(""); }} />
          </View>
        </Card>
        <Part style={{ alignItems: "flex-start", marginTop: 8 }}>
          <Button title="Search again" kind="quiet" onPress={() => controller.rescan()} />
        </Part>
      </Section>
    </View>
  );
}

function AnywhereCard({ snap }: PageProps) {
  const a = snap.anywhere!;
  const expiry = a.keyExpiry ? new Date(a.keyExpiry) : null;
  const soon = expiry && expiry.getTime() - Date.now() < 14 * 86400000;
  let text: string;
  let tone: "good" | "bad" | null = null;
  if (!a.on) text = "Reach your computers over mobile data or any Wi‑Fi. Tailscale is built in: sign in once with the same account as your computers.";
  else if (a.state === "Error") { text = a.error; tone = "bad"; }
  else if (a.state === "Starting") text = "Starting…";
  else if (a.state === "NeedsLogin") text = a.signingIn ? "Finish signing in in the browser, then come back here." : "Sign in to Tailscale with the same account as your computers. You only do this once.";
  else if (a.state === "NeedsMachineAuth") text = "Waiting for your Tailscale admin to approve this phone (login.tailscale.com › Machines).";
  else {
    tone = "good";
    text = (a.computers.length ? `Reaching ${a.computers.join(", ")} from anywhere.` : "On. Turn on Connect from anywhere on your computers too, with the same account.")
      + ` This phone is ${a.name || "on your tailnet"}${a.ips[0] ? ` (${a.ips[0]})` : ""}.`;
  }
  return (
    <Card>
      <View style={st.row}>
        <View style={{ flex: 1 }}>
          <Text style={st.name}>Connect from anywhere</Text>
          <Text style={[st.sub, tone === "good" && { color: c.good }, tone === "bad" && { color: c.bad }]}>{text}</Text>
          {a.state === "Running" && expiry ? (
            <Text style={[st.sub, soon && { color: c.warn }]}>
              {soon ? "Sign-in expires" : "Signed in until"} {expiry.toLocaleDateString()}{soon ? ". Sign out and in again to renew." : ""}
            </Text>
          ) : null}
        </View>
        {a.state === "Starting" && a.on ? <ActivityIndicator color={c.yellow} /> : null}
        <Toggle value={a.on} onChange={(v) => controller.setAnywhere(v)} />
      </View>
      {a.on && (a.state === "NeedsLogin" || a.state === "Error" || a.state === "Running") ? (
        <Part style={[st.row, { marginTop: 10, gap: 8 }]}>
          {a.state === "NeedsLogin" ? <Button title={a.signingIn ? "Open sign-in again" : "Sign in"} kind="primary" onPress={() => void controller.anywhereSignIn()} /> : null}
          {a.state === "Error" ? <Button title="Try again" kind="primary" onPress={() => controller.anywhereRetry()} /> : null}
          {a.state === "Running" ? (
            <Button title="Sign out" kind="quiet" onPress={() => Alert.alert("Sign out of Tailscale?",
              "This phone leaves your tailnet and forgets its Tailscale identity. You can sign in again any time.",
              [{ text: "Cancel", style: "cancel" }, { text: "Sign out", style: "destructive", onPress: () => void controller.anywhereSignOut() }])} />
          ) : null}
        </Part>
      ) : null}
    </Card>
  );
}

function TailscaleCard({ snap }: PageProps) {
  const ts = snap.tailscale;
  const reachable = snap.devices.filter((d) => d.anywhere).map((d) => d.name);
  const [title, text, button] = ts.on
    ? ["Tailscale is on", reachable.length
        ? `${reachable.join(", ")} can be reached from any network. This phone is ${ts.ips[0]}.`
        : `This phone is ${ts.ips[0]}. Turn on Tailscale on your computers too, signed in to the same account.`, "Open Tailscale"]
    : ts.installed === false
      ? ["Use WinLink on any network", "Install the free Tailscale app and sign in with the same account as your computers. WinLink then reaches them over mobile data or any Wi‑Fi.", "Get Tailscale"]
      : ["Tailscale is off", "Turn it on in the Tailscale app to reach your computers from other networks. WinLink switches over by itself.",
         Platform.OS === "ios" ? "Get Tailscale" : "Open Tailscale"];
  return (
    <Card>
      <View style={st.row}>
        <View style={{ flex: 1 }}>
          <Text style={st.name}>{title}</Text>
          <Text style={[st.sub, ts.on && { color: c.good }]}>{text}</Text>
        </View>
      </View>
      <Part style={[st.row, { marginTop: 10 }]}>
        <Button title={button} kind={ts.on ? "quiet" : "primary"} onPress={() => controller.openTailscale()} />
      </Part>
    </Card>
  );
}

// ---------------------------------------------------------------- trackpad
/** The middle of the fingers on the pad (one finger: that finger). */
function centre(e: GestureResponderEvent) {
  const t = e.nativeEvent.touches;
  if (!t.length) return { x: e.nativeEvent.locationX, y: e.nativeEvent.locationY, n: 0 };
  let x = 0;
  let y = 0;
  for (const p of t) {
    x += p.pageX;
    y += p.pageY;
  }
  return { x: x / t.length, y: y / t.length, n: t.length };
}

const TAP_MS = 250;        // a touch shorter than this, that barely moved, is a tap
const TAP_MOVE = 10;       // points
const DOUBLE_MS = 350;     // a second touch this soon after a tap: double click, or tap-and-drag

/** Full screen: the phone becomes a touchpad for one computer.
 *  One finger moves the pointer · tap: click · two-finger tap: right click · two fingers: scroll ·
 *  tap, then touch again and move: drag. */
/** Its own tab: choose a connected computer, then the rest of the screen is its touchpad. */
function TrackpadPage({ snap }: PageProps) {
  const computers = snap.devices.filter((d) => d.state === "on" && !["android", "ios"].includes(d.os));
  const chosen = computers.find((d) => d.id === snap.trackpad?.id) ?? computers[0] ?? null;
  useEffect(() => {
    if (chosen && snap.trackpad?.id !== chosen.id) controller.openTrackpad(chosen.id);
  }, [chosen?.id]);
  useEffect(() => () => controller.closeTrackpad(), []);          // leaving the tab: let go of any button
  return (
    <View style={{ flex: 1, paddingHorizontal: 16, paddingTop: 8, paddingBottom: 12 }}>
      {snap.remote ? <RemoteCard r={snap.remote} /> : null}
      {computers.length ? (
        <>
          {computers.length > 1 ? (
            <Part style={{ marginBottom: 10 }}>
              <Chips options={computers.map((d) => [d.id, d.name] as [string, string])} value={chosen?.id ?? null}
                onChange={(id) => controller.openTrackpad(id)} />
            </Part>
          ) : (
            <Text style={[st.sub, { marginTop: 0, marginBottom: 10 }]}>Controlling <Text style={{ color: c.text, fontWeight: "700" }}>{chosen?.name}</Text></Text>
          )}
          <Trackpad />
        </>
      ) : (
        <Card>
          <Text style={st.name}>No computer connected</Text>
          <Text style={st.sub}>Connect a Mac or PC on the Devices tab, then use this phone as its trackpad.</Text>
        </Card>
      )}
    </View>
  );
}

/** The other way round: the computer's mouse and keyboard on this phone (an accessibility service). */
function RemoteCard({ r }: { r: RemoteView }) {
  const [open, setOpen] = useState(false);
  if (!r.available) {
    return (
      <Text style={[st.hint, { marginBottom: 10, marginTop: 0 }]}>
        This is WinLink Basic. To use your computer's mouse and keyboard on this phone, install WinLink-Full.apk from the releases page (it needs an accessibility permission).
      </Text>
    );
  }
  if (r.on) {
    return (
      <Text style={[st.sub, { marginBottom: 10, color: r.from ? c.good : c.text2 }]}>
        {r.from ? `Using ${r.from}'s mouse and keyboard here.`
          : "Your computer's mouse and keyboard can work here too: on the computer, place this phone next to it under Keyboard and mouse."}
      </Text>
    );
  }
  return (
    <Card>
      <Text style={st.name}>Use your computer's mouse and keyboard here</Text>
      <Text style={st.sub}>Move the pointer off the computer's screen and onto this phone: click to tap, scroll with the wheel, type into any text box. Esc is Back; the Windows key (Ctrl on a Mac) is Home.</Text>
      <View style={{ marginTop: 10, flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        <Button title="Turn on in Accessibility" kind="primary" onPress={() => controller.openAccessibilitySettings()} />
        <Button title={open ? "Hide help" : "It's greyed out"} kind="quiet" onPress={() => setOpen(!open)} />
      </View>
      <Text style={[st.hint, { marginTop: 8 }]}>
        In Accessibility, open “WinLink mouse and keyboard” (sometimes under Installed apps or Downloaded apps) and turn it on.
      </Text>
      {open ? (
        <Part style={{ marginTop: 8 }}>
          <Text style={st.hint}>
            Android 13 and newer block this for apps installed from a file until you allow it: open WinLink's App info, tap ⋮ (top right), then “Allow restricted settings”, and come back to Accessibility. The ⋮ menu only shows after you've tried to turn it on once.
          </Text>
          <View style={{ marginTop: 8, alignItems: "flex-start" }}>
            <Button title="Open App info" kind="quiet" onPress={() => controller.openAppDetails()} />
          </View>
        </Part>
      ) : null}
    </Card>
  );
}

function Trackpad() {
  const g = useRef({ n: 0, most: 0, start: 0, moved: 0, x: 0, y: 0, t: 0, lastTap: 0, second: false, dragging: false }).current;
  // what the pad shows: a light that follows the fingers, and a square that opens where they tap
  const x = useSharedValue(0);
  const y = useSharedValue(0);
  const lit = useSharedValue(0);
  const tap = useSharedValue(1);
  const [kind, setKind] = useState<"left" | "right">("left");
  const ring = (k: "left" | "right") => { setKind(k); tap.value = 0; tap.value = withTiming(1, { duration: 420, easing: SOFT }); };
  const responder = useMemo(() => {
    const light = (e: GestureResponderEvent) => {
      const t = e.nativeEvent.touches;
      if (!t.length) return;
      x.value = t.reduce((a, p) => a + p.locationX, 0) / t.length;
      y.value = t.reduce((a, p) => a + p.locationY, 0) / t.length;
    };
    const end = () => {
      const now = Date.now();
      lit.value = withTiming(0, { duration: 320 });
      if (g.dragging) {
        controller.pointerButton("left", false);
        g.dragging = false;
        g.lastTap = 0;
      } else if (g.moved < TAP_MOVE && now - g.start < TAP_MS) {
        ring(g.most >= 2 ? "right" : "left");
        if (g.most >= 2) {
          controller.pointerClick("right", 1);
          g.lastTap = 0;
        } else {
          controller.pointerClick("left", g.second ? 2 : 1);
          g.lastTap = g.second ? 0 : now;
        }
      } else {
        g.lastTap = 0;
      }
      g.n = 0;
    };
    return PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: (e) => {
        light(e);
        lit.value = withTiming(1, { duration: 140 });
        const p = centre(e);
        Object.assign(g, { n: p.n, most: p.n, start: Date.now(), moved: 0, x: p.x, y: p.y, t: Date.now(),
          second: Date.now() - g.lastTap < DOUBLE_MS, dragging: false });
      },
      onPanResponderMove: (e) => {
        light(e);
        const p = centre(e);
        if (!p.n) return;
        if (p.n !== g.n) {                 // a finger joined or left: start again from here, no jump
          g.n = p.n;
          g.most = Math.max(g.most, p.n);
          g.x = p.x;
          g.y = p.y;
          return;
        }
        const now = Date.now();
        const dx = p.x - g.x;
        const dy = p.y - g.y;
        const dt = Math.max(1, now - g.t);
        g.x = p.x;
        g.y = p.y;
        g.t = now;
        g.moved += Math.abs(dx) + Math.abs(dy);
        if (g.n >= 2) {
          controller.pointerScroll(dx, dy);
          return;
        }
        if (g.second && !g.dragging && g.moved > 6) {     // tap, then touch and move: drag
          g.dragging = true;
          controller.pointerButton("left", true);
        }
        const speed = Math.hypot(dx, dy) / dt;           // points per ms: fast swipes go further
        const boost = 1 + Math.min(2.5, speed * 1.2);
        controller.pointerMove(dx * boost, dy * boost);
      },
      onPanResponderRelease: end,
      onPanResponderTerminate: end,
    });
  }, []);
  const glow = useAnimatedStyle(() => ({ opacity: lit.value, transform: [{ translateX: x.value - 110 }, { translateY: y.value - 110 }, { scale: 0.7 + 0.3 * lit.value }] }));
  const open = useAnimatedStyle(() => ({ opacity: 1 - tap.value, transform: [{ translateX: x.value - 36 }, { translateY: y.value - 36 }, { scale: 0.3 + 0.9 * tap.value }] }));
  return (
    <View style={{ flex: 1 }}>
        <View {...responder.panHandlers}
          style={{ flex: 1, backgroundColor: c.violet, overflow: "hidden", alignItems: "center", justifyContent: "center", padding: 28 }}>
          <View style={StyleSheet.absoluteFill} pointerEvents="none">
            <Image source={GRID} style={{ width: "100%", height: "100%" }} />
            <Animated.Image source={LIGHT} style={[st.light, glow]} />
            <Animated.View style={[st.tap, { borderColor: kind === "right" ? c.pink : c.yellow }, open]} />
          </View>
          <Text style={[st.soft, { textAlign: "center", lineHeight: 20 }]} pointerEvents="none">
            Move with one finger · tap to click · two-finger tap to right-click · two fingers to scroll · tap, then touch again and move to drag
          </Text>
        </View>
        <View style={[st.row, { marginTop: 12, gap: 12 }]}>
          <Pressable style={({ pressed }) => [st.padKey, pressed && { backgroundColor: c.yellow }]}
            onPressIn={() => controller.pointerButton("left", true)} onPressOut={() => controller.pointerButton("left", false)}>
            {({ pressed }) => <Text style={[st.name, pressed && { color: c.ink }]}>Left</Text>}
          </Pressable>
          <Pressable style={({ pressed }) => [st.padKey, pressed && { backgroundColor: c.yellow }]}
            onPress={() => controller.pointerClick("right", 1)}>
            {({ pressed }) => <Text style={[st.name, pressed && { color: c.ink }]}>Right</Text>}
          </Pressable>
        </View>
    </View>
  );
}

/** What opens on a computer's card for its screen: the desktop or a game, and how a finger works there. */
function ScreenChoice({ d, touch, pads, close }: { d: DeviceView; touch: Snapshot["screenTouch"]; pads: boolean; close: () => void }) {
  const open = (app: string) => { close(); controller.openScreen(d.id, app); };
  return (
    <Part style={st.choice}>
      <Text style={[st.cap, { marginBottom: 8 }]}>Open on this phone</Text>
      <View style={st.games}>
        {["Desktop", ...d.screen!.games].map((g) => (
          <Pressable key={g} onPress={() => open(g)} accessibilityRole="button" style={({ pressed }) => [st.game, g === "Desktop" && { backgroundColor: c.yellow, borderColor: c.yellow }, pressed && { opacity: 0.7 }]}>
            <Text style={[st.gameText, g === "Desktop" && { color: c.ink }]} numberOfLines={1}>{g === "Desktop" ? "Its desktop  →" : g}</Text>
          </Pressable>
        ))}
      </View>
      <Text style={[st.cap, { marginTop: 16, marginBottom: 2 }]}>Your finger</Text>
      <Chips options={[["pad", "Moves the pointer"], ["direct", "Touches the spot"], ["none", "Does nothing"]]} value={touch} onChange={(v) => controller.setScreenTouch(v as Snapshot["screenTouch"])} />
      <Text style={[st.cap, { marginTop: 16, marginBottom: 2 }]}>Controllers</Text>
      <Chips options={[["here", "This phone's"], ["there", "Only its own"]]} value={pads ? "here" : "there"} onChange={(v) => controller.setScreenPads(v === "here")} />
      <Text style={[st.soft, { marginTop: 10 }]}>{touch === "none" ? "Its own keyboard and mouse control it, and you watch." : "There, tap with three fingers for the keyboard."} To leave, swipe back twice.</Text>
    </Part>
  );
}

function DeviceCard({ d, tone, onSend, screen, touch, pads }: { d: DeviceView; tone: Tone; onSend: () => void; screen: Snapshot["screen"]; touch: Snapshot["screenTouch"]; pads: boolean }) {
  const on = d.state === "on";
  const [choosing, setChoosing] = useState(false);
  const going = screen?.id === d.id ? screen : null;
  useEffect(() => { if (!d.screen) setChoosing(false); }, [!d.screen]);
  const status = on ? `Connected · ${d.route === "tailscale" ? "Tailscale" : "Wi‑Fi"}`
    : d.state === "connecting" ? "Connecting…" : d.state === "available" ? (d.trusted ? "Nearby" : "Not paired")
    : d.error ? `Offline · ${d.error}` : "Offline";
  const forget = () => Alert.alert(`Forget ${d.name}?`, "You'll need to pair again to use it.", [
    { text: "Cancel", style: "cancel" }, { text: "Forget", style: "destructive", onPress: () => controller.forget(d.id) }]);
  const bar = (title: string, onPress: () => void, main: boolean) => (
    <Pressable key={title} onPress={onPress} accessibilityRole="button"
      style={({ pressed }) => [st.bar1, main ? { flex: 1, backgroundColor: c.yellow } : { backgroundColor: "rgba(0,0,0,0.5)" }, pressed && { opacity: 0.75 }]}>
      <Text style={main ? st.barMain : st.barSide}>{title}</Text>
    </Pressable>
  );
  const bars = on ? [bar("Send files  →", onSend, true),
      d.screen ? bar(going?.stage === "busy" || going?.stage === "open" ? "Close" : "Screen", () => {
        if (going?.stage === "busy" || going?.stage === "open") controller.closeScreen();
        else if (!d.screen!.ready) Alert.alert(`One step is left on ${d.name}`, "Open WinLink there, go to Screens and do what it says.");
        else { if (going) controller.closeScreen(); setChoosing(!choosing); }
      }, false) : null,
      bar("Disconnect", () => controller.disconnect(d.id), false)]
    : [d.state === "available" || (d.state === "away" && d.trusted) ? bar(d.trusted ? "Connect  →" : "Pair  →", () => controller.connect(d.id), true) : null,
       d.trusted ? bar("Forget", forget, false) : null];
  return (
    <Block tone={on ? tone : null}>
      <Part style={st.device}>
        <View style={{ flex: 1 }}>
          <Text style={[st.cap, !on && { color: c.text3 }]}>{osLabel(d.os)}</Text>
          <Text style={st.big}>{d.name}</Text>
          <View style={[st.row, { marginTop: 5 }]}>
            {on ? <View style={st.dot} /> : null}
            {d.state === "connecting" ? <ActivityIndicator size="small" color={c.yellow} style={{ marginRight: 8 }} /> : null}
            <Text style={[st.soft, { marginTop: 0, flexShrink: 1 }, !on && { color: c.text2 }]} numberOfLines={2}>{status}</Text>
          </View>
        </View>
        <Art source={artOf(d.os)} lit={on} style={st.deviceArt} />
      </Part>
      {on && going ? (
        <Part key="going" style={[st.choice, st.row]}>
          {going.stage === "busy" ? <ActivityIndicator size="small" color={c.yellow} style={{ marginRight: 10 }} /> : null}
          <Text style={[st.soft, { marginTop: 0, flex: 1 }]}>{going.stage === "open" ? "Its screen is open." : going.text}</Text>
        </Part>
      ) : null}
      {on && d.screen && choosing ? <ScreenChoice key="choice" d={d} touch={touch} pads={pads} close={() => setChoosing(false)} /> : null}
      {bars.some(Boolean) ? <Part key={on ? "on" : "off"} style={st.bars}>{bars}</Part> : null}
    </Block>
  );
}

// ---------------------------------------------------------------- files
function targetOptions(snap: Snapshot): [string, string][] {
  const on = snap.devices.filter((d) => d.state === "on").map((d) => [d.id, d.name] as [string, string]);
  return on.length > 1 ? [...on, ["all", "All devices"]] : on;
}

function Files({ snap, target, setTarget }: PageProps & { target: string | null; setTarget: (id: string) => void }) {
  const opts = targetOptions(snap);
  const chosen = opts.find(([id]) => id === target)?.[0] ?? opts[0]?.[0] ?? null;
  const pick = async () => {
    if (!chosen) return;
    let res: DocumentPicker.DocumentPickerResult;
    try {
      res = await DocumentPicker.getDocumentAsync({ multiple: true, copyToCacheDirectory: true });
    } catch (e) {
      Alert.alert("Couldn't open the file picker", (e as Error).message);
      return;
    }
    if (res.canceled) return;
    controller.sendFiles(chosen, res.assets.map((a) => ({ uri: a.uri, name: a.name, size: a.size })));
  };
  return (
    <View>
      <Title lead={`Files go to a computer's Downloads. Files sent here are saved in ${Platform.OS === "android" ? "Downloads › WinLink" : "Files › On My iPhone › WinLink"}.`}>send anything</Title>
      <Block tone={opts.length ? "violet" : null} style={st.pad}>
        <View style={st.row}>
          <View style={{ flex: 1 }}>
            <Text style={[st.cap, !opts.length && { color: c.text3 }]}>Files</Text>
            <Text style={st.big}>{opts.length ? "Send to" : "No computer yet"}</Text>
          </View>
          <Art source={ART.files} lit={!!opts.length} style={st.heroArt} />
        </View>
        {opts.length ? (
          <Part key="send">
            <Chips options={opts} value={chosen} onChange={setTarget} />
            <View style={{ marginTop: 16, alignItems: "flex-start" }}>
              <Button title="Choose files  →" kind="primary" onPress={pick} />
            </View>
            <Text style={[st.soft, { marginTop: 12 }]}>Or share from any app: Share › WinLink.</Text>
          </Part>
        ) : <Part key="none"><Text style={st.sub}>Connect to a computer to send files.</Text></Part>}
      </Block>
      <Section title="Transfers">
        <Card>
          {snap.transfers.length ? snap.transfers.map((t, i) => <TransferRow key={t.key} t={t} first={i === 0} />)
            : <Part key="none"><Text style={st.sub}>No transfers yet.</Text></Part>}
        </Card>
      </Section>
      <Section title="Received">
        <Card>
          {snap.received.length ? snap.received.slice(0, 50).map((r, i) => (
            <Part key={r.uri} style={[st.listRow, i > 0 && st.sep]}>
              <View style={{ flex: 1 }}>
                <Text style={st.name} numberOfLines={1}>{r.name}</Text>
                <Text style={st.sub}>from {r.from} · {human(r.size)} · {ago(r.at)}</Text>
              </View>
              <Button title="Open" kind="quiet" onPress={() => openReceived(r.uri)} />
              <Button title="Delete" kind="danger" onPress={() => controller.deleteReceived(r.uri)} />
            </Part>
          )) : <Part key="none"><Text style={st.sub}>Files your computers send appear here.</Text></Part>}
        </Card>
      </Section>
    </View>
  );
}

async function openReceived(uri: string) {
  try {
    if (Platform.OS === "android") await Native.openSaved(uri, null);
    else await Sharing.shareAsync(uri);
  } catch (e) {
    Alert.alert("Couldn't open it", (e as Error).message);
  }
}

function TransferRow({ t, first }: { t: TransferView; first: boolean }) {
  const state = t.state === "active" ? `${Math.round(t.frac * 100)}%${t.error ? ` · ${t.error}` : ""}`
    : t.state === "done" ? (t.dir === "in" ? "Saved" : "Sent") : t.state === "cancelled" ? (t.error === "cancelled" ? "Cancelled" : `Cancelled ${t.error?.replace("cancelled ", "") ?? ""}`)
    : `Failed${t.error ? `: ${t.error}` : ""}`;
  return (
    <Part style={[st.listRow, !first && st.sep, { alignItems: "flex-start" }]}>
      <View style={{ flex: 1 }}>
        <Text style={st.name} numberOfLines={1}>{t.dir === "in" ? "↓ " : "↑ "}{t.name}</Text>
        <Text style={[st.sub, t.state === "failed" && { color: c.bad }, t.state === "done" && { color: c.good }]} numberOfLines={2}>
          {t.dir === "in" ? "from" : "to"} {t.peer}{t.files ? ` · ${t.files}` : ""} · {state}
        </Text>
        {t.state === "active" ? <Part><Progress frac={t.frac} /></Part> : null}
      </View>
      {t.state === "active" ? <Button title="Cancel" kind="danger" onPress={() => controller.cancel(t.key)} />
        : <Button title="✕" kind="quiet" onPress={() => controller.dismiss(t.key)} />}
    </Part>
  );
}

// ---------------------------------------------------------------- clipboard
/** Android: "Send copies automatically", with the one-time setup it needs. */
function AutoClipCard({ a }: { a: AutoClipView }) {
  const cmd = `adb shell pm grant ${a.pkg} android.permission.READ_LOGS`;
  const ready = a.logs && a.overlay;
  return (
    <Card>
      <View style={st.row}>
        <View style={{ flex: 1 }}>
          <Text style={st.name}>Send copies automatically</Text>
          <Text style={st.sub}>Advanced. What you copy on this phone goes to your computers: every copy, or only when you tap “Send to PC”.</Text>
        </View>
        <Toggle value={a.on} onChange={(v) => controller.setAutoClip(v)} />
      </View>
      {a.on && a.mode ? (
        <Part key="mode" style={{ marginTop: 12 }}>
          <Chips options={[["auto", "Every copy"], ["bubble", "Ask with a button"]]} value={a.mode}
            onChange={(m) => controller.setAutoClipMode(m)} />
          <Text style={[st.hint, { marginTop: 6 }]}>
            {a.mode === "bubble" ? "After each copy, a “Send to PC” button shows at the bottom of the screen for a few seconds. Tap it to send; ignore it and nothing is sent."
              : "Each copy is sent as you make it, no tap needed."}
          </Text>
        </Part>
      ) : null}
      {a.on && !a.logs ? (
        <Part key="logs" style={{ marginTop: 12 }}>
          <Text style={st.sub}>1. Android only allows this with a permission you give once from a computer. Turn on USB debugging (Settings › Developer options), connect the phone, and run:</Text>
          <Text selectable style={[st.log, { marginTop: 6 }]}>{cmd}</Text>
          <View style={{ marginTop: 8, alignItems: "flex-start" }}>
            <Button title="Copy command" kind="quiet" onPress={() => void Clipboard.setStringAsync(cmd)} />
          </View>
          <Text style={[st.sub, { marginTop: 6 }]}>Then close WinLink fully and open it again. If Android asks whether WinLink may read the device logs, allow it.</Text>
        </Part>
      ) : null}
      {a.on && !a.overlay ? (
        <Part key="overlay" style={{ marginTop: 12 }}>
          <Text style={st.sub}>{a.logs ? "" : "2. "}Allow WinLink to display over other apps, so it can read each copy for a moment while you're in another app.</Text>
          <View style={{ marginTop: 8, alignItems: "flex-start" }}>
            <Button title="Allow" kind="primary" onPress={() => controller.openOverlaySettings()} />
          </View>
        </Part>
      ) : null}
      {a.on && ready ? (
        <Part key="state"><Text style={[st.sub, { marginTop: 10, color: a.running ? c.text2 : c.warn }]}>
          {a.running ? (a.mode === "bubble" ? "On. Copy something, then tap “Send to PC”." : "On. Copies go to your connected computers as you make them.")
            : a.refused ? "Android didn't allow WinLink to read its log. Turn the switch off and on, then tap Allow when Android asks."
            : a.paused ? "Starting… If Android asks whether WinLink may access the device logs, tap Allow."
            : "Waiting to start: open WinLink again."}
        </Text></Part>
      ) : null}
      {a.on ? (
        <Part key="about"><Text style={[st.hint, { marginTop: 10 }]}>
          The log permission lets WinLink read Android's system log, not just the clipboard. WinLink only looks for the line Android writes when something is copied, and sends nothing else. Turn this off or uninstall WinLink to take it back.
        </Text></Part>
      ) : null}
    </Card>
  );
}

function ClipboardPage({ snap }: PageProps) {
  return (
    <View>
      <Title lead={`What you copy on a computer is ready to paste here${Platform.OS === "ios" ? " (while WinLink is open)" : ""}.`}>one clipboard</Title>
      <Block tone={snap.clipboard.enabled ? "green" : null} style={st.pad}>
        <View style={st.row}>
          <Art source={ART.clipboard} lit={snap.clipboard.enabled} style={[st.heroArt, { marginRight: 14 }]} />
          <View style={{ flex: 1 }}>
            <Ink on={snap.clipboard.enabled} style={[st.big, { marginTop: 0 }]}>Share the clipboard</Ink>
            <Ink on={snap.clipboard.enabled} off={c.text2} style={st.soft}>Text and images, with every connected computer.</Ink>
          </View>
          <Toggle value={snap.clipboard.enabled} onChange={(v) => controller.setClipboard(v)} />
        </View>
        <View style={{ marginTop: 16, alignItems: "flex-start" }}>
          <Button title="Send clipboard now  →" kind={snap.clipboard.enabled ? "ink" : "primary"} onPress={() => void controller.sendClipboard()} />
        </View>
      </Block>
      <Part><Text style={[st.hint, { marginTop: 0, marginBottom: 12 }]}>
        {Platform.OS === "android"
          ? "Faster: add the “Send clipboard” tile to Quick Settings, or use the button on WinLink's notification."
          : "Faster: make a Shortcut that opens winlink://send-clipboard, then set it on Settings › Accessibility › Touch › Back Tap. Double-tap the back of the phone after copying."}
      </Text></Part>
      {snap.autoClip ? <AutoClipCard a={snap.autoClip} /> : null}
      <Section title="History" right={snap.clipboard.history.length ? <Button title="Clear" kind="quiet" onPress={() => controller.clearClipHistory()} /> : undefined}>
        <Card>
          {snap.clipboard.history.length ? snap.clipboard.history.map((h: ClipItem, i) => (
            <Part key={h.id} style={[st.listRow, i > 0 && st.sep]}>
              <View style={{ flex: 1 }}>
                <Text style={st.body} numberOfLines={2}>{h.text}</Text>
                <Text style={st.sub}>{h.dir === "in" ? "from" : "to"} {h.peer} · {ago(h.at)}</Text>
              </View>
              {h.text !== "Image" ? <Button title="Copy" kind="quiet" onPress={() => void controller.copyAgain(h)} /> : null}
            </Part>
          )) : <Part key="none"><Text style={st.sub}>Nothing yet.</Text></Part>}
        </Card>
      </Section>
    </View>
  );
}

// ---------------------------------------------------------------- sound
const METER = [0.45, 0.7, 0.55, 0.9, 0.75, 1, 0.85, 1, 0.7, 0.95, 0.6, 0.8, 0.5, 0.65, 0.4];      // the bars' share of the loudness
function Meter() {                                 // bars that move like a crowd, drawn without redrawing the page
  const level = useSharedValue(0);
  useEffect(() => {
    const t = setInterval(() => { level.value = withTiming(controller.level(), { duration: 120 }); }, 120);
    return () => clearInterval(t);
  }, []);
  return <View style={st.meter}>{METER.map((share, i) => <MeterBar key={i} level={level} share={share} />)}</View>;
}
function MeterBar({ level, share }: { level: SharedValue<number>; share: number }) {
  return <Animated.View style={[st.meterBar, useAnimatedStyle(() => ({ transform: [{ scaleY: Math.max(0.06, Math.min(1, level.value * 1.5 * share)) }] }))]} />;
}
function Sound({ snap }: PageProps) {
  const s = snap.sound;
  const opts = targetOptions(snap).filter(([id]) => id !== "all");
  return (
    <View>
      <Title lead={`Play a computer's sound on this phone${s.canShare ? ", or this phone's sound on a computer" : ""}.`}>sound, anywhere</Title>
      <View>
        <Block tone={s.playingFrom ? "pink" : null} style={[st.pad, { marginBottom: 0 }]}>
          <View style={st.row}>
            <Art source={ART.sound} lit={!!s.playingFrom} style={[st.heroArt, { marginRight: 14 }]} />
            <View style={{ flex: 1 }}>
              <Ink on={!!s.playingFrom} off={c.text3} style={[st.cap, { opacity: 0.75 }]}>Playing here</Ink>
              <Ink on={!!s.playingFrom} style={st.big}>{s.playingFrom || "Nothing playing"}</Ink>
              <Ink on={!!s.playingFrom} off={c.text2} style={st.soft}>{s.playingFrom ? s.playingInfo : "On a Mac or PC, turn on Share sound and choose this phone."}</Ink>
            </View>
            {s.playingFrom ? <Button title="Stop" kind="ink" onPress={() => controller.stopPlayingHere()} /> : null}
          </View>
          {s.playingFrom ? <Part><Meter /></Part> : null}
        </Block>
        <Card>
          <Text style={st.label}>Latency</Text>
          <Chips options={[["auto", "Auto"], ["lowest", "Lowest"], ["low", "Low"], ["balanced", "Balanced"], ["smooth", "Smooth"]]}
            value={s.latency} onChange={(v) => controller.setLatency(v)} />
          <Text style={st.hint}>{({ auto: "As low as this network allows: starts around 40 ms on Wi‑Fi and only adds delay if sound breaks up.",
            lowest: "About 20 ms, for videos and games on good Wi‑Fi. May crackle on a busy network.",
            low: "About 50 ms. Lip-sync stays right for video.", balanced: "About 120 ms. A safe middle ground.",
            smooth: "About 300 ms. Never crackles; good for music." } as Record<string, string>)[s.latency]} Applies to the next stream.</Text>
          <Part>
            <Text style={[st.label, { marginTop: 14 }]}>Volume</Text>
            <Chips options={[["0.25", "25%"], ["0.5", "50%"], ["0.75", "75%"], ["1", "100%"]]}
              value={String(s.volume)} onChange={(v) => { controller.setVolume(Number(v)); }} />
          </Part>
        </Card>
      </View>
      {s.canShare ? (
        <Section title="Share this phone's sound">
          <Card>
            <View style={st.row}>
              <View style={{ flex: 1 }}>
                <Text style={st.name}>Share sound</Text>
                <Text style={[st.sub, s.shareTone === "good" && { color: c.good }, s.shareTone === "bad" && { color: c.bad }]}>
                  {s.shareText || "Play what this phone plays on a computer. Android asks once to allow it."}
                </Text>
              </View>
              <Toggle value={s.sharing} onChange={(v) => controller.setSharing(v)} />
            </View>
            {opts.length ? (
              <Part>
                <Text style={[st.label, { marginTop: 12 }]}>Play on</Text>
                <Chips options={opts} value={s.target} onChange={(v) => controller.setSoundTarget(v)} />
              </Part>
            ) : null}
            <Part><Text style={st.hint}>Some apps (Netflix, banking apps) don't allow their sound to be shared.</Text></Part>
          </Card>
        </Section>
      ) : null}
    </View>
  );
}

// ---------------------------------------------------------------- settings
// ---------------------------------------------------------------- printers on your computers
function PrintersCard({ printers }: { printers: PrinterView[] }) {
  const pick = async (p: PrinterView) => {
    let res: DocumentPicker.DocumentPickerResult;
    try {
      res = await DocumentPicker.getDocumentAsync({ type: ["application/pdf", "image/jpeg", "image/png"], copyToCacheDirectory: true });
    } catch (e) {
      Alert.alert("Couldn't open the file picker", (e as Error).message);
      return;
    }
    if (res.canceled || !res.assets.length) return;
    const a = res.assets[0];
    void controller.printFile(p.peer, p.name, a.uri, a.name, a.size);
  };
  if (!printers.length) return null;
  return (
    <Section title="Printers">
      <Card>
        {printers.map((p) => (
          <Part key={`${p.peer}/${p.name}`} style={[st.row, { marginBottom: 8 }]}>
            <View style={{ flex: 1 }}>
              <Text style={st.name}>{p.name}</Text>
              <Text style={st.sub}>On {p.peerName}{p.default ? " · its default printer" : ""}</Text>
            </View>
            <Button title="Print a file" onPress={() => void pick(p)} />
          </Part>
        ))}
        {Platform.OS === "android" ? (
          <Part>
            <Text style={[st.hint, { color: c.text2 }]}>To print from any app, turn on WinLink in Android's printing settings. Then choose these printers in the app's Print screen.</Text>
            <View style={{ marginTop: 8, alignItems: "flex-start" }}>
              <Button title="Printing settings" kind="quiet" onPress={() => controller.openPrintSettings()} />
            </View>
          </Part>
        ) : null}
      </Card>
    </Section>
  );
}

// ---------------------------------------------------------------- new versions (src/updates.ts)
function UpdateCard({ u }: { u: UpdateView }) {
  const busy = u.state === "downloading" || u.state === "installing";
  const text = u.state === "downloading" ? `Downloading WinLink ${u.latest}… ${Math.round(u.progress * 100)}%`
    : u.state === "installing" ? "Android asks you to confirm the update."
    : u.available ? (u.canInstall ? `WinLink ${u.latest} is out. This is ${u.current}.` : `WinLink ${u.latest} is out. Get it from the release page.`)
    : u.state === "checking" ? "Checking for a new version…"
    : u.state === "failed" ? u.error
    : u.latest ? `Up to date (${u.current}).` : `This is WinLink ${u.current}.`;
  const buttons = !busy ? (
    <Part key="buttons" style={{ marginTop: 12, flexDirection: "row", gap: 8, flexWrap: "wrap" }}>
      {u.available && u.canInstall ? <Button title="Update now  →" kind="ink" onPress={() => void controller.updates.install()} /> : null}
      {u.available ? <Button title={u.canInstall ? "What's new" : "Release page  →"} kind={u.canInstall ? "inkQuiet" : "ink"} onPress={() => void Linking.openURL(u.url)} />
        : <Button title="Check now" disabled={u.state === "checking"} onPress={() => void controller.updates.check()} />}
    </Part>
  ) : null;
  const bar = u.state === "downloading" ? <Part key="bar"><Progress frac={u.progress} back={u.available ? "rgba(0,0,0,0.18)" : undefined} fill={u.available ? c.ink : undefined} /></Part> : null;
  if (!u.available) {
    return (
      <Card>
        <Text style={st.name}>New versions</Text>
        <Text style={[st.sub, u.state === "failed" && { color: c.bad }]}>{text}</Text>
        {bar}
        {buttons}
      </Card>
    );
  }
  return (
    <Block tone="mint" style={st.pad}>
      <Text style={[st.big, { marginTop: 0, color: c.ink }]}>A new version of WinLink</Text>
      <Text style={[st.soft, { color: c.ink }]}>{text}</Text>
      {bar}
      {buttons}
      {u.canInstall && !busy ? (
        <Part key="first"><Text style={[st.soft, { color: c.ink, fontSize: 12.5, marginTop: 10 }]}>The first time, Android asks you to let WinLink install apps: tap Settings, turn on Allow, then go back.</Text></Part>
      ) : null}
    </Block>
  );
}

function Settings({ snap }: PageProps) {
  const [name, setName] = useState(snap.me.name);
  const [showLog, setShowLog] = useState(false);
  return (
    <View>
      <Title lead="This phone, and how WinLink runs on it.">settings</Title>
      <Section title="This phone">
        <Card>
          <Text style={st.label}>Name on your computers</Text>
          <View style={[st.row, { gap: 8 }]}>
            <TextInput value={name} onChangeText={setName} style={st.input} maxLength={48} />
            <Button title="Save" disabled={!name.trim() || name === snap.me.name} onPress={() => controller.setName(name)} />
          </View>
        </Card>
      </Section>
      {Platform.OS === "android" ? (
        <Section title="In the background">
          <Card>
            <View style={st.row}>
              <View style={{ flex: 1 }}>
                <Text style={st.name}>Stay connected</Text>
                <Text style={st.sub}>Keeps receiving files, clipboard and sound with the app closed, and lets your computers find the phone even when none is connected. Shows a notification while on.</Text>
              </View>
              <Toggle value={snap.keepAlive} onChange={(v) => controller.setKeepAlive(v)} />
            </View>
          </Card>
          {snap.background ? (
            <Card>
              <View style={st.row}>
                <View style={{ flex: 1 }}>
                  <Text style={st.name}>{snap.background.unrestricted ? "Allowed to run in the background" : "Android may pause WinLink"}</Text>
                  <Text style={[st.sub, !snap.background.unrestricted && { color: c.warn }]}>
                    {snap.background.unrestricted
                      ? `${snap.background.running ? "Running now: " : ""}files, clipboard and sound keep arriving with the app closed and the screen off.`
                      : "To save battery, Android pauses apps soon after you leave them, so your computers lose this phone. Allow WinLink to run unrestricted."}
                  </Text>
                </View>
              </View>
              {!snap.background.unrestricted ? (
                <Part style={[st.row, { marginTop: 10 }]}>
                  <Button title="Allow" kind="primary" onPress={() => controller.allowBackground()} />
                </Part>
              ) : null}
            </Card>
          ) : null}
        </Section>
      ) : (
        <Section title="In the background">
          <Card>
            <Text style={st.sub}>iPhones pause apps soon after you leave them. WinLink reconnects as soon as you open it, and sound keeps playing in the background.</Text>
          </Card>
        </Section>
      )}
      {snap.update ? <Section title="Updates"><UpdateCard u={snap.update} /></Section> : null}
      <Section title="Privacy">
        <Card>
          <Text style={st.sub}>Devices pair with a 4-digit code, prove they're paired on every connection, and encrypt everything between them. Pairing keys are kept in the phone's secure storage.</Text>
        </Card>
      </Section>
      <Section title="Activity" right={<Button title={showLog ? "Hide" : "Show"} kind="quiet" onPress={() => setShowLog(!showLog)} />}>
        {showLog ? (
          <Card>
            {controller.logs().slice(-80).map((l, i) => (
              <Text key={i} style={[st.log, l.level === "warn" && { color: c.warn }, l.level === "error" && { color: c.bad }]}>
                {new Date(l.t).toLocaleTimeString([], { hour12: false })} {l.msg}
              </Text>
            ))}
          </Card>
        ) : null}
      </Section>
    </View>
  );
}

// ---------------------------------------------------------------- "Share > WinLink"
function ShareSheet({ snap }: PageProps) {
  const { shareIntent, resetShareIntent } = useShareIntentContext();
  const opts = targetOptions(snap);
  const [target, setTarget] = useState<string | null>(null);
  const chosen = opts.find(([id]) => id === target)?.[0] ?? opts[0]?.[0] ?? null;
  const files = shareIntent.files ?? [];
  const text = shareIntent.text || shareIntent.webUrl || "";
  return (
    <Animated.View style={st.sheetWrap} entering={FadeIn.duration(180)} exiting={FadeOut.duration(180)}>
      <Animated.View style={st.sheet} layout={GLIDE} entering={SlideInDown.duration(340).easing(SOFT)} exiting={SlideOutDown.duration(200)}>
        <LayoutAnimationConfig skipEntering>
        <Text style={st.big}>{files.length ? `Send ${files.length === 1 ? files[0].fileName : `${files.length} files`}` : "Send to your computer"}</Text>
        {!files.length && text ? <Text style={[st.body, { marginTop: 6 }]} numberOfLines={3}>{text}</Text> : null}
        {opts.length ? (
          <Part key="to">
            <Text style={[st.label, { marginTop: 12 }]}>To</Text>
            <Chips options={opts} value={chosen} onChange={setTarget} />
          </Part>
        ) : <Part key="none"><Text style={[st.sub, { marginTop: 10 }]}>Waiting for a computer to connect…</Text></Part>}
        <Part style={[st.row, { gap: 8, marginTop: 14, justifyContent: "flex-end" }]}>
          <Button title="Cancel" kind="quiet" onPress={() => resetShareIntent()} />
          {files.length ? (
            <Button title="Send" kind="primary" disabled={!chosen} onPress={() => {
              controller.sendFiles(chosen!, files.map((f) => ({ uri: f.path, name: f.fileName, size: f.size })));
              resetShareIntent();
            }} />
          ) : (
            <Button title="Send as clipboard" kind="primary" disabled={!opts.length || !text} onPress={() => {
              controller.shareClip({ kind: "text", text });
              resetShareIntent();
            }} />
          )}
        </Part>
        </LayoutAnimationConfig>
      </Animated.View>
    </Animated.View>
  );
}

// ---------------------------------------------------------------- styles
const st = StyleSheet.create({
  safe: { flex: 1, backgroundColor: c.bg },
  header: { flexDirection: "row", alignItems: "center", gap: 11, paddingHorizontal: 18, paddingTop: 10, paddingBottom: 8 },
  avatar: { width: 36, height: 36, borderRadius: 18, backgroundColor: c.olive, alignItems: "center", justifyContent: "center" },
  avatarText: { fontFamily: SERIF, fontSize: 18, lineHeight: 24, color: c.text, textTransform: "uppercase" },
  headerName: { fontSize: 14, fontWeight: "700", color: c.text },
  headerSub: { fontSize: 12, color: c.text3, marginTop: 1 },
  pill: { flexDirection: "row", alignItems: "center", gap: 7, height: 28, paddingLeft: 4, paddingRight: 12, borderRadius: 14, backgroundColor: c.raised },
  coin: { width: 20, height: 20, borderRadius: 10, backgroundColor: c.yellow, alignItems: "center", justifyContent: "center" },
  coinIcon: { width: 13, height: 13, tintColor: c.ink },
  pillText: { fontSize: 13, fontWeight: "700", color: c.text },
  page: { paddingHorizontal: 18, paddingTop: 12, paddingBottom: 44 },
  h1: { fontFamily: SERIF, fontSize: 31, lineHeight: 40, color: c.text, letterSpacing: -0.3 },
  lead: { fontSize: 14, color: c.text2, marginTop: 5, marginBottom: 18, lineHeight: 20 },
  h2: { fontSize: 11, fontWeight: "700", letterSpacing: 1.7, textTransform: "uppercase", color: c.text3 },
  sectionHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", minHeight: 30, marginBottom: 6 },
  card: { backgroundColor: c.card, padding: 15, marginBottom: 12, borderWidth: 1, borderColor: c.line, overflow: "hidden" },
  block: { overflow: "hidden", marginBottom: 12, backgroundColor: c.card, borderWidth: 1, borderColor: c.line },
  fill: { position: "absolute", left: -1, right: -1, top: -1, bottom: -1, transformOrigin: "50% 100%" },
  grid: { position: "absolute", top: 0, right: 0, width: 420, height: 320 },
  pad: { padding: 17 },
  cap: { fontSize: 11, fontWeight: "700", letterSpacing: 1.5, textTransform: "uppercase", color: c.yellow },
  big: { fontSize: 20, lineHeight: 25, fontWeight: "700", letterSpacing: -0.2, color: c.text, marginTop: 4 },
  soft: { fontSize: 13.5, lineHeight: 19, color: "rgba(255,255,255,0.88)", marginTop: 5 },
  heroArt: { width: 92, height: 92 },
  device: { flexDirection: "row", alignItems: "center", paddingLeft: 17, paddingRight: 14, paddingVertical: 15, minHeight: 124 },
  deviceArt: { width: 92, height: 94, marginLeft: 8 },
  dot: { width: 8, height: 8, borderRadius: 4, backgroundColor: c.yellow, marginRight: 8 },
  bars: { flexDirection: "row", height: 46 },
  bar1: { alignItems: "center", justifyContent: "center", paddingHorizontal: 15 },
  choice: { paddingHorizontal: 17, paddingTop: 2, paddingBottom: 16 },
  games: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  game: { height: 36, paddingHorizontal: 13, justifyContent: "center", borderWidth: 1, borderColor: "rgba(255,255,255,0.45)", maxWidth: "100%" },
  gameText: { fontSize: 13.5, fontWeight: "600", color: c.text },
  barMain: { fontSize: 14.5, fontWeight: "700", color: c.ink },
  barSide: { fontSize: 13.5, fontWeight: "600", color: c.text },
  code: { flexDirection: "row", gap: 7, marginTop: 14 },
  digit: { width: 46, height: 58, backgroundColor: c.ink, alignItems: "center", justifyContent: "center" },
  digitText: { fontSize: 30, fontWeight: "700", color: c.yellow, fontVariant: ["tabular-nums"] },
  empty: { alignItems: "center", paddingVertical: 28 },
  row: { flexDirection: "row", alignItems: "center" },
  listRow: { flexDirection: "row", alignItems: "center", paddingVertical: 11, gap: 6 },
  sep: { borderTopWidth: 1, borderTopColor: c.line },
  name: { fontSize: 15, fontWeight: "700", color: c.text },
  body: { fontSize: 14.5, color: c.text },
  sub: { fontSize: 13, color: c.text2, marginTop: 2, lineHeight: 18 },
  hint: { fontSize: 12.5, color: c.text3, marginTop: 6, lineHeight: 17 },
  label: { fontSize: 12.5, fontWeight: "600", color: c.text3, marginBottom: 7 },
  btnRoom: { paddingRight: 3, paddingBottom: 3 },
  behind: { position: "absolute", top: 3, left: 3, right: -3, bottom: -3 },
  sunk: { transform: [{ translateX: 3 }, { translateY: 3 }] },
  btn: { paddingHorizontal: 16, height: 40, borderWidth: 1, borderColor: c.edge, alignItems: "center", justifyContent: "center" },
  btnQuiet: { borderWidth: 0, paddingHorizontal: 10 },
  btnText: { fontSize: 14, fontWeight: "700", color: c.text },
  toggle: { width: 46, height: 26, borderWidth: 1.5, borderColor: "#6A6A6A", backgroundColor: c.ink, justifyContent: "center", paddingLeft: 4, marginLeft: 12 },
  knob: { width: 15, height: 15, backgroundColor: "#9A9A9A" },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 7 },
  chip: { paddingHorizontal: 13, height: 34, borderWidth: 1, borderColor: "rgba(255,255,255,0.32)", justifyContent: "center", maxWidth: 230 },
  chipOn: { borderColor: "transparent" },
  chipFull: { borderColor: "transparent", backgroundColor: c.text },
  chipMark: { position: "absolute", left: 0, top: 0, height: 34, backgroundColor: c.text },
  chipText: { fontSize: 13.5, fontWeight: "600" },
  input: { flex: 1, height: 42, borderWidth: 1, borderColor: c.edge, backgroundColor: c.bg, paddingHorizontal: 12, color: c.text, fontSize: 15, marginRight: 8 },
  bar: { height: 5, backgroundColor: c.edge, marginTop: 9, overflow: "hidden" },
  barFill: { height: "100%", width: "100%", transformOrigin: "0% 50%" },
  meter: { flexDirection: "row", alignItems: "flex-end", gap: 4, height: 46, marginTop: 16 },
  meterBar: { flex: 1, height: "100%", backgroundColor: c.ink, transformOrigin: "50% 100%" },
  light: { position: "absolute", left: 0, top: 0, width: 220, height: 220 },
  tap: { position: "absolute", left: 0, top: 0, width: 72, height: 72, borderWidth: 3 },
  padKey: { flex: 1, height: 58, backgroundColor: c.raised, alignItems: "center", justifyContent: "center" },
  tabs: { flexDirection: "row", borderTopWidth: 1, borderTopColor: c.line, backgroundColor: c.bg, paddingBottom: Platform.OS === "android" ? 10 : 0 },
  tab: { flex: 1, alignItems: "center", paddingTop: 11, paddingBottom: 4, gap: 5 },
  tabMark: { position: "absolute", left: 0, top: -1, width: 30, height: 3, backgroundColor: c.yellow },
  glow: { position: "absolute", left: 0, top: 0, width: 76, height: 56 },
  tabIcon: { width: 23, height: 23 },
  tabText: { fontSize: 10.5, color: c.text3, fontWeight: "600" },
  badge: { position: "absolute", top: -5, right: -9, minWidth: 16, height: 16, borderRadius: 8, backgroundColor: c.yellow, alignItems: "center", justifyContent: "center", paddingHorizontal: 4 },
  badgeText: { fontSize: 10, color: c.ink, fontWeight: "800" },
  toast: { position: "absolute", left: 16, right: 20, bottom: 84, zIndex: 10 },
  toastText: { backgroundColor: c.mint, color: c.ink, fontSize: 13.5, fontWeight: "600", padding: 14 },
  sheetWrap: { position: "absolute", left: 0, right: 0, top: 0, bottom: 0, zIndex: 20, backgroundColor: "rgba(0,0,0,0.65)", justifyContent: "flex-end" },
  sheet: { backgroundColor: c.card, borderTopWidth: 3, borderTopColor: c.yellow, padding: 20, paddingBottom: 36 },
  log: { fontSize: 11.5, color: c.text2, fontFamily: Platform.OS === "ios" ? "Menlo" : "monospace", marginBottom: 2 },
});
