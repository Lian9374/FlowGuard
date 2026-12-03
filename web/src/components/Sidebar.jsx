import React from "react";
import { statusLabels } from "../constants.js";
import { matchesFilter } from "../utils.js";
import { Icon, StatusDot } from "./Primitives.jsx";
export function Sidebar({
  tasks,
  visibleTasks,
  filter,
  query,
  id,
  onNew,
  onSelect,
  onFilter,
  onQuery,
}) {
  return (
    <aside>
      <a className="brand" href="/">
        <span className="brand-mark">
          <Icon name="shield" size={19} />
        </span>
        <span>FlowGuard</span>
        <span className="brand-chevron">
          <Icon name="chevron" size={13} />
        </span>
      </a>
      <div className="workspace">
        个人工作区 <span>浏览器工作流验证</span>
      </div>
      <button className="new" onClick={onNew}>
        <Icon name="plus" />
        新建验证任务
      </button>
      <div className="nav-section-label">工作区</div>
      <div className="view-nav">
        {[
          ["all", "grid", "全部任务"],
          ["active", "activity", "进行中"],
          ["human", "human", "待人工确认"],
          ["done", "check", "已完成"],
        ].map(([value, icon, label]) => (
          <button
            key={value}
            className={filter === value ? "selected" : ""}
            aria-pressed={filter === value}
            onClick={() => onFilter(value)}
          >
            <Icon name={icon} />
            <span>{label}</span>
            <small>{tasks.filter((t) => matchesFilter(t, value)).length}</small>
          </button>
        ))}
      </div>
      <h3>
        任务历史 <small>{tasks.length}</small>
      </h3>
      <div className="search-box">
        <Icon name="search" size={14} />
        <input
          aria-label="搜索任务"
          placeholder="搜索任务…"
          value={query}
          onChange={(e) => onQuery(e.target.value)}
        />
      </div>
      <nav aria-label="任务历史">
        {visibleTasks.map((t) => (
          <button
            key={t.id}
            className={"task-link " + (id === t.id ? "selected" : "")}
            onClick={() => onSelect(t.id)}
            aria-current={id === t.id ? "page" : undefined}
            title={t.prompt}
          >
            <StatusDot status={t.status} />
            <span className="task-info">
              <span>{t.prompt}</span>
              <small>
                {statusLabels[t.status] || t.status}
                {t.verdict && <em className={t.verdict}>{t.verdict}</em>}
              </small>
            </span>
          </button>
        ))}
        {tasks.length === 0 && (
          <p className="nav-empty">
            还没有任务
            <br />
            创建你的第一次验证
          </p>
        )}
      </nav>
      <footer>
        <span className="avatar">F</span>
        <div>
          FlowGuard Demo<small>本地工作区 · 个人版</small>
        </div>
        <span className="offline-dot" title="本地演示" />
      </footer>
    </aside>
  );
}
