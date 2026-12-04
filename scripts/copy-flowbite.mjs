import { copyFile, mkdir } from "node:fs/promises";

const source = new URL(
  "../node_modules/flowbite/dist/flowbite.min.js",
  import.meta.url,
);
const outputDirectory = new URL("../static/js/", import.meta.url);
const outputFile = new URL("flowbite.min.js", outputDirectory);

await mkdir(outputDirectory, { recursive: true });
await copyFile(source, outputFile);
