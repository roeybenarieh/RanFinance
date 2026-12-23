import { useEffect, useRef, type KeyboardEvent } from "react";

interface ConfirmDialogProps {
  title: string;
  message: string;
  confirmLabel: string;
  cancelLabel: string;
  busy: boolean;
  error: string;
  onConfirm: () => void;
  onCancel: () => void;
  onReturnFocus?: () => void;
}

export default function ConfirmDialog(props: ConfirmDialogProps) {
  const dialog = useRef<HTMLDivElement>(null);
  const confirm = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const previous = document.activeElement;
    confirm.current?.focus();
    return () => {
      if (previous instanceof HTMLElement && previous !== document.body && previous.isConnected) {
        previous.focus();
      } else {
        props.onReturnFocus?.();
      }
    };
  }, []);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape" && !props.busy) {
      props.onCancel();
    } else if (event.key === "Tab" && dialog.current) {
      const controls = Array.from(
        dialog.current.querySelectorAll<HTMLElement>("button:not([disabled])"),
      );
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (first && last && event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (first && last && !event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  }

  return (
    <div className="backdrop">
      <div
        ref={dialog}
        className="dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="dialog-title"
        aria-describedby="dialog-message"
        onKeyDown={onKeyDown}
      >
        <h2 id="dialog-title">{props.title}</h2>
        <p id="dialog-message">{props.message}</p>
        {props.error && (
          <p className="error" role="alert">
            {props.error}
          </p>
        )}
        <div className="actions">
          <button
            ref={confirm}
            type="button"
            className="primary"
            disabled={props.busy}
            onClick={props.onConfirm}
          >
            {props.busy ? "שולחים…" : props.confirmLabel}
          </button>
          <button
            type="button"
            className="secondary"
            disabled={props.busy}
            onClick={props.onCancel}
          >
            {props.cancelLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
