import { ReportPanel } from "./ReportPanel.jsx";
import React from "react";
import { kinds } from "../constants.js";
export function EvidencePanel({ tab, setTab, events, all, setAll, report }) {
  return (
    <article className="card evidence">
      <div className="tabs">
        <button
          className={tab === "timeline" ? "on" : ""}
          onClick={() => setTab("timeline")}
        >
          执行时间线 <span data-testid="event-count">{events.length}</span>
        </button>
        <button
          className={tab === "report" ? "on" : ""}
          onClick={() => setTab("report")}
        >
          报告与产物
        </button>
      </div>
      {tab === "timeline" ? (
        <>
          <div className="timeline">
            {(all ? events : events.slice(-70)).map((e) => (
              <div
                className={"event " + e.kind}
                key={e.id}
                data-event-id={e.id}
              >
                <div className="event-head">
                  <strong>{kinds[e.kind] || e.kind}</strong>
                  <time>
                    {new Date(e.created_at).toLocaleTimeString()} · #{e.id}
                  </time>
                </div>
                <EventData event={e} />
              </div>
            ))}
            {events.length === 0 && (
              <p className="muted">正在从持久化历史加载事件…</p>
            )}
          </div>
          {events.length > 70 && (
            <button onClick={() => setAll(!all)}>
              {all ? "收起早期事件" : "显示全部历史事件"}
            </button>
          )}
          <small className="hint">
            事件由服务器持久化；刷新与重连后继续展示。
          </small>
        </>
      ) : (
        <ReportPanel report={report} />
      )}
    </article>
  );
}
function EventData({ event: e }) {
  const d = e.data;
  if (e.kind === "model_action") return <code>{JSON.stringify(d.action)}</code>;
  if (e.kind === "page_summary")
    return (
      <p className="muted">
        {d.phase} · {d.summary?.elements?.length} 个可见控件 · {d.summary?.url}
      </p>
    );
  if (e.kind === "checker")
    return (
      <p className={d.status}>
        {d.status} ·{" "}
        {d.checks
          ?.filter((c) => c.status === "FAIL")
          .map((c) => c.name)
          .join("、") || "独立检查已完成"}
      </p>
    );
  return (
    <p>
      {d.message ||
        d.reason ||
        d.error ||
        d.outcome ||
        d.verdict ||
        (e.kind === "intent_persisted"
          ? d.operation + " · " + d.sku
          : JSON.stringify(d))}
    </p>
  );
}
