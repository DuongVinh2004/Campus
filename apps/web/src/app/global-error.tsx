"use client";

// Replaces the root layout when the layout itself fails, so it brings its own document, styles and language.
import React from "react";
import "./globals.css";
import { PageProblem } from "@/components/shared/PageProblem";
import { LanguageProvider } from "@/lib/i18n";

export default function GlobalError({ reset }: { error: Error; reset: () => void }) {
  return (
    <html lang="vi">
      <body>
        <LanguageProvider><PageProblem onRetry={reset} /></LanguageProvider>
      </body>
    </html>
  );
}
