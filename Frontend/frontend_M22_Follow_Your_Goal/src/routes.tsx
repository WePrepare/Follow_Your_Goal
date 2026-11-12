/**
 * M22 — routes, under `/goals`. Platform_Shell mounts these flat beside every
 * other module's; Rovix, Today and the next-action card link into them, so
 * the shapes below are a contract:
 *
 *   /goals                     every goal, shared competencies, this week
 *   /goals/explore?role=…      the role catalogue
 *   /goals/new?role=…&stack=…  configure a goal before setting it
 *   /goals/:goalId?tab=…       one goal (overview · roadmap · graph ·
 *                              interviews · change · history)
 */
import { Route } from "react-router-dom";

import { Configure } from "./components/Configure";
import { Explore } from "./components/Explore";
import { GoalPage } from "./components/GoalPage";
import { GoalsHome } from "./components/GoalsHome";

export const m22Routes = (
  <Route key="m22">
    <Route path="/goals" element={<GoalsHome />} />
    <Route path="/goals/explore" element={<Explore />} />
    <Route path="/goals/new" element={<Configure />} />
    <Route path="/goals/:goalId" element={<GoalPage />} />
  </Route>
);
