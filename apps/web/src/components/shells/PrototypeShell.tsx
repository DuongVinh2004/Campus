import type { ReactNode } from "react";
import { StoreProvider } from "@/lib/store";
import { DraftSessionProvider } from "@/lib/draft-context";
import { DataSourceError } from "@/components/shared/DataSourceError";
import { UnifiedAssistantProvider } from "@/lib/unified-assistant-runtime";

/** What the prototype build keeps around every page: the sample data store and, when it is on, the unified assistant. */
export function PrototypeShell({ children }: { children: ReactNode }) {
  return <StoreProvider>
    <DraftSessionProvider>
      <DataSourceError />
      <div className="flex-1 flex flex-col min-h-0">
        {process.env.NEXT_PUBLIC_UNIFIED_AI === "true" ? <UnifiedAssistantProvider>{children}</UnifiedAssistantProvider> : children}
      </div>
    </DraftSessionProvider>
  </StoreProvider>;
}
