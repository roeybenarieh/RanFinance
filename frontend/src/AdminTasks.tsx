import { useRef, useState, type FormEvent } from "react";

import { api, ApiError, messageFor } from "./api";
import NotifyPrompt from "./NotifyPrompt";
import TaskRow from "./TaskRow";
import { STATUS_LABELS, type TaskStatus, type TaskTable } from "./types";
import { useLoad } from "./useLoad";

interface AdminTasksProps {
  customerId: string;
  customerName: string;
}

export default function AdminTasks({ customerId, customerName }: AdminTasksProps) {
  const base = `/customers/${customerId}/task-table`;
  const table = useLoad(() => api<TaskTable>(base), customerId);
  const [name, setName] = useState("");
  const [schedule, setSchedule] = useState("");
  const [status, setStatus] = useState<TaskStatus>("NOT_STARTED");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [askNotify, setAskNotify] = useState(false);
  const publishKey = useRef(crypto.randomUUID());

  const missing = table.error instanceof ApiError && table.error.status === 404;
  const published = table.data?.status === "PUBLISHED";

  async function run(action: () => Promise<void>, notifyAfter = false) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      table.reload();
      if (notifyAfter && published) setAskNotify(true);
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  async function addTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run(async () => {
      await api(`${base}/tasks`, { method: "POST", json: { name, schedule, status } });
      setName("");
      setSchedule("");
      setStatus("NOT_STARTED");
    }, true);
  }

  async function publish() {
    await run(async () => {
      await api(`${base}/publications`, { method: "POST", idempotencyKey: publishKey.current });
      publishKey.current = crypto.randomUUID();
      setNotice(`Published. ${customerName} will receive an email.`);
    });
  }

  if (table.loading && !table.data && !table.error) return <p role="status">Loading tasks…</p>;

  if (missing) {
    return (
      <section className="panel" aria-labelledby="tasks-heading">
        <h2 id="tasks-heading">Task table</h2>
        <p>{customerName} does not have a task table yet.</p>
        <button
          type="button"
          className="primary"
          disabled={busy}
          onClick={() => void run(async () => void (await api(base, { method: "POST" })))}
        >
          Create task table
        </button>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </section>
    );
  }
  if (table.error) {
    return (
      <p className="error" role="alert">
        {messageFor(table.error)}
      </p>
    );
  }

  const tasks = table.data?.tasks ?? [];
  return (
    <section className="panel" aria-labelledby="tasks-heading">
      <div className="heading-row">
        <h2 id="tasks-heading">Task table</h2>
        <span className={`badge ${published ? "badge-ok" : ""}`}>
          {published ? "Published" : "Draft — not visible to the customer"}
        </span>
      </div>
      {tasks.length === 0 ? (
        <p>Add the first task below.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Schedule</th>
                <th scope="col">Status</th>
                <th scope="col">Actions taken</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {tasks.map((task) => (
                <TaskRow
                  key={`${task.id}-${task.updatedAt}`}
                  customerId={customerId}
                  task={task}
                  role="ADMIN"
                  onSaved={() => {
                    table.reload();
                    if (published) setAskNotify(true);
                  }}
                  onDeleted={() => {
                    table.reload();
                    if (published) setAskNotify(true);
                  }}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}

      <form className="inline-form" onSubmit={(event) => void addTask(event)}>
        <h3>Add a task</h3>
        <label htmlFor="task-name">Name</label>
        <input
          id="task-name"
          required
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <label htmlFor="task-schedule">Schedule</label>
        <input
          id="task-schedule"
          maxLength={1000}
          value={schedule}
          onChange={(event) => setSchedule(event.target.value)}
        />
        <label htmlFor="task-status">Status</label>
        <select
          id="task-status"
          value={status}
          onChange={(event) => setStatus(event.target.value as TaskStatus)}
        >
          {Object.entries(STATUS_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <button type="submit" className="secondary" disabled={busy}>
          Add task
        </button>
      </form>

      {!published && (
        <button
          type="button"
          className="primary"
          disabled={busy || tasks.length === 0}
          onClick={() => void publish()}
        >
          Publish to {customerName}
        </button>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {askNotify && (
        <NotifyPrompt
          customerName={customerName}
          path={`${base}/notifications`}
          subject="Your changes to the task table are saved."
          onClose={(sent) => {
            setAskNotify(false);
            if (sent) setNotice("Email queued.");
          }}
        />
      )}
    </section>
  );
}
