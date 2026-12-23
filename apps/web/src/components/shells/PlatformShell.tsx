import type { ReactNode } from "react";
import { ChatDraftSessionProvider } from "@/features/chat/draft-store";
import { KnowledgeWorkspaceSession } from "@/features/knowledge/KnowledgeWorkspaceSession";

/** What the running platform keeps around every page. */
export function PlatformShell({ children }: { children: ReactNode }) {
  return <ChatDraftSessionProvider><div className="knowledge-operational"><div className="knowledge-operational-content"><KnowledgeWorkspaceSession>{children}</KnowledgeWorkspaceSession></div></div></ChatDraftSessionProvider>;
}
