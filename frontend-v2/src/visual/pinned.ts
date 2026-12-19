// One loader for SHA-pinned static JSON: the page draws only bytes that hash to the committed pin.
import { useEffect, useState } from "react";
import type { Origin } from "@/visual/Num";

export type Pin = { file: string; url: string; sha256: string; bytes: number; maxBytes: number };

export type Pinned<T> = { body: T; url: string; sha256: string };

export type PinnedLoad<T> =
  | { status: "loading" }
  | { status: "unavailable"; reason: string }
  | ({ status: "ok" } & Pinned<T>);

async function sha256Hex(bytes: ArrayBuffer) {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

/** Fetch, check length and SHA-256, then parse. Any failure is "unavailable" with its reason. */
export async function loadPinned<T>(
  pin: Pin,
  parse: (value: unknown) => T,
): Promise<PinnedLoad<T>> {
  const no = (reason: string) => ({ status: "unavailable", reason }) as const;
  try {
    if (!globalThis.crypto?.subtle) return no("Web Crypto is unavailable to verify the file.");
    const response = await fetch(pin.url, { credentials: "omit", cache: "no-cache" });
    if (!response.ok) return no(`${pin.url} returned HTTP ${response.status}`);
    const bytes = await response.arrayBuffer();
    if (bytes.byteLength > pin.maxBytes) return no(`Oversized: ${bytes.byteLength} bytes.`);
    if (bytes.byteLength !== pin.bytes)
      return no(`Length mismatch: expected ${pin.bytes} bytes, received ${bytes.byteLength}.`);
    const digest = await sha256Hex(bytes);
    if (digest !== pin.sha256)
      return no(
        `SHA-256 mismatch: expected ${pin.sha256.slice(0, 16)}…, received ${digest.slice(0, 16)}….`,
      );
    const body = parse(JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes)));
    return { status: "ok", body, url: pin.url, sha256: digest };
  } catch (error) {
    return no(
      `Could not verify ${pin.url}: ${error instanceof Error ? error.message : String(error)}`,
    );
  }
}

/** ``pin`` and ``parse`` must be module constants: the file is loaded once per mount. */
export function usePinned<T>(pin: Pin, parse: (value: unknown) => T): PinnedLoad<T> {
  const [state, setState] = useState<PinnedLoad<T>>({ status: "loading" });
  useEffect(() => {
    let alive = true;
    void loadPinned(pin, parse).then((s) => alive && setState(s));
    return () => {
      alive = false;
    };
  }, [pin, parse]);
  return state;
}

/** Provenance of one value in a pinned file. */
export function pinnedOrigin(
  load: { url: string; sha256: string },
  shaNamedBy: string,
  ptr: string,
  note: string,
  extra: Partial<Origin> = {},
): Origin {
  return { kind: "replay", src: load.url, sha256: load.sha256, shaNamedBy, ptr, note, ...extra };
}
