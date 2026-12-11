import { useEffect, useRef, useState } from "react";

export type Wallpaper = {
  id: string;
  name: string;
  description: string;
  src: string;
  thumbnail: string;
  position: string;
  brightness: number;
  colors: [string, string, string];
  custom?: boolean;
};

/**
 * No wallpaper images ship in this repo (by design — public repo, no binaries).
 * The picker still supports (a) your own files in web/public/mine/ on this
 * machine (git-ignored) and (b) upload-your-own in Settings, both sampled for
 * gradient + main-UI accent exactly like bundled scenes used to be.
 */
export const WALLPAPERS: Wallpaper[] = [];

export const NONE_WALLPAPER: Wallpaper = {
  id: "none",
  name: "No wallpaper",
  description: "Plain dark ambience with the classic mint accent.",
  src: "",
  thumbnail: "",
  position: "center 50%",
  brightness: 1,
  colors: ["116, 151, 160", "75, 112, 100", "112, 125, 151"],
};

/**
 * Jason's own wallpapers, copied locally from ~/Downloads/new wallpapers.
 * This folder (web/public/mine/) is git-ignored on purpose: private only.
 * If the files are absent (fresh clone), the picker still renders and the
 * sampled-accent fallback colours below keep the UI coherent.
 */
export const MY_WALLPAPERS: Wallpaper[] = [
  {
    id: "my-interstellar",
    name: "Interstellar",
    description: "Your black-hole shot — warm accretion glow on black.",
    src: "/mine/my-interstellar.webp",
    thumbnail: "/mine/my-interstellar-thumb.webp",
    position: "center 50%",
    brightness: 0.72,
    colors: ["235, 190, 120", "90, 110, 150", "180, 140, 110"],
  },
  {
    id: "my-pragmata",
    name: "Pragmata",
    description: "Your astronaut and Earthrise — deep blue and moon grey.",
    src: "/mine/my-pragmata.webp",
    thumbnail: "/mine/my-pragmata-thumb.webp",
    position: "center 50%",
    brightness: 0.66,
    colors: ["90, 150, 210", "50, 80, 130", "140, 170, 200"],
  },
  {
    id: "my-deltarune-dark",
    name: "Deltarune dark",
    description: "Your magenta Deltarune art — the UI goes pink-purple.",
    src: "/mine/my-deltarune-dark.webp",
    thumbnail: "/mine/my-deltarune-dark-thumb.webp",
    position: "center 50%",
    brightness: 0.78,
    colors: ["210, 60, 140", "130, 40, 120", "90, 50, 140"],
  },
  {
    id: "my-deltarune-red",
    name: "Deltarune red",
    description: "Your red pixel Deltarune piece — full crimson accent.",
    src: "/mine/my-deltarune-red.webp",
    thumbnail: "/mine/my-deltarune-red-thumb.webp",
    position: "center 50%",
    brightness: 0.74,
    colors: ["220, 50, 70", "170, 35, 90", "200, 80, 90"],
  },
  {
    id: "my-oneshot",
    name: "OneShot neon",
    description: "Your OneShot city — magenta windows in the dark.",
    src: "/mine/my-oneshot.webp",
    thumbnail: "/mine/my-oneshot-thumb.webp",
    position: "center 50%",
    brightness: 0.78,
    colors: ["210, 70, 170", "120, 50, 160", "80, 80, 190"],
  },
  {
    id: "my-sunset-swings",
    name: "Sunset swings",
    description: "Your sunset swings (10.png) — burnt orange accent.",
    src: "/mine/my-sunset-swings.webp",
    thumbnail: "/mine/my-sunset-swings-thumb.webp",
    position: "center 50%",
    brightness: 0.7,
    colors: ["235, 140, 80", "180, 90, 80", "120, 90, 120"],
  },
  {
    id: "my-spotlights",
    name: "Spotlights",
    description: "Your cyan spotlights (28.png) — electric blue accent.",
    src: "/mine/my-spotlights.webp",
    thumbnail: "/mine/my-spotlights-thumb.webp",
    position: "center 50%",
    brightness: 0.72,
    colors: ["90, 200, 230", "60, 120, 180", "140, 200, 225"],
  },
  {
    id: "my-abnormality",
    name: "Abnormality",
    description: "Your cyan hands on black (5B.png) — teal accent.",
    src: "/mine/my-abnormality.webp",
    thumbnail: "/mine/my-abnormality-thumb.webp",
    position: "center 50%",
    brightness: 0.76,
    colors: ["80, 210, 215", "40, 140, 160", "120, 200, 205"],
  },
  {
    id: "my-sans-gold",
    name: "Sans gold",
    description: "Your Sans corridor (Sans.jpg) — golden accent.",
    src: "/mine/my-sans-gold.webp",
    thumbnail: "/mine/my-sans-gold-thumb.webp",
    position: "center 50%",
    brightness: 0.7,
    colors: ["235, 180, 90", "190, 130, 70", "240, 200, 130"],
  },
  {
    id: "my-stanley",
    name: "Stanley terminal",
    description: "Your Stanley Parable desk — muted green-yellow accent.",
    src: "/mine/my-stanley.webp",
    thumbnail: "/mine/my-stanley-thumb.webp",
    position: "center 50%",
    brightness: 0.72,
    colors: ["160, 190, 120", "70, 110, 110", "200, 180, 110"],
  },
  {
    id: "my-night-street",
    name: "Night street",
    description: "Your night street (11.png) — violet and amber neon.",
    src: "/mine/my-night-street.webp",
    thumbnail: "/mine/my-night-street-thumb.webp",
    position: "center 50%",
    brightness: 0.74,
    colors: ["140, 120, 210", "80, 90, 180", "200, 150, 120"],
  },
  {
    id: "my-tunnel",
    name: "Tunnel",
    description: "Your sci-fi tunnel (17.png) — orange on teal-black.",
    src: "/mine/my-tunnel.webp",
    thumbnail: "/mine/my-tunnel-thumb.webp",
    position: "center 50%",
    brightness: 0.7,
    colors: ["215, 130, 80", "90, 130, 140", "160, 110, 90"],
  },
];

