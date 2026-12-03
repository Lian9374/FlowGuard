import { useEffect } from "react";
import { api } from "../api.js";
export function useTaskFeed({
  id,
  setTasks,
  setTask,
  setReport,
  setError,
  setEvents,
}) {
  useEffect(() => {
    let live = true;
    const poll = async () => {
      try {
        const list = await api("/tasks");
        if (live) setTasks(list);
        if (id) {
          const t = await api("/tasks/" + id),
            r = await api("/tasks/" + id + "/report");
          if (live) {
            setTask(t);
            setReport(r);
          }
        }
      } catch (e) {
        if (live) setError(e.message);
      }
    };
    poll();
    const timer = setInterval(poll, 1000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [id]);
  useEffect(() => {
    setEvents([]);
    if (!id) return;
    history.replaceState(null, "", "?task=" + id);
    const stream = new EventSource("/api/tasks/" + id + "/events");
    stream.onmessage = (e) => {
      const v = JSON.parse(e.data);
      setEvents((old) => (old.some((x) => x.id === v.id) ? old : [...old, v]));
    };
    return () => stream.close();
  }, [id]);
}
