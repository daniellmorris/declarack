import React, { createContext, useContext } from "react";
import { link } from "../lib/workspace-route.mjs";

const WorkspaceLink = createContext(link);

export function WorkspaceNavigation({ environment, children }) {
  const scopedLink = (target, feature, item) =>
    link(
      target,
      feature,
      item,
      environment?.targets.includes(target) ? environment.id : undefined,
    );
  return (
    <WorkspaceLink.Provider value={scopedLink}>
      {children}
    </WorkspaceLink.Provider>
  );
}

export function useWorkspaceLink() {
  return useContext(WorkspaceLink);
}
