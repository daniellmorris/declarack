import { viewDestination } from "../lib/page-composition.mjs";
import React, { createContext, useContext } from "react";
import { link } from "../lib/workspace-route.mjs";

const WorkspaceLink = createContext(link);

export function WorkspaceNavigation({ environment, targets = [], children }) {
  const scopedLink = (target, feature, item) => {
    const destination = viewDestination(
      targets.find((entry) => entry.id === target),
      feature,
      item,
    );
    const base = link(
      target,
      destination.page,
      undefined,
      environment?.targets.includes(target) ? environment.id : undefined,
    );
    if (destination.tail.length)
      return base + "/" + destination.tail.map(encodeURIComponent).join("/");
    return item === undefined
      ? base
      : link(
          target,
          feature,
          item,
          environment?.targets.includes(target) ? environment.id : undefined,
        );
  };
  return (
    <WorkspaceLink.Provider value={scopedLink}>
      {children}
    </WorkspaceLink.Provider>
  );
}

export function ViewNavigation({ link: scopedLink, children }) {
  return (
    <WorkspaceLink.Provider value={scopedLink}>
      {children}
    </WorkspaceLink.Provider>
  );
}

export function useWorkspaceLink() {
  return useContext(WorkspaceLink);
}
