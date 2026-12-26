"""Optional browser layout regression test. Run python tests/test_layout.py.

Open http://127.0.0.1:7318/ to check the real styles and view functions with
long and short content. This test site has no accounts, database or API routes.
"""

import sys
import unittest
from pathlib import Path

from flask import Flask, render_template

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import access, quality, seed  # noqa: E402


def preview():
    app = Flask(
        __name__,
        static_folder=str(ROOT / "app/static"),
        template_folder=str(ROOT / "app/templates"),
    )

    @app.get("/")
    def report():
        return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
        <title>GridPilot · 布局验收</title>
        <style>body{font:16px/1.8 system-ui;margin:4vw;color:#16223a}
        iframe{border:0;height:950px;position:absolute;left:-5000px}
        pre{white-space:pre-wrap}</style>
        <h1>GridPilot · 布局验收</h1><pre id="summary">正在检查…</pre>
        <script>
        const sizes=[1440,1024,768,390,320],reports=new Map();
        addEventListener('message',e=>{
          if(e.origin!==location.origin||!sizes.includes(e.data?.width))return;
          reports.set(e.data.width,e.data);
          document.querySelector('#summary').textContent=sizes.map(w=>{
            const r=reports.get(w);
            return w+' px   '+(!r?'…':(r.errors.length?'FAIL '+r.errors.join(' / '):'PASS')+'   '+r.notes.join('   '));
          }).join('\\n');
        });
        for(const w of sizes){
          const frame=document.createElement('iframe');
          frame.title=w+'px'; frame.width=w; frame.src='/fixture'; document.body.append(frame);
        }
        </script></html>"""

    @app.get("/fixture")
    def fixture():
        html = render_template("index.html", page="settings", demo=True, csrf="")
        return html.replace("/static/control.js", "/probe.js")

    @app.get("/sample")
    def sample():
        now = 1789506420
        data = seed.demo(now)
        quality.initialize(data, True, now)
        data["templates"][0].update(description="单行描述")
        data["templates"][1].update(
            name="多种分辨率与输出格式的工作流配置" * 3,
            description="对照视频时长、清晰度和镜头运动逐项核对。" * 6,
        )
        return dict(
            access.snapshot(data, access.ROLES["admin"], now),
            me=dict(
                id=1, role="admin", permissions=access.ROLES["admin"], username="demo"
            ),
            users=[
                dict(
                    id=uid,
                    role=role,
                    username=name,
                    active=1,
                    last_login=now,
                    email=f"member{uid}@example.com",
                    custom=uid == 2,
                )
                for uid, (name, role) in enumerate(
                    [
                        ("ops_admin", "admin"),
                        ("林溪", "designer"),
                        ("陈果", "tester"),
                        ("周屿", "ops"),
                    ],
                    1,
                )
            ],
            policy=access.POLICY,
            environments=[
                dict(id=k, port=p)
                for k, p in [("dev", 7314), ("test", 7311), ("prod", 7315)]
            ],
            now=now,
            workers={},
        )

    @app.get("/probe.js")
    def probe():
        return app.response_class(
            (ROOT / "app/static/control.js")
            .read_text()
            .partition("// Even with polling")[0]
            + "\n;"
            + Path(__file__).with_name("layout.js").read_text(),
            mimetype="text/javascript",
        )

    return app


class LayoutTests(unittest.TestCase):
    def test_layout_harness_is_isolated(self):
        client = preview().test_client()
        self.assertEqual(client.get("/api/state").status_code, 404)
        self.assertEqual(client.get("/api/auth/status").status_code, 404)
        html = client.get("/fixture").get_data(as_text=True)
        self.assertNotIn("/static/control.js", html)
        self.assertIn("/probe.js", html)
        self.assertIn("/static/layout.css", html)
        self.assertGreater(len(client.get("/sample").json["templates"]), 1)
        self.assertEqual(client.get("/probe.js").status_code, 200)


if __name__ == "__main__":
    preview().run(host="127.0.0.1", port=7318, use_reloader=False, debug=False)
