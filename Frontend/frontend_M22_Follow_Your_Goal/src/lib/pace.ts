/** "8 Jan", with the year when it is not this one. The same words as the goal cards' `when`. */
export function shortDate(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric",
  });
}

/**
 * "About 406 h of work left. 3 weeks to 8 Jan: at 6 h a week about 18 h of it fits, so start with what the
 * goal's page puts first."
 *
 * It said "about 159 h a week, against the 6 you planned": nearly every hour of the week, and an amount the
 * student never planned (the welcome asks interviews a week, not hours) (21 Dec live run, #102). The line
 * now says what fits at the goal's own pace, and asks for more only when more is within reach.
 */
export function paceLine(
  hoursLeft: number | undefined,
  deadline: string | null,
  perWeek: number,
  today = new Date(),
  when: (iso: string) => string = shortDate,
): string {
  if (!hoursLeft) return "";
  const left = `About ${Math.round(hoursLeft)} h of work left.`;
  if (!deadline) return `${left} At ${perWeek} h a week, about ${Math.max(1, Math.ceil(hoursLeft / Math.max(perWeek, 1)))} weeks.`;
  // The backend's own sum (agents/roadmap.py): whole days to the deadline over 7, and hours left over
  // that, rounded up, so the card and the goal's page give the same number.
  const start = new Date(today.toDateString()).getTime();
  const days = Math.max(0, Math.floor((new Date(deadline).getTime() - start) / 86_400_000));
  const weeksLeft = days / 7;
  const need = Math.ceil(hoursLeft / Math.max(weeksLeft, 0.1));
  const weeks = Math.max(1, Math.round(weeksLeft));
  const until = `${weeks} week${weeks === 1 ? "" : "s"} to ${when(deadline)}`;
  if (need <= perWeek) return `${left} ${until}: about ${need} h a week, within the ${perWeek} h a week this goal is set for.`;
  // Twice the goal's own pace is a stretch a student can choose; past that, more hours is not the answer.
  if (need <= 2 * perWeek) return `${left} ${until}: about ${need} h a week would cover it, against the ${perWeek} h this goal is set for.`;
  const fits = Math.round(perWeek * weeksLeft);
  // A40 (24 Dec audit): lead with what fits, not the whole goal's hours ("About 448 h of work left" on day one).
  return `${until}: about ${fits} h fits at ${perWeek} h a week. The plan starts with what matters most for it.`;
}
