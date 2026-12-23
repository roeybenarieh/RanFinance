import { useRef, useState, type ChangeEvent } from "react";

import { api, messageFor } from "./api";
import type { DocumentFile, DocumentRequest, Page } from "./types";
import { useLoad } from "./useLoad";

const MAX_BYTES = 20_000_000;
const ALLOWED = [".pdf", ".xlsx", ".csv", ".docx"];

function Uploader({
  customerId,
  request,
  replaces,
  label,
  buttonLabel,
  onUploaded,
}: {
  customerId: string;
  request: DocumentRequest;
  replaces?: DocumentFile;
  label: string;
  buttonLabel: string;
  onUploaded: () => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  async function choose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const extension = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!ALLOWED.includes(extension)) {
      setError("יש לבחור קובץ מסוג PDF, XLSX, CSV או DOCX.");
      return;
    }
    if (file.size > MAX_BYTES) {
      setError("גודל הקובץ לא יכול לעלות על 20 מגה־בייט.");
      return;
    }
    const form = new FormData();
    form.append("file", file);
    if (replaces) form.append("replacesDocumentId", replaces.id);
    setBusy(true);
    setError("");
    try {
      await api(`/customers/${customerId}/document-requests/${request.id}/documents`, {
        method: "POST",
        form,
      });
      onUploaded();
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <input
        ref={input}
        type="file"
        hidden
        accept={ALLOWED.join(",")}
        aria-label={label}
        onChange={(event) => void choose(event)}
      />
      <button
        type="button"
        className="secondary small"
        disabled={busy}
        aria-label={label}
        onClick={() => input.current?.click()}
      >
        {busy ? "מעלים קובץ…" : buttonLabel}
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export default function CustomerDocuments({ customerId }: { customerId: string }) {
  const requests = useLoad(
    () =>
      api<Page<DocumentRequest>>(
        `/customers/${customerId}/document-requests?page=1&pageSize=100`,
      ),
    customerId,
  );
  const submitKey = useRef(crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const items = requests.data?.data ?? [];
  const refreshAfterChange = () => {
    setNotice("");
    requests.reload();
  };
  const pending = items.some((request) =>
    request.documents.some((file) => file.submissionState === "UNSUBMITTED"),
  );

  async function submit() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(`/customers/${customerId}/document-submissions`, {
        method: "POST",
        idempotencyKey: submitKey.current,
      });
      submitKey.current = crypto.randomUUID();
      setNotice("המסמכים הוגשו בהצלחה.");
      requests.reload();
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  async function removePending(file: DocumentFile) {
    setError("");
    try {
      await api(`/customers/${customerId}/documents/${file.id}`, { method: "DELETE" });
      refreshAfterChange();
    } catch (failure) {
      setError(messageFor(failure));
    }
  }

  return (
    <section className="panel" aria-labelledby="documents-heading">
      <div className="section-heading">
        <div>
          <h2 id="documents-heading">המסמכים שלך</h2>
          <p>כל מה שהתבקש ממך להעלות, במקום אחד.</p>
        </div>
      </div>
      {requests.loading && !requests.data && <p role="status">טוענים את המסמכים…</p>}
      {requests.error ? (
        <p className="error" role="alert">
          {messageFor(requests.error)}
        </p>
      ) : null}
      {requests.data && items.length === 0 && (
        <p className="empty-state">עדיין לא התבקשו מסמכים. הבקשות יופיעו כאן כשיהיו זמינות.</p>
      )}
      <ul className="plain-list">
        {items.map((request) => {
          const submitted = request.documents.filter((file) => file.submissionState === "SUBMITTED");
          const unsubmitted = request.documents.filter(
            (file) => file.submissionState === "UNSUBMITTED",
          );
          return (
            <li key={request.id} className="item">
              <div className="heading-row">
                <h3><bdi>{request.name}</bdi></h3>
                <span className="badge">{request.isRequired ? "חובה" : "רשות"}</span>
              </div>
              {request.instructions && <p dir="auto">{request.instructions}</p>}
              <ul className="plain-list document-files">
                {submitted.map((file) => (
                  <li key={file.id} className="document-file">
                    <a href={`/api/v1/customers/${customerId}/documents/${file.id}/download`}>
                      <bdi>{file.fileName}</bdi>
                    </a>{" "}
                    <span className="badge badge-ok">הוגש</span>
                    {!unsubmitted.some((other) => other.replacesDocumentId === file.id) && (
                      <Uploader
                        customerId={customerId}
                        request={request}
                        replaces={file}
                        label={`החלפת ${file.fileName}`}
                        buttonLabel="החלפת קובץ"
                        onUploaded={refreshAfterChange}
                      />
                    )}
                  </li>
                ))}
                {unsubmitted.map((file) => (
                  <li key={file.id} className="document-file">
                    <bdi>{file.fileName}</bdi> <span className="badge">ממתין להגשה</span>{" "}
                    <button
                      type="button"
                      className="link"
                      aria-label={`הסרת ${file.fileName}`}
                      onClick={() => void removePending(file)}
                    >
                      הסרה
                    </button>
                  </li>
                ))}
              </ul>
              {submitted.length === 0 && unsubmitted.length === 0 && (
                <Uploader
                  customerId={customerId}
                  request={request}
                  label={`העלאת קובץ עבור ${request.name}`}
                  buttonLabel="העלאת קובץ"
                  onUploaded={refreshAfterChange}
                />
              )}
              {submitted.length > 0 && (
                <Uploader
                  customerId={customerId}
                  request={request}
                  label={`הוספת קובץ נוסף עבור ${request.name}`}
                  buttonLabel="הוספת קובץ"
                  onUploaded={refreshAfterChange}
                />
              )}
            </li>
          );
        })}
      </ul>
      {items.length > 0 && (
        <div className={`submission-bar${pending ? " submission-pending" : ""}`}>
          <div>
            <strong>סיום ושליחה</strong>
            <p>העלאת קובץ אינה שולחת אותו. לאחר ההעלאה יש להגיש את המסמכים.</p>
          </div>
          <button
            type="button"
            className="primary"
            disabled={busy || !pending}
            onClick={() => void submit()}
          >
            {busy ? "מגישים…" : "הגשת המסמכים"}
          </button>
        </div>
      )}
      <p className="hint">אפשר להעלות קובצי <bdi dir="ltr">PDF, XLSX, CSV, DOCX</bdi> עד 20 מגה־בייט.</p>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
