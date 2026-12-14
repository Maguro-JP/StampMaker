"""Run the real browser form against the real StampMaker HTTP handler."""
import json
import os
import threading
import unicodedata
import urllib.request
import urllib.error
from pathlib import Path

from playwright.sync_api import sync_playwright
from server import Handler, ThreadingHTTPServer

def run():
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{http.server_port}"
    results = {}
    def api(s):
        req = urllib.request.Request(url + "/api/stamp?format=svg", json.dumps({"text":s}).encode(), method="POST")
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"], args=["--no-sandbox"])
            page = browser.new_page()
            page.goto(url)
            def words(s):
                page.locator("#text").fill(s)
                return page.locator("#preview svg text").all_text_contents()
            def download(id):
                with page.expect_download(timeout=2500) as d:
                    page.locator(id).click()
                return Path(d.value.path()).read_bytes()
            def files(s):
                words(s)
                try:
                    return tuple(download(id) for id in ("#saveSvg", "#exportPng", "#saveJson"))
                except Exception:
                    return None
            def nfd(s):
                return unicodedata.normalize("NFD", s)
            results["four_kana"] = words(nfd("ガギグゲ")) == list("ガギグゲ")
            results["short_kana"] = words(nfd("ぱヴ")) == list("ぱヴ")
            results["normal"] = words("山田花子") == list("山田花子")
            results["unrelated"] = words("e\u0301🐟") == list("e\u0301🐟")
            results["api_equal"] = api(nfd("ガギグゲ")) == api("ガギグゲ") and api("ガギグゲ")[0] == 200
            results["api_limit"] = api(nfd("ガギグゲゴ"))[0] == 400
            a, b = files("ガギグゲ"), files(nfd("ガギグゲ"))
            results["exports"] = bool(a and b and a == b)
            page.locator("input[type=file]").set_input_files({"name":"stamp.json","mimeType":"application/json","buffer":json.dumps({"text":nfd("パピプペ")}).encode()})
            page.wait_for_timeout(250)
            results["json_import"] = page.locator("#preview svg text").all_text_contents() == list("パピプペ")
            browser.close()
    finally:
        http.shutdown()
        http.server_close()
    print(results, sum(results.values()), "/", len(results))
    return all(results.values())

if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
