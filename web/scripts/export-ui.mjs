// Copy only a successfully generated Next.js export into the Python package.
import { access, cp, mkdir, rename, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const source = fileURLToPath(new URL("../out/", import.meta.url));
const destination = fileURLToPath(
  new URL("../../invoice_workspace/static/", import.meta.url),
);
const staging = fileURLToPath(
  new URL("../../invoice_workspace/.static-build/", import.meta.url),
);
await access(new URL("../out/index.html", import.meta.url));
await access(new URL("../out/_next/", import.meta.url));
await rm(staging, { recursive: true, force: true });
await mkdir(staging, { recursive: true });
await cp(source, staging, { recursive: true });
await rm(destination, { recursive: true, force: true });
await rename(staging, destination);
console.log("Next.js static export copied to invoice_workspace/static");
