export type Role = "ADMIN" | "CUSTOMER";

export interface User {
  id: string;
  email: string;
  role: Role;
}

export interface Customer {
  id: string;
  name: string;
  email: string;
  accountStatus: "INVITED" | "ACTIVE" | "DISABLED";
  createdAt: string;
  updatedAt: string;
}

export interface Page<T> {
  data: T[];
  pagination: { page: number; pageSize: number; totalItems: number };
}

export interface DocumentFile {
  id: string;
  fileName: string;
  sizeBytes: number;
  contentType: string;
  uploadedAt: string;
  submissionState: "SUBMITTED" | "UNSUBMITTED";
  replacesDocumentId: string | null;
}

export interface DocumentRequest {
  id: string;
  customerId: string;
  name: string;
  instructions: string | null;
  isRequired: boolean;
  createdAt: string;
  documents: DocumentFile[];
}

export type TaskStatus = "NOT_STARTED" | "IN_PROGRESS" | "DONE";

export const STATUS_LABELS: Record<TaskStatus, string> = {
  NOT_STARTED: "Not started",
  IN_PROGRESS: "In progress",
  DONE: "Done",
};

export interface Task {
  id: string;
  name: string;
  schedule: string;
  status: TaskStatus;
  actionsTaken: string | null;
  updatedAt: string;
}

export interface TaskTable {
  id: string;
  customerId: string;
  status: "DRAFT" | "PUBLISHED";
  publishedAt: string | null;
  updatedAt: string;
  tasks: Task[];
}
