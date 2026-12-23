import { describe, expect, it } from "vitest";

import { ApiError, messageFor } from "./api";

describe("Hebrew error messages", () => {
  it("explains when required documents are missing", () => {
    expect(messageFor(new ApiError(409, "DOCUMENTS_MISSING", "Upload all required documents first.")))
      .toBe("יש להעלות את כל מסמכי החובה לפני ההגשה.");
  });

  it("preserves the specific reason an empty file was rejected", () => {
    expect(messageFor(new ApiError(422, "INVALID_FILE", "The file is empty.")))
      .toBe("הקובץ ריק. יש לבחור קובץ אחר.");
  });

  it("does not expose unknown server error text", () => {
    expect(messageFor(new ApiError(500, "UNEXPECTED", "Internal server detail.")))
      .toBe("משהו השתבש. כדאי לנסות שוב בעוד כמה דקות.");
  });
});
