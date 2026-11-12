/**
 * M22 running alone on :5222: the same routes the shell mounts, with only the
 * providers the shell would otherwise own. With nobody signed in this is the
 * seeded student, as every module's standalone page is.
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { SEEDED_CANDIDATE_ID, ensureSession } from "@ai/core";

import { m22Routes } from "./routes";
import "./standalone.css";

ensureSession({ role: "student", subject: SEEDED_CANDIDATE_ID });

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <main className="min-h-dvh bg-canvas">
          <Routes>
            {m22Routes}
            <Route path="*" element={<Navigate to="/goals" replace />} />
          </Routes>
        </main>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
