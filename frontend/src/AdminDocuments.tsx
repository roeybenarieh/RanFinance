import { useRef, useState, type FormEvent } from "react";

import { api, messageFor } from "./api";
import DeletePrompt from "./DeletePrompt";
import NotifyPrompt from "./NotifyPrompt";
import type { DocumentFile, DocumentRequest, Page } from "./types";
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
      <label htmlFor={`edit-name-${request.id}`}>שם המסמך</label>
      <input
        id={`edit-name-${request.id}`}
        dir="auto"
        required
        maxLength={200}
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <label htmlFor={`edit-instructions-${request.id}`}>הנחיות</label>
      <textarea
        id={`edit-instructions-${request.id}`}
        dir="auto"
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
        מסמך חובה
      </label>
      <div className="actions">
        <button type="submit" className="primary small">
          שמירת הבקשה
        </button>
        <button type="button" className="secondary small" onClick={onDone}>
          ביטול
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
  const [deleting, setDeleting] = useState<DocumentFile | null>(null);
  const [askNotify, setAskNotify] = useState(false);
  const addButton = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);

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
      <div className="section-heading">
        <div>
          <h2 ref={heading} id="documents-heading" tabIndex={-1}>מסמכים שהתבקשו</h2>
          <p>בקשות, הנחיות וקבצים שהוגשו.</p>
        </div>
      </div>
      {requests.loading && !requests.data && <p role="status">טוענים מסמכים…</p>}
      {requests.error ? (
        <p className="error" role="alert">
          {messageFor(requests.error)}
        </p>
      ) : null}
      {requests.data && items.length === 0 && <p className="empty-state">עדיין לא התבקשו מסמכים.</p>}
      <ul className="plain-list">
        {items.map((request) => (
          <li key={request.id} className="item">
            <div className="heading-row">
              <h3><bdi>{request.name}</bdi></h3>
              <span className="badge">{request.isRequired ? "חובה" : "רשות"}</span>
            </div>
            {request.instructions && <p dir="auto">{request.instructions}</p>}
            {request.documents.length === 0 ? (
              <p className="muted">עדיין לא הוגשו קבצים.</p>
            ) : (
              <ul className="plain-list document-files">
                {request.documents.map((file) => (
                  <li key={file.id} className="document-file">
                    <a href={`/api/v1/customers/${customerId}/documents/${file.id}/download`}>
                      <bdi>{file.fileName}</bdi>
                    </a>{" "}
                    <span className="muted">
                      <bdi dir="ltr">{Math.max(1, Math.round(file.sizeBytes / 1000))} KB</bdi>
                      {" · "}הועלה בתאריך{" "}
                      <bdi dir="ltr">{new Date(file.uploadedAt).toLocaleDateString("he-IL")}</bdi>
                    </span>
                    {file.submissionState === "SUBMITTED" && (
                      <button
                        type="button"
                        className="danger small"
                        aria-label={`מחיקת ${file.fileName}`}
                        onClick={() => setDeleting(file)}
                      >
                        מחיקה
                      </button>
                    )}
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
                aria-label={`עריכת ${request.name}`}
              >
                עריכה
              </button>
            )}
          </li>
        ))}
      </ul>

      <form className="inline-form" onSubmit={(event) => void addRequest(event)}>
        <h3>בקשת מסמך</h3>
        <div className="form-grid form-grid-documents">
          <div>
            <label htmlFor="request-name">שם המסמך</label>
            <input
              id="request-name"
              dir="auto"
              required
              maxLength={200}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <label className="check">
              <input
                type="checkbox"
                checked={required}
                onChange={(event) => setRequired(event.target.checked)}
              />
              מסמך חובה
            </label>
          </div>
          <div>
            <label htmlFor="request-instructions">הנחיות (לא חובה)</label>
            <textarea
              id="request-instructions"
              dir="auto"
              maxLength={10000}
              value={instructions}
              onChange={(event) => setInstructions(event.target.value)}
            />
          </div>
        </div>
        <button ref={addButton} type="submit" className="secondary" disabled={busy}>
          הוספת בקשה
        </button>
      </form>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {askNotify && (
        <NotifyPrompt
          customerName={customerName}
          path={`/customers/${customerId}/document-requests/notifications`}
          subject="הבקשה למסמך נוספה."
          onReturnFocus={() => addButton.current?.focus()}
          onClose={(sent) => {
            setAskNotify(false);
            if (sent) setNotice("ההודעה נוספה לתור השליחה.");
          }}
        />
      )}
      {deleting && (
        <DeletePrompt
          title="מחיקת קובץ"
          message={`למחוק את \u2068${deleting.fileName}\u2069? קובץ חלופי שממתין להגשה, אם קיים, יישאר כקובץ נפרד. לא ניתן לבטל פעולה זו.`}
          confirmLabel="מחיקת קובץ"
          path={`/customers/${customerId}/documents/${deleting.id}`}
          fallbackFocus={() => heading.current}
          onCancel={() => setDeleting(null)}
          onDeleted={() => {
            setNotice("הקובץ נמחק.");
            setDeleting(null);
            requests.reload();
          }}
        />
      )}
    </section>
  );
}
