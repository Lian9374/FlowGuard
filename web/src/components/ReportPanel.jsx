import React from "react";
import { display } from "../utils.js";
export function ReportPanel({ report }) {
  return (
    <div data-testid="report">
      <div className="report-summary">
        任务 {report?.task_status} · 业务判定 {report?.verdict || "尚未形成"} ·
        确认版本 v{report?.confirmed_version || "—"}
      </div>
      {report?.report?.checks?.length > 0 ? (
        <table>
          <thead>
            <tr>
              <th>检查项</th>
              <th>期望</th>
              <th>实际</th>
              <th>判定</th>
            </tr>
          </thead>
          <tbody>
            {report.report.checks.map((c) => (
              <tr key={c.name}>
                <td>{c.name}</td>
                <td>{display(c.expected)}</td>
                <td>
                  {c.name === "page_loaded"
                    ? (c.actual?.http_status ?? "—")
                    : display(c.actual)}
                </td>
                <td className={c.status}>{c.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted">
          执行完成后显示独立检查明细。暂停和取消不构成最终业务判定。
        </p>
      )}
      {report?.report && (
        <details>
          <summary>查看完整检查证据</summary>
          <pre>{JSON.stringify(report.report, null, 2)}</pre>
        </details>
      )}
      <div className="artifacts">
        {report?.artifacts?.map((a) =>
          a.type === "screenshot" ? (
            <figure key={a.name}>
              <a href={a.url} target="_blank" rel="noreferrer">
                <img alt={a.name} src={a.url} />
              </a>
              <figcaption>{a.name}</figcaption>
            </figure>
          ) : (
            <a className="download" key={a.name} href={a.url} download>
              下载 Playwright trace · {a.name}
            </a>
          ),
        )}
      </div>
    </div>
  );
}
