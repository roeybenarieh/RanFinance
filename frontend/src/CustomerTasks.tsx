import { useState } from "react";

import { api, ApiError, messageFor } from "./api";
import TaskRow from "./TaskRow";
import type { Task, TaskTable } from "./types";
import { useLoad } from "./useLoad";

export default function CustomerTasks({ customerId }: { customerId: string }) {
  const table = useLoad(() => api<TaskTable>(`/customers/${customerId}/task-table`), customerId);
  const [saved, setSaved] = useState("");

  function onSaved(task: Task) {
    setSaved(`Saved “${task.name}”.`);
    table.reload();
  }

  if (table.loading && !table.data) return <p role="status">Loading your tasks…</p>;
  if (table.error instanceof ApiError && table.error.status === 404) {
    return (
      <section className="panel" aria-labelledby="tasks-heading">
        <h2 id="tasks-heading">Your tasks</h2>
        <p>Your tasks will appear here once your administrator publishes them.</p>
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
      <h2 id="tasks-heading">Your tasks</h2>
      {tasks.length === 0 ? (
        <p>There are no tasks right now.</p>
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
                  <span className="visually-hidden">Save</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {tasks.map((task) => (
                <TaskRow
                  key={`${task.id}-${task.updatedAt}`}
                  customerId={customerId}
                  task={task}
                  role="CUSTOMER"
                  onSaved={onSaved}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {saved && <p role="status">{saved}</p>}
    </section>
  );
}
