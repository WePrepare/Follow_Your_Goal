/**
 * M22's backend through the platform's one fetch wrapper (`@ai/core`'s `api`),
 * which carries who is asking on every request.
 */
import { api } from "@ai/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type {
  Blueprint,
  Catalogue,
  Dashboard,
  Fit,
  GoalGraph,
  GoalOut,
  History,
  Interviews,
  Overview,
  Plan,
  Preview,
  Proposal,
  RoleDetail,
  Roadmap,
  Understanding,
} from "./types";

const G = "/v1/goals";

export const goalKeys = {
  all: ["m22"] as const,
  catalogue: ["m22", "catalogue"] as const,
  role: (id: string, stack: string) => ["m22", "role", id, stack] as const,
  overview: ["m22", "overview"] as const,
  goal: (id: string) => ["m22", "goal", id] as const,
  part: (id: string, part: string) => ["m22", "goal", id, part] as const,
};

export interface GoalInput {
  role_id?: string;
  text?: string;
  stack?: Record<string, string | string[]>;
  target_level?: string;
  deadline?: string | null;
  hours_per_week?: number;
  priority?: number;
}

export function useCatalogue() {
  return useQuery({ queryKey: goalKeys.catalogue, queryFn: () => api.get<Catalogue>(`${G}/catalogue`), staleTime: 5 * 60_000 });
}

export function stackParam(stack: Record<string, string | string[]>): string {
  return Object.entries(stack)
    .flatMap(([slot, v]) => (Array.isArray(v) ? v : [v]).map((o) => `${slot}:${o}`))
    .join(",");
}

export function useRole(id: string | null, stack: Record<string, string | string[]> = {}) {
  const s = stackParam(stack);
  return useQuery({
    queryKey: goalKeys.role(id ?? "", s),
    queryFn: () => api.get<RoleDetail>(`${G}/catalogue/roles/${id}${s ? `?stack=${encodeURIComponent(s)}` : ""}`),
    enabled: !!id,
    staleTime: 5 * 60_000,
  });
}

export function usePreview(input: GoalInput | null) {
  return useQuery({
    queryKey: ["m22", "preview", input],
    queryFn: () => api.post<Preview>(`${G}/preview`, input),
    enabled: !!input?.role_id,
    staleTime: 30_000,
    placeholderData: (prev) => prev,
  });
}

export function useUnderstand() {
  return useMutation({ mutationFn: (text: string) => api.post<Understanding>(`${G}/understand`, { text }) });
}

export function useOverview(enabled = true) {
  return useQuery({ queryKey: goalKeys.overview, queryFn: () => api.get<Overview>(G), enabled, staleTime: 20_000 });
}

export function useCreateGoal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: GoalInput) => api.post<{ goal_id: string }>(G, input),
    onSuccess: () => qc.invalidateQueries({ queryKey: goalKeys.all }),
  });
}

export function useDashboard(id: string) {
  return useQuery({ queryKey: goalKeys.goal(id), queryFn: () => api.get<Dashboard>(`${G}/${id}`), staleTime: 15_000 });
}

export function useRoadmap(id: string) {
  return useQuery({ queryKey: goalKeys.part(id, "roadmap"), queryFn: () => api.get<Roadmap>(`${G}/${id}/roadmap`), staleTime: 15_000 });
}

/** The plan beside the roadmap (2026-11-19): pace, what first and next,
 *  topics, problem solving, projects and the timetable. */
export function usePlan(id: string) {
  return useQuery({ queryKey: goalKeys.part(id, "plan"), queryFn: () => api.get<Plan>(`${G}/${id}/plan`), staleTime: 15_000 });
}

export function useSaveSchedule(id: string) {
  return useGoalMutation(id, (body: { days: number[]; start: string; session_minutes: number }) =>
    api.put<unknown>(`${G}/${id}/schedule`, body),
  );
}

/** A practice log entry is the student's, not the goal's; the goal's plan is
 *  what shows it, so that is what refreshes. */
export function useLogPractice(id: string) {
  return useGoalMutation(id, (body: { concept_id: string; difficulty: string; count: number }) =>
    api.post<unknown>(`${G}/practice`, body),
  );
}

