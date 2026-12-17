"""Regression (v2.13.8): opening the YouTube modal in Đông mode blanked the whole app.

NamingModeControl read `resolved` before its `const` declaration, but only when
naming_mode == "dong", so it threw during render and React unmounted the entire UI.
Server-side rendering every mode/variant through Vite catches any render-time crash
without needing a browser or extra npm packages.
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
NODE = shutil.which("node")

RENDER_SCRIPT = r"""
import { createServer } from 'vite';
import React from 'react';
import { renderToString } from 'react-dom/server';
const server = await createServer({ server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom', logLevel: 'silent', optimizeDeps: { noDiscovery: true } });
const out = {};
try {
  const { default: Control } = await server.ssrLoadModule('/src/components/NamingModeControl.jsx');
  for (const naming_mode of ['default', 'dong'])
    for (const variant of ['modal', 'sidebar'])
      for (const dong_prefix of ['Đ', '', 'Đ1212', null]) {
        const key = `${naming_mode}/${variant}/${dong_prefix}`;
        try {
          const html = renderToString(React.createElement(Control, { variant, config: { naming_mode, dong_prefix }, ytCodePrefix: 'H1411001' }));
          out[key] = html.includes('naming-mode-dong') ? 'ok' : 'empty';
        } catch (e) { out[key] = String(e); }
      }
} finally { await server.close(); }
console.log('RESULT' + JSON.stringify(out));
process.exit(0);
"""


@unittest.skipUnless(NODE and (WEB_DIR / "node_modules" / "vite").is_dir(), "node + web/node_modules required")
class NamingModeControlRenderTest(unittest.TestCase):
    def test_renders_in_every_naming_mode_and_variant(self):
        proc = subprocess.run(
            [NODE, "--input-type=module", "-e", RENDER_SCRIPT],
            cwd=WEB_DIR, capture_output=True, text=True, encoding="utf-8", timeout=60,
        )
        line = next((l for l in proc.stdout.splitlines() if l.startswith("RESULT")), None)
        self.assertIsNotNone(line, proc.stderr[-2000:])
        results = json.loads(line[len("RESULT"):])
        self.assertEqual(len(results), 16)
        self.assertEqual({k: v for k, v in results.items() if v != "ok"}, {})


if __name__ == "__main__":
    unittest.main()
