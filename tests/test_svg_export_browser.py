"""Run the actual StampMaker save button in headless Chromium."""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHROME = os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
PROBE = r"""
<script>
(async () => {
 const saves = [], results = {};
 let serverBlob;
 const okSvg = '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 L1 1"/></svg>';
 download = (blob, file) => saves.push({blob,file});
 window.fetch = async () => { throw Error("not configured"); };
 function reply(value, type = 'image/svg+xml', status = 200) {
   const response = new Response(value, {status, headers:{'Content-Type':type}});
   const fixture = new Blob([value], {type});
   fixture.text = async () => value;
   response.blob = async () => fixture;
   serverBlob = fixture;
   return response;
 }
 const cases = {
   valid: [() => reply(okSvg, 'image/svg+xml; charset=utf-8'), 1, 'SVG をサーバーから保存しました'],
   html: [() => reply('<html>Service offline</html>', 'text/html'), 0, 'SVG ではありません'],
   wrongRoot: [() => reply('<html/>'), 0, 'SVG ではありません'],
   truncated: [() => reply('<svg xmlns="http://www.w3.org/2000/svg">'), 0, 'SVG ではありません'],
   bodyFailure: [() => ({ok:true, blob:async()=>{throw Error('truncated body')}}), 0, 'SVG を読み取れません'],
   httpError: [() => reply('{"error":"invalid stamp"}', 'application/json', 400), 0, 'invalid stamp'],
   offline: [() => {throw Error('offline')}, 1, 'ブラウザ内'],
 };
 for (const [name,[response,count,message]] of Object.entries(cases)) {
   saves.length=0;
   window.fetch=async()=>response();
   const status = document.getElementById("status");
   status.textContent="";
   document.getElementById("saveSvg").click();
   for(let t=0;t<100 && !status.textContent;t++) await new Promise(r=>setTimeout(r,15));
   results[name]=saves.length===count && (status.textContent.includes(message) || (message === 'SVG ではありません' && status.textContent.includes('有効な SVG ではありません')))
      && saves.every(x=>x.file==='stamp.svg'&&x.blob.type.startsWith('image/svg+xml'))
      && (name!=='valid' || saves[0].blob===serverBlob);
 }
 const report = document.createElement("pre");
 report.id="svg-export-result"; report.textContent=JSON.stringify(results);
 document.body.appendChild(report);
})();
</script>
"""

@unittest.skipUnless(CHROME, "Chromium is required")
class SvgExportBrowserTest(unittest.TestCase):
    def test_real_save_button(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "index.html"
            page.write_text(html.replace("</body>", PROBE + "</body>", 1), encoding="utf-8")
            got = subprocess.run(
                [CHROME, "--headless", "--no-sandbox", "--disable-dev-shm-usage",
                 "--virtual-time-budget=10000", "--dump-dom", page.as_uri()],
                capture_output=True, text=True, timeout=30, check=True,
            )
            result = re.search(r'<pre id="svg-export-result">([^<]+)</pre>', got.stdout)
            self.assertIsNotNone(result, got.stderr[-1000:])
            cases = json.loads(result.group(1))
            self.assertEqual(len(cases), 7)
            for name, ok in cases.items():
                with self.subTest(name=name):
                    self.assertTrue(ok)

if __name__ == "__main__":
    unittest.main()
