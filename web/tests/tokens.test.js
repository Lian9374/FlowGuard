import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

test("every referenced design token is defined", () => {
  const css = readFileSync(new URL("../style.css", import.meta.url), "utf8");
  const definitions = new Set(
    [...css.matchAll(/(--[a-z0-9-]+)\s*:/g)].map((m) => m[1]),
  );
  for (const match of css.matchAll(/var\((--[a-z0-9-]+)/g)) {
    assert.ok(definitions.has(match[1]), `Undefined design token: ${match[1]}`);
  }
});
