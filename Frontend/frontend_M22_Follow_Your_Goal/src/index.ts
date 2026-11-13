/**
 * M22 — Follow Your Goal · public surface.
 *
 * The routes for the shell, and the hooks another module may use to be
 * goal-aware on screen (Today's goal card reads `useOverview`).
 */
export { m22Routes } from "./routes";
export { GoalsHome } from "./components/GoalsHome";
export { GoalPage } from "./components/GoalPage";
export { GoalsTodayCard } from "./components/GoalsTodayCard";
export { goalKeys, useCatalogue, useDashboard, useOverview } from "./lib/api";
export type { Dashboard, GoalOut, NextAction, Overview, RoleSummary } from "./lib/types";
