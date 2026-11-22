import React from "react";
import {
  Activity,
  TerminalSquare,
  Box,
  CircleGauge,
  Cpu,
  HardDrive,
  Layers3,
  LayoutDashboard,
  ListChecks,
  Network,
  Server,
  Settings2,
  Shield,
  KeyRound,
  FileText,
} from "lucide-react";

const icons = {
  terminal: TerminalSquare,
  dashboard: LayoutDashboard,
  layers: Layers3,
  server: Server,
  checklist: ListChecks,
  box: Box,
  network: Network,
  drive: HardDrive,
  activity: Activity,
  file: FileText,
  key: KeyRound,
  gauge: CircleGauge,
  settings: Settings2,
  cpu: Cpu,
  shield: Shield,
};

export default function FeatureIcon({ name, className = "size-4 shrink-0" }) {
  const Icon = icons[name] || Box;
  return <Icon className={className} aria-hidden="true" />;
}
