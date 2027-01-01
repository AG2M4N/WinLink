import { NativeModule, requireOptionalNativeModule } from "expo";

/** Moonlight inside WinLink's Android app: opens a computer's screen on the phone (see docs/streaming.md). */
type Events = {
  /** The picture is gone: the person left it, or it ended by itself. */
  onClosed(e: { seconds: number }): void;
};

declare class WinlinkMoonlightModule extends NativeModule<Events> {
  /** false: this build came without Moonlight's source (packaging/stream/fetch.py android). */
  available(): boolean;
  /** This phone's screen, held sideways: pixels, pictures a second, how large things are drawn on it (percent). */
  display(): { w: number; h: number; hz: number; scale: number };
  /** Who answers there. cert: what pair() gave; without it nobody can be "paired". */
  look(host: string, port: number, cert: string | null): Promise<{ id: string; paired: boolean }>;
  /** Pairs with the four digits that the other side is told. Resolves with the computer's certificate. */
  pair(host: string, port: number, digits: string): Promise<string>;
  open(where: { host: string; port: number; cert: string; id: string; name: string; app: string },
    how: { w: number; h: number; hz: number; kbit: number; direct: boolean; buttons: boolean }): Promise<void>;
  close(): void;
}

export default requireOptionalNativeModule<WinlinkMoonlightModule>("WinlinkMoonlight");
