"use client";

import React, { createContext, useContext } from "react";
import type {
  User, Ticket, TicketStatus, ChatMessage, ChatSession, ReviewCase, FindingOfficerStatus, FindingAiLabel,
  SupplementRequest, IssuedCertificateDocument, StoredAttachment,
} from "./types";
import type { DataConfig } from "./data/config";
import type { DataGatewayError } from "./data/errors";

// The prototype store's shape and its reader, apart from StoreProvider (store.tsx): the provider brings the sample data and
// both data gateways with it, and the running platform never mounts it. A page both builds share imports useStore from here.

export type DataStatus =
  | "loading"
  | "ready"
  | "configuration_error"
  | "unsupported"
  | "connection_error"
  | "data_error";

export interface StoreContextType {
  // Theme
  theme: "light" | "dark";
  toggleTheme: () => void;

  // Data Layer State
  isDataLoading: boolean;
  dataError: DataGatewayError | null;
  dataStatus: DataStatus;
  dataConfig: DataConfig | null;

  reloadData: () => Promise<void>;

  // Auth / Current User
  currentUser: User | null;
  setCurrentUser: (user: User) => void;
  login: (userId: string, remember?: boolean) => Promise<boolean>;
  logout: () => void;
  demoUsers: User[];

  // Tickets
  tickets: Ticket[];
  getTicket: (id: string) => Ticket | undefined;
  createTicket: (data: Partial<Ticket>) => Promise<Ticket>;
  updateTicketStatus: (id: string, status: TicketStatus, actorName: string) => Promise<void>;
  updateOfficerDraft: (id: string, draft: string) => Promise<void>;
  resetOfficerDraft: (id: string) => Promise<void>;
  toggleChecklistItem: (ticketId: string, itemId: string) => Promise<void>;
  addTicketMessage: (
    ticketId: string,
    message: { senderId: string; senderName: string; senderRole: "student" | "officer" | "system"; content: string }
  ) => Promise<void>;
  submitGate2Response: (
    ticketId: string,
    actionType: "respond" | "request_info" | "resolve",
    customContent?: string,
    expectedSnapshot?: string
  ) => Promise<void>;
  resetAllDemoData: () => Promise<void>;

  // Certificate Verification & BM-03 Issuance
  runTicketVerification: (ticketId: string) => Promise<void>;
  retryCriterionVerification: (ticketId: string, criterionId: string) => Promise<void>;
  confirmCriterionReview: (ticketId: string, criterionId: string, note?: string) => Promise<void>;
  updateCertificateDraft: (ticketId: string, edits: Partial<IssuedCertificateDocument>) => Promise<void>;
  issueCertificate: (ticketId: string) => Promise<IssuedCertificateDocument | null>;

  // Chat Assistant State & Sessions
  chatSessions: ChatSession[];
  activeSessionId: string;
  selectChatSession: (sessionId: string) => void;
  createNewChatSession: () => Promise<void>;
  deleteChatSession: (sessionId: string) => Promise<void>;
  chatMessages: ChatMessage[];
  addChatMessage: (msg: Omit<ChatMessage, "id" | "timestamp">) => Promise<void>;
  isL4HandoverActive: boolean;
  setL4HandoverActive: (active: boolean) => void;
  isGate1Open: boolean;
  setGate1Open: (open: boolean) => void;
  gate1FormData: {
    fullName: string;
    mssv: string;
    classYear: string;
    department: string;
    reason: string;
    destinationOrg: string;
    receiveMethod: "digital_pdf" | "paper_stamped";
    academicStatus: string;
  };
  setGate1FormData: React.Dispatch<
    React.SetStateAction<{
      fullName: string;
      mssv: string;
      classYear: string;
      department: string;
      reason: string;
      destinationOrg: string;
      receiveMethod: "digital_pdf" | "paper_stamped";
      academicStatus: string;
    }>
  >;
  lastUpdatedField: "reason" | "receiveMethod" | null;
  updateGate1Field: (field: "reason" | "receiveMethod" | "destinationOrg", value: string) => void;

  // Academic Review Cases (Rà soát học phần)
  reviewCases: ReviewCase[];
  getReviewCase: (id: string) => ReviewCase | undefined;
  createReviewCase: (data: Partial<ReviewCase>) => Promise<ReviewCase>;
  runAiReview: (caseId: string) => Promise<void>;
  updateFindingReview: (
    caseId: string,
    findingId: string,
    updates: {
      officerStatus: FindingOfficerStatus;
      officerAdjustedLabel?: FindingAiLabel;
      officerNote?: string;
    },
    expectedSnapshot?: string
  ) => Promise<void>;
  sendSupplementRequest: (caseId: string, request: SupplementRequest, expectedSnapshot?: string) => Promise<void>;
  submitStudentSupplement: (
    caseId: string,
    payload: {
      note: string;
      docTitle?: string;
      fileName?: string;
      versionToActivate?: number;
      attachment?: StoredAttachment;
    }
  ) => Promise<void>;
  finalizeReviewCase: (caseId: string, report: NonNullable<ReviewCase["finalReport"]>, expectedSnapshot?: string) => Promise<void>;
  resetReviewDemo: () => Promise<void>;
  isAiAnalyzing: boolean;
  aiAnalyzingStep: number;
}

export const StoreContext = createContext<StoreContextType | undefined>(undefined);

const defaultStoreContext: StoreContextType = {
  theme: "light",
  toggleTheme: () => {},
  isDataLoading: false,
  dataError: null,
  dataStatus: "ready",
  dataConfig: null,
  reloadData: async () => {},
  currentUser: null,
  setCurrentUser: () => {},
  login: async () => true,
  logout: () => {},
  demoUsers: [],
  tickets: [],
  getTicket: () => undefined,
  createTicket: async () => ({} as any),
  updateTicketStatus: async () => {},
  updateOfficerDraft: async () => {},
  resetOfficerDraft: async () => {},
  toggleChecklistItem: async () => {},
  addTicketMessage: async () => {},
  submitGate2Response: async () => {},
  resetAllDemoData: async () => {},
  runTicketVerification: async () => {},
  retryCriterionVerification: async () => {},
  confirmCriterionReview: async () => {},
  updateCertificateDraft: async () => {},
  issueCertificate: async () => null,
  chatSessions: [],
  activeSessionId: "",
  selectChatSession: () => {},
  createNewChatSession: async () => {},
  deleteChatSession: async () => {},
  chatMessages: [],
  addChatMessage: async () => {},
  isL4HandoverActive: false,
  setL4HandoverActive: () => {},
  isGate1Open: false,
  setGate1Open: () => {},
  gate1FormData: {
    fullName: "Nguyễn Văn An",
    mssv: "20210018",
    classYear: "K18",
    department: "CNTT",
    reason: "",
    destinationOrg: "",
    receiveMethod: "digital_pdf",
    academicStatus: "Bình thường",
  },
  setGate1FormData: () => {},
  lastUpdatedField: null,
  updateGate1Field: () => {},
  reviewCases: [],
  getReviewCase: () => undefined,
  createReviewCase: async () => ({} as any),
  runAiReview: async () => {},
  updateFindingReview: async () => {},
  sendSupplementRequest: async () => {},
  submitStudentSupplement: async () => {},
  finalizeReviewCase: async () => {},
  resetReviewDemo: async () => {},
  isAiAnalyzing: false,
  aiAnalyzingStep: 1,
};

export function useStore() {
  const context = useContext(StoreContext);
  return context || defaultStoreContext;
}
