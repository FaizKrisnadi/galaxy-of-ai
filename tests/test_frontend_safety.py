#!/usr/bin/env python3
"""Frontend safety tests: HTML escaping, URL scheme validation, and file:// postMessage handling."""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which("node") is not None


class TestFrontendSafety(unittest.TestCase):
    def test_arxiv_url_upgraded_to_https(self):
        for rel in ("sources/catalogue.json", "sources/topic_sources.json", "galaxy.html"):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("http://arxiv.org/abs/2310.16787", text, rel)
            self.assertIn("https://arxiv.org/abs/2310.16787", text, rel)

    def test_no_unsafe_iframe_reload_calls_remain(self):
        for rel in (
            "redesign-preview/index.html",
            "connection-map-preview/index.html",
            "connection-preview/index.html",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("contentWindow.location.reload", text, rel)

    def test_no_raw_location_origin_in_postmessage_calls(self):
        for rel in (
            "redesign-preview/i18n.js",
            "connection-map-preview/i18n.js",
            "connection-preview/i18n.js",
            "redesign-preview/galaxy.html",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("postMessage({type:'galaxy-language',language:value},location.origin)", text, rel)
            self.assertNotIn("postMessage({type:'galaxy-language',language},location.origin)", text, rel)
            self.assertNotIn('open:false}, window.location.origin)', text, rel)
            self.assertNotIn('open:true},window.location.origin)', text, rel)

    @unittest.skipUnless(HAS_NODE, "Node.js is required for JS runtime checks")
    def test_inline_scripts_parse_cleanly(self):
        script = r"""
const fs = require("fs");
const vm = require("vm");
const root = process.argv[1];
const files = [
  "galaxy.html",
  "public-release/index.html",
  "redesign-preview/galaxy.html",
  "redesign-preview/index.html",
  "connection-map-preview/index.html",
  "connection-preview/index.html",
];
for (const rel of files) {
  const html = fs.readFileSync(root + "/" + rel, "utf8");
  const scripts = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi)];
  if (!scripts.length) throw new Error("No inline scripts found in " + rel);
  scripts.forEach((m, i) => new vm.Script(m[1], { filename: `${rel}#${i}` }));
}
"""
        proc = subprocess.run(
            ["node", "-e", script, str(REPO_ROOT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    @unittest.skipUnless(HAS_NODE, "Node.js is required for JS runtime checks")
    def test_galaxy_escaping_and_url_helpers(self):
        script = r"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const html = fs.readFileSync(process.argv[1] + "/galaxy.html", "utf8");
const start = html.indexOf("function esc(value){");
const end = html.indexOf("/* stars", start);
if (start < 0 || end < 0) throw new Error("Could not locate escaping helpers in galaxy.html");
const sandbox = {};
vm.runInNewContext(html.slice(start, end), sandbox);

assert.strictEqual(
  sandbox.esc(`<img src=x onerror="alert('xss')">&`),
  "&lt;img src=x onerror=&quot;alert(&#39;xss&#39;)&quot;&gt;&amp;"
);
assert.strictEqual(sandbox.safeUrl("https://arxiv.org/abs/2310.16787"), "https://arxiv.org/abs/2310.16787");
assert.strictEqual(sandbox.safeUrl("http://example.org/report"), "http://example.org/report");
assert.strictEqual(sandbox.safeUrl("javascript:alert(1)"), null);
assert.strictEqual(sandbox.safeUrl("data:text/html,<script>alert(1)</script>"), null);
assert.strictEqual(sandbox.safeTierClass("F"), "t-F");
assert.strictEqual(sandbox.safeTierClass("F' onclick='alert(1)"), "t-unknown");
assert.strictEqual(
  sandbox.renderLink("javascript:alert(1)", "<b>Bad</b>"),
  "<span>&lt;b&gt;Bad&lt;/b&gt;</span>"
);
assert.strictEqual(
  sandbox.renderLink("https://example.org/?a=1&b=2", `A "Quote"`),
  "<a href='https://example.org/?a=1&amp;b=2' target='_blank' rel='noopener noreferrer'>A &quot;Quote&quot;</a>"
);
"""
        proc = subprocess.run(
            ["node", "-e", script, str(REPO_ROOT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    @unittest.skipUnless(HAS_NODE, "Node.js is required for JS runtime checks")
    def test_i18n_file_protocol_postmessage_and_source_filtering(self):
        script = r"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const root = process.argv[1];
for (const rel of [
  "redesign-preview/i18n.js",
  "connection-map-preview/i18n.js",
  "connection-preview/i18n.js",
]) {
  const code = fs.readFileSync(root + "/" + rel, "utf8");
  const posted = [];
  const listeners = {};
  const frameListeners = {};
  const frameWin = {
    postMessage(msg, targetOrigin) {
      if (targetOrigin === "null") throw new SyntaxError("Invalid targetOrigin 'null'");
      posted.push({ msg, targetOrigin });
    },
  };
  const frameEl = {
    contentWindow: frameWin,
    addEventListener(evt, fn) { frameListeners[evt] = fn; },
  };
  const selectorEl = {
    value: "en",
    addEventListener(evt, fn) { listeners["select:" + evt] = fn; },
  };
  const parentWin = { id: "parent" };
  const fakeWindow = {
    parent: parentWin,
    location: { protocol: "file:", origin: "null" },
    addEventListener(evt, fn) { listeners["win:" + evt] = fn; },
    GALAXY_TRANSLATIONS: {},
  };
  const fakeDoc = {
    documentElement: { lang: "en" },
    body: {},
    getElementById(id) {
      if (id === "galaxy-frame") return frameEl;
      if (id === "language-select") return selectorEl;
      return null;
    },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    createTreeWalker() { return { nextNode() { return null; } }; },
  };
  const sandbox = {
    window: fakeWindow,
    location: fakeWindow.location,
    document: fakeDoc,
    localStorage: { getItem() { return "en"; }, setItem() {} },
    MutationObserver: class { observe() {} },
    NodeFilter: { SHOW_TEXT: 4 },
    requestAnimationFrame(fn) { fn(); return 1; },
    cancelAnimationFrame() {},
    setTimeout() { return 1; },
    clearTimeout() {},
  };
  vm.runInNewContext(code, sandbox);

  // Trigger iframe load under file:// -> must postMessage with '*', never 'null'
  frameListeners.load();
  assert.strictEqual(posted.length, 1, rel);
  assert.strictEqual(posted[0].targetOrigin, "*", rel);

  // Trigger language change under file:// -> must postMessage with '*'
  listeners["select:change"]({ target: { value: "id" } });
  assert.strictEqual(posted.length, 2, rel);
  assert.strictEqual(posted[1].targetOrigin, "*", rel);
  assert.strictEqual(posted[1].msg.language, "id", rel);

  // Untrusted window message under file:// must be ignored
  listeners["win:message"]({ origin: "null", source: { id: "other" }, data: { type: "galaxy-language", language: "fr" } });
  assert.strictEqual(fakeDoc.documentElement.lang, "id", rel);

  // Parent window message under file:// must be accepted
  listeners["win:message"]({ origin: "null", source: parentWin, data: { type: "galaxy-language", language: "fr" } });
  assert.strictEqual(fakeDoc.documentElement.lang, "fr", rel);
}
"""
        proc = subprocess.run(
            ["node", "-e", script, str(REPO_ROOT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
