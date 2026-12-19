// Converts the recorded WebM demo to an H.264 MP4 without ffmpeg.
//
//   node scripts/webm-to-mp4.mjs <in.webm> <out.mp4>
//
// Branded Chrome (Playwright channel "chrome") plays the WebM in a <video>, each presented frame
// is encoded with WebCodecs (H.264 High, AVCC), and the chunks are muxed here into a plain
// progressive MP4 with the moov box first ("faststart"), which LinkedIn and most players accept.
// The video is re-encoded frame by frame from the recording; nothing is added or edited.
import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);

// ------------------------------------------------------------------ MP4 boxes
const u32 = (n) => {
  const b = Buffer.alloc(4);
  b.writeUInt32BE(n >>> 0);
  return b;
};
const u16 = (n) => {
  const b = Buffer.alloc(2);
  b.writeUInt16BE(n);
  return b;
};
const box = (type, ...parts) => {
  const body = Buffer.concat(parts);
  return Buffer.concat([u32(8 + body.length), Buffer.from(type, "ascii"), body]);
};
const full = (type, version, flags, ...parts) =>
  box(type, Buffer.from([version, (flags >> 16) & 255, (flags >> 8) & 255, flags & 255]), ...parts);
const MATRIX = Buffer.concat([0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000].map(u32));

/**
 * Muxes H.264 samples (AVCC, length-prefixed NAL units) into a progressive MP4.
 * @param {{width:number,height:number,avcC:Buffer,samples:{data:Buffer,ts:number,key:boolean}[]}} v
 *   ts in microseconds, presentation order (no B-frames: WebCodecs emits none for this config).
 */
export function muxMp4({ width, height, avcC, samples }) {
  if (!samples.length) throw new Error("no samples to mux");
  const TS = 90000; // media timescale
  const t0 = samples[0].ts;
  const ticks = samples.map((s) => Math.round(((s.ts - t0) * TS) / 1e6));
  const durs = ticks.map((t, i) => (i + 1 < ticks.length ? ticks[i + 1] - t : 0));
  durs[durs.length - 1] = durs.length > 1 ? durs[durs.length - 2] : 3600;
  if (durs.some((d) => d <= 0)) throw new Error("timestamps must increase strictly");
  const total = durs.reduce((a, b) => a + b, 0);
  const movieDur = Math.round((total * 1000) / TS);

  // stts: run-length of sample durations.
  const runs = [];
  for (const d of durs) {
    if (runs.length && runs[runs.length - 1][1] === d) runs[runs.length - 1][0]++;
    else runs.push([1, d]);
  }
  const keys = samples.flatMap((s, i) => (s.key ? [i + 1] : []));
  if (keys[0] !== 1) throw new Error("the first sample must be a key frame");

  const moovWith = (mdatDataOffset) => {
    const avc1 = box(
      "avc1",
      Buffer.alloc(6),
      u16(1), // data reference index
      Buffer.alloc(16),
      u16(width),
      u16(height),
      u32(0x00480000),
      u32(0x00480000),
      u32(0),
      u16(1), // frame count
      Buffer.alloc(32), // compressor name
      u16(0x18),
      Buffer.from([0xff, 0xff]),
      box("avcC", avcC),
    );
    const stbl = box(
      "stbl",
      full("stsd", 0, 0, u32(1), avc1),
      full("stts", 0, 0, u32(runs.length), ...runs.flatMap(([n, d]) => [u32(n), u32(d)])),
      full("stss", 0, 0, u32(keys.length), ...keys.map(u32)),
      full("stsc", 0, 0, u32(1), u32(1), u32(samples.length), u32(1)),
      full("stsz", 0, 0, u32(0), u32(samples.length), ...samples.map((s) => u32(s.data.length))),
      full("stco", 0, 0, u32(1), u32(mdatDataOffset)),
    );
    const minf = box(
      "minf",
      full("vmhd", 0, 1, Buffer.alloc(8)),
      box("dinf", full("dref", 0, 0, u32(1), full("url ", 0, 1))),
      stbl,
    );
    const mdia = box(
      "mdia",
      full("mdhd", 0, 0, u32(0), u32(0), u32(TS), u32(total), u16(0x55c4), u16(0)),
      full(
        "hdlr",
        0,
        0,
        u32(0),
        Buffer.from("vide"),
        Buffer.alloc(12),
        Buffer.from("VideoHandler\0"),
      ),
      minf,
    );
    const tkhd = full(
      "tkhd",
      0,
      3, // enabled, in movie
      u32(0),
      u32(0),
      u32(1), // track id
      u32(0),
      u32(movieDur),
      Buffer.alloc(8),
      u16(0),
      u16(0),
      u16(0),
      u16(0),
      MATRIX,
      u32(width << 16),
      u32(height << 16),
    );
    const mvhd = full(
      "mvhd",
      0,
      0,
      u32(0),
      u32(0),
      u32(1000),
      u32(movieDur),
      u32(0x00010000),
      u16(0x0100),
      Buffer.alloc(10),
      MATRIX,
      Buffer.alloc(24),
      u32(2), // next track id
    );
    return box("moov", mvhd, box("trak", tkhd, mdia));
  };

  const ftyp = box("ftyp", Buffer.from("isom"), u32(512), Buffer.from("isomiso2avc1mp41"));
  const mdatBody = Buffer.concat(samples.map((s) => s.data));
  const probe = moovWith(0);
  const offset = ftyp.length + probe.length + 8; // the mdat header precedes the sample data
  const moov = moovWith(offset);
  if (moov.length !== probe.length) throw new Error("moov size changed");
  return Buffer.concat([ftyp, moov, u32(8 + mdatBody.length), Buffer.from("mdat"), mdatBody]);
}

