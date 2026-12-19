import { useState } from "react";

import { api, messageFor } from "./api";
import { STATUS_LABELS, type Role, type Task, type TaskStatus } from "./types";

interface TaskRowProps {
  customerId: string;
  task: Task;
  role: Role;
  onSaved: (task: Task) => void;
  onDeleted?: (taskId: string) => void;
}

export default function TaskRow({ customerId, task, role, onSaved, onDeleted }: TaskRowProps) {
  const [name, setName] = useState(task.name);
  const [schedule, setSchedule] = useState(task.schedule);
  const [status, setStatus] = useState<TaskStatus>(task.status);
  const [actions, setActions] = useState(task.actionsTaken ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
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

  async function remove() {
    setBusy(true);
    setError("");
    try {
      await api(url, { method: "DELETE" });
      onDeleted?.(task.id);
    } catch (failure) {
      setError(messageFor(failure));
      setBusy(false);
    }
  }

  return (
    <tr>
      <td data-label="Name">
        {isAdmin ? (
          <input
            aria-label={`Name for ${task.name}`}
            value={name}
            maxLength={200}
            onChange={(event) => setName(event.target.value)}
          />
        ) : (
          task.name
        )}
      </td>
      <td data-label="Schedule">
        {isAdmin ? (
          <input
            aria-label={`Schedule for ${task.name}`}
            value={schedule}
            maxLength={1000}
            onChange={(event) => setSchedule(event.target.value)}
          />
        ) : (
          task.schedule || "—"
        )}
      </td>
      <td data-label="Status">
        <select
          aria-label={`Status for ${task.name}`}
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
      <td data-label="Actions taken">
        {status === "DONE" ? (
          <textarea
            aria-label={`Actions taken for ${task.name}`}
            value={actions}
            maxLength={10000}
            rows={2}
            onChange={(event) => setActions(event.target.value)}
          />
        ) : (
          <span className="muted">Available when done</span>
        )}
      </td>
      <td data-label="Save">
        <div className="row-actions">
          <button
            type="button"
            className="primary small"
            disabled={!dirty || busy}
            onClick={() => void save()}
          >
            Save
          </button>
          {isAdmin && (
            <button
              type="button"
              className="danger small"
              disabled={busy}
              onClick={() => void remove()}
              aria-label={`Remove ${task.name}`}
            >
              Remove
            </button>
          )}
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </td>
    </tr>
  );
}
