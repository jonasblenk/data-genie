import type { PropsWithChildren } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { persistLocale } from "@/lib/i18n";
import { clearLocalStorage } from "@/lib/storage/browser-storage";

import { NotFoundPage } from "./not-found-page";

vi.mock("@tanstack/react-router", () => ({
  Link: ({
    children,
    to,
    ...props
  }: PropsWithChildren<Record<string, unknown>>) => (
    <a href={typeof to === "string" ? to : "#"} {...props}>
      {children}
    </a>
  ),
}));

describe("NotFoundPage", () => {
  afterEach(() => {
    cleanup();
    clearLocalStorage();
    persistLocale("en");
  });

  it("renders the English copy by default", () => {
    render(<NotFoundPage />);

    expect(screen.getByText("This route is missing.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Go to home/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Browse sources/i })).toBeInTheDocument();
  });

  it("renders the German copy when the locale is switched", () => {
    persistLocale("de");

    render(<NotFoundPage />);

    expect(screen.getByText("Diese Route fehlt.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Zur Startseite/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Quellen durchsuchen/i })).toBeInTheDocument();
  });
});
