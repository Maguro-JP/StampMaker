"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function app() {
  const fields = new Map();
  const events = new Map();
  const calls = { fetch: 0, blob: 0, copy: 0 };
  const values = {
    text: "佐藤", shape: "circle", border: "double", color: "#c73e2c",
    background: "#ffffff", size: "512"
  };
  function field(id) {
    if (!fields.has(id)) {
      fields.set(id, {
        value: values[id] ?? "",
        get valueAsNumber() { return this.value === "" ? NaN : Number(this.value); },
        checked: id === "transparentBg",
        addEventListener(event, cb) { events.set(id + ":" + event, cb); },
      });
    }
    return fields.get(id);
  }
  const storage = new Map();
  vm.runInNewContext(script, {
    document: { getElementById: field, querySelectorAll: () => [] },
    localStorage: { getItem: k => storage.get(k), setItem: (k, v) => storage.set(k, v) },
    fetch() { calls.fetch++; return new Promise(() => {}); },
    navigator: { clipboard: { async writeText() { calls.copy++; } } },
    Blob: class { constructor() { calls.blob++; } },
    URL: { createObjectURL: () => "blob:test", revokeObjectURL() {} },
    Image: class {},
  });
  return { field, fire: (id, event, arg) => events.get(id + ":" + event)(arg), calls, storage };
}

test("invalid sizes leave preview and saved settings intact and block all exports", () => {
  const a = app();
  const valid = a.field("preview").innerHTML;
  for (const size of ["", "127", "300.5", "2049"]) {
    a.field("size").value = size;
    a.fire("size", "input");
    assert.match(a.field("status").textContent, /128.*2048/);
    assert.equal(a.field("preview").innerHTML, valid);
    assert.equal(JSON.parse(a.storage.get("stampmaker.v1")).size, 512);
    for (const button of ["saveSvg", "exportPng", "saveJson", "copySvg"]) {
      a.fire(button, "click");
      assert.match(a.field("status").textContent, /128.*2048/);
    }
  }
  assert.deepEqual(a.calls, { fetch: 0, blob: 0, copy: 0 });
});

test("legal custom and boundary sizes are preserved", async () => {
  const a = app();
  for (const size of [128, 300, 2048]) {
    a.field("size").value = String(size);
    a.fire("size", "input");
    assert.match(a.field("preview").innerHTML, new RegExp('width="' + size + '"'));
    assert.equal(JSON.parse(a.storage.get("stampmaker.v1")).size, size);
  }
  await a.fire("copySvg", "click");
  assert.equal(a.calls.copy, 1);
});

test("bad JSON size is rejected before applying unrelated changes", async () => {
  const a = app();
  const preview = a.field("preview").innerHTML;
  for (const size of [0, 300.5, 2049, "300", null]) {
    const value = JSON.stringify({ text: "東京", size });
    await a.fire("loadJson", "change", { target: { files: [{ text: async () => value }] } });
    assert.match(a.field("status").textContent, /読み込めません.*128.*2048/);
    assert.equal(a.field("text").value, "佐藤");
    assert.equal(a.field("size").value, "512");
    assert.equal(a.field("preview").innerHTML, preview);
  }
});
