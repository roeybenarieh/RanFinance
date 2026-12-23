import { useState } from "react";

import { api, messageFor } from "./api";
import DeletePrompt from "./DeletePrompt";
import { STATUS_LABELS, type Role, type Task, type TaskStatus } from "./types";

interface TaskRowProps {
  customerId: string;
  task: Task;
  role: Role;
  onSaved: (task: Task) => void;
  onDeleted?: (taskId: string) => void;
  fallbackFocus?: () => HTMLElement | null;
}

export default function TaskRow({ customerId, task, role, onSaved, onDeleted, fallbackFocus }: TaskRowProps) {
  const [name, setName] = useState(task.name);
  const [schedule, setSchedule] = useState(task.schedule);
  const [status, setStatus] = useState<TaskStatus>(task.status);
  const [actions, setActions] = useState(task.actionsTaken ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState(false);
  const isAdmin = role === "ADMIN";
  const url = `/customers/${customerId}/task-table/tasks/${task.id}`;

  const changes: Record<string, string> = {};
  if (isAdmin && name !== task.name) changes.name = name;
  if (isAdmin && schedule !== task.schedule) changes.schedule = schedule;
  if (status !== task.status) changes.status = status;
  if (status === "DONE" && actions !== (task.actionsTaken ?? "")) changes.actionsTaken = actions;
  const dirty = Object.keys(changes).length > 0;

  async function save() {
    setBusy(true);
    setError("");
    try {
      const saved = await api<Task>(url, { method: "PATCH", json: changes });
      setActions(saved.actionsTaken ?? "");
      onSaved(saved);
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <tr>
      <td data-label="שם המשימה">
        {isAdmin ? (
          <input
            aria-label={`שם המשימה: ${task.name}`}
            dir="auto"
            value={name}
            maxLength={200}
            onChange={(event) => setName(event.target.value)}
          />
        ) : (
          <bdi>{task.name}</bdi>
        )}
      </td>
      <td data-label="תזמון">
        {isAdmin ? (
          <input
            aria-label={`תזמון המשימה: ${task.name}`}
            dir="auto"
            value={schedule}
            maxLength={1000}
            onChange={(event) => setSchedule(event.target.value)}
          />
        ) : (
          <bdi>{task.schedule || "—"}</bdi>
        )}
      </td>
      <td data-label="סטטוס">
        <select
          aria-label={`סטטוס המשימה: ${task.name}`}
          value={status}
          onChange={(event) => setStatus(event.target.value as TaskStatus)}
        >
          {Object.entries(STATUS_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </td>
      <td data-label="פעולות שבוצעו">
        {status === "DONE" ? (
          <textarea
            aria-label={`פעולות שבוצעו במשימה: ${task.name}`}
            dir="auto"
            value={actions}
            maxLength={10000}
            rows={2}
            onChange={(event) => setActions(event.target.value)}
          />
        ) : (
          <span className="muted">אפשר להוסיף לאחר השלמת המשימה</span>
        )}
      </td>
      <td data-label="פעולות">
        <div className="row-actions">
          <button
            type="button"
            className="primary small"
            disabled={!dirty || busy}
            onClick={() => void save()}
          >
            שמירה
          </button>
          {isAdmin && (
            <button
              type="button"
              className="danger small"
              disabled={busy}
              onClick={() => setDeleting(true)}
              aria-label={`הסרת ${task.name}`}
            >
              הסרה
            </button>
          )}
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {deleting && (
          <DeletePrompt
            title="מחיקת משימה"
            message={`למחוק את המשימה \u2068${task.name}\u2069? לא ניתן לבטל פעולה זו.`}
            confirmLabel="מחיקת משימה"
            path={url}
            fallbackFocus={() => fallbackFocus?.() ?? null}
            onCancel={() => setDeleting(false)}
            onDeleted={() => {
              setDeleting(false);
              onDeleted?.(task.id);
            }}
          />
        )}
      </td>
    </tr>
  );
}
