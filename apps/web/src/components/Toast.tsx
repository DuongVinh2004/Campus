"use client";

import React, {
  createContext,
  useContext,
  useState,
  useCallback,
  type ReactNode,
} from "react";
import { CheckCircle2, XCircle, AlertTriangle, Info, X } from "lucide-react";

export type ToastType = "success" | "error" | "warning" | "info";

export interface Toast {
  id: string;
  message: string;
  type: ToastType;
  duration?: number;
}

interface ToastContextType {
  toasts: Toast[];
  addToast: (message: string, type?: ToastType, duration?: number) => void;
  removeToast: (id: string) => void;
  /** It went through after all: what was said about it going wrong does not hold any more. */
  dropErrors: () => void;
}

const ToastContext = createContext<ToastContextType>({
  toasts: [],
  addToast: () => {},
  removeToast: () => {},
  dropErrors: () => {},
});

export function useToast() {
  return useContext(ToastContext);
}

const TOAST_ICONS: Record<ToastType, ReactNode> = {
  success: <CheckCircle2 className="h-4 w-4" aria-hidden="true" />,
  error: <XCircle className="h-4 w-4" aria-hidden="true" />,
  warning: <AlertTriangle className="h-4 w-4" aria-hidden="true" />,
  info: <Info className="h-4 w-4" aria-hidden="true" />,
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const dropErrors = useCallback(() => setToasts((prev) => prev.filter((t) => t.type !== "error")), []);

  const addToast = useCallback(
    (message: string, type: ToastType = "success", duration = 4000) => {
      const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      // The same words again replace the ones on screen instead of stacking, and a success answers the error before it.
      setToasts((prev) => [...prev.filter((t) => (t.message !== message || t.type !== type) && !(type === "success" && t.type === "error")), { id, message, type, duration }]);

      if (duration > 0) {
        setTimeout(() => {
          removeToast(id);
        }, duration);
      }
    },
    [removeToast]
  );

  return (
    <ToastContext.Provider value={{ toasts, addToast, removeToast, dropErrors }}>
      {children}

      {/* Always on the page: a live region that arrives together with its words is often not read. */}
      <div
        className="toast-container"
        role={toasts.length > 0 ? "region" : undefined}
        aria-label={toasts.length > 0 ? "Thông báo hệ thống" : undefined}
        aria-live="polite"
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className={`toast-item toast-${toast.type}`}
            role={toast.type === "error" ? "alert" : "status"}
          >
            <span className="inline-flex shrink-0 items-center">
              {TOAST_ICONS[toast.type]}
            </span>
            <p className="line-clamp-4 min-w-0 flex-1 whitespace-pre-wrap break-words" title={toast.message}>{toast.message}</p>
            <button
              type="button"
              onClick={() => removeToast(toast.id)}
              className="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-md opacity-70 transition-opacity hover:opacity-100"
              aria-label="Đóng thông báo"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
