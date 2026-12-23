import { useEffect, useRef, useState, type FormEvent } from "react";

import AdminDocuments from "./AdminDocuments";
import AdminTasks from "./AdminTasks";
import DeletePrompt from "./DeletePrompt";
import { api, messageFor } from "./api";
import type { Customer, Page } from "./types";
import { useLoad } from "./useLoad";

function accountLabel(customer: Customer) {
  if (customer.accountStatus === "INVITED") return "ההזמנה ממתינה";
  if (customer.accountStatus === "DISABLED") return "החשבון מושבת";
  return "החשבון פעיל";
}

function CustomerDetail({ customer, onBack }: { customer: Customer; onBack: () => void }) {
  return (
    <div>
      <button type="button" className="link" onClick={onBack}>
        → לכל הלקוחות
      </button>
      <div className="page-intro customer-intro">
        <p className="page-eyebrow">תיק לקוח</p>
        <h2 className="page-title"><bdi>{customer.name}</bdi></h2>
        <p>
          <bdi dir="ltr">{customer.email}</bdi> · {accountLabel(customer)}
        </p>
      </div>
      <AdminDocuments customerId={customer.id} customerName={customer.name} />
      <AdminTasks customerId={customer.id} customerName={customer.name} />
    </div>
  );
}

export default function AdminDashboard() {
  const [page, setPage] = useState(1);
  const customers = useLoad(
    () => api<Page<Customer>>(`/customers?page=${page}&pageSize=20`),
    String(page),
  );
  const [selected, setSelected] = useState<Customer | null>(null);
  const [deleting, setDeleting] = useState<Customer | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{ message: string; email: string } | null>(null);

  useEffect(() => {
    const pagination = customers.data?.pagination;
    if (!customers.loading && pagination?.page === page) {
      const last = Math.max(1, Math.ceil(pagination.totalItems / pagination.pageSize));
      if (page > last) setPage(last);
    }
  }, [customers.data, customers.loading, page]);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      await api("/customers", { method: "POST", json: { name, email } });
      setNotice({ message: "ההזמנה נוספה לתור השליחה עבור", email });
      setName("");
      setEmail("");
      customers.reload();
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  async function reinvite(customer: Customer) {
    setError("");
    setNotice(null);
    try {
      await api(`/customers/${customer.id}/invitations`, { method: "POST" });
      setNotice({ message: "הזמנה חדשה נוספה לתור השליחה עבור", email: customer.email });
    } catch (failure) {
      setError(messageFor(failure));
    }
  }

  if (selected) return <CustomerDetail customer={selected} onBack={() => setSelected(null)} />;

  const rows = customers.data?.data ?? [];
  const total = customers.data?.pagination.totalItems ?? 0;
  const lastPage = Math.max(1, Math.ceil(total / 20));

  return (
    <div>
      <div className="page-intro">
        <p className="page-eyebrow">מרחב הניהול</p>
        <h2 className="page-title">הלקוחות שלך</h2>
        <p>כל הלקוחות, המסמכים והמשימות במקום אחד.</p>
      </div>
      {notice && (
        <p className="notice" role="status">
          {notice.message} <bdi dir="ltr">{notice.email}</bdi>.
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="admin-dashboard-grid">
        <section className="panel" aria-labelledby="customers-heading">
          <div className="section-heading">
            <div>
              <h3 ref={heading} id="customers-heading" tabIndex={-1}>רשימת לקוחות</h3>
              <p>בחירת לקוח תפתח את התיק האישי שלו.</p>
            </div>
          </div>
          {customers.loading && !customers.data && <p role="status">טוענים לקוחות…</p>}
          {customers.error ? (
            <p className="error" role="alert">
              {messageFor(customers.error)}
            </p>
          ) : null}
          {customers.data && rows.length === 0 && (
            <p className="empty-state">עדיין אין לקוחות. אפשר להוסיף את הלקוח הראשון כאן.</p>
          )}
          {rows.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">שם</th>
                    <th scope="col">אימייל</th>
                    <th scope="col">סטטוס החשבון</th>
                    <th scope="col">
                      <span className="visually-hidden">פעולות</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((customer) => (
                    <tr key={customer.id}>
                      <td data-label="שם"><bdi>{customer.name}</bdi></td>
                      <td data-label="אימייל"><bdi dir="ltr">{customer.email}</bdi></td>
                      <td data-label="סטטוס החשבון">
                        <span className={`badge ${customer.accountStatus === "ACTIVE" ? "badge-ok" : ""}`}>
                          {accountLabel(customer)}
                        </span>
                      </td>
                      <td data-label="פעולות">
                        <div className="row-actions">
                          <button
                            type="button"
                            className="primary small"
                            onClick={() => setSelected(customer)}
                            aria-label={`ניהול ${customer.name}`}
                          >
                            ניהול
                          </button>
                          {customer.accountStatus === "INVITED" && (
                            <button
                              type="button"
                              className="secondary small"
                              onClick={() => void reinvite(customer)}
                              aria-label={`שליחת הזמנה נוספת אל ${customer.name}`}
                            >
                              שליחת הזמנה נוספת
                            </button>
                          )}
                          <button
                            type="button"
                            className="danger small"
                            onClick={() => setDeleting(customer)}
                            aria-label={`מחיקת ${customer.name}, ${customer.email}`}
                          >
                            מחיקה
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {lastPage > 1 && (
            <div className="actions">
              <button
                type="button"
                className="secondary small"
                disabled={page <= 1}
                onClick={() => setPage(page - 1)}
              >
                הקודם
              </button>
              <span>
                עמוד {page} מתוך {lastPage}
              </span>
              <button
                type="button"
                className="secondary small"
                disabled={page >= lastPage}
                onClick={() => setPage(page + 1)}
              >
                הבא
              </button>
            </div>
          )}
        </section>

        <section className="panel" aria-labelledby="new-customer-heading">
          <h3 id="new-customer-heading">הוספת לקוח</h3>
          <p>נשלח הזמנה באימייל ליצירת סיסמה וכניסה למרחב האישי.</p>
          <form onSubmit={(event) => void create(event)}>
            <label htmlFor="customer-name">שם הלקוח או הלקוחה</label>
            <input
              id="customer-name"
              dir="auto"
              required
              maxLength={200}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <label htmlFor="customer-email">כתובת אימייל</label>
            <input
              id="customer-email"
              type="email"
              dir="ltr"
              required
              maxLength={254}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "מוסיפים…" : "הוספת לקוח"}
            </button>
          </form>
        </section>
      </div>
      {deleting && (
        <DeletePrompt
          title="מחיקת לקוח"
          message={`למחוק לצמיתות את \u2068${deleting.name}\u2069 (\u2068${deleting.email}\u2069) ואת הנתונים הפעילים המשויכים, כולל מסמכים ומשימות? לא ניתן לבטל פעולה זו.`}
          confirmLabel="מחיקת לקוח"
          path={`/customers/${deleting.id}`}
          fallbackFocus={() => heading.current}
          onCancel={() => setDeleting(null)}
          onDeleted={() => {
            setNotice({ message: "הלקוח או הלקוחה נמחקו:", email: deleting.email });
            setDeleting(null);
            customers.reload();
          }}
        />
      )}
    </div>
  );
}
