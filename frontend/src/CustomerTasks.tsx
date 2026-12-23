import { useState } from "react";

import { api, ApiError, messageFor } from "./api";
import TaskRow from "./TaskRow";
import type { Task, TaskTable } from "./types";
import { useLoad } from "./useLoad";

export default function CustomerTasks({ customerId }: { customerId: string }) {
  const table = useLoad(() => api<TaskTable>(`/customers/${customerId}/task-table`), customerId);
  const [saved, setSaved] = useState("");

  function onSaved(task: Task) {
    setSaved(task.name);
    table.reload();
  }

  if (table.loading && !table.data) return <p role="status">טוענים את המשימות…</p>;
  if (table.error instanceof ApiError && table.error.status === 404) {
    return (
      <section className="panel" aria-labelledby="tasks-heading">
        <h2 id="tasks-heading">המשימות שלך</h2>
        <p className="empty-state">המשימות יופיעו כאן לאחר שיפורסמו עבורך.</p>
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
      <div className="section-heading">
        <div>
          <h2 id="tasks-heading">המשימות שלך</h2>
          <p>אפשר לעדכן את ההתקדמות ולשמור כל שינוי.</p>
        </div>
      </div>
      {tasks.length === 0 ? (
        <p className="empty-state">אין משימות כרגע.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">שם המשימה</th>
                <th scope="col">תזמון</th>
                <th scope="col">סטטוס</th>
                <th scope="col">פעולות שבוצעו</th>
                <th scope="col">
                  <span className="visually-hidden">שמירה</span>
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
      {saved && <p className="notice" role="status">המשימה <bdi>{saved}</bdi> נשמרה.</p>}
    </section>
  );
}
