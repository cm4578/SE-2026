import { cp, mkdir } from "node:fs/promises";

// Tailwind 會把字型的 CSS 併進 static/css/app.css，但不改寫裡面的 url(./files/...)，
// 所以字型檔要放在 app.css 旁邊的 files/。
const outputDirectory = new URL("../static/css/files/", import.meta.url);

await mkdir(outputDirectory, { recursive: true });
for (const font of ["noto-sans-tc", "noto-serif-tc"]) {
  await cp(
    new URL(
      `../node_modules/@fontsource-variable/${font}/files/`,
      import.meta.url,
    ),
    outputDirectory,
    { recursive: true },
  );
}
