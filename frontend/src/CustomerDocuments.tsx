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
  onUploaded,
}: {
  customerId: string;
  request: DocumentRequest;
  replaces?: DocumentFile;
  label: string;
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
      setError("Choose a PDF, XLSX, CSV, or DOCX file.");
      return;
    }
    if (file.size > MAX_BYTES) {
      setError("Files may not be larger than 20 MB.");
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
        onClick={() => input.current?.click()}
      >
        {busy ? "Uploading…" : label}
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
      setNotice("Your documents were submitted. Your administrator has been notified.");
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
      <h2 id="documents-heading">Your documents</h2>
      {requests.loading && !requests.data && <p role="status">Loading your documents…</p>}
      {requests.error ? (
        <p className="error" role="alert">
          {messageFor(requests.error)}
        </p>
      ) : null}
      {requests.data && items.length === 0 && (
        <p>Nothing has been requested yet. You will get an email when something is needed.</p>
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
                <h3>{request.name}</h3>
                <span className="badge">{request.isRequired ? "Required" : "Optional"}</span>
              </div>
              {request.instructions && <p>{request.instructions}</p>}
              <ul className="plain-list">
                {submitted.map((file) => (
                  <li key={file.id}>
                    <a href={`/api/v1/customers/${customerId}/documents/${file.id}/download`}>
                      {file.fileName}
                    </a>{" "}
                    <span className="badge badge-ok">Submitted</span>
                    {!unsubmitted.some((other) => other.replacesDocumentId === file.id) && (
                      <Uploader
                        customerId={customerId}
                        request={request}
                        replaces={file}
                        label={`Replace ${file.fileName}`}
                        onUploaded={refreshAfterChange}
                      />
                    )}
                  </li>
                ))}
                {unsubmitted.map((file) => (
                  <li key={file.id}>
                    {file.fileName} <span className="badge">Not yet submitted</span>{" "}
                    <button
                      type="button"
                      className="link"
                      aria-label={`Remove ${file.fileName}`}
                      onClick={() => void removePending(file)}
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
              {submitted.length === 0 && unsubmitted.length === 0 && (
                <Uploader
                  customerId={customerId}
                  request={request}
                  label={`Upload for ${request.name}`}
                  onUploaded={refreshAfterChange}
                />
              )}
              {submitted.length > 0 && (
                <Uploader
                  customerId={customerId}
                  request={request}
                  label={`Add another file for ${request.name}`}
                  onUploaded={refreshAfterChange}
                />
              )}
            </li>
          );
        })}
      </ul>
      {items.length > 0 && (
        <button
          type="button"
          className="primary"
          disabled={busy || !pending}
          onClick={() => void submit()}
        >
          {busy ? "Submitting…" : "Submit documents"}
        </button>
      )}
      <p className="hint">PDF, XLSX, CSV, or DOCX files up to 20 MB.</p>
      {notice && <p role="status">{notice}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
