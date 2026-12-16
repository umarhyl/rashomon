import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const here = path.dirname(fileURLToPath(import.meta.url));
const staticDir = path.resolve(here, "../static");

fs.rmSync(staticDir, { recursive: true, force: true });
fs.mkdirSync(path.join(staticDir, "assets"), { recursive: true });

await build({
  entryPoints: [path.join(here, "src/main.js")],
  bundle: true,
  minify: true,
  format: "iife",
  outfile: path.join(staticDir, "assets", "app.js"),
  logLevel: "info",
  define: { "process.env.NODE_ENV": '"production"' },
});

fs.copyFileSync(
  path.join(here, "src", "styles.css"),
  path.join(staticDir, "assets", "styles.css")
);

fs.writeFileSync(
  path.join(staticDir, "index.html"),
  `<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Rashomon — Ransomware-Ready Backup</title>
    <link rel="stylesheet" href="/static/assets/styles.css" />
  </head>
  <body>
    <div id="root"></div>
    <script defer src="/static/assets/app.js"></script>
  </body>
</html>
`,
  "utf8"
);
