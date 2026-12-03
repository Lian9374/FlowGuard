import React, { useState, useEffect } from "react";
import { api, post } from "./api.js";
import { filterTasks } from "./utils.js";
import { useTaskFeed } from "./hooks/useTaskFeed.js";
import { Icon } from "./components/Primitives.jsx";
import { Sidebar } from "./components/Sidebar.jsx";
import { TaskComposer } from "./components/TaskComposer.jsx";
import { TaskList } from "./components/TaskList.jsx";
import { TaskStatus } from "./components/TaskStatus.jsx";
import { EvidencePanel } from "./components/EvidencePanel.jsx";
import { WorkspaceProperties } from "./components/WorkspaceProperties.jsx";
import { PlanEditor } from "./components/PlanEditor.jsx";
export default function App() {
  const [filter, setFilter] = useState("all"),
    [query, setQuery] = useState("");
  const [tasks, setTasks] = useState([]),
    [id, setId] = useState(
      new URLSearchParams(location.search).get("task") || "",
    ),
    [task, setTask] = useState(null),
    [plan, setPlan] = useState(null),
    [report, setReport] = useState(null),
    [events, setEvents] = useState([]);
  const [prompt, setPrompt] = useState(
    "创建一个售价99元、库存10的商品，把库存改为0，再检查同一商品前台是否已售罄且无法购买。",
  );
  const [shop, setShop] = useState("classic");
  const [provider, setProvider] = useState("scripted"),
    [scenario, setScenario] = useState("healthy"),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [tab, setTab] = useState("timeline"),
    [choice, setChoice] = useState(""),
    [all, setAll] = useState(false);
  async function refresh() {
    setTasks(await api("/tasks"));
    if (id) {
      const t = await api("/tasks/" + id);
      setTask(t);
      setReport(await api("/tasks/" + id + "/report"));
    }
  }
  useEffect(() => {
    setPlan(task?.plan ? structuredClone(task.plan) : null);
    setChoice("");
  }, [task?.id, task?.plan_version]);
  useTaskFeed({ id, setTasks, setTask, setReport, setError, setEvents });
  async function act(fn) {
    setBusy(true);
    setError("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  function edit(which, key, value) {
    setPlan((old) => ({ ...old, [which]: { ...old[which], [key]: value } }));
  }
  const dirty =
    task && plan && JSON.stringify(plan) !== JSON.stringify(task.plan);
  const visibleTasks = filterTasks(tasks, filter, query);
  const active =
    task && !["COMPLETED", "ERROR", "CANCELLED"].includes(task.status);
  function newTask() {
    setId("");
    setTask(null);
    setPlan(null);
    setReport(null);
    history.replaceState(null, "", "/");
  }
  function selectTask(value) {
    setId(value);
    setTab("timeline");
  }
  function generatePlan() {
    return act(async () => {
      const t = await post("/tasks", { prompt, provider, scenario, shop });
      setId(t.id);
      setTask(t);
      setPlan(t.plan);
      setTab("timeline");
    });
  }
  function savePlan() {
    return act(async () => {
      const t = await api("/tasks/" + id + "/plan", {
        method: "PUT",
        body: JSON.stringify({ version: task.plan_version, plan }),
      });
      setTask(t);
      setPlan(t.plan);
    });
  }
  return (
    <div className="shell">
      <Sidebar
        tasks={tasks}
        visibleTasks={visibleTasks}
        filter={filter}
        query={query}
        id={id}
        onFilter={setFilter}
        onQuery={setQuery}
        onNew={newTask}
        onSelect={selectTask}
      />

      <main>
        <div className="topbar">
          <div>
            <Icon name="grid" size={15} />
            <span>工作区</span>
            <span className="separator">/</span>
            <strong>{task ? "任务详情" : "新建验证"}</strong>
          </div>
          <span className="local">
            <span /> 本地演示
          </span>
        </div>
        <header>
          <div>
            <div className="eyebrow">FLOWGUARD / 验证任务</div>
            <h1>{task ? "任务详情" : "新建验证任务"}</h1>
            <p>
              {task ? task.prompt : "从一个测试目标开始，让每一步都有依据。"}
            </p>
          </div>
        </header>
        {error && (
          <div role="alert" className="error">
            {error}
          </div>
        )}
        <div className="workbench">
          <section className="workspace-main">
            {!task ? (
              <>
                <TaskComposer
                  {...{
                    shop,
                    setShop,
                    prompt,
                    setPrompt,
                    provider,
                    setProvider,
                    scenario,
                    setScenario,
                    busy,
                  }}
                  onGenerate={generatePlan}
                />
                <TaskList
                  tasks={tasks}
                  visibleTasks={visibleTasks}
                  onSelect={selectTask}
                />
              </>
            ) : (
              <>
                <TaskStatus
                  {...{ task, busy, active, choice, setChoice }}
                  onCancel={() => act(() => post("/tasks/" + id + "/cancel"))}
                  onResume={() =>
                    act(() => post("/tasks/" + id + "/resume", { sku: choice }))
                  }
                />
                <EvidencePanel
                  {...{ tab, setTab, events, all, setAll, report }}
                />
              </>
            )}
          </section>
          <section className="inspector" aria-label="任务属性">
            {!task ? (
              <>
                <WorkspaceProperties {...{ provider, scenario, shop }} />
              </>
            ) : (
              <>
                <PlanEditor
                  {...{ task, plan, setPlan, busy, dirty, edit }}
                  onSave={savePlan}
                  onConfirm={() =>
                    act(() =>
                      post("/tasks/" + id + "/confirm", {
                        version: task.plan_version,
                      }),
                    )
                  }
                />
              </>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}
