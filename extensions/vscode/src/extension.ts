/**
 * Extensión VibeSync (autónoma).
 *
 * Maneja `vscode://angelberrios.vibesync/join?code=…&host=…` (share link):
 * canjea el código, descarga el proyecto, **baja el conector autónomo**
 * (`vibesync_mcp.py`), instala sus 2 dependencias (`mcp httpx`) y escribe la
 * config MCP en el lugar correcto según el IDE (Antigravity / Cursor / VS Code /
 * Windsurf / VSCodium). El invitado no instala el paquete `vibesync`.
 *
 * Powered by VibeSync — creado originalmente por Angel Berrios.
 * (Aviso de atribución exigido por la AGPLv3 §7(b); no eliminar.)
 */
import * as vscode from "vscode";
import { exec } from "child_process";
import { promisify } from "util";
import * as http from "http";
import * as https from "https";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { URL, URLSearchParams } from "url";

const pexec = promisify(exec);
let status: vscode.StatusBarItem;
let output: vscode.OutputChannel;
let ctx: vscode.ExtensionContext;

interface JoinInfo { url: string; projectId: string; token: string; code: string; }

function cfg() {
  const c = vscode.workspace.getConfiguration("vibesync");
  const py = c.get<string>("pythonPath") || (process.platform === "win32" ? "python" : "python3");
  return {
    url: (c.get<string>("url") || "http://localhost:8000").replace(/\/$/, ""),
    projectId: c.get<string>("projectId") || "",
    bootstrapToken: c.get<string>("bootstrapToken") || "",
    python: py,
    autoInstallDeps: c.get<boolean>("autoInstallDeps") ?? true,
  };
}

function folder(): string | undefined {
  return vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
}

function active(): JoinInfo | undefined {
  return ctx.workspaceState.get("vibesync.active");
}

function httpJson(method: string, url: string, headers: Record<string, string>, body?: unknown): Promise<any> {
  return new Promise((resolve, reject) => {
    const u = new URL(url);
    const lib = u.protocol === "https:" ? https : http;
    const data = body ? JSON.stringify(body) : undefined;
    const req = lib.request(u, { method, headers: { "content-type": "application/json", ...headers } }, (res) => {
      let buf = ""; res.on("data", (d) => (buf += d));
      res.on("end", () => { try { resolve(JSON.parse(buf || "{}")); } catch { resolve({ raw: buf }); } });
    });
    req.on("error", reject); if (data) req.write(data); req.end();
  });
}

function httpGetText(url: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const u = new URL(url);
    const lib = u.protocol === "https:" ? https : http;
    lib.get(u, (res) => {
      if ((res.statusCode || 0) >= 400) { reject(new Error("HTTP " + res.statusCode)); return; }
      let buf = ""; res.on("data", (d) => (buf += d)); res.on("end", () => resolve(buf));
    }).on("error", reject);
  });
}

async function getToken(): Promise<string | undefined> {
  const a = active();
  if (a?.token) return a.token;
  const { url, projectId, bootstrapToken } = cfg();
  if (!bootstrapToken) return undefined;
  const r = await httpJson("POST", `${url}/auth/host`, {}, {
    subject: "host:vscode", session_id: "vscode", project_id: projectId, bootstrap_token: bootstrapToken });
  return r?.token;
}

/** Targets de config MCP según el IDE anfitrión (best-effort multi-fork). */
function mcpTargets(dir: string): { file: string; key: string }[] {
  const home = os.homedir();
  const app = (vscode.env.appName || "").toLowerCase();
  const out: { file: string; key: string }[] = [];
  out.push({ file: path.join(dir, ".mcp.json"), key: "mcpServers" });          // Claude Code / genérico
  if (app.includes("antigravity")) out.push({ file: path.join(home, ".gemini", "config", "mcp_config.json"), key: "mcpServers" });
  else if (app.includes("cursor")) out.push({ file: path.join(home, ".cursor", "mcp.json"), key: "mcpServers" });
  else if (app.includes("windsurf")) out.push({ file: path.join(home, ".codeium", "windsurf", "mcp_config.json"), key: "mcpServers" });
  else out.push({ file: path.join(dir, ".vscode", "mcp.json"), key: "servers" }); // VS Code / VSCodium nativo
  return out;
}

function writeMcpConfig(dir: string, info: JoinInfo, connectorPath: string): string[] {
  const { python } = cfg();
  const server = {
    command: python,
    args: [connectorPath],
    env: { VIBESYNC_URL: info.url, VIBESYNC_PROJECT_ID: info.projectId, VIBESYNC_GUEST_TOKEN: info.token },
  };
  const written: string[] = [];
  for (const t of mcpTargets(dir)) {
    try {
      fs.mkdirSync(path.dirname(t.file), { recursive: true });
      let data: any = {};
      try { data = JSON.parse(fs.readFileSync(t.file, "utf8")); } catch { /* nuevo */ }
      data[t.key] = data[t.key] || {};
      data[t.key].vibesync = server;
      fs.writeFileSync(t.file, JSON.stringify(data, null, 2));
      written.push(t.file);
    } catch { /* best-effort por target */ }
  }
  return written;
}

async function installDeps(): Promise<boolean> {
  const { python } = cfg();
  try {
    output.appendLine(`$ ${python} -m pip install mcp httpx`);
    const { stdout, stderr } = await pexec(`${python} -m pip install mcp httpx`);
    output.append(stdout + stderr);
    return true;
  } catch (e: any) {
    output.appendLine("⚠ no se pudieron instalar deps automáticamente: " + (e?.message || e));
    return false;
  }
}

