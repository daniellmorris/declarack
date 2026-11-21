import React from "react";
import {
  Braces,
  Play,
  Square,
  Pause,
  RotateCw,
  Trash2,
  Plus,
  Tag,
  Pencil,
  TerminalSquare,
  ScrollText,
  Activity,
  Network,
  Settings2,
  FolderOpen,
} from "lucide-react";

const icons = {
  folder: FolderOpen,
  json: Braces,
  play: Play,
  stop: Square,
  pause: Pause,
  restart: RotateCw,
  trash: Trash2,
  plus: Plus,
  tag: Tag,
  edit: Pencil,
  terminal: TerminalSquare,
  logs: ScrollText,
  activity: Activity,
  network: Network,
  settings: Settings2,
};
export default function ActionLabel({ action }) {
  const Icon = icons[action.icon] || Settings2;
  return (
    <>
      <Icon aria-hidden="true" />
      <span>{action.label}</span>
    </>
  );
}
