import React from "react";
import { scenarios, shops } from "../constants.js";
import { Icon, StatusDot } from "./Primitives.jsx";
export function WorkspaceProperties({ provider, scenario, shop }) {
  return (
    <>
      <div className="inspector-intro">
        <Icon name="shield" size={24} />
        <h2>验证工作区</h2>
        <p>在左侧描述业务目标，核对生成的计划后开始执行。</p>
      </div>
      <section className="property-section">
        <h3>属性</h3>
        <dl>
          <dt>执行方式</dt>
          <dd>{provider === "scripted" ? "离线规则" : "真实模型"}</dd>
          <dt>测试场景</dt>
          <dd>{scenarios[scenario]}</dd>
          <dt>商城</dt>
          <dd>{shops[shop]}</dd>
          <dt>初始状态</dt>
          <dd>
            <StatusDot status="DRAFT" /> 待生成计划
          </dd>
        </dl>
      </section>
      <section className="property-section">
        <h3>验证流程</h3>
        <ol className="process-list">
          <li>
            <span>1</span>
            <div>
              确认计划<small>核对商品、价格与库存</small>
            </div>
          </li>
          <li>
            <span>2</span>
            <div>
              执行操作<small>异常时先核对，再恢复</small>
            </div>
          </li>
          <li>
            <span>3</span>
            <div>
              检查结果<small>查看业务断言和执行证据</small>
            </div>
          </li>
        </ol>
      </section>
      <section className="property-section">
        <h3>关于判定</h3>
        <p>
          PASS 表示检查通过。FAIL 表示发现业务差异。证据不足时，结果为
          INCONCLUSIVE。
        </p>
      </section>
    </>
  );
}
