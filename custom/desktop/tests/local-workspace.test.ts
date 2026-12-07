import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import {
  AuthorizedWorkspaceStore,
  resolveSafePath,
} from "../src/authorized-workspaces";
import { executeWorkspaceOp } from "../src/local-workspace-executor";

function makeTempDir(prefix: string): string {
  return mkdtempSync(path.join(os.tmpdir(), prefix));
}

test("resolveSafePath allows valid relative & virtual-root paths and blocks escapes", () => {
  const base = makeTempDir("zeron-safe-path-");
  const root = path.join(base, "project");
  const outside = path.join(base, "outside");
  mkdirSync(root, { recursive: true });
  mkdirSync(outside, { recursive: true });
  writeFileSync(path.join(root, "readme.md"), "hello", "utf8");
  writeFileSync(path.join(outside, "secret.txt"), "top-secret", "utf8");

  try {
    // Valid root & relative & virtual-root "/" prefix
    const r0 = resolveSafePath(root, ".");
    assert.equal(r0.relPosix, "");
    const r1 = resolveSafePath(root, "readme.md");
    assert.equal(r1.relPosix, "readme.md");
    const r2 = resolveSafePath(root, "/readme.md");
    assert.equal(r2.relPosix, "readme.md");
    const r3 = resolveSafePath(root, "sub/new-file.txt", { allowMissingLeaf: true });
    assert.equal(r3.relPosix, "sub/new-file.txt");

    // Reject path traversal
    assert.throws(() => resolveSafePath(root, "../outside/secret.txt"), /escapes/);
    assert.throws(
      () => resolveSafePath(root, "sub/../../outside/secret.txt", { allowMissingLeaf: true }),
      /escapes/,
    );

    // Reject NUL bytes, UNC paths, Windows drive-relative paths, and out-of-root absolute paths
    assert.throws(() => resolveSafePath(root, "readme.md\0.txt"), /NUL/);
    assert.throws(() => resolveSafePath(root, "\\\\server\\share\\file.txt"), /UNC/);
    assert.throws(() => resolveSafePath(root, "//server/share/file.txt"), /UNC/);
    assert.throws(() => resolveSafePath(root, "C:relative.txt"), /drive-relative/);
    if (process.platform === "win32") {
      assert.throws(() => resolveSafePath(root, path.join(outside, "secret.txt")), /escapes/);
    }

    // Symlink escape defense (best-effort on Windows without SeCreateSymbolicLinkPrivilege)
    const linkPath = path.join(root, "escape-link");
    let linkCreated = false;
    try {
      symlinkSync(outside, linkPath, "junction");
      linkCreated = true;
    } catch {
      linkCreated = false;
    }
    if (linkCreated) {
      assert.throws(() => resolveSafePath(root, "escape-link/secret.txt"), /symlink|escapes/);
      assert.throws(
        () => resolveSafePath(root, "escape-link/new.txt", { allowMissingLeaf: true }),
        /symlink|escapes/,
      );
    }
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test("AuthorizedWorkspaceStore persists allowlist and ignores unauthorized bindings", () => {
  const userData = makeTempDir("zeron-auth-store-");
  const allowedDir = makeTempDir("zeron-allowed-");
  const unapprovedDir = makeTempDir("zeron-unapproved-");

  try {
    const store1 = new AuthorizedWorkspaceStore(userData);
    store1.authorizeDirectory(allowedDir);

    // Reload from disk in a fresh instance
    const store2 = new AuthorizedWorkspaceStore(userData);
    const active = store2.syncProjectBindings([
      { projectId: "prj_ok", localPath: allowedDir, allowExecute: true },
      { projectId: "prj_bad", localPath: unapprovedDir, allowExecute: true },
    ]);

    assert.equal(active.length, 1);
    assert.equal(active[0].projectId, "prj_ok");
    assert.ok(store2.getGrant("prj_ok"));
    assert.equal(store2.getGrant("prj_bad"), null);
  } finally {
    rmSync(userData, { recursive: true, force: true });
    rmSync(allowedDir, { recursive: true, force: true });
    rmSync(unapprovedDir, { recursive: true, force: true });
  }
});

test("executeWorkspaceOp supports agent file/search/execute ops and Studio fs_* ops", async () => {
  const root = makeTempDir("zeron-exec-op-");

  try {
    // 1. write_file + read_file (PeerFileTarget call_text returns { ok: true, text })
    const w = await executeWorkspaceOp(root, "write_file", {
      file_path: "reports/q3.md",
      content: "# Q3 Payroll\nTotal: 100\nTotal: 100\n",
    });
    assert.equal(w.ok, true);
    assert.match(String(w.text), /Wrote reports\/q3\.md/);

    const r = await executeWorkspaceOp(root, "read_file", {
      file_path: "reports/q3.md",
      offset: 0,
      limit: 50,
    });
    assert.equal(r.ok, true);
    assert.match(String(r.text), /# Q3 Payroll/);

    // 2. edit_file (replace_all=true)
    const e = await executeWorkspaceOp(root, "edit_file", {
      file_path: "reports/q3.md",
      old_string: "100",
      new_string: "250",
      replace_all: true,
    });
    assert.equal(e.ok, true);
    assert.match(String(e.text), /Edited reports\/q3\.md/);

    // 3. ls + glob + grep
    const ls = await executeWorkspaceOp(root, "ls", { path: "reports" });
    assert.equal(ls.ok, true);
    assert.match(String(ls.text), /reports\/q3\.md/);

    const glob = await executeWorkspaceOp(root, "glob", { pattern: "**/*.md" });
    assert.equal(glob.ok, true);
    assert.match(String(glob.text), /reports\/q3\.md/);

    const grep = await executeWorkspaceOp(root, "grep", { pattern: "250" });
    assert.equal(grep.ok, true);
    assert.match(String(grep.text), /reports\/q3\.md:2:Total: 250/);
    assert.match(String(grep.text), /reports\/q3\.md:3:Total: 250/);

    // 4. materialize (reads local file into base64 payload for server/IM delivery)
    mkdirSync(path.join(root, "assets"), { recursive: true });
    const rawPng = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x00, 0x01]);
    writeFileSync(path.join(root, "assets/chart.png"), rawPng);
    const mat = await executeWorkspaceOp(root, "materialize", {
      file_path: "assets/chart.png",
    });
    assert.equal(mat.ok, true);
    assert.equal(mat.name, "chart.png");
    assert.equal(mat.b64, rawPng.toString("base64"));

    // 5. Studio fs_list, fs_read (text & image), fs_write, fs_stat
    const fsList = await executeWorkspaceOp(root, "fs_list", { path: "" });
    assert.equal(fsList.ok, true);
    assert.ok((fsList.entries as Array<{ name: string }>).some((x) => x.name === "reports"));

    const fsReadText = await executeWorkspaceOp(root, "fs_read", { path: "reports/q3.md" });
    assert.equal(fsReadText.ok, true);
    assert.equal(fsReadText.kind, "text");
    assert.match(String(fsReadText.content), /250/);

    const fsReadImg = await executeWorkspaceOp(root, "fs_read", { path: "assets/chart.png" });
    assert.equal(fsReadImg.ok, true);
    assert.equal(fsReadImg.kind, "image");
    assert.match(String(fsReadImg.dataUrl), /^data:image\/png;base64,/);

    const fsWrite = await executeWorkspaceOp(root, "fs_write", {
      path: "reports/edited.txt",
      content: "saved-from-studio",
    });
    assert.equal(fsWrite.ok, true);

    const fsStat = await executeWorkspaceOp(root, "fs_stat", {
      paths: ["reports/q3.md", "reports/missing.txt"],
    });
    assert.equal(fsStat.ok, true);
    const stats = fsStat.stats as Record<string, { exists: boolean }>;
    assert.equal(stats["reports/q3.md"].exists, true);
    assert.equal(stats["reports/missing.txt"].exists, false);

    // 6. execute enabled vs disabled
    const execBlocked = await executeWorkspaceOp(
      root,
      "execute",
      { command: "echo blocked" },
      { allowExecute: false },
    );
    assert.equal(execBlocked.ok, true);
    assert.match(String(execBlocked.text), /no shell/i);

    const execAllowed = await executeWorkspaceOp(
      root,
      "execute",
      { command: "echo zeron_exec_ok" },
      { allowExecute: true },
    );
    assert.equal(execAllowed.ok, true);
    assert.match(String(execAllowed.text), /zeron_exec_ok/);
    assert.match(String(execAllowed.text), /\[exit code 0\]/);

    // 7. delete + traversal rejection
    const del = await executeWorkspaceOp(root, "delete", { file_path: "reports/edited.txt" });
    assert.equal(del.ok, true);
    assert.match(String(del.text), /Deleted reports\/edited\.txt/);

    const bad = await executeWorkspaceOp(root, "read_file", { file_path: "../escape.txt" });
    assert.equal(bad.ok, false);
    assert.match(String(bad.error), /escapes/);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
