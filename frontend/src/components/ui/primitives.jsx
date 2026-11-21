import React from "react";
import { cva } from "class-variance-authority";
import { clsx } from "clsx";
import { ChevronDown } from "lucide-react";
import { Slot } from "@radix-ui/react-slot";
import { twMerge } from "tailwind-merge";

export const cn = (...values) => twMerge(clsx(values));

const buttonStyles = cva(
  "inline-flex h-9 shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-md px-3.5 text-sm font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-45 [&_svg]:size-4",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary/85",
        outline:
          "border border-border bg-surface hover:bg-elevated hover:text-foreground",
        ghost: "text-muted-foreground hover:bg-elevated hover:text-foreground",
        destructive:
          "border border-destructive/35 bg-destructive/10 text-destructive hover:bg-destructive/20",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export function Button({ asChild = false, className, variant, ...props }) {
  const Component = asChild ? Slot : "button";
  return (
    <Component
      data-slot="button"
      className={cn(buttonStyles({ variant }), className)}
      {...props}
    />
  );
}

const fieldStyles =
  "min-w-0 rounded-md border border-input bg-canvas text-sm text-foreground shadow-xs outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/25 disabled:cursor-not-allowed disabled:opacity-50";
export function Input({ className, type = "text", ...props }) {
  return (
    <input
      data-slot="input"
      type={type}
      className={cn(
        fieldStyles,
        type === "checkbox"
          ? "size-4 shrink-0 accent-primary"
          : "h-10 w-full px-3 file:mr-3 file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground",
        className,
      )}
      {...props}
    />
  );
}
export function Textarea({ className, ...props }) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        fieldStyles,
        "min-h-24 w-full resize-y px-3 py-2 font-mono text-sm",
        className,
      )}
      {...props}
    />
  );
}
export function Select({ className, children, ...props }) {
  return (
    <span className={cn("relative inline-flex min-w-0", className)}>
      <select
        data-slot="native-select"
        className={cn(
          fieldStyles,
          "h-10 w-full appearance-none py-2 pr-9 pl-3",
        )}
        {...props}
      >
        {children}
      </select>
      <ChevronDown
        aria-hidden="true"
        className="pointer-events-none absolute top-3 right-3 size-4 text-muted-foreground"
      />
    </span>
  );
}
export function Alert({
  className,
  variant = "default",
  role = "status",
  ...props
}) {
  return (
    <div
      role={role}
      data-slot="alert"
      className={cn(
        "rounded-lg border border-border bg-elevated/45 px-4 py-3 text-sm text-muted-foreground",
        variant === "destructive" &&
          "border-destructive/35 bg-destructive/8 text-destructive",
        className,
      )}
      {...props}
    />
  );
}
export function Badge({ className, variant = "muted", ...props }) {
  return (
    <span
      data-slot="badge"
      className={cn(
        "inline-flex w-fit items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium",
        {
          active: "border-primary/25 bg-primary/10 text-primary",
          muted: "border-border bg-elevated text-muted-foreground",
          destructive:
            "border-destructive/25 bg-destructive/10 text-destructive",
        }[variant],
        className,
      )}
      {...props}
    />
  );
}
export function Card({ asChild = false, className, ...props }) {
  const Component = asChild ? Slot : "section";
  return (
    <Component
      data-slot="card"
      className={cn(
        "min-w-0 rounded-xl border border-border bg-surface text-foreground shadow-sm",
        className,
      )}
      {...props}
    />
  );
}

export function Table({ className, ...props }) {
  return (
    <div
      data-slot="table-container"
      className="relative w-full overflow-x-auto rounded-lg border border-border"
    >
      <table
        data-slot="table"
        className={cn("w-full caption-bottom text-sm", className)}
        {...props}
      />
    </div>
  );
}
export function TableHeader(props) {
  return <thead className="bg-elevated/75" {...props} />;
}
export function TableBody(props) {
  return <tbody className="[&_tr:last-child]:border-0" {...props} />;
}
export function TableRow(props) {
  return (
    <tr
      className="border-b border-border transition-colors hover:bg-elevated/45"
      {...props}
    />
  );
}
export function TableHead(props) {
  return (
    <th
      className="h-10 px-4 text-left text-xs font-semibold whitespace-nowrap text-muted-foreground"
      {...props}
    />
  );
}
export function TableCell(props) {
  return <td className="px-4 py-2.5 align-middle break-words" {...props} />;
}
