// `npm run build:fast` entry point. Works the same on Windows cmd, PowerShell and POSIX shells.
//
// The old script was `BUILD_FAST=1 vite build`. That syntax only works in POSIX shells; npm on
// Windows runs scripts through cmd.exe, which fails with "'BUILD_FAST' is not recognized" before
// vite ever starts. Setting the variable here and calling vite's JS API avoids the shell entirely.
//
// package.json runs this with --max-old-space-size: the default Node heap is not enough for
// antd's module graph, and an OOM mid-build leaves src/octop/dashboard empty (emptyOutDir).
import { build } from "vite";

process.env.BUILD_FAST = "1";
await build();
