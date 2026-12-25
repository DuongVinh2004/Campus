import { say } from "./page-language";

/** What every call says when the server knows no account behind it (401). */
export const SESSION_EXPIRED_MESSAGE = "Phiên đăng nhập đã hết hạn hoặc chưa hợp lệ. Hãy đăng nhập lại.";
const SESSION_EXPIRED_EN = "Your session has ended or is not valid. Please sign in again.";

export const sessionExpiredMessage = () => say(SESSION_EXPIRED_MESSAGE, SESSION_EXPIRED_EN);
/** The pages ask this of an error text to offer the sign-in page instead of "try again". */
export const isSessionExpired = (text: string | null | undefined) => text === SESSION_EXPIRED_MESSAGE || text === SESSION_EXPIRED_EN;
