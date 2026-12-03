import React from "react";
import { scenarios, shops } from "../constants.js";
import { money } from "../utils.js";
export function PlanEditor({
  task,
  plan,
  setPlan,
  busy,
  dirty,
  edit,
  onSave,
  onConfirm,
}) {
  return (
    <>
      {" "}
      {task && plan && (
        <article className="card" data-testid="plan">
          <div className="card-title">
            <h2>测试计划</h2>
            <span className="step">
              v{task.plan_version}
              {task.confirmed_version
                ? " · 已确认 v" + task.confirmed_version
                : ""}
            </span>
          </div>
          <div className="metadata">
            {shops[plan.shop || "classic"]} · {scenarios[task.scenario]} ·{" "}
            {task.provider}
          </div>
          <label>
            操作目标
            <select
              aria-label="操作目标"
              disabled={task.status !== "DRAFT"}
              value={plan.operation}
              onChange={(e) => setPlan({ ...plan, operation: e.target.value })}
            >
              <option value="create">创建商品并更新</option>
              <option value="update">修改已有商品</option>
              <option value="inspect">搜索并检查前台</option>
            </select>
          </label>
          <label>
            商品名称
            <input
              aria-label="商品名称"
              disabled={task.status !== "DRAFT" || plan.operation !== "create"}
              value={plan.initial.name}
              onChange={(e) =>
                setPlan({
                  ...plan,
                  initial: { ...plan.initial, name: e.target.value },
                  target: { ...plan.target, name: e.target.value },
                })
              }
            />
          </label>
          <label>
            目标 SKU
            {plan.candidates?.length && !plan.pause_at_runtime ? (
              <select
                aria-label="目标 SKU"
                disabled={task.status !== "DRAFT"}
                value={plan.sku || ""}
                onChange={(e) =>
                  setPlan({ ...plan, sku: e.target.value || null })
                }
              >
                <option value="">请选择目标</option>
                {plan.candidates.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            ) : (
              <input
                aria-label="目标 SKU"
                readOnly
                value={plan.sku || "运行时从两个候选中人工选择"}
              />
            )}
          </label>
          <div className="two">
            {["initial", "target"].map((which, i) => (
              <fieldset key={which} disabled={task.status !== "DRAFT"}>
                <legend>{i ? "目标状态" : "初始状态"}</legend>
                <label>
                  价格（元）
                  <input
                    aria-label={i ? "目标价格" : "初始价格"}
                    type="number"
                    min="0"
                    step="0.01"
                    value={money(plan[which].price)}
                    onChange={(e) =>
                      edit(
                        which,
                        "price",
                        e.target.value === ""
                          ? null
                          : Math.round(Number(e.target.value) * 100),
                      )
                    }
                  />
                </label>
                <label>
                  库存
                  <input
                    aria-label={i ? "目标库存" : "初始库存"}
                    type="number"
                    min="0"
                    step="1"
                    value={plan[which].stock ?? ""}
                    onChange={(e) =>
                      edit(
                        which,
                        "stock",
                        e.target.value === "" ? null : Number(e.target.value),
                      )
                    }
                  />
                </label>
              </fieldset>
            ))}
          </div>
          <h4>独立检查项</h4>
          <div className="chips">
            {plan.checks.map((c) => (
              <span key={c}>{c}</span>
            ))}
          </div>
          {plan.questions?.length > 0 && (
            <div className="question">待明确：{plan.questions.join("；")}</div>
          )}
          {task.status === "DRAFT" && (
            <div className="actions">
              <button disabled={busy || !dirty} onClick={onSave}>
                保存为新版本
              </button>
              <button
                className="primary"
                disabled={busy || dirty || plan.questions.length > 0}
                onClick={onConfirm}
              >
                确认此版本并入队
              </button>
            </div>
          )}
          <small className="hint">
            {task.status === "DRAFT"
              ? "修改后先保存，再确认准确版本。"
              : "执行使用已确认版本，后续无法修改该版本。"}
          </small>
        </article>
      )}
    </>
  );
}
