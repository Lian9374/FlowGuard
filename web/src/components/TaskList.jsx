import React from "react";
import { scenarios, statusLabels } from "../constants.js";
import { Icon, StatusDot } from "./Primitives.jsx";
export function TaskList({ tasks, visibleTasks, onSelect }) {
  return (
    <section className="task-browser">
      <div className="list-heading">
        <h2>验证任务</h2>
        <span>{visibleTasks.length} 个任务</span>
      </div>
      {[
        "RUNNING",
        "QUEUED",
        "WAITING_HUMAN",
        "DRAFT",
        "COMPLETED",
        "ERROR",
        "CANCEL_REQUESTED",
        "CANCELLED",
      ].map((state) => {
        const group = visibleTasks.filter((t) => t.status === state);
        return (
          group.length > 0 && (
            <section className="task-group" key={state}>
              <div className="group-heading">
                <StatusDot status={state} />
                <strong>{statusLabels[state]}</strong>
                <span>{group.length}</span>
              </div>
              {group.map((t) => (
                <button
                  className="issue-row"
                  key={t.id}
                  onClick={() => onSelect(t.id)}
                >
                  <span className="issue-id">FG-{t.id.slice(0, 6)}</span>
                  <StatusDot status={t.status} />
                  <span className="issue-name">{t.prompt}</span>
                  <span className="issue-scenario">
                    {scenarios[t.scenario]}
                  </span>
                  <span className={"issue-verdict " + (t.verdict || "")}>
                    {t.verdict || "待检查"}
                  </span>
                  <Icon name="arrow" size={14} />
                </button>
              ))}
            </section>
          )
        );
      })}
      {visibleTasks.length === 0 && (
        <p className="list-empty">
          {tasks.length
            ? "没有符合筛选条件的任务。"
            : "暂无验证任务，生成并确认第一个计划后，会在这里记录。"}
        </p>
      )}
    </section>
  );
}
