import React from "react";
import { statusLabels } from "../constants.js";
import { StatusDot } from "./Primitives.jsx";
export function TaskStatus({
  task,
  busy,
  active,
  choice,
  setChoice,
  onCancel,
  onResume,
}) {
  return (
    <>
      {" "}
      <article className="card status-card">
        <div>
          <span className="muted">任务状态</span>
          <strong
            data-testid="task-status"
            className={"status " + task.status}
            title={statusLabels[task.status]}
          >
            <StatusDot status={task.status} />
            {task.status}
          </strong>
        </div>
        <div>
          <span className="muted">最终业务判定</span>
          <strong
            data-testid="verdict"
            className={"verdict " + (task.verdict || "")}
          >
            {task.verdict && <StatusDot status={task.verdict} />}{" "}
            {task.verdict || "尚无最终判定"}
          </strong>
        </div>
        {active && (
          <button
            className="danger"
            disabled={busy || task.status === "CANCEL_REQUESTED"}
            onClick={onCancel}
          >
            {task.status === "CANCEL_REQUESTED" ? "正在取消…" : "取消任务"}
          </button>
        )}
        <small className="run-id" title={task.run_id}>
          RUN ID <span>{task.run_id}</span>
        </small>
      </article>
      {task.status === "WAITING_HUMAN" && (
        <article className="card human" data-testid="human">
          <h2>需要你确认目标</h2>
          <p>{task.human?.reason}</p>
          <p className="muted">
            确认仅用于恢复核对，不会强制重发未确认的写入。
          </p>
          <label>
            待确认 SKU
            <select
              aria-label="待确认 SKU"
              value={choice}
              onChange={(e) => setChoice(e.target.value)}
            >
              <option value="">请选择准确目标</option>
              {task.human?.candidates?.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <button
            className="primary"
            disabled={!choice || busy}
            onClick={onResume}
          >
            确认目标并恢复
          </button>
        </article>
      )}
    </>
  );
}