const STORAGE_KEY = "atlas.wallpaper";
const CUSTOM_KEY = "atlas.customWallpapers.v1";
const MAX_CUSTOMS = 8;

function loadCustoms(): Wallpaper[] {
  try {
    const raw = window.localStorage.getItem(CUSTOM_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as Wallpaper[];
    return Array.isArray(parsed)
      ? parsed.filter((item) => item && typeof item.id === "string" && typeof item.src === "string" && item.src.startsWith("data:image/"))
      : [];
  } catch {
    return [];
  }
}

function persistCustoms(list: Wallpaper[]) {
  try {
    window.localStorage.setItem(CUSTOM_KEY, JSON.stringify(list));
  } catch {
    // Quota exceeded: drop the oldest uploaded wallpaper and retry once.
    try {
      window.localStorage.setItem(CUSTOM_KEY, JSON.stringify(list.slice(-4)));
    } catch {
      // Custom wallpapers remain usable for this session only.
    }
  }
}

function resolveWallpaper(id: string | null, customs: Wallpaper[]): Wallpaper {
  const all = [NONE_WALLPAPER, ...WALLPAPERS, ...MY_WALLPAPERS, ...customs];
  return all.find((wallpaper) => wallpaper.id === id) || NONE_WALLPAPER;
}

function storedWallpaper(customs: Wallpaper[]): Wallpaper {
  try {
    return resolveWallpaper(window.localStorage.getItem(STORAGE_KEY), customs);
  } catch {
    return NONE_WALLPAPER;
  }
}

function parseRgb(value: string): [number, number, number] {
  const parts = value.split(",").map((part) => Number.parseInt(part.trim(), 10));
  return [parts[0] || 0, parts[1] || 0, parts[2] || 0];
}

function rgbToHsl(r: number, g: number, b: number): [number, number, number] {
  const rn = r / 255;
  const gn = g / 255;
  const bn = b / 255;
  const maximum = Math.max(rn, gn, bn);
  const minimum = Math.min(rn, gn, bn);
  const lightness = (maximum + minimum) / 2;
  if (maximum === minimum) return [0, 0, lightness];
  const delta = maximum - minimum;
  const saturation = lightness > 0.5 ? delta / (2 - maximum - minimum) : delta / (maximum + minimum);
  let hue = 0;
  if (maximum === rn) hue = ((gn - bn) / delta + (gn < bn ? 6 : 0)) * 60;
  else if (maximum === gn) hue = ((bn - rn) / delta + 2) * 60;
  else hue = ((rn - gn) / delta + 4) * 60;
  return [hue, saturation, lightness];
}

function hslToRgb(hue: number, saturation: number, lightness: number): [number, number, number] {
  const chroma = (1 - Math.abs(2 * lightness - 1)) * saturation;
  const x = chroma * (1 - Math.abs(((hue / 60) % 2) - 1));
  const match = lightness - chroma / 2;
  let rgb: [number, number, number] = [0, 0, 0];
  if (hue < 60) rgb = [chroma, x, 0];
  else if (hue < 120) rgb = [x, chroma, 0];
  else if (hue < 180) rgb = [0, chroma, x];
  else if (hue < 240) rgb = [0, x, chroma];
  else if (hue < 300) rgb = [x, 0, chroma];
  else rgb = [chroma, 0, x];
  return rgb.map((channel) => Math.round((channel + match) * 255)) as [number, number, number];
}

/**
 * Derive the MAIN UI accent from a sampled palette: pick the most chromatic
 * zone (primary weighted), push saturation up, and clamp lightness into the
 * band that keeps dark button text readable. Grey wallpapers (wolf/fjord)
 * fall back to a slate-blue accent instead of washing the UI out.
 */
export function deriveAccent(palette: [string, string, string]): string {
  let best: [number, number, number] = [0, 0, 0];
  let bestHsl: [number, number, number] = [0, 0, 0];
  let bestScore = -Infinity;
  palette.forEach((entry, index) => {
    const rgb = parseRgb(entry);
    const hsl = rgbToHsl(rgb[0], rgb[1], rgb[2]);
    const score = hsl[1] * 100 + (index === 0 ? 18 : index === 1 ? 6 : 0);
    if (score > bestScore) {
      bestScore = score;
      best = rgb;
      bestHsl = hsl;
    }
  });
  void best;
  let [hue, saturation, lightness] = bestHsl;
  if (saturation < 0.1) {
    hue = saturation >= 0.04 ? hue : 205;
    saturation = 0.42;
  } else {
    saturation = Math.min(0.85, Math.max(0.45, saturation * 1.25));
  }
  lightness = Math.min(0.72, Math.max(0.6, lightness));
  const [r, g, b] = hslToRgb(hue, saturation, lightness);
  // Space-separated so rgb(var(--accent-rgb) / alpha) is valid modern CSS.
  return `${r} ${g} ${b}`;
}

function zoneColor(data: Uint8ClampedArray, width: number, height: number, zone: [number, number, number, number]): string {
  const [left, top, right, bottom] = zone;
  let red = 0;
  let green = 0;
  let blue = 0;
  let count = 0;
  for (let y = Math.floor(top * height); y < Math.floor(bottom * height); y += 2) {
    for (let x = Math.floor(left * width); x < Math.floor(right * width); x += 2) {
      const index = (y * width + x) * 4;
      red += data[index];
      green += data[index + 1];
      blue += data[index + 2];
      count += 1;
    }
  }
  if (!count) return "112, 145, 132";
  const channels = [red / count, green / count, blue / count];
  const mean = channels.reduce((sum, channel) => sum + channel, 0) / 3;
  const saturated = channels.map((channel) => Math.max(0, mean + (channel - mean) * 1.7));
  const maximum = Math.max(...saturated, 1);
  const gain = Math.max(1, 155 / maximum);
  return saturated.map((channel) => Math.round(Math.min(220, channel * gain))).join(", ");
}

function applyPalette(image: HTMLImageElement): [string, string, string] | null {
  const canvas = document.createElement("canvas");
  canvas.width = 72;
  canvas.height = 48;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) return null;
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
  return [
    zoneColor(data, canvas.width, canvas.height, [0.45, 0, 1, 0.42]),
    zoneColor(data, canvas.width, canvas.height, [0, 0.55, 0.55, 1]),
    zoneColor(data, canvas.width, canvas.height, [0.4, 0.28, 1, 0.78]),
  ];
}

