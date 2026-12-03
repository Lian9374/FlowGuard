import test from "node:test";
import assert from "node:assert/strict";
import { filterTasks, matchesFilter, money, display } from "../src/utils.js";

const tasks = [
  { id: "draft", prompt: "SKU 商品计划", status: "DRAFT" },
  { id: "running", prompt: "Create SKU", status: "RUNNING" },
  { id: "human", prompt: "确认目标", status: "WAITING_HUMAN" },
  { id: "done", prompt: "检查价格", status: "COMPLETED", verdict: "FAIL" },
  { id: "cancel", prompt: "取消任务", status: "CANCEL_REQUESTED" },
  { id: "cancelled", prompt: "已取消", status: "CANCELLED" },
];
test("active includes pending cancellation but excludes human pause and draft", () => {
  assert.deepEqual(
    filterTasks(tasks, "active").map((t) => t.id),
    ["running", "cancel"],
  );
});
test("completed FAIL remains a completed task, distinct from business success", () => {
  assert.deepEqual(
    filterTasks(tasks, "done").map((t) => t.id),
    ["done"],
  );
});
test("human filter contains only paused tasks", () => {
  assert.deepEqual(
    filterTasks(tasks, "human").map((t) => t.id),
    ["human"],
  );
});
test("search is case insensitive, trimmed, and combines with status filtering", () => {
  assert.deepEqual(
    filterTasks(tasks, "all", " sku ").map((t) => t.id),
    ["draft", "running"],
  );
  assert.deepEqual(
    filterTasks(tasks, "active", "SKU").map((t) => t.id),
    ["running"],
  );
  assert.deepEqual(filterTasks(tasks, "all", "不存在"), []);
});
test("all includes cancelled tasks and does not mutate the source", () => {
  assert.equal(filterTasks(tasks, "all").length, 6);
  assert.equal(tasks.length, 6);
  assert.equal(matchesFilter(tasks[0], "unknown"), false);
});
test("money input preserves zero and fractional yuan; absent remains blank", () => {
  assert.equal(money(0), 0);
  assert.equal(money(1), 0.01);
  assert.equal(money(1001), 10.01);
  assert.equal(money(null), "");
});
test("report display keeps false and zero visible", () => {
  assert.equal(display(false), "false");
  assert.equal(display(0), "0");
  assert.equal(display(null), "—");
  assert.equal(display(undefined), "—");
});
