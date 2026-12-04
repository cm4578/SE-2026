import "./copy-flowbite.mjs";
import "./copy-fonts.mjs";
import { execFile, spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import { setTimeout } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const windows = process.platform === "win32";
const run = promisify(execFile);
const cliPackage = new URL(
  import.meta.resolve("@tailwindcss/cli/package.json"),
);
const { bin } = JSON.parse(await readFile(cliPackage, "utf8"));
const tailwindCli = fileURLToPath(new URL(bin.tailwindcss, cliPackage));

function start(command, args, detached = false) {
  const child = spawn(command, args, { stdio: "inherit", detached });
  child.on("error", (error) => console.error(error.message));
  const finished = new Promise((resolve) => {
    child.once("close", (code) => resolve(code ?? 1));
  });
  return { child, finished };
}

function isRunning(child) {
  return child.pid && child.exitCode === null && child.signalCode === null;
}

async function stopDjango(child, signal) {
  if (!child.pid) return;

  if (!windows) {
    try {
      // Django 會在同一個行程群組啟動另一個 Python 行程，以便自動重新載入。
      process.kill(-child.pid, signal);
    } catch (error) {
      if (error.code !== "ESRCH") throw error;
    }
  } else if (isRunning(child)) {
    try {
      await run("taskkill.exe", ["/pid", String(child.pid), "/t", "/f"]);
    } catch (error) {
      if (isRunning(child)) {
        console.error(error.message);
        process.exitCode ||= 1;
        child.kill();
      }
    }
  }
}

let shutdownSignal;
const interrupted = new Promise((resolve) => {
  for (const [signal, code] of [
    ["SIGINT", 130],
    ["SIGTERM", 143],
  ]) {
    process.on(signal, () => {
      shutdownSignal ??= signal;
      resolve(code);
    });
  }
});

const django = start("uv", ["run", "manage.py", "runserver"], !windows);
const tailwind = start(process.execPath, [
  tailwindCli,
  "-i",
  "./frontend/input.css",
  "-o",
  "./static/css/app.css",
  "--watch",
]);

const allFinished = Promise.all([django.finished, tailwind.finished]);
const firstExitCode = await Promise.race([
  django.finished,
  tailwind.finished,
  interrupted,
]);
if (windows) {
  // 同一主控台的行程都會收到 Ctrl+C，先讓它們自行退出，再強制清理。
  await Promise.race([allFinished, setTimeout(500, undefined, { ref: false })]);
}

process.exitCode = shutdownSignal ? await interrupted : firstExitCode;
const signal = shutdownSignal ?? "SIGTERM";
if (isRunning(tailwind.child)) tailwind.child.kill(signal);
await stopDjango(django.child, signal);
await allFinished;