// ------------------------------------------------------------------ encode in Chrome
/** Plays `webm` in branded Chrome and returns the encoded H.264 samples. Real time. */
export async function encodeWebm(webm, { bitrate = 6_000_000, keyEverySec = 2, from = 0 } = {}) {
  const { chromium } = require("playwright");
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage();
    // A secure origin, so WebCodecs is available; the WebM is served from memory.
    await page.route("https://transcode.local/**", (route) =>
      route.request().url().endsWith("/in.webm")
        ? route.fulfill({ contentType: "video/webm", body: webm })
        : route.fulfill({
            contentType: "text/html",
            body: "<!doctype html><html><body></body></html>",
          }),
    );
    await page.goto("https://transcode.local/");
    const samples = [];
    let avcC = null;
    await page.exposeFunction("__chunk", (b64, ts, key, desc) => {
      if (desc && !avcC) avcC = Buffer.from(desc, "base64");
      samples.push({ data: Buffer.from(b64, "base64"), ts, key });
    });
    const info = await page.evaluate(
      async ({ bitrate, keyEverySec, from }) => {
        const b64 = (buf) => {
          const u = new Uint8Array(buf);
          let s = "";
          for (let i = 0; i < u.length; i += 0x8000)
            s += String.fromCharCode(...u.subarray(i, i + 0x8000));
          return btoa(s);
        };
        const video = document.createElement("video");
        video.muted = true;
        video.src = "/in.webm";
        document.body.appendChild(video);
        await new Promise((ok, bad) => {
          video.onloadedmetadata = ok;
          video.onerror = () => bad(new Error("the WebM does not load"));
        });
        const width = video.videoWidth;
        const height = video.videoHeight;
        const pending = [];
        let failed = null;
        const encoder = new VideoEncoder({
          output: (chunk, meta) => {
            const data = new Uint8Array(chunk.byteLength);
            chunk.copyTo(data);
            const desc = meta?.decoderConfig?.description;
            pending.push(
              window.__chunk(
                b64(data),
                chunk.timestamp,
                chunk.type === "key",
                desc ? b64(desc) : null,
              ),
            );
          },
          error: (e) => (failed = e),
        });
        encoder.configure({
          codec: "avc1.640028", // H.264 High, level 4.0
          width,
          height,
          bitrate,
          framerate: 25,
          latencyMode: "quality",
          avc: { format: "avc" },
        });
        let lastKey = -Infinity;
        let lastTs = -1;
        let frames = 0;
        await new Promise((done) => {
          const onFrame = (_now, meta) => {
            const ts = Math.round((meta.mediaTime - from) * 1e6);
            if (ts > lastTs) {
              const frame = new VideoFrame(video, { timestamp: ts });
              const key = ts - lastKey >= keyEverySec * 1e6;
              if (key) lastKey = ts;
              encoder.encode(frame, { keyFrame: key });
              frame.close();
              lastTs = ts;
              frames++;
            }
            if (!video.ended) video.requestVideoFrameCallback(onFrame);
          };
          video.requestVideoFrameCallback(onFrame);
          video.onended = () => setTimeout(done, 300);
          video.play();
        });
        await encoder.flush();
        await Promise.all(pending);
        if (failed) throw failed;
        return { width, height, frames, duration: video.duration };
      },
      { bitrate, keyEverySec, from },
    );
    if (!avcC) throw new Error("the encoder gave no AVC decoder configuration");
    samples.sort((a, b) => a.ts - b.ts);
    return { ...info, avcC, samples };
  } finally {
    await browser.close();
  }
}

