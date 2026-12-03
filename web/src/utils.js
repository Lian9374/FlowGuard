export const money = (v) => (v === null ? "" : v / 100);
export const display = (v) =>
  v === null || v === undefined
    ? "—"
    : typeof v === "object"
      ? JSON.stringify(v)
      : String(v);

export function matchesFilter(task, filter) {
  return (
    filter === "all" ||
    (filter === "active" &&
      ["QUEUED", "RUNNING", "CANCEL_REQUESTED"].includes(task.status)) ||
    (filter === "human" && task.status === "WAITING_HUMAN") ||
    (filter === "done" && task.status === "COMPLETED")
  );
}
export function filterTasks(tasks, filter, query = "") {
  return tasks.filter(
    (t) =>
      matchesFilter(t, filter) &&
      t.prompt.toLowerCase().includes(query.trim().toLowerCase()),
  );
}
