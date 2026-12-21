import React from "react";
import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { FormValidationVi, vietnameseValidity } from "./FormValidationVi";

afterEach(cleanup);

it("words the browser's checks in Vietnamese", () => {
  render(<form>
    <input aria-label="Tên" required />
    <input aria-label="Email" type="email" defaultValue="khong-phai-email" />
    <input aria-label="Số" type="number" min={1} defaultValue="0" />
    <select aria-label="Chọn" required defaultValue=""><option value="">--</option><option value="a">A</option></select>
  </form>);
  expect(vietnameseValidity(screen.getByLabelText("Tên") as HTMLInputElement)).toBe("Hãy nhập thông tin này.");
  expect(vietnameseValidity(screen.getByLabelText("Email") as HTMLInputElement)).toContain("email chưa đúng");
  expect(vietnameseValidity(screen.getByLabelText("Số") as HTMLInputElement)).toBe("Giá trị nhỏ nhất là 1.");
  expect(vietnameseValidity(screen.getByLabelText("Chọn") as HTMLSelectElement)).toBe("Hãy chọn một mục trong danh sách.");
});

it("replaces the default message on submit and clears it once the person types", () => {
  render(<><FormValidationVi /><form><input aria-label="Tên" required /><button>Gửi</button></form></>);
  const input = screen.getByLabelText("Tên") as HTMLInputElement;
  input.checkValidity();
  expect(input.validationMessage).toBe("Hãy nhập thông tin này.");
  fireEvent.input(input, { target: { value: "Học kỳ 1" } });
  expect(input.validity.valid).toBe(true);
});