async function fileToWallpaper(file: File): Promise<Wallpaper> {
  const objectUrl = URL.createObjectURL(file);
  try {
    const image = new Image();
    await new Promise<void>((resolve, reject) => {
      image.onload = () => resolve();
      image.onerror = () => reject(new Error(`Could not read ${file.name}`));
      image.src = objectUrl;
    });
    const maxDimension = 1600;
    const scale = Math.min(1, maxDimension / Math.max(image.naturalWidth, image.naturalHeight, 1));
    const width = Math.max(1, Math.round(image.naturalWidth * scale));
    const height = Math.max(1, Math.round(image.naturalHeight * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Image processing is unavailable in this browser");
    context.drawImage(image, 0, 0, width, height);
    const src = canvas.toDataURL("image/jpeg", 0.82);
    const baseName = file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
    return {
      id: `custom-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      name: (baseName || "My wallpaper").slice(0, 34),
      description: "Your uploaded wallpaper.",
      src,
      thumbnail: src,
      position: "center 50%",
      brightness: 0.62,
      colors: ["120, 160, 170", "80, 110, 140", "110, 140, 160"],
      custom: true,
    };
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

export function useAppearance() {
  const [customs, setCustoms] = useState<Wallpaper[]>(loadCustoms);
  const customsRef = useRef(customs);
  customsRef.current = customs;
  const [wallpaper, setWallpaper] = useState<Wallpaper>(() => storedWallpaper(loadCustoms()));
  const [accent, setAccent] = useState("121 226 179");

  useEffect(() => {
    let active = true;
    const root = document.documentElement;
    root.style.setProperty("--wallpaper-image", wallpaper.src ? `url("${wallpaper.src}")` : "none");
    root.style.setProperty("--wallpaper-position", wallpaper.position);
    root.style.setProperty("--wallpaper-brightness", wallpaper.brightness.toFixed(2));
    root.style.setProperty("--wallpaper-primary", wallpaper.colors[0]);
    root.style.setProperty("--wallpaper-secondary", wallpaper.colors[1]);
    root.style.setProperty("--wallpaper-tertiary", wallpaper.colors[2]);
    const presetAccent = deriveAccent(wallpaper.colors);
    root.style.setProperty("--accent-rgb", presetAccent);
    setAccent(presetAccent);
    try {
      window.localStorage.setItem(STORAGE_KEY, wallpaper.id);
    } catch {
      // The appearance still works when browser storage is unavailable.
    }

    if (!wallpaper.src) return () => { active = false; };
    const image = new Image();
    image.onload = () => {
      if (!active) return;
      const palette = applyPalette(image);
      if (!palette) return;
      root.style.setProperty("--wallpaper-primary", palette[0]);
      root.style.setProperty("--wallpaper-secondary", palette[1]);
      root.style.setProperty("--wallpaper-tertiary", palette[2]);
      const sampledAccent = deriveAccent(palette);
      root.style.setProperty("--accent-rgb", sampledAccent);
      setAccent(sampledAccent);
    };
    image.src = wallpaper.src;
    return () => {
      active = false;
      image.onload = null;
    };
  }, [wallpaper]);

  function selectWallpaper(id: string) {
    setWallpaper(resolveWallpaper(id, customsRef.current));
  }

  async function addCustomWallpapers(files: FileList | File[]) {
    const images = Array.from(files).filter((file) => file.type.startsWith("image/"));
    if (!images.length) return;
    const added: Wallpaper[] = [];
    for (const file of images.slice(0, 4)) {
      try {
        added.push(await fileToWallpaper(file));
      } catch {
        // Skip unreadable files; the rest still import.
      }
    }
    if (!added.length) return;
    const next = [...customsRef.current, ...added].slice(-MAX_CUSTOMS);
    customsRef.current = next;
    setCustoms(next);
    persistCustoms(next);
    setWallpaper(added[added.length - 1]);
  }

  function removeCustomWallpaper(id: string) {
    const next = customsRef.current.filter((item) => item.id !== id);
    customsRef.current = next;
    setCustoms(next);
    persistCustoms(next);
    if (wallpaper.id === id) setWallpaper(NONE_WALLPAPER);
  }

  return { wallpaper, selectWallpaper, customs, addCustomWallpapers, removeCustomWallpaper, accent };
}