async function openDashboard() {
  const url = active()?.url || cfg().url;
  const token = await getToken();
  vscode.env.openExternal(vscode.Uri.parse(token ? `${url}/?token=${token}` : `${url}/`));
}

async function showPending() {
  const token = await getToken();
  if (!token) { vscode.window.showWarningMessage("VibeSync: únete por un link o configura vibesync.bootstrapToken."); return; }
  const url = active()?.url || cfg().url;
  const r = await httpJson("GET", `${url}/sync/pending`, { authorization: `Bearer ${token}` });
  const items = (r?.pending || []) as any[];
  vscode.window.showInformationMessage(items.length
    ? `VibeSync: ${items.length} pendiente(s) — ${items[0].reason}` : "VibeSync: sin pendientes ✓");
}

/** Pega un link de invitación manualmente (alternativa al deep-link). */
async function joinByLink() {
  const link = await vscode.window.showInputBox({ prompt: "Pega el link de invitación de VibeSync", ignoreFocusOut: true });
  if (!link) return;
  try {
    const u = new URL(link);
    const code = u.pathname.split("/join/")[1]?.split("/")[0] || new URLSearchParams(u.search).get("code");
    const host = `${u.protocol}//${u.host}`;
    if (!code) throw new Error("link sin código");
    await handleJoin(code, host);
  } catch (e: any) { vscode.window.showErrorMessage("VibeSync: link inválido: " + (e?.message || e)); }
}

async function handleUri(uri: vscode.Uri) {
  const q = new URLSearchParams(uri.query);
  const code = q.get("code"); const host = q.get("host");
  if (!code || !host) { vscode.window.showErrorMessage("VibeSync: link inválido."); return; }
  await handleJoin(code, host);
}

async function handleJoin(code: string, host: string) {
  host = host.replace(/\/$/, "");
  let info: any;
  try { info = await httpJson("POST", `${host}/join/${code}/accept`, {}); }
  catch (e: any) { vscode.window.showErrorMessage("VibeSync: no se pudo canjear el link: " + e.message); return; }
  if (!info?.token) { vscode.window.showErrorMessage("VibeSync: invitación expirada o inválida."); return; }

  const pick = await vscode.window.showOpenDialog({
    canSelectFolders: true, canSelectFiles: false, openLabel: `Descargar "${info.project_id}" aquí` });
  if (!pick?.length) return;
  const parent = pick[0].fsPath;
  const dest = path.join(parent, info.project_id);

  try {
    await vscode.window.withProgress(
      { location: vscode.ProgressLocation.Notification, title: `VibeSync: descargando ${info.project_id}…` },
      async () => {
        if (info.repo_remote && /^(https?:|git@)/.test(info.repo_remote)) {
          await pexec(`git clone ${info.repo_remote} "${dest}"`, { cwd: parent });
        } else {
          fs.mkdirSync(dest, { recursive: true });
          await pexec(`curl -fsSL "${info.archive_url}" | tar -xz -C "${dest}" --strip-components=1`, { cwd: parent });
        }
      });
  } catch (e: any) {
    vscode.window.showErrorMessage("VibeSync: falló la descarga del proyecto: " + e.message); return;
  }
  const join: JoinInfo = { url: info.host_url || host, projectId: info.project_id, token: info.token, code };
  await ctx.globalState.update("vibesync.join:" + dest, join);
  await vscode.commands.executeCommand("vscode.openFolder", vscode.Uri.file(dest), { forceNewWindow: false });
}

/** Tras abrir la carpeta: baja el conector, instala deps y escribe la config MCP. */
async function applyPendingJoin() {
  const dir = folder(); if (!dir) return;
  const key = "vibesync.join:" + dir;
  const j = ctx.globalState.get<JoinInfo>(key);
  if (!j) return;
  await ctx.globalState.update(key, undefined);
  await ctx.workspaceState.update("vibesync.active", j);

  await vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: "VibeSync: dejando todo listo…" },
    async () => {
      const connectorPath = path.join(dir, "vibesync_mcp.py");
      try {
        const src = await httpGetText(`${j.url}/join/${j.code}/connector.py`);
        fs.writeFileSync(connectorPath, src);
      } catch (e: any) { output.appendLine("⚠ no se pudo bajar el conector: " + (e?.message || e)); }
      if (cfg().autoInstallDeps) await installDeps();
      const written = writeMcpConfig(dir, j, connectorPath);
      output.appendLine("config MCP escrita en:\n  " + written.join("\n  "));
    });

  render();
  const choice = await vscode.window.showInformationMessage(
    `VibeSync: te uniste a "${j.projectId}" ✓ — conector + MCP listos. Recarga para activar los tools.`,
    "Recargar ahora");
  if (choice === "Recargar ahora") vscode.commands.executeCommand("workbench.action.reloadWindow");
}

function render() {
  const on = !!active();
  status.text = on ? "$(diamond) VibeSync" : "$(circle-slash) VibeSync";
  status.tooltip = on ? "Conectado · clic para Mission Control" : "VibeSync (sin proyecto unido)";
  status.show();
}

export function activate(context: vscode.ExtensionContext) {
  ctx = context;
  output = vscode.window.createOutputChannel("VibeSync");
  status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 100);
  status.command = "vibesync.openDashboard";
  context.subscriptions.push(
    status, output,
    vscode.window.registerUriHandler({ handleUri }),
    vscode.commands.registerCommand("vibesync.openDashboard", openDashboard),
    vscode.commands.registerCommand("vibesync.join", joinByLink),
    vscode.commands.registerCommand("vibesync.installDeps", installDeps),
    vscode.commands.registerCommand("vibesync.showPending", showPending),
  );
  render();
  applyPendingJoin();
}

export function deactivate() { /* nada que limpiar */ }
