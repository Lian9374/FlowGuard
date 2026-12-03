import React from "react";
import { scenarios, shops } from "../constants.js";
export function TaskComposer({
  shop,
  setShop,
  prompt,
  setPrompt,
  provider,
  setProvider,
  scenario,
  setScenario,
  busy,
  onGenerate,
}) {
  return (
    <article className="card composer">
      <div className="card-title">
        <h2>测试目标</h2>
      </div>
      <p className="muted">
        支持创建商品、修改价格与库存，以及按 SKU 打开前台检查。
      </p>
      <label htmlFor="prompt">自然语言指令</label>
      <textarea
        id="prompt"
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        rows={3}
      />
      <label>
        测试商城{" "}
        <select
          aria-label="测试商城"
          value={shop}
          onChange={(e) => setShop(e.target.value)}
        >
          {Object.entries(shops).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <div className="two">
        <label>
          执行 Provider
          <select
            aria-label="执行 Provider"
            value={provider}
            onChange={(e) => setProvider(e.target.value)}
          >
            <option value="scripted">scripted · 离线验证</option>
            <option value="openai">openai · 真实模型</option>
          </select>
        </label>
        <label>
          测试场景
          <select
            aria-label="测试场景"
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
          >
            {Object.entries(scenarios).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
      </div>
      <button className="primary" disabled={busy} onClick={onGenerate}>
        {busy ? "正在处理…" : "生成测试计划"}
      </button>
      <small className="hint">生成计划不会启动浏览器。确认后才入队。</small>
    </article>
  );
}
