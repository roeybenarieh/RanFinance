import { useState, type FormEvent } from "react";

import { api, messageFor } from "./api";
import NotifyPrompt from "./NotifyPrompt";
import type { DocumentRequest, Page } from "./types";
import { useLoad } from "./useLoad";

interface AdminDocumentsProps {
  customerId: string;
  customerName: string;
}

function RequestEditor({
  customerId,
  request,
  onDone,
}: {
  customerId: string;
  request: DocumentRequest;
  onDone: () => void;
}) {
  const [name, setName] = useState(request.name);
  const [instructions, setInstructions] = useState(request.instructions ?? "");
  const [required, setRequired] = useState(request.isRequired);
  const [error, setError] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await api(`/customers/${customerId}/document-requests/${request.id}`, {
        method: "PATCH",
        json: { name, instructions, isRequired: required },
      });
      onDone();
    } catch (failure) {
      setError(messageFor(failure));
    }
  }

  return (
    <form className="inline-form" onSubmit={(event) => void save(event)}>
      <label htmlFor={`edit-name-${request.id}`}>Name</label>
      <input
        id={`edit-name-${request.id}`}
        required
        maxLength={200}
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <label htmlFor={`edit-instructions-${request.id}`}>Instructions</label>
      <textarea
        id={`edit-instructions-${request.id}`}
        maxLength={10000}
        value={instructions}
        onChange={(event) => setInstructions(event.target.value)}
      />
      <label className="check">
        <input
          type="checkbox"
          checked={required}
          onChange={(event) => setRequired(event.target.checked)}
        />
        Required
      </label>
      <div className="actions">
        <button type="submit" className="primary small">
          Save request
        </button>
        <button type="button" className="secondary small" onClick={onDone}>
          Cancel
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

export default function AdminDocuments({ customerId, customerName }: AdminDocumentsProps) {
  const requests = useLoad(
    () =>
      api<Page<DocumentRequest>>(
        `/customers/${customerId}/document-requests?page=1&pageSize=100`,
      ),
    customerId,
  );
  const [name, setName] = useState("");
  const [instructions, setInstructions] = useState("");
  const [required, setRequired] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [askNotify, setAskNotify] = useState(false);

  async function addRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(`/customers/${customerId}/document-requests`, {
        method: "POST",
        json: { name, instructions: instructions || null, isRequired: required },
      });
      setName("");
      setInstructions("");
      requests.reload();
      setAskNotify(true);
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  const items = requests.data?.data ?? [];

  return (
    <section className="panel" aria-labelledby="documents-heading">
      <h2 id="documents-heading">Requested documents</h2>
      {requests.loading && !requests.data && <p role="status">Loading documents…</p>}
      {requests.error ? (
        <p className="error" role="alert">
          {messageFor(requests.error)}
        </p>
      ) : null}
      {requests.data && items.length === 0 && <p>No documents have been requested yet.</p>}
      <ul className="plain-list">
        {items.map((request) => (
          <li key={request.id} className="item">
            <div className="heading-row">
              <h3>{request.name}</h3>
              <span className="badge">{request.isRequired ? "Required" : "Optional"}</span>
            </div>
            {request.instructions && <p>{request.instructions}</p>}
            {request.documents.length === 0 ? (
              <p className="muted">Nothing submitted yet.</p>
            ) : (
              <ul className="plain-list">
                {request.documents.map((file) => (
                  <li key={file.id}>
                    <a href={`/api/v1/customers/${customerId}/documents/${file.id}/download`}>
                      {file.fileName}
                    </a>{" "}
                    <span className="muted">
                      ({Math.max(1, Math.round(file.sizeBytes / 1000))} KB, uploaded{" "}
                      {new Date(file.uploadedAt).toLocaleDateString()})
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {editing === request.id ? (
              <RequestEditor
                customerId={customerId}
                request={request}
                onDone={() => {
                  setEditing(null);
                  requests.reload();
                }}
              />
            ) : (
              <button
                type="button"
                className="secondary small"
                onClick={() => setEditing(request.id)}
                aria-label={`Edit ${request.name}`}
              >
                Edit
              </button>
            )}
          </li>
        ))}
      </ul>

      <form className="inline-form" onSubmit={(event) => void addRequest(event)}>
        <h3>Request a document</h3>
        <label htmlFor="request-name">Document name</label>
        <input
          id="request-name"
          required
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <label htmlFor="request-instructions">Instructions (optional)</label>
        <textarea
          id="request-instructions"
          maxLength={10000}
          value={instructions}
          onChange={(event) => setInstructions(event.target.value)}
        />
        <label className="check">
          <input
            type="checkbox"
            checked={required}
            onChange={(event) => setRequired(event.target.checked)}
          />
          Required
        </label>
        <button type="submit" className="secondary" disabled={busy}>
          Add request
        </button>
      </form>
      {notice && <p role="status">{notice}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {askNotify && (
        <NotifyPrompt
          customerName={customerName}
          path={`/customers/${customerId}/document-requests/notifications`}
          subject="The document request was added."
          onClose={(sent) => {
            setAskNotify(false);
            if (sent) setNotice("Email queued.");
          }}
        />
      )}
    </section>
  );
}
