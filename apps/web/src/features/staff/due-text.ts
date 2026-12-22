/** How far a deadline is, in the largest whole unit: "Còn 2 ngày", "Còn 5 giờ", "Quá hạn 3 ngày". */
export function dueText(due: string, now: number = Date.now()): { late: boolean; text: string } {
  const minutes = Math.round((new Date(due).getTime() - now) / 60000);
  const left = Math.abs(minutes);
  const amount = left >= 1440 ? `${Math.floor(left / 1440)} ngày` : left >= 60 ? `${Math.floor(left / 60)} giờ` : `${Math.max(1, left)} phút`;
  return { late: minutes < 0, text: minutes < 0 ? `Quá hạn ${amount}` : `Còn ${amount}` };
}