/** Loads the MP4 in Chrome and checks it plays: duration, size, and a non-blank frame. */
export async function checkMp4(mp4) {
  const { chromium } = require("playwright");
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage();
    await page.route("https://transcode.local/**", (route) =>
      route.request().url().endsWith("/out.mp4")
        ? route.fulfill({ contentType: "video/mp4", body: mp4 })
        : route.fulfill({
            contentType: "text/html",
            body: "<!doctype html><html><body></body></html>",
          }),
    );
    await page.goto("https://transcode.local/");
    return await page.evaluate(async () => {
      const v = document.createElement("video");
      v.muted = true;
      v.src = "/out.mp4";
      await new Promise((ok, bad) => {
        v.onloadeddata = ok;
        v.onerror = () => bad(new Error(`the MP4 does not play: ${v.error?.message ?? "unknown"}`));
      });
      // Play into the video (seeking a dark-theme frame right after load can read as blank).
      v.play();
      const until = Math.min(20, v.duration / 2);
      await new Promise((ok) => {
        const tick = () => (v.currentTime >= until ? ok() : v.requestVideoFrameCallback(tick));
        v.requestVideoFrameCallback(tick);
      });
      v.pause();
      const c = document.createElement("canvas");
      c.width = 320;
      c.height = 180;
      const g = c.getContext("2d");
      g.drawImage(v, 0, 0, 320, 180);
      const px = g.getImageData(0, 0, 320, 180).data;
      let sum = 0;
      for (let i = 0; i < px.length; i += 4) sum += px[i] + px[i + 1] + px[i + 2];
      return {
        duration: v.duration,
        width: v.videoWidth,
        height: v.videoHeight,
        meanRgbSum: sum / (px.length / 4), // 0 for a blank frame; ~100 for the dark-theme UI
        sampledAt: v.currentTime,
        canPlayH264: v.canPlayType('video/mp4; codecs="avc1.640028"'),
      };
    });
  } finally {
    await browser.close();
  }
}

/** Converts `input`, dropping its first `from` seconds. `output` is written only if the result plays. */
export async function webmToMp4(input, output, from = 0) {
  const webm = readFileSync(input);
  const enc = await encodeWebm(webm, { from });
  const mp4 = muxMp4(enc);
  const check = await checkMp4(mp4);
  const ok =
    check.width === enc.width &&
    check.height === enc.height &&
    check.meanRgbSum > 20 &&
    Math.abs(check.duration - enc.samples.at(-1).ts / 1e6) < 1;
  if (!ok) throw new Error(`MP4 check failed: ${JSON.stringify(check)}`);
  writeFileSync(output, mp4);
  return { frames: enc.frames, bytes: mp4.length, ...check };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [input, output] = process.argv.slice(2);
  if (!input || !output) {
    console.error("usage: node scripts/webm-to-mp4.mjs <in.webm> <out.mp4>");
    process.exit(2);
  }
  console.log(JSON.stringify(await webmToMp4(resolve(input), resolve(output))));
}
