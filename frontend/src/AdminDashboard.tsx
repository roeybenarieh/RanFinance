import { useState, type FormEvent } from "react";

import AdminDocuments from "./AdminDocuments";
import AdminTasks from "./AdminTasks";
import { api, messageFor } from "./api";
import type { Customer, Page } from "./types";
import { useLoad } from "./useLoad";

function CustomerDetail({ customer, onBack }: { customer: Customer; onBack: () => void }) {
  return (
    <div>
      <button type="button" className="link" onClick={onBack}>
        ← All customers
      </button>
      <h2 className="page-title">{customer.name}</h2>
      <p className="muted">
        {customer.email} · {customer.accountStatus === "INVITED" ? "Invitation pending" : "Active"}
      </p>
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
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api("/customers", { method: "POST", json: { name, email } });
      setNotice(`Invitation queued for ${email}.`);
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
    setNotice("");
    try {
      await api(`/customers/${customer.id}/invitations`, { method: "POST" });
      setNotice(`A new invitation was queued for ${customer.email}.`);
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
      <section className="panel" aria-labelledby="customers-heading">
        <h2 id="customers-heading">Customers</h2>
        {customers.loading && !customers.data && <p role="status">Loading customers…</p>}
        {customers.error ? (
          <p className="error" role="alert">
            {messageFor(customers.error)}
          </p>
        ) : null}
        {customers.data && rows.length === 0 && (
          <p>No customers yet. Add your first customer below.</p>
        )}
        {rows.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  <th scope="col">Email</th>
                  <th scope="col">Account</th>
                  <th scope="col">
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((customer) => (
                  <tr key={customer.id}>
                    <td data-label="Name">{customer.name}</td>
                    <td data-label="Email">{customer.email}</td>
                    <td data-label="Account">
                      {customer.accountStatus === "INVITED" ? "Invitation pending" : "Active"}
                    </td>
                    <td data-label="Actions">
                      <div className="row-actions">
                        <button
                          type="button"
                          className="primary small"
                          onClick={() => setSelected(customer)}
                          aria-label={`Manage ${customer.name}`}
                        >
                          Manage
                        </button>
                        {customer.accountStatus === "INVITED" && (
                          <button
                            type="button"
                            className="secondary small"
                            onClick={() => void reinvite(customer)}
                            aria-label={`Resend invitation to ${customer.name}`}
                          >
                            Resend invitation
                          </button>
                        )}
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
              Previous
            </button>
            <span>
              Page {page} of {lastPage}
            </span>
            <button
              type="button"
              className="secondary small"
              disabled={page >= lastPage}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </div>
        )}
      </section>

      <section className="panel" aria-labelledby="new-customer-heading">
        <h2 id="new-customer-heading">Add a customer</h2>
        <p>The customer receives an email invitation to create a password.</p>
        <form onSubmit={(event) => void create(event)}>
          <label htmlFor="customer-name">Name</label>
          <input
            id="customer-name"
            required
            maxLength={200}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          <label htmlFor="customer-email">Email</label>
          <input
            id="customer-email"
            type="email"
            required
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Adding…" : "Add customer"}
          </button>
        </form>
        {notice && <p role="status">{notice}</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </section>
    </div>
  );
}
