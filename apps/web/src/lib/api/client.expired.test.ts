import { expect, it } from "vitest";
import { ApiClientError, SESSION_EXPIRED_MESSAGE, type ProblemDetails } from "./client";

it("shows a clear expired-session message while retaining structured diagnostics",()=>{
  const problem:ProblemDetails={type:"https://campus247.example/problems/authentication-required",title:"Authentication Required",status:401,
    code:"AUTHENTICATION_REQUIRED",detail:"{'status':401,'detail':'A valid Bearer token or signed session is required.'}",request_id:"request-1"};
  const error=new ApiClientError(problem);
  expect(error.message).toContain("Vui lòng đăng nhập lại");
  expect(error.message).not.toContain("Bearer");
  expect(error.problem).toBe(problem);
});

it("puts the sign-in text, never the API's English 401 detail, on screen through problemMessage", async () => {
  const { problemMessage } = await import("../campus-ops-api");
  const unauthenticated = new ApiClientError({ type: "about:blank", title: "Unauthorized", status: 401, code: "AUTHENTICATION_REQUIRED",
    detail: "A valid Bearer token or signed session is required." });
  expect(problemMessage(unauthenticated)).toBe(SESSION_EXPIRED_MESSAGE);
  const conflict = new ApiClientError({ type: "about:blank", title: "Conflict", status: 409, code: "SLOT_TAKEN", detail: "Khung giờ đã có người đặt." });
  expect(problemMessage(conflict)).toBe("Khung giờ đã có người đặt.");
});
