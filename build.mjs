import { build } from "esbuild";
import { mkdir, copyFile } from "node:fs/promises";
for (const folder of ["extension", "public/landing", "public/control"])
  await mkdir("dist/" + folder, { recursive: true });
for (const [input, output] of Object.entries({
  "landing/coffee.html": "public/coffee.html",
  "landing/shop.html": "public/shop.html",
  "landing/coffee.svg": "public/coffee.svg",
  "landing/shop.svg": "public/shop.svg",
  "web/index.html": "public/index.html",
  "landing/index.html": "public/landing/index.html",
  "extension/manifest.json": "extension/manifest.json",
}))
  await copyFile(input, "dist/" + output);
await copyFile("landing/index.html", "dist/public/control/index.html");
await build({
  entryPoints: {
    "public/examples": "landing/examples.css",
    "public/app": "web/main.tsx",
    "public/sdk": "sdk/index.ts",
    "extension/worker": "extension/worker.ts",
    "extension/editor": "extension/editor.ts",
    "public/landing/style": "landing/style.css",
  },
  bundle: true,
  outdir: "dist",
  target: "chrome120",
  minify: true,
  loader: { ".woff2": "file" },
  assetNames: "public/fonts/[name]",
  define: { "process.env.NODE_ENV": '"production"' },
});