/** Tick a problem from the curated list as solved; it counts once at its difficulty. */
export function useTickProblem(id: string) {
  return useGoalMutation(id, (problem: string) => api.put<unknown>(`${G}/practice/problems/${problem}`, {}));
}

export function useUntickProblem(id: string) {
  return useGoalMutation(id, (problem: string) => api.del<unknown>(`${G}/practice/problems/${problem}`));
}

export function useRemovePractice(id: string) {
  return useGoalMutation(id, (entry: string) => api.del<unknown>(`${G}/practice/${entry}`));
}

/** The timetable as a calendar file — fetched with identity, saved by name. */
export async function downloadTimetable(id: string): Promise<void> {
  const blob = await api.getBlob(`${G}/${id}/schedule.ics`);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "study-timetable.ics";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

export function useGraph(id: string) {
  return useQuery({ queryKey: goalKeys.part(id, "graph"), queryFn: () => api.get<GoalGraph>(`${G}/${id}/graph`), staleTime: 30_000 });
}

export function useInterviews(id: string) {
  return useQuery({ queryKey: goalKeys.part(id, "interviews"), queryFn: () => api.get<Interviews>(`${G}/${id}/interviews`), staleTime: 15_000 });
}

export function useBlueprint(goalId: string, configId: string | null) {
  return useQuery({
    queryKey: goalKeys.part(goalId, `blueprint:${configId}`),
    queryFn: () => api.get<Blueprint>(`${G}/${goalId}/interviews/${configId}/blueprint`),
    enabled: !!configId,
  });
}

export function useHistory(id: string) {
  return useQuery({ queryKey: goalKeys.part(id, "history"), queryFn: () => api.get<History>(`${G}/${id}/history`), staleTime: 15_000 });
}

export function useChanges(id: string) {
  return useQuery({ queryKey: goalKeys.part(id, "changes"), queryFn: () => api.get<Proposal[]>(`${G}/${id}/changes`) });
}

function useGoalMutation<I, O>(id: string, fn: (input: I) => Promise<O>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: goalKeys.goal(id) });
      qc.invalidateQueries({ queryKey: goalKeys.overview });
    },
  });
}

export function useProposeChange(id: string) {
  return useGoalMutation(id, (body: Record<string, unknown>) => api.post<Proposal>(`${G}/${id}/changes`, body));
}

export function useDecide(id: string) {
  return useGoalMutation(id, ({ proposal, approve }: { proposal: string; approve: boolean }) =>
    api.post<unknown>(`${G}/${id}/changes/${proposal}/${approve ? "approve" : "reject"}`),
  );
}

export function useUpdateGoal(id: string) {
  return useGoalMutation(id, (patch: Record<string, unknown>) => api.put<GoalOut>(`${G}/${id}`, patch));
}

export function useMark(id: string) {
  return useGoalMutation(id, ({ concept, status }: { concept: string; status: string }) =>
    api.put<unknown>(`${G}/${id}/roadmap/${encodeURIComponent(concept)}/mark`, { status }),
  );
}

export function useCreateConfig(id: string) {
  return useGoalMutation(id, (body: Record<string, unknown>) => api.post<unknown>(`${G}/${id}/interviews`, body));
}

export function useEditConfig(id: string) {
  return useGoalMutation(id, ({ series, body }: { series: string; body: Record<string, unknown> }) =>
    api.put<unknown>(`${G}/${id}/interviews/${series}`, body),
  );
}

export function useSync(id: string) {
  return useGoalMutation(id, (_input: void) => api.post<{ scored?: number; gaps?: string[] }>(`${G}/${id}/sync`));
}

/** Start a goal interview: M06 plans it from the blueprint, M22 records the attempt. */
export function useStartInterview(goalId: string) {
  return useGoalMutation(goalId, async ({ configId, mode, minutes }: { configId: string; mode: string; minutes: number }) => {
    const session = await api.post<{ id: string }>("/v1/interviews", { goal_config_id: configId, mode, minutes });
    await api.post(`${G}/${goalId}/attempts`, { session_id: session.id, config_id: configId });
    return session;
  });
}

export function useFit() {
  return useMutation({ mutationFn: (body: { text?: string; jd_id?: string; labels?: string[] }) => api.post<Fit>(`${G}/fit`, body) });
}
